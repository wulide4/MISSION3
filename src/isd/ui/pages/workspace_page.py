"""Migration workspace that groups existing data and task capabilities."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTabWidget, QVBoxLayout, QWidget

from isd.ui.pages.download_page import DataDownloadPage
from isd.ui.pages.preprocess_page import PreprocessPage
from isd.ui.pages.project_page import DataUploadPage
from isd.ui.pages.task_page import TaskManagementPage
from isd.ui.pages.task_wizard_page import TaskWizardPage


class WorkspacePage(QWidget):
    task_started = Signal(str, str)  # project_id, task_id
    task_finished = Signal(str, str, str)  # project_id, task_id, status

    def __init__(self, bus) -> None:
        super().__init__()
        self.data_page = DataUploadPage(bus)
        self.wizard_page = TaskWizardPage(bus)
        self.download_page = DataDownloadPage(bus)
        self.preprocess_page = PreprocessPage(bus)
        self.task_page = TaskManagementPage(bus)
        self.tabs = QTabWidget()
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.addTab(self.wizard_page, "快速启动")
        self.tabs.addTab(self.download_page, "数据下载")
        self.tabs.addTab(self.data_page, "项目与数据")
        self.tabs.addTab(self.preprocess_page, "预处理检查")
        self.tabs.addTab(self.task_page, "项目运行")
        self.tabs.currentChanged.connect(self._sync_context)
        self.wizard_page.open_download_requested.connect(self.open_download)
        self.wizard_page.open_data_requested.connect(self.open_data)
        self.wizard_page.task_started.connect(self._on_task_started)
        self.wizard_page.task_finished.connect(self.task_finished.emit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)

    @property
    def current_project_id(self) -> str | None:
        return self.data_page.current_project_id or self.wizard_page.current_project_id

    def _sync_context(self) -> None:
        project_id = self.current_project_id
        if not project_id:
            return
        self.download_page.set_project(project_id)
        self.preprocess_page.set_project(project_id)

    def activate(self) -> None:
        self._sync_context()

    def open_download(self, project_id: str | None = None) -> None:
        if project_id:
            self.download_page.set_project(project_id)
        self.tabs.setCurrentWidget(self.download_page)
        self._sync_context()

    def open_data(self, project_id: str | None = None) -> None:
        _ = project_id
        self.tabs.setCurrentWidget(self.data_page)

    def open_task_run(self) -> None:
        self.tabs.setCurrentWidget(self.task_page)
        self.task_page._refresh_task_list()

    def _on_task_started(self, project_id: str, task_id: str) -> None:
        self.open_task_run()
        self.task_started.emit(project_id, task_id)


