from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.ui.pages.task_page import TaskManagementPage
from isd.ui.project_shell.style import (
    apply_product_table_style,
    product_caption_style,
    product_dialog_stylesheet,
    product_section_label_style,
    product_title_style,
    product_workspace_text_box_style,
)


_SUCCESS_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED"}
_TERMINAL_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED", "FAILED", "CANCELLED"}


class WorkspaceRunDialog(QDialog):
    """Workspace-native run center for the current project."""

    def __init__(self, bus, project: dict, parent=None) -> None:
        super().__init__(parent)
        self.bus = bus
        self.project = project
        self.project_id = str(project.get("id") or "")
        self.project_name = str(project.get("name") or "未命名项目")
        self._tasks: list[dict] = []
        self._selected_task: dict | None = None

        self.setWindowTitle(f"运行中心 · {self.project_name}")
        self.resize(1220, 820)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self.setStyleSheet(product_dialog_stylesheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel(f"运行中心 · {self.project_name}")
        title.setStyleSheet(product_title_style())
        self.subtitle = QLabel("查看当前项目的分析运行、子任务进度、成果和事件产出。")
        self.subtitle.setStyleSheet(product_caption_style())
        title_box.addWidget(title)
        title_box.addWidget(self.subtitle)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("secondary", "true")
        self.refresh_btn.clicked.connect(self.refresh)
        self.open_dir_btn = QPushButton("打开任务目录")
        self.open_dir_btn.setProperty("secondary", "true")
        self.open_dir_btn.clicked.connect(self.open_selected_task_directory)
        header.addLayout(title_box, 1)
        header.addWidget(self.refresh_btn)
        header.addWidget(self.open_dir_btn)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_overview_tab(), "运行概览")
        self.advanced_page = TaskManagementPage(self.bus)
        self.advanced_page._refresh_task_list()
        self.tabs.addTab(self.advanced_page, "高级管理")
        layout.addWidget(self.tabs, 1)

    def _build_overview_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(10)

        self.summary_box = QTextEdit()
        self.summary_box.setReadOnly(True)
        self.summary_box.setMaximumHeight(110)
        self.summary_box.setStyleSheet(product_workspace_text_box_style())
        layout.addWidget(self.summary_box)

        body = QHBoxLayout()
        body.setSpacing(12)

        left = QVBoxLayout()
        run_label = QLabel("运行记录")
        run_label.setStyleSheet(product_section_label_style())
        left.addWidget(run_label)
        self.task_table = QTableWidget(0, 7)
        self.task_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.task_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.task_table.setHorizontalHeaderLabels(["状态", "名称", "进度", "成果", "事件", "创建时间", "运行ID"])
        self.task_table.horizontalHeader().setStretchLastSection(True)
        apply_product_table_style(self.task_table)
        self.task_table.itemSelectionChanged.connect(self._on_task_selected)
        left.addWidget(self.task_table, 1)
        body.addLayout(left, 3)

        right = QVBoxLayout()
        detail_label = QLabel("运行详情")
        detail_label.setStyleSheet(product_section_label_style())
        right.addWidget(detail_label)
        self.detail_box = QTextEdit()
        self.detail_box.setReadOnly(True)
        self.detail_box.setStyleSheet(product_workspace_text_box_style())
        right.addWidget(self.detail_box, 1)
        self.tech_toggle = QPushButton("技术详情 ▸")
        self.tech_toggle.setProperty("secondary", "true")
        self.tech_toggle.setCheckable(True)
        self.tech_toggle.clicked.connect(self._toggle_technical_detail)
        right.addWidget(self.tech_toggle)
        self.technical_box = QTextEdit()
        self.technical_box.setReadOnly(True)
        self.technical_box.setMaximumHeight(92)
        self.technical_box.setStyleSheet(product_workspace_text_box_style())
        self.technical_box.hide()
        right.addWidget(self.technical_box)
        subtask_label = QLabel("子任务")
        subtask_label.setStyleSheet(product_section_label_style())
        right.addWidget(subtask_label)
        self.subtask_table = QTableWidget(0, 5)
        self.subtask_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.subtask_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.subtask_table.setHorizontalHeaderLabels(["状态", "测站", "日期", "进度", "错误"])
        self.subtask_table.horizontalHeader().setStretchLastSection(True)
        apply_product_table_style(self.subtask_table)
        right.addWidget(self.subtask_table, 1)
        body.addLayout(right, 2)

        layout.addLayout(body, 1)
        return page

    def refresh(self) -> None:
        response = self.bus.dispatch(channels.TASK_LIST, {"projectId": self.project_id})
        rows = response.data if response.success and isinstance(response.data, list) else []
        self._tasks = sorted(
            [row for row in rows if str(row.get("project_id") or "") == self.project_id],
            key=lambda row: row.get("started_at") or row.get("created_at") or "",
            reverse=True,
        )
        self._render_summary()
        self._render_task_table()
        self.advanced_page._refresh_task_list()

    def _render_summary(self) -> None:
        total = len(self._tasks)
        running = sum(1 for task in self._tasks if task.get("status") == "RUNNING")
        completed = sum(1 for task in self._tasks if task.get("status") in _SUCCESS_STATUSES)
        failed = sum(1 for task in self._tasks if task.get("status") == "FAILED")
        latest = self._tasks[0] if self._tasks else {}
        lines = [
            f"项目：{self.project_name}",
            f"运行记录：{total} 条；正在运行：{running}；已完成：{completed}；失败：{failed}",
            f"最近运行：{latest.get('name') or '暂无'} · {self._status_label(latest.get('status')) if latest else '—'}",
        ]
        if latest:
            lines.append(f"最近时间：{latest.get('started_at') or latest.get('created_at') or '—'}")
        self.summary_box.setPlainText("\n".join(lines))

    def _render_task_table(self) -> None:
        self.task_table.blockSignals(True)
        self.task_table.setRowCount(len(self._tasks))
        for row, task in enumerate(self._tasks):
            detail = self._task_detail(str(task.get("id") or ""))
            subtasks = detail.get("subTasks") or []
            runtime = detail.get("runtime") or {}
            project_id = str(task.get("project_id") or "")
            task_id = str(task.get("id") or "")
            result_count = self._count_results(project_id, task_id)
            station_events = self._count_events(project_id, task_id, regional=False)
            regional_events = self._count_events(project_id, task_id, regional=True)
            progress = self._progress_value(str(task.get("status") or ""), subtasks, runtime)
            values = [
                self._status_label(task.get("status")),
                task.get("name") or "未命名分析",
                f"{progress:.0%}",
                str(result_count),
                f"{station_events}/{regional_events}",
                task.get("created_at") or "—",
                task_id,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, task_id)
                if col in {2, 3, 4}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.task_table.setItem(row, col, item)
        self.task_table.resizeColumnsToContents()
        self.task_table.setColumnHidden(6, True)
        self.task_table.blockSignals(False)
        if self._tasks:
            self.task_table.selectRow(0)
        else:
            self._render_empty_detail()

    def _on_task_selected(self) -> None:
        selected = self.task_table.selectedItems()
        if not selected:
            self._render_empty_detail()
            return
        task_id = str(selected[0].data(Qt.ItemDataRole.UserRole) or "")
        task = next((row for row in self._tasks if str(row.get("id") or "") == task_id), None)
        if not task:
            self._render_empty_detail()
            return
        self._selected_task = task
        self._render_task_detail(task)

    def _render_task_detail(self, task: dict) -> None:
        task_id = str(task.get("id") or "")
        detail = self._task_detail(task_id)
        full_task = detail.get("task") or task
        subtasks = detail.get("subTasks") or []
        runtime = detail.get("runtime") or {}
        config = full_task.get("config") or {}
        progress = self._progress_value(str(full_task.get("status") or ""), subtasks, runtime)
        lines = [
            f"名称：{full_task.get('name') or '未命名分析'}",
            f"状态：{self._status_label(full_task.get('status'))}",
            f"进度：{progress:.0%}",
            f"处理链：{full_task.get('chain_level') or '—'}",
            f"采样模式：{full_task.get('sampling_mode') or '—'}",
            f"测站：{self._join(config.get('station_ids') or []) or '—'}",
            f"指标：{self._join(config.get('metrics') or []) or '—'}",
            f"系统：{self._join(config.get('systems') or []) or '—'}",
            f"时间范围：{(config.get('date_range') or {}).get('start') or '—'} → {(config.get('date_range') or {}).get('end') or '—'}",
            f"创建时间：{full_task.get('created_at') or '—'}",
            f"开始时间：{full_task.get('started_at') or '—'}",
            f"结束时间：{full_task.get('finished_at') or '—'}",
            f"摘要：{full_task.get('summary') or '—'}",
            f"错误：{full_task.get('latest_error') or '—'}",
        ]
        self.detail_box.setPlainText("\n".join(lines))
        self.technical_box.setPlainText(
            "\n".join(
                [
                    f"运行 ID：{task_id or '—'}",
                    f"项目 ID：{self.project_id or '—'}",
                    f"子任务数量：{len(subtasks)}",
                ]
            )
        )
        self._render_subtasks(subtasks)

    def _render_subtasks(self, subtasks: list[dict]) -> None:
        self.subtask_table.setRowCount(len(subtasks))
        for row, subtask in enumerate(subtasks):
            values = [
                self._status_label(subtask.get("status")),
                subtask.get("station_id") or "—",
                subtask.get("date") or "—",
                self._number(subtask.get("progress")),
                subtask.get("error_message") or subtask.get("latest_error") or "—",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.subtask_table.setItem(row, col, item)
        self.subtask_table.resizeColumnsToContents()

    def _render_empty_detail(self) -> None:
        self._selected_task = None
        self.detail_box.setPlainText("当前项目暂无运行记录。")
        if hasattr(self, "technical_box"):
            self.technical_box.setPlainText("")
        self.subtask_table.setRowCount(0)

    def _toggle_technical_detail(self) -> None:
        visible = self.tech_toggle.isChecked()
        self.technical_box.setVisible(visible)
        self.tech_toggle.setText("技术详情 ▾" if visible else "技术详情 ▸")

    def open_selected_task_directory(self) -> None:
        if not self._selected_task:
            QMessageBox.information(self, "未选择运行", "请先选择一条运行记录。")
            return
        directory = self._task_directory(self._selected_task)
        if not directory.exists():
            QMessageBox.information(self, "目录不存在", f"暂未找到任务目录：\n{directory}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory.resolve())))

    def _task_detail(self, task_id: str) -> dict:
        response = self.bus.dispatch(channels.TASK_GET, {"taskId": task_id})
        return response.data if response.success and isinstance(response.data, dict) else {}

    def _count_results(self, project_id: str, task_id: str) -> int:
        response = self.bus.dispatch(channels.RESULT_LIST, {"projectId": project_id, "taskId": task_id})
        return len(response.data or []) if response.success else 0

    def _count_events(self, project_id: str, task_id: str, *, regional: bool) -> int:
        channel = channels.REGIONAL_EVENT_LIST if regional else channels.RISK_EVENT_LIST
        response = self.bus.dispatch(channel, {"projectId": project_id, "taskId": task_id})
        return len(response.data or []) if response.success else 0

    def _task_directory(self, task: dict) -> Path:
        task_id = str(task.get("id") or "")
        root = Path(str(self.project.get("root_path") or "workspace/projects"))
        candidate = root / self.project_id / "tasks" / task_id
        return candidate if candidate.exists() else root / self.project_id

    @staticmethod
    def _progress_value(status: str, subtasks: list[dict], runtime: dict) -> float:
        if runtime and runtime.get("progress") is not None:
            try:
                return max(0.0, min(1.0, float(runtime.get("progress") or 0.0)))
            except (TypeError, ValueError):
                pass
        if status in _TERMINAL_STATUSES:
            return 1.0
        if subtasks:
            done = sum(1 for item in subtasks if item.get("status") in _SUCCESS_STATUSES)
            return max(0.05, min(0.95, done / max(len(subtasks), 1)))
        if status == "RUNNING":
            return 0.2
        return 0.0

    @staticmethod
    def _status_label(status: object) -> str:
        return {
            "PENDING": "等待中",
            "QUEUED": "排队中",
            "RUNNING": "正在分析",
            "COMPLETED": "已完成",
            "PARTIAL_COMPLETED": "部分完成",
            "FAILED": "失败",
            "CANCELLED": "已取消",
        }.get(str(status or ""), str(status or "未知"))

    @staticmethod
    def _join(values: list[object], limit: int = 8) -> str:
        items = [str(item) for item in values if item]
        text = "、".join(items[:limit])
        if len(items) > limit:
            text += f" 等 {len(items)} 项"
        return text

    @staticmethod
    def _number(value: object) -> str:
        try:
            return f"{float(value):.0%}"
        except (TypeError, ValueError):
            return "—"
