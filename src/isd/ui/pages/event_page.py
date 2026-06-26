"""Evidence-first event investigation page."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.ui.pages.situation_page import RISK_COLORS, RISK_ORDER
from isd.ui.theme import C, page_title_style


REGIONAL_PREFIX = "区域"
STATION_PREFIX = "站点"


def _risk_value(level: str | None) -> int:
    return RISK_ORDER.get(str(level or "NORMAL"), 0)


def _risk_color(level: str | None) -> str:
    return RISK_COLORS.get(str(level or "NORMAL"), C.TEXT_PRIMARY)


def _event_id_from_item(item: QListWidgetItem | None) -> str | None:
    if item is None:
        return None
    data = item.data(Qt.ItemDataRole.UserRole)
    if isinstance(data, dict):
        return str(data.get("id") or "") or None
    return str(data or "") or None


class EventPage(QWidget):
    """Browse regional diagnostic events and station-level evidence."""

    def __init__(self, bus) -> None:
        super().__init__()
        self.bus = bus
        self.project_id: str | None = None
        self._station_events: list[dict] = []
        self._regional_events: list[dict] = []
        self._station_event_by_id: dict[str, dict] = {}
        self._regional_event_by_id: dict[str, dict] = {}
        self._pending_event_id: str | None = None

        self.project_selector = QComboBox()
        self.project_selector.currentIndexChanged.connect(self._on_project_changed)
        self.refresh_button = QPushButton("刷新事件")
        self.refresh_button.setProperty("secondary", "true")
        self.refresh_button.clicked.connect(self.refresh)
        self.event_list = QListWidget()
        self.event_list.currentItemChanged.connect(self._show_event)
        self.summary = QTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMinimumHeight(150)

        self.member_table = QTableWidget(0, 6)
        self.member_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.member_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.member_table.setHorizontalHeaderLabels(["站点", "等级", "开始时间", "结束时间", "得分", "触发指标"])
        self.member_table.horizontalHeader().setStretchLastSection(True)
        self.member_table.cellDoubleClicked.connect(self._open_member_event)

        self.evidence_table = QTableWidget(0, 7)
        self.evidence_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.evidence_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.evidence_table.setHorizontalHeaderLabels(
            ["站点", "指标", "阈值", "峰值", "超阈倍数", "权重", "结果来源"]
        )
        self.evidence_table.horizontalHeader().setStretchLastSection(True)
        self._build_ui()
        self._load_projects()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 24)
        root.setSpacing(16)
        header = QHBoxLayout()
        labels = QVBoxLayout()
        title = QLabel("事件研判")
        title.setStyleSheet(page_title_style())
        subtitle = QLabel("区域事件 → 成员站点事件 → 指标证据链，逐级解释风险来源")
        subtitle.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        labels.addWidget(title)
        labels.addWidget(subtitle)
        header.addLayout(labels, 1)
        header.addWidget(QLabel("当前项目"))
        header.addWidget(self.project_selector)
        header.addWidget(self.refresh_button)
        root.addLayout(header)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.event_list)
        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(12, 0, 0, 0)
        detail_layout.addWidget(QLabel("事件结论与质量说明"))
        detail_layout.addWidget(self.summary)
        detail_layout.addWidget(QLabel("成员站点事件（双击可切换到单站事件）"))
        detail_layout.addWidget(self.member_table, 1)
        detail_layout.addWidget(QLabel("指标证据链"))
        detail_layout.addWidget(self.evidence_table, 2)
        splitter.addWidget(detail)
        splitter.setSizes([380, 820])
        root.addWidget(splitter, 1)

    def _load_projects(self) -> None:
        response = self.bus.dispatch(channels.PROJECT_LIST)
        projects = response.data if response.success and isinstance(response.data, list) else []
        self.project_selector.blockSignals(True)
        self.project_selector.clear()
        for project in projects:
            self.project_selector.addItem(str(project.get("name") or "未命名项目"), project.get("id"))
        self.project_selector.blockSignals(False)
        if projects:
            self.project_selector.setCurrentIndex(0)
            self.project_id = self.project_selector.currentData()
            self.refresh()

    def set_project(self, project_id: str | None) -> None:
        if not project_id:
            return
        index = self.project_selector.findData(project_id)
        if index >= 0:
            self.project_selector.setCurrentIndex(index)
        else:
            self.project_id = project_id
            self.refresh()

    def set_event(self, event_id: str) -> None:
        self._pending_event_id = event_id
        if self._select_event(event_id):
            self._pending_event_id = None

    def _on_project_changed(self) -> None:
        self.project_id = self.project_selector.currentData()
        self.refresh()

    def refresh(self) -> None:
        if not self.project_id:
            return
        station_response = self.bus.dispatch(channels.RISK_EVENT_LIST, {"projectId": self.project_id})
        regional_response = self.bus.dispatch(channels.REGIONAL_EVENT_LIST, {"projectId": self.project_id})
        self._station_events = (
            station_response.data if station_response.success and isinstance(station_response.data, list) else []
        )
        self._regional_events = (
            regional_response.data if regional_response.success and isinstance(regional_response.data, list) else []
        )
        self._station_event_by_id = {str(event.get("id")): event for event in self._station_events}
        self._regional_event_by_id = {str(event.get("id")): event for event in self._regional_events}
        self._render_event_list()
        if self._pending_event_id and self._select_event(self._pending_event_id):
            self._pending_event_id = None
            return
        if self.event_list.count():
            self.event_list.setCurrentRow(0)
        else:
            self.summary.setPlainText("暂无风险事件。请先在“数据与任务”中完成计算，并运行风险诊断。")
            self.member_table.setRowCount(0)
            self.evidence_table.setRowCount(0)

    def _render_event_list(self) -> None:
        self.event_list.clear()
        if self._regional_events:
            for event in sorted(
                self._regional_events,
                key=lambda row: (_risk_value(row.get("risk_level")), row.get("start_at") or ""),
                reverse=True,
            ):
                level = str(event.get("risk_level") or "NORMAL")
                item = QListWidgetItem(
                    f"{REGIONAL_PREFIX} · {level} · {len(event.get('station_ids') or [])} 站\n"
                    f"{event.get('start_at') or '未知时间'} 至 {event.get('end_at') or '未知时间'}\n"
                    f"可信度 {float(event.get('confidence_score') or 0):.0%}"
                )
                item.setData(Qt.ItemDataRole.UserRole, {"type": "regional", "id": event.get("id")})
                item.setForeground(QColor(_risk_color(level)))
                self.event_list.addItem(item)
            return

        for event in sorted(
            self._station_events,
            key=lambda row: (_risk_value(row.get("assessment", {}).get("risk_level")), row.get("start_at") or ""),
            reverse=True,
        ):
            assessment = event.get("assessment", {})
            level = str(assessment.get("risk_level") or "NORMAL")
            item = QListWidgetItem(
                f"{STATION_PREFIX} · {level} · {event.get('station_id') or '未知站点'}\n"
                f"{event.get('start_at') or '未知时间'}\n"
                f"{', '.join(event.get('triggered_metrics') or [])}"
            )
            item.setData(Qt.ItemDataRole.UserRole, {"type": "station", "id": event.get("id")})
            item.setForeground(QColor(_risk_color(level)))
            self.event_list.addItem(item)

    def _select_event(self, event_id: str) -> bool:
        for index in range(self.event_list.count()):
            item = self.event_list.item(index)
            if _event_id_from_item(item) == event_id:
                self.event_list.setCurrentItem(item)
                return True
        regional = next(
            (event for event in self._regional_events if event_id in (event.get("member_event_ids") or [])),
            None,
        )
        if regional:
            return self._select_event(str(regional.get("id")))
        return False

    def _show_event(self, item: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        _ = previous
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return
        event_id = str(data.get("id") or "")
        if not event_id:
            return
        if data.get("type") == "regional":
            self._show_regional_event(event_id)
        else:
            self._show_station_event(event_id)

    def _show_regional_event(self, event_id: str) -> None:
        event = self._regional_event_by_id.get(event_id)
        if not event:
            return
        station_ids = event.get("station_ids") or []
        member_ids = event.get("member_event_ids") or []
        members = [self._station_event_by_id[event_id] for event_id in member_ids if event_id in self._station_event_by_id]
        self.summary.setPlainText(
            f"{event.get('summary') or '区域扰动事件'}\n\n"
            f"区域风险：{event.get('risk_level', 'NORMAL')}\n"
            f"风险得分：{float(event.get('score') or 0):.2f}\n"
            f"处理可信度：{float(event.get('confidence_score') or 0):.0%}\n"
            f"规则版本：{event.get('method_version') or '-'}\n"
            f"中心位置：{self._format_coord(event.get('centroid_latitude'))}, "
            f"{self._format_coord(event.get('centroid_longitude'))}\n"
            f"支持站点：{'、'.join(station_ids) if station_ids else '-'}"
        )
        self._render_member_table(members)
        self._render_evidence(member_ids)

    def _show_station_event(self, event_id: str) -> None:
        response = self.bus.dispatch(channels.RISK_EVENT_GET, {"eventId": event_id})
        if not response.success or not response.data:
            return
        event = response.data["event"]
        assessment = event["assessment"]
        quality = "\n".join(f"• {note}" for note in event.get("quality_notes") or []) or "• 无额外质量标记"
        self.summary.setPlainText(
            f"{event['summary']}\n\n"
            f"风险得分：{assessment['score']:.2f}\n"
            f"处理可信度：{assessment['confidence_score']:.0%}\n"
            f"规则版本：{assessment['method_version']}\n\n"
            f"质量说明：\n{quality}"
        )
        self._render_member_table([event])
        self._render_evidence([event_id])

    def _render_member_table(self, members: list[dict]) -> None:
        self.member_table.setRowCount(len(members))
        for row_index, event in enumerate(members):
            assessment = event.get("assessment", {})
            values = [
                event.get("station_id") or "-",
                assessment.get("risk_level") or "NORMAL",
                event.get("start_at") or "-",
                event.get("end_at") or "-",
                f"{float(assessment.get('score') or 0):.2f}",
                "、".join(event.get("triggered_metrics") or []),
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.ItemDataRole.UserRole, event.get("id"))
                self.member_table.setItem(row_index, column, cell)

    def _render_evidence(self, event_ids: list[str]) -> None:
        rows: list[dict] = []
        for event_id in event_ids:
            response = self.bus.dispatch(channels.RISK_EVENT_GET, {"eventId": event_id})
            if not response.success or not response.data:
                continue
            event = response.data.get("event") or {}
            for evidence in response.data.get("evidence") or []:
                rows.append({"event": event, "evidence": evidence})
        self.evidence_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            event = row["event"]
            item_data = row["evidence"]
            values = [
                item_data.get("station_id") or event.get("station_id") or "-",
                item_data.get("metric") or "-",
                self._format_float(item_data.get("threshold"), 3),
                self._format_float(item_data.get("peak_value"), 3),
                "—" if item_data.get("exceedance_ratio") is None else f"{float(item_data['exceedance_ratio']):.2f}×",
                self._format_float(item_data.get("weight"), 2),
                item_data.get("result_id") or "-",
            ]
            for column, value in enumerate(values):
                self.evidence_table.setItem(row_index, column, QTableWidgetItem(str(value)))

    def _open_member_event(self, row: int, column: int) -> None:
        _ = column
        item = self.member_table.item(row, 0)
        if item is None:
            return
        event_id = item.data(Qt.ItemDataRole.UserRole)
        if event_id:
            self._show_station_event(str(event_id))

    @staticmethod
    def _format_float(value: object, precision: int) -> str:
        if value is None:
            return "—"
        try:
            return f"{float(value):.{precision}f}"
        except (TypeError, ValueError):
            return str(value)

    @staticmethod
    def _format_coord(value: object) -> str:
        if value is None:
            return "-"
        try:
            return f"{float(value):.3f}°"
        except (TypeError, ValueError):
            return str(value)
