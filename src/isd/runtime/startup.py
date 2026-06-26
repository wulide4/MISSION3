from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StartupReport:
    workspace_root: Path
    database_path: Path


def prepare_startup(workspace_root: Path, database_path: Path) -> StartupReport:
    workspace_root = workspace_root.resolve()
    database_path = database_path.resolve()

    (workspace_root / "logs" / "crash").mkdir(parents=True, exist_ok=True)

    return StartupReport(
        workspace_root=workspace_root,
        database_path=database_path,
    )


def finalize_startup(report: StartupReport) -> None:
    pass
