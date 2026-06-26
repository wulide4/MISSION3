from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class FallbackMapCanvas(QWidget):
    """Offline, dependency-light map canvas used before MapLibre is connected."""

    object_selected = Signal(str, dict)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(360)
        self._stations: list[dict] = []
        self._regional_events: list[dict] = []
        self._station_events: list[dict] = []
        self._selected_type: str | None = None
        self._selected_event: dict | None = None
        self._summary = "等待项目数据"
        self._zoom = 1.0
        self._active_layer_id = "station_distribution"
        self._visible_layers: set[str] = {
            "station_distribution",
            "station_event_risk",
            "regional_event",
        }
        self._station_stat_values: dict[str, float] = {}
        self._station_stat_label = ""
        self._station_stat_aggregation = ""
        self._station_stat_unit = ""
        self._support_values: dict[str, float] = {}
        self._support_grades: dict[str, str] = {}
        self._support_details: dict[str, dict] = {}
        self._dixsg_grid: list[list[float]] = []
        self._dixsg_lat_range: tuple[float, float] | None = None
        self._dixsg_lon_range: tuple[float, float] | None = None
        self._dixsg_aggregation = ""
        self._ipp_points: list[tuple[float, float]] = []
        self._ipp_source_metric = ""
        self._ipp_original_count = 0
        self._ipp_display_count = 0
        self._layer_notice = ""

    def zoom_in(self) -> None:
        self._zoom = min(4.0, self._zoom * 1.25)
        self.update()

    def _set_dixsg_grid_data(self, data: dict) -> None:
        grid = data.get("grid") if isinstance(data, dict) else None
        lat_range = data.get("lat_range") if isinstance(data, dict) else None
        lon_range = data.get("lon_range") if isinstance(data, dict) else None
        self._dixsg_grid = grid if isinstance(grid, list) else []
        self._dixsg_lat_range = self._range_pair(lat_range)
        self._dixsg_lon_range = self._range_pair(lon_range)
        self._dixsg_aggregation = str(data.get("aggregation") or "") if isinstance(data, dict) else ""

    @staticmethod
    def _range_pair(value: object) -> tuple[float, float] | None:
        if not isinstance(value, list | tuple) or len(value) < 2:
            return None
        try:
            first = float(value[0])
            second = float(value[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(first) and math.isfinite(second)):
            return None
        return min(first, second), max(first, second)

    def _set_ipp_points_data(self, data: dict) -> None:
        points = data.get("points") if isinstance(data, dict) else None
        out: list[tuple[float, float]] = []
        if isinstance(points, list):
            for item in points:
                if not isinstance(item, list | tuple) or len(item) < 2:
                    continue
                try:
                    lat = float(item[0])
                    lon = float(item[1])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(lat) and math.isfinite(lon):
                    out.append((lat, lon))
        self._ipp_points = out
        self._ipp_source_metric = str(data.get("source_metric") or "") if isinstance(data, dict) else ""
        self._ipp_original_count = int(data.get("original_count") or len(out)) if isinstance(data, dict) else len(out)
        self._ipp_display_count = int(data.get("display_count") or len(out)) if isinstance(data, dict) else len(out)

    def _set_observation_support_data(self, data: dict) -> None:
        values = data.get("values") if isinstance(data, dict) else None
        grades = data.get("grades") if isinstance(data, dict) else None
        details = data.get("details") if isinstance(data, dict) else None
        parsed_values: dict[str, float] = {}
        if isinstance(values, dict):
            for key, raw in values.items():
                try:
                    value = float(raw)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value):
                    parsed_values[str(key).upper()] = max(0.0, min(1.0, value))
        self._support_values = parsed_values
        self._support_grades = {str(key).upper(): str(value) for key, value in grades.items()} if isinstance(grades, dict) else {}
        self._support_details = {
            str(key).upper(): value for key, value in details.items() if isinstance(value, dict)
        } if isinstance(details, dict) else {}

    def zoom_out(self) -> None:
        self._zoom = max(0.7, self._zoom / 1.25)
        self.update()

    def reset_view(self) -> None:
        self._zoom = 1.0
        self.update()

    def set_data(
        self,
        *,
        stations: list[dict],
        regional_events: list[dict],
        station_events: list[dict],
        summary: str,
    ) -> None:
        self._stations = stations
        self._regional_events = regional_events
        self._station_events = station_events
        self._summary = summary
        self.update()

    def set_selected_event(self, event_type: str | None, event: dict | None) -> None:
        self._selected_type = event_type
        self._selected_event = event
        self.update()

    def set_layer_state(
        self,
        *,
        active_layer_id: str,
        visible_layers: set[str],
        station_stat_values: dict[str, float] | None = None,
        station_stat_label: str = "",
        station_stat_aggregation: str = "",
        station_stat_unit: str = "",
        observation_support_data: dict | None = None,
        dixsg_grid_data: dict | None = None,
        ipp_points_data: dict | None = None,
        notice: str = "",
    ) -> None:
        self._active_layer_id = active_layer_id
        self._visible_layers = set(visible_layers)
        self._station_stat_values = station_stat_values or {}
        self._station_stat_label = station_stat_label
        self._station_stat_aggregation = station_stat_aggregation
        self._station_stat_unit = station_stat_unit
        self._set_observation_support_data(observation_support_data or {})
        self._set_dixsg_grid_data(dixsg_grid_data or {})
        self._set_ipp_points_data(ipp_points_data or {})
        self._layer_notice = notice
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        hit = self._hit_test(event.position())
        if hit:
            kind, payload = hit
            self.object_selected.emit(kind, payload)
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        painter.fillRect(rect, QColor("#F2F4F6"))

        canvas = rect.adjusted(26, 24, -26, -24)
        painter.setPen(QPen(QColor("#ECF0F4"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(canvas), 18, 18)

        self._draw_grid(painter, canvas)
        points = self._collect_points()
        if not points:
            self._draw_empty_state(painter, canvas)
            painter.end()
            return

        bounds = self._zoomed_bounds(self._bounds(points))
        if self._active_layer_id == "ipp_points":
            self._draw_ipp_points(painter, canvas, bounds)
        if self._active_layer_id == "dixsg_grid":
            self._draw_dixsg_grid(painter, canvas, bounds)
        if "regional_event" in self._visible_layers:
            self._draw_regional_events(painter, canvas, bounds)
        self._draw_stations(painter, canvas, bounds)
        self._draw_legend(painter, canvas)
        self._draw_layer_notice(painter, canvas)
        self._draw_summary(painter, canvas)
        painter.end()

    def _draw_grid(self, painter: QPainter, rect) -> None:
        painter.setPen(QPen(QColor("#EEF2F5"), 1))
        for i in range(1, 5):
            x = rect.left() + rect.width() * i / 5
            y = rect.top() + rect.height() * i / 5
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

    def _draw_empty_state(self, painter: QPainter, rect) -> None:
        painter.setPen(QColor("#1B2530"))
        painter.setFont(QFont("Microsoft YaHei", 22, QFont.Weight.Bold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "暂无可绘制坐标")
        painter.setPen(QColor("#586878"))
        painter.setFont(QFont("Microsoft YaHei", 11))
        painter.drawText(
            rect.adjusted(0, 58, 0, 0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            "扫描数据后将显示测站分布；完成分析后将显示区域事件和风险站点。",
        )

    def _draw_stations(self, painter: QPainter, rect, bounds: tuple[float, float, float, float]) -> None:
        selected_stations = self._selected_station_ids()
        event_by_station = self._station_event_by_station()
        painter.setFont(QFont("Segoe UI", 8))
        label_offsets = [(8, -8), (8, 12), (-32, -8), (-34, 12), (12, 0), (-36, 0)]
        has_selection = bool(self._selected_event)
        stat_range = self._station_stat_range()
        for index, station in enumerate(self._stations):
            code = str(station.get("station_code") or station.get("id") or "")
            station_id = str(station.get("id") or "")
            point = self._project_point(station.get("longitude"), station.get("latitude"), rect, bounds)
            if point is None:
                continue
            selected = code in selected_stations or station_id in selected_stations
            station_event = event_by_station.get(code) or event_by_station.get(station_id)
            level = ((station_event or {}).get("assessment") or {}).get("risk_level")
            stat_value = self._station_stat_value(code, station_id)
            support_value = self._support_value(code, station_id)
            show_event_risk = "station_event_risk" in self._visible_layers
            show_stat = self._active_layer_id == "roti_station_stat" and stat_value is not None
            show_support = self._active_layer_id == "observation_support" and support_value is not None
            if (
                not selected
                and not show_stat
                and not show_support
                and "station_distribution" not in self._visible_layers
                and not (show_event_risk and station_event)
            ):
                continue
            if show_support:
                color = QColor(self._support_color(support_value))
            elif self._active_layer_id == "roti_station_stat" and stat_value is not None:
                color = QColor(self._stat_color(stat_value, stat_range))
            else:
                color = QColor(self._station_color(level, bool(station_event) and show_event_risk, selected))
            if has_selection and not selected:
                color.setAlpha(105 if station_event else 80)
            radius = (
                7
                if selected
                else self._support_radius(support_value)
                if show_support
                else self._stat_radius(stat_value, stat_range)
                if stat_value is not None
                else 5
                if station_event and "station_event_risk" in self._visible_layers
                else 4
            )
            if selected:
                halo = QColor(color)
                halo.setAlpha(60)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(point, 16, 16)
            painter.setPen(QPen(QColor("#FFFFFF"), 2))
            painter.setBrush(color)
            painter.drawEllipse(point, radius, radius)
            label_color = QColor("#263445")
            if has_selection and not selected:
                label_color.setAlpha(130)
            painter.setPen(label_color)
            dx, dy = label_offsets[index % len(label_offsets)]
            if selected:
                dx, dy = radius + 7, -11
            painter.drawText(QPointF(point.x() + dx, point.y() + dy), code)

    def _draw_regional_events(self, painter: QPainter, rect, bounds: tuple[float, float, float, float]) -> None:
        for event in self._regional_events:
            point = self._project_point(event.get("centroid_longitude"), event.get("centroid_latitude"), rect, bounds)
            if point is None:
                continue
            selected = self._selected_type == "regional" and self._selected_event and self._selected_event.get("id") == event.get("id")
            radius = 22 if selected else 15
            fill = QColor(self._risk_color(event.get("risk_level")))
            fill.setAlpha(80 if selected else 55)
            painter.setBrush(fill)
            painter.setPen(QPen(QColor(self._risk_color(event.get("risk_level"))), 3 if selected else 2))
            painter.drawEllipse(point, radius, radius)
            painter.setPen(QColor("#1B2530"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.drawText(QPointF(point.x() + radius + 4, point.y() + 4), self._risk_label(event.get("risk_level")))

    def _draw_dixsg_grid(self, painter: QPainter, rect, bounds: tuple[float, float, float, float]) -> None:
        if not self._dixsg_grid or not self._dixsg_lat_range or not self._dixsg_lon_range:
            return
        nlat = len(self._dixsg_grid)
        nlon = max((len(row) for row in self._dixsg_grid), default=0)
        if nlat <= 0 or nlon <= 0:
            return
        value_range = self._dixsg_value_range()
        if not value_range:
            return
        lat_min, lat_max = self._dixsg_lat_range
        lon_min, lon_max = self._dixsg_lon_range
        lat_step = (lat_max - lat_min) / max(nlat, 1)
        lon_step = (lon_max - lon_min) / max(nlon, 1)
        painter.setPen(Qt.PenStyle.NoPen)
        for row_index, row in enumerate(self._dixsg_grid):
            if not isinstance(row, list):
                continue
            lat0 = lat_min + row_index * lat_step
            lat1 = lat0 + lat_step
            for col_index, raw_value in enumerate(row):
                try:
                    value = float(raw_value)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(value) or value <= 0:
                    continue
                lon0 = lon_min + col_index * lon_step
                lon1 = lon0 + lon_step
                p0 = self._project_point(lon0, lat0, rect, bounds)
                p1 = self._project_point(lon1, lat1, rect, bounds)
                if p0 is None or p1 is None:
                    continue
                x = min(p0.x(), p1.x())
                y = min(p0.y(), p1.y())
                width = max(abs(p1.x() - p0.x()), 1.0)
                height = max(abs(p1.y() - p0.y()), 1.0)
                color = QColor(self._dixsg_color(value, value_range))
                color.setAlpha(92)
                painter.setBrush(color)
                painter.drawRect(QRectF(x, y, width, height))

    def _draw_ipp_points(self, painter: QPainter, rect, bounds: tuple[float, float, float, float]) -> None:
        if not self._ipp_points:
            return
        fill = QColor("#38BDF8")
        fill.setAlpha(70)
        edge = QColor("#0F5E86")
        edge.setAlpha(70)
        painter.setPen(QPen(edge, 1))
        painter.setBrush(fill)
        for lat, lon in self._ipp_points:
            point = self._project_point(lon, lat, rect, bounds)
            if point is None:
                continue
            painter.drawEllipse(point, 1.7, 1.7)

    def _draw_legend(self, painter: QPainter, rect) -> None:
        if self._active_layer_id == "ipp_points" and self._ipp_points:
            rows = [("#38BDF8", "IPP 覆盖点")]
            title = "IPP 覆盖"
        elif self._active_layer_id == "dixsg_grid" and self._dixsg_grid:
            rows = [
                ("#FFD580", "低 DIXSG"),
                ("#F4A261", "中 DIXSG"),
                ("#D64545", "高 DIXSG"),
            ]
            title = "DIXSG 网格"
        elif self._active_layer_id == "roti_station_stat" and self._station_stat_values:
            rows = [
                ("#3B82F6", "低 ROTI"),
                ("#F4A261", self._station_stat_aggregation or "P95"),
                ("#D64545", "高 ROTI"),
            ]
            title = "ROTI 测站统计值"
        elif self._active_layer_id == "observation_support" and self._support_values:
            rows = [
                ("#D8C98D", "低支持"),
                ("#F4A261", "中支持"),
                ("#2BB673", "高支持"),
            ]
            title = "观测支持度"
        else:
            rows = []
            title = ""
            if "station_distribution" in self._visible_layers:
                rows.append(("#4A90C2", "普通测站"))
            if "station_event_risk" in self._visible_layers:
                rows.append(("#E76F51", "站点事件"))
            rows.append(("#D64545", "选中事件"))
        if not rows:
            return
        width = 176 if title else 150
        height = 24 + len(rows) * 17 + (16 if title else 0)
        x = rect.right() - width - 14
        y = rect.bottom() - height - 14
        legend = QRectF(x, y, width, height)
        painter.setPen(QPen(QColor("#D8E0E8"), 1))
        painter.setBrush(QColor(255, 255, 255, 185))
        painter.drawRoundedRect(legend, 7, 7)
        y_offset = 0
        if title:
            painter.setPen(QColor("#263445"))
            painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
            painter.drawText(QRectF(x + 12, y + 8, width - 24, 16), Qt.AlignmentFlag.AlignLeft, title)
            y_offset = 16
        painter.setFont(QFont("Microsoft YaHei", 9))
        for idx, (color, text) in enumerate(rows):
            cy = y + 16 + y_offset + idx * 17
            painter.setBrush(QColor(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(x + 15, cy), 4, 4)
            painter.setPen(QColor("#344255"))
            painter.drawText(QPointF(x + 28, cy + 4), text)
        return
        x = rect.right() - 164
        y = rect.bottom() - 78
        legend = QRectF(x, y, 150, 62)
        painter.setPen(QPen(QColor("#D8E0E8"), 1))
        painter.setBrush(QColor(255, 255, 255, 185))
        painter.drawRoundedRect(legend, 7, 7)
        painter.setFont(QFont("Microsoft YaHei", 9))
        rows = [("#4A90C2", "普通测站"), ("#E76F51", "站点事件"), ("#D64545", "选中事件")]
        for idx, (color, text) in enumerate(rows):
            cy = y + 16 + idx * 17
            painter.setBrush(QColor(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(x + 15, cy), 4, 4)
            painter.setPen(QColor("#344255"))
            painter.drawText(QPointF(x + 28, cy + 4), text)

    def _draw_summary(self, painter: QPainter, rect) -> None:
        parts = [part.strip() for part in self._summary.split("·") if part.strip()]
        if not parts:
            return
        painter.setFont(QFont("Microsoft YaHei", 10, QFont.Weight.Bold))
        x = rect.left() + 14
        y = rect.bottom() - 16
        for text in parts:
            width = max(72, painter.fontMetrics().horizontalAdvance(text) + 22)
            pill = QRectF(x, y - 22, width, 26)
            painter.setPen(QPen(QColor("#D9E1EA"), 1))
            painter.setBrush(QColor(255, 255, 255, 190))
            painter.drawRoundedRect(pill, 13, 13)
            painter.setPen(QColor("#263445"))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
            x += width + 8

    def _draw_layer_notice(self, painter: QPainter, rect) -> None:
        if not self._layer_notice:
            return
        painter.setFont(QFont("Microsoft YaHei", 9))
        max_width = min(520, int(rect.width() * 0.58))
        notice = QRectF(rect.left() + 14, rect.top() + 14, max_width, 54)
        painter.setPen(QPen(QColor(210, 220, 232, 170), 1))
        painter.setBrush(QColor(255, 255, 255, 205))
        painter.drawRoundedRect(notice, 10, 10)
        painter.setPen(QColor("#263445"))
        painter.drawText(
            notice.adjusted(12, 8, -12, -8),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            self._layer_notice,
        )

    def _station_stat_value(self, code: str, station_id: str) -> float | None:
        for key in (code, station_id, code.upper(), station_id.upper()):
            if key in self._station_stat_values:
                return self._station_stat_values[key]
        return None

    def _support_value(self, code: str, station_id: str) -> float | None:
        for key in (code, station_id, code.upper(), station_id.upper()):
            if key in self._support_values:
                return self._support_values[key]
        return None

    def _station_stat_range(self) -> tuple[float, float] | None:
        values = [value for value in self._station_stat_values.values() if value == value]
        if not values:
            return None
        return min(values), max(values)

    @staticmethod
    def _stat_color(value: float, value_range: tuple[float, float] | None) -> str:
        if not value_range:
            return "#3B82F6"
        minimum, maximum = value_range
        span = max(maximum - minimum, 1e-9)
        ratio = max(0.0, min(1.0, (value - minimum) / span))
        if ratio < 0.5:
            local = ratio / 0.5
            start = (59, 130, 246)
            end = (244, 162, 97)
        else:
            local = (ratio - 0.5) / 0.5
            start = (244, 162, 97)
            end = (214, 69, 69)
        rgb = tuple(int(start[i] + (end[i] - start[i]) * local) for i in range(3))
        return "#{:02X}{:02X}{:02X}".format(*rgb)

    @staticmethod
    def _stat_radius(value: float | None, value_range: tuple[float, float] | None) -> int:
        if value is None or not value_range:
            return 5
        minimum, maximum = value_range
        span = max(maximum - minimum, 1e-9)
        ratio = max(0.0, min(1.0, (value - minimum) / span))
        return int(5 + ratio * 4)

    @staticmethod
    def _support_color(value: float) -> str:
        if value >= 0.72:
            return "#2BB673"
        if value >= 0.42:
            return "#F4A261"
        return "#D8C98D"

    @staticmethod
    def _support_radius(value: float | None) -> int:
        if value is None:
            return 5
        ratio = max(0.0, min(1.0, value))
        return int(5 + ratio * 5)

    def _dixsg_value_range(self) -> tuple[float, float] | None:
        values: list[float] = []
        for row in self._dixsg_grid:
            if not isinstance(row, list):
                continue
            for raw in row:
                try:
                    value = float(raw)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value) and value > 0:
                    values.append(value)
        if not values:
            return None
        return min(values), max(values)

    @staticmethod
    def _dixsg_color(value: float, value_range: tuple[float, float]) -> str:
        minimum, maximum = value_range
        span = max(maximum - minimum, 1e-9)
        ratio = max(0.0, min(1.0, (value - minimum) / span))
        if ratio < 0.5:
            local = ratio / 0.5
            start = (255, 213, 128)
            end = (244, 162, 97)
        else:
            local = (ratio - 0.5) / 0.5
            start = (244, 162, 97)
            end = (214, 69, 69)
        rgb = tuple(int(start[i] + (end[i] - start[i]) * local) for i in range(3))
        return "#{:02X}{:02X}{:02X}".format(*rgb)

    def _collect_points(self) -> list[tuple[float, float]]:
        points: list[tuple[float, float]] = []
        for station in self._stations:
            point = self._lon_lat(station.get("longitude"), station.get("latitude"))
            if point:
                points.append(point)
        for event in self._regional_events:
            point = self._lon_lat(event.get("centroid_longitude"), event.get("centroid_latitude"))
            if point:
                points.append(point)
        if self._active_layer_id == "dixsg_grid" and self._dixsg_lat_range and self._dixsg_lon_range:
            lat_min, lat_max = self._dixsg_lat_range
            lon_min, lon_max = self._dixsg_lon_range
            points.extend([(lon_min, lat_min), (lon_min, lat_max), (lon_max, lat_min), (lon_max, lat_max)])
        if self._active_layer_id == "ipp_points" and self._ipp_points:
            points.extend((lon, lat) for lat, lon in self._ipp_points)
        return points

    @staticmethod
    def _bounds(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
        lons = [p[0] for p in points]
        lats = [p[1] for p in points]
        min_lon, max_lon = min(lons), max(lons)
        min_lat, max_lat = min(lats), max(lats)
        lon_pad = max((max_lon - min_lon) * 0.18, 0.5)
        lat_pad = max((max_lat - min_lat) * 0.18, 0.5)
        return min_lon - lon_pad, max_lon + lon_pad, min_lat - lat_pad, max_lat + lat_pad

    def _zoomed_bounds(self, bounds: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        if abs(self._zoom - 1.0) < 1e-6:
            return bounds
        min_lon, max_lon, min_lat, max_lat = bounds
        center_lon = (min_lon + max_lon) / 2
        center_lat = (min_lat + max_lat) / 2
        half_lon = (max_lon - min_lon) / (2 * self._zoom)
        half_lat = (max_lat - min_lat) / (2 * self._zoom)
        return center_lon - half_lon, center_lon + half_lon, center_lat - half_lat, center_lat + half_lat

    def _project_point(self, lon: object, lat: object, rect, bounds: tuple[float, float, float, float]) -> QPointF | None:
        point = self._lon_lat(lon, lat)
        if not point:
            return None
        lon_value, lat_value = point
        min_lon, max_lon, min_lat, max_lat = bounds
        x_ratio = (lon_value - min_lon) / max(max_lon - min_lon, 1e-9)
        y_ratio = (lat_value - min_lat) / max(max_lat - min_lat, 1e-9)
        x = rect.left() + x_ratio * rect.width()
        y = rect.bottom() - y_ratio * rect.height()
        return QPointF(x, y)

    def _hit_test(self, pos: QPointF) -> tuple[str, dict] | None:
        points = self._collect_points()
        if not points:
            return None
        canvas = self.rect().adjusted(26, 24, -26, -24)
        bounds = self._zoomed_bounds(self._bounds(points))
        for event in reversed(self._regional_events):
            point = self._project_point(event.get("centroid_longitude"), event.get("centroid_latitude"), canvas, bounds)
            if point is not None and self._distance(pos, point) <= 24:
                return "regional", event
        event_by_station = self._station_event_by_station()
        best: tuple[float, dict, dict | None] | None = None
        for station in self._stations:
            point = self._project_point(station.get("longitude"), station.get("latitude"), canvas, bounds)
            if point is None:
                continue
            distance = self._distance(pos, point)
            if distance > 13:
                continue
            code = str(station.get("station_code") or station.get("id") or "")
            station_event = event_by_station.get(code) or event_by_station.get(str(station.get("id") or ""))
            if best is None or distance < best[0]:
                best = (distance, station, station_event)
        if best:
            _, station, station_event = best
            if station_event:
                return "station_event", station_event
            return "station", station
        return None

    @staticmethod
    def _distance(a: QPointF, b: QPointF) -> float:
        dx = a.x() - b.x()
        dy = a.y() - b.y()
        return (dx * dx + dy * dy) ** 0.5

    def _station_event_by_station(self) -> dict[str, dict]:
        mapping: dict[str, dict] = {}
        for event in self._station_events:
            station_id = str(event.get("station_id") or "")
            if station_id:
                mapping[station_id] = event
        return mapping

    @staticmethod
    def _lon_lat(lon: object, lat: object) -> tuple[float, float] | None:
        try:
            lon_value = float(lon)
            lat_value = float(lat)
        except (TypeError, ValueError):
            return None
        return lon_value, lat_value

    def _selected_station_ids(self) -> set[str]:
        if not self._selected_event:
            return set()
        if self._selected_type == "regional":
            return {str(item) for item in self._selected_event.get("station_ids") or []}
        if self._selected_type == "station":
            station = self._selected_event.get("station_id")
            return {str(station)} if station else set()
        return set()

    @staticmethod
    def _risk_color(level: object) -> str:
        return {
            "NORMAL": "#2BB673",
            "LOW": "#E9C46A",
            "MEDIUM": "#F4A261",
            "HIGH": "#E76F51",
            "SEVERE": "#D64545",
        }.get(str(level or ""), "#E76F51")

    @staticmethod
    def _station_color(level: object, has_event: bool, selected: bool) -> str:
        if selected:
            return "#D64545"
        if str(level or "") in {"HIGH", "SEVERE"}:
            return "#D64545"
        if has_event:
            return "#E76F51"
        return "#4A90C2"

    @staticmethod
    def _risk_label(level: object) -> str:
        return {
            "NORMAL": "正常",
            "LOW": "低风险",
            "MEDIUM": "中风险",
            "HIGH": "高风险",
            "SEVERE": "严重",
        }.get(str(level or ""), "事件")
