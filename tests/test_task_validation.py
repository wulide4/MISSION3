from dataclasses import dataclass
from pathlib import Path

from isd.application.task_service import TaskService
from isd.domain.models import ApiResponse
from isd.infrastructure.filesystem.paths import WorkspacePaths


@dataclass
class EmptyStationRepository:
    def list_by_project(self, project_id: str) -> list:
        return []


@dataclass
class EmptyProjectFileRepository:
    def list_by_project(self, project_id: str) -> list:
        return []


def test_task_validation_returns_actionable_blocking_issues(tmp_path: Path) -> None:
    service = TaskService(
        workspace=WorkspacePaths(tmp_path / "workspace"),
        task_repo=object(),
        station_repo=EmptyStationRepository(),
        project_file_repo=EmptyProjectFileRepository(),
        validation_repo=object(),
        result_repo=object(),
        task_log_repo=object(),
        task_step_repo=object(),
        worker=object(),
    )
    response = service.validate_task(
        {
            "config": {
                "project_id": "project-1",
                "station_ids": [],
                "date_range": {"start": "2024-01-01", "end": "2024-01-01"},
                "systems": [],
                "metrics": [],
                "chain_level": "FORMAL",
                "sampling_mode": "STANDARD_30S",
                "output_path": str(tmp_path / "output"),
            }
        }
    )

    assert response.success is True
    assert response.data["canRun"] is False
    issue_codes = {item["code"] for item in response.data["issues"]}
    assert {"STATION_IDS_REQUIRED", "SYSTEMS_REQUIRED", "METRICS_REQUIRED"} <= issue_codes


def test_completion_handler_logs_diagnosis_without_changing_task_state(tmp_path: Path) -> None:
    service = TaskService(
        workspace=WorkspacePaths(tmp_path / "workspace"),
        task_repo=object(),
        station_repo=EmptyStationRepository(),
        project_file_repo=EmptyProjectFileRepository(),
        validation_repo=object(),
        result_repo=object(),
        task_log_repo=object(),
        task_step_repo=object(),
        worker=object(),
    )
    service.set_completion_handler(lambda payload: ApiResponse(success=True, data={"eventCount": 3}))
    logs = []

    service._run_completion_handler("task-1", logs.append)

    assert len(logs) == 1
    assert logs[0].step_key == "risk_diagnosis"
    assert logs[0].message == "Risk diagnosis completed: events=3"
