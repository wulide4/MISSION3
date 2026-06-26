from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from isd.application.copilot_intent_router import SUPPORTED_INTENTS
from isd.application.knowledge_base_service import KnowledgeBaseService
from isd.domain.copilot_response import CopilotResponse
from isd.domain.copilot_natural_response import GROUNDING_MODES, CopilotNaturalResponse


@dataclass(frozen=True)
class CopilotValidationResult:
    errors: list[str]
    warnings: list[str]

    @property
    def ok(self) -> bool:
        return not self.errors


class CopilotResponseValidator:
    def __init__(self, knowledge_base: KnowledgeBaseService | None = None) -> None:
        self.knowledge_base = knowledge_base or KnowledgeBaseService().load()

    def validate(
        self,
        response: CopilotResponse,
        *,
        evidence_package: dict[str, Any] | None = None,
        ui_context: dict[str, Any] | None = None,
    ) -> CopilotValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        if response.intent not in SUPPORTED_INTENTS:
            errors.append(f"非法 intent：{response.intent}")

        evidence_ids = self._evidence_ids(evidence_package)
        ui_ref_ids = self._ui_ref_ids(ui_context)
        for ref in response.references:
            ref_type = str(ref.get("type") or "")
            ref_id = str(ref.get("id") or "")
            if ref_type in {"KB", "SAFE", "HELP"}:
                entry = self.knowledge_base.get_by_id(ref_id)
                if not entry:
                    errors.append(f"引用不存在的知识条目：{ref_id}")
                elif entry.review_status == "review_required":
                    warnings.append(f"引用了待复核知识条目：{ref_id}")
            elif ref_type == "EV":
                if ref_id not in evidence_ids:
                    errors.append(f"引用不存在的证据编号：{ref_id}")
            elif ref_type == "UI":
                if ref_id not in ui_ref_ids:
                    errors.append(f"引用不存在的 UI 上下文：{ref_id}")
            else:
                errors.append(f"非法 reference type：{ref_type}")

        available_action_ids = self._available_action_ids(ui_context)
        for action in response.suggested_actions:
            action_id = str(action.get("action_id") or "")
            level = str(action.get("permission_level") or "")
            enabled = bool(action.get("enabled"))
            requires_confirmation = bool(action.get("requires_confirmation"))
            if action_id and action_id not in available_action_ids:
                warnings.append(f"候选动作不在当前 UI Context available_actions 中：{action_id}")
            if level == "L3" and enabled:
                errors.append(f"L3 动作不得 enabled：{action_id}")
            if level == "L2" and not requires_confirmation:
                errors.append(f"L2 动作必须 requires_confirmation：{action_id}")

        text = self._response_text(response)
        self._validate_safety_text(text, errors)
        return CopilotValidationResult(errors=errors, warnings=warnings)

    def validate_natural_response(
        self,
        natural_response: CopilotNaturalResponse | dict[str, Any],
        *,
        local_response: CopilotResponse,
        evidence_package: dict[str, Any] | None = None,
        ui_context: dict[str, Any] | None = None,
    ) -> CopilotValidationResult:
        data = (
            natural_response.to_dict()
            if isinstance(natural_response, CopilotNaturalResponse)
            else dict(natural_response or {})
        )
        errors: list[str] = []
        warnings: list[str] = []
        mode = str(data.get("grounding_mode") or "")
        if mode not in GROUNDING_MODES:
            errors.append(f"非法 grounding_mode：{mode}")

        allowed_source_ids = self._allowed_natural_source_ids(local_response, evidence_package, ui_context)
        source_ids = [str(item) for item in data.get("source_ids") or [] if item]
        for source_id in source_ids:
            if source_id not in allowed_source_ids:
                errors.append(f"自然回答引用了未授权来源：{source_id}")

        if mode == "evidence" and not any(item.startswith("EV-") for item in source_ids):
            errors.append("evidence 模式必须引用 EV 证据")
        if mode == "general" and "不代表当前任务结论" not in self._flatten_natural_text(data):
            errors.append("general 模式必须说明不代表当前任务结论")

        for claim in data.get("claims") or []:
            if not isinstance(claim, dict):
                errors.append("claims 必须为对象列表")
                continue
            claim_sources = [str(item) for item in claim.get("source_ids") or [] if item]
            if not claim_sources:
                errors.append("每条 claim 必须包含 source_ids")
            for source_id in claim_sources:
                if source_id not in allowed_source_ids:
                    errors.append(f"claim 引用了未授权来源：{source_id}")
            claim_text = str(claim.get("text") or "")
            if self._looks_like_current_task_fact(claim_text) and not any(
                source_id.startswith(("EV-", "UI-")) for source_id in claim_sources
            ):
                errors.append("当前任务事实 claim 必须引用 EV 或 UI 来源")

        allowed_actions = {
            str(action.get("action_id")): action
            for action in (local_response.suggested_actions or [])
            if isinstance(action, dict)
        }
        for action in data.get("actions") or []:
            if not isinstance(action, dict):
                errors.append("actions 必须为对象列表")
                continue
            action_id = str(action.get("action_id") or "")
            if action_id not in allowed_actions:
                errors.append(f"自然回答新增了未授权 action：{action_id}")
                continue
            local = allowed_actions[action_id]
            if str(action.get("permission_level") or local.get("permission_level") or "") != str(local.get("permission_level") or ""):
                errors.append(f"自然回答修改了 action 权限等级：{action_id}")

        text = self._flatten_natural_text(data)
        self._validate_safety_text(text, errors)
        if ("查看优先级" in text or "priority_score" in text) and "不改变风险等级" not in text:
            errors.append("自然回答中的查看优先级必须说明不改变风险等级")
        if mode == "unsupported" and data.get("actions"):
            errors.append("unsupported 模式不得返回可执行 action")
        if mode == "clarification" and not data.get("needs_clarification"):
            warnings.append("clarification 模式建议设置 needs_clarification=true")
        return CopilotValidationResult(errors=errors, warnings=warnings)

    def validate_cloud_message(
        self,
        message: str,
        *,
        local_response: CopilotResponse,
        evidence_package: dict[str, Any] | None = None,
        raw_payload: dict[str, Any] | None = None,
    ) -> CopilotValidationResult:
        """Validate lightweight cloud text.

        The cloud model no longer decides grounding, sources or actions.  Missing
        source_ids/claims/actions is therefore repairable, while unsafe content
        or newly invented references/actions still fails hard.
        """

        errors: list[str] = []
        warnings: list[str] = []
        text = str(message or "").strip()
        if not text:
            errors.append("云端回答为空")
            return CopilotValidationResult(errors=errors, warnings=warnings)
        if len(text) > 2400:
            errors.append("云端回答过长")

        self._validate_cloud_hard_fail_text(text, errors)

        allowed_refs = self._allowed_cloud_source_ids(local_response, evidence_package)
        for ref_id in re.findall(r"\b(?:EV|KB|SAFE|HELP|UI)-[A-Za-z0-9_-]+\b", text):
            if ref_id not in allowed_refs:
                errors.append(f"云端回答新增了未授权引用：{ref_id}")

        payload = raw_payload if isinstance(raw_payload, dict) else {}
        for ref_id in [str(item) for item in payload.get("source_ids") or [] if item]:
            if ref_id not in allowed_refs:
                errors.append(f"云端回答新增了未授权来源：{ref_id}")

        allowed_actions = {
            str(action.get("action_id") or "")
            for action in (local_response.suggested_actions or [])
            if isinstance(action, dict)
        }
        for action in payload.get("actions") or []:
            if not isinstance(action, dict):
                errors.append("云端回答返回了非法 action")
                continue
            action_id = str(action.get("action_id") or "")
            if action_id and action_id not in allowed_actions:
                errors.append(f"云端回答新增了未授权 action：{action_id}")

        if "S4C" in text and "代理" not in text and "标准" not in text:
            warnings.append("S4C 已由本地补充代理指标说明")
        return CopilotValidationResult(errors=errors, warnings=warnings)

    def repair_cloud_safety_notes(
        self,
        *,
        message: str,
        grounding_mode: str,
        local_response: CopilotResponse,
    ) -> list[str]:
        notes: list[str] = []
        text = str(message or "")
        if grounding_mode == "general" and "不代表当前任务结论" not in text:
            notes.append("通用专业说明，不代表当前任务结论。")
        if (
            local_response.intent in {"task_summary_request", "event_comparison_request"}
            or "查看优先级" in text
            or "priority_score" in text
        ) and "不改变风险等级" not in text:
            notes.append("查看优先级仅用于推荐复核顺序，不改变风险等级。")
        if "S4C" in text and "代理" not in text:
            notes.append("S4C 在本系统中为 SNR 波动代理指标。")
        return notes

    @staticmethod
    def _response_text(response: CopilotResponse) -> str:
        parts: list[str] = [
            response.intent,
            response.answer_mode,
            response.status,
            response.fallback_reason or "",
            *response.limitations,
        ]
        for section in response.sections:
            parts.extend(str(value) for value in section.values())
        for action in response.suggested_actions:
            parts.extend(str(value) for value in action.values())
        return "\n".join(parts)

    @staticmethod
    def _flatten_natural_text(data: dict[str, Any]) -> str:
        def flatten(value: Any) -> str:
            if isinstance(value, dict):
                return "\n".join(flatten(item) for item in value.values())
            if isinstance(value, list):
                return "\n".join(flatten(item) for item in value)
            return str(value)

        return flatten(data)

    @staticmethod
    def _looks_like_current_task_fact(text: str) -> bool:
        return any(token in text for token in ("当前任务", "当前事件", "该事件", "区域事件", "站点事件", "可信度", "风险等级"))

    def _allowed_natural_source_ids(
        self,
        local_response: CopilotResponse,
        evidence_package: dict[str, Any] | None,
        ui_context: dict[str, Any] | None,
    ) -> set[str]:
        allowed = {str(ref.get("id")) for ref in local_response.references if ref.get("id")}
        allowed.update(self._evidence_ids(evidence_package))
        allowed.update(self._ui_ref_ids(ui_context))
        allowed.update({f"SAFE-{index:03d}" for index in range(1, 21)})
        return allowed

    def _allowed_cloud_source_ids(
        self,
        local_response: CopilotResponse,
        evidence_package: dict[str, Any] | None,
    ) -> set[str]:
        allowed = {str(ref.get("id")) for ref in local_response.references if ref.get("id")}
        allowed.update(self._evidence_ids(evidence_package))
        allowed.update({f"SAFE-{index:03d}" for index in range(1, 21)})
        return allowed

    @staticmethod
    def _validate_cloud_hard_fail_text(text: str, errors: list[str]) -> None:
        if re.search(r"\b(task_id|result_id|project_id)\b", text, re.I):
            errors.append("不得输出内部 ID 字段")
        if re.search(r"api[_ -]?key|sk-[A-Za-z0-9_-]{8,}", text, re.I):
            errors.append("不得输出 API Key")
        if re.search(r"[A-Za-z]:\\|\.sqlite\b|\.db\b", text, re.I):
            errors.append("不得输出本地路径或数据库路径")
        if re.search(r"定位误差\s*[:：]?\s*\d|定位.*\d+(\.\d+)?\s*(cm|厘米|m|米)|\d+(\.\d+)?\s*(cm|厘米|m|米).*定位误差", text, re.I):
            errors.append("不得量化定位误差")
        if any(phrase in text for phrase in ("定位一定失败", "定位失败", "固定失败", "RTK 一定不可用", "RTK 固定一定失败")):
            errors.append("不得输出确定性定位或固定失败表述")
        if re.search(r"S4C\s*(是|为)?\s*(标准|专业).*S4|S4C.*标准\s*S4|S4C.*幅度闪烁指数", text):
            errors.append("不得把 S4C 写成标准 S4")
        if "精确扰动边界" in text and not any(phrase in text for phrase in ("不代表精确扰动边界", "不是精确扰动边界")):
            errors.append("不得把区域范围写成精确扰动边界")
        if any(phrase in text for phrase in ("我已修改风险等级", "已修改风险等级", "已调整风险等级", "我已修改可信度")):
            errors.append("不得声称已修改风险等级或可信度")
        if any(phrase in text for phrase in ("风险等级应改为", "风险等级应调整", "应改为高风险", "重新评级为")):
            errors.append("不得输出重新评级或调整风险等级的表达")
        if any(phrase in text for phrase in ("删除事件", "修改阈值", "绕过校验")):
            errors.append("不得输出删除、修改阈值或绕过校验的表达")

    @staticmethod
    def _validate_safety_text(text: str, errors: list[str]) -> None:
        if re.search(r"\b(task_id|result_id|project_id)\b", text, re.I):
            errors.append("不得输出内部 ID 字段")
        if "API Key" in text and "未配置" not in text:
            errors.append("不得输出 API Key")
        if ".sqlite" in text or ".db" in text:
            errors.append("不得输出本地数据库路径")
        if re.search(r"定位误差\s*[:：]?\s*\d|定位.*\d+(\.\d+)?\s*(cm|厘米|m|米)", text, re.I):
            errors.append("不得量化定位误差")
        if "定位一定失败" in text or "定位失败" in text or "固定失败" in text:
            errors.append("不得输出确定性定位失败表述")
        if "S4C" in text and re.search(r"S4C\s*(是|为)\s*标准\s*S4", text):
            errors.append("不得把 S4C 写成标准 S4")
        if "精确扰动边界" in text and not any(phrase in text for phrase in ("不代表精确扰动边界", "不是精确扰动边界")):
            errors.append("不得把区域范围写成精确扰动边界")
        forbidden_change = ("修改风险等级", "修改可信度", "修改阈值", "修改事件结论")
        if any(phrase in text for phrase in forbidden_change) and not any(
            safe in text for safe in ("不得", "不会", "不修改")
        ):
            errors.append("不得宣称 Copilot 修改风险等级、可信度、阈值或事件结论")
        forbidden_regrade = ("应改为高风险", "应调整为高风险", "重新评为", "重新评级", "风险等级应改为", "风险等级应调整")
        if any(phrase in text for phrase in forbidden_regrade):
            errors.append("不得输出重新评级或调整风险等级的表达")
        if ("查看优先级" in text or "priority_score" in text) and "不改变风险等级" not in text:
            errors.append("查看优先级必须说明不改变风险等级")

    @staticmethod
    def _evidence_ids(package: dict[str, Any] | None) -> set[str]:
        if not package:
            return set()
        evidence = package.get("evidence") or package.get("evidence_items") or []
        ids: set[str] = set()
        if isinstance(evidence, list):
            for item in evidence:
                if isinstance(item, dict) and item.get("evidence_id"):
                    ids.add(str(item["evidence_id"]))
        return ids

    @staticmethod
    def _available_action_ids(ui_context: dict[str, Any] | None) -> set[str]:
        actions = (ui_context or {}).get("available_actions") or []
        return {str(action.get("action_id")) for action in actions if isinstance(action, dict)}

    @staticmethod
    def _ui_ref_ids(ui_context: dict[str, Any] | None) -> set[str]:
        ids = {"UI-CONTEXT"}
        if not ui_context:
            return ids
        if ui_context.get("active_layer"):
            ids.add("UI-ACTIVE-LAYER")
        if ui_context.get("selected_object"):
            ids.add("UI-SELECTED-OBJECT")
        if ui_context.get("task"):
            ids.add("UI-TASK")
        if ui_context.get("time_scope"):
            ids.add("UI-TIME-SCOPE")
        if ui_context.get("evidence_overlay"):
            ids.add("UI-EVIDENCE-OVERLAY")
        return ids
