"""Side navigation with a restrained enterprise-style icon system."""
from __future__ import annotations

from PySide6.QtCore import Qt, QSize, Signal, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from isd.ui.i18n import LanguageManager, tr
from isd.ui.theme import C


def _line_icon(kind: str, color: str = C.TEXT_SECONDARY, size: int = 22) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    s = float(size)

    if kind == "home":
        painter.drawLine(int(s * 0.22), int(s * 0.48), int(s * 0.50), int(s * 0.24))
        painter.drawLine(int(s * 0.50), int(s * 0.24), int(s * 0.78), int(s * 0.48))
        painter.drawRect(int(s * 0.30), int(s * 0.47), int(s * 0.40), int(s * 0.32))
    elif kind == "task":
        for y in (0.30, 0.50, 0.70):
            painter.drawLine(int(s * 0.30), int(s * y), int(s * 0.78), int(s * y))
            painter.drawEllipse(QRectF(s * 0.16, s * y - s * 0.035, s * 0.07, s * 0.07))
    elif kind == "upload":
        painter.drawLine(int(s * 0.50), int(s * 0.20), int(s * 0.50), int(s * 0.62))
        painter.drawLine(int(s * 0.34), int(s * 0.42), int(s * 0.50), int(s * 0.20))
        painter.drawLine(int(s * 0.66), int(s * 0.42), int(s * 0.50), int(s * 0.20))
        painter.drawLine(int(s * 0.25), int(s * 0.76), int(s * 0.75), int(s * 0.76))
    elif kind == "download":
        painter.drawLine(int(s * 0.50), int(s * 0.20), int(s * 0.50), int(s * 0.62))
        painter.drawLine(int(s * 0.34), int(s * 0.48), int(s * 0.50), int(s * 0.66))
        painter.drawLine(int(s * 0.66), int(s * 0.48), int(s * 0.50), int(s * 0.66))
        painter.drawLine(int(s * 0.25), int(s * 0.78), int(s * 0.75), int(s * 0.78))
    elif kind == "preprocess":
        painter.drawEllipse(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52))
        painter.drawLine(int(s * 0.50), int(s * 0.12), int(s * 0.50), int(s * 0.24))
        painter.drawLine(int(s * 0.50), int(s * 0.76), int(s * 0.50), int(s * 0.88))
        painter.drawLine(int(s * 0.12), int(s * 0.50), int(s * 0.24), int(s * 0.50))
        painter.drawLine(int(s * 0.76), int(s * 0.50), int(s * 0.88), int(s * 0.50))
    elif kind == "visual":
        painter.drawRect(int(s * 0.20), int(s * 0.22), int(s * 0.60), int(s * 0.56))
        painter.drawLine(int(s * 0.30), int(s * 0.65), int(s * 0.42), int(s * 0.50))
        painter.drawLine(int(s * 0.42), int(s * 0.50), int(s * 0.54), int(s * 0.58))
        painter.drawLine(int(s * 0.54), int(s * 0.58), int(s * 0.70), int(s * 0.36))
    elif kind == "analysis":
        painter.drawLine(int(s * 0.22), int(s * 0.78), int(s * 0.22), int(s * 0.24))
        painter.drawLine(int(s * 0.22), int(s * 0.78), int(s * 0.80), int(s * 0.78))
        painter.drawLine(int(s * 0.30), int(s * 0.64), int(s * 0.45), int(s * 0.52))
        painter.drawLine(int(s * 0.45), int(s * 0.52), int(s * 0.58), int(s * 0.58))
        painter.drawLine(int(s * 0.58), int(s * 0.58), int(s * 0.74), int(s * 0.34))
    elif kind == "report":
        painter.drawRect(int(s * 0.28), int(s * 0.16), int(s * 0.46), int(s * 0.68))
        painter.drawLine(int(s * 0.36), int(s * 0.38), int(s * 0.65), int(s * 0.38))
        painter.drawLine(int(s * 0.36), int(s * 0.52), int(s * 0.65), int(s * 0.52))
        painter.drawLine(int(s * 0.36), int(s * 0.66), int(s * 0.55), int(s * 0.66))
    elif kind == "settings":
        painter.drawEllipse(QRectF(s * 0.32, s * 0.32, s * 0.36, s * 0.36))
        for a, b, c, d in (
            (0.50, 0.12, 0.50, 0.24),
            (0.50, 0.76, 0.50, 0.88),
            (0.12, 0.50, 0.24, 0.50),
            (0.76, 0.50, 0.88, 0.50),
            (0.23, 0.23, 0.31, 0.31),
            (0.69, 0.69, 0.77, 0.77),
            (0.69, 0.31, 0.77, 0.23),
            (0.23, 0.77, 0.31, 0.69),
        ):
            painter.drawLine(int(s * a), int(s * b), int(s * c), int(s * d))

    painter.end()
    return QIcon(pixmap)


class SideNav(QWidget):
    """Sidebar navigation with grouped modules and stable page mapping."""

    page_selected = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._lm = LanguageManager.instance()
        self.setFixedWidth(232)

        self._items: list[tuple[str, str]] = []
        self._page_row_map: dict[int, int] = {}
        self._suppress_signal = False
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 18, 0, 10)
        layout.setSpacing(0)

        name_lbl = QLabel("ISD Monitor")
        name_lbl.setFixedHeight(34)
        name_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        name_lbl.setStyleSheet(f"""
            color: {C.TEXT_PRIMARY};
            font-size: 14px;
            font-weight: 800;
            background: transparent;
            border-left: 2px solid {C.ACCENT_CYAN};
            padding-left: 14px;
            margin: 0 18px 12px 20px;
        """)
        layout.addWidget(name_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {C.BORDER}; margin: 0 18px 10px 18px;")
        layout.addWidget(sep)

        self._list = QListWidget()
        self._list.setCursor(Qt.CursorShape.PointingHandCursor)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setStyleSheet(f"""
            QListWidget {{
                background-color: {C.BG_DARK};
                border: none;
                outline: none;
                padding: 0 10px;
            }}
            QListWidget::item {{
                color: {C.TEXT_SECONDARY};
                padding: 11px 12px;
                border: none;
                border-left: 2px solid transparent;
                border-radius: 6px;
                margin: 2px 0;
                font-size: 14px;
                font-weight: 600;
            }}
            QListWidget::item:hover {{
                color: {C.TEXT_PRIMARY};
                background-color: rgba(95, 151, 190, 0.10);
                border-left-color: {C.ACCENT};
            }}
            QListWidget::item:selected {{
                color: {C.TEXT_PRIMARY};
                background-color: rgba(0, 213, 255, 0.14);
                border-left-color: {C.ACCENT_CYAN};
                font-weight: 700;
            }}
        """)
        self._list.currentRowChanged.connect(self._on_row_changed)
        layout.addWidget(self._list)

    def _on_row_changed(self, row: int) -> None:
        if self._suppress_signal:
            return
        page_idx = self._page_row_map.get(row)
        if page_idx is not None:
            self.page_selected.emit(page_idx)

    def setCurrentRow(self, page_index: int) -> None:
        for list_row, pidx in self._page_row_map.items():
            if pidx == page_index:
                self._suppress_signal = True
                self._list.setCurrentRow(list_row)
                self._suppress_signal = False
                return

    def set_items(self, items: list[tuple[str, str]]) -> None:
        self._items = items
        self._rebuild()

    def _rebuild(self) -> None:
        self._list.clear()
        self._page_row_map.clear()

        groups = [
            ("", [
                ("nav.situation", "situation", "home"),
            ]),
            ("WORKFLOW", [
                ("nav.workspace", "workspace", "upload"),
            ]),
            ("INSIGHT", [
                ("nav.events", "events", "analysis"),
            ]),
            ("OUTPUT", [
                ("nav.report", "report", "report"),
            ]),
        ]

        page_index = 0
        for label_text, group_items in groups:
            if label_text:
                sep_label = QLabel(f"  {label_text}")
                sep_label.setStyleSheet(f"""
                    color: {C.TEXT_MUTED};
                    font-size: 10px;
                    font-weight: 700;
                    padding: 14px 12px 5px 12px;
                    background: transparent;
                """)
                item = QListWidgetItem()
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setSizeHint(QSize(0, 30))
                self._list.addItem(item)
                self._list.setItemWidget(item, sep_label)

            for nav_key, page_key, icon_key in group_items:
                list_row = self._list.count()
                item = QListWidgetItem(_line_icon(icon_key), f"   {tr(nav_key)}")
                item.setData(Qt.ItemDataRole.UserRole, page_key)
                item.setSizeHint(QSize(0, 42))
                self._list.addItem(item)
                self._page_row_map[list_row] = page_index
                page_index += 1

    def refresh_labels(self) -> None:
        current_page = None
        row = self._list.currentRow()
        if row >= 0:
            current_page = self._page_row_map.get(row)

        self._list.blockSignals(True)
        self._rebuild()
        self._list.blockSignals(False)

        if current_page is not None:
            self.setCurrentRow(current_page)
