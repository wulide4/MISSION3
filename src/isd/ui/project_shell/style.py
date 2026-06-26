from __future__ import annotations

from PySide6.QtWidgets import QAbstractItemView, QTableWidget

from isd.ui.theme import C, P, product_panel_style, product_text_box_style


def product_dialog_stylesheet() -> str:
    """Shared R-UI-2 style for workspace dialogs and embedded centers."""
    return f"""
        QDialog {{
            background: {P.APP_BG};
            color: {P.TEXT};
        }}
        QWidget {{
            background: {P.APP_BG};
            color: {P.TEXT};
        }}
        QLabel {{
            background: transparent;
            color: {P.TEXT};
        }}
        QTabWidget::pane {{
            background: {P.APP_BG};
            border-top: 1px solid {P.PANEL_BORDER};
        }}
        QTabBar::tab {{
            background: {P.TOPBAR_BG_2};
            color: {P.TEXT_INVERSE};
            border: none;
            border-top-left-radius: {P.RADIUS_SM}px;
            border-top-right-radius: {P.RADIUS_SM}px;
            padding: 9px 28px;
            margin-right: 4px;
            min-width: 96px;
            font-weight: 800;
        }}
        QTabBar::tab:selected {{
            background: {P.BLUE};
            color: white;
        }}
        QTabBar::tab:hover:!selected {{
            background: {P.SIDEBAR_BG_2};
        }}
        QPushButton {{
            background: {P.BLUE};
            color: white;
            border: none;
            border-radius: {P.RADIUS_SM}px;
            padding: 8px 16px;
            min-height: 28px;
            font-weight: 800;
        }}
        QPushButton:hover {{
            background: {P.BLUE_HOVER};
        }}
        QPushButton[secondary="true"] {{
            background: {P.PANEL_ALT};
            color: {P.TEXT};
            border: 1px solid {P.PANEL_BORDER_STRONG};
        }}
        QPushButton[secondary="true"]:hover {{
            color: {P.BLUE};
            background: {P.PANEL_MUTED};
            border-color: {P.BLUE};
        }}
        QPushButton:disabled {{
            background: {P.PANEL_MUTED};
            color: {P.TEXT_MUTED};
            border: 1px solid {P.PANEL_BORDER};
        }}
        QLineEdit, QComboBox, QTextEdit {{
            background: {P.PANEL};
            color: {P.TEXT};
            border: 1px solid {P.PANEL_BORDER_STRONG};
            border-radius: {P.RADIUS_SM}px;
            padding: 7px 9px;
        }}
        QLineEdit:focus, QComboBox:focus, QTextEdit:focus {{
            border-color: {P.BLUE};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}
        QComboBox QAbstractItemView {{
            background: {P.PANEL};
            color: {P.TEXT};
            border: 1px solid {P.PANEL_BORDER_STRONG};
            selection-background-color: rgba(47, 128, 237, 0.14);
            selection-color: {P.TEXT};
            outline: none;
        }}
        QGroupBox {{
            background: {P.PANEL};
            color: {P.TEXT};
            border: 1px solid {P.PANEL_BORDER};
            border-radius: {P.RADIUS_MD}px;
            margin-top: 12px;
            padding: 12px;
            font-weight: 800;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 10px;
            padding: 0 6px;
            color: {P.TEXT};
        }}
        QCheckBox {{
            background: transparent;
            color: {P.TEXT};
            spacing: 8px;
        }}
        QScrollBar:vertical {{
            background: {P.PANEL_ALT};
            width: 8px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical {{
            background: {P.PANEL_BORDER_STRONG};
            min-height: 30px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {P.TEXT_MUTED};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}
    """


def product_title_style(size: int = 20) -> str:
    return f"font-size: {size}px; font-weight: 900; color: {P.TEXT}; background: transparent;"


def product_caption_style() -> str:
    return f"color: {P.TEXT_MUTED}; font-size: 12px; background: transparent;"


def product_section_label_style() -> str:
    return f"color: {P.TEXT}; font-size: 13px; font-weight: 900; background: transparent;"


def workspace_card_style() -> str:
    """Dark migration card style for the current project workspace."""
    return f"""
        QFrame {{
            background: {C.BG_SURFACE};
            border: 1px solid {C.BORDER};
            border-radius: 10px;
        }}
    """


def workspace_text_box_style() -> str:
    """Text box style for dark workspace inspector content."""
    return f"""
        background: {C.BG_BASE};
        border: 1px solid {C.BORDER};
        border-radius: 10px;
        padding: 8px;
        color: {C.TEXT_PRIMARY};
    """


def product_workspace_card_style() -> str:
    """Light R-UI-2 card style for the map-first workspace migration."""
    return f"QFrame {{ {product_panel_style(P.PANEL, P.RADIUS_MD)} }}"


def product_workspace_text_box_style() -> str:
    """Light R-UI-2 text container style for inspector and assistant surfaces."""
    return product_text_box_style()


def apply_workspace_table_style(table: QTableWidget) -> None:
    """Apply consistent dark workspace styling to tables."""
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.setStyleSheet(
        f"""
        QTableWidget {{
            background: {C.BG_BASE};
            alternate-background-color: #101827;
            color: {C.TEXT_PRIMARY};
            border: 1px solid {C.BORDER};
            border-radius: 8px;
            selection-background-color: #1f5f92;
            selection-color: {C.TEXT_PRIMARY};
            gridline-color: {C.BORDER};
        }}
        QTableWidget::item {{
            padding: 6px;
            border-bottom: 1px solid rgba(80, 96, 128, 0.25);
        }}
        QHeaderView::section {{
            background: #132033;
            color: {C.TEXT_SECONDARY};
            border: none;
            border-bottom: 1px solid {C.BORDER};
            padding: 7px 8px;
            font-weight: 700;
        }}
        """
    )


def apply_product_table_style(table: QTableWidget) -> None:
    """Apply the R-UI-2 light table style for productized workspace panels."""
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.setStyleSheet(
        f"""
        QTableWidget {{
            background: {P.PANEL};
            alternate-background-color: {P.PANEL_ALT};
            color: {P.TEXT};
            border: 1px solid {P.PANEL_BORDER};
            border-radius: {P.RADIUS_MD}px;
            selection-background-color: rgba(47, 128, 237, 0.14);
            selection-color: {P.TEXT};
            gridline-color: {P.PANEL_BORDER};
        }}
        QTableWidget::item {{
            padding: 7px 8px;
            border-bottom: 1px solid {P.PANEL_BORDER};
        }}
        QHeaderView::section {{
            background: {P.PANEL_ALT};
            color: {P.TEXT_SECONDARY};
            border: none;
            border-bottom: 1px solid {P.PANEL_BORDER};
            padding: 8px;
            font-weight: 800;
        }}
        """
    )
