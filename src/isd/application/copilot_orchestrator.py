from __future__ import annotations

import re
from typing import Any

from isd.application.copilot_action_registry import CopilotActionRegistry
from isd.application.copilot_intent_router import CopilotIntentRouter
from isd.application.copilot_response_validator import CopilotResponseValidator
from isd.application.event_comparison_service import EventComparisonService
from isd.application.knowledge_base_service import KnowledgeBaseService, KnowledgeSearchResult
from isd.application.station_timeline_service import StationTimelineService
from isd.application.task_brief_service import TaskBriefService
from isd.domain.copilot_request import CopilotRequest
from isd.domain.copilot_response import CopilotResponse
from isd.domain.task_brief import EventComparison, TaskBrief
from isd.domain.ui_context import UIContextPackage


class CopilotOrchestrator:
    """Controlled single-turn Copilot planning layer.

    This orchestrator does not call cloud models and does not execute actions.
    It only builds a structured answer plan from Evidence Package, Knowledge
    Base, and UI Context.
    """

    def __init__(
        self,
        *,
        knowledge_base: KnowledgeBaseService | None = None,
        intent_router: CopilotIntentRouter | None = None,
        action_registry: CopilotActionRegistry | None = None,
        task_brief_service: TaskBriefService | None = None,
        event_comparison_service: EventComparisonService | None = None,
        station_timeline_service: StationTimelineService | None = None,
    ) -> None:
        self.knowledge_base = knowledge_base or KnowledgeBaseService().load()
        self.intent_router = intent_router or CopilotIntentRouter()
        self.action_registry = action_registry or CopilotActionRegistry()
        self.task_brief_service = task_brief_service or TaskBriefService()
        self.event_comparison_service = event_comparison_service or EventComparisonService()
        self.station_timeline_service = station_timeline_service or StationTimelineService()

    def answer(self, request: CopilotRequest) -> CopilotResponse:
        question = request.normalized_question()
        intent = self.intent_router.classify(question)
        ui_context = self._context_dict(request.ui_context)
        evidence_package = request.evidence_package or {}

        if intent.intent == "unsupported":
            return self._unsupported(intent.confidence)

        kb_results = self._search_knowledge(question, intent.intent, request.allow_unreviewed_knowledge)
        sections: list[dict[str, Any]] = []
        references: list[dict[str, Any]] = []
        limitations: list[str] = []

        self._add_ui_sections(intent.intent, ui_context, sections, references, limitations)
        self._add_evidence_sections(intent.intent, evidence_package, sections, references, limitations)
        service_actions: list[dict[str, Any]] = []
        if intent.intent == "task_summary_request":
            brief = self._build_task_brief(ui_context, evidence_package)
            self._add_task_brief_sections(brief, sections, references, limitations)
            service_actions.extend(self._actions_from_recommended_checks(brief.recommended_checks, ui_context))
        elif intent.intent == "priority_review_request":
            brief = self._build_task_brief(ui_context, evidence_package)
            self._add_task_brief_sections(brief, sections, references, limitations)
            service_actions.extend(self._actions_from_recommended_checks(brief.recommended_checks, ui_context))
        elif intent.intent == "event_comparison_request":
            comparison = self._build_event_comparison(ui_context, evidence_package)
            self._add_event_comparison_sections(comparison, sections, references, limitations)
            service_actions.extend(self._comparison_actions(ui_context))
        elif intent.intent in {"station_timeline_request", "regional_timeline_request"}:
            timeline = self._build_station_timeline(ui_context, evidence_package)
            target_station = self._target_station_filter(question, timeline)
            self._add_station_timeline_sections(
                timeline,
                sections,
                references,
                limitations,
                regional_only=intent.intent == "regional_timeline_request",
                evidence_package=evidence_package,
                target_station=target_station,
                show_all="全部列出" in question,
            )
            service_actions.extend(self._actions_from_recommended_checks(timeline.get("recommended_checks") or [], ui_context))
        self._add_knowledge_sections(kb_results, sections, references)

        suggested_actions = self._dedupe_actions([*self._suggest_actions(question, ui_context), *service_actions])
        if suggested_actions:
            sections.append(
                {
                    "type": "suggested_next_step",
                    "title": "可选下一步",
                    "content": "已根据当前界面状态返回可用操作。L1 只读导航可直接执行；需要确认或可能写入的操作不会自动执行。",
                }
            )

        if not sections:
            sections.append(
                {
                    "type": "unsupported",
                    "title": "无法回答",
                    "content": "当前问题缺少可用的证据包、知识库或界面上下文支撑。",
                }
            )

        response = CopilotResponse(
            intent=intent.intent,
            confidence=intent.confidence,
            answer_mode="local_controlled_plan",
            sections=sections,
            references=self._dedupe_references(references),
            suggested_actions=suggested_actions,
            limitations=limitations or ["本回答仅基于只读上下文、知识库和证据包生成；可执行白名单内只读导航，不修改分析结果。"],
            status="ok",
            fallback_reason=None,
        )
        validation = CopilotResponseValidator(self.knowledge_base).validate(
            response,
            evidence_package=evidence_package,
            ui_context=ui_context,
        )
        if validation.errors:
            return CopilotResponse(
                intent="unsupported",
                confidence=0.5,
                answer_mode="safe_fallback",
                sections=[
                    {
                        "type": "unsupported",
                        "title": "无法生成受控回答",
                        "content": "当前回答计划未通过约束校验，已回退到安全拒答。",
                    }
                ],
                references=[],
                suggested_actions=[],
                limitations=validation.errors,
                status="fallback",
                fallback_reason="response_validation_failed",
            )
        return response

    def _build_task_brief(self, ui_context: dict[str, Any], evidence_package: dict[str, Any]) -> TaskBrief:
        task = dict(ui_context.get("task") or {})
        task_context = self._task_event_context(ui_context)
        if task_context:
            task.update(
                {
                    key: value
                    for key, value in {
                        "name": task_context.get("task_name"),
                        "status": task_context.get("task_status"),
                        "station_count": task_context.get("station_count"),
                        "obs_file_count": task_context.get("obs_file_count"),
                        "result_count": task_context.get("result_count"),
                    }.items()
                    if value is not None
                }
            )
        station_events = self._event_list(task_context, "station_events") if task_context else []
        regional_events = self._event_list(task_context, "regional_events") if task_context else []
        selected = dict(ui_context.get("selected_object") or {})
        evidence_packages: dict[str, Any] = {}
        if selected and not station_events and not regional_events:
            key = str(selected.get("label") or selected.get("event_id") or "selected")
            evidence_packages[key] = evidence_package
            event_type = str(selected.get("type") or selected.get("event_type") or "")
            if event_type == "regional_event":
                regional_events.append(selected)
            else:
                station_events.append(selected)
        return self.task_brief_service.build_task_brief(
            task_summary=task,
            station_events=station_events,
            regional_events=regional_events,
            evidence_packages=evidence_packages,
            ui_context=ui_context,
            knowledge_base=self.knowledge_base,
        )

    def _build_station_timeline(self, ui_context: dict[str, Any], evidence_package: dict[str, Any]) -> dict[str, Any]:
        task = dict(ui_context.get("task") or {})
        task_context = self._task_event_context(ui_context)
        if task_context:
            task.update(
                {
                    key: value
                    for key, value in {
                        "name": task_context.get("task_name"),
                        "status": task_context.get("task_status"),
                        "station_count": task_context.get("station_count"),
                        "obs_file_count": task_context.get("obs_file_count"),
                        "result_count": task_context.get("result_count"),
                    }.items()
                    if value is not None
                }
            )
        station_events = self._event_list(task_context, "station_events") if task_context else []
        regional_events = self._event_list(task_context, "regional_events") if task_context else []
        if not station_events and not regional_events:
            station_events = self._event_list(ui_context, "station_events")
            regional_events = self._event_list(ui_context, "regional_events")
        evidence_packages: dict[str, Any] = {}
        if evidence_package:
            selected = dict(ui_context.get("selected_object") or {})
            keys = [
                "selected",
                str(selected.get("label") or ""),
                str(selected.get("event_id") or ""),
                str(selected.get("id") or ""),
            ]
            for key in keys:
                if key:
                    evidence_packages[key] = evidence_package
        return self.station_timeline_service.build_station_timeline(
            task_summary=task,
            station_events=station_events,
            regional_events=regional_events,
            evidence_packages=evidence_packages,
            ui_context=ui_context,
        )

    @staticmethod
    def _event_list(ui_context: dict[str, Any], key: str) -> list[dict[str, Any]]:
        events = ui_context.get(key) or (ui_context.get("task") or {}).get(key) or []
        if isinstance(events, list):
            return [dict(item) for item in events if isinstance(item, dict)]
        return []

    @staticmethod
    def _task_event_context(ui_context: dict[str, Any]) -> dict[str, Any]:
        context = ui_context.get("task_event_context") or {}
        return dict(context) if isinstance(context, dict) else {}

    @staticmethod
    def _target_station_filter(question: str, timeline: dict[str, Any]) -> str | None:
        text = str(question or "").upper()
        station_names = [
            str(item.get("station") or "").upper()
            for item in timeline.get("station_timelines") or []
            if item.get("station")
        ]
        for station in station_names:
            if station and station in text:
                return station
        reserved = {"ROTI", "AATR", "IAATR", "S4C", "DIXSG", "TEC", "IPP", "GNSS", "CORS"}
        for token in re.findall(r"\b[A-Z][A-Z0-9]{2,5}\b", text):
            if token not in reserved:
                return token
        return None

    def _add_station_timeline_sections(
        self,
        timeline: dict[str, Any],
        sections: list[dict[str, Any]],
        references: list[dict[str, Any]],
        limitations: list[str],
        *,
        regional_only: bool,
        evidence_package: dict[str, Any],
        target_station: str | None = None,
        show_all: bool = False,
    ) -> None:
        sections.append(
            {
                "type": "system_fact",
                "title": "扰动时间线",
                "content": str(timeline.get("summary") or "当前暂无可汇总的扰动时间线。"),
            }
        )
        regional_windows = timeline.get("regional_windows") or []
        station_timelines = timeline.get("station_timelines") or []
        if target_station and not regional_only:
            matched = [
                station
                for station in station_timelines
                if str(station.get("station") or "").upper() == target_station.upper()
            ]
            if not matched:
                sections.append(
                    {
                        "type": "limitation",
                        "title": "站点时间线",
                        "content": f"当前任务事件列表中未找到 {target_station} 的扰动事件。请确认站点名，或查看全任务事件时间线。",
                    }
                )
                limitations.extend(str(item) for item in timeline.get("limitations") or [])
                return
            station_timelines = matched
            if sections:
                sections[-1]["content"] = f"已按站点 {target_station} 过滤当前任务事件时间线。"
        station_limit = len(station_timelines) if show_all or target_station else 5
        regional_limit = len(regional_windows) if show_all else 5
        window_limit = 99 if show_all else 3
        if regional_only:
            if regional_windows:
                lines = []
                for item in regional_windows[:regional_limit]:
                    members = "、".join(str(station) for station in item.get("member_stations") or []) or "成员站点不足"
                    lines.append(
                        f"{item.get('start_time') or '—'}—{item.get('end_time') or '—'}："
                        f"{members}，风险 {item.get('risk_level') or '未知'}，可信度 {self._confidence_text(item.get('confidence'))}。"
                    )
                sections.append({"type": "system_fact", "title": "区域事件时间线", "content": "\n".join(lines)})
            else:
                sections.append(
                    {
                        "type": "system_fact",
                        "title": "区域事件时间线",
                        "content": "当前任务暂未形成区域事件，但仍可查看站点级关注事件。",
                    }
                )
        elif station_timelines:
            lines = []
            for station in station_timelines[:station_limit]:
                windows = station.get("time_windows") or []
                text_windows = []
                for window in windows[:window_limit]:
                    text_windows.append(
                        f"{window.get('start_time') or '—'}—{window.get('end_time') or '—'}"
                        f"（{window.get('risk_level') or '未知'}，{', '.join(window.get('trigger_metrics') or [])}）"
                    )
                role = "，参与区域事件" if station.get("participates_regional") else ""
                lines.append(f"{station.get('station')}：{station.get('event_count')} 个时间窗{role}；" + "；".join(text_windows))
            sections.append({"type": "system_fact", "title": "站点扰动时间线", "content": "\n".join(lines)})
        else:
            sections.append({"type": "limitation", "title": "时间线限制", "content": "当前未获取到任务事件列表，无法生成站点扰动时间线。"})
        if station_timelines and len(station_timelines) > 5 and not show_all and not target_station:
            limitations.append("时间线默认展示前 5 个站点，可继续询问某个站点详情。")
        limitations.extend(str(item) for item in timeline.get("limitations") or [])
        allowed_ev = self._evidence_ids(evidence_package)
        for ref in timeline.get("references") or []:
            if ref.get("type") == "EV" and ref.get("id") not in allowed_ev:
                continue
            references.append(ref)

    @staticmethod
    def _confidence_text(value: Any) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "—"
        return f"{number:.0%}" if number <= 1 else f"{number}%"

    def _add_task_brief_sections(
        self,
        brief: TaskBrief,
        sections: list[dict[str, Any]],
        references: list[dict[str, Any]],
        limitations: list[str],
    ) -> None:
        sections.append(
            {
                "type": "system_fact",
                "title": "任务智能简报",
                "content": brief.overall_summary,
            }
        )
        findings = "；".join(f"{item.get('label')}：{item.get('value')}" for item in brief.key_findings)
        if findings:
            sections.append({"type": "system_fact", "title": "关键发现", "content": findings})
        if brief.priority_events:
            lines = []
            for index, event in enumerate(brief.priority_events[:5], start=1):
                title = self._priority_event_title(event)
                lines.append(
                    f"{index}. {title}：查看优先级 {event.get('priority_score')}；{event.get('priority_reason')} {event.get('note')}"
                )
            sections.append({"type": "suggested_next_step", "title": "优先查看事件", "content": "\n".join(lines)})
        if brief.data_limitations:
            limitations.extend(brief.data_limitations)
        references.extend(ref for ref in brief.references if ref.get("type") != "EV")

    def _build_event_comparison(self, ui_context: dict[str, Any], evidence_package: dict[str, Any]) -> EventComparison:
        events = ui_context.get("comparison_events") or ui_context.get("selected_events") or []
        if not events:
            selected = ui_context.get("selected_object")
            if selected:
                events = [selected]
        evidence_packages: dict[str, Any] = {}
        if evidence_package and events:
            first = events[0] if isinstance(events[0], dict) else {}
            evidence_packages[str(first.get("label") or first.get("event_id") or "selected")] = evidence_package
        return self.event_comparison_service.compare_events(
            events=events,
            evidence_packages=evidence_packages,
            ui_context=ui_context,
            knowledge_base=self.knowledge_base,
        )

    def _add_event_comparison_sections(
        self,
        comparison: EventComparison,
        sections: list[dict[str, Any]],
        references: list[dict[str, Any]],
        limitations: list[str],
    ) -> None:
        sections.append(
            {
                "type": "system_fact",
                "title": "事件比较",
                "content": comparison.comparison_summary,
            }
        )
        if comparison.difference_table:
            lines = []
            for row in comparison.difference_table[:5]:
                lines.append(
                    f"{row.get('time_range')} {row.get('event_type')}：风险 {row.get('risk_level')}，"
                    f"可信度 {row.get('confidence') if row.get('confidence') is not None else '—'}，"
                    f"证据 {', '.join(row.get('top_evidence') or []) or '—'}，查看优先级 {row.get('priority_score')}。"
                )
            sections.append({"type": "system_fact", "title": "差异表", "content": "\n".join(lines)})
        if comparison.priority_suggestion:
            suggestion = comparison.priority_suggestion
            sections.append(
                {
                    "type": "suggested_next_step",
                    "title": "优先复核建议",
                    "content": f"{suggestion.get('reason')} {suggestion.get('note')}",
                }
            )
        limitations.extend(comparison.shared_limitations)
        references.extend(ref for ref in comparison.references if ref.get("type") != "EV")

    def _actions_from_recommended_checks(
        self,
        checks: list[dict[str, Any]],
        ui_context: dict[str, Any],
    ) -> list[dict[str, Any]]:
        available = {
            str(item.get("action_id")): item
            for item in (ui_context.get("available_actions") or [])
            if isinstance(item, dict)
        }
        suggestions: list[dict[str, Any]] = []
        for check in checks:
            action_id = str(check.get("action_id") or "")
            action = self.action_registry.get(action_id)
            if not action:
                continue
            suggestions.append(
                action.to_suggestion(
                    enabled=action_id in available,
                    reason=None if action_id in available else "当前 UI Context 中没有该可用动作。",
                    params=check.get("params"),
                )
            )
        return suggestions

    def _comparison_actions(self, ui_context: dict[str, Any]) -> list[dict[str, Any]]:
        return self._actions_from_recommended_checks(
            [
                {"action_id": "workspace.evidence.open_table"},
                {"action_id": "workspace.evidence.open_chart"},
                {"action_id": "workspace.evidence.open_package"},
                {"action_id": "workspace.layer.switch", "params": {"target_layer": "dixsg_grid"}},
            ],
            ui_context,
        )

    def _search_knowledge(
        self,
        question: str,
        intent: str,
        include_unreviewed: bool,
    ) -> list[KnowledgeSearchResult]:
        categories: list[str] | None = None
        if intent == "metric_explanation":
            categories = ["safety_rule", "layer", "metric", "analysis_term"]
        elif intent == "layer_explanation":
            categories = ["layer", "safety_rule"]
        elif intent == "data_requirement_help":
            categories = ["data_requirement", "safety_rule"]
        elif intent in {"software_help", "navigation_request", "report_assistance"}:
            categories = ["help_task", "safety_rule"]
        elif intent == "limitation_explanation":
            categories = ["safety_rule", "analysis_term", "layer"]
        elif intent in {
            "current_event_explanation",
            "evidence_explanation",
            "event_comparison_request",
            "station_timeline_request",
            "regional_timeline_request",
            "priority_review_request",
        }:
            categories = ["analysis_term", "safety_rule", "help_task"]
        results = self.knowledge_base.search(
            question,
            categories=categories,
            include_unreviewed=include_unreviewed,
        )
        if intent == "limitation_explanation" and "云端增强" in question and "风险等级" in question:
            extra = self.knowledge_base.search(
                "云端增强解读会改变风险等级吗",
                categories=["safety_rule"],
                include_unreviewed=False,
            )
            results = extra + [item for item in results if item.entry.id not in {r.entry.id for r in extra}]
        if intent == "metric_explanation" and not results:
            results = self.knowledge_base.search(question, categories=["metric"], include_unreviewed=True)
        return results[:5]

    def _add_ui_sections(
        self,
        intent: str,
        ui_context: dict[str, Any],
        sections: list[dict[str, Any]],
        references: list[dict[str, Any]],
        limitations: list[str],
    ) -> None:
        needs_ui = intent in {
            "current_view_explanation",
            "current_event_explanation",
            "layer_explanation",
            "navigation_request",
            "task_summary_request",
            "priority_review_request",
            "station_timeline_request",
            "regional_timeline_request",
        }
        if not needs_ui:
            return
        if not ui_context:
            limitations.append("当前未获取到界面上下文，只能给出通用说明。")
            return
        references.append({"type": "UI", "id": "UI-CONTEXT", "title": "当前界面上下文"})
        task = ui_context.get("task") or {}
        selected = ui_context.get("selected_object") or {}
        layer = ui_context.get("active_layer") or {}
        time_scope = ui_context.get("time_scope") or {}
        if intent == "task_summary_request" or task:
            sections.append(
                {
                    "type": "system_fact",
                    "title": "当前任务",
                    "content": self._format_task(task) if task else "当前未获取到任务信息。",
                }
            )
            if task:
                references.append({"type": "UI", "id": "UI-TASK", "title": "当前任务"})
        if selected:
            sections.append(
                {
                    "type": "system_fact",
                    "title": "当前选中对象",
                    "content": self._format_selected_object(selected),
                }
            )
            references.append({"type": "UI", "id": "UI-SELECTED-OBJECT", "title": "当前选中对象"})
        if layer:
            sections.append(
                {
                    "type": "system_fact",
                    "title": "当前图层",
                    "content": self._format_layer(layer, time_scope),
                }
            )
            references.append({"type": "UI", "id": "UI-ACTIVE-LAYER", "title": "当前图层"})
            if time_scope:
                references.append({"type": "UI", "id": "UI-TIME-SCOPE", "title": "当前时间范围"})

    def _add_evidence_sections(
        self,
        intent: str,
        package: dict[str, Any],
        sections: list[dict[str, Any]],
        references: list[dict[str, Any]],
        limitations: list[str],
    ) -> None:
        needs_evidence = intent in {
            "current_event_explanation",
            "evidence_explanation",
            "event_comparison_request",
        }
        if not needs_evidence:
            return
        evidence = package.get("evidence") or package.get("evidence_items") or []
        event = package.get("event") or {}
        if not package:
            limitations.append("当前未选中事件或未生成证据包，无法给出事件级解释。")
            return
        if event:
            sections.append(
                {
                    "type": "system_fact",
                    "title": "事件事实",
                    "content": self._format_event(event),
                }
            )
        if evidence:
            top = [item for item in evidence if isinstance(item, dict)][:3]
            content = "；".join(self._format_evidence_item(item) for item in top)
            sections.append(
                {
                    "type": "system_fact",
                    "title": "关键证据",
                    "content": content,
                }
            )
            for item in top:
                evidence_id = item.get("evidence_id")
                if evidence_id:
                    references.append({"type": "EV", "id": str(evidence_id), "title": "事件证据"})
        else:
            limitations.append("当前证据包中没有可引用的 evidence_id。")

    def _add_knowledge_sections(
        self,
        results: list[KnowledgeSearchResult],
        sections: list[dict[str, Any]],
        references: list[dict[str, Any]],
    ) -> None:
        for result in results[:3]:
            entry = result.entry
            if entry.review_status == "review_required":
                content = f"{entry.short_definition} 该指标的完整物理定义仍需领域资料复核。"
            else:
                content = entry.short_definition
                if entry.limitations:
                    content = f"{content} 限制：{'；'.join(entry.limitations[:2])}"
            section_type = "limitation" if entry.category == "safety_rule" else "knowledge_explanation"
            sections.append({"type": section_type, "title": entry.title, "content": content})
            ref_type = "SAFE" if entry.id.startswith("SAFE-") else "HELP" if entry.id.startswith("HELP-") else "KB"
            references.append({"type": ref_type, "id": entry.id, "title": entry.title})

    def _suggest_actions(self, question: str, ui_context: dict[str, Any]) -> list[dict[str, Any]]:
        requested = self.action_registry.match_question(question)
        if not requested:
            return []
        available = {
            str(item.get("action_id")): item
            for item in (ui_context.get("available_actions") or [])
            if isinstance(item, dict)
        }
        suggestions: list[dict[str, Any]] = []
        for action in requested:
            available_action = available.get(action.action_id)
            enabled = bool(available_action)
            reason = None if enabled else "当前 UI Context 中没有该可用动作。"
            suggestions.append(
                action.to_suggestion(
                    enabled=enabled,
                    reason=reason,
                    params=self._action_params(action.action_id, question),
                )
            )
        return suggestions

    @staticmethod
    def _action_params(action_id: str, question: str) -> dict[str, Any]:
        text = str(question or "").lower()
        params: dict[str, Any] = {}
        if action_id == "workspace.layer.switch":
            if "dixsg" in text:
                params["target_layer"] = "dixsg_grid"
            elif "ipp" in text:
                params["target_layer"] = "ipp_points"
            elif "roti" in text:
                params["target_layer"] = "roti_station_stat"
            elif "观测支持" in text or "支持度" in text:
                params["target_layer"] = "observation_support"
            elif "区域事件" in text:
                params["target_layer"] = "regional_event"
            elif "站点事件" in text or "事件风险" in text:
                params["target_layer"] = "station_event_risk"
        if action_id == "workspace.evidence.open_chart":
            for metric in ("S4C", "ROTI", "IAATR", "AATR", "DIXSG"):
                if metric.lower() in text:
                    params["metric"] = metric
                    break
        return params

    @staticmethod
    def _context_dict(context: UIContextPackage | dict[str, Any] | None) -> dict[str, Any]:
        if isinstance(context, UIContextPackage):
            return context.to_dict()
        if isinstance(context, dict):
            return context
        return {}

    @staticmethod
    def _format_task(task: dict[str, Any]) -> str:
        name = task.get("name") or "当前任务"
        status = task.get("status") or task.get("state") or "状态未知"
        station_count = task.get("station_count", "—")
        station_events = task.get("station_event_count", "—")
        regional_events = task.get("regional_event_count", "—")
        return f"{name}：{status}，测站 {station_count}，站点事件 {station_events}，区域事件 {regional_events}。"

    @staticmethod
    def _format_selected_object(selected: dict[str, Any]) -> str:
        obj_type = selected.get("type") or "对象"
        risk = selected.get("risk_level") or "—"
        confidence = selected.get("confidence")
        confidence_text = f"，可信度 {confidence}" if confidence is not None else ""
        label = selected.get("label") or selected.get("station") or "当前选中对象"
        return f"{label}（{obj_type}）：风险等级 {risk}{confidence_text}。"

    @staticmethod
    def _format_layer(layer: dict[str, Any], time_scope: dict[str, Any]) -> str:
        name = layer.get("name") or layer.get("layer_id") or "当前图层"
        aggregation = layer.get("aggregation") or "—"
        unit = layer.get("unit") or "—"
        time_label = time_scope.get("label") or time_scope.get("scope") or "全日"
        available = layer.get("available")
        suffix = "" if available is not False else f" 不可用：{layer.get('unavailable_reason') or '未说明原因'}"
        return f"{name}：聚合方式 {aggregation}，单位 {unit}，时间范围 {time_label}。{suffix}"

    @staticmethod
    def _format_event(event: dict[str, Any]) -> str:
        event_type = event.get("event_type") or event.get("type") or "event"
        risk = event.get("risk_level") or "—"
        confidence = event.get("confidence") or event.get("confidence_score") or "—"
        return f"{event_type}：风险等级 {risk}，可信度 {confidence}。"

    @staticmethod
    def _format_evidence_item(item: dict[str, Any]) -> str:
        evidence_id = item.get("evidence_id") or "EV"
        metric = item.get("metric") or "指标"
        ratio = item.get("exceedance_ratio") or item.get("exceedance") or "—"
        return f"{evidence_id} {metric} 超阈倍数 {ratio}"

    @staticmethod
    def _dedupe_references(references: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[str, str]] = set()
        output: list[dict[str, Any]] = []
        for ref in references:
            key = (str(ref.get("type")), str(ref.get("id")))
            if key in seen:
                continue
            seen.add(key)
            output.append(ref)
        return output

    @staticmethod
    def _dedupe_actions(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[str, str]] = set()
        output: list[dict[str, Any]] = []
        for action in actions:
            params = action.get("params") or {}
            key = (str(action.get("action_id") or ""), str(params))
            if not key[0] or key in seen:
                continue
            seen.add(key)
            output.append(action)
        return output

    @staticmethod
    def _evidence_ids(package: dict[str, Any] | None) -> set[str]:
        evidence = (package or {}).get("evidence") or (package or {}).get("evidence_items") or []
        return {
            str(item.get("evidence_id"))
            for item in evidence
            if isinstance(item, dict) and item.get("evidence_id")
        }

    @staticmethod
    def _priority_event_title(event: dict[str, Any]) -> str:
        if event.get("event_type") == "regional_event":
            return f"{event.get('time_range') or '未知时段'} 区域事件"
        station = event.get("station") or "站点事件"
        return f"{station} {event.get('time_range') or ''}".strip()

    @staticmethod
    def _unsupported(confidence: float) -> CopilotResponse:
        return CopilotResponse(
            intent="unsupported",
            confidence=confidence,
            answer_mode="safe_refusal",
            sections=[
                {
                    "type": "unsupported",
                    "title": "暂不支持",
                    "content": (
                        "当前助手仅支持 GNSS 电离层分析结果、专业术语、数据要求、"
                        "软件操作和证据解释相关问题，且不会修改事件结论或分析结果。"
                    ),
                }
            ],
            references=[],
            suggested_actions=[],
            limitations=["越权、无关或会修改分析结果的请求将被拒绝。"],
            status="refused",
            fallback_reason="unsupported_or_unauthorized",
        )
