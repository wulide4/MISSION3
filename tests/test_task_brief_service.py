from __future__ import annotations

from isd.application.task_brief_service import PRIORITY_NOTE, TaskBriefService


def _regional_event() -> dict:
    return {
        "event_type": "regional_event",
        "start_time": "2025-01-01T09:46:00Z",
        "end_time": "2025-01-01T10:41:00Z",
        "member_stations": ["SHAO", "WUHN"],
        "risk_level": "中风险",
        "confidence": "85%",
        "trigger_metrics": ["IAATR", "ROTI", "S4C"],
    }


def _station_event() -> dict:
    return {
        "event_type": "station_event",
        "station": "SVTL",
        "start_time": "2025-01-01T00:36:00Z",
        "end_time": "2025-01-01T00:43:00Z",
        "risk_level": "中风险",
        "confidence": 0.70,
        "trigger_metrics": ["S4C", "ROTI"],
        "evidence": [
            {"evidence_id": "EV-001", "metric": "ROTI", "exceedance_ratio": 5.08, "weight": 0.2},
            {"evidence_id": "EV-002", "metric": "S4C", "exceedance_ratio": 4.0, "weight": 0.1},
        ],
    }


def test_0621_task_brief_prioritizes_regional_event() -> None:
    service = TaskBriefService()
    event = _regional_event()
    brief = service.build_task_brief(
        task_summary={"name": "0621", "status": "已完成", "station_count": 9, "file_count": 34, "result_count": 31},
        station_events=[],
        regional_events=[event],
        evidence_packages={
            "09:46—10:41": {
                "evidence": [
                    {"evidence_id": "EV-003", "metric": "IAATR", "exceedance_ratio": 23.8, "weight": 0.1},
                    {"evidence_id": "EV-006", "metric": "IAATR", "exceedance_ratio": 19.6, "weight": 0.1},
                    {"evidence_id": "EV-002", "metric": "ROTI", "exceedance_ratio": 7.2, "weight": 0.2},
                ],
                "observation_impact": {"valid_samples": 3842, "result_missing_ratio": 0.08},
            }
        },
    )

    assert brief.task_name == "0621"
    assert brief.station_count == 9
    assert brief.regional_event_count == 1
    assert brief.priority_events
    first = brief.priority_events[0]
    assert first["event_type"] == "regional_event"
    assert first["member_stations"] == ["SHAO", "WUHN"]
    assert first["top_evidence_ids"][:2] == ["EV-003", "EV-006"]
    assert PRIORITY_NOTE in first["note"]
    assert any(ref["id"] == "SAFE-009" for ref in brief.references)
    assert any(check["action_id"] == "workspace.layer.switch" for check in brief.recommended_checks)


def test_0620_task_brief_without_regional_event_does_not_recommend_dixsg_as_required() -> None:
    brief = TaskBriefService().build_task_brief(
        task_summary={"name": "0620", "status": "已完成", "station_count": 8, "file_count": 28},
        station_events=[_station_event()],
        regional_events=[],
    )

    assert brief.regional_event_count == 0
    assert "暂未形成区域事件" in brief.overall_summary
    assert brief.priority_events[0]["event_type"] == "station_event"
    assert all((check.get("params") or {}).get("target_layer") != "dixsg_grid" for check in brief.recommended_checks)


def test_task_brief_degrades_when_fields_are_missing() -> None:
    brief = TaskBriefService().build_task_brief(
        task_summary={"name": "missing"},
        station_events=[{"event_type": "station_event", "risk_level": "中风险"}],
        regional_events=[],
    )

    assert brief.priority_events
    assert brief.priority_events[0]["confidence"] is None
    assert "缺少" not in brief.overall_summary
    assert any("字段不足" in item or "缺少" in item for item in brief.data_limitations)
