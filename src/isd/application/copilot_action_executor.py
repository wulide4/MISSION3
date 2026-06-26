from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from isd.application.copilot_action_registry import CopilotActionRegistry
from isd.application.ui_context_service import UIContextService
from isd.domain.copilot_response import CopilotResponse
from isd.domain.ui_context import UIContextPackage


@dataclass(frozen=True)
class ActionExecutionResult:
    success: bool
    message: str
    action_id: str
    executed: bool
    reason: str | None = None


class CopilotActionExecutor:
    """Execute a tiny whitelist of read-only Copilot navigation actions.

    The executor never writes data, starts analysis, exports reports, calls
    cloud models, or mutates scientific results. It only calls UI wrapper
    methods exposed by ProjectWorkspacePage.
    """

    EXECUTABLE_L1_ACTIONS = {
        "workspace.evidence.open_table",
        "workspace.evidence.open_chart",
        "workspace.evidence.open_package",
        "workspace.evidence_package.open",
        "workspace.event.summary",
        "workspace.interpretation.open",
        "workspace.layer.switch",
    }

    BLOCKED_ACTIONS = {
        "workspace.report.open",
        "workspace.data.manage",
        "workspace.data.download",
        "workspace.analysis.start_dialog",
        "workspace.analysis.reanalysis_dialog",
        "task_center.create_task",
    }

    def __init__(
        self,
        workspace: Any,
        *,
        registry: CopilotActionRegistry | None = None,
        context_service: UIContextService | None = None,
    ) -> None:
        self.workspace = workspace
        self.registry = registry or CopilotActionRegistry()
        self.context_service = context_service or UIContextService()

    def can_execute(
        self,
        action: dict[str, Any],
        ui_context: UIContextPackage | dict[str, Any] | None,
        response: CopilotResponse,
        *,
        current_ui_context: UIContextPackage | dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        action_id = str(action.get("action_id") or "")
        if not action_id:
            return False, "缺少 action_id，无法执行。"
        if action_id in self.BLOCKED_ACTIONS:
            return False, "该操作不属于只读导航范围。"
        registered = self.registry.get(action_id)
        if registered is None:
            return False, "未知操作，已拒绝执行。"
        if action_id not in self.EXECUTABLE_L1_ACTIONS:
            return False, "该操作未进入只读导航白名单。"
        if not self._action_in_response(action_id, response):
            return False, "该操作不是当前回答生成的候选操作。"
        permission = str(action.get("permission_level") or registered.permission_level or "")
        if permission != "L1":
            return False, "该操作需要用户确认，当前不会自动执行。"
        if bool(action.get("requires_confirmation") or registered.requires_confirmation):
            return False, "该操作需要用户确认，当前不会自动执行。"
        if action.get("enabled") is False:
            return False, str(action.get("disabled_reason") or "该操作当前不可用。")

        original_context = self._context_dict(ui_context)
        fresh_context = self._context_dict(current_ui_context) if current_ui_context is not None else self._current_context()
        if self._context_signature(original_context, action_id, action) != self._context_signature(
            fresh_context,
            action_id,
            action,
        ):
            return False, "当前界面状态已变化，请重新提问后再执行。"
        if not self._action_available_in_context(action_id, fresh_context):
            if not self._can_safely_infer_from_context(action_id, fresh_context):
                return False, "当前界面上下文不满足该操作的前置条件。"
        if action_id == "workspace.layer.switch":
            target_layer = str((action.get("params") or {}).get("target_layer") or "")
            if not target_layer:
                return False, "切换图层需要 target_layer 参数。"
        return True, ""

    def execute(
        self,
        action: dict[str, Any],
        ui_context: UIContextPackage | dict[str, Any] | None,
        response: CopilotResponse,
        *,
        current_ui_context: UIContextPackage | dict[str, Any] | None = None,
    ) -> ActionExecutionResult:
        action_id = str(action.get("action_id") or "")
        allowed, reason = self.can_execute(action, ui_context, response, current_ui_context=current_ui_context)
        if not allowed:
            return ActionExecutionResult(False, reason, action_id, False, reason)
        params = dict(action.get("params") or {})
        method_name, call_kwargs = self._method_for(action_id, params)
        method = getattr(self.workspace, method_name, None)
        if method is None:
            reason = f"当前工作区未提供 {method_name} 入口。"
            return ActionExecutionResult(False, reason, action_id, False, reason)
        try:
            raw_result = method(**call_kwargs)
        except TypeError:
            raw_result = method()
        except Exception as exc:  # noqa: BLE001
            reason = f"操作执行失败：{exc}"
            return ActionExecutionResult(False, reason, action_id, False, reason)
        success, message = self._normalize_workspace_result(raw_result, action_id)
        return ActionExecutionResult(success, message, action_id, success, None if success else message)

    def _current_context(self) -> dict[str, Any]:
        return self.context_service.build_from_workspace(self.workspace).to_dict()

    @staticmethod
    def _context_dict(context: UIContextPackage | dict[str, Any] | None) -> dict[str, Any]:
        if isinstance(context, UIContextPackage):
            return context.to_dict()
        return dict(context or {})

    @staticmethod
    def _action_in_response(action_id: str, response: CopilotResponse) -> bool:
        return any(
            isinstance(item, dict) and str(item.get("action_id") or "") == action_id
            for item in (response.suggested_actions or [])
        )

    @staticmethod
    def _action_available_in_context(action_id: str, context: dict[str, Any]) -> bool:
        return any(
            isinstance(item, dict) and str(item.get("action_id") or "") == action_id
            for item in (context.get("available_actions") or [])
        )

    @staticmethod
    def _can_safely_infer_from_context(action_id: str, context: dict[str, Any]) -> bool:
        selected = context.get("selected_object") or {}
        layer = context.get("active_layer") or {}
        if action_id in {
            "workspace.evidence.open_table",
            "workspace.evidence.open_chart",
            "workspace.evidence.open_package",
            "workspace.evidence_package.open",
            "workspace.event.summary",
            "workspace.interpretation.open",
        }:
            return bool(selected)
        if action_id == "workspace.layer.switch":
            return bool(layer)
        return False

    @staticmethod
    def _context_signature(context: dict[str, Any], action_id: str, action: dict[str, Any]) -> str:
        task = context.get("task") or {}
        selected = context.get("selected_object") or {}
        relevant: dict[str, Any] = {
            "task_name": task.get("name"),
        }
        if action_id == "workspace.layer.switch":
            relevant["target_layer"] = (action.get("params") or {}).get("target_layer")
            return json.dumps(relevant, ensure_ascii=False, sort_keys=True, default=str)
        relevant["selected_object"] = {
            "label": selected.get("label"),
            "type": selected.get("type"),
            "start_time": selected.get("start_time"),
            "end_time": selected.get("end_time"),
            "station": selected.get("station"),
            "member_stations": selected.get("member_stations"),
        }
        time_scope = context.get("time_scope") or {}
        relevant["time_scope"] = {
            "scope": time_scope.get("scope"),
            "label": time_scope.get("label"),
        }
        return json.dumps(relevant, ensure_ascii=False, sort_keys=True, default=str)

    @staticmethod
    def _method_for(action_id: str, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if action_id == "workspace.evidence.open_table":
            return "open_selected_event_evidence_table", {}
        if action_id == "workspace.evidence.open_chart":
            return "open_selected_event_metric_curve", {
                "metric": params.get("metric"),
                "station": params.get("station"),
            }
        if action_id in {"workspace.evidence.open_package", "workspace.evidence_package.open"}:
            return "open_selected_event_evidence_package", {}
        if action_id == "workspace.event.summary":
            return "open_selected_event_summary", {}
        if action_id == "workspace.interpretation.open":
            return "open_selected_event_interpretation", {}
        if action_id == "workspace.layer.switch":
            return "switch_workspace_layer", {"layer_id": params.get("target_layer")}
        return "", {}

    @staticmethod
    def _normalize_workspace_result(raw_result: Any, action_id: str) -> tuple[bool, str]:
        if isinstance(raw_result, dict):
            return bool(raw_result.get("success")), str(raw_result.get("message") or "")
        if isinstance(raw_result, tuple) and raw_result:
            success = bool(raw_result[0])
            message = str(raw_result[1]) if len(raw_result) > 1 else ""
            return success, message
        if isinstance(raw_result, bool):
            return raw_result, "操作已完成。" if raw_result else "操作未完成。"
        messages = {
            "workspace.evidence.open_table": "已打开证据表。",
            "workspace.evidence.open_chart": "已打开指标曲线。",
            "workspace.evidence.open_package": "已打开证据包。",
            "workspace.evidence_package.open": "已打开证据包。",
            "workspace.event.summary": "已打开事件摘要。",
            "workspace.interpretation.open": "已打开智能解读。",
            "workspace.layer.switch": "已切换空间图层。",
        }
        return True, messages.get(action_id, "操作已完成。")
