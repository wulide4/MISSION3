from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from isd.ui.theme import C


class CollapsibleSection(QFrame):
    """Lightweight collapsible panel for workspace sidebars."""

    def __init__(self, title: str, content: QWidget, *, expanded: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._content = content
        self._title = title
        self.setStyleSheet(
            """
            QFrame {
                background: transparent;
                border: none;
                border-bottom: 1px solid #303846;
                border-radius: 0;
            }
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        self.toggle_btn = QToolButton()
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(expanded)
        self.toggle_btn.setFixedSize(22, 22)
        self.toggle_btn.setStyleSheet(
            f"""
            QToolButton {{
                background: transparent;
                color: {C.TEXT_SECONDARY};
                border: none;
                font-weight: 800;
            }}
            QToolButton:hover {{
                color: {C.ACCENT};
            }}
            """
        )
        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {C.TEXT_PRIMARY}; padding: 8px 0;")
        self.toggle_btn.clicked.connect(self.set_expanded)
        header.addWidget(self.toggle_btn)
        header.addWidget(self.title_label, 1)
        layout.addLayout(header)
        layout.addWidget(content)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool) -> None:
        self.toggle_btn.setChecked(expanded)
        self.toggle_btn.setText("▾" if expanded else "▸")
        self._content.setVisible(expanded)
