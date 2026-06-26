from dataclasses import dataclass
from pathlib import Path

import numpy as np

from isd.application.result_service import ResultService
from isd.domain.enums import ChainLevel, GnssSystem, MetricKey, SamplingMode
from isd.domain.models import ResultSet
from isd.infrastructure.filesystem.result_store import ResultStore


@dataclass
class InMemoryResultRepository:
    rows: list[ResultSet]

    def list_results(self, project_id: str, task_id: str | None = None) -> list[ResultSet]:
        return [
            row
            for row in self.rows
            if row.project_id == project_id and (task_id is None or row.task_id == task_id)
        ]


def test_result_service_reads_saved_series(tmp_path: Path) -> None:
    artifact = tmp_path / "workspace" / "results" / "sample.npz"
    store = ResultStore()
    store.save_series(artifact, np.array([0.0, 30.0]), np.array([0.1, 0.2]))
    result = ResultSet(
        id="result-1",
        task_id="task-1",
        project_id="project-1",
        metric=MetricKey.ROTI,
        station_id="TEST",
        system=GnssSystem.GPS,
        chain_level=ChainLevel.FORMAL,
        sampling_mode=SamplingMode.STANDARD_30S,
        parameter_source_summary="test",
        data_path=str(artifact),
        created_at="2026-01-01T00:00:00Z",
    )
    service = ResultService(
        repo=InMemoryResultRepository([result]),
        store=store,
        workspace_root=tmp_path / "workspace",
    )

    response = service.get_series({"projectId": "project-1", "resultId": "result-1"})

    assert response.success is True
    assert response.data["seriesLength"] == 2
    assert response.data["time"] == [0.0, 30.0]
    assert response.data["values"] == [0.1, 0.2]


def test_result_service_relocates_historical_workspace_path(tmp_path: Path) -> None:
    artifact = tmp_path / "workspace" / "projects" / "project-1" / "results" / "sample.npz"
    store = ResultStore()
    store.save_series(artifact, np.array([0.0]), np.array([0.1]))
    result = ResultSet(
        id="result-1",
        task_id="task-1",
        project_id="project-1",
        metric=MetricKey.ROTI,
        station_id="TEST",
        system=GnssSystem.GPS,
        chain_level=ChainLevel.FORMAL,
        sampling_mode=SamplingMode.STANDARD_30S,
        parameter_source_summary="test",
        data_path=r"D:\old-machine\ISD\workspace\projects\project-1\results\sample.npz",
        created_at="2026-01-01T00:00:00Z",
    )
    service = ResultService(
        repo=InMemoryResultRepository([result]),
        store=store,
        workspace_root=tmp_path / "workspace",
    )

    response = service.get_series({"projectId": "project-1", "resultId": "result-1"})

    assert response.success is True
    assert response.data["values"] == [0.1]
