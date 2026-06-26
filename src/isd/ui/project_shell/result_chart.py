from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from isd.ui.theme import P


class ResultSparklineWidget(QWidget):
    """Small native trend chart for a selected result series."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._values: list[float] = []
        self._title = "成果趋势"
        self._message = "选择一个成果后显示趋势图"
        self._threshold: float | None = None
        self._event_range: tuple[float, float] | None = None
        self._note = ""
        self.setMinimumHeight(210)

    def set_series(
        self,
        values: list[float],
        title: str = "成果趋势",
        *,
        threshold: float | None = None,
        event_range: tuple[float, float] | None = None,
        note: str = "",
    ) -> None:
        self._values = [float(value) for value in values if math.isfinite(float(value))]
        self._title = title
        self._threshold = threshold if threshold is not None and math.isfinite(float(threshold)) else None
        self._event_range = event_range
        self._note = note
        self._message = "暂无可绘制的时序数据" if not self._values else ""
        self.update()

    def clear(self, message: str = "选择一个成果后显示趋势图") -> None:
        self._values = []
        self._message = message
        self._threshold = None
        self._event_range = None
        self._note = ""
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.fillRect(rect, QColor(P.PANEL))
        painter.setPen(QPen(QColor(P.PANEL_BORDER), 1))
        painter.drawRoundedRect(rect, 8, 8)

        content = QRectF(rect).adjusted(12, 10, -12, -14)
        self._draw_title(painter, content)
        plot = content.adjusted(0, 24, 0, -36)
        self._draw_grid(painter, plot)
        if not self._values:
            self._draw_empty(painter, plot)
            return
        self._draw_series(painter, plot)
        self._draw_axis_labels(painter, content, plot)

    def _draw_title(self, painter: QPainter, content: QRectF) -> None:
        painter.setPen(QColor(P.TEXT))
        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(content.left(), content.top(), content.width(), 18, Qt.AlignmentFlag.AlignLeft, self._title)

    @staticmethod
    def _draw_grid(painter: QPainter, plot: QRectF) -> None:
        painter.setPen(QPen(QColor(P.MAP_GRID), 1))
        for i in range(4):
            y = plot.top() + plot.height() * i / 3
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        for i in range(5):
            x = plot.left() + plot.width() * i / 4
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

    def _draw_empty(self, painter: QPainter, plot: QRectF) -> None:
        painter.setPen(QColor(P.TEXT_MUTED))
        painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, self._message)

    def _draw_series(self, painter: QPainter, plot: QRectF) -> None:
        values = self._downsample(self._values, max_points=max(80, int(plot.width())))
        if len(values) < 2:
            self._draw_empty(painter, plot)
            return

        data_minimum = min(values)
        data_maximum = max(values)
        minimum = data_minimum
        maximum = data_maximum
        if self._threshold is not None:
            minimum = min(minimum, self._threshold)
            maximum = max(maximum, self._threshold)
        span = maximum - minimum
        if abs(span) < 1e-12:
            span = 1.0

        if self._event_range:
            start, end = self._event_range
            left_ratio = max(0.0, min(1.0, start))
            right_ratio = max(left_ratio, min(1.0, end))
            event_rect = QRectF(
                plot.left() + plot.width() * left_ratio,
                plot.top(),
                plot.width() * max(right_ratio - left_ratio, 0.008),
                plot.height(),
            )
            painter.fillRect(event_rect, QColor(255, 194, 74, 34))

        points: list[QPointF] = []
        for index, value in enumerate(values):
            x = plot.left() + plot.width() * index / max(len(values) - 1, 1)
            y = plot.bottom() - ((value - minimum) / span) * plot.height()
            points.append(QPointF(x, y))

        fill_path = QPainterPath(points[0])
        for point in points[1:]:
            fill_path.lineTo(point)
        fill_path.lineTo(QPointF(points[-1].x(), plot.bottom()))
        fill_path.lineTo(QPointF(points[0].x(), plot.bottom()))
        fill_path.closeSubpath()
        painter.fillPath(fill_path, QColor(47, 128, 237, 42))

        line_path = QPainterPath(points[0])
        for point in points[1:]:
            line_path.lineTo(point)
        painter.setPen(QPen(QColor(P.CYAN), 2))
        painter.drawPath(line_path)

        if self._threshold is not None:
            y = plot.bottom() - ((self._threshold - minimum) / span) * plot.height()
            pen = QPen(QColor(244, 162, 97), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(244, 162, 97))
            painter.drawText(QPointF(plot.left() + 4, y - 3), f"阈值 {self._threshold:.3g}")

        painter.setPen(QPen(QColor(255, 194, 74), 1))
        max_index = values.index(data_maximum)
        min_index = values.index(data_minimum)
        for index in {max_index, min_index}:
            point = points[index]
            painter.setBrush(QColor(255, 194, 74))
            painter.drawEllipse(point, 3, 3)

    def _draw_axis_labels(self, painter: QPainter, content: QRectF, plot: QRectF) -> None:
        minimum = min(self._values)
        maximum = max(self._values)
        painter.setPen(QColor(P.TEXT_MUTED))
        font = QFont()
        font.setPointSize(8)
        painter.setFont(font)
        painter.drawText(content.left(), plot.bottom() + 4, content.width(), 14, Qt.AlignmentFlag.AlignLeft, f"n={len(self._values)}")
        painter.drawText(
            content.left(),
            plot.bottom() + 4,
            content.width(),
            14,
            Qt.AlignmentFlag.AlignRight,
            f"min {minimum:.3g} / max {maximum:.3g}",
        )
        if self._note:
            painter.drawText(
                content.left(),
                plot.bottom() + 18,
                content.width(),
                14,
                Qt.AlignmentFlag.AlignLeft,
                self._note[:80],
            )

    @staticmethod
    def _downsample(values: list[float], max_points: int) -> list[float]:
        if len(values) <= max_points:
            return values
        step = len(values) / max_points
        sampled: list[float] = []
        for index in range(max_points):
            start = int(index * step)
            end = max(start + 1, int((index + 1) * step))
            chunk = values[start:end]
            sampled.append(sum(chunk) / len(chunk))
        return sampled
