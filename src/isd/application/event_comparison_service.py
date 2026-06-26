from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from isd.application.task_brief_service import DEFAULT_SAFE_REFS, PRIORITY_NOTE, TaskBriefService
from isd.domain.task_brief import EventComparison


class EventComparisonService:
    """Compare existing events for review priority without changing judgement."""

    def __init__(self, *, brief_service: TaskBriefService | None = None) -> None:
        self.brief_service = brief_service or TaskBriefService()

    def compare_events(
        self,
        events: list[dict[str, Any]] | None,
        evidence_packages: dict[str, Any] | None = None,
        ui_context: dict[str, Any] | None = None,
        knowledge_base: Any | None = None,
    ) -> EventComparison:
        del ui_context, knowledge_base
        events = [dict(item) for item in (events or []) if isinstance(item, dict)]
        evidence_packages = evidence_packages or {}
        if len(events) < 2:
            return EventComparison(
                compared_events=[],
                comparison_summary=f"当前未提供两个以上事件，无法比较。后续可在事件列表中选择多个事件后比较。{PRIORITY_NOTE}",
                difference_table=[],
                priority_suggestion=None,
                shared_limitations=["事件比较至少需要两个事件；本服务不会为比较目的生成新事件。"],
                references=self._base_references(),
                generated_at=self._now(),
            )

        limited_events = events[:5]
        priority_rows = [
            self.brief_service.build_priority_event(
                event,
                event_type=str(event.get("event_type") or event.get("type") or self._infer_event_type(event)),
                evidence_packages=evidence_packages,
            )
            for event in limited_events
        ]
        table = [self._difference_row(event, priority) for event, priority in zip(limited_events, priority_rows)]
        sorted_rows = sorted(priority_rows, key=lambda item: (-float(item.get("priority_score") or 0), item.get("time_range") or ""))
        top = sorted_rows[0] if sorted_rows else None
        priority_suggestion = None
        if top:
            priority_suggestion = {
                "event": self._event_title(top),
                "priority_score": top.get("priority_score"),
                "reason": f"从查看优先级看，{self._event_title(top)} 更值得优先复核。{top.get('priority_reason') or ''}",
                "note": PRIORITY_NOTE,
            }
        summary = self._summary(priority_rows, top)
        limitations = [
            PRIORITY_NOTE,
            "比较结果不重新计算风险等级，不修改可信度、阈值或事件结论。",
            "区域支持范围不表示精确扰动边界，当前版本不量化定位误差。",
        ]
        if len(events) > 5:
            limitations.append("本次仅比较前 5 个事件，其余事件未进入比较表。")

        return EventComparison(
            compared_events=[self._event_identity(item) for item in priority_rows],
            comparison_summary=summary,
            difference_table=table,
            priority_suggestion=priority_suggestion,
            shared_limitations=limitations,
            references=self._references(priority_rows),
            generated_at=self._now(),
        )

    @staticmethod
    def _difference_row(event: dict[str, Any], priority: dict[str, Any]) -> dict[str, Any]:
        impact = event.get("observation_impact") or {}
        return {
            "event_type": priority.get("event_type"),
            "time_range": priority.get("time_range"),
            "station": priority.get("station"),
            "member_stations": priority.get("member_stations") or [],
            "risk_level": priority.get("risk_level"),
            "confidence": priority.get("confidence"),
            "trigger_metrics": priority.get("trigger_metrics") or [],
            "top_evidence": priority.get("top_evidence_ids") or [],
            "evidence_strength": (priority.get("score_parts") or {}).get("evidence_strength_weight"),
            "result_missing_ratio": impact.get("result_missing_ratio") or impact.get("event_result_missing_ratio") or "—",
            "valid_samples": impact.get("valid_samples") or impact.get("total_valid_samples") or "—",
            "data_limitations": event.get("data_limitations") or event.get("limitations") or [],
            "spatial_support": "多站支持" if priority.get("event_type") == "regional_event" else "单站事件",
            "priority_score": priority.get("priority_score"),
            "note": PRIORITY_NOTE,
        }

    @staticmethod
    def _summary(priority_rows: list[dict[str, Any]], top: dict[str, Any] | None) -> str:
        regional = [row for row in priority_rows if row.get("event_type") == "regional_event"]
        station = [row for row in priority_rows if row.get("event_type") == "station_event"]
        parts = [f"本次比较 {len(priority_rows)} 个事件"]
        if regional:
            parts.append(f"其中 {len(regional)} 个具有区域事件属性或多站支持")
        if station:
            parts.append(f"{len(station)} 个为站点级事件")
        if top:
            parts.append(f"建议优先复核 {EventComparisonService._event_title(top)}，原因是其查看优先级分数更高")
        return "；".join(parts) + f"。{PRIORITY_NOTE}"

    @staticmethod
    def _references(priority_rows: list[dict[str, Any]]) -> list[dict[str, str]]:
        refs = EventComparisonService._base_references()
        if any(row.get("event_type") == "regional_event" for row in priority_rows):
            refs.append({"type": "KB", "id": "KB-LAYER-005", "title": "DIXSG 网格"})
        for row in priority_rows:
            for evidence_id in row.get("top_evidence_ids") or []:
                refs.append({"type": "EV", "id": str(evidence_id), "title": "事件比较证据"})
        return TaskBriefService._dedupe_refs(refs)

    @staticmethod
    def _base_references() -> list[dict[str, str]]:
        return [{"type": "SAFE", "id": item, "title": "安全限制"} for item in DEFAULT_SAFE_REFS]

    @staticmethod
    def _event_identity(priority: dict[str, Any]) -> dict[str, Any]:
        return {
            "event_type": priority.get("event_type"),
            "time_range": priority.get("time_range"),
            "station": priority.get("station"),
            "member_stations": priority.get("member_stations") or [],
            "risk_level": priority.get("risk_level"),
            "confidence": priority.get("confidence"),
            "priority_score": priority.get("priority_score"),
            "note": PRIORITY_NOTE,
        }

    @staticmethod
    def _event_title(priority: dict[str, Any]) -> str:
        if priority.get("event_type") == "regional_event":
            return f"{priority.get('time_range') or '未知时段'} 区域事件"
        station = priority.get("station") or "站点事件"
        return f"{station} {priority.get('time_range') or ''}".strip()

    @staticmethod
    def _infer_event_type(event: dict[str, Any]) -> str:
        return "regional_event" if event.get("member_stations") or event.get("support_stations") else "station_event"

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()
