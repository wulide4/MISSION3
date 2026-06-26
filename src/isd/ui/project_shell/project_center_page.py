from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.ui.theme import C


_STATUS_LABELS = {
    "EMPTY": "待添加数据",
    "READY": "可分析",
    "RUNNING": "运行中",
    "COMPLETED": "已完成",
    "PARTIAL_COMPLETED": "部分完成",
    "FAILED": "异常",
    "CANCELLED": "已取消",
}


class TaskCenterMapCanvas(QFrame):
    """Lightweight task-center map preview; no online map and no workspace coupling."""

    def __init__(self) -> None:
        super().__init__()
        self._stations: list[dict] = []
        self._station_events: list[dict] = []
        self._regional_event_count = 0
        self._empty_message = "当前任务暂无空间数据\n打开任务后添加 RINEX 观测数据，或在线下载观测数据。"
        self.setMinimumHeight(520)

    def set_preview_data(
        self,
        stations: list[dict],
        station_events: list[dict],
        regional_event_count: int,
        empty_message: str | None = None,
    ) -> None:
        self._stations = stations
        self._station_events = station_events
        self._regional_event_count = regional_event_count
        if empty_message:
            self._empty_message = empty_message
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#dde2e8"))

        canvas = self.rect().adjusted(34, 34, -34, -34)
        self._draw_background(painter, canvas)
        bounds = self._bounds()
        if not bounds:
            self._draw_empty_state(painter)
            return
        self._draw_regional_hint(painter, canvas)
        self._draw_stations(painter, canvas, bounds)
        self._draw_legend(painter)

    def _draw_background(self, painter: QPainter, rect) -> None:
        grid_color = QColor("#cfd6de")
        grid_color.setAlpha(120)
        painter.setPen(QPen(grid_color, 1))
        for i in range(1, 5):
            x = rect.left() + rect.width() * i / 5
            y = rect.top() + rect.height() * i / 5
            painter.drawLine(int(x), rect.top(), int(x), rect.bottom())
            painter.drawLine(rect.left(), int(y), rect.right(), int(y))
        border_color = QColor("#bac4ce")
        border_color.setAlpha(150)
        painter.setPen(QPen(border_color, 1))
        painter.drawRoundedRect(QRectF(rect), 22, 22)

    def _draw_empty_state(self, painter: QPainter) -> None:
        painter.setPen(QColor("#334155"))
        font = painter.font()
        font.setPointSize(15)
        font.setBold(True)
        painter.setFont(font)
        lines = self._empty_message.splitlines()
        center = self.rect().center()
        painter.drawText(center.x() - 180, center.y() - 18, 360, 28, Qt.AlignmentFlag.AlignCenter, lines[0])
        if len(lines) > 1:
            font.setPointSize(10)
            font.setBold(False)
            painter.setFont(font)
            painter.setPen(QColor("#64748b"))
            painter.drawText(center.x() - 250, center.y() + 12, 500, 28, Qt.AlignmentFlag.AlignCenter, lines[1])

    def _draw_regional_hint(self, painter: QPainter, rect) -> None:
        if self._regional_event_count <= 0:
            return
        painter.setBrush(QBrush(QColor(255, 170, 64, 24)))
        painter.setPen(QPen(QColor("#f59e0b"), 1, Qt.PenStyle.DashLine))
        margin_x = rect.width() * 0.18
        margin_y = rect.height() * 0.18
        painter.drawEllipse(QRectF(rect).adjusted(margin_x, margin_y, -margin_x, -margin_y))

    def _draw_stations(self, painter: QPainter, rect, bounds: tuple[float, float, float, float]) -> None:
        event_by_station = self._event_by_station()
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        for index, station in enumerate(self._stations):
            point = self._project_point(station.get("longitude"), station.get("latitude"), rect, bounds)
            if not point:
                continue
            station_key = str(station.get("station_code") or station.get("id") or "")
            station_event = event_by_station.get(station_key) or event_by_station.get(str(station.get("id") or ""))
            level = str((station_event or {}).get("assessment", {}).get("risk_level") or "")
            color = self._station_color(level, bool(station_event))
            radius = 5 if station_event else 4
            painter.setBrush(QBrush(QColor(color)))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.drawEllipse(point, radius, radius)
            label = station_key[:6]
            if label:
                dx, dy = self._label_offset(index)
                painter.setPen(QColor("#263241"))
                painter.drawText(int(point.x() + dx), int(point.y() + dy), label)

    def _draw_legend(self, painter: QPainter) -> None:
        items = [("普通测站", "#2f95f0"), ("站点事件", "#f97316")]
        if self._regional_event_count > 0:
            items.append(("区域事件", "#f59e0b"))
        x = self.rect().left() + 38
        y = self.rect().bottom() - 34
        painter.setPen(QColor("#475569"))
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        for text, color in items:
            painter.setBrush(QBrush(QColor(color)))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.drawEllipse(QPointF(x, y - 4), 4, 4)
            painter.setPen(QColor("#334155"))
            painter.drawText(x + 12, y, text)
            x += 74

    def _bounds(self) -> tuple[float, float, float, float] | None:
        points = [self._lon_lat(row.get("longitude"), row.get("latitude")) for row in self._stations]
        valid = [point for point in points if point]
        if not valid:
            return None
        lons = [point[0] for point in valid]
        lats = [point[1] for point in valid]
        min_lon, max_lon = min(lons), max(lons)
        min_lat, max_lat = min(lats), max(lats)
        lon_pad = max((max_lon - min_lon) * 0.18, 0.5)
        lat_pad = max((max_lat - min_lat) * 0.18, 0.5)
        return min_lon - lon_pad, max_lon + lon_pad, min_lat - lat_pad, max_lat + lat_pad

    def _project_point(self, lon: object, lat: object, rect, bounds: tuple[float, float, float, float]) -> QPointF | None:
        point = self._lon_lat(lon, lat)
        if not point:
            return None
        lon_value, lat_value = point
        min_lon, max_lon, min_lat, max_lat = bounds
        x_ratio = (lon_value - min_lon) / max(max_lon - min_lon, 1e-9)
        y_ratio = (lat_value - min_lat) / max(max_lat - min_lat, 1e-9)
        return QPointF(rect.left() + rect.width() * x_ratio, rect.bottom() - rect.height() * y_ratio)

    def _event_by_station(self) -> dict[str, dict]:
        mapping: dict[str, dict] = {}
        for event in self._station_events:
            station_id = str(event.get("station_id") or "")
            if station_id:
                mapping[station_id] = event
        return mapping

    @staticmethod
    def _lon_lat(lon: object, lat: object) -> tuple[float, float] | None:
        try:
            return float(lon), float(lat)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _station_color(level: str, has_event: bool) -> str:
        if level in {"HIGH", "SEVERE"}:
            return "#ef4444"
        if has_event:
            return "#f97316"
        return "#2f95f0"

    @staticmethod
    def _label_offset(index: int) -> tuple[int, int]:
        offsets = [(10, -9), (10, 15), (-38, -9), (-38, 15), (14, 3)]
        return offsets[index % len(offsets)]


class TaskCenterSpatialPreview(QFrame):
    """Spatial-first task preview panel for the task center."""

    def __init__(self) -> None:
        super().__init__()
        self.setStyleSheet("background: transparent; border: none;")
        self.canvas = TaskCenterMapCanvas()
        self.canvas.setParent(self)

        self.title_panel = QFrame(self)
        self.title_panel.setStyleSheet(self._overlay_style())
        title_layout = QVBoxLayout(self.title_panel)
        title_layout.setContentsMargins(14, 10, 14, 10)
        title_layout.setSpacing(3)
        self.title_label = QLabel("请选择一个任务")
        self.title_label.setStyleSheet(f"font-size: 22px; font-weight: 900; color: {C.TEXT_PRIMARY}; background: transparent;")
        self.status_label = QLabel("—")
        self.status_label.setStyleSheet(f"font-size: 13px; color: {C.TEXT_SECONDARY}; background: transparent;")
        title_layout.addWidget(self.title_label)
        title_layout.addWidget(self.status_label)

        self.metrics_panel = QFrame(self)
        self.metrics_panel.setStyleSheet(self._overlay_style())
        metrics_layout = QGridLayout(self.metrics_panel)
        metrics_layout.setContentsMargins(14, 10, 14, 10)
        metrics_layout.setHorizontalSpacing(18)
        metrics_layout.setVerticalSpacing(7)
        self.station_count_value = self._metric_value()
        self.station_events_value = self._metric_value()
        self.regional_events_value = self._metric_value()
        self.highest_risk_value = self._metric_value()
        self.avg_confidence_value = self._metric_value()
        for index, (label, value) in enumerate(
            [
                ("站点", self.station_count_value),
                ("站点事件", self.station_events_value),
                ("区域事件", self.regional_events_value),
                ("最高风险", self.highest_risk_value),
                ("可信度", self.avg_confidence_value),
            ]
        ):
            row = index // 2
            col = (index % 2) * 2
            metrics_layout.addWidget(self._metric_caption(label), row, col)
            metrics_layout.addWidget(value, row, col + 1, alignment=Qt.AlignmentFlag.AlignRight)

        self.actions_panel = QFrame(self)
        self.actions_panel.setStyleSheet(self._overlay_style())
        actions_layout = QHBoxLayout(self.actions_panel)
        actions_layout.setContentsMargins(10, 8, 10, 8)
        actions_layout.setSpacing(10)
        self.open_btn = QPushButton("打开任务")
        self.report_btn = QPushButton("生成报告")
        self.report_btn.setProperty("secondary", "true")
        self.add_data_btn = QPushButton("添加数据")
        self.add_data_btn.setProperty("secondary", "true")
        self.secondary_action = "report"
        actions_layout.addWidget(self.open_btn)
        actions_layout.addWidget(self.report_btn)
        actions_layout.addWidget(self.add_data_btn)

    def set_context(self, name: str, status_text: str, summary: dict) -> None:
        self.title_label.setText(name)
        self.status_label.setText(status_text)
        self.station_count_value.setText(str(summary.get("station_count", 0)))
        self.station_events_value.setText(str(summary.get("station_event_count", 0)))
        self.regional_events_value.setText(str(summary.get("regional_event_count", 0)))
        self.highest_risk_value.setText(ProjectCenterPage._risk_label(summary.get("highest_risk")))
        self.avg_confidence_value.setText(ProjectCenterPage._percent(summary.get("average_confidence")))
        has_data = bool(summary.get("file_count"))
        status = str(summary.get("status") or "EMPTY")
        report_ready = bool(
            summary.get("result_count")
            or summary.get("station_event_count")
            or summary.get("regional_event_count")
        )
        if not has_data:
            self.secondary_action = "add_data"
            self.report_btn.hide()
            self.add_data_btn.show()
            self.add_data_btn.setText("添加数据")
            self.add_data_btn.setEnabled(True)
        elif status == "RUNNING":
            self.secondary_action = "run"
            self.report_btn.setText("查看运行")
            self.report_btn.setEnabled(True)
            self.report_btn.show()
            self.add_data_btn.hide()
        elif status in {"FAILED", "CANCELLED"}:
            self.secondary_action = "run"
            self.report_btn.setText("查看问题")
            self.report_btn.setEnabled(True)
            self.report_btn.show()
            self.add_data_btn.hide()
        elif status in {"COMPLETED", "PARTIAL_COMPLETED"}:
            self.secondary_action = "report"
            self.report_btn.setText("生成报告")
            self.report_btn.setEnabled(report_ready)
            self.report_btn.setToolTip("" if report_ready else "当前任务暂无可生成报告的结果")
            self.report_btn.show()
            self.add_data_btn.hide()
        else:
            self.secondary_action = "start_analysis"
            self.report_btn.setText("开始分析")
            self.report_btn.setEnabled(True)
            self.report_btn.show()
            self.add_data_btn.hide()
        self.canvas.set_preview_data(
            list(summary.get("stations") or []),
            list(summary.get("station_events") or []),
            int(summary.get("regional_event_count") or 0),
        )
        self._position_overlays()

    def set_empty(self, title: str = "还没有任务", status: str = "点击左侧底部“新建任务”开始。") -> None:
        self.title_label.setText(title)
        self.status_label.setText(status)
        for label in [
            self.station_count_value,
            self.station_events_value,
            self.regional_events_value,
            self.highest_risk_value,
            self.avg_confidence_value,
        ]:
            label.setText("—")
        self.report_btn.hide()
        self.add_data_btn.show()
        self.secondary_action = "add_data"
        self.canvas.set_preview_data([], [], 0)
        self._position_overlays()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_overlays()

    def _position_overlays(self) -> None:
        self.canvas.setGeometry(self.rect())
        margin = 20
        title_width = min(430, max(300, self.width() - 340))
        self.title_panel.setGeometry(margin, margin, title_width, 74)
        metrics_width = 344
        self.metrics_panel.setGeometry(max(margin, self.width() - metrics_width - margin), margin, metrics_width, 112)
        self.actions_panel.adjustSize()
        actions_width = self.actions_panel.sizeHint().width()
        actions_height = self.actions_panel.sizeHint().height()
        self.actions_panel.setGeometry(
            max(margin, self.width() - actions_width - margin),
            max(margin, self.height() - actions_height - margin),
            actions_width,
            actions_height,
        )
        self.title_panel.raise_()
        self.metrics_panel.raise_()
        self.actions_panel.raise_()

    @staticmethod
    def _overlay_style() -> str:
        return """
            QFrame {
                background: rgba(17, 24, 39, 218);
                border: 1px solid rgba(148, 163, 184, 0.16);
                border-radius: 12px;
            }
        """

    @staticmethod
    def _metric_caption(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 12px; color: {C.TEXT_SECONDARY}; background: transparent;")
        return label

    @staticmethod
    def _metric_value() -> QLabel:
        label = QLabel("—")
        label.setStyleSheet(f"font-size: 15px; font-weight: 900; color: {C.TEXT_PRIMARY}; background: transparent;")
        return label


class TaskListCard(QFrame):
    """Compact visual card used inside the task list."""

    def __init__(self, title: str, status: str, events: str, risk: str, updated: str) -> None:
        super().__init__()
        self.setObjectName("taskListCard")
        self._selected = False
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.accent = QFrame()
        self.accent.setFixedWidth(3)
        self.accent.setStyleSheet("background: #2f95f0; border: none; border-radius: 1px;")
        outer.addWidget(self.accent)

        layout = QVBoxLayout()
        layout.setContentsMargins(11, 8, 11, 8)
        layout.setSpacing(3)
        self.title_label = QLabel(title)
        self.status_label = QLabel(status)
        self.events_label = QLabel(events)
        self.risk_label = QLabel(risk)
        self.updated_label = QLabel(updated)
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 900; color: #f8fbff; background: transparent;")
        self.status_label.setStyleSheet("font-size: 12px; color: #aebbd0; background: transparent;")
        self.events_label.setStyleSheet("font-size: 12px; color: #d2dbea; background: transparent;")
        self.risk_label.setStyleSheet("font-size: 12px; font-weight: 800; color: #e8eef8; background: transparent;")
        self.updated_label.setStyleSheet("font-size: 11px; color: #8fa0b7; background: transparent;")
        self.risk_label.setVisible(bool(risk))
        for label in [self.title_label, self.status_label, self.events_label, self.risk_label, self.updated_label]:
            layout.addWidget(label)
        outer.addLayout(layout, 1)
        self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.accent.setVisible(selected)
        if selected:
            self.setStyleSheet(
                """
                QFrame#taskListCard {
                    background: #1b2535;
                    border: 1px solid rgba(47, 149, 240, 0.72);
                    border-radius: 10px;
                }
                """
            )
        else:
            self.setStyleSheet(
                """
                QFrame#taskListCard {
                    background: #141b27;
                    border: 1px solid rgba(115, 132, 160, 0.10);
                    border-radius: 10px;
                }
                QFrame#taskListCard:hover {
                    background: #182231;
                    border-color: rgba(140, 158, 190, 0.24);
                }
                """
            )


class ProjectCenterPage(QWidget):
    """Task-center entry page for the project-centered workflow."""

    open_project_requested = Signal(str, str)
    open_legacy_requested = Signal(str)

    def __init__(self, bus) -> None:
        super().__init__()
        self.bus = bus
        self._projects: list[dict] = []
        self._summaries: dict[str, dict] = {}
        self._filter_key = "ALL"
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self.setStyleSheet(
            f"""
            QLineEdit {{
                background: #0d1422;
                color: {C.TEXT_PRIMARY};
                border: 1px solid rgba(148, 163, 184, 0.18);
                border-radius: 6px;
                padding: 7px 10px;
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border-color: rgba(47, 149, 240, 0.58);
            }}
            QPushButton[filter="true"] {{
                background: transparent;
                color: {C.TEXT_SECONDARY};
                border: 1px solid rgba(148, 163, 184, 0.16);
                border-radius: 14px;
                padding: 0 8px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton[filter="true"]:checked {{
                background: rgba(47, 149, 240, 0.08);
                color: #6bb8ff;
                border-color: rgba(47, 149, 240, 0.72);
            }}
            QPushButton[filter="true"]:hover:!checked {{
                background: rgba(148, 163, 184, 0.08);
                color: {C.TEXT_PRIMARY};
            }}
            QPushButton[createTask="true"] {{
                background: #2f95f0;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 0 14px;
                font-size: 14px;
                font-weight: 900;
            }}
            QPushButton[createTask="true"]:hover {{
                background: #3aa2ff;
            }}
            """
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        title = QLabel("任务中心")
        title.setStyleSheet(f"font-size: 30px; font-weight: 900; color: {C.TEXT_PRIMARY};")
        subtitle = QLabel("管理 GNSS 电离层扰动分析任务，打开任务后进入地图工作区。")
        subtitle.setStyleSheet(f"font-size: 13px; color: {C.TEXT_SECONDARY};")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box, 1)

        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("secondary", "true")
        self.refresh_btn.clicked.connect(lambda: self.refresh())
        header.addWidget(self.refresh_btn)
        root.addLayout(header)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_task_list_panel())
        splitter.addWidget(self._build_preview_panel())
        splitter.setSizes([360, 980])
        root.addWidget(splitter, 1)

    def _build_task_list_panel(self) -> QWidget:
        panel = QFrame()
        panel.setMinimumWidth(330)
        panel.setMaximumWidth(380)
        panel.setStyleSheet(self._panel_style())
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setFixedHeight(36)
        self.search_edit.setPlaceholderText("搜索任务名称、状态或风险")
        self.search_edit.textChanged.connect(self._render_project_list)
        layout.addWidget(self.search_edit)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        for key, label in [
            ("ALL", "全部"),
            ("READY", "可分析"),
            ("RUNNING", "运行中"),
            ("DONE", "已完成"),
            ("ERROR", "异常"),
        ]:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setFixedHeight(28)
            btn.setProperty("filter", "true")
            btn.clicked.connect(lambda _checked=False, value=key: self._set_filter(value))
            self.filter_group.addButton(btn)
            filter_row.addWidget(btn)
            if key == "ALL":
                btn.setChecked(True)
        layout.addLayout(filter_row)

        self.project_list = QListWidget()
        self.project_list.currentItemChanged.connect(self._on_project_selected)
        self.project_list.itemDoubleClicked.connect(lambda *_: self._open_selected_project("open"))
        self.project_list.setStyleSheet(
            """
            QListWidget {
                background: transparent;
                border: none;
                color: #eef4ff;
                outline: none;
                font-size: 13px;
            }
            QListWidget::item {
                background: transparent;
                border: none;
                margin: 3px 0;
                padding: 0;
            }
            QListWidget::item:selected {
                background: transparent;
                border: none;
                color: white;
            }
            QListWidget::item:hover:!selected {
                background: transparent;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 7px;
            }
            QScrollBar::handle:vertical {
                background: #3a4658;
                border-radius: 3px;
                min-height: 28px;
            }
            QScrollBar::handle:vertical:hover {
                background: #536276;
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0;
            }
            """
        )
        layout.addWidget(self.project_list, 1)

        self.create_btn = QPushButton("+ 新建任务")
        self.create_btn.setFixedHeight(42)
        self.create_btn.setProperty("createTask", "true")
        self.create_btn.clicked.connect(self._create_project)
        layout.addWidget(self.create_btn)
        return panel

    def _build_preview_panel(self) -> QWidget:
        panel = QFrame()
        panel.setStyleSheet("background: transparent; border: none;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.spatial_preview = TaskCenterSpatialPreview()
        self.open_btn = self.spatial_preview.open_btn
        self.report_btn = self.spatial_preview.report_btn
        self.add_data_btn = self.spatial_preview.add_data_btn
        self.open_btn.clicked.connect(lambda: self._open_selected_project("open"))
        self.report_btn.clicked.connect(lambda: self._open_selected_project(self.spatial_preview.secondary_action))
        self.add_data_btn.clicked.connect(lambda: self._open_selected_project("add_data"))
        layout.addWidget(self.spatial_preview)
        return panel

    def refresh(self, selected_project_id: str | None = None) -> None:
        current_id = selected_project_id or self._selected_project_id()
        response = self.bus.dispatch(channels.PROJECT_LIST, {})
        self._projects = response.data if response.success and isinstance(response.data, list) else []
        self._summaries = {str(project.get("id")): self._build_summary(project) for project in self._projects}
        self._render_project_list(current_id)
        if self.project_list.count():
            selected = False
            for row in range(self.project_list.count()):
                item = self.project_list.item(row)
                if str(item.data(Qt.ItemDataRole.UserRole) or "") == current_id:
                    self.project_list.setCurrentRow(row)
                    selected = True
                    break
            if not selected:
                self.project_list.setCurrentRow(0)
        else:
            self._render_empty_preview()

    def _build_summary(self, project: dict) -> dict:
        project_id = str(project.get("id") or "")
        stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": project_id})
        tasks = self._safe_list(channels.TASK_LIST, {"projectId": project_id})
        latest_task = self._latest_task(tasks)
        task_id = str((latest_task or {}).get("id") or "")
        regional_events = (
            self._safe_list(channels.REGIONAL_EVENT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        station_events = (
            self._safe_list(channels.RISK_EVENT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        results = (
            self._safe_list(channels.RESULT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        condition_response = self.bus.dispatch(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": project_id})
        condition = condition_response.data if condition_response.success and isinstance(condition_response.data, dict) else {}
        status = self._project_status(files, latest_task)
        return {
            "station_count": len(stations),
            "file_count": len(files),
            "obs_count": sum(1 for row in files if str(row.get("kind") or "").upper() == "OBS"),
            "task_count": len(tasks),
            "latest_task": latest_task,
            "stations": stations,
            "station_events": station_events,
            "regional_events": regional_events,
            "result_count": len(results),
            "regional_event_count": len(regional_events),
            "station_event_count": len(station_events),
            "status": status,
            "highest_risk": self._highest_risk(regional_events, station_events),
            "average_confidence": self._average_confidence(regional_events, station_events),
            "metrics": [str(item) for item in (condition.get("available_metrics") or [])],
            "can_run": bool(condition.get("can_run")),
        }

    def _safe_list(self, channel: str, payload: dict) -> list[dict]:
        response = self.bus.dispatch(channel, payload)
        return response.data if response.success and isinstance(response.data, list) else []

    def _set_filter(self, key: str) -> None:
        self._filter_key = key
        self._render_project_list()

    def _render_project_list(self, selected_project_id: str | None = None) -> None:
        keyword = self.search_edit.text().strip().lower()
        current_id = selected_project_id or self._selected_project_id()
        self.project_list.blockSignals(True)
        self.project_list.clear()
        selected_row = -1
        visible_row = 0
        for project in self._projects:
            project_id = str(project.get("id") or "")
            summary = self._summaries.get(project_id, {})
            if not self._matches_filter(str(summary.get("status") or "EMPTY")):
                continue
            name = str(project.get("name") or "未命名任务")
            line = self._task_card_text(project, summary)
            if keyword and keyword not in self._task_search_text(project, summary):
                continue
            card_parts = self._task_card_parts(project, summary)
            item = QListWidgetItem(line)
            item.setData(Qt.ItemDataRole.UserRole, project_id)
            item.setForeground(QColor(C.TEXT_PRIMARY))
            item.setSizeHint(QSize(1, 106))
            self.project_list.addItem(item)
            card = TaskListCard(*card_parts)
            card.set_selected(project_id == current_id)
            self.project_list.setItemWidget(item, card)
            if project_id == current_id:
                selected_row = visible_row
            visible_row += 1
        self.project_list.blockSignals(False)
        if selected_row >= 0 and selected_row < self.project_list.count():
            self.project_list.setCurrentRow(selected_row)
        elif self.project_list.count():
            self.project_list.setCurrentRow(0)
        elif self.project_list.count() == 0:
            self._render_empty_preview()
        self._sync_task_card_selection()

    def _task_card_text(self, project: dict, summary: dict) -> str:
        return "\n".join(self._task_card_parts(project, summary))

    def _task_card_parts(self, project: dict, summary: dict) -> tuple[str, str, str, str, str]:
        status = str(summary.get("status") or "EMPTY")
        risk = self._risk_label(summary.get("highest_risk"))
        confidence = self._percent(summary.get("average_confidence"))
        updated = self._short_datetime(project.get("updated_at") or project.get("created_at"))
        station_event_count = int(summary.get("station_event_count") or 0)
        regional_event_count = int(summary.get("regional_event_count") or 0)
        has_events = bool(station_event_count or regional_event_count)
        return (
            str(project.get("name") or "未命名任务"),
            f"{_STATUS_LABELS.get(status, status)} · {summary.get('station_count', 0)} 站 · "
            f"{summary.get('file_count', 0)} 文件",
            f"站点事件 {station_event_count} · 区域事件 {regional_event_count}" if has_events else "暂无事件结果",
            f"{risk} · 可信度 {confidence}" if has_events else "",
            f"更新：{updated}",
        )

    def _task_search_text(self, project: dict, summary: dict) -> str:
        status = str(summary.get("status") or "EMPTY")
        risk = self._risk_label(summary.get("highest_risk"))
        confidence = self._percent(summary.get("average_confidence"))
        updated = self._short_datetime(project.get("updated_at") or project.get("created_at"))
        return " ".join(
            [
                str(project.get("name") or "未命名任务"),
                _STATUS_LABELS.get(status, status),
                risk,
                confidence,
                updated,
            ]
        ).lower()

    def _matches_filter(self, status: str) -> bool:
        if self._filter_key == "ALL":
            return True
        if self._filter_key == "READY":
            return status == "READY"
        if self._filter_key == "RUNNING":
            return status == "RUNNING"
        if self._filter_key == "DONE":
            return status in {"COMPLETED", "PARTIAL_COMPLETED"}
        if self._filter_key == "ERROR":
            return status in {"FAILED", "CANCELLED"}
        return True

    def _on_project_selected(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        _ = previous
        project_id = str(current.data(Qt.ItemDataRole.UserRole)) if current else ""
        project = self._project_by_id(project_id)
        if project:
            self._render_preview(project)
        else:
            self._render_empty_preview()
        self._sync_task_card_selection()

    def _sync_task_card_selection(self) -> None:
        current = self.project_list.currentItem()
        current_id = str(current.data(Qt.ItemDataRole.UserRole)) if current else ""
        for row in range(self.project_list.count()):
            item = self.project_list.item(row)
            widget = self.project_list.itemWidget(item)
            if isinstance(widget, TaskListCard):
                widget.set_selected(str(item.data(Qt.ItemDataRole.UserRole) or "") == current_id)

    def _render_preview(self, project: dict) -> None:
        project_id = str(project.get("id") or "")
        summary = self._summaries.get(project_id, {})
        status = str(summary.get("status") or "EMPTY")
        name = str(project.get("name") or "未命名任务")
        status_text = (
            f"{_STATUS_LABELS.get(status, status)} · {summary.get('station_count', 0)} 站 · "
            f"{summary.get('file_count', 0)} 文件"
        )
        self.spatial_preview.set_context(name, status_text, summary)

    def _render_empty_preview(self) -> None:
        self.spatial_preview.set_empty()

    def _data_condition_text(self, summary: dict) -> str:
        metrics = summary.get("metrics") or []
        obs_count = int(summary.get("obs_count") or 0)
        file_count = int(summary.get("file_count") or 0)
        file_label = f"{obs_count} 个 OBS 文件" if obs_count else f"{file_count} 个数据文件"
        metric_label = " / ".join(metrics[:6]) if metrics else "暂无"
        return f"{summary.get('station_count', 0)} 个站点 · {file_label}\n可用指标：{metric_label}"

    def _create_project(self) -> None:
        name, ok = QInputDialog.getText(self, "新建任务", "请输入任务名称：")
        if not ok or not name.strip():
            return
        root_path = Path("workspace/projects").resolve()
        root_path.mkdir(parents=True, exist_ok=True)
        response = self.bus.dispatch(
            channels.PROJECT_CREATE,
            {
                "name": name.strip(),
                "description": "从任务中心创建",
                "rootPath": str(root_path),
            },
        )
        if not response.success:
            QMessageBox.critical(self, "创建失败", response.error.message if response.error else "创建任务失败")
            return
        project_id = str((response.data or {}).get("id") or "")
        self.refresh(project_id or None)

    def _open_selected_project(self, action: str = "open") -> None:
        project_id = self._selected_project_id()
        if not project_id:
            QMessageBox.information(self, "请选择任务", "请先选择一个任务。")
            return
        self.open_project_requested.emit(project_id, action or "open")

    def _selected_project_id(self) -> str | None:
        item = self.project_list.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _project_by_id(self, project_id: str) -> dict | None:
        return next((project for project in self._projects if str(project.get("id") or "") == project_id), None)

    @staticmethod
    def _latest_task(tasks: list[dict]) -> dict | None:
        if not tasks:
            return None
        return sorted(tasks, key=lambda row: row.get("started_at") or row.get("created_at") or "", reverse=True)[0]

    @staticmethod
    def _project_status(files: list[dict], latest_task: dict | None) -> str:
        if latest_task:
            return str(latest_task.get("status") or "READY")
        return "READY" if files else "EMPTY"

    @staticmethod
    def _highest_risk(regional_events: list[dict], station_events: list[dict]) -> str:
        best = "NORMAL"
        for event in regional_events:
            best = ProjectCenterPage._max_risk(best, str(event.get("risk_level") or "NORMAL"))
        for event in station_events:
            best = ProjectCenterPage._max_risk(best, str((event.get("assessment") or {}).get("risk_level") or "NORMAL"))
        return best if regional_events or station_events else ""

    @staticmethod
    def _average_confidence(regional_events: list[dict], station_events: list[dict]) -> float | None:
        values: list[float] = []
        for event in regional_events:
            try:
                values.append(float(event.get("confidence_score")))
            except (TypeError, ValueError):
                pass
        for event in station_events:
            try:
                values.append(float((event.get("assessment") or {}).get("confidence_score")))
            except (TypeError, ValueError):
                pass
        return sum(values) / len(values) if values else None

    @staticmethod
    def _max_risk(left: str, right: str) -> str:
        order = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}
        return right if order.get(right, 0) > order.get(left, 0) else left

    @staticmethod
    def _risk_label(level: object) -> str:
        return {
            "NORMAL": "正常",
            "LOW": "低风险",
            "MEDIUM": "中风险",
            "HIGH": "高风险",
            "SEVERE": "严重",
            "": "—",
            None: "—",
        }.get(level, str(level or "—"))

    @staticmethod
    def _percent(value: object) -> str:
        try:
            return f"{float(value):.0%}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _short_datetime(value: object) -> str:
        text = str(value or "").strip()
        if not text:
            return "—"
        text = text.replace("T", " ").replace("Z", "")
        return text[:16] if len(text) >= 16 else text

    @staticmethod
    def _status_color(status: str) -> str:
        return {
            "EMPTY": C.TEXT_SECONDARY,
            "READY": C.INFO,
            "RUNNING": C.SUCCESS,
            "COMPLETED": C.INFO,
            "PARTIAL_COMPLETED": C.WARNING,
            "FAILED": C.DANGER,
            "CANCELLED": C.WARNING,
        }.get(status, C.TEXT_PRIMARY)

    @staticmethod
    def _panel_style() -> str:
        return "background: #101722; border: none; border-radius: 14px;"

    @staticmethod
    def _section_title_style() -> str:
        return f"font-size: 15px; font-weight: 800; color: {C.TEXT_PRIMARY};"

    @staticmethod
    def _caption_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 13px; color: {C.TEXT_SECONDARY};")
        return label

    @staticmethod
    def _value_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 21px; font-weight: 900; color: {C.TEXT_PRIMARY};")
        return label

    @staticmethod
    def _metric_card(title: str, value_label: QLabel) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            """
            QFrame {
                background: #151f2f;
                border: 1px solid rgba(115, 132, 160, 0.18);
                border-radius: 12px;
            }
            """
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)
        caption = QLabel(title)
        caption.setStyleSheet(f"font-size: 12px; color: {C.TEXT_MUTED}; background: transparent;")
        value_label.setStyleSheet(value_label.styleSheet() + " background: transparent;")
        layout.addWidget(caption)
        layout.addWidget(value_label)
        return card
