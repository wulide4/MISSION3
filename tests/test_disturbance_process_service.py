from datetime import datetime, timedelta, timezone

from isd.application.disturbance_process_service import DisturbanceProcessService
from isd.domain.enums import RiskLevel
from isd.domain.models import RegionalRiskEvent


def _regional(
    event_id: str,
    start_minutes: int,
    end_minutes: int,
    stations: list[str],
    lat: float = 45.0,
    lon: float = -120.0,
    score: float = 0.7,
) -> RegionalRiskEvent:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=start_minutes)
    end = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=end_minutes)
    return RegionalRiskEvent(
        id=event_id,
        project_id="project-1",
        task_id="task-1",
        start_at=start.isoformat().replace("+00:00", "Z"),
        end_at=end.isoformat().replace("+00:00", "Z"),
        risk_level=RiskLevel.HIGH if score >= 0.7 else RiskLevel.MEDIUM,
        score=score,
        confidence_score=0.8,
        station_ids=stations,
        member_event_ids=[f"station-{event_id}"],
        centroid_latitude=lat,
        centroid_longitude=lon,
        method_version="regional-rules-v1",
        summary="regional",
        created_at="2024-01-01T00:00:00Z",
    )


def _service() -> DisturbanceProcessService:
    return DisturbanceProcessService(task_repo=object(), regional_event_repo=object(), process_repo=object())


def test_adjacent_regional_events_are_merged_into_process() -> None:
    service = _service()
    processes = service._fuse(
        "project-1",
        "task-1",
        [
            _regional("r1", 0, 20, ["ALPH", "BETA"], score=0.7),
            _regional("r2", 25, 40, ["BETA", "GAMA"], score=0.92),
        ],
    )

    assert len(processes) == 1
    assert processes[0].member_regional_event_ids == ["r1", "r2"]
    assert processes[0].primary_regional_event_id == "r2"
    assert processes[0].risk_level == RiskLevel.SEVERE
    assert processes[0].station_ids == ["ALPH", "BETA", "GAMA"]


def test_process_fusion_splits_large_time_gap_or_far_region() -> None:
    service = _service()
    processes = service._fuse(
        "project-1",
        "task-1",
        [
            _regional("r1", 0, 10, ["ALPH", "BETA"], lat=45.0, lon=-120.0),
            _regional("r2", 90, 100, ["ALPH", "BETA"], lat=45.1, lon=-120.1),
            _regional("r3", 95, 105, ["ALPH", "BETA"], lat=70.0, lon=-20.0),
        ],
    )

    assert [p.member_regional_event_ids for p in processes] == [["r1"], ["r2"], ["r3"]]
