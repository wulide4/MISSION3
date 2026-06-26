from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class WorkspaceContext(QObject):
    """Shared UI context for the project-centered shell.

    The database can keep using Project/Task/Result internally.  This object
    only stores the user-facing context: which project is open, which analysis
    run/event is selected, and when panels should refresh.
    """

    project_changed = Signal(str)
    run_changed = Signal(str)
    event_changed = Signal(str)
    cleared = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.current_project_id: str | None = None
        self.current_project_name: str = ""
        self.current_run_id: str | None = None
        self.current_event_id: str | None = None
        self.current_download_plan: dict = {}
        self.current_preprocess_plan: dict = {}

    def set_project(self, project_id: str, name: str = "") -> None:
        self.current_project_id = project_id
        self.current_project_name = name
        self.current_run_id = None
        self.current_event_id = None
        self.project_changed.emit(project_id)

    def set_run(self, run_id: str | None) -> None:
        self.current_run_id = run_id
        self.run_changed.emit(run_id or "")

    def set_event(self, event_id: str | None) -> None:
        self.current_event_id = event_id
        self.event_changed.emit(event_id or "")

    def set_download_plan(self, plan: dict | None) -> None:
        self.current_download_plan = dict(plan or {})

    def set_preprocess_plan(self, plan: dict | None) -> None:
        self.current_preprocess_plan = dict(plan or {})

    def clear(self) -> None:
        self.current_project_id = None
        self.current_project_name = ""
        self.current_run_id = None
        self.current_event_id = None
        self.current_download_plan = {}
        self.current_preprocess_plan = {}
        self.cleared.emit()
