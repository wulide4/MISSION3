from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from isd.application.copilot_action_executor import CopilotActionExecutor
from isd.domain.copilot_response import CopilotResponse


def _context(
    *,
    selected: bool = True,
    layer_id: str = "dixsg_grid",
    event_label: str = "09:46—10:41",
) -> dict[str, Any]:
    return {
        "page": "project_workspace",
        "task": {"name": "0621", "status": "已完成"},
        "selected_object": {
            "type": "regional_event",
            "label": event_label,
            "start_time": event_label.split("—", 1)[0],
            "end_time": event_label.split("—", 1)[1] if "—" in event_label else None,
            "member_stations": ["SHAO", "WUHN"],
        } if selected else None,
        "active_layer": {"layer_id": layer_id, "name": layer_id, "available": True},
        "visible_panel": "event_inspector",
        "evidence_overlay": {"visible": False},
        "available_actions": [
            {"action_id": "workspace.evidence.open_table", "permission_level": "L1"},
            {"action_id": "workspace.evidence.open_chart", "permission_level": "L1"},
            {"action_id": "workspace.evidence.open_package", "permission_level": "L1"},
            {"action_id": "workspace.event.summary", "permission_level": "L1"},
            {"action_id": "workspace.interpretation.open", "permission_level": "L1"},
            {"action_id": "workspace.layer.switch", "permission_level": "L1"},
        ],
    }


def _response(*actions: dict[str, Any]) -> CopilotResponse:
    return CopilotResponse(
        intent="navigation_request",
        confidence=0.9,
        answer_mode="local_controlled_plan",
        suggested_actions=list(actions),
    )


@dataclass
class FakeWorkspace:
    calls: list[tuple[str, dict[str, Any]]]

    def open_selected_event_evidence_table(self) -> tuple[bool, str]:
        self.calls.append(("table", {}))
        return True, "已打开证据表。"

    def open_selected_event_metric_curve(self, *, metric=None, station=None) -> tuple[bool, str]:
        self.calls.append(("chart", {"metric": metric, "station": station}))
        return True, "已打开指标曲线。"

    def open_selected_event_evidence_package(self) -> tuple[bool, str]:
        self.calls.append(("package", {}))
        return True, "已打开证据包。"

    def open_selected_event_summary(self) -> tuple[bool, str]:
        self.calls.append(("summary", {}))
        return True, "已打开事件摘要。"

    def open_selected_event_interpretation(self) -> tuple[bool, str]:
        self.calls.append(("interpretation", {}))
        return True, "已打开智能解读。"

    def switch_workspace_layer(self, *, layer_id=None) -> tuple[bool, str]:
        self.calls.append(("layer", {"layer_id": layer_id}))
        return True, "已切换空间图层。"


def test_open_evidence_table_executes_workspace_method() -> None:
    workspace = FakeWorkspace([])
    action = {
        "action_id": "workspace.evidence.open_table",
        "permission_level": "L1",
        "enabled": True,
        "requires_confirmation": False,
    }
    result = CopilotActionExecutor(workspace).execute(action, _context(), _response(action), current_ui_context=_context())

    assert result.success is True
    assert workspace.calls == [("table", {})]


def test_metric_curve_passes_metric_param() -> None:
    workspace = FakeWorkspace([])
    action = {
        "action_id": "workspace.evidence.open_chart",
        "permission_level": "L1",
        "enabled": True,
        "requires_confirmation": False,
        "params": {"metric": "S4C"},
    }
    result = CopilotActionExecutor(workspace).execute(action, _context(), _response(action), current_ui_context=_context())

    assert result.success is True
    assert workspace.calls == [("chart", {"metric": "S4C", "station": None})]


def test_layer_switch_passes_target_layer() -> None:
    workspace = FakeWorkspace([])
    action = {
        "action_id": "workspace.layer.switch",
        "permission_level": "L1",
        "enabled": True,
        "requires_confirmation": False,
        "params": {"target_layer": "dixsg_grid"},
    }
    result = CopilotActionExecutor(workspace).execute(action, _context(), _response(action), current_ui_context=_context())

    assert result.success is True
    assert workspace.calls == [("layer", {"layer_id": "dixsg_grid"})]


def test_package_summary_and_interpretation_execute() -> None:
    workspace = FakeWorkspace([])
    executor = CopilotActionExecutor(workspace)
    actions = [
        {"action_id": "workspace.evidence_package.open", "permission_level": "L1", "enabled": True},
        {"action_id": "workspace.event.summary", "permission_level": "L1", "enabled": True},
        {"action_id": "workspace.interpretation.open", "permission_level": "L1", "enabled": True},
    ]
    response = _response(*actions)

    for action in actions:
        result = executor.execute(action, _context(), response, current_ui_context=_context())
        assert result.success is True

    assert workspace.calls == [("package", {}), ("summary", {}), ("interpretation", {})]


def test_l2_action_does_not_execute() -> None:
    workspace = FakeWorkspace([])
    action = {
        "action_id": "workspace.analysis.reanalysis_dialog",
        "permission_level": "L2",
        "enabled": True,
        "requires_confirmation": True,
    }
    result = CopilotActionExecutor(workspace).execute(action, _context(), _response(action), current_ui_context=_context())

    assert result.executed is False
    assert workspace.calls == []


def test_unknown_disabled_and_context_changed_do_not_execute() -> None:
    workspace = FakeWorkspace([])
    executor = CopilotActionExecutor(workspace)
    unknown = {"action_id": "workspace.event.delete", "permission_level": "L3", "enabled": True}
    disabled = {"action_id": "workspace.evidence.open_table", "permission_level": "L1", "enabled": False}
    valid = {"action_id": "workspace.evidence.open_table", "permission_level": "L1", "enabled": True}

    assert executor.execute(unknown, _context(), _response(unknown), current_ui_context=_context()).executed is False
    assert executor.execute(disabled, _context(), _response(disabled), current_ui_context=_context()).executed is False
    layer_changed = executor.execute(valid, _context(), _response(valid), current_ui_context=_context(layer_id="ipp_points"))

    assert layer_changed.executed is True

    workspace_for_changed_event = FakeWorkspace([])
    changed_event = CopilotActionExecutor(workspace_for_changed_event).execute(
        valid,
        _context(),
        _response(valid),
        current_ui_context=_context(event_label="15:03—16:03"),
    )
    assert changed_event.executed is False
    assert workspace_for_changed_event.calls == []
