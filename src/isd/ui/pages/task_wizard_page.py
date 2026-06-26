"""Three-step task launcher for the standard monitoring workflow."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.application.task_templates import build_quick_monitoring_config
from isd.ui.theme import C, page_title_style


_TERMINAL_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED", "FAILED", "CANCELLED"}
_SUCCESS_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED"}


class TaskWizardPage(QWidget):
    """A deliberately narrow happy path; advanced controls remain in legacy tabs."""

    task_started = Signal(str, str)  # project_id, task_id
    task_finished = Signal(str, str, str)  # project_id, task_id, status
    open_download_requested = Signal(str)
    open_data_requested = Signal(str)

    def __init__(self, bus) -> None:
        super().__init__()
        self.bus = bus
        self._projects: dict[str, dict] = {}
        self._stations: list[dict] = []
        self._file_count = 0
        self._condition_summary: dict | None = None
        self._config: dict | None = None
        self._active_task_id: str | None = None
        self._active_project_id: str | None = None
        self._monitor_timer = QTimer(self)
        self._monitor_timer.timeout.connect(self._poll_active_task)

        self.project_selector = QComboBox()
        self.project_selector.currentIndexChanged.connect(self._load_project_context)
        self.data_summary = QLabel()
        self.data_summary.setWordWrap(True)
        self.data_hint = QLabel()
        self.data_hint.setWordWrap(True)
        self.data_hint.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")

        self.profile_selector = QComboBox()
        self.profile_selector.addItem("快速监测（推荐）", "quick")
        self.profile_selector.addItem("标准诊断（即将提供）", "standard")
        self.profile_hint = QLabel("默认计算 ROTI、AATR、IAATR、S4C；任务完成后自动诊断并融合区域事件。")
        self.profile_hint.setWordWrap(True)
        self.review = QTextEdit()
        self.review.setReadOnly(True)
        self.stack = QStackedWidget()
        self.back_button = QPushButton("上一步")
        self.next_button = QPushButton("下一步")
        self.start_button = QPushButton("创建并启动分析")
        self.start_button.setEnabled(False)
        self.back_button.clicked.connect(self._back)
        self.next_button.clicked.connect(self._next)
        self.start_button.clicked.connect(self._start)
        self._build_ui()
        self._load_projects()

    @property
    def current_project_id(self) -> str | None:
        value = self.project_selector.currentData()
        return str(value) if value else None

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        title = QLabel("三步启动分析")
        title.setStyleSheet(page_title_style())
        root.addWidget(title)
        subtitle = QLabel("1. 选择数据  →  2. 选择方案  →  3. 预检并启动")
        subtitle.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px; padding-bottom: 8px;")
        root.addWidget(subtitle)

        step_one = QWidget()
        one = QVBoxLayout(step_one)
        one.addWidget(QLabel("第一步：选择已有项目数据"))
        one.addWidget(self.project_selector)
        one.addWidget(self.data_summary)
        one.addWidget(self.data_hint)
        one.addStretch()
        self.stack.addWidget(step_one)

        step_two = QWidget()
        two = QVBoxLayout(step_two)
        two.addWidget(QLabel("第二步：选择分析方案"))
        two.addWidget(self.profile_selector)
        two.addWidget(self.profile_hint)
        two.addStretch()
        self.stack.addWidget(step_two)

        step_three = QWidget()
        three = QVBoxLayout(step_three)
        three.addWidget(QLabel("第三步：任务预检"))
        three.addWidget(self.review, 1)
        self.stack.addWidget(step_three)
        root.addWidget(self.stack, 1)

        actions = QHBoxLayout()
        actions.addWidget(self.back_button)
        actions.addStretch()
        actions.addWidget(self.next_button)
        actions.addWidget(self.start_button)
        root.addLayout(actions)
        self._update_actions()

    def _load_projects(self) -> None:
        response = self.bus.dispatch(channels.PROJECT_LIST)
        projects = response.data if response.success and isinstance(response.data, list) else []
        self.project_selector.blockSignals(True)
        self.project_selector.clear()
        self._projects = {str(project["id"]): project for project in projects if project.get("id")}
        for project in projects:
            self.project_selector.addItem(str(project.get("name") or "未命名项目"), project.get("id"))
        self.project_selector.blockSignals(False)
        if projects:
            self.project_selector.setCurrentIndex(0)
            self._load_project_context()
        else:
            self.data_summary.setText("暂无项目。")
            self.data_hint.setText("请先在“项目与数据”中创建项目，或在“数据下载”中准备观测数据。")
            self._file_count = 0
            self._stations = []
            self._condition_summary = None
            self._update_actions()

    def _load_project_context(self) -> None:
        project_id = self.current_project_id
        response = self.bus.dispatch(channels.PROJECT_GET_STATIONS, {"projectId": project_id}) if project_id else None
        self._stations = response.data if response and response.success and isinstance(response.data, list) else []
        files_response = self.bus.dispatch(channels.PROJECT_GET_FILES, {"projectId": project_id}) if project_id else None
        self._file_count = len(files_response.data or []) if files_response and files_response.success else 0
        condition_response = self.bus.dispatch(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": project_id}) if project_id else None
        self._condition_summary = (
            condition_response.data
            if condition_response and condition_response.success and isinstance(condition_response.data, dict)
            else None
        )
        station_count = len(self._stations)
        grade_label = str((self._condition_summary or {}).get("grade_label") or "未评估")
        condition_text = str((self._condition_summary or {}).get("summary") or "尚未形成分析等级。")
        self.data_summary.setText(f"已发现 {station_count} 个站点、{self._file_count} 个数据文件。分析等级：{grade_label}。\n{condition_text}")
        self.data_hint.setText(self._data_readiness_hint())
        self._config = None
        self.start_button.setEnabled(False)
        self._update_actions()

    def _data_readiness_hint(self) -> str:
        if not self.current_project_id:
            return "请选择一个项目。"
        if self._file_count <= 0:
            return "当前项目还没有数据文件。建议先进入“数据下载”获取 RINEX / 星历等文件。"
        if not self._stations:
            return "已有文件但还未识别到有效站点。建议进入“项目与数据”重新扫描或检查文件格式。"
        if self._condition_summary:
            limitations = self._condition_summary.get("limitations") or []
            recommendations = self._condition_summary.get("recommendations") or []
            lines = []
            if limitations:
                lines.append("限制：" + "；".join(str(x) for x in limitations[:2]))
            if recommendations:
                lines.append("建议：" + "；".join(str(x) for x in recommendations[:2]))
            return "\n".join(lines) if lines else "数据已具备快速监测条件，可以进入下一步。"
        return "数据已具备快速监测条件，可以进入下一步。"
    def _next(self) -> None:
        if self.stack.currentIndex() == 0 and not self._can_enter_scheme_step():
            return
        if self.stack.currentIndex() == 1 and self.profile_selector.currentData() != "quick":
            QMessageBox.information(self, "提示", "标准诊断方案将在后续版本开放，请先使用快速监测。")
            return
        if self.stack.currentIndex() == 1:
            self._prepare_review()
        self.stack.setCurrentIndex(min(2, self.stack.currentIndex() + 1))
        self._update_actions()

    def _can_enter_scheme_step(self) -> bool:
        if not self.current_project_id:
            QMessageBox.information(self, "还不能启动", "请先选择一个项目。")
            return False
        if self._file_count <= 0:
            reply = QMessageBox.question(
                self,
                "缺少数据文件",
                "当前项目还没有数据文件，是否前往“数据下载”？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._request_download()
            return False
        if not self._stations:
            reply = QMessageBox.question(
                self,
                "未识别到站点",
                "已有文件但未识别到有效站点，是否前往“项目与数据”检查并重新扫描？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._request_data()
            return False
        return True

    def _back(self) -> None:
        self.stack.setCurrentIndex(max(0, self.stack.currentIndex() - 1))
        self._update_actions()

    def _prepare_review(self) -> None:
        project_id = self.current_project_id
        project = self._projects.get(str(project_id))
        if not project:
            self.review.setPlainText("请选择项目。")
            self.start_button.setEnabled(False)
            return
        self._config = build_quick_monitoring_config(project, self._stations)
        response = self.bus.dispatch(channels.TASK_VALIDATE, {"config": self._config})
        if not response.success or not response.data:
            self.review.setPlainText("任务预检失败。请检查项目文件和参数配置。")
            self.start_button.setEnabled(False)
            return
        issues = response.data.get("issues") or []
        can_run = bool(response.data.get("canRun"))
        condition = self._condition_summary or {}
        condition_lines = [
            f"分析等级：{condition.get('grade_label') or '未评估'}",
            f"数据条件：{condition.get('summary') or '暂无分析等级摘要。'}",
        ]
        if condition.get("limitations"):
            condition_lines.append("限制说明：" + "；".join(str(x) for x in condition.get("limitations", [])[:3]))
        summary = [
            "将创建一个快速监测任务，并在完成后自动生成站点级风险事件与区域级扰动事件。",
            "",
            *condition_lines,
            "",
            f"站点：{', '.join(self._config['station_ids']) or '无'}",
            f"日期：{self._config['date_range']['start']} 至 {self._config['date_range']['end']}",
            f"指标：{', '.join(self._config['metrics'])}",
            f"系统：{', '.join(self._config['systems']) or '无'}",
            "",
            "预检结果：可启动" if can_run else "预检结果：存在阻断问题",
        ]
        for issue in issues:
            prefix = "[阻断]" if issue.get("blocking") else "[提示]"
            recommendation = issue.get("recommendation")
            line = f"{prefix} {issue.get('code')}: {issue.get('message')}"
            if recommendation:
                line += f"；建议：{recommendation}"
            summary.append(line)
        self.review.setPlainText("\n".join(summary))
        self.start_button.setEnabled(can_run)

    def _start(self) -> None:
        if not self._config or not self.current_project_id:
            return
        project_name = self.project_selector.currentText() or "监测任务"
        name = f"{project_name} · 快速监测"
        created = self.bus.dispatch(channels.TASK_CREATE, {"name": name, "config": self._config})
        if not created.success or not created.data:
            QMessageBox.critical(self, "任务创建失败", created.error.message if created.error else "未知错误")
            return
        task_id = created.data["task"]["id"]
        started = self.bus.dispatch(channels.TASK_START, {"taskId": task_id})
        if not started.success:
            QMessageBox.critical(self, "任务启动失败", started.error.message if started.error else "未知错误")
            return
        self._active_task_id = task_id
        self._active_project_id = self.current_project_id
        self.review.append(
            f"\n任务已启动：{task_id}\n软件将切换到“任务运行”页；完成后会自动回到“运行态势”查看结论。"
        )
        self.start_button.setEnabled(False)
        self.task_started.emit(self._active_project_id, task_id)
        self._monitor_timer.start(2500)

    def _poll_active_task(self) -> None:
        if not self._active_task_id or not self._active_project_id:
            self._monitor_timer.stop()
            return
        response = self.bus.dispatch(channels.TASK_GET, {"taskId": self._active_task_id})
        if not response.success or not response.data:
            return
        task = response.data.get("task") or {}
        status = str(task.get("status") or "")
        runtime = response.data.get("runtime") or {}
        if runtime:
            progress = float(runtime.get("progress") or 0.0)
            self.review.append(f"运行进度：{progress:.0%}")
        if status in _TERMINAL_STATUSES:
            self._monitor_timer.stop()
            task_id = self._active_task_id
            project_id = self._active_project_id
            if status in _SUCCESS_STATUSES:
                self.review.append("\n任务已完成，风险诊断与区域事件融合已自动执行。")
            else:
                self.review.append(f"\n任务结束：{status}。请在“任务运行”页查看错误信息。")
            self._active_task_id = None
            self._active_project_id = None
            self.task_finished.emit(project_id, task_id, status)

    def _request_download(self) -> None:
        if self.current_project_id:
            self.open_download_requested.emit(self.current_project_id)

    def _request_data(self) -> None:
        if self.current_project_id:
            self.open_data_requested.emit(self.current_project_id)

    def _update_actions(self) -> None:
        index = self.stack.currentIndex()
        self.back_button.setEnabled(index > 0)
        self.next_button.setVisible(index < 2)
        self.next_button.setEnabled(bool(self.current_project_id) if index == 0 else True)
        self.start_button.setVisible(index == 2)






