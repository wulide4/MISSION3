from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from isd.application.bootstrap import AppContext
from isd.ui.branding import app_icon
from isd.ui.i18n import LanguageManager, tr
from isd.ui.project_shell.context import WorkspaceContext
from isd.ui.project_shell.project_center_page import ProjectCenterPage
from isd.ui.project_shell.project_workspace_page import ProjectWorkspacePage
from isd.ui.project_shell.qml_diagnostics import record_qml_fallback
try:
    from isd.ui.project_shell.qml_project_center_page import QmlProjectCenterPage
except Exception as exc:  # noqa: BLE001
    record_qml_fallback("task_center_import", exc)
    QmlProjectCenterPage = None
try:
    from isd.ui.project_shell.qml_project_workspace_page import QmlProjectWorkspacePage
except Exception as exc:  # noqa: BLE001
    record_qml_fallback("workspace_import", exc)
    QmlProjectWorkspacePage = None
from isd.ui.theme import C, global_stylesheet
from isd.ui.pages.event_page import EventPage
from isd.ui.pages.report_page import ReportCenterPage
from isd.ui.pages.situation_page import SituationPage
from isd.ui.pages.workspace_page import WorkspacePage
from isd.ui.widgets.side_nav import SideNav
from isd.ui.widgets.top_bar import TopBar


# Nav item keys → page index mapping
_NAV_KEYS = [
    ("nav.situation", "situation"),
    ("nav.workspace", "workspace"),
    ("nav.events", "events"),
    ("nav.report", "report"),
]


class MainWindow(QMainWindow):
    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.context = context
        self._lm = LanguageManager.instance()
        self.setWindowTitle(tr("app.title"))
        icon = app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1480, 900)
        self._apply_theme()

        self.workspace_context = WorkspaceContext()
        self._qml_fallback_reasons: list[str] = []
        self.top_bar = TopBar()
        self.shell_stack = QStackedWidget()

        self.legacy_project_center_page: ProjectCenterPage | None = None
        self.legacy_project_workspace_page: ProjectWorkspacePage | None = None
        self.project_center_page: QWidget | None = None
        if QmlProjectCenterPage is not None:
            try:
                self.project_center_page = QmlProjectCenterPage(context.command_bus)
            except Exception as exc:  # noqa: BLE001
                self._record_qml_fallback("task_center", exc)
        if self.project_center_page is None:
            self.project_center_page = self._ensure_legacy_project_center_page()

        self.project_workspace_page: QWidget | None = None
        if QmlProjectWorkspacePage is not None:
            try:
                self.project_workspace_page = QmlProjectWorkspacePage(context.command_bus, self.workspace_context)
            except Exception as exc:  # noqa: BLE001
                self._record_qml_fallback("workspace", exc)
        if self.project_workspace_page is None:
            self.project_workspace_page = self._ensure_legacy_project_workspace_page()

        if self.project_center_page is not self.legacy_project_center_page:
            self.project_center_page.open_project_requested.connect(self._open_project_workspace)
            self.project_center_page.open_legacy_requested.connect(self._open_legacy)
        if self.project_workspace_page is not self.legacy_project_workspace_page:
            self.project_workspace_page.back_requested.connect(self._open_project_center)
            self.project_workspace_page.open_legacy_requested.connect(self._open_legacy)

        self.nav: SideNav | None = None
        self.legacy_stack: QStackedWidget | None = None
        self.legacy_shell: QSplitter | None = None
        self.situation_page: SituationPage | None = None
        self.workspace_page: WorkspacePage | None = None
        self.event_page: EventPage | None = None
        self.report_page: ReportCenterPage | None = None
        self._pages: dict[str, QWidget] = {}

        if self.shell_stack.indexOf(self.project_center_page) < 0:
            self.shell_stack.addWidget(self.project_center_page)
        if self.shell_stack.indexOf(self.project_workspace_page) < 0:
            self.shell_stack.addWidget(self.project_workspace_page)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.top_bar)
        layout.addWidget(self.shell_stack)
        self.setCentralWidget(root)
        self.top_bar.setVisible(False)

        self._lm.language_changed.connect(self._retranslate)

    def _record_qml_fallback(self, surface: str, exc: BaseException) -> None:
        message = f"{surface}: {exc}"
        self._qml_fallback_reasons.append(message)
        record_qml_fallback(surface, exc)

    def _retranslate(self) -> None:
        self.setWindowTitle(tr("app.title"))
        if self.nav is not None:
            self.nav.refresh_labels()

    def _ensure_legacy_project_center_page(self) -> ProjectCenterPage:
        if self.legacy_project_center_page is None:
            self.legacy_project_center_page = ProjectCenterPage(self.context.command_bus)
            self.legacy_project_center_page.open_project_requested.connect(self._open_project_workspace)
            self.legacy_project_center_page.open_legacy_requested.connect(self._open_legacy)
            if self.shell_stack.indexOf(self.legacy_project_center_page) < 0:
                self.shell_stack.addWidget(self.legacy_project_center_page)
        return self.legacy_project_center_page

    def _ensure_legacy_project_workspace_page(self) -> ProjectWorkspacePage:
        if self.legacy_project_workspace_page is None:
            self.legacy_project_workspace_page = ProjectWorkspacePage(self.context.command_bus, self.workspace_context)
            self.legacy_project_workspace_page.back_requested.connect(self._open_project_center)
            self.legacy_project_workspace_page.open_legacy_requested.connect(self._open_legacy)
            if self.shell_stack.indexOf(self.legacy_project_workspace_page) < 0:
                self.shell_stack.addWidget(self.legacy_project_workspace_page)
        return self.legacy_project_workspace_page

    def _ensure_legacy_shell(self) -> None:
        if self.legacy_shell is not None:
            return
        self.nav = SideNav()
        self.nav.set_items(_NAV_KEYS)
        self.legacy_stack = QStackedWidget()

        self.situation_page = SituationPage(self.context.command_bus)
        self.workspace_page = WorkspacePage(self.context.command_bus)
        self.event_page = EventPage(self.context.command_bus)
        self.report_page = ReportCenterPage(self.context.command_bus)
        self.situation_page.open_workspace.connect(self._open_workspace)
        self.situation_page.open_event.connect(self._open_event)
        self.workspace_page.task_started.connect(self._on_task_started)
        self.workspace_page.task_finished.connect(self._on_task_finished)

        self._pages = {
            "situation": self.situation_page,
            "workspace": self.workspace_page,
            "events": self.event_page,
            "report": self.report_page,
        }

        for _key, page_key in _NAV_KEYS:
            page = self._pages[page_key]
            self.legacy_stack.addWidget(page)

        self.nav.page_selected.connect(self.legacy_stack.setCurrentIndex)
        self.nav.page_selected.connect(self._on_nav_changed)
        self.nav.setCurrentRow(0)

        self.legacy_shell = QSplitter()
        self.legacy_shell.addWidget(self.nav)
        self.legacy_shell.addWidget(self.legacy_stack)
        self.legacy_shell.setChildrenCollapsible(False)
        self.legacy_shell.setHandleWidth(1)
        self.legacy_shell.setSizes([232, 1248])
        self.shell_stack.addWidget(self.legacy_shell)

    def _apply_theme(self) -> None:
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(C.BG_DARK))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(C.TEXT_PRIMARY))
        palette.setColor(QPalette.ColorRole.Base, QColor(C.BG_BASE))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(C.BG_SURFACE))
        palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(C.ACCENT_CYAN))
        palette.setColor(QPalette.ColorRole.ToolTipText, QColor(C.BG_DARK))
        palette.setColor(QPalette.ColorRole.Text, QColor(C.TEXT_PRIMARY))
        palette.setColor(QPalette.ColorRole.Button, QColor(C.BG_SURFACE))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(C.TEXT_PRIMARY))
        palette.setColor(QPalette.ColorRole.BrightText, QColor(C.DANGER))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(C.ACCENT))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(C.TEXT_ON_ACCENT))
        self.setPalette(palette)

        self.setStyleSheet(global_stylesheet())

    def _on_nav_changed(self, idx: int) -> None:
        if self.nav is None or self.legacy_stack is None or idx < 0 or idx >= len(_NAV_KEYS):
            return
        page_key = _NAV_KEYS[idx][1]
        legacy_project_id = self.workspace_page.current_project_id if self.workspace_page is not None else ""
        cur_proj = self.workspace_context.current_project_id or legacy_project_id

        if page_key == "workspace" and self.workspace_page is not None:
            self.workspace_page.activate()
        elif page_key == "events" and cur_proj and self.event_page is not None:
            self.event_page.set_project(cur_proj)
        elif page_key == "report" and cur_proj and self.report_page is not None:
            self.report_page.set_project(cur_proj)

    def _open_workspace(self) -> None:
        self._open_legacy("workspace")

    def _open_project_center(self) -> None:
        self.project_center_page.refresh()
        self.top_bar.setVisible(False)
        self.shell_stack.setCurrentWidget(self.project_center_page)

    def _open_project_workspace(self, project_id: str, action: str = "open") -> None:
        action = str(action or "open")
        workspace_page = self.project_workspace_page
        workspace_page.set_project(project_id)
        if self.situation_page is not None:
            self.situation_page.set_project(project_id)
        self.top_bar.setVisible(False)
        self.shell_stack.setCurrentWidget(workspace_page)
        if action != "open":
            workspace_page.perform_action(action)

    def _open_legacy(self, target: str = "workspace") -> None:
        if target == "project_center" and self.project_center_page is not self.legacy_project_center_page:
            legacy_center = self._ensure_legacy_project_center_page()
            legacy_center.refresh()
            self.top_bar.setVisible(False)
            self.shell_stack.setCurrentWidget(legacy_center)
            return
        if (
            target in {"data", "download", "preprocess", "run", "report", "reanalyze", "settings"}
            and self.project_workspace_page is not self.legacy_project_workspace_page
        ):
            legacy_workspace = self._ensure_legacy_project_workspace_page()
            project_id = self.workspace_context.current_project_id
            if project_id:
                legacy_workspace.set_project(project_id)
            self.top_bar.setVisible(False)
            self.shell_stack.setCurrentWidget(legacy_workspace)
            if target == "data":
                legacy_workspace._open_data_dialog()
            elif target == "download":
                legacy_workspace._open_download_dialog()
            elif target == "preprocess":
                legacy_workspace._open_preprocess_dialog()
            elif target == "run":
                legacy_workspace._open_task_management_dialog()
            elif target == "report":
                legacy_workspace.perform_action("report")
            elif target == "reanalyze":
                legacy_workspace.perform_action("start_analysis")
            elif target == "settings":
                legacy_workspace._open_settings_dialog()
            return
        if target == "workspace" and self.project_workspace_page is not self.legacy_project_workspace_page:
            legacy_workspace = self._ensure_legacy_project_workspace_page()
            project_id = self.workspace_context.current_project_id
            if project_id:
                legacy_workspace.set_project(project_id)
            self.top_bar.setVisible(False)
            self.shell_stack.setCurrentWidget(legacy_workspace)
            return
        project_id = self.workspace_context.current_project_id
        self._ensure_legacy_shell()
        if self.nav is None or self.legacy_stack is None or self.legacy_shell is None or self.workspace_page is None:
            return
        self.top_bar.setVisible(True)
        self.shell_stack.setCurrentWidget(self.legacy_shell)
        if target in {"workspace", "data", "download", "run", "preprocess"}:
            self.nav.setCurrentRow(1)
            self.legacy_stack.setCurrentIndex(1)
            if target == "download":
                self.workspace_page.open_download(project_id)
            elif target == "data":
                self.workspace_page.open_data(project_id)
            elif target == "run":
                self.workspace_page.open_task_run()
            elif target == "preprocess":
                if project_id:
                    self.workspace_page.preprocess_page.set_project(project_id)
                self.workspace_page.tabs.setCurrentWidget(self.workspace_page.preprocess_page)
            else:
                self.workspace_page.activate()
            return
        if target == "events":
            self.nav.setCurrentRow(2)
            self.legacy_stack.setCurrentIndex(2)
            if project_id and self.event_page is not None:
                self.event_page.set_project(project_id)
            return
        if target == "report":
            self.nav.setCurrentRow(3)
            self.legacy_stack.setCurrentIndex(3)
            if project_id and self.report_page is not None:
                self.report_page.set_project(project_id)
            return
        self.nav.setCurrentRow(0)
        self.legacy_stack.setCurrentIndex(0)

    def _on_task_started(self, project_id: str, task_id: str) -> None:
        self.workspace_context.set_project(project_id, self.workspace_context.current_project_name)
        self.workspace_context.set_run(task_id)
        self.project_workspace_page.set_project(project_id)
        if self.legacy_project_workspace_page is not None and self.project_workspace_page is not self.legacy_project_workspace_page:
            self.legacy_project_workspace_page.set_project(project_id)
        self.shell_stack.setCurrentWidget(self.project_workspace_page)
        if self.situation_page is not None:
            self.situation_page.set_project(project_id)

    def _on_task_finished(self, project_id: str, task_id: str, status: str) -> None:
        _ = task_id
        self.project_workspace_page.set_project(project_id)
        if self.legacy_project_workspace_page is not None and self.project_workspace_page is not self.legacy_project_workspace_page:
            self.legacy_project_workspace_page.set_project(project_id)
        if self.situation_page is not None:
            self.situation_page.set_project(project_id)
        if status in {"COMPLETED", "PARTIAL_COMPLETED"} and self.situation_page is not None:
            self.situation_page.refresh()
        self.shell_stack.setCurrentWidget(self.project_workspace_page)

    def _open_event(self, event_id: str) -> None:
        self._ensure_legacy_shell()
        if self.nav is None or self.legacy_stack is None or self.event_page is None or self.situation_page is None:
            return
        self.shell_stack.setCurrentWidget(self.legacy_shell)
        self.nav.setCurrentRow(2)
        self.legacy_stack.setCurrentIndex(2)
        self.event_page.set_project(self.situation_page.project_id)
        self.event_page.set_event(event_id)


def run(context: AppContext) -> int:
    app = QApplication.instance() or QApplication([])
    win = MainWindow(context)
    win.show()
    return app.exec()

