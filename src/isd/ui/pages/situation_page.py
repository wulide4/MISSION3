"""Risk-first operational situation center."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.ui.theme import C, page_title_style


RISK_COLORS = {
    "NORMAL": C.SUCCESS,
    "LOW": "#ffd54f",
    "MEDIUM": C.WARNING,
    "HIGH": "#ff5252",
    "SEVERE": "#d500f9",
}
RISK_ORDER = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}


def _risk_value(level: str | None) -> int:
    return RISK_ORDER.get(str(level or "NORMAL"), 0)


def _risk_color(level: str | None) -> str:
    return RISK_COLORS.get(str(level or "NORMAL"), C.TEXT_PRIMARY)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


class SituationMap(QWidget):
    """Lightweight station and regional-event spatial view."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(430)
        self._stations: list[dict] = []
        self._station_risks: dict[str, str] = {}
        self._regional_events: list[dict] = []
        self._selected_event_id: str | None = None

    def set_data(
        self,
        stations: list[dict],
        station_events: list[dict],
        regional_events: list[dict] | None = None,
    ) -> None:
        self._stations = [
            station
            for station in stations
            if station.get("latitude") is not None and station.get("longitude") is not None
        ]
        self._regional_events = regional_events or []
        self._station_risks = {}
        for event in self._regional_events:
            level = str(event.get("risk_level") or "NORMAL")
            for station_id in event.get("station_ids") or []:
                current = self._station_risks.get(station_id, "NORMAL")
                if _risk_value(level) >= _risk_value(current):
                    self._station_risks[station_id] = level
        for event in station_events:
            station = event.get("station_id")
            level = event.get("assessment", {}).get("risk_level", "NORMAL")
            if station and _risk_value(level) >= _risk_value(self._station_risks.get(station, "NORMAL")):
                self._station_risks[station] = level
        if self._selected_event_id and not any(e.get("id") == self._selected_event_id for e in self._regional_events):
            self._selected_event_id = None
        self.update()

    def set_selected_event(self, event_id: str | None) -> None:
        self._selected_event_id = event_id
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        _ = event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.fillRect(rect, QColor("#0b1424"))
        painter.setPen(QPen(QColor(C.BORDER), 1))
        painter.drawRoundedRect(rect, 10, 10)
        content = rect.adjusted(34, 30, -34, -34)
        if not self._stations:
            painter.setPen(QColor(C.TEXT_MUTED))
            painter.drawText(content, Qt.AlignmentFlag.AlignCenter, "暂无可定位站点数据")
            return

        projection = self._projection(content)
        selected_event = self._selected_event()
        selected_stations = set(selected_event.get("station_ids") or []) if selected_event else set()

        self._draw_grid(painter, content)
        if selected_event:
            self._draw_selected_region(painter, projection, selected_event, selected_stations)
        self._draw_regional_centers(painter, projection)
        self._draw_stations(painter, projection, selected_stations)
        painter.setPen(QColor(C.TEXT_MUTED))
        painter.drawText(rect.left() + 18, rect.bottom() - 12, "空间分布为近似投影，用于展示站点相对位置与区域扰动范围")

    def _projection(self, content: QRectF):
        lats = [float(station["latitude"]) for station in self._stations]
        lons = [float(station["longitude"]) for station in self._stations]
        for event in self._regional_events:
            if event.get("centroid_latitude") is not None:
                lats.append(float(event["centroid_latitude"]))
            if event.get("centroid_longitude") is not None:
                lons.append(float(event["centroid_longitude"]))
        lat_min, lat_max = min(lats), max(lats)
        lon_min, lon_max = min(lons), max(lons)
        lat_pad = max(2.0, (lat_max - lat_min) * 0.18)
        lon_pad = max(2.0, (lon_max - lon_min) * 0.18)
        lat_min, lat_max = lat_min - lat_pad, lat_max + lat_pad
        lon_min, lon_max = lon_min - lon_pad, lon_max + lon_pad

        def project(latitude: float, longitude: float) -> QPointF:
            x = content.left() + (longitude - lon_min) / max(lon_max - lon_min, 0.01) * content.width()
            y = content.bottom() - (latitude - lat_min) / max(lat_max - lat_min, 0.01) * content.height()
            return QPointF(x, y)

        return project

    @staticmethod
    def _draw_grid(painter: QPainter, content: QRectF) -> None:
        painter.setPen(QPen(QColor("#263957"), 1, Qt.PenStyle.DashLine))
        for fraction in (0.25, 0.5, 0.75):
            x = int(content.left() + content.width() * fraction)
            y = int(content.top() + content.height() * fraction)
            painter.drawLine(x, int(content.top()), x, int(content.bottom()))
            painter.drawLine(int(content.left()), y, int(content.right()), y)

    def _draw_selected_region(self, painter: QPainter, projection, event: dict, selected_stations: set[str]) -> None:
        station_points = []
        for station in self._stations:
            code = str(station.get("station_code") or "")
            if code in selected_stations:
                station_points.append(projection(float(station["latitude"]), float(station["longitude"])))
        center = None
        if event.get("centroid_latitude") is not None and event.get("centroid_longitude") is not None:
            center = projection(float(event["centroid_latitude"]), float(event["centroid_longitude"]))
        color = QColor(_risk_color(event.get("risk_level")))
        color.setAlpha(110)
        painter.setPen(QPen(color, 2))
        if center:
            for point in station_points:
                painter.drawLine(center, point)
            painter.setBrush(QColor(0, 213, 255, 55))
            painter.setPen(QPen(QColor(C.ACCENT_CYAN), 2))
            painter.drawEllipse(center, 12, 12)
        if len(station_points) >= 2:
            painter.setPen(QPen(color, 1, Qt.PenStyle.DashLine))
            for index, point in enumerate(station_points):
                painter.drawLine(point, station_points[(index + 1) % len(station_points)])

    def _draw_regional_centers(self, painter: QPainter, projection) -> None:
        for event in self._regional_events:
            if event.get("centroid_latitude") is None or event.get("centroid_longitude") is None:
                continue
            point = projection(float(event["centroid_latitude"]), float(event["centroid_longitude"]))
            level = str(event.get("risk_level") or "NORMAL")
            color = QColor(_risk_color(level))
            painter.setPen(QPen(color, 2))
            fill = QColor(color)
            fill.setAlpha(65)
            painter.setBrush(fill)
            radius = 14 if event.get("id") == self._selected_event_id else 9
            painter.drawEllipse(point, radius, radius)

    def _draw_stations(self, painter: QPainter, projection, selected_stations: set[str]) -> None:
        for station in self._stations:
            point = projection(float(station["latitude"]), float(station["longitude"]))
            code = str(station.get("station_code") or "")
            level = self._station_risks.get(code, "NORMAL")
            color = QColor(_risk_color(level))
            is_selected = code in selected_stations
            radius = 9 if is_selected else (7 if _risk_value(level) >= _risk_value("MEDIUM") else 5)
            painter.setPen(QPen(QColor("#eaf3ff"), 2 if is_selected else 1))
            painter.setBrush(color)
            painter.drawEllipse(point, radius, radius)
            painter.setPen(QColor(C.TEXT_PRIMARY if is_selected else C.TEXT_SECONDARY))
            painter.drawText(int(point.x() + radius + 4), int(point.y() + 4), code)

    def _selected_event(self) -> dict | None:
        if not self._selected_event_id:
            return None
        return next((event for event in self._regional_events if event.get("id") == self._selected_event_id), None)


class SituationTimeline(QWidget):
    """Compact event timeline for regional or station events."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(86)
        self._events: list[dict] = []
        self._regional = True
        self._selected_event_id: str | None = None

    def set_data(self, events: list[dict], *, regional: bool, selected_event_id: str | None = None) -> None:
        self._events = events
        self._regional = regional
        self._selected_event_id = selected_event_id
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        _ = event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.fillRect(rect, QColor(C.BG_BASE))
        painter.setPen(QPen(QColor(C.BORDER), 1))
        painter.drawRoundedRect(rect, 8, 8)
        content = rect.adjusted(18, 24, -18, -26)
        title = "区域扰动时间轴" if self._regional else "站点关注事件时间轴"
        painter.setPen(QColor(C.TEXT_SECONDARY))
        painter.drawText(rect.left() + 14, rect.top() + 17, title)
        timed = [event for event in self._events if _parse_time(event.get("start_at")) and _parse_time(event.get("end_at"))]
        if not timed:
            painter.drawText(content, Qt.AlignmentFlag.AlignCenter, "暂无可显示时间段")
            return
        starts = [_parse_time(event.get("start_at")) for event in timed]
        ends = [_parse_time(event.get("end_at")) for event in timed]
        assert all(starts) and all(ends)
        start_min = min(starts)  # type: ignore[arg-type]
        end_max = max(ends)  # type: ignore[arg-type]
        span = max((end_max - start_min).total_seconds(), 1.0)
        y = content.center().y()
        painter.setPen(QPen(QColor(C.BORDER_LIGHT), 2))
        painter.drawLine(int(content.left()), int(y), int(content.right()), int(y))
        for event in timed:
            event_start = _parse_time(event.get("start_at"))
            event_end = _parse_time(event.get("end_at"))
            if not event_start or not event_end:
                continue
            left = content.left() + (event_start - start_min).total_seconds() / span * content.width()
            right = content.left() + (event_end - start_min).total_seconds() / span * content.width()
            width = max(5.0, right - left)
            level = event.get("risk_level") if self._regional else event.get("assessment", {}).get("risk_level")
            color = QColor(_risk_color(str(level or "NORMAL")))
            if event.get("id") == self._selected_event_id:
                painter.setPen(QPen(QColor(C.ACCENT_CYAN), 2))
                painter.setBrush(color)
                painter.drawRoundedRect(QRectF(left, y - 8, width, 16), 7, 7)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                color.setAlpha(185)
                painter.setBrush(color)
                painter.drawRoundedRect(QRectF(left, y - 5, width, 10), 5, 5)
        painter.setPen(QColor(C.TEXT_MUTED))
        painter.drawText(rect.left() + 14, rect.bottom() - 8, start_min.isoformat().replace("+00:00", "Z"))
        painter.drawText(rect.right() - 178, rect.bottom() - 8, end_max.isoformat().replace("+00:00", "Z"))


class SituationPage(QWidget):
    """Default landing page answering the current operational risk question."""

    open_workspace = Signal()
    open_event = Signal(str)

    def __init__(self, bus) -> None:
        super().__init__()
        self.bus = bus
        self.project_id: str | None = None
        self._stations: list[dict] = []
        self._station_events: list[dict] = []
        self._regional_events: list[dict] = []
        self._selected_event_id: str | None = None

        self.project_selector = QComboBox()
        self.project_selector.setMinimumWidth(260)
        self.project_selector.currentIndexChanged.connect(self._on_project_changed)
        self.refresh_button = QPushButton("刷新态势")
        self.refresh_button.setProperty("secondary", "true")
        self.refresh_button.clicked.connect(self.refresh)
        self.new_analysis_button = QPushButton("新建分析")
        self.new_analysis_button.clicked.connect(self.open_workspace.emit)

        self.conclusion = QLabel("等待项目数据")
        self.conclusion.setWordWrap(True)
        self.conclusion.setStyleSheet(f"font-size: 22px; font-weight: 900; color: {C.TEXT_PRIMARY};")
        self.sub_conclusion = QLabel("完成任务后，这里会优先展示区域级扰动结论。")
        self.sub_conclusion.setWordWrap(True)
        self.sub_conclusion.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        self.map = SituationMap()
        self.timeline = SituationTimeline()
        self.event_list = QListWidget()
        self.event_list.currentItemChanged.connect(self._on_event_selected)
        self.event_list.itemActivated.connect(self._open_selected_event)
        self.event_detail = QLabel("选择事件查看详情。")
        self.event_detail.setWordWrap(True)
        self.event_detail.setMinimumHeight(128)
        self.event_detail.setStyleSheet(
            f"background: {C.BG_BASE}; border: 1px solid {C.BORDER}; border-radius: 8px; "
            f"padding: 10px; color: {C.TEXT_SECONDARY};"
        )
        self.cards: dict[str, QLabel] = {}
        self._build_ui()
        self._load_projects()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 24)
        root.setSpacing(14)

        header = QHBoxLayout()
        title_area = QVBoxLayout()
        title = QLabel("运行态势")
        title.setStyleSheet(page_title_style())
        subtitle = QLabel("区域扰动风险感知 · 一句话结论、空间分布、事件时间轴")
        subtitle.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        title_area.addWidget(title)
        title_area.addWidget(subtitle)
        header.addLayout(title_area, 1)
        header.addWidget(QLabel("当前项目"))
        header.addWidget(self.project_selector)
        header.addWidget(self.refresh_button)
        header.addWidget(self.new_analysis_button)
        root.addLayout(header)

        hero = QFrame()
        hero.setStyleSheet(
            f"background: {C.BG_SURFACE}; border: 1px solid {C.BORDER}; border-radius: 12px;"
        )
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(18, 14, 18, 14)
        hero_layout.addWidget(self.conclusion)
        hero_layout.addWidget(self.sub_conclusion)
        cards = QGridLayout()
        cards.setHorizontalSpacing(10)
        for index, (key, label) in enumerate(
            [
                ("risk", "最高风险"),
                ("regional", "扰动过程"),
                ("stations", "影响站点"),
                ("confidence", "平均可信度"),
                ("station_events", "站点事件"),
            ]
        ):
            card = self._make_card(label)
            self.cards[key] = card.findChild(QLabel, "value")
            cards.addWidget(card, 0, index)
        hero_layout.addLayout(cards)
        root.addWidget(hero)

        content = QHBoxLayout()
        content.setSpacing(14)
        map_column = QVBoxLayout()
        map_title = QLabel("空间态势")
        map_title.setStyleSheet("font-size: 14px; font-weight: 800;")
        map_column.addWidget(map_title)
        map_column.addWidget(self.map, 1)
        map_column.addWidget(self.timeline)
        content.addLayout(map_column, 3)

        side = QVBoxLayout()
        self.event_list_title = QLabel("区域事件")
        self.event_list_title.setStyleSheet("font-size: 14px; font-weight: 800;")
        self.event_list_hint = QLabel("单击联动地图；双击进入事件研判")
        self.event_list_hint.setStyleSheet(f"color: {C.TEXT_MUTED}; font-size: 12px;")
        side.addWidget(self.event_list_title)
        side.addWidget(self.event_list_hint)
        side.addWidget(self.event_list, 1)
        side.addWidget(QLabel("当前事件详情"))
        side.addWidget(self.event_detail)
        content.addLayout(side, 2)
        root.addLayout(content, 1)

    def _make_card(self, label: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet(f"background: {C.BG_BASE}; border: 1px solid {C.BORDER}; border-radius: 8px;")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        caption = QLabel(label)
        caption.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        value = QLabel("—")
        value.setObjectName("value")
        value.setStyleSheet(f"color: {C.TEXT_PRIMARY}; font-size: 20px; font-weight: 900;")
        layout.addWidget(caption)
        layout.addWidget(value)
        return card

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
            self.project_id = str(self.project_selector.currentData())
            self.refresh()
        else:
            self._render_empty()

    def set_project(self, project_id: str | None) -> None:
        if not project_id:
            return
        index = self.project_selector.findData(project_id)
        if index >= 0:
            self.project_selector.setCurrentIndex(index)
            return
        self.project_id = project_id
        self.refresh()

    def refresh(self) -> None:
        if not self.project_id:
            self._render_empty()
            return
        station_response = self.bus.dispatch(channels.RISK_EVENT_LIST, {"projectId": self.project_id})
        regional_response = self.bus.dispatch(channels.REGIONAL_EVENT_LIST, {"projectId": self.project_id})
        process_response = self.bus.dispatch(channels.DISTURBANCE_PROCESS_LIST, {"projectId": self.project_id})
        stations_response = self.bus.dispatch(channels.PROJECT_GET_STATIONS, {"projectId": self.project_id})
        self._station_events = station_response.data if station_response.success and isinstance(station_response.data, list) else []
        raw_regional_events = regional_response.data if regional_response.success and isinstance(regional_response.data, list) else []
        processes = process_response.data if process_response.success and isinstance(process_response.data, list) else []
        self._regional_event_count = len(raw_regional_events)
        self._regional_events = processes or raw_regional_events
        self._stations = stations_response.data if stations_response.success and isinstance(stations_response.data, list) else []
        if self._regional_events:
            sorted_events = self._sorted_regional_events()
            if not self._selected_event_id or not any(event.get("id") == self._selected_event_id for event in sorted_events):
                self._selected_event_id = str(sorted_events[0].get("id")) if sorted_events else None
        else:
            self._selected_event_id = None
        self.map.set_data(self._stations, self._station_events, self._regional_events)
        self.map.set_selected_event(self._selected_event_id)
        self._render_summary()
        self._render_events()
        self._render_timeline()
        self._render_detail()

    def _on_project_changed(self) -> None:
        data = self.project_selector.currentData()
        self.project_id = str(data) if data else None
        self._selected_event_id = None
        self.refresh()

    def _render_summary(self) -> None:
        if self._regional_events:
            levels = [str(event.get("risk_level") or "NORMAL") for event in self._regional_events]
            highest = max(levels, key=_risk_value, default="NORMAL")
            affected = self._abnormal_stations()
            confidence = [float(event.get("confidence_score") or 0.0) for event in self._regional_events]
            start = min(event.get("start_at") or "" for event in self._regional_events)
            end = max(event.get("end_at") or "" for event in self._regional_events)
            object_label = "区域扰动过程" if self._showing_processes() else "区域级扰动事件"
            self.conclusion.setText(
                f"发现 {len(self._regional_events)} 个{object_label}，最高风险 {highest}，影响 {len(affected)} 个站点。"
            )
            if self._showing_processes() and self._regional_event_count:
                self.sub_conclusion.setText(
                    f"过程时间范围：{start} 至 {end}，由 {self._regional_event_count} 个区域子事件归并形成。双击可进入主事件证据研判。"
                )
            else:
                self.sub_conclusion.setText(f"区域扰动时间范围：{start} 至 {end}。双击右侧事件可进入证据研判。")
            self._set_card("risk", highest, _risk_color(highest))
            self._set_card("regional", str(len(self._regional_events)))
            self._set_card("stations", f"{len(affected)} / {len(self._stations)}")
            self._set_card("confidence", f"{sum(confidence) / len(confidence):.0%}" if confidence else "—")
            self._set_card("station_events", str(len(self._station_events)))
            return

        if self._station_events:
            levels = [str(event.get("assessment", {}).get("risk_level") or "NORMAL") for event in self._station_events]
            highest = max(levels, key=_risk_value, default="NORMAL")
            affected = self._abnormal_stations()
            confidence = [float(event.get("assessment", {}).get("confidence_score") or 0.0) for event in self._station_events]
            self.conclusion.setText(
                f"未形成区域级扰动；发现 {len(self._station_events)} 个站点级关注事件，最高风险 {highest}。"
            )
            self.sub_conclusion.setText("这些事件未满足多站时空一致融合条件，可在事件研判页查看单站证据。")
            self._set_card("risk", highest, _risk_color(highest))
            self._set_card("regional", "0")
            self._set_card("stations", f"{len(affected)} / {len(self._stations)}")
            self._set_card("confidence", f"{sum(confidence) / len(confidence):.0%}" if confidence else "—")
            self._set_card("station_events", str(len(self._station_events)))
            return

        self.conclusion.setText("当前项目暂无诊断事件。")
        self.sub_conclusion.setText("请先在“项目工作台”中完成快速启动或项目分析。")
        for key in self.cards:
            self._set_card(key, "—")

    def _render_events(self) -> None:
        self.event_list.blockSignals(True)
        self.event_list.clear()
        if self._regional_events:
            showing_processes = self._showing_processes()
            self.event_list_title.setText("扰动过程" if showing_processes else "区域事件")
            self.event_list_hint.setText("单击联动地图；双击进入主事件证据研判" if showing_processes else "单击联动地图；双击进入事件研判")
            for event in self._sorted_regional_events():
                level = str(event.get("risk_level") or "NORMAL")
                stations = "、".join(event.get("station_ids") or [])
                if showing_processes:
                    item = QListWidgetItem(
                        f"{level} · 扰动过程（{len(event.get('station_ids') or [])} 站 / {len(event.get('member_regional_event_ids') or [])} 子事件）\n"
                        f"{event.get('start_at') or '未知'} 至 {event.get('end_at') or '未知'}\n"
                        f"峰值 {event.get('peak_at') or '未知'} · 可信度 {float(event.get('confidence_score') or 0):.0%}"
                    )
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        {"type": "process", "id": event.get("id"), "open_id": event.get("primary_regional_event_id")},
                    )
                else:
                    item = QListWidgetItem(
                        f"{level} · 区域扰动（{len(event.get('station_ids') or [])} 站）\n"
                        f"{event.get('start_at') or '未知'} 至 {event.get('end_at') or '未知'}\n"
                        f"{stations} · 可信度 {float(event.get('confidence_score') or 0):.0%}"
                    )
                    item.setData(Qt.ItemDataRole.UserRole, {"type": "regional", "id": event.get("id")})
                item.setForeground(QColor(_risk_color(level)))
                self.event_list.addItem(item)
            self._select_list_item(self._selected_event_id)
            self.event_list.blockSignals(False)
            return

        self.event_list_title.setText("站点关注事件")
        self.event_list_hint.setText("未形成区域事件，当前降级显示站点级事件")
        for event in self._sorted_station_events():
            assessment = event.get("assessment", {})
            level = str(assessment.get("risk_level") or "NORMAL")
            metrics = "、".join(event.get("triggered_metrics") or [])
            item = QListWidgetItem(
                f"{level} · {event.get('station_id') or '未知站点'}\n"
                f"{event.get('start_at') or '未知时间'}\n{metrics} · 可信度 {float(assessment.get('confidence_score') or 0):.0%}"
            )
            item.setData(Qt.ItemDataRole.UserRole, {"type": "station", "id": event.get("id")})
            item.setForeground(QColor(_risk_color(level)))
            self.event_list.addItem(item)
        if not self._station_events:
            self.event_list.addItem("暂无可显示事件")
        self.event_list.blockSignals(False)

    def _render_timeline(self) -> None:
        if self._regional_events:
            self.timeline.set_data(self._regional_events, regional=True, selected_event_id=self._selected_event_id)
        else:
            self.timeline.set_data(self._station_events, regional=False, selected_event_id=None)

    def _render_detail(self) -> None:
        if self._selected_event_id:
            event = next((row for row in self._regional_events if row.get("id") == self._selected_event_id), None)
            if event:
                stations = "、".join(event.get("station_ids") or []) or "-"
                object_name = "扰动过程" if event.get("member_regional_event_ids") else "区域扰动事件"
                extra = ""
                if event.get("phase_summary"):
                    extra += f"\n过程阶段：{event.get('phase_summary')}"
                if event.get("member_regional_event_ids"):
                    extra += f"\n区域子事件：{len(event.get('member_regional_event_ids') or [])} 个"
                self.event_detail.setText(
                    f"{event.get('summary') or object_name}\n\n"
                    f"风险等级：{event.get('risk_level') or '-'}\n"
                    f"风险得分：{float(event.get('score') or 0):.2f}\n"
                    f"可信度：{float(event.get('confidence_score') or 0):.0%}\n"
                    f"影响站点：{stations}\n"
                    f"时间范围：{event.get('start_at') or '-'} 至 {event.get('end_at') or '-'}"
                    f"{extra}"
                )
                return
        if self._station_events and not self._regional_events:
            self.event_detail.setText("当前项目没有区域级扰动。右侧列表展示的是站点级关注事件，可双击进入事件研判页查看证据链。")
            return
        self.event_detail.setText("暂无事件详情。")

    def _render_empty(self) -> None:
        self._stations = []
        self._station_events = []
        self._regional_events = []
        self._selected_event_id = None
        self.conclusion.setText("暂无项目数据。")
        self.sub_conclusion.setText("请先在“项目工作台”中导入数据或启动分析。")
        for key in self.cards:
            self._set_card(key, "—")
        self.event_list.clear()
        self.event_list.addItem("暂无项目")
        self.event_detail.setText("等待项目数据。")
        self.map.set_data([], [], [])
        self.timeline.set_data([], regional=True)

    def _on_event_selected(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        _ = previous
        if not current:
            return
        data = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict) and data.get("type") in {"regional", "process"}:
            self._selected_event_id = str(data.get("id") or "") or None
            self.map.set_selected_event(self._selected_event_id)
            self._render_timeline()
            self._render_detail()

    def _open_selected_event(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict) and (data.get("open_id") or data.get("id")):
            self.open_event.emit(str(data.get("open_id") or data.get("id")))
            return
        event_id = item.data(Qt.ItemDataRole.UserRole)
        if event_id:
            self.open_event.emit(str(event_id))

    def _set_card(self, key: str, value: str, color: str | None = None) -> None:
        label = self.cards.get(key)
        if not label:
            return
        label.setText(value)
        label.setStyleSheet(f"color: {color or C.TEXT_PRIMARY}; font-size: 20px; font-weight: 900;")

    def _select_list_item(self, event_id: str | None) -> None:
        if not event_id:
            return
        for index in range(self.event_list.count()):
            item = self.event_list.item(index)
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, dict) and data.get("id") == event_id:
                self.event_list.setCurrentRow(index)
                return


    def _showing_processes(self) -> bool:
        return any(event.get("member_regional_event_ids") is not None for event in self._regional_events)
    def _sorted_regional_events(self) -> list[dict]:
        return sorted(
            self._regional_events,
            key=lambda row: (_risk_value(row.get("risk_level")), row.get("start_at") or ""),
            reverse=True,
        )

    def _sorted_station_events(self) -> list[dict]:
        return sorted(
            self._station_events,
            key=lambda row: (_risk_value(row.get("assessment", {}).get("risk_level")), row.get("start_at") or ""),
            reverse=True,
        )

    def _abnormal_stations(self) -> set[str]:
        stations: set[str] = set()
        for event in self._regional_events:
            stations.update(str(station) for station in event.get("station_ids") or [])
        if stations:
            return stations
        return {str(event.get("station_id")) for event in self._station_events if event.get("station_id")}








