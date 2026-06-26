from __future__ import annotations

from dataclasses import dataclass

from isd.application.ui_context_service import UIContextService


def test_task_center_context_lists_navigation_actions() -> None:
    package = UIContextService().build_task_center_context(
        selected_task={
            "name": "0620",
            "status": "已完成",
            "station_count": 8,
            "file_count": 28,
            "station_event_count": 93,
            "regional_event_count": 0,
            "has_results": True,
        },
        task_count=3,
        generated_at="2026-06-22T00:00:00+00:00",
    )

    payload = package.to_dict()
    assert payload["schema_version"] == "1.0"
    assert payload["page"] == "task_center"
    assert payload["task"]["name"] == "0620"
    assert payload["selected_object"]["type"] == "task"
    action_ids = {item["action_id"] for item in payload["available_actions"]}
    assert "task_center.open_task" in action_ids
    assert "workspace.report.open" in action_ids
    assert all(item["executable"] is False for item in payload["available_actions"])


def test_workspace_context_for_selected_event_exposes_evidence_actions() -> None:
    package = UIContextService().build_workspace_context(
        task={
            "name": "0621",
            "status": "已完成",
            "station_count": 17,
            "station_event_count": 233,
            "regional_event_count": 3,
            "has_results": True,
        },
        selected_event={
            "event_type": "regional_event",
            "risk_level": "中风险",
            "confidence": 0.85,
            "start_time": "09:46",
            "end_time": "10:41",
            "member_stations": ["SHAO", "WUHN"],
            "trigger_metrics": ["IAATR", "ROTI"],
        },
        active_layer={
            "layer_id": "roti_station_stat",
            "name": "ROTI 测站统计",
            "available": True,
            "visible": True,
            "aggregation": "事件窗口 P95",
            "unit": "TECU/min",
        },
        time_scope={"scope": "selected_event", "label": "当前事件 09:46—10:41"},
        evidence_overlay={"visible": True, "active_tab": "指标曲线", "height": 420},
        generated_at="2026-06-22T00:00:00+00:00",
    )

    payload = package.to_dict()
    assert payload["page"] == "project_workspace"
    assert payload["selected_object"]["type"] == "regional_event"
    assert payload["active_layer"]["layer_id"] == "roti_station_stat"
    assert payload["time_scope"]["scope"] == "selected_event"
    assert payload["visible_panel"] == "event_inspector"
    assert payload["evidence_overlay"]["visible"] is True
    action_ids = {item["action_id"] for item in payload["available_actions"]}
    assert "workspace.evidence.open_table" in action_ids
    assert "workspace.evidence.open_chart" in action_ids
    assert "workspace.evidence.close" in action_ids
    assert "workspace.interpretation.open" in action_ids


def test_workspace_context_for_thematic_layer_infers_layer_inspector() -> None:
    package = UIContextService().build_workspace_context(
        task={"name": "0620", "status": "已完成", "station_count": 8},
        active_layer={
            "layer_id": "dixsg_grid",
            "name": "DIXSG 网格",
            "available": False,
            "unavailable_reason": "当前任务未保存 DIXSG 网格结果。",
        },
        generated_at="2026-06-22T00:00:00+00:00",
    )

    payload = package.to_dict()
    assert payload["visible_panel"] == "layer_inspector"
    assert payload["active_layer"]["available"] is False
    assert "当前任务未保存 DIXSG 网格结果。" in payload["limitations"]


@dataclass
class _Layer:
    layer_id: str
    name: str
    visible: bool
    available: bool
    aggregation: str
    unit: str


class _Overlay:
    active_tab = "证据表"
    event_label = "SVTL 00:36—00:43"

    def isVisible(self) -> bool:
        return True

    def height(self) -> int:
        return 320


class _Workspace:
    project_name = "0620"
    _task_status_label = "已完成"
    _stations = [{"station_code": "SVTL"}]
    _events = [{"station_code": "SVTL"}]
    _regional_events = []
    _selected_event = {
        "event_type": "station_event",
        "station_code": "SVTL",
        "risk_level": "中风险",
        "confidence": 0.7,
        "trigger_metrics": ["S4C", "ROTI"],
    }
    _active_layer_id = "ipp_points"
    _layers = {
        "ipp_points": _Layer(
            layer_id="ipp_points",
            name="IPP 覆盖点",
            visible=True,
            available=False,
            aggregation="均匀抽样",
            unit="lon/lat",
        )
    }
    _active_layer_time_info = {"scope": "full_day", "label": "全日"}
    _evidence_overlay = _Overlay()


def test_build_from_workspace_reads_state_without_mutation() -> None:
    package = UIContextService().build_from_workspace(
        _Workspace(), generated_at="2026-06-22T00:00:00+00:00"
    )

    payload = package.to_dict()
    assert payload["task"]["name"] == "0620"
    assert payload["selected_object"]["type"] == "station_event"
    assert payload["selected_object"]["station"] == "SVTL"
    assert payload["active_layer"]["layer_id"] == "ipp_points"
    assert payload["evidence_overlay"]["active_tab"] == "证据表"
    assert all(item["executable"] is False for item in payload["available_actions"])

