from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from isd.application.regional_event_service import RegionalEventService
from isd.domain.enums import RiskLevel


def _event(
    event_id: str, station_id: str, start_minutes: int, end_minutes: int, score: float = 0.7
):
    start = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=start_minutes)
    end = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=end_minutes)
    return SimpleNamespace(
        id=event_id,
        station_id=station_id,
        start_at=start.isoformat().replace("+00:00", "Z"),
        end_at=end.isoformat().replace("+00:00", "Z"),
        assessment=SimpleNamespace(score=score, confidence_score=0.8),
    )


def _service() -> RegionalEventService:
    return RegionalEventService(
        task_repo=object(),
        station_repo=object(),
        risk_event_repo=object(),
        regional_event_repo=object(),
    )


def test_fusion_requires_nearby_multi_station_evidence() -> None:
    service = _service()
    stations = {
        "ALPH": SimpleNamespace(latitude=45.0, longitude=-120.0),
        "BETA": SimpleNamespace(latitude=45.2, longitude=-120.2),
        "FAR1": SimpleNamespace(latitude=60.0, longitude=-100.0),
    }
    events = [_event("a", "ALPH", 0, 8), _event("b", "BETA", 4, 12), _event("c", "FAR1", 4, 12)]

    regional = service._fuse("project-1", "task-1", events, stations)

    assert len(regional) == 1
    assert regional[0].station_ids == ["ALPH", "BETA"]
    assert regional[0].risk_level is RiskLevel.HIGH


def test_long_clusters_are_split_into_interpretable_time_periods() -> None:
    service = _service()
    members = [_event("a", "ALPH", 0, 10), _event("b", "BETA", 30, 40), _event("c", "ALPH", 61, 70)]

    chunks = service._split_long_cluster(members)

    assert [[item.id for item in chunk] for chunk in chunks] == [["a", "b"], ["c"]]


def test_regional_event_duration_is_capped_at_one_hour() -> None:
    service = _service()
    stations = {
        "ALPH": SimpleNamespace(latitude=45.0, longitude=-120.0),
        "BETA": SimpleNamespace(latitude=45.2, longitude=-120.2),
    }
    regional = service._fuse(
        "project-1",
        "task-1",
        [_event("a", "ALPH", 0, 120), _event("b", "BETA", 0, 120)],
        stations,
    )

    assert len(regional) == 1
    assert regional[0].start_at == "2024-01-01T00:00:00Z"
    assert regional[0].end_at == "2024-01-01T01:00:00Z"
