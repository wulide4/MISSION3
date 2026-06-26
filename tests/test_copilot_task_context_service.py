from __future__ import annotations

from isd.application.copilot_task_context_service import CopilotTaskContextService


class _Title:
    def text(self) -> str:
        return "0621"


class _Meta:
    def text(self) -> str:
        return "已完成 · 17 个站点"


class _Workspace:
    project = {"name": "0621"}
    project_title = _Title()
    project_meta = _Meta()
    _stations = [{"station_code": "WUHN"}, {"station_code": "SHAO"}]
    _files = [{"file_type": "OBS"}, {"file_type": "OBS"}, {"file_type": "NAV"}]
    _results = [{"metric": "ROTI"}]
    _station_events = [
        {
            "id": 100,
            "task_id": "hidden-task",
            "project_id": "hidden-project",
            "result_id": "hidden-result",
            "station": "WUHN",
            "start_time": "10:06",
            "end_time": "10:41",
            "risk_level": "中风险",
            "confidence": 0.85,
            "trigger_metrics": ["ROTI", "IAATR"],
            "evidence": [
                {
                    "evidence_id": "EV-001",
                    "metric": "ROTI",
                    "exceedance_ratio": 7.2,
                    "result_id": "hidden-result",
                }
            ],
        }
    ]
    _regional_events = [
        {
            "station": "should-not-be-used",
            "member_stations": ["WUHN", "SHAO"],
            "start_time": "09:46",
            "end_time": "10:41",
            "risk_level": "中风险",
            "confidence": 0.85,
        }
    ]
    _selected_event = _station_events[0]


def test_build_task_event_context_from_workspace_state_sanitizes_ids() -> None:
    context = CopilotTaskContextService().build_task_event_context(workspace=_Workspace())

    assert context["event_source"] == "workspace_state"
    assert context["task_name"] == "0621"
    assert context["station_count"] == 2
    assert context["obs_file_count"] == 2
    assert context["result_count"] == 1
    assert context["station_events"][0]["station"] == "WUHN"
    assert context["station_events"][0]["top_evidence_ids"] == ["EV-001"]
    assert context["regional_events"][0]["member_stations"] == ["WUHN", "SHAO"]
    serialized = str(context)
    assert "task_id" not in serialized
    assert "project_id" not in serialized
    assert "result_id" not in serialized
    assert "hidden-task" not in serialized


def test_build_task_event_context_degrades_to_selected_event_only() -> None:
    selected = {
        "event_type": "station_event",
        "station": "SVTL",
        "start_time": "00:36",
        "end_time": "00:43",
        "risk_level": "中风险",
    }

    context = CopilotTaskContextService().build_task_event_context(
        task_summary={"name": "0620", "station_count": 8},
        selected_event=selected,
    )

    assert context["event_source"] == "selected_event_only"
    assert context["station_events"][0]["station"] == "SVTL"
    assert context["regional_events"] == []
    assert any("选中事件" in item for item in context["limitations"])
