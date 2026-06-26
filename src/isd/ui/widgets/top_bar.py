from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QHBoxLayout, QWidget, QPushButton

from isd.ui.branding import logo_pixmap
from isd.ui.i18n import LanguageManager, tr
from isd.ui.theme import P, topbar_stylesheet


class TopBar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("TopBar")
        self.setFixedHeight(64)
        self._lm = LanguageManager.instance()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 22, 0)
        layout.setSpacing(12)

        self.brand_mark = QLabel()
        self.brand_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_mark.setFixedSize(68, 48)
        self.brand_mark.setStyleSheet("background: transparent; border: none;")
        logo = logo_pixmap(icon=True)
        if not logo.isNull():
            self.brand_mark.setPixmap(
                logo.scaled(
                    64,
                    44,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            self.brand_mark.setText("GNSS")
            self.brand_mark.setStyleSheet(f"""
                color: {P.CYAN};
                background-color: rgba(14, 165, 233, 0.10);
                border: 1px solid rgba(14, 165, 233, 0.28);
                border-radius: {P.RADIUS_MD}px;
                font-size: 12px;
                font-weight: 800;
            """)

        title_wrap = QWidget()
        title_wrap.setStyleSheet("background: transparent;")
        title_layout = QHBoxLayout(title_wrap)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(0)
        self.title_label = QLabel()
        self.title_label.setStyleSheet(f"""
            color: {P.TEXT_INVERSE};
            font-size: 18px;
            font-weight: 800;
            background: transparent;
        """)
        title_layout.addWidget(self.title_label)

        self.status_label = QLabel()
        self.status_label.setFixedHeight(28)
        self.status_label.setStyleSheet(f"""
            color: {P.GREEN};
            background-color: rgba(34, 197, 94, 0.10);
            border: 1px solid rgba(34, 197, 94, 0.24);
            border-radius: 14px;
            padding: 0 12px;
            font-size: 12px;
            font-weight: 700;
        """)

        self.lang_btn = QPushButton(tr("lang.toggle"))
        self.lang_btn.setFixedSize(48, 28)
        self.lang_btn.setProperty("secondary", True)
        self.lang_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.04);
                color: rgba(248, 250, 252, 0.78);
                border: 1px solid rgba(226, 232, 240, 0.18);
                border-radius: 14px;
                font-weight: 700;
                font-size: 12px;
                padding: 0;
            }}
            QPushButton:hover {{
                color: {P.TEXT_INVERSE};
                border-color: rgba(248, 250, 252, 0.36);
                background-color: rgba(255, 255, 255, 0.07);
            }}
        """)
        self.lang_btn.clicked.connect(self._on_lang_toggle)

        layout.addWidget(self.brand_mark)
        layout.addWidget(title_wrap)
        layout.addStretch()
        layout.addWidget(self.status_label)
        layout.addWidget(self.lang_btn)

        self.setStyleSheet(topbar_stylesheet())

        self._lm.language_changed.connect(self._retranslate)
        self._retranslate()

    def _on_lang_toggle(self) -> None:
        self._lm.switch()

    def _retranslate(self) -> None:
        self.title_label.setText(tr("app.title"))
        self.lang_btn.setText(tr("lang.toggle"))
        self.status_label.setText("任务引擎就绪" if self._lm.lang == "zh_CN" else "Task engine ready")
