from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from isd.application.diagnosis_service import DiagnosisService, METHOD_VERSION
from isd.domain.enums import ChainLevel, GnssSystem, MetricKey, SamplingMode
from isd.domain.models import ResultSet
from isd.infrastructure.filesystem.result_store import ResultStore


@dataclass
class FakeTaskRepository:
    task: object
    subtasks: list[object]

    def get_task(self, task_id: str):
        return self.task if task_id == self.task.id else None

    def list_subtasks(self, task_id: str) -> list[object]:
        return self.subtasks if task_id == self.task.id else []


@dataclass
class FakeResultRepository:
    rows: list[ResultSet]

    def list_results(self, project_id: str, task_id: str | None = None) -> list[ResultSet]:
        return [row for row in self.rows if row.project_id == project_id and row.task_id == task_id]


@dataclass
class FakeRiskEventRepository:
    events: list | None = None
    evidence: list | None = None

    def replace_for_task(self, task_id: str, events: list, evidence_items: list) -> None:
        self.events = events
        self.evidence = evidence_items

    def list_by_project(self, project_id: str, task_id: str | None = None) -> list:
        return self.events or []

    def get(self, event_id: str):
        return next((event for event in self.events or [] if event.id == event_id), None)

    def list_evidence(self, event_id: str) -> list:
        return [item for item in self.evidence or [] if item.event_id == event_id]


def _result(
    tmp_path: Path,
    store: ResultStore,
    metric: MetricKey,
    values: np.ndarray,
) -> ResultSet:
    path = tmp_path / f"{metric.value}.npz"
    store.save_series(path, np.arange(values.shape[0]), values)
    return ResultSet(
        id=f"result-{metric.value}",
        task_id="task-1",
        sub_task_id="subtask-1",
        project_id="project-1",
        metric=metric,
        station_id="TEST",
        system=GnssSystem.GPS,
        chain_level=ChainLevel.FORMAL,
        sampling_mode=SamplingMode.STANDARD_30S,
        parameter_source_summary="test",
        data_path=str(path),
        created_at="2026-01-01T00:00:00Z",
    )


def test_diagnosis_creates_explainable_multimetric_event(tmp_path: Path) -> None:
    store = ResultStore()
    roti = np.zeros(24)
    s4c = np.zeros(24)
    roti[5:12] = 0.7
    s4c[5:12] = 0.35
    results = [
        _result(tmp_path, store, MetricKey.ROTI, roti),
        _result(tmp_path, store, MetricKey.S4C, s4c),
    ]
    task = SimpleNamespace(
        id="task-1",
        project_id="project-1",
        config=SimpleNamespace(date_range=SimpleNamespace(start="2024-01-01")),
    )
    events = FakeRiskEventRepository()
    service = DiagnosisService(
        task_repo=FakeTaskRepository(task, [SimpleNamespace(id="subtask-1", date="2024-01-01")]),
        result_repo=FakeResultRepository(results),
        event_repo=events,
        result_store=store,
        workspace_root=tmp_path / "workspace",
    )

    response = service.diagnose_task({"taskId": "task-1"})

    assert response.success is True
    assert response.data["eventCount"] == 1
    event = response.data["events"][0]
    assert event["assessment"]["risk_level"] == "MEDIUM"
    assert event["assessment"]["score"] == 0.5
    assert event["assessment"]["method_version"] == METHOD_VERSION
    assert set(event["triggered_metrics"]) == {"ROTI", "S4C"}
    assert event["start_at"] == "2024-01-01T00:02:30Z"
    assert len(events.evidence) == 2
    assert {item.metric.value for item in events.evidence} == {"ROTI", "S4C"}


def test_diagnosis_requires_two_independent_metric_triggers(tmp_path: Path) -> None:
    store = ResultStore()
    roti = np.zeros(24)
    roti[5:12] = 0.7
    results = [_result(tmp_path, store, MetricKey.ROTI, roti)]
    task = SimpleNamespace(
        id="task-1",
        project_id="project-1",
        config=SimpleNamespace(date_range=SimpleNamespace(start="2024-01-01")),
    )
    events = FakeRiskEventRepository()
    service = DiagnosisService(
        task_repo=FakeTaskRepository(task, [SimpleNamespace(id="subtask-1", date="2024-01-01")]),
        result_repo=FakeResultRepository(results),
        event_repo=events,
        result_store=store,
        workspace_root=tmp_path / "workspace",
    )

    response = service.diagnose_task({"taskId": "task-1"})

    assert response.success is True
    assert response.data["eventCount"] == 0
    assert events.events == []
