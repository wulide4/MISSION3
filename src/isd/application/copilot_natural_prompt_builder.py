from __future__ import annotations

import json
import re
from typing import Any

from isd.domain.copilot_response import CopilotResponse


GROUNDING_BY_INTENT = {
    "current_event_explanation": "mixed",
    "evidence_explanation": "evidence",
    "event_comparison_request": "mixed",
    "task_summary_request": "mixed",
    "priority_review_request": "mixed",
    "station_timeline_request": "mixed",
    "regional_timeline_request": "mixed",
    "layer_explanation": "knowledge",
    "metric_explanation": "knowledge",
    "data_requirement_help": "knowledge",
    "software_help": "knowledge",
    "navigation_request": "mixed",
    "limitation_explanation": "knowledge",
    "current_view_explanation": "mixed",
    "unsupported": "unsupported",
}


class CopilotNaturalPromptBuilder:
    """Build a compact prompt where cloud only improves natural expression.

    Facts, grounding, references and actions stay local.  The cloud model only
    returns a readable message and optional follow-up questions.
    """

    def build(
        self,
        *,
        question: str,
        local_response: CopilotResponse,
        ui_context: dict[str, Any] | None = None,
        evidence_package: dict[str, Any] | None = None,
        knowledge_base: Any | None = None,
        task_brief: dict[str, Any] | None = None,
        event_comparison: dict[str, Any] | None = None,
    ) -> str:
        grounding = self.grounding_hint(
            question=question,
            local_response=local_response,
            ui_context=ui_context,
            evidence_package=evidence_package,
        )
        payload = {
            "role": "你是 GNSS 电离层扰动监测软件中的研判助手，只负责表达增强，不参与事件判定。",
            "task": "基于本地受控回答、当前界面上下文、证据包和专业知识，给出自然、清晰、适合业务研判的中文回答。",
            "rules": [
                "可以归纳态势、解释指标含义、给出复核建议和报告表达建议。",
                "当前任务事实只能来自本地受控回答、当前界面上下文和证据包。",
                "不要新增证据编号，不要新增未经授权的操作。",
                "不要修改风险等级、可信度、阈值、峰值、超阈倍数或事件结论。",
                "不要量化定位误差，不要写定位失败、固定失败或 RTK 一定不可用。",
                "如果提到 S4C，必须写为 S4C（SNR 波动代理）。",
                "不要把区域支持范围写成精确扰动边界。",
                "回答要像自然助手，重点突出，不要每次固定写“系统事实/专业解释/限制说明”标题。",
                "先直接回答用户问题，再补必要依据和限制；限制说明不要重复过多。",
                "控制在 160—360 字，复杂问题最多约 500 字。",
                "请只返回 {\"message\": \"...\", \"follow_up_suggestions\": [...]}，不要使用 preferred、alternative、analysis、debug 等外层包装。",
            ],
            "output": {
                "message": "自然语言回答",
                "follow_up_suggestions": ["可选追问 1", "可选追问 2"],
                "note": "优先返回 JSON；如果确实难以组织 JSON，只输出自然语言回答，不要输出代码块和解释性元信息。",
            },
            "input": {
                "question": self._safe_text(question),
                "intent": local_response.intent,
                "grounding_hint_local_only": grounding,
                "local_controlled_answer": self._local_response_payload(local_response),
                "current_context_summary": self._ui_context_summary(ui_context),
                "allowed_facts": {
                    "evidence": self._evidence_snippets(evidence_package),
                    "knowledge": self._knowledge_snippets(local_response, knowledge_base),
                    "task_brief": self._limited_dict(task_brief),
                    "event_comparison": self._limited_dict(event_comparison),
                },
                "local_safety_refs": self._safety_rules(local_response),
            },
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def grounding_hint(
        self,
        *,
        question: str,
        local_response: CopilotResponse,
        ui_context: dict[str, Any] | None = None,
        evidence_package: dict[str, Any] | None = None,
    ) -> str:
        text = str(question or "")
        if local_response.intent == "unsupported":
            return "unsupported"
        if any(word in text for word in ("定位误差", "RTK 固定", "固定失败", "具体边界")):
            return "insufficient"
        if len(text.strip()) <= 6 and any(word in text for word in ("严重", "影响", "大吗")):
            return "clarification"
        if any(word in text for word in ("PPP", "高精度 GNSS", "电离层扰动为什么", "CORS 站网")):
            return "general"
        refs = {str(ref.get("id") or "") for ref in local_response.references}
        has_ev_or_ui = any(ref.startswith(("EV-", "UI-")) for ref in refs) or bool(evidence_package)
        has_kb_or_safe = any(ref.startswith(("KB-", "SAFE-", "HELP-")) for ref in refs)
        if has_ev_or_ui and has_kb_or_safe:
            return "mixed"
        if has_ev_or_ui:
            return "evidence"
        if has_kb_or_safe:
            return "knowledge"
        return GROUNDING_BY_INTENT.get(local_response.intent, "insufficient")

    @staticmethod
    def _local_response_payload(response: CopilotResponse) -> dict[str, Any]:
        return {
            "summary": CopilotNaturalPromptBuilder._sections_to_text(response.sections),
            "references": [
                {"type": ref.get("type"), "id": ref.get("id"), "title": ref.get("title")}
                for ref in response.references[:12]
            ],
            "available_actions": [
                {
                    "action_id": action.get("action_id"),
                    "label": action.get("label"),
                    "permission_level": action.get("permission_level"),
                    "enabled": action.get("enabled"),
                }
                for action in response.suggested_actions[:8]
            ],
            "limitations": [CopilotNaturalPromptBuilder._safe_text(item) for item in response.limitations[:6]],
        }

    @staticmethod
    def _sections_to_text(sections: list[dict[str, Any]]) -> str:
        lines: list[str] = []
        for item in sections[:6]:
            title = CopilotNaturalPromptBuilder._safe_text(item.get("title"), limit=80)
            content = CopilotNaturalPromptBuilder._safe_text(item.get("content"), limit=500)
            if title and content:
                lines.append(f"{title}：{content}")
            elif content:
                lines.append(content)
        return "\n".join(lines)[:1200]

    @staticmethod
    def _ui_context_summary(context: dict[str, Any] | None) -> dict[str, Any]:
        context = context or {}
        task = context.get("task") or {}
        selected = context.get("selected_object") or {}
        layer = context.get("active_layer") or {}
        time_scope = context.get("time_scope") or {}
        return {
            "page": context.get("page"),
            "task": {
                "name": task.get("name"),
                "status": task.get("status"),
                "station_count": task.get("station_count"),
                "station_event_count": task.get("station_event_count"),
                "regional_event_count": task.get("regional_event_count"),
            },
            "selected_object": {
                "type": selected.get("type"),
                "label": selected.get("label"),
                "risk_level": selected.get("risk_level"),
                "confidence": selected.get("confidence"),
                "station": selected.get("station"),
                "member_stations": selected.get("member_stations"),
            },
            "active_layer": {
                "layer_id": layer.get("layer_id"),
                "name": layer.get("name"),
                "available": layer.get("available"),
            },
            "time_scope": {
                "scope": time_scope.get("scope"),
                "label": time_scope.get("label"),
            },
            "visible_panel": context.get("visible_panel"),
        }

    @staticmethod
    def _evidence_snippets(package: dict[str, Any] | None) -> list[dict[str, Any]]:
        if not package:
            return []
        output: list[dict[str, Any]] = []
        for item in (package.get("evidence") or package.get("evidence_items") or [])[:5]:
            if not isinstance(item, dict):
                continue
            output.append(
                {
                    "evidence_id": item.get("evidence_id"),
                    "metric": item.get("metric"),
                    "station": item.get("station"),
                    "peak": item.get("peak"),
                    "threshold": item.get("threshold"),
                    "exceedance_ratio": item.get("exceedance_ratio"),
                    "weight": item.get("weight"),
                }
            )
        return output

    @staticmethod
    def _knowledge_snippets(response: CopilotResponse, knowledge_base: Any | None) -> list[dict[str, Any]]:
        snippets: list[dict[str, Any]] = []
        for ref in response.references:
            ref_id = str(ref.get("id") or "")
            if not ref_id.startswith(("KB-", "SAFE-", "HELP-")):
                continue
            entry = knowledge_base.get_by_id(ref_id) if knowledge_base is not None else None
            snippets.append(
                {
                    "id": ref_id,
                    "title": ref.get("title") or (entry.title if entry else ref_id),
                    "short_definition": getattr(entry, "short_definition", "") if entry else "",
                    "review_status": getattr(entry, "review_status", "approved") if entry else "approved",
                }
            )
        return snippets[:8]

    @staticmethod
    def _safety_rules(response: CopilotResponse) -> list[str]:
        ids = [str(ref.get("id")) for ref in response.references if str(ref.get("id") or "").startswith("SAFE-")]
        if "SAFE-006" not in ids:
            ids.append("SAFE-006")
        if "SAFE-009" not in ids:
            ids.append("SAFE-009")
        return list(dict.fromkeys(ids))[:6]

    @staticmethod
    def _limited_dict(data: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(data, dict):
            return None
        allowed = {
            "overall_summary",
            "comparison_summary",
            "priority_suggestion",
            "key_findings",
            "priority_events",
            "shared_limitations",
            "references",
        }
        return {key: value for key, value in data.items() if key in allowed}

    @staticmethod
    def _safe_text(value: Any, *, limit: int = 600) -> str:
        text = str(value or "")
        text = re.sub(r"\b(task_id|result_id|project_id)\b\s*[:=]?\s*[\w-]+", "", text, flags=re.I)
        text = re.sub(r"[A-Za-z]:\\[^\s，。；;]+", "", text)
        text = re.sub(r"(?i)api[_ -]?key\s*[:=]\s*\S+", "API Key 已隐藏", text)
        return text[:limit]
