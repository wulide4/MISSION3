from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from isd.domain.ui_context import UIContextPackage


SCHEMA_VERSION = "1.0"


class UIContextService:
    """Build read-only UI context packages from task center or workspace state.

    The service intentionally does not query SQLite, call algorithms, execute
    UI actions, or mutate UI widgets. It only normalizes already-available UI
    state into a structured package.
    """

    def build_task_center_context(
        self,
        *,
        selected_task: Mapping[str, Any] | None = None,
        filters: Mapping[str, Any] | None = None,
        search_text: str | None = None,
        task_count: int | None = None,
        generated_at: str | None = None,
    ) -> UIContextPackage:
        task = self._task_summary(selected_task) if selected_task else None
        actions = [
            self._action("task_center.create_task", "新建任务", "L2"),
            self._action("task_center.refresh", "刷新任务列表", "L1"),
        ]
        if task:
            actions.append(self._action("task_center.open_task", "打开任务", "L1"))
            state = str(task.get("state") or task.get("status") or "")
            has_results = bool(task.get("has_results") or task.get("station_event_count") or task.get("regional_event_count"))
            has_data = bool(task.get("station_count") or task.get("file_count") or task.get("obs_file_count"))
            if has_results:
                actions.append(self._action("workspace.report.open", "生成报告", "L1"))
            elif has_data and state not in {"RUNNING", "运行中"}:
                actions.append(self._action("workspace.analysis.start_dialog", "开始分析", "L2"))
            else:
                actions.append(self._action("workspace.data.manage", "添加数据", "L1"))
        return UIContextPackage(
            schema_version=SCHEMA_VERSION,
            page="task_center",
            task=task,
            selected_object={"type": "task", "name": task.get("name")} if task else None,
            active_layer=None,
            time_scope=None,
            visible_panel="task_center",
            evidence_overlay=None,
            available_actions=actions,
            limitations=[
                "UI Context 仅描述当前界面状态和可用入口，不执行任何动作。",
                "任务中心上下文不包含事件证据或空间图层细节。",
            ],
            generated_at=generated_at or self._now(),
        )

    def build_workspace_context(
        self,
        *,
        task: Mapping[str, Any] | None = None,
        selected_event: Mapping[str, Any] | None = None,
        active_layer: Mapping[str, Any] | None = None,
        time_scope: Mapping[str, Any] | None = None,
        visible_panel: str | None = None,
        evidence_overlay: Mapping[str, Any] | None = None,
        generated_at: str | None = None,
    ) -> UIContextPackage:
        task_summary = self._task_summary(task) if task else None
        selected_object = self._selected_object(selected_event)
        layer = self._active_layer(active_layer)
        overlay = self._evidence_overlay(evidence_overlay)
        actions = self._workspace_actions(task_summary, selected_object, layer, overlay)
        limitations = [
            "UI Context 仅描述当前界面状态和可用入口，不执行任何动作。",
            "UI Context 不修改事件结论、风险等级、可信度、阈值或证据项。",
            "空间图层说明应结合 Knowledge Base 和 LayerInspector 限制使用。",
        ]
        if layer and not layer.get("available", True):
            reason = layer.get("unavailable_reason") or "当前图层不可用。"
            limitations.append(str(reason))
        return UIContextPackage(
            schema_version=SCHEMA_VERSION,
            page="project_workspace",
            task=task_summary,
            selected_object=selected_object,
            active_layer=layer,
            time_scope=dict(time_scope or {"scope": "full_day", "label": "全日"}),
            visible_panel=visible_panel or self._infer_visible_panel(selected_object, layer),
            evidence_overlay=overlay,
            available_actions=actions,
            limitations=limitations,
            generated_at=generated_at or self._now(),
        )

    def build_from_workspace(self, workspace: Any, *, generated_at: str | None = None) -> UIContextPackage:
        """Best-effort adapter for the existing ProjectWorkspacePage instance.

        The adapter uses getattr only and tolerates missing attributes so it can
        be tested with simple fake objects and does not require PySide startup.
        """

        selected_event = self._safe_getattr(workspace, "_selected_event", None)
        task = {
            "name": self._safe_getattr(workspace, "project_name", None)
            or self._safe_getattr(workspace, "_project_name", None)
            or self._safe_mapping_get(self._safe_getattr(workspace, "project", None), "name"),
            "status": self._safe_getattr(workspace, "_task_status_label", None)
            or self._safe_mapping_get(self._safe_getattr(workspace, "_task_summary", None), "status"),
            "station_count": len(self._safe_getattr(workspace, "_stations", []) or []),
            "station_event_count": len(
                self._safe_getattr(workspace, "_station_events", None)
                or self._safe_getattr(workspace, "_events", [])
                or []
            ),
            "regional_event_count": len(self._safe_getattr(workspace, "_regional_events", []) or []),
        }
        layers = self._safe_getattr(workspace, "_layers", {}) or {}
        active_layer_id = self._safe_getattr(workspace, "_active_layer_id", None)
        active_layer = self._layer_from_collection(layers, active_layer_id)
        time_scope = self._safe_getattr(workspace, "_active_layer_time_info", None)
        overlay_widget = self._safe_getattr(workspace, "_evidence_overlay", None)
        overlay = self._overlay_from_widget(overlay_widget)
        visible_panel = self._safe_getattr(workspace, "_current_context_panel", None)
        return self.build_workspace_context(
            task=task,
            selected_event=selected_event,
            active_layer=active_layer,
            time_scope=time_scope if isinstance(time_scope, Mapping) else None,
            visible_panel=visible_panel if isinstance(visible_panel, str) else None,
            evidence_overlay=overlay,
            generated_at=generated_at,
        )

    @staticmethod
    def _task_summary(task: Mapping[str, Any] | None) -> dict[str, Any]:
        if not task:
            return {}
        allowed_keys = {
            "name",
            "status",
            "state",
            "station_count",
            "file_count",
            "obs_file_count",
            "station_event_count",
            "regional_event_count",
            "highest_risk",
            "average_confidence",
            "has_results",
        }
        return {key: task.get(key) for key in allowed_keys if key in task and task.get(key) is not None}

    @staticmethod
    def _selected_object(event: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if not event:
            return None
        event_type = str(event.get("event_type") or event.get("type") or "event")
        return {
            "type": event_type,
            "label": event.get("label") or event.get("summary") or event.get("station_code") or event.get("name"),
            "risk_level": event.get("risk_level"),
            "confidence": event.get("confidence") or event.get("confidence_score"),
            "start_time": event.get("start_time") or event.get("start_at"),
            "end_time": event.get("end_time") or event.get("end_at"),
            "station": event.get("station_code") or event.get("station"),
            "member_stations": event.get("member_stations") or event.get("supporting_stations"),
            "trigger_metrics": event.get("trigger_metrics"),
        }

    @staticmethod
    def _active_layer(layer: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if not layer:
            return None
        return {
            "layer_id": layer.get("layer_id") or layer.get("id"),
            "name": layer.get("name"),
            "visible": layer.get("visible"),
            "available": layer.get("available"),
            "unavailable_reason": layer.get("unavailable_reason"),
            "layer_type": layer.get("layer_type"),
            "aggregation": layer.get("aggregation"),
            "unit": layer.get("unit"),
            "legend": layer.get("legend"),
        }

    @staticmethod
    def _evidence_overlay(overlay: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if not overlay:
            return {"visible": False}
        return {
            "visible": bool(overlay.get("visible")),
            "active_tab": overlay.get("active_tab"),
            "event_label": overlay.get("event_label"),
            "height": overlay.get("height"),
        }

    def _workspace_actions(
        self,
        task: Mapping[str, Any] | None,
        selected_object: Mapping[str, Any] | None,
        active_layer: Mapping[str, Any] | None,
        evidence_overlay: Mapping[str, Any] | None,
    ) -> list[dict[str, Any]]:
        actions = [
            self._action("workspace.back_to_task_center", "返回任务中心", "L1"),
            self._action("workspace.more.open", "打开更多菜单", "L1"),
        ]
        status = str((task or {}).get("status") or (task or {}).get("state") or "")
        has_results = bool((task or {}).get("has_results") or (task or {}).get("station_event_count") or (task or {}).get("regional_event_count"))
        has_data = bool((task or {}).get("station_count") or (task or {}).get("file_count") or (task or {}).get("obs_file_count"))
        if "运行" in status or status.upper() == "RUNNING":
            actions.append(self._action("workspace.run.open", "查看运行", "L1"))
        elif not has_data:
            actions.append(self._action("workspace.data.manage", "添加数据", "L1"))
        else:
            actions.append(self._action("workspace.analysis.reanalysis_dialog", "重新分析", "L2"))
        if has_results:
            actions.append(self._action("workspace.report.open", "生成报告", "L1"))
        if selected_object:
            actions.extend(
                [
                    self._action("workspace.evidence.open_table", "查看证据表", "L1"),
                    self._action("workspace.evidence.open_chart", "查看指标曲线", "L1"),
                    self._action("workspace.event.summary", "生成事件摘要", "L1"),
                    self._action("workspace.interpretation.open", "打开智能解读", "L1"),
                ]
            )
            if evidence_overlay and evidence_overlay.get("visible"):
                actions.append(self._action("workspace.evidence.close", "收起证据浮层", "L1"))
        if active_layer:
            actions.append(self._action("workspace.layer.switch", "切换空间图层", "L1"))
        return actions

    def _infer_visible_panel(
        self,
        selected_object: Mapping[str, Any] | None,
        active_layer: Mapping[str, Any] | None,
    ) -> str:
        if selected_object:
            return "event_inspector"
        if active_layer and active_layer.get("layer_id") in {"roti_station_stat", "dixsg_grid", "ipp_points", "observation_support"}:
            return "layer_inspector"
        return "result_overview"

    @staticmethod
    def _action(action_id: str, label: str, permission_level: str) -> dict[str, Any]:
        return {
            "action_id": action_id,
            "label": label,
            "permission_level": permission_level,
            "executable": False,
            "description": "仅返回可用动作，不在 UI Context 阶段执行。",
        }

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _safe_getattr(obj: Any, name: str, default: Any = None) -> Any:
        try:
            return getattr(obj, name, default)
        except Exception:
            return default

    @staticmethod
    def _safe_mapping_get(obj: Any, key: str) -> Any:
        if isinstance(obj, Mapping):
            return obj.get(key)
        return None

    def _layer_from_collection(self, layers: Any, active_layer_id: str | None) -> dict[str, Any] | None:
        if not active_layer_id:
            return None
        layer = layers.get(active_layer_id) if isinstance(layers, Mapping) else None
        if layer is None:
            return {"layer_id": active_layer_id, "name": active_layer_id}
        if isinstance(layer, Mapping):
            return dict(layer)
        return {
            "layer_id": self._safe_getattr(layer, "layer_id", active_layer_id),
            "name": self._safe_getattr(layer, "name", active_layer_id),
            "visible": self._safe_getattr(layer, "visible", None),
            "available": self._safe_getattr(layer, "available", None),
            "unavailable_reason": self._safe_getattr(layer, "unavailable_reason", None),
            "layer_type": self._safe_getattr(layer, "layer_type", None),
            "aggregation": self._safe_getattr(layer, "aggregation", None),
            "unit": self._safe_getattr(layer, "unit", None),
            "legend": self._safe_getattr(layer, "legend", None),
        }

    def _overlay_from_widget(self, overlay: Any) -> dict[str, Any]:
        if overlay is None:
            return {"visible": False}
        visible = False
        if hasattr(overlay, "isVisible"):
            try:
                visible = bool(overlay.isVisible())
            except Exception:
                visible = False
        active_tab = self._safe_getattr(overlay, "active_tab", None)
        event_label = self._safe_getattr(overlay, "event_label", None)
        height = None
        if hasattr(overlay, "height"):
            try:
                height = int(overlay.height())
            except Exception:
                height = None
        return {"visible": visible, "active_tab": active_tab, "event_label": event_label, "height": height}
