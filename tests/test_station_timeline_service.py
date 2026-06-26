from __future__ import annotations

from isd.application.station_timeline_service import StationTimelineService


def test_station_timeline_groups_station_and_regional_members() -> None:
    result = StationTimelineService().build_station_timeline(
        task_summary={"name": "0621"},
        station_events=[
            {
                "station": "WUHN",
                "start_time": "10:06",
                "end_time": "10:41",
                "risk_level": "中风险",
                "confidence": "85%",
                "trigger_metrics": ["S4C", "ROTI"],
                "evidence": [{"evidence_id": "EV-002", "metric": "ROTI", "exceedance_ratio": 7.2}],
            },
            {
                "station": "BJFS",
                "start_time": "00:25",
                "end_time": "00:51",
                "risk_level": "中风险",
                "trigger_metrics": ["IAATR"],
            },
        ],
        regional_events=[
            {
                "start_time": "09:46",
                "end_time": "10:41",
                "risk_level": "中风险",
                "confidence": 0.85,
                "member_stations": ["SHAO", "WUHN"],
                "evidence": [
                    {"evidence_id": "EV-003", "metric": "IAATR", "exceedance_ratio": 23.8},
                    {"evidence_id": "EV-006", "metric": "IAATR", "exceedance_ratio": 19.6},
                ],
            }
        ],
    )

    assert result["task_name"] == "0621"
    assert result["regional_windows"][0]["member_stations"] == ["SHAO", "WUHN"]
    wuhn = next(item for item in result["station_timelines"] if item["station"] == "WUHN")
    assert wuhn["participates_regional"] is True
    assert any(window["event_type"] == "regional_event_member" for window in wuhn["time_windows"])
    assert "EV-003" in {ref["id"] for ref in result["references"]}


def test_station_timeline_degrades_to_selected_event() -> None:
    result = StationTimelineService().build_station_timeline(
        task_summary={"name": "0620"},
        station_events=[],
        regional_events=[],
        ui_context={
            "selected_object": {
                "type": "station_event",
                "station": "SVTL",
                "start_time": "00:36",
                "end_time": "00:43",
                "risk_level": "中风险",
                "trigger_metrics": ["S4C", "ROTI"],
            }
        },
    )

    assert result["station_timelines"][0]["station"] == "SVTL"
    assert any("当前只获取到选中事件" in item for item in result["limitations"])

