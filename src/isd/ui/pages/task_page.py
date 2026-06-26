from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.application.task_templates import build_quick_monitoring_config
from isd.ui.i18n import tr
from isd.ui.theme import C, danger_btn_style, page_title_style, section_label_style


_STATUS_COLORS = {
    "DRAFT": C.TEXT_MUTED,
    "READY": C.INFO,
    "QUEUED": C.INFO,
    "RUNNING": C.SUCCESS,
    "PAUSED": C.WARNING,
    "STOPPING": C.WARNING,
    "COMPLETED": C.INFO,
    "PARTIAL_COMPLETED": C.WARNING,
    "FAILED": C.DANGER,
    "CANCELLED": C.WARNING,
}
_TERMINAL_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED", "FAILED", "CANCELLED"}
_SUCCESS_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED"}


class TaskManagementPage(QWidget):
    """Operator-facing task console for the standard workflow."""

    def __init__(self, bus) -> None:
        super().__init__()
        self.bus = bus
        self._refresh_timer: QTimer | None = None
        self._selected_task_id: str | None = None
        self._tasks: list[dict] = []
        self._projects: dict[str, str] = {}
        self._stat_values: dict[str, QLabel] = {}
        self._build_ui()
        self._start_auto_refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(12)

        title = QLabel("项目运行")
        title.setStyleSheet(page_title_style())
        subtitle = QLabel("新建项目、启动分析并查看每次运行记录。")
        subtitle.setStyleSheet(section_label_style())
        root.addWidget(title)
        root.addWidget(subtitle)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(8)
        left_layout.addWidget(QLabel("运行记录"))
        self.task_list = QListWidget()
        self.task_list.currentItemChanged.connect(self._on_task_selected)
        left_layout.addWidget(self.task_list, 1)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(10)

        self.summary_frame = QFrame()
        self.summary_frame.setStyleSheet(
            f"background: {C.BG_SURFACE}; border: 1px solid {C.BORDER}; border-radius: 8px;"
        )
        summary_layout = QVBoxLayout(self.summary_frame)
        summary_layout.setContentsMargins(14, 12, 14, 12)
        self.current_title = QLabel("请选择运行记录")
        self.current_title.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {C.TEXT_PRIMARY};")
        self.current_meta = QLabel("—")
        self.current_meta.setStyleSheet(section_label_style())
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("等待分析")
        self.progress.setTextVisible(True)
        summary_layout.addWidget(self.current_title)
        summary_layout.addWidget(self.current_meta)
        summary_layout.addWidget(self.progress)

        stats = QGridLayout()
        for index, (key, label) in enumerate(
            [
                ("status", "状态"),
                ("subtasks", "子任务"),
                ("results", "结果数量"),
                ("events", "风险事件"),
                ("regional", "区域事件"),
                ("time", "时间"),
            ]
        ):
            card = self._stat_card(label)
            self._stat_values[key] = card.findChild(QLabel, "value")
            stats.addWidget(card, index // 3, index % 3)
        summary_layout.addLayout(stats)
        right_layout.addWidget(self.summary_frame)

        body_split = QSplitter(Qt.Orientation.Vertical)
        steps_box = QWidget()
        steps_layout = QVBoxLayout(steps_box)
        steps_layout.setContentsMargins(0, 0, 0, 0)
        steps_layout.addWidget(QLabel("处理步骤"))
        self.step_list = QListWidget()
        steps_layout.addWidget(self.step_list)
        body_split.addWidget(steps_box)

        logs_box = QWidget()
        logs_layout = QVBoxLayout(logs_box)
        logs_layout.setContentsMargins(0, 0, 0, 0)
        logs_layout.addWidget(QLabel("运行日志与问题提示"))
        self.issue_hint = QLabel("请选择一条运行记录查看处理信息。")
        self.issue_hint.setWordWrap(True)
        self.issue_hint.setStyleSheet(
            f"background: {C.BG_BASE}; border: 1px solid {C.BORDER}; border-radius: 6px; "
            f"padding: 8px; color: {C.TEXT_SECONDARY};"
        )
        logs_layout.addWidget(self.issue_hint)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        logs_layout.addWidget(self.log_text, 1)
        body_split.addWidget(logs_box)
        body_split.setSizes([260, 360])
        right_layout.addWidget(body_split, 1)

        splitter.addWidget(right)
        splitter.setSizes([360, 900])
        root.addWidget(splitter, 1)

        actions = QHBoxLayout()
        self.new_project_btn = QPushButton("新建项目")
        self.new_project_btn.setProperty("secondary", "true")
        self.new_project_btn.clicked.connect(self._on_new_project_clicked)
        self.new_task_btn = QPushButton("启动分析")
        self.new_task_btn.setProperty("secondary", "true")
        self.new_task_btn.clicked.connect(self._on_new_task_clicked)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("secondary", "true")
        self.refresh_btn.clicked.connect(self._refresh_task_list)
        self.start_btn = QPushButton("继续运行")
        self.start_btn.setProperty("secondary", "true")
        self.start_btn.clicked.connect(self._start_selected_task)
        self.stop_btn = QPushButton("停止运行")
        self.stop_btn.setProperty("secondary", "true")
        self.stop_btn.clicked.connect(self._stop_selected_task)
        self.delete_btn = QPushButton("删除记录")
        self.delete_btn.setStyleSheet(danger_btn_style())
        self.delete_btn.clicked.connect(self._delete_selected_task)
        self.cleanup_btn = QPushButton("清理已结束记录")
        self.cleanup_btn.setProperty("secondary", "true")
        self.cleanup_btn.clicked.connect(self._cleanup_completed)
        actions.addWidget(self.new_project_btn)
        actions.addWidget(self.new_task_btn)
        actions.addWidget(self.refresh_btn)
        actions.addWidget(self.start_btn)
        actions.addWidget(self.stop_btn)
        actions.addWidget(self.delete_btn)
        actions.addWidget(self.cleanup_btn)
        actions.addStretch()
        root.addLayout(actions)

        self._refresh_task_list()

    def _stat_card(self, label: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            f"background: {C.BG_BASE}; border: 1px solid {C.BORDER}; border-radius: 6px;"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        caption = QLabel(label)
        caption.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        value = QLabel("—")
        value.setObjectName("value")
        value.setStyleSheet(f"color: {C.TEXT_PRIMARY}; font-size: 18px; font-weight: 800;")
        layout.addWidget(caption)
        layout.addWidget(value)
        return card

    def _start_auto_refresh(self) -> None:
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_task_list)
        self._refresh_timer.start(3000)

    def _refresh_task_list(self) -> None:
        current_id = self._selected_task_id
        projects_response = self.bus.dispatch(channels.PROJECT_LIST, {})
        projects = projects_response.data if projects_response.success and isinstance(projects_response.data, list) else []
        self._projects = {str(project.get("id")): str(project.get("name") or "未命名项目") for project in projects}

        task_response = self.bus.dispatch(channels.TASK_LIST, {})
        self._tasks = task_response.data if task_response.success and isinstance(task_response.data, list) else []
        self._tasks = sorted(
            self._tasks,
            key=lambda task: task.get("started_at") or task.get("created_at") or "",
            reverse=True,
        )
        self._render_task_list(current_id)
        if self._selected_task_id:
            self._render_selected_task()
        else:
            self._render_empty_detail()

    def _render_task_list(self, preferred_task_id: str | None) -> None:
        self.task_list.blockSignals(True)
        self.task_list.clear()
        selected_row = -1
        auto_selected = preferred_task_id or self._auto_select_task_id()
        for index, task in enumerate(self._tasks):
            task_id = str(task.get("id") or "")
            status = str(task.get("status") or "UNKNOWN")
            project_name = self._projects.get(str(task.get("project_id") or ""), "未知项目")
            label = (
                f"{self._status_dot(status)} {task.get('name') or '未命名分析'}\n"
                f"{project_name} · {status} · {task_id[:12]}..."
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, task_id)
            item.setForeground(QColor(_STATUS_COLORS.get(status, C.TEXT_PRIMARY)))
            self.task_list.addItem(item)
            if task_id == auto_selected:
                selected_row = index
        self.task_list.blockSignals(False)
        if selected_row >= 0:
            self.task_list.setCurrentRow(selected_row)
            self._selected_task_id = auto_selected
        elif self.task_list.count():
            self.task_list.setCurrentRow(0)
            self._selected_task_id = str(self.task_list.currentItem().data(Qt.ItemDataRole.UserRole))
        else:
            self._selected_task_id = None

    def _auto_select_task_id(self) -> str | None:
        for task in self._tasks:
            if task.get("status") == "RUNNING":
                return str(task.get("id"))
        return str(self._tasks[0].get("id")) if self._tasks else None

    def _on_task_selected(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        _ = previous
        self._selected_task_id = str(current.data(Qt.ItemDataRole.UserRole)) if current else None
        self._render_selected_task()

    def _render_selected_task(self) -> None:
        task_id = self._selected_task_id
        if not task_id:
            self._render_empty_detail()
            return
        response = self.bus.dispatch(channels.TASK_GET, {"taskId": task_id})
        if not response.success or not response.data:
            self._render_empty_detail("任务详情读取失败。")
            return
        task = response.data.get("task") or {}
        subtasks = response.data.get("subTasks") or []
        runtime = response.data.get("runtime") or {}
        project_id = str(task.get("project_id") or "")
        status = str(task.get("status") or "UNKNOWN")
        logs = self._load_logs(task_id)
        result_count = self._count_results(project_id, task_id)
        event_count = self._count_events(project_id, task_id, regional=False)
        regional_count = self._count_events(project_id, task_id, regional=True)
        progress = self._progress_value(status, subtasks, runtime)

        project_name = self._projects.get(project_id, "未知项目")
        self.current_title.setText(str(task.get("name") or "未命名分析"))
        self.current_meta.setText(f"项目：{project_name} · 运行ID：{task_id}")
        self.progress.setValue(int(progress * 100))
        self.progress.setFormat(f"{status} · {progress:.0%}")
        self._set_stat("status", status, color=_STATUS_COLORS.get(status))
        self._set_stat("subtasks", self._subtask_text(subtasks))
        self._set_stat("results", str(result_count))
        self._set_stat("events", str(event_count))
        self._set_stat("regional", str(regional_count))
        self._set_stat("time", self._time_text(task))
        self._render_steps(task, subtasks, logs, result_count, event_count, regional_count)
        self._render_logs(logs)
        self._render_issue_hint(task, logs, event_count, regional_count)

    def _render_empty_detail(self, message: str = "暂无运行记录。") -> None:
        self.current_title.setText("请选择运行记录")
        self.current_meta.setText("—")
        self.progress.setValue(0)
        self.progress.setFormat("等待分析")
        for key in self._stat_values:
            self._set_stat(key, "—")
        self.step_list.clear()
        self.log_text.clear()
        self.issue_hint.setText(message)

    def _render_steps(
        self,
        task: dict,
        subtasks: list[dict],
        logs: list[dict],
        result_count: int,
        event_count: int,
        regional_count: int,
    ) -> None:
        status = str(task.get("status") or "UNKNOWN")
        running_step = self._current_step_key(subtasks)
        log_step_keys = {str(log.get("step_key") or "") for log in logs}
        has_warning = any(str(log.get("level") or "").upper() in {"WARN", "ERROR"} for log in logs)
        steps = [
            ("启动分析", self._step_state(status, started=bool(task.get("started_at")), done=status not in {"READY", "DRAFT", "QUEUED"})),
            ("数据读取与预处理", self._step_state(status, running=bool(running_step), done=result_count > 0 or status in _SUCCESS_STATUSES)),
            ("指标计算", self._step_state(status, running=bool(running_step), done=result_count > 0 or status in _SUCCESS_STATUSES)),
            ("结果保存", self._step_state(status, done=result_count > 0)),
            ("风险诊断", self._diagnosis_state(status, log_step_keys, event_count, has_warning)),
            ("区域事件融合", self._regional_state(status, event_count, regional_count, log_step_keys)),
            ("完成", self._finish_state(status)),
        ]
        self.step_list.clear()
        for label, state in steps:
            item = QListWidgetItem(f"{self._state_icon(state)} {label} · {state}")
            item.setForeground(QColor(self._state_color(state)))
            self.step_list.addItem(item)

    def _render_logs(self, logs: list[dict]) -> None:
        if not logs:
            self.log_text.setPlainText("暂无运行日志。")
            return
        lines = []
        for log in logs[-160:]:
            timestamp = str(log.get("timestamp") or "")
            level = str(log.get("level") or "INFO")
            step = str(log.get("step_key") or "task")
            message = self._human_log_message(str(log.get("message") or ""), step)
            detail = str(log.get("detail") or "")
            line = f"[{timestamp}] {level} · {step} · {message}"
            if detail:
                line += f"\n    {detail}"
            lines.append(line)
        self.log_text.setPlainText("\n".join(lines))

    def _render_issue_hint(self, task: dict, logs: list[dict], event_count: int, regional_count: int) -> None:
        status = str(task.get("status") or "")
        if status == "FAILED":
            self.issue_hint.setText(self._failure_hint(task, logs))
            self.issue_hint.setStyleSheet(self._hint_style(C.DANGER))
            return
        if status in _SUCCESS_STATUSES:
            if regional_count:
                self.issue_hint.setText(
                    f"分析已完成：生成 {event_count} 条站点风险事件，并融合为 {regional_count} 条区域事件。"
                )
            elif event_count:
                self.issue_hint.setText(
                    f"分析已完成：生成 {event_count} 条站点风险事件，但未形成多站一致的区域级扰动。"
                )
            else:
                self.issue_hint.setText("分析已完成：未识别到满足阈值规则的风险事件。")
            self.issue_hint.setStyleSheet(self._hint_style(C.SUCCESS))
            return
        if status == "RUNNING":
            self.issue_hint.setText("分析正在运行。完成后将自动执行风险诊断与区域事件融合。")
            self.issue_hint.setStyleSheet(self._hint_style(C.INFO))
            return
        self.issue_hint.setText("选择运行记录后可查看进度、日志和诊断结果。")
        self.issue_hint.setStyleSheet(self._hint_style(C.TEXT_SECONDARY))

    def _start_selected_task(self) -> None:
        if not self._selected_task_id:
            QMessageBox.warning(self, tr("dlg.warning"), "请先选择一条运行记录。")
            return
        self._start_task(self._selected_task_id)

    def _start_task(self, task_id: str) -> None:
        task = next((item for item in self._tasks if str(item.get("id") or "") == task_id), None)
        status = str((task or {}).get("status") or "")
        if status == "RUNNING":
            QMessageBox.information(self, tr("dlg.info"), "该分析正在运行。")
            return
        if status in _TERMINAL_STATUSES:
            QMessageBox.information(self, tr("dlg.info"), "该分析已结束。如需重新运行，请重新启动一次分析。")
            return
        response = self.bus.dispatch(channels.TASK_START, {"taskId": task_id})
        if response.success:
            self._selected_task_id = task_id
            self._refresh_task_list()
        else:
            QMessageBox.critical(self, tr("dlg.error"), response.error.message if response.error else "分析启动失败")

    def _current_project_id(self) -> str | None:
        if self._selected_task_id:
            task = next((item for item in self._tasks if str(item.get("id") or "") == self._selected_task_id), None)
            if task and task.get("project_id"):
                return str(task.get("project_id"))
        return str(self._tasks[0].get("project_id")) if self._tasks else None

    def _stop_selected_task(self) -> None:
        if not self._selected_task_id:
            QMessageBox.warning(self, tr("dlg.warning"), "请先选择一条运行记录。")
            return
        self.bus.dispatch(channels.TASK_STOP, {"taskId": self._selected_task_id})
        self._refresh_task_list()

    def _delete_selected_task(self) -> None:
        if not self._selected_task_id:
            QMessageBox.warning(self, tr("dlg.warning"), "请先选择一条运行记录。")
            return
        reply = QMessageBox.question(
            self,
            tr("dlg.confirm"),
            f"确定删除这条运行记录 {self._selected_task_id[:20]} 吗？相关结果与诊断事件也会删除。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        response = self.bus.dispatch(channels.TASK_DELETE, {"taskId": self._selected_task_id})
        if response.success:
            self._selected_task_id = None
            self._refresh_task_list()
        else:
            QMessageBox.critical(self, tr("dlg.error"), response.error.message if response.error else "删除失败")

    def _cleanup_completed(self) -> None:
        reply = QMessageBox.question(
            self,
            tr("dlg.confirm"),
            "确定删除所有已完成、失败或取消的运行记录吗？相关结果与诊断事件也会删除。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        deleted = 0
        for task in self._tasks:
            if task.get("status") in _TERMINAL_STATUSES:
                task_id = task.get("id")
                if task_id and self.bus.dispatch(channels.TASK_DELETE, {"taskId": task_id}).success:
                    deleted += 1
        self._selected_task_id = None
        self._refresh_task_list()
        QMessageBox.information(self, tr("dlg.success"), f"已删除 {deleted} 条已结束运行记录。")

    def _on_new_project_clicked(self) -> None:
        name, ok = QInputDialog.getText(self, "新建项目", "请输入项目名称：")
        if not ok or not name.strip():
            return
        root_path = Path("workspace/projects").resolve()
        root_path.mkdir(parents=True, exist_ok=True)
        response = self.bus.dispatch(
            channels.PROJECT_CREATE,
            {
                "name": name.strip(),
                "description": "从项目运行页创建",
                "rootPath": str(root_path),
            },
        )
        if response.success:
            QMessageBox.information(
                self,
                tr("dlg.success"),
                "项目已创建。下一步请到“数据下载”下载数据，或到“项目与数据”导入/扫描已有数据，然后回到这里启动分析。",
            )
            self._refresh_task_list()
        else:
            QMessageBox.critical(self, tr("dlg.error"), response.error.message if response.error else "创建项目失败")
    def _on_new_task_clicked(self) -> None:
        projects_response = self.bus.dispatch(channels.PROJECT_LIST, {})
        projects = projects_response.data if projects_response.success and isinstance(projects_response.data, list) else []
        if not projects:
            QMessageBox.information(self, tr("dlg.info"), "请先新建项目，然后下载或导入数据。")
            return

        current_project_id = self._current_project_id()
        labels = [str(project.get("name") or "未命名项目") for project in projects]
        default_index = 0
        for index, project in enumerate(projects):
            if str(project.get("id") or "") == current_project_id:
                default_index = index
                break
        selected_label, ok = QInputDialog.getItem(self, "启动分析", "选择项目：", labels, default_index, False)
        if not ok:
            return
        project = projects[labels.index(selected_label)]
        project_id = str(project.get("id") or "")
        stations_response = self.bus.dispatch(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        stations = stations_response.data if stations_response.success and isinstance(stations_response.data, list) else []
        if not stations:
            QMessageBox.warning(self, tr("dlg.warning"), "该项目还没有可用站点。请先到“项目与数据”扫描文件，或到“数据下载”准备数据。")
            return

        config = build_quick_monitoring_config(project, stations)
        validation = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
        if not validation.success or not validation.data:
            QMessageBox.critical(self, tr("dlg.error"), validation.error.message if validation.error else "分析预检失败")
            return
        issues = validation.data.get("issues") or []
        can_run = bool(validation.data.get("canRun"))
        blocking = [issue for issue in issues if issue.get("blocking")]
        if not can_run or blocking:
            detail = "\n".join(f"{issue.get('code')}: {issue.get('message')}" for issue in blocking[:8]) or "存在阻断问题。"
            QMessageBox.warning(self, "分析预检未通过", detail)
            return

        task_name = f"{project.get('name') or '未命名项目'} · 快速监测"
        created = self.bus.dispatch(channels.TASK_CREATE, {"name": task_name, "config": config})
        if not created.success or not created.data:
            QMessageBox.critical(self, tr("dlg.error"), created.error.message if created.error else "启动分析失败")
            return
        task_id = str((created.data.get("task") or {}).get("id") or "")
        self._selected_task_id = task_id
        self._refresh_task_list()
        reply = QMessageBox.question(
            self,
            "分析已准备",
            "分析运行记录已创建，是否立即开始计算？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._start_task(task_id)

    def _load_logs(self, task_id: str) -> list[dict]:
        response = self.bus.dispatch(channels.TASK_GET_LOGS, {"taskId": task_id})
        return response.data if response.success and isinstance(response.data, list) else []

    def _count_results(self, project_id: str, task_id: str) -> int:
        if not project_id:
            return 0
        response = self.bus.dispatch(channels.RESULT_LIST, {"projectId": project_id, "taskId": task_id})
        return len(response.data or []) if response.success else 0

    def _count_events(self, project_id: str, task_id: str, *, regional: bool) -> int:
        if not project_id:
            return 0
        channel = channels.REGIONAL_EVENT_LIST if regional else channels.RISK_EVENT_LIST
        response = self.bus.dispatch(channel, {"projectId": project_id, "taskId": task_id})
        return len(response.data or []) if response.success else 0

    def _set_stat(self, key: str, value: str, *, color: str | None = None) -> None:
        label = self._stat_values.get(key)
        if not label:
            return
        label.setText(value)
        label.setStyleSheet(f"color: {color or C.TEXT_PRIMARY}; font-size: 18px; font-weight: 800;")

    @staticmethod
    def _status_dot(status: str) -> str:
        return "●" if status in {"RUNNING", "COMPLETED", "PARTIAL_COMPLETED", "FAILED"} else "○"

    @staticmethod
    def _subtask_text(subtasks: list[dict]) -> str:
        if not subtasks:
            return "0"
        done = sum(1 for item in subtasks if item.get("status") in _SUCCESS_STATUSES)
        return f"{done}/{len(subtasks)}"

    @staticmethod
    def _time_text(task: dict) -> str:
        if task.get("finished_at"):
            return "已结束"
        if task.get("started_at"):
            return "运行中"
        return "未开始"

    @staticmethod
    def _progress_value(status: str, subtasks: list[dict], runtime: dict) -> float:
        if runtime and runtime.get("progress") is not None:
            return max(0.0, min(1.0, float(runtime.get("progress") or 0.0)))
        if status in _SUCCESS_STATUSES:
            return 1.0
        if status in {"FAILED", "CANCELLED"}:
            return 0.0
        if not subtasks:
            return 0.0
        done = sum(1 for item in subtasks if item.get("status") in _SUCCESS_STATUSES)
        running = sum(1 for item in subtasks if item.get("status") == "RUNNING")
        return max(0.0, min(1.0, (done + running * 0.5) / len(subtasks)))

    @staticmethod
    def _current_step_key(subtasks: list[dict]) -> str | None:
        for subtask in subtasks:
            if subtask.get("status") == "RUNNING" and subtask.get("current_step_key"):
                return str(subtask.get("current_step_key"))
        return None

    @staticmethod
    def _step_state(status: str, *, started: bool = False, running: bool = False, done: bool = False) -> str:
        if status == "FAILED":
            return "异常"
        if done:
            return "完成"
        if running or (started and status == "RUNNING"):
            return "运行中"
        if status in _SUCCESS_STATUSES:
            return "完成"
        return "等待"

    @staticmethod
    def _diagnosis_state(status: str, log_step_keys: set[str], event_count: int, has_warning: bool) -> str:
        if "risk_diagnosis" in log_step_keys and not has_warning:
            return "完成"
        if "risk_diagnosis" in log_step_keys and has_warning:
            return "提示"
        if event_count:
            return "完成"
        if status in _SUCCESS_STATUSES:
            return "完成"
        if status == "RUNNING":
            return "等待"
        return "等待"

    @staticmethod
    def _regional_state(status: str, event_count: int, regional_count: int, log_step_keys: set[str]) -> str:
        if regional_count:
            return "完成"
        if event_count and "risk_diagnosis" in log_step_keys:
            return "完成"
        if status in _SUCCESS_STATUSES:
            return "完成"
        return "等待"

    @staticmethod
    def _finish_state(status: str) -> str:
        if status in _SUCCESS_STATUSES:
            return "完成"
        if status == "FAILED":
            return "异常"
        if status == "CANCELLED":
            return "取消"
        if status == "RUNNING":
            return "运行中"
        return "等待"

    @staticmethod
    def _state_icon(state: str) -> str:
        return {"完成": "✓", "运行中": "●", "异常": "!", "提示": "!", "取消": "×"}.get(state, "○")

    @staticmethod
    def _state_color(state: str) -> str:
        return {
            "完成": C.SUCCESS,
            "运行中": C.ACCENT_CYAN,
            "异常": C.DANGER,
            "提示": C.WARNING,
            "取消": C.WARNING,
        }.get(state, C.TEXT_SECONDARY)

    @staticmethod
    def _hint_style(color: str) -> str:
        return (
            f"background: {C.BG_BASE}; border: 1px solid {color}; border-radius: 6px; "
            f"padding: 8px; color: {C.TEXT_PRIMARY};"
        )

    @staticmethod
    def _human_log_message(message: str, step: str) -> str:
        if step == "risk_diagnosis" and "completed" in message.lower():
            return message.replace("Risk diagnosis completed", "风险诊断完成")
        if "Task completed" in message:
            return "任务计算完成"
        if "failed" in message.lower():
            return message.replace("failed", "失败")
        return message

    @staticmethod
    def _failure_hint(task: dict, logs: list[dict]) -> str:
        latest_error = task.get("latest_error")
        if latest_error:
            return f"任务失败：{latest_error}"
        for log in reversed(logs):
            if str(log.get("level") or "").upper() in {"ERROR", "WARN"}:
                detail = log.get("detail") or log.get("message") or "未知原因"
                return f"任务存在异常：{detail}"
        return "任务失败：请检查输入数据、导航文件和处理日志。"









