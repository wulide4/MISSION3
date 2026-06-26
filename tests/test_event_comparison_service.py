from __future__ import annotations

from isd.application.event_comparison_service import EventComparisonService
from isd.application.task_brief_service import PRIORITY_NOTE


def _regional(time_range: str, confidence: float, evidence_ratio: float, members: list[str]) -> dict:
    start, end = time_range.split("—")
    return {
        "event_type": "regional_event",
        "start_time": start,
        "end_time": end,
        "member_stations": members,
        "risk_level": "中风险",
        "confidence": confidence,
        "evidence": [
            {"evidence_id": f"EV-{time_range[:2]}", "metric": "IAATR", "exceedance_ratio": evidence_ratio}
        ],
    }


def _station() -> dict:
    return {
        "event_type": "station_event",
        "station": "IRKJ",
        "start_time": "01:24",
        "end_time": "01:37",
        "risk_level": "中风险",
        "confidence": 0.85,
        "evidence": [
            {"evidence_id": "EV-101", "metric": "S4C", "exceedance_ratio": 1.95},
            {"evidence_id": "EV-102", "metric": "ROTI", "exceedance_ratio": 4.46},
        ],
    }


def test_compare_two_regional_events_uses_review_priority_not_regrade() -> None:
    comparison = EventComparisonService().compare_events(
        [
            _regional("09:46—10:41", 0.85, 23.8, ["SHAO", "WUHN"]),
            _regional("20:18—21:18", 0.75, 9.2, ["HKWS", "HKSL"]),
        ]
    )

    assert comparison.priority_suggestion is not None
    assert "优先复核" in comparison.priority_suggestion["reason"]
    assert PRIORITY_NOTE in comparison.priority_suggestion["note"]
    assert "重新评" not in comparison.comparison_summary
    assert len(comparison.difference_table) == 2
    assert all(row["spatial_support"] == "多站支持" for row in comparison.difference_table)


def test_compare_station_and_regional_event_explains_spatial_support_difference() -> None:
    comparison = EventComparisonService().compare_events(
        [
            _station(),
            _regional("09:46—10:41", 0.85, 7.2, ["SHAO", "WUHN"]),
        ]
    )

    supports = {row["event_type"]: row["spatial_support"] for row in comparison.difference_table}
    assert supports["station_event"] == "单站事件"
    assert supports["regional_event"] == "多站支持"
    assert any(ref["id"] == "SAFE-007" for ref in comparison.references)


def test_compare_events_requires_at_least_two_events() -> None:
    comparison = EventComparisonService().compare_events([_station()])

    assert comparison.priority_suggestion is None
    assert "无法比较" in comparison.comparison_summary
    assert comparison.difference_table == []
