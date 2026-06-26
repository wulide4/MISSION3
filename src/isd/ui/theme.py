"""Centralized theme constants and shared stylesheets.

All UI files should import colors from this module instead of hardcoding hex values.
"""
from __future__ import annotations


class C:
    """Color palette — single source of truth."""

    # Backgrounds
    BG_DARK = "#070b12"
    BG_BASE = "#0d1422"
    BG_SURFACE = "#151f34"
    BG_ELEVATED = "#1b2943"

    # Borders / dividers
    BORDER = "#253450"
    BORDER_LIGHT = "#334765"
    BORDER_FOCUS = "#00d5ff"

    # Text
    TEXT_PRIMARY = "#edf3fa"
    TEXT_SECONDARY = "#a6b4c7"
    TEXT_MUTED = "#66758c"
    TEXT_ON_ACCENT = "#ffffff"

    # Accent
    ACCENT = "#2f8ee8"
    ACCENT_CYAN = "#00d5ff"
    ACCENT_PURPLE = "#7c4dff"
    ACCENT_TEAL = "#00bcd4"

    # Status
    SUCCESS = "#00e676"
    WARNING = "#f2c94c"
    ORANGE = "#f2994a"
    DANGER = "#ff1744"
    INFO = "#29b6f6"

    # Gradients
    GRAD_PRIMARY = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1f78c8, stop:1 #255a9a)"
    GRAD_HOVER = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #00d5ff, stop:1 #2f8ee8)"
    GRAD_CTA = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00e676, stop:1 #00e5ff)"
    GRAD_TOPBAR = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #09101c, stop:1 #10192a)"

    # Shadows (via rgba backgrounds)
    SHADOW_CARD = "rgba(0, 0, 0, 0.25)"


class P:
    """Workspace tokens; currently mapped back to the original dark theme."""

    # Shell
    APP_BG = C.BG_DARK
    MAP_BG = "#f3f5f7"
    MAP_GRID = "#d5dce5"
    MAP_GRID_STRONG = "#c2cbd7"

    # Navigation / chrome
    TOPBAR_BG = "#09101c"
    TOPBAR_BG_2 = "#10192a"
    SIDEBAR_BG = "#202734"
    SIDEBAR_BG_2 = "#2b3852"
    SIDEBAR_ACTIVE = C.ACCENT

    # Surfaces
    PANEL = C.BG_SURFACE
    PANEL_ALT = C.BG_BASE
    PANEL_MUTED = C.BG_ELEVATED
    PANEL_BORDER = C.BORDER
    PANEL_BORDER_STRONG = C.BORDER_LIGHT

    # Text
    TEXT = C.TEXT_PRIMARY
    TEXT_SECONDARY = C.TEXT_SECONDARY
    TEXT_MUTED = C.TEXT_MUTED
    TEXT_INVERSE = C.TEXT_PRIMARY

    # Actions / semantic color
    BLUE = C.ACCENT
    BLUE_HOVER = C.ACCENT_CYAN
    ORANGE = C.ORANGE
    GREEN = C.SUCCESS
    YELLOW = C.WARNING
    RED = C.DANGER
    CYAN = C.ACCENT_CYAN

    # Geometry
    RADIUS_SM = 6
    RADIUS_MD = 10
    RADIUS_LG = 14
    SPACE = 8


FONT_FAMILY = "'Segoe UI', 'Microsoft YaHei', sans-serif"


def topbar_stylesheet() -> str:
    return f"""
        QWidget#TopBar {{
            background: qlineargradient(
                x1:0, y1:0, x2:1, y2:0,
                stop:0 {P.TOPBAR_BG}, stop:1 {P.TOPBAR_BG_2}
            );
            border-bottom: 1px solid rgba(226, 232, 240, 0.12);
        }}
    """


def product_panel_style(background: str = P.PANEL, radius: int = P.RADIUS_MD) -> str:
    return f"""
        background: {background};
        border: 1px solid {P.PANEL_BORDER};
        border-radius: {radius}px;
    """


def product_text_box_style() -> str:
    return f"""
        background: {P.PANEL_ALT};
        border: 1px solid {P.PANEL_BORDER};
        border-radius: {P.RADIUS_MD}px;
        padding: 8px;
        color: {P.TEXT};
    """


def page_title_style() -> str:
    return f"""
        font-size: 24px;
        font-weight: 700;
        color: {C.TEXT_PRIMARY};
        margin: 10px 0;
    """


def section_label_style() -> str:
    return f"color: {C.TEXT_SECONDARY}; font-size: 13px;"


def danger_btn_style() -> str:
    return f"""
        QPushButton {{
            background: {C.DANGER};
            color: white;
            font-weight: bold;
            min-height: 28px;
            border: none;
            border-radius: 4px;
            padding: 4px 16px;
        }}
        QPushButton:hover {{
            background: #ff4569;
        }}
    """


def global_stylesheet() -> str:
    return f"""
        QMainWindow {{
            background-color: {C.BG_DARK};
        }}
        QWidget {{
            background-color: {C.BG_DARK};
            color: {C.TEXT_PRIMARY};
            font-family: {FONT_FAMILY};
        }}
        QLabel {{
            color: {C.TEXT_PRIMARY};
        }}
        QPushButton {{
            background: {C.GRAD_PRIMARY};
            color: white;
            border: none;
            border-radius: 6px;
            padding: 8px 16px;
            font-weight: 700;
            font-size: 13px;
            min-height: 28px;
        }}
        QPushButton:hover {{
            background: {C.GRAD_HOVER};
        }}
        QPushButton:pressed {{
            background: {C.ACCENT_PURPLE};
        }}
        QPushButton[secondary="true"] {{
            background: {C.BG_SURFACE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
        }}
        QPushButton[secondary="true"]:hover {{
            border-color: {C.ACCENT_CYAN};
            color: {C.ACCENT_CYAN};
        }}
        QLineEdit {{
            background-color: {C.BG_BASE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 6px;
            padding: 6px 10px;
            min-height: 24px;
        }}
        QLineEdit:focus {{
            border-color: {C.ACCENT_CYAN};
        }}
        QTextEdit {{
            background-color: {C.BG_BASE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 6px;
            padding: 4px;
        }}
        QComboBox {{
            background-color: {C.BG_BASE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 6px;
            padding: 6px 12px;
            min-height: 24px;
        }}
        QComboBox:hover {{
            border-color: {C.ACCENT_CYAN};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}
        QComboBox::down-arrow {{
            image: none;
            border-left: 5px solid transparent;
            border-right: 5px solid transparent;
            border-top: 6px solid {C.TEXT_SECONDARY};
            margin-right: 6px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {C.BG_SURFACE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            selection-background-color: {C.ACCENT};
            outline: none;
        }}
        QGroupBox {{
            background-color: {C.BG_SURFACE};
            border: 1px solid {C.BORDER};
            border-radius: 6px;
            margin-top: 12px;
            padding: 12px;
            font-weight: bold;
        }}
        QGroupBox::title {{
            color: {C.TEXT_PRIMARY};
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 12px;
            padding: 0 8px;
        }}
        QTabWidget::pane {{
            background-color: {C.BG_DARK};
            border-top: 1px solid {C.BORDER};
        }}
        QTabBar::tab {{
            background-color: {C.BG_SURFACE};
            color: {C.TEXT_SECONDARY};
            border: 1px solid {C.BORDER};
            border-bottom: none;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            padding: 8px 18px;
            margin-right: 3px;
            min-width: 84px;
            font-weight: 700;
        }}
        QTabBar::tab:selected {{
            background-color: {C.ACCENT};
            color: {C.TEXT_ON_ACCENT};
            border-color: {C.ACCENT};
        }}
        QTabBar::tab:hover:!selected {{
            background-color: {C.BG_ELEVATED};
            color: {C.ACCENT_CYAN};
            border-color: {C.ACCENT_CYAN};
        }}
        QTabBar::tab:disabled {{
            color: {C.TEXT_MUTED};
        }}
        QTabBar QToolButton {{
            background-color: {C.BG_SURFACE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 4px;
        }}
        QTabBar QToolButton:hover {{
            border-color: {C.ACCENT_CYAN};
            color: {C.ACCENT_CYAN};
        }}
        QTableWidget {{
            background-color: {C.BG_BASE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 6px;
            gridline-color: {C.BORDER};
            selection-background-color: {C.ACCENT};
        }}
        QHeaderView::section {{
            background-color: {C.BG_SURFACE};
            color: {C.ACCENT_CYAN};
            padding: 6px;
            border: none;
            border-bottom: 2px solid {C.ACCENT};
            font-weight: bold;
        }}
        QCheckBox {{
            color: {C.TEXT_PRIMARY};
            spacing: 8px;
        }}
        QCheckBox::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 4px;
            border: 2px solid {C.BORDER};
            background-color: {C.BG_BASE};
        }}
        QCheckBox::indicator:checked {{
            background-color: {C.ACCENT_CYAN};
            border-color: {C.ACCENT_CYAN};
        }}
        QCheckBox::indicator:hover {{
            border-color: {C.ACCENT_CYAN};
        }}
        QProgressBar {{
            background-color: {C.BG_BASE};
            border: 1px solid {C.BORDER};
            border-radius: 6px;
            text-align: center;
            color: {C.TEXT_PRIMARY};
            min-height: 16px;
        }}
        QProgressBar::chunk {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 {C.ACCENT_CYAN}, stop:0.3 {C.ACCENT},
                stop:0.31 rgba(0,0,0,40), stop:0.38 rgba(255,255,255,30),
                stop:0.45 {C.ACCENT}, stop:0.7 {C.ACCENT_CYAN},
                stop:0.71 rgba(0,0,0,40), stop:0.78 rgba(255,255,255,30),
                stop:0.85 {C.ACCENT_CYAN}, stop:1 {C.ACCENT});
            border-radius: 3px;
            width: 20px;
            margin: 1px;
        }}
        QListWidget {{
            background-color: {C.BG_BASE};
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 4px;
            outline: none;
        }}
        QListWidget::item {{
            padding: 6px;
            border-bottom: 1px solid {C.BORDER};
        }}
        QListWidget::item:selected {{
            background-color: {C.ACCENT};
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollBar:vertical {{
            background-color: {C.BG_DARK};
            width: 8px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical {{
            background-color: {C.BORDER};
            min-height: 30px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical:hover {{
            background-color: {C.BORDER_LIGHT};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}
        QScrollBar:horizontal {{
            background-color: {C.BG_DARK};
            height: 8px;
            border-radius: 4px;
        }}
        QScrollBar::handle:horizontal {{
            background-color: {C.BORDER};
            min-width: 30px;
            border-radius: 4px;
        }}
        QScrollBar::handle:horizontal:hover {{
            background-color: {C.BORDER_LIGHT};
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0;
        }}
        QStatusBar {{
            background-color: {C.BG_BASE};
            color: {C.TEXT_SECONDARY};
            border-top: 1px solid {C.BORDER};
        }}
        QSplitter::handle {{
            background-color: {C.BORDER};
        }}
    """

