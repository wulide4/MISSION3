from __future__ import annotations

import math
import warnings
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedLayout,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.application.copilot_action_executor import CopilotActionExecutor
from isd.application.copilot_task_context_service import CopilotTaskContextService
from isd.application.evidence_interpretation_service import EvidenceInterpretationService
from isd.application.evidence_package_service import EvidencePackageService
from isd.application.risk_flags import derive_result_risk_flags
from isd.application.task_templates import build_quick_monitoring_config
from isd.application.ui_context_service import UIContextService
from isd.ui.pages.settings_page import SettingsPage
from isd.ui.project_shell.analysis_start_dialog import AnalysisStartDialog
from isd.ui.project_shell.context import WorkspaceContext
from isd.ui.project_shell.copilot_qa_dialog import CopilotQADialog
try:
    from isd.ui.project_shell.qml_copilot_dialog import QmlCopilotDialog
except Exception:  # noqa: BLE001
    QmlCopilotDialog = None
from isd.ui.project_shell.data_dialog import WorkspaceDataDialog
from isd.ui.project_shell.evidence_interpretation_dialog import EvidenceInterpretationDialog
from isd.ui.project_shell.evidence_package_dialog import EvidencePackageDialog, evidence_package_filename
from isd.ui.project_shell.map_canvas import FallbackMapCanvas
from isd.ui.project_shell.report_dialog import WorkspaceReportDialog
from isd.ui.project_shell.result_chart import ResultSparklineWidget
from isd.ui.project_shell.result_dialog import WorkspaceResultDialog
from isd.ui.project_shell.run_dialog import WorkspaceRunDialog
from isd.ui.project_shell.spatial_layer_model import SpatialLayerState, default_spatial_layer_states
from isd.ui.project_shell.style import (
    apply_workspace_table_style,
    product_workspace_text_box_style,
    workspace_card_style,
    workspace_text_box_style,
)
from isd.ui.theme import C, P


_TERMINAL_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED", "FAILED", "CANCELLED"}
_SUCCESS_STATUSES = {"COMPLETED", "PARTIAL_COMPLETED"}
_THEMATIC_LAYER_IDS = {"roti_station_stat", "dixsg_grid", "ipp_points", "observation_support"}
_BOTTOM_DOCK_DEFAULT_HEIGHT = 300
_BOTTOM_DOCK_EVIDENCE_HEIGHT = 320
_BOTTOM_DOCK_CURVE_HEIGHT = 420
_SOFT_CARD_STYLE = workspace_card_style()
_MUTED_TEXT_BOX_STYLE = workspace_text_box_style()
_INSPECTOR_TEXT_BOX_STYLE = product_workspace_text_box_style()


class ProjectWorkspacePage(QWidget):
    """Map-first project workspace shell.

    The first version focuses on structure.  Existing pages remain reachable as
    migration targets, while new panels are filled in progressively.
    """

    back_requested = Signal()
    open_legacy_requested = Signal(str)

    def __init__(self, bus, workspace_context: WorkspaceContext) -> None:
        super().__init__()
        self.bus = bus
        self.workspace_context = workspace_context
        self.project: dict | None = None
        self._tasks: list[dict] = []
        self._stations: list[dict] = []
        self._files: list[dict] = []
        self._results: list[dict] = []
        self._regional_events: list[dict] = []
        self._station_events: list[dict] = []
        self._condition: dict | None = None
        self._latest_task_detail: dict | None = None
        self._selected_event_type: str | None = None
        self._selected_event: dict | None = None
        self._selected_result: dict | None = None
        self._prefer_layer_context = False
        self._focused_result_ids: set[str] = set()
        self._result_focus_text = "显示当前项目最新成果。"
        self._spatial_layers: dict[str, SpatialLayerState] = default_spatial_layer_states()
        self._active_layer_id = "station_distribution"
        self._station_stat_values: dict[str, float] = {}
        self._station_stat_aggregation = ""
        self._station_stat_unit = ""
        self._observation_support_layer: dict = {}
        self._dixsg_grid_layer: dict = {}
        self._ipp_points_layer: dict = {}
        self._active_station_stat_values: dict[str, float] = {}
        self._active_dixsg_grid_layer: dict = {}
        self._active_ipp_points_layer: dict = {}
        self._active_layer_time_info: dict = {"scope": "full_day", "label": "全日", "note": ""}
        self._layer_notice = ""
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_running_state)
        self._refresh_timer.start(3000)
        self._build_ui()

    def _build_ui(self) -> None:
        self.setStyleSheet(f"background: {P.APP_BG};")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_command_bar())

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.main_splitter.addWidget(self._build_left_panel())
        self.main_splitter.addWidget(self._build_map_canvas())
        self.main_splitter.addWidget(self._build_right_panel())
        self.main_splitter.setHandleWidth(1)
        self.main_splitter.setStyleSheet(f"QSplitter::handle {{ background: {P.PANEL_BORDER}; }}")
        self.main_splitter.setSizes([250, 1160, 340])
        root.addWidget(self.main_splitter, 1)

        self.bottom_dock_panel = self._build_bottom_panel()
        self.bottom_dock_panel.setParent(self)
        self.bottom_dock_panel.hide()
        self.bottom_dock_panel.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "bottom_dock_panel") and not self.bottom_dock_panel.isHidden():
            self._resize_bottom_dock_for_current_tab()

    def _build_command_bar(self) -> QWidget:
        bar = QFrame()
        bar.setFixedHeight(58)
        bar.setStyleSheet(
            f"background: {P.TOPBAR_BG_2}; border-bottom: 1px solid rgba(226, 232, 240, 0.12);"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 14, 0)
        layout.setSpacing(12)

        self.back_btn = QPushButton("← 项目中心")
        self.back_btn.setProperty("secondary", "true")
        self.back_btn.setFixedHeight(36)
        self.back_btn.clicked.connect(self.back_requested.emit)
        self.project_title = QLabel("未打开项目")
        self.project_title.setStyleSheet(
            f"font-size: 18px; font-weight: 800; color: {P.TEXT_INVERSE}; background: transparent;"
        )
        self.project_meta = QLabel("—")
        self.project_meta.setStyleSheet(
            "color: rgba(248, 250, 252, 0.68); font-size: 12px; background: transparent;"
        )
        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(2)
        title_box.addWidget(self.project_title)
        title_box.addWidget(self.project_meta)

        self.reanalyze_btn = QPushButton("重新分析")
        self.reanalyze_btn.setFixedHeight(36)
        self.reanalyze_btn.clicked.connect(self._handle_top_action_button)
        self.report_btn = QPushButton("生成报告")
        self.report_btn.setProperty("secondary", "true")
        self.report_btn.setFixedHeight(36)
        self.report_btn.clicked.connect(self._handle_top_action_button)
        self.more_btn = QPushButton("更多 ▾")
        self.more_btn.setProperty("secondary", "true")
        self.more_btn.setFixedHeight(36)
        self.more_btn.setToolTip("打开数据、运行、成果和旧版兼容入口。")
        self.more_btn.clicked.connect(self._open_more_actions_menu)

        layout.addWidget(self.back_btn)
        layout.addLayout(title_box, 1)
        layout.addWidget(self.report_btn)
        layout.addWidget(self.reanalyze_btn)
        layout.addWidget(self.more_btn)
        return bar

    def _build_left_panel(self) -> QWidget:
        panel = QFrame()
        panel.setFixedWidth(250)
        panel.setMinimumHeight(0)
        panel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Ignored)
        panel.setStyleSheet(
            f"background: {P.SIDEBAR_BG}; border-right: 1px solid rgba(226, 232, 240, 0.12);"
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(0)

        self.left_tabs = QTabWidget()
        self.left_tabs.setMinimumHeight(0)
        self.left_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.left_tabs.setStyleSheet(
            f"""
            QTabWidget::pane {{
                border: none;
                background: {P.SIDEBAR_BG};
            }}
            QTabBar::tab {{
                background: transparent;
                color: rgba(248, 250, 252, 0.78);
                border: none;
                padding: 8px 14px;
                margin: 0;
                font-weight: 800;
                font-size: 13px;
            }}
            QTabBar::tab:selected {{
                background: {P.BLUE};
                color: white;
                border-radius: {P.RADIUS_SM}px;
            }}
            QTabBar::tab:hover:!selected {{
                background: {P.SIDEBAR_BG_2};
                color: {P.TEXT_INVERSE};
                border-radius: {P.RADIUS_SM}px;
            }}
            QListWidget {{
                background: {P.SIDEBAR_BG};
                border: none;
                color: {P.TEXT_INVERSE};
                outline: none;
                font-size: 13px;
            }}
            QListWidget::item {{
                padding: 10px 12px;
                border-bottom: 1px solid rgba(120, 136, 160, 0.18);
            }}
            QListWidget::item:selected {{
                background: rgba(47, 128, 237, 0.24);
                color: white;
                border-left: 4px solid {P.BLUE};
            }}
            QScrollBar:vertical {{
                background: {P.SIDEBAR_BG};
                width: 7px;
                margin: 2px 0;
            }}
            QScrollBar::handle:vertical {{
                background: rgba(148, 163, 184, 0.38);
                border-radius: 3px;
                min-height: 28px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: rgba(203, 213, 225, 0.56);
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
                background: transparent;
            }}
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            """
        )
        self.layer_list = QListWidget()
        self.layer_list.setMinimumHeight(0)
        self.layer_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self._add_layer_group("基础图层")
        for item in ["测站分布", "站点风险"]:
            self.layer_list.addItem(QListWidgetItem(item))
        self._add_layer_group("扰动结果")
        for item in ["区域扰动事件", "ROTI 图层", "DIXSG 图层", "IPP 轨迹"]:
            self.layer_list.addItem(QListWidgetItem(item))
        self.layer_list.itemClicked.connect(self._on_layer_item_clicked)
        self._render_layer_list()
        self.event_list = QListWidget()
        self.event_list.setMinimumHeight(0)
        self.event_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.event_list.currentItemChanged.connect(self._on_event_selected)
        self.data_list = QListWidget()
        self.data_list.setMinimumHeight(0)
        self.data_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.left_tabs.addTab(self.layer_list, "图层")
        self.left_tabs.addTab(self.event_list, "事件")
        self.left_tabs.addTab(self.data_list, "数据")
        layout.addWidget(self.left_tabs, 1)
        return panel

    def _add_layer_group(self, title: str) -> None:
        item = QListWidgetItem(title)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        item.setForeground(QColor(C.TEXT_SECONDARY))
        self.layer_list.addItem(item)

    def _render_layer_list(self) -> None:
        if not hasattr(self, "layer_list"):
            return
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        groups = [
            ("基础图层", ["station_distribution", "station_event_risk"]),
            ("扰动结果", ["regional_event", "roti_station_stat", "observation_support", "dixsg_grid", "ipp_points"]),
        ]
        for title, layer_ids in groups:
            self._add_layer_group(title)
            for layer_id in layer_ids:
                layer = self._spatial_layers.get(layer_id)
                if not layer:
                    continue
                label = layer.name
                if layer.layer_id == self._active_layer_id and layer.layer_type != "base":
                    label = f"● {label}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, layer.layer_id)
                item.setToolTip(layer.unavailable_reason if not layer.available else self._layer_tooltip(layer))
                flags = item.flags() | Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(flags)
                item.setCheckState(Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked)
                if not layer.available:
                    item.setForeground(QColor("#7f8da3"))
                elif layer.layer_id == self._active_layer_id:
                    item.setForeground(QColor("#ffffff"))
                else:
                    item.setForeground(QColor(C.TEXT_PRIMARY))
                self.layer_list.addItem(item)
        self.layer_list.blockSignals(False)

    def _on_layer_item_clicked(self, item: QListWidgetItem) -> None:
        layer_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not layer_id:
            return
        layer = self._spatial_layers.get(layer_id)
        if not layer:
            return
        if not layer.available:
            item.setCheckState(Qt.CheckState.Unchecked)
            reason = layer.unavailable_reason or "当前任务暂无该图层数据。"
            self._layer_notice = reason
            self._apply_active_layer_to_map()
            QMessageBox.information(self, "图层不可用", reason)
            self._render_layer_list()
            return
        checked = item.checkState() == Qt.CheckState.Checked
        layer.visible = checked
        if layer.layer_type != "base" and checked:
            for other in self._spatial_layers.values():
                if other.layer_type != "base" and other.layer_id != layer.layer_id:
                    other.visible = False
            self._active_layer_id = layer.layer_id
            self._layer_notice = self._layer_notice_for(layer)
            self._prefer_layer_context = layer.layer_id in _THEMATIC_LAYER_IDS
        elif layer.layer_type != "base" and not checked and self._active_layer_id == layer.layer_id:
            self._active_layer_id = "station_distribution"
            self._layer_notice = ""
            self._prefer_layer_context = False
        elif layer.layer_type == "base" and checked:
            for other in self._spatial_layers.values():
                if other.layer_type != "base":
                    other.visible = False
            self._active_layer_id = "station_distribution"
            self._layer_notice = ""
            self._prefer_layer_context = False
        else:
            self._layer_notice = self._layer_notice_for(self._spatial_layers.get(self._active_layer_id, layer))
        self._render_layer_list()
        self._apply_active_layer_to_map()
        self._show_default_context()

    @staticmethod
    def _layer_tooltip(layer: SpatialLayerState) -> str:
        parts = [layer.name]
        if layer.aggregation:
            parts.append(f"聚合：{layer.aggregation}")
        if layer.unit:
            parts.append(f"单位：{layer.unit}")
        return "\n".join(parts)

    @staticmethod
    def _panel_section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"font-size: 13px; font-weight: 900; color: {P.TEXT}; margin-top: 4px; "
            "background: transparent;"
        )
        return label

    @staticmethod
    def _metric_name_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 12px; color: {P.TEXT_MUTED}; background: transparent;")
        return label

    @staticmethod
    def _metric_value_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 17px; font-weight: 900; color: {P.TEXT}; background: transparent;")
        return label

    def _build_map_canvas(self) -> QWidget:
        wrapper = QFrame()
        wrapper.setMinimumHeight(0)
        wrapper.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        wrapper.setStyleSheet(f"background: {P.MAP_BG}; border: none;")
        stack = QStackedLayout(wrapper)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.map_canvas = FallbackMapCanvas()
        self.map_canvas.object_selected.connect(self._on_map_object_selected)
        stack.addWidget(self.map_canvas)

        overlay = QWidget()
        overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        overlay.setStyleSheet("background: transparent;")
        overlay_layout = QVBoxLayout(overlay)
        overlay_layout.setContentsMargins(18, 18, 18, 18)
        overlay_layout.setSpacing(0)
        tool_row = QHBoxLayout()
        tool_row.setSpacing(8)
        for text, tip, handler in [
            ("＋", "放大", self.map_canvas.zoom_in),
            ("－", "缩小", self.map_canvas.zoom_out),
            ("⌂", "回到全图", self.map_canvas.reset_view),
            ("⟳", "刷新地图", self.map_canvas.update),
        ]:
            btn = QToolButton()
            btn.setText(text)
            btn.setToolTip(tip)
            btn.setFixedSize(QSize(34, 34))
            btn.clicked.connect(handler)
            btn.setStyleSheet(
                f"""
                QToolButton {{
                    background: rgba(255, 255, 255, 230);
                    color: {P.TEXT};
                    border: 1px solid rgba(148, 163, 184, 0.55);
                    border-radius: 17px;
                    font-size: 16px;
                    font-weight: 800;
                }}
                QToolButton:hover {{
                    background: #ffffff;
                    border-color: {P.BLUE};
                    color: {P.BLUE};
                }}
                """
            )
            tool_row.addWidget(btn)
        tool_row.addStretch()
        overlay_layout.addLayout(tool_row)
        overlay_layout.addStretch()
        stack.addWidget(overlay)
        return wrapper

    def _build_right_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("WorkspaceInspectorPanel")
        panel.setFixedWidth(340)
        panel.setMinimumHeight(0)
        panel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Ignored)
        panel.setStyleSheet(
            f"""
            QFrame#WorkspaceInspectorPanel {{
                background: {P.PANEL};
                border-left: 1px solid {P.PANEL_BORDER};
            }}
            QPushButton {{
                background: {P.BLUE};
                color: white;
                border: none;
                border-radius: {P.RADIUS_SM}px;
                padding: 7px 12px;
                font-weight: 800;
            }}
            QPushButton:hover {{
                background: {P.BLUE_HOVER};
            }}
            QPushButton[secondary="true"] {{
                background: {P.PANEL_ALT};
                color: {P.TEXT};
                border: 1px solid {P.PANEL_BORDER};
            }}
            QPushButton[secondary="true"]:hover {{
                background: {P.PANEL_MUTED};
                color: {P.BLUE};
                border-color: {P.PANEL_BORDER_STRONG};
            }}
            QComboBox {{
                background: {P.PANEL_ALT};
                color: {P.TEXT};
                border: 1px solid {P.PANEL_BORDER};
                border-radius: {P.RADIUS_SM}px;
                padding: 6px 10px;
            }}
            QLabel {{
                background: transparent;
            }}
            """
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(12)

        self.inspector_title = QLabel("上下文检查器")
        self.inspector_title.setStyleSheet(
            f"font-size: 16px; font-weight: 900; color: {P.TEXT}; background: transparent;"
        )
        self.conclusion = QLabel("请选择或打开一个项目。")
        self.conclusion.setWordWrap(True)
        self.conclusion.setStyleSheet(
            f"color: {P.TEXT_SECONDARY}; font-size: 13px; line-height: 1.45; background: transparent;"
        )

        self.context_stack = QStackedWidget()
        self.context_stack.setMinimumHeight(0)
        self.context_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.context_stack.setStyleSheet("background: transparent; border: none;")

        result_overview = QWidget()
        overview_layout = QVBoxLayout(result_overview)
        overview_layout.setContentsMargins(0, 0, 0, 0)
        overview_layout.setSpacing(14)
        overview_layout.addWidget(self._panel_section_title("当前结论"))
        self.overview_conclusion_title = QLabel("未形成区域级扰动")
        self.overview_conclusion_title.setWordWrap(True)
        self.overview_conclusion_title.setStyleSheet(
            f"font-size: 18px; font-weight: 900; color: {P.TEXT}; background: transparent;"
        )
        self.overview_conclusion_detail = QLabel("暂无站点级关注事件")
        self.overview_conclusion_detail.setWordWrap(True)
        self.overview_conclusion_detail.setStyleSheet(
            f"font-size: 13px; color: {P.TEXT_SECONDARY}; background: transparent;"
        )
        overview_layout.addWidget(self.overview_conclusion_title)
        overview_layout.addWidget(self.overview_conclusion_detail)

        overview_layout.addWidget(self._panel_section_title("关键指标"))
        metrics_grid = QGridLayout()
        metrics_grid.setContentsMargins(0, 0, 0, 0)
        metrics_grid.setHorizontalSpacing(18)
        metrics_grid.setVerticalSpacing(8)
        self.overview_station_events_value = self._metric_value_label("0")
        self.overview_regional_events_value = self._metric_value_label("0")
        self.overview_risk_value = self._metric_value_label("—")
        self.overview_confidence_value = self._metric_value_label("—")
        for row, (label, value_widget) in enumerate(
            [
                ("站点事件", self.overview_station_events_value),
                ("区域事件", self.overview_regional_events_value),
                ("最高风险", self.overview_risk_value),
                ("平均可信度", self.overview_confidence_value),
            ]
        ):
            metrics_grid.addWidget(self._metric_name_label(label), row, 0)
            metrics_grid.addWidget(value_widget, row, 1, alignment=Qt.AlignmentFlag.AlignRight)
        overview_layout.addLayout(metrics_grid)

        overview_layout.addWidget(self._panel_section_title("数据条件"))
        self.data_grade = QLabel("未评估")
        self.data_grade.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        self.data_summary = QLabel("打开项目后自动评估数据条件，可通过更多入口处理下载、质检和本地管理。")
        self.data_summary.setWordWrap(True)
        self.data_summary.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        overview_layout.addWidget(self.data_grade)
        overview_layout.addWidget(self.data_summary)

        overview_layout.addWidget(self._panel_section_title("提示"))
        self.overview_hint = QLabel("当前数据可进行标准扰动分析；若涉及闪烁接收机标准 S4 / σφ，请使用高频数据。")
        self.overview_hint.setWordWrap(True)
        self.overview_hint.setStyleSheet(f"font-size: 13px; color: {P.TEXT_SECONDARY}; background: transparent;")
        overview_layout.addWidget(self.overview_hint)

        overview_actions_1 = QHBoxLayout()
        self.view_events_btn = QPushButton("查看事件")
        self.view_events_btn.clicked.connect(self._focus_primary_event)
        self.overview_report_btn = QPushButton("生成报告")
        self.overview_report_btn.setProperty("secondary", "true")
        self.overview_report_btn.clicked.connect(self._handle_report_button)
        overview_actions_1.addWidget(self.view_events_btn)
        overview_actions_1.addStretch()
        overview_layout.addLayout(overview_actions_1)

        self.manage_data_btn = QPushButton("数据管理")
        self.manage_data_btn.setProperty("secondary", "true")
        self.manage_data_btn.clicked.connect(self._open_data_dialog)
        self.quality_btn = QPushButton("质量检查")
        self.quality_btn.setProperty("secondary", "true")
        self.quality_btn.clicked.connect(self._open_preprocess_dialog)

        self.scan_btn = QPushButton("扫描数据")
        self.scan_btn.setProperty("secondary", "true")
        self.scan_btn.clicked.connect(self._scan_project_files)
        self.download_btn = QPushButton("下载")
        self.download_btn.setProperty("secondary", "true")
        self.download_btn.clicked.connect(self._open_download_dialog)
        overview_layout.addStretch()

        run_progress = QWidget()
        analysis_layout = QVBoxLayout(run_progress)
        analysis_layout.setContentsMargins(0, 0, 0, 0)
        analysis_layout.setSpacing(12)
        self.run_state_label = QLabel("运行中")
        self.run_state_label.setStyleSheet(f"font-size: 18px; font-weight: 900; color: {P.TEXT}; background: transparent;")
        self.plan_combo = QComboBox()
        self.plan_combo.addItems(["标准扰动分析（推荐）", "快速监测", "高级分析（暂用标准参数）"])
        self.analysis_status = QLabel("选择方案后可进行预检并启动分析，运行详情会汇总进度和子任务。")
        self.analysis_status.setWordWrap(True)
        self.analysis_status.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        self.analysis_progress = QProgressBar()
        self.analysis_progress.setRange(0, 100)
        self.analysis_progress.setValue(0)
        self.analysis_progress.setFormat("等待分析")
        self.analysis_progress.setTextVisible(True)
        self.analysis_progress.setStyleSheet(
            f"""
            QProgressBar {{
                background: {P.PANEL_MUTED};
                color: {P.TEXT_SECONDARY};
                border: none;
                border-radius: 4px;
                max-height: 10px;
                min-height: 10px;
                text-align: center;
            }}
            QProgressBar::chunk {{
                background: {P.BLUE};
                border-radius: 4px;
            }}
            """
        )
        self.current_step_label = QLabel("当前步骤：—")
        self.current_step_label.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        self.run_done_label = QLabel("已完成子任务：—")
        self.run_done_label.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        self.run_warning_label = QLabel("警告数量：—")
        self.run_warning_label.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        analysis_layout.addWidget(self.run_state_label)
        analysis_layout.addWidget(self.analysis_status)
        analysis_layout.addWidget(self.current_step_label)
        analysis_layout.addWidget(QLabel("总进度"))
        analysis_layout.addWidget(self.analysis_progress)
        analysis_layout.addWidget(self.run_done_label)
        analysis_layout.addWidget(self.run_warning_label)
        analysis_layout.addWidget(self.plan_combo)
        analysis_actions = QHBoxLayout()
        self.validate_btn = QPushButton("预检")
        self.validate_btn.setProperty("secondary", "true")
        self.validate_btn.clicked.connect(self._open_analysis_entry)
        self.start_native_btn = QPushButton("启动分析")
        self.start_native_btn.clicked.connect(self._open_analysis_entry)
        self.legacy_run_btn = QPushButton("查看运行")
        self.legacy_run_btn.setProperty("secondary", "true")
        self.legacy_run_btn.clicked.connect(self._open_task_management_dialog)
        analysis_actions.addWidget(self.validate_btn)
        analysis_actions.addWidget(self.start_native_btn)
        analysis_actions.addWidget(self.legacy_run_btn)
        analysis_layout.addLayout(analysis_actions)
        run_actions = QHBoxLayout()
        self.warning_btn = QPushButton("查看警告")
        self.warning_btn.setProperty("secondary", "true")
        self.warning_btn.clicked.connect(self._open_task_management_dialog)
        self.stop_task_btn = QPushButton("停止任务")
        self.stop_task_btn.setProperty("secondary", "true")
        self.stop_task_btn.setEnabled(False)
        self.stop_task_btn.setToolTip("当前服务未提供停止任务接口，本阶段不修改任务执行逻辑。")
        run_actions.addWidget(self.warning_btn)
        run_actions.addWidget(self.stop_task_btn)
        analysis_layout.addLayout(run_actions)
        analysis_layout.addStretch()

        event_inspector = QWidget()
        event_layout = QVBoxLayout(event_inspector)
        event_layout.setContentsMargins(0, 0, 0, 0)
        event_layout.setSpacing(12)
        event_layout.addWidget(self._panel_section_title("事件详情"))
        self.event_conclusion = QLabel("完成分析后，选择左侧事件可查看研判结论。")
        self.event_conclusion.setWordWrap(True)
        self.event_conclusion.setStyleSheet(
            f"color: {P.TEXT}; font-size: 15px; font-weight: 900; background: transparent;"
        )
        event_layout.addWidget(self._panel_section_title("发生了什么"))
        event_layout.addWidget(self.event_conclusion)
        event_layout.addWidget(self._panel_section_title("关键证据"))
        self.event_evidence = QTextEdit()
        self.event_evidence.setReadOnly(True)
        self.event_evidence.setMinimumHeight(150)
        self.event_evidence.setStyleSheet(_INSPECTOR_TEXT_BOX_STYLE)
        event_layout.addWidget(self.event_evidence)
        event_layout.addWidget(self._panel_section_title("操作"))
        event_actions = QHBoxLayout()
        self.open_event_detail_btn = QPushButton("查看证据")
        self.open_event_detail_btn.setProperty("secondary", "true")
        self.open_event_detail_btn.setEnabled(False)
        self.open_event_detail_btn.clicked.connect(self._open_evidence_drawer)
        self.event_report_btn = QPushButton("生成事件摘要")
        self.event_report_btn.setProperty("secondary", "true")
        self.event_report_btn.setEnabled(False)
        self.event_report_btn.clicked.connect(self._open_event_summary_preview)
        self.event_interpretation_btn = QPushButton("智能解读")
        self.event_interpretation_btn.setProperty("secondary", "true")
        self.event_interpretation_btn.setEnabled(False)
        self.event_interpretation_btn.setToolTip("基于确定性证据包生成受控解读，不参与事件判定。")
        self.event_interpretation_btn.clicked.connect(self._open_evidence_interpretation_dialog)
        event_actions.addWidget(self.open_event_detail_btn)
        event_actions.addWidget(self.event_report_btn)
        event_actions.addWidget(self.event_interpretation_btn)
        event_layout.addLayout(event_actions)
        event_layout.addStretch()

        layer_inspector = QWidget()
        layer_layout = QVBoxLayout(layer_inspector)
        layer_layout.setContentsMargins(0, 0, 0, 0)
        layer_layout.setSpacing(12)
        layer_layout.addWidget(self._panel_section_title("图层解释"))
        self.layer_name_label = QLabel("未选择专题图层")
        self.layer_name_label.setWordWrap(True)
        self.layer_name_label.setStyleSheet(
            f"font-size: 17px; font-weight: 900; color: {P.TEXT}; background: transparent;"
        )
        self.layer_meta_label = QLabel("表达对象：—")
        self.layer_meta_label.setWordWrap(True)
        self.layer_meta_label.setStyleSheet(f"font-size: 13px; color: {P.TEXT_SECONDARY}; background: transparent;")
        layer_layout.addWidget(self.layer_name_label)
        layer_layout.addWidget(self.layer_meta_label)
        layer_layout.addWidget(self._panel_section_title("数据与聚合"))
        self.layer_data_text = QTextEdit()
        self.layer_data_text.setReadOnly(True)
        self.layer_data_text.setMinimumHeight(118)
        self.layer_data_text.setStyleSheet(_INSPECTOR_TEXT_BOX_STYLE)
        layer_layout.addWidget(self.layer_data_text)
        layer_layout.addWidget(self._panel_section_title("数值摘要与图例"))
        self.layer_summary_text = QTextEdit()
        self.layer_summary_text.setReadOnly(True)
        self.layer_summary_text.setMinimumHeight(132)
        self.layer_summary_text.setStyleSheet(_INSPECTOR_TEXT_BOX_STYLE)
        layer_layout.addWidget(self.layer_summary_text)
        layer_layout.addWidget(self._panel_section_title("科学限制与解读"))
        self.layer_limit_text = QLabel("该图层用于辅助空间态势理解。")
        self.layer_limit_text.setWordWrap(True)
        self.layer_limit_text.setStyleSheet(
            f"font-size: 13px; color: {P.TEXT_SECONDARY}; line-height: 1.45; background: transparent;"
        )
        layer_layout.addWidget(self.layer_limit_text)
        layer_layout.addStretch()

        self.context_stack.addWidget(result_overview)
        self.context_stack.addWidget(event_inspector)
        self.context_stack.addWidget(run_progress)
        self.context_stack.addWidget(layer_inspector)
        self.result_overview_panel = result_overview
        self.event_inspector_panel = event_inspector
        self.run_progress_panel = run_progress
        self.layer_inspector_panel = layer_inspector

        self.result_panel = QWidget()
        result_layout = QVBoxLayout(self.result_panel)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(8)
        self.result_summary = QLabel("在底部“成果表”中选择结果，可查看趋势、质量标记，并打开完整成果详情。")
        self.result_summary.setWordWrap(True)
        self.result_summary.setStyleSheet(f"color: {P.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        self.result_chart = ResultSparklineWidget()
        self.result_detail = QTextEdit()
        self.result_detail.setReadOnly(True)
        self.result_detail.setMinimumHeight(125)
        self.result_detail.setStyleSheet(_INSPECTOR_TEXT_BOX_STYLE)
        result_actions = QHBoxLayout()
        self.export_result_btn = QPushButton("导出成果")
        self.export_result_btn.setProperty("secondary", "true")
        self.export_result_btn.setEnabled(False)
        self.export_result_btn.clicked.connect(self._export_selected_result)
        self.result_legacy_btn = QPushButton("成果详情")
        self.result_legacy_btn.setProperty("secondary", "true")
        self.result_legacy_btn.clicked.connect(self._open_result_center)
        result_actions.addWidget(self.export_result_btn)
        result_actions.addWidget(self.result_legacy_btn)
        result_layout.addWidget(self.result_summary)
        result_layout.addWidget(self.result_chart)
        result_layout.addWidget(self.result_detail)
        result_layout.addLayout(result_actions)

        self.status_card = QTextEdit()
        self.status_card.setReadOnly(True)
        self.status_card.setMinimumHeight(180)
        self.status_card.setStyleSheet(_INSPECTOR_TEXT_BOX_STYLE)
        self.workflow_hint = QLabel("上下文会随运行状态或左侧选中对象切换。")
        self.workflow_hint.setWordWrap(True)
        self.workflow_hint.setStyleSheet(f"color: {P.TEXT_MUTED}; font-size: 12px; background: transparent;")
        layout.addWidget(self.inspector_title)
        layout.addWidget(self.conclusion)
        layout.addWidget(self.context_stack, 1)
        layout.addWidget(self.workflow_hint)
        return panel

    def _build_bottom_panel(self) -> QWidget:
        panel = QFrame()
        panel.setMinimumHeight(_BOTTOM_DOCK_DEFAULT_HEIGHT)
        panel.setFixedHeight(_BOTTOM_DOCK_DEFAULT_HEIGHT)
        panel.setStyleSheet("background: #101827; border-top: 1px solid #273244;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self.bottom_title = QLabel("时间轴摘要")
        self.bottom_title.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {C.TEXT_PRIMARY};")
        self.bottom_text = QLabel("选中事件后，这里会显示事件时段、触发指标和下一步证据曲线提示。")
        self.bottom_text.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        self.close_bottom_btn = QPushButton("收起")
        self.close_bottom_btn.setProperty("secondary", "true")
        self.close_bottom_btn.setFixedSize(58, 30)
        self.close_bottom_btn.clicked.connect(self._close_bottom_drawer)
        header.addWidget(self.bottom_title)
        header.addWidget(self.bottom_text, 1)
        header.addWidget(self.close_bottom_btn)
        layout.addLayout(header)

        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.currentChanged.connect(self._on_bottom_tab_changed)

        evidence_page = QWidget()
        evidence_layout = QVBoxLayout(evidence_page)
        evidence_layout.setContentsMargins(6, 6, 6, 6)
        self.evidence_summary_label = QLabel("")
        self.evidence_summary_label.setWordWrap(False)
        self.evidence_summary_label.setFixedHeight(22)
        self.evidence_summary_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        evidence_layout.addWidget(self.evidence_summary_label)
        self.evidence_table = QTableWidget(0, 6)
        self.evidence_table.setMinimumHeight(112)
        self.evidence_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.evidence_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.evidence_table.setHorizontalHeaderLabels(["指标", "峰值", "阈值", "超阈倍数", "权重", "说明"])
        self.evidence_table.horizontalHeader().setStretchLastSection(True)
        apply_workspace_table_style(self.evidence_table)
        evidence_layout.addWidget(self.evidence_table, 1)

        self.impact_summary_label = QLabel("事件前后对比将在选中事件后显示。")
        self.impact_summary_label.setWordWrap(False)
        self.impact_summary_label.setFixedHeight(20)
        self.impact_summary_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        evidence_layout.addWidget(self.impact_summary_label)
        self.impact_table = QTableWidget(0, 1)
        self.impact_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.impact_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.impact_table.setMaximumHeight(132)
        self.impact_table.setMinimumHeight(108)
        self.impact_table.horizontalHeader().setStretchLastSection(True)
        apply_workspace_table_style(self.impact_table)
        evidence_layout.addWidget(self.impact_table)

        curve_page = QWidget()
        curve_layout = QVBoxLayout(curve_page)
        curve_layout.setContentsMargins(6, 6, 6, 6)
        curve_layout.setSpacing(6)
        self.event_curve_summary_label = QLabel("选中事件后显示触发指标曲线。")
        self.event_curve_summary_label.setWordWrap(False)
        self.event_curve_summary_label.setFixedHeight(22)
        self.event_curve_summary_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        self.event_curve_tabs = QTabWidget()
        self.event_curve_tabs.setMinimumHeight(235)
        self.event_curve_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.event_curve_tabs.setStyleSheet(
            """
            QTabWidget::pane { border: none; }
            QTabBar::tab {
                min-height: 24px;
                padding: 3px 10px;
                margin-right: 4px;
                font-size: 12px;
            }
            """
        )
        curve_layout.addWidget(self.event_curve_summary_label)
        curve_layout.addWidget(self.event_curve_tabs, 1)

        run_page = QWidget()
        run_layout = QVBoxLayout(run_page)
        run_layout.setContentsMargins(8, 8, 8, 8)
        self.run_info_text = QTextEdit()
        self.run_info_text.setReadOnly(True)
        self.run_info_text.setStyleSheet(_MUTED_TEXT_BOX_STYLE)
        run_layout.addWidget(self.run_info_text)

        self.bottom_tabs.addTab(evidence_page, "证据表")
        self.bottom_tabs.addTab(curve_page, "指标曲线")
        self.bottom_tabs.addTab(run_page, "运行信息")
        layout.addWidget(self.bottom_tabs)

        self._hidden_result_page = self._build_result_page()
        self._hidden_result_page.setParent(self)
        self._hidden_result_page.hide()
        self._hidden_result_chart_page = self._build_result_chart_page()
        self._hidden_result_chart_page.setParent(self)
        self._hidden_result_chart_page.hide()
        return panel

    def _build_result_page(self) -> QWidget:
        result_page = QWidget()
        result_layout = QVBoxLayout(result_page)
        result_layout.setContentsMargins(8, 8, 8, 8)
        self.result_focus_hint = QLabel("显示当前项目最新成果。")
        self.result_focus_hint.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        self.result_table = QTableWidget(0, 5)
        self.result_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.result_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.result_table.setHorizontalHeaderLabels(["指标", "测站", "系统", "处理链", "采样"])
        self.result_table.horizontalHeader().setStretchLastSection(True)
        apply_workspace_table_style(self.result_table)
        self.result_table.itemSelectionChanged.connect(self._on_result_selected)
        result_layout.addWidget(self.result_focus_hint)
        result_layout.addWidget(self.result_table)
        return result_page

    def _build_result_chart_page(self) -> QWidget:
        chart_page = QWidget()
        chart_layout = QVBoxLayout(chart_page)
        chart_layout.setContentsMargins(8, 8, 8, 8)
        self.result_bottom_chart = ResultSparklineWidget()
        self.result_bottom_chart.setMinimumHeight(170)
        chart_layout.addWidget(self.result_bottom_chart)
        return chart_page

    def set_project(self, project_id: str) -> None:
        response = self.bus.dispatch(channels.PROJECT_OPEN, {"projectId": project_id})
        if not response.success or not response.data:
            self.project = None
            return
        self.project = response.data
        self.workspace_context.set_project(project_id, str(self.project.get("name") or ""))
        self.refresh()

    def refresh(self) -> None:
        if not self.project:
            return
        project_id = str(self.project.get("id") or "")
        self._stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        self._files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": project_id})
        self._tasks = self._safe_list(channels.TASK_LIST, {"projectId": project_id})
        condition_response = self.bus.dispatch(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": project_id})
        self._condition = (
            condition_response.data
            if condition_response.success and isinstance(condition_response.data, dict)
            else None
        )
        latest_task = self._latest_task()
        latest_task_id = str((latest_task or {}).get("id") or "")
        self._latest_task_detail = self._load_task_detail(latest_task_id) if latest_task_id else None
        self._results = self._load_results(project_id, latest_task_id)
        self._regional_events = (
            self._safe_list(channels.REGIONAL_EVENT_LIST, {"projectId": project_id, "taskId": latest_task_id})
            if latest_task_id
            else []
        )
        self._station_events = (
            self._safe_list(channels.RISK_EVENT_LIST, {"projectId": project_id, "taskId": latest_task_id})
            if latest_task_id
            else []
        )
        self._refresh_spatial_layers()
        self._render()

    def _refresh_spatial_layers(self) -> None:
        previous = self._spatial_layers
        previous_active = self._active_layer_id
        layers = default_spatial_layer_states()

        for layer_id, layer in layers.items():
            old = previous.get(layer_id)
            if old:
                layer.visible = old.visible

        layers["station_distribution"].available = bool(self._stations)
        layers["station_distribution"].unavailable_reason = "" if self._stations else "当前任务暂无测站坐标。"
        layers["station_event_risk"].available = bool(self._station_events)
        layers["station_event_risk"].unavailable_reason = "" if self._station_events else "当前任务暂无站点事件。"
        layers["regional_event"].available = bool(self._regional_events)
        layers["regional_event"].unavailable_reason = "" if self._regional_events else "当前任务暂无区域扰动事件。"

        self._station_stat_values, aggregation = self._build_roti_station_stats()
        roti_layer = layers["roti_station_stat"]
        roti_layer.available = bool(self._station_stat_values)
        roti_layer.visible = previous.get("roti_station_stat", roti_layer).visible and roti_layer.available
        roti_layer.aggregation = aggregation or "P95"
        roti_layer.unit = "TECU/min"
        roti_layer.unavailable_reason = "" if roti_layer.available else "当前任务暂无 ROTI 结果。"
        self._station_stat_aggregation = roti_layer.aggregation
        self._station_stat_unit = roti_layer.unit

        obs_layer = layers["observation_support"]
        self._observation_support_layer = self._build_observation_support_layer()
        obs_layer.available = bool(self._observation_support_layer.get("values"))
        obs_layer.visible = previous.get("observation_support", obs_layer).visible and obs_layer.available
        obs_layer.aggregation = "站点级综合评分"
        obs_layer.unit = "0-1"
        obs_layer.legend = [("#D8C98D", "低支持"), ("#F4A261", "中支持"), ("#2BB673", "高支持")]
        obs_layer.unavailable_reason = "" if obs_layer.available else "当前任务缺少可用于计算观测支持度的站点或文件信息。"
        obs_layer.unavailable_reason = "" if obs_layer.available else "当前任务暂无可聚合的 OBS 文件或结果记录。"

        obs_layer.unavailable_reason = "" if obs_layer.available else "当前任务缺少可用于计算观测支持度的站点或文件信息。"

        dixsg_layer = layers["dixsg_grid"]
        self._dixsg_grid_layer = self._load_dixsg_grid_layer()
        dixsg_layer.available = bool(self._dixsg_grid_layer)
        dixsg_layer.visible = previous.get("dixsg_grid", dixsg_layer).visible and dixsg_layer.available
        dixsg_layer.aggregation = "全日最大值"
        dixsg_layer.unavailable_reason = "" if dixsg_layer.available else "当前任务未保存 DIXSG 网格结果。"

        ipp_layer = layers["ipp_points"]
        self._ipp_points_layer = self._load_ipp_points_layer()
        ipp_layer.available = bool(self._ipp_points_layer)
        ipp_layer.visible = previous.get("ipp_points", ipp_layer).visible and ipp_layer.available
        ipp_layer.unavailable_reason = "" if ipp_layer.available else "当前任务未保存 IPP 轨迹数据。"

        for base_id in ("station_distribution", "station_event_risk", "regional_event"):
            layers[base_id].visible = layers[base_id].visible and layers[base_id].available

        self._spatial_layers = layers
        if previous_active in layers and layers[previous_active].available:
            self._active_layer_id = previous_active
        else:
            self._active_layer_id = "station_distribution"
        active = self._spatial_layers.get(self._active_layer_id)
        self._layer_notice = self._layer_notice_for(active) if active else ""

    def _build_roti_station_stats(self) -> tuple[dict[str, float], str]:
        values: dict[str, float] = {}
        aggregation_used = ""
        for result in self._results:
            if str(result.get("metric") or "").upper() != "ROTI":
                continue
            station = str(result.get("station_id") or "").upper()
            if not station:
                continue
            stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
            chosen: float | None = None
            chosen_label = ""
            for key, label in (("p95", "P95"), ("max", "max"), ("mean", "mean")):
                try:
                    raw = stats.get(key)
                    if raw is not None:
                        chosen = float(raw)
                        chosen_label = label
                        break
                except (TypeError, ValueError):
                    continue
            if chosen is None:
                series_values = self._load_series_values(result)
                if series_values:
                    chosen = self._percentile(series_values, 0.95)
                    chosen_label = "P95"
            if chosen is not None and math.isfinite(chosen):
                values[station] = chosen
                if not aggregation_used:
                    aggregation_used = chosen_label or "P95"
        return values, aggregation_used

    def _build_roti_station_stats_for_scope(self) -> tuple[dict[str, float], str, dict]:
        if not self._selected_event:
            return self._station_stat_values, self._station_stat_aggregation or "P95", {
                "scope": "full_day",
                "label": "全日",
                "note": "",
            }
        event = self._selected_event
        allowed_stations = self._event_station_filter(event, self._selected_event_type)
        values: dict[str, float] = {}
        for result in self._results:
            if str(result.get("metric") or "").upper() != "ROTI":
                continue
            station = str(result.get("station_id") or "").upper()
            if not station or (allowed_stations and station not in allowed_stations):
                continue
            payload = self._load_result_series_payload(result)
            window_values, reason = self._series_values_for_event_window(payload, event)
            if reason or not window_values:
                continue
            chosen = self._percentile(window_values, 0.95)
            if math.isfinite(chosen):
                values[station] = chosen
        if values:
            return values, "事件窗口 P95", {
                "scope": "selected_event",
                "label": f"当前事件 {self._event_time_label(event)}",
                "note": "",
            }
        return self._station_stat_values, self._station_stat_aggregation or "P95", {
            "scope": "full_day",
            "label": "全日",
            "note": "当前结果时间索引无法可靠映射到事件时间，已降级为全日统计。",
        }

    def _load_result_series_payload(self, result: dict) -> dict:
        if not self.project:
            return {}
        response = self.bus.dispatch(
            channels.RESULT_GET_SERIES,
            {
                "projectId": str(self.project.get("id") or ""),
                "resultId": str(result.get("id") or ""),
            },
        )
        return response.data if response.success and isinstance(response.data, dict) else {}

    def _load_series_values(self, result: dict) -> list[float]:
        return self._flatten_numeric(self._load_result_series_payload(result).get("values"))

    def _build_observation_support_layer(self) -> dict:
        station_codes: list[str] = []
        station_aliases: dict[str, str] = {}
        for station in self._stations:
            code = str(station.get("station_code") or station.get("code") or station.get("id") or "").upper()
            if not code:
                continue
            station_codes.append(code)
            for key in (station.get("id"), station.get("station_id"), station.get("station_code"), station.get("code")):
                alias = str(key or "").upper()
                if alias:
                    station_aliases[alias] = code
        if not station_codes:
            return {}

        obs_counts = {code: 0 for code in station_codes}
        for item in self._files:
            if str(item.get("kind") or "").upper() != "OBS":
                continue
            code = self._station_code_from_row(item, station_aliases)
            if code in obs_counts:
                obs_counts[code] += 1

        result_counts = {code: 0 for code in station_codes}
        metric_sets: dict[str, set[str]] = {code: set() for code in station_codes}
        missing_values: dict[str, list[float]] = {code: [] for code in station_codes}
        for result in self._results:
            code = self._station_code_from_row(result, station_aliases)
            if code not in result_counts:
                continue
            result_counts[code] += 1
            metric = str(result.get("metric") or "").upper()
            if metric:
                metric_sets[code].add(metric)
            stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
            missing = self._safe_float(
                stats.get("missing_ratio")
                or stats.get("missing_rate")
                or stats.get("nan_ratio")
                or stats.get("gap_ratio")
            )
            if missing is not None:
                missing_values[code].append(max(0.0, min(1.0, missing)))

        total_obs = sum(obs_counts.values())
        total_results = sum(result_counts.values())
        if total_obs <= 0:
            return {}

        max_obs = max(obs_counts.values(), default=0)
        max_results = max(result_counts.values(), default=0)
        values: dict[str, float] = {}
        grades: dict[str, str] = {}
        details: dict[str, dict] = {}
        for code in station_codes:
            obs_score = min(obs_counts[code] / max(max_obs, 1), 1.0) if max_obs else 0.0
            result_score = min(result_counts[code] / max(max_results, 1), 1.0) if max_results else 0.0
            station_missing = missing_values.get(code) or []
            if station_missing:
                missing_ratio = sum(station_missing) / len(station_missing)
                low_missing_score = 1.0 - max(0.0, min(1.0, missing_ratio))
            else:
                missing_ratio = None
                low_missing_score = 0.5 if result_counts[code] > 0 else 0.0
            score = max(0.0, min(1.0, obs_score * 0.4 + result_score * 0.4 + low_missing_score * 0.2))
            grade = "high" if score >= 0.72 else "medium" if score >= 0.42 else "low"
            values[code] = score
            grades[code] = grade
            details[code] = {
                "station_code": code,
                "obs_count": obs_counts[code],
                "result_count": result_counts[code],
                "metric_count": len(metric_sets.get(code) or set()),
                "metrics": sorted(metric_sets.get(code) or set()),
                "missing_ratio": missing_ratio,
                "support_score": score,
                "support_grade": grade,
            }

        all_metrics = sorted({metric for metrics in metric_sets.values() for metric in metrics})
        return {
            "values": values,
            "grades": grades,
            "details": details,
            "summary": {
                "station_count": len(station_codes),
                "obs_total": total_obs,
                "result_total": total_results,
                "metric_count": len(all_metrics),
                "metrics": all_metrics,
            },
            "aggregation": "OBS 文件覆盖 × 0.4 + 结果覆盖 × 0.4 + 低缺失率 × 0.2",
        }

    @staticmethod
    def _station_code_from_row(row: dict, aliases: dict[str, str]) -> str:
        for key in ("station_id", "station_code", "station", "code", "id"):
            value = str(row.get(key) or "").upper()
            if value and value in aliases:
                return aliases[value]
            if value:
                return value
        return ""

    @staticmethod
    def _safe_float(value: object) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    def _event_station_filter(self, event: dict, event_type: str | None) -> set[str]:
        if event_type == "regional":
            return {str(item).upper() for item in event.get("station_ids", []) if str(item)}
        station = str(event.get("station_id") or "").upper()
        return {station} if station else set()

    def _series_values_for_event_window(self, payload: dict, event: dict) -> tuple[list[float], str]:
        if not isinstance(payload, dict):
            return [], "结果文件无法读取。"
        values = payload.get("values")
        time_axis = payload.get("time")
        if values is None or time_axis is None:
            return [], "结果文件缺少 time 或 values 字段。"
        try:
            value_array = np.asarray(values, dtype=float)
            time_array = np.asarray(time_axis, dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return [], "结果时间或数值无法解析。"
        if value_array.size == 0 or time_array.size == 0:
            return [], "结果时间序列为空。"
        mask, reason = self._event_time_mask(time_array, event)
        if reason:
            return [], reason
        if value_array.shape[0] == time_array.size:
            window = value_array[mask]
        elif value_array.reshape(-1).size == time_array.size:
            window = value_array.reshape(-1)[mask]
        else:
            return [], "结果时间轴与数值长度无法可靠对齐。"
        out = [float(item) for item in window.reshape(-1) if math.isfinite(float(item))]
        return out, "" if out else "事件窗口内没有有效数值。"

    def _event_time_mask(self, time_array: np.ndarray, event: dict) -> tuple[np.ndarray, str]:
        if time_array.size == 0:
            return np.zeros(0, dtype=bool), "结果时间轴为空。"
        start_epoch = self._safe_float(event.get("start_epoch"))
        end_epoch = self._safe_float(event.get("end_epoch"))
        finite_time = time_array[np.isfinite(time_array)]
        if finite_time.size == 0:
            return np.zeros_like(time_array, dtype=bool), "结果时间轴无有效值。"
        max_time = float(np.nanmax(finite_time))
        if start_epoch is not None and end_epoch is not None and max_time >= end_epoch:
            start_value, end_value = min(start_epoch, end_epoch), max(start_epoch, end_epoch)
        else:
            minute_range = self._event_minute_range(event)
            if minute_range is None:
                return np.zeros_like(time_array, dtype=bool), "事件缺少可解析的起止时间。"
            start_minute, end_minute = minute_range
            if max_time <= 24.5:
                start_value, end_value = start_minute / 60.0, end_minute / 60.0
            elif max_time <= 1500:
                start_value, end_value = start_minute, end_minute
            else:
                scale = max_time / 1439.0
                start_value, end_value = start_minute * scale, end_minute * scale
        mask = (time_array >= start_value) & (time_array <= end_value)
        if not bool(np.any(mask)):
            return mask, "事件时间范围未命中结果时间轴。"
        return mask, ""

    def _event_minute_range(self, event: dict) -> tuple[float, float] | None:
        start = self._parse_event_datetime(event.get("start_at"))
        end = self._parse_event_datetime(event.get("end_at"))
        if not start or not end:
            return None
        start_minute = start.hour * 60 + start.minute + start.second / 60.0
        end_minute = end.hour * 60 + end.minute + end.second / 60.0
        if end_minute < start_minute:
            end_minute += 24 * 60
        return start_minute, end_minute

    @staticmethod
    def _parse_event_datetime(value: object) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None

    def _event_time_label(self, event: dict) -> str:
        return f"{self._short_time(event.get('start_at'))}—{self._short_time(event.get('end_at'))}"

    def _has_observation_support(self) -> bool:
        obs_count = sum(1 for item in self._files if str(item.get("kind") or "").upper() == "OBS")
        return obs_count > 0 or bool(self._results)

    def _load_dixsg_grid_layer(self) -> dict:
        candidates: list[dict] = []
        seen_paths: set[str] = set()
        for result in self._results:
            if str(result.get("metric") or "").upper() != "DIXSG":
                continue
            data_path = str(result.get("data_path") or "")
            path = self._resolve_result_path(data_path)
            path_key = str(path.resolve()) if path and path.exists() else data_path
            if not path_key or path_key in seen_paths:
                continue
            seen_paths.add(path_key)
            if path and path.suffix.lower() == ".npz" and path.exists():
                try:
                    with zipfile.ZipFile(path) as archive:
                        keys = {Path(name).stem for name in archive.namelist() if name.endswith(".npy")}
                    if not {"grid", "lat_range", "lon_range"}.issubset(keys):
                        continue
                except Exception:
                    continue
            candidates.append(result)

        selected_payload: dict | None = None
        readable_count = 0
        for result in candidates:
            response = self.bus.dispatch(
                channels.RESULT_GET_GRID,
                {
                    "projectId": str(self.project.get("id") or "") if self.project else "",
                    "resultId": str(result.get("id") or ""),
                },
            )
            if not response.success or not isinstance(response.data, dict):
                continue
            data = response.data
            try:
                grid = np.asarray(data.get("grid", []), dtype=float)
                lat_range = [float(item) for item in np.asarray(data.get("lat_range", []), dtype=float).reshape(-1)[:2]]
                lon_range = [float(item) for item in np.asarray(data.get("lon_range", []), dtype=float).reshape(-1)[:2]]
            except (TypeError, ValueError):
                continue
            if grid.ndim not in {2, 3} or grid.size == 0 or len(lat_range) < 2 or len(lon_range) < 2:
                continue
            readable_count += 1
            if selected_payload is None:
                with np.errstate(all="ignore"):
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", category=RuntimeWarning)
                        aggregated = np.nanmax(grid, axis=0) if grid.ndim == 3 else grid
                if aggregated.ndim != 2:
                    continue
                selected_payload = {
                    "grid": aggregated.tolist(),
                    "lat_range": lat_range,
                    "lon_range": lon_range,
                    "aggregation": "全日最大值",
                    "source_result_id": str(result.get("id") or ""),
                    "source_path": str(result.get("data_path") or ""),
                    "source_count": len(candidates),
                    "readable_count": readable_count,
                    "original_shape": list(grid.shape),
                    "time_grid": grid.tolist() if grid.ndim == 3 else [],
                }

        if selected_payload is not None:
            selected_payload["readable_count"] = max(readable_count, int(selected_payload.get("readable_count") or 0))
        return selected_payload or {}

    def _load_ipp_points_layer(self, max_points: int = 4000) -> dict:
        metric_priority = {"ROTI": 0, "S4C": 1, "IAATR": 2, "AATR": 3}
        candidates: list[dict] = []
        seen_paths: set[str] = set()
        for result in sorted(
            self._results,
            key=lambda row: (metric_priority.get(str(row.get("metric") or "").upper(), 99), str(row.get("station_id") or "")),
        ):
            metric = str(result.get("metric") or "").upper()
            if metric not in metric_priority:
                continue
            data_path = str(result.get("data_path") or "")
            path = self._resolve_result_path(data_path)
            path_key = str(path.resolve()) if path and path.exists() else data_path
            if not path_key or path_key in seen_paths:
                continue
            seen_paths.add(path_key)
            if not path or path.suffix.lower() != ".npz" or not path.exists():
                continue
            try:
                with zipfile.ZipFile(path) as archive:
                    keys = {Path(name).stem for name in archive.namelist() if name.endswith(".npy")}
                if not {"ipp_b", "ipp_l"}.issubset(keys):
                    continue
            except Exception:
                continue
            candidates.append(result)

        for result in candidates:
            response = self.bus.dispatch(
                channels.RESULT_GET_SERIES,
                {
                    "projectId": str(self.project.get("id") or "") if self.project else "",
                    "resultId": str(result.get("id") or ""),
                },
            )
            if not response.success or not isinstance(response.data, dict):
                continue
            try:
                ipp_b = np.asarray(response.data.get("ipp_b", []), dtype=float)
                ipp_l = np.asarray(response.data.get("ipp_l", []), dtype=float)
            except (TypeError, ValueError):
                continue
            if ipp_b.shape != ipp_l.shape or ipp_b.size == 0:
                continue
            lat = ipp_b.reshape(-1)
            lon = ipp_l.reshape(-1)
            mask = np.isfinite(lat) & np.isfinite(lon)
            lat = lat[mask]
            lon = lon[mask]
            if lat.size == 0:
                continue
            original_count = int(lat.size)
            if original_count > max_points:
                indices = np.linspace(0, original_count - 1, max_points, dtype=int)
                lat = lat[indices]
                lon = lon[indices]
            points = [[float(a), float(o)] for a, o in zip(lat, lon, strict=False)]
            return {
                "points": points,
                "source_metric": str(result.get("metric") or ""),
                "source_station": str(result.get("station_id") or ""),
                "source_result_id": str(result.get("id") or ""),
                "source_path": str(result.get("data_path") or ""),
                "source_count": len(candidates),
                "original_count": original_count,
                "display_count": len(points),
                "sampled": original_count > len(points),
                "max_points": max_points,
            }
        return {}

    def _dixsg_grid_for_scope(self) -> tuple[dict, dict]:
        if not self._selected_event:
            return self._dixsg_grid_layer, {"scope": "full_day", "label": "全日", "note": "聚合方式：全日最大值。"}
        time_grid = self._dixsg_grid_layer.get("time_grid") if isinstance(self._dixsg_grid_layer, dict) else None
        if not time_grid:
            return self._dixsg_grid_layer, {
                "scope": "full_day",
                "label": "全日最大值",
                "note": "当前 DIXSG 结果未保留可切片的时间层，已降级为全日最大值。",
            }
        hours = self._event_hour_indices(self._selected_event, len(time_grid))
        if not hours:
            return self._dixsg_grid_layer, {
                "scope": "full_day",
                "label": "全日最大值",
                "note": "无法将事件时间映射到 DIXSG 小时层，已降级为全日最大值。",
            }
        try:
            grid = np.asarray(time_grid, dtype=float)
            with np.errstate(all="ignore"):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", category=RuntimeWarning)
                    aggregated = np.nanmax(grid[hours], axis=0)
        except (TypeError, ValueError, IndexError):
            return self._dixsg_grid_layer, {
                "scope": "full_day",
                "label": "全日最大值",
                "note": "DIXSG 时间层读取失败，已降级为全日最大值。",
            }
        payload = dict(self._dixsg_grid_layer)
        payload["grid"] = aggregated.tolist()
        payload["aggregation"] = "事件覆盖小时最大值"
        payload["selected_hours"] = hours
        return payload, {
            "scope": "selected_event",
            "label": f"当前事件 {self._event_time_label(self._selected_event)}",
            "note": f"DIXSG 时间分辨率为小时级，当前事件窗口已按覆盖小时近似聚合：{', '.join(str(h) for h in hours)} 时。",
        }

    def _event_hour_indices(self, event: dict, layer_count: int) -> list[int]:
        minute_range = self._event_minute_range(event)
        if minute_range is None or layer_count <= 0:
            return []
        start_minute, end_minute = minute_range
        start_hour = int(max(0, math.floor(start_minute / 60)))
        end_hour = int(max(start_hour, math.floor(max(end_minute - 1e-6, start_minute) / 60)))
        return [hour for hour in range(start_hour, end_hour + 1) if 0 <= hour < layer_count]

    def _ipp_points_for_scope(self, max_points: int = 4000) -> tuple[dict, dict]:
        if not self._selected_event:
            return self._ipp_points_layer, {"scope": "full_day", "label": "全日", "note": "当前显示全日抽样 IPP 覆盖点。"}
        event = self._selected_event
        preferred_stations = self._event_station_filter(event, self._selected_event_type)
        metric_priority = {"ROTI": 0, "S4C": 1, "IAATR": 2, "AATR": 3}
        candidates: list[dict] = []
        seen_paths: set[str] = set()
        for result in sorted(
            self._results,
            key=lambda row: (
                0 if str(row.get("station_id") or "").upper() in preferred_stations else 1,
                metric_priority.get(str(row.get("metric") or "").upper(), 99),
                str(row.get("station_id") or ""),
            ),
        ):
            metric = str(result.get("metric") or "").upper()
            if metric not in metric_priority:
                continue
            data_path = str(result.get("data_path") or "")
            path = self._resolve_result_path(data_path)
            path_key = str(path.resolve()) if path and path.exists() else data_path
            if not path_key or path_key in seen_paths:
                continue
            seen_paths.add(path_key)
            if not path or path.suffix.lower() != ".npz" or not path.exists():
                continue
            candidates.append(result)
        for result in candidates:
            payload = self._load_result_series_payload(result)
            try:
                ipp_b = np.asarray(payload.get("ipp_b", []), dtype=float)
                ipp_l = np.asarray(payload.get("ipp_l", []), dtype=float)
                time_array = np.asarray(payload.get("time", []), dtype=float).reshape(-1)
            except (TypeError, ValueError):
                continue
            if ipp_b.shape != ipp_l.shape or ipp_b.size == 0 or time_array.size == 0:
                continue
            mask, reason = self._event_time_mask(time_array, event)
            if reason or not bool(np.any(mask)):
                continue
            if ipp_b.shape[0] != time_array.size:
                continue
            lat = ipp_b[mask].reshape(-1)
            lon = ipp_l[mask].reshape(-1)
            valid = np.isfinite(lat) & np.isfinite(lon)
            lat = lat[valid]
            lon = lon[valid]
            if lat.size == 0:
                continue
            original_count = int(lat.size)
            if original_count > max_points:
                indices = np.linspace(0, original_count - 1, max_points, dtype=int)
                lat = lat[indices]
                lon = lon[indices]
            points = [[float(a), float(o)] for a, o in zip(lat, lon, strict=False)]
            return {
                "points": points,
                "source_metric": str(result.get("metric") or ""),
                "source_station": str(result.get("station_id") or ""),
                "source_result_id": str(result.get("id") or ""),
                "source_path": str(result.get("data_path") or ""),
                "source_count": len(candidates),
                "original_count": original_count,
                "display_count": len(points),
                "sampled": original_count > len(points),
                "max_points": max_points,
            }, {
                "scope": "selected_event",
                "label": f"当前事件 {self._event_time_label(event)}",
                "note": "当前显示事件窗口内已保存的 IPP 覆盖点。" + (" 已抽样显示。" if original_count > len(points) else ""),
            }
        return self._ipp_points_layer, {
            "scope": "full_day",
            "label": "全日",
            "note": "当前结果无法可靠筛选事件窗口 IPP，已显示全日抽样覆盖点。",
        }

    def _has_npz_result_keys(self, metric: str, required_keys: set[str]) -> bool:
        metric = metric.upper()
        for result in self._results:
            if metric and str(result.get("metric") or "").upper() != metric:
                continue
            path = self._resolve_result_path(str(result.get("data_path") or ""))
            if not path or path.suffix.lower() != ".npz" or not path.exists():
                continue
            try:
                with zipfile.ZipFile(path) as archive:
                    keys = {Path(name).stem for name in archive.namelist() if name.endswith(".npy")}
            except Exception:
                continue
            if required_keys.issubset(keys):
                return True
        return False

    @staticmethod
    def _resolve_result_path(data_path: str) -> Path | None:
        if not data_path:
            return None
        path = Path(data_path)
        candidates = [path]
        if not path.is_absolute():
            candidates.extend([Path.cwd() / path, Path("workspace") / path])
        parts = path.parts
        workspace_index = next((index for index, part in enumerate(parts) if part.lower() == "workspace"), None)
        if workspace_index is not None:
            candidates.append(Path.cwd().joinpath(*parts[workspace_index:]))
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return path

    @staticmethod
    def _percentile(values: list[float], ratio: float) -> float:
        ordered = sorted(value for value in values if math.isfinite(value))
        if not ordered:
            return float("nan")
        index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * ratio))))
        return ordered[index]

    def _layer_notice_for(self, layer: SpatialLayerState | None) -> str:
        if not layer:
            return ""
        if not layer.available:
            return layer.unavailable_reason
        if layer.layer_id == "observation_support":
            summary = self._observation_support_layer.get("summary") if isinstance(self._observation_support_layer, dict) else {}
            station_count = int((summary or {}).get("station_count") or 0)
            obs_total = int((summary or {}).get("obs_total") or 0)
            result_total = int((summary or {}).get("result_total") or 0)
            return (
                "当前图层：观测支持度｜表达对象：站点级数据支持。"
                f"数据来源：{station_count} 个站点、{obs_total} 个 OBS 文件、{result_total} 条结果记录及缺失率摘要。"
                "该图层用于辅助判断结论支撑情况，不代表电离层扰动强度，也不代表空间连续观测覆盖。"
            )
        if layer.layer_id == "roti_station_stat":
            return (
                f"当前图层：ROTI 测站统计｜聚合方式：{layer.aggregation or 'P95'}｜时间范围：全日。"
                "该图层显示各测站 ROTI 统计值，不代表连续空间电离层场。"
            )
        if layer.layer_id == "observation_support":
            return "当前图层：观测支持度。本阶段仅建立可用状态，下一阶段显示站点级 OBS 文件数、有效结果数与缺失率摘要。"
        if layer.layer_id == "dixsg_grid":
            count = int(self._dixsg_grid_layer.get("source_count") or 0)
            suffix = f"检测到 {count} 份 DIXSG 网格结果，当前显示第一份可读网格；未重复叠加。" if count > 1 else ""
            return (
                "当前图层：DIXSG 网格｜聚合方式：全日最大值。"
                "该图层仅显示当前任务已保存的 DIXSG 网格聚合结果，不代表由测站插值得到的连续电离层场。"
                f"{suffix}"
            )
        if layer.layer_id == "ipp_points":
            metric = str(self._ipp_points_layer.get("source_metric") or "结果")
            station = str(self._ipp_points_layer.get("source_station") or "")
            original = int(self._ipp_points_layer.get("original_count") or 0)
            display = int(self._ipp_points_layer.get("display_count") or 0)
            sampled = bool(self._ipp_points_layer.get("sampled"))
            sample_text = f"已从 {original} 个有效 IPP 点中抽样显示 {display} 个点。" if sampled else f"当前显示 {display} 个有效 IPP 点。"
            return (
                f"当前图层：IPP 覆盖点｜来源：{metric}{' · ' + station if station else ''}。"
                f"{sample_text}"
                "该图层显示当前任务已保存的电离层穿刺点位置，点位表示 GNSS 信号路径在薄壳模型下的观测覆盖，不代表连续电离层扰动场。"
            )
        return ""

    def _apply_active_layer_to_map(self) -> None:
        visible_layers = {
            layer_id
            for layer_id, layer in self._spatial_layers.items()
            if layer.visible and layer.available
        }
        active = self._spatial_layers.get(self._active_layer_id)
        station_stats = {}
        if self._active_layer_id == "roti_station_stat":
            station_stats, aggregation, time_info = self._build_roti_station_stats_for_scope()
            self._active_station_stat_values = station_stats
            self._active_layer_time_info = time_info
            if active:
                active.aggregation = aggregation
        else:
            self._active_station_stat_values = {}
        observation_support = self._observation_support_layer if self._active_layer_id == "observation_support" else {}
        dixsg_grid = {}
        if self._active_layer_id == "dixsg_grid":
            dixsg_grid, self._active_layer_time_info = self._dixsg_grid_for_scope()
            self._active_dixsg_grid_layer = dixsg_grid
        else:
            self._active_dixsg_grid_layer = {}
        ipp_points = {}
        if self._active_layer_id == "ipp_points":
            ipp_points, self._active_layer_time_info = self._ipp_points_for_scope()
            self._active_ipp_points_layer = ipp_points
        else:
            self._active_ipp_points_layer = {}
        if self._active_layer_id == "observation_support":
            self._active_layer_time_info = {
                "scope": "full_day",
                "label": "全日",
                "note": "观测支持度当前按任务全日数据计算，暂不随事件窗口变化。",
            }
        elif self._active_layer_id not in _THEMATIC_LAYER_IDS:
            self._active_layer_time_info = {"scope": "full_day", "label": "全日", "note": ""}
        self.map_canvas.set_layer_state(
            active_layer_id=self._active_layer_id,
            visible_layers=visible_layers,
            station_stat_values=station_stats,
            station_stat_label=(active.name if active else ""),
            station_stat_aggregation=(active.aggregation if active else ""),
            station_stat_unit=(active.unit if active else ""),
            observation_support_data=observation_support,
            dixsg_grid_data=dixsg_grid,
            ipp_points_data=ipp_points,
            notice=self._layer_notice,
        )

    def _render(self) -> None:
        if not self.project:
            return
        name = str(self.project.get("name") or "未命名项目")
        latest_task = self._latest_task() or {}
        status = str(latest_task.get("status") or ("READY" if self._files else "EMPTY"))
        self.project_title.setText(name)
        self.project_meta.setText(
            f"{self._status_label(status)} · {len(self._stations)} 个站点 · {len(self._files)} 个数据文件"
        )
        self.map_canvas.set_data(
            stations=self._stations,
            regional_events=self._regional_events,
            station_events=self._station_events,
            summary=f"站点 {len(self._stations)} · 站点事件 {len(self._station_events)} · 区域事件 {len(self._regional_events)}",
        )
        self._render_layer_list()
        self._apply_active_layer_to_map()
        self.conclusion.setText(self._conclusion_text(status))
        self.status_card.setPlainText(
            "\n".join(
                [
                    f"项目：{name}",
                    f"数据文件：{len(self._files)}",
                    f"测站：{len(self._stations)}",
                    f"分析运行记录：{len(self._tasks)}",
                    f"成果结果：{len(self._results)}",
                    f"站点风险事件：{len(self._station_events)}",
                    f"区域扰动事件：{len(self._regional_events)}",
                ]
            )
        )
        self._render_event_list()
        self._render_data_list(status)
        self._render_data_panel()
        self._render_overview_panel(status)
        self._render_analysis_panel(status)
        self._render_result_table()
        self._render_run_info()
        self._update_command_bar_actions(status)
        self._show_default_context(status)

    def _show_default_context(self, status: str | None = None) -> None:
        latest_task = self._latest_task() or {}
        effective_status = status or str(latest_task.get("status") or "")
        if effective_status == "RUNNING":
            self.inspector_title.setText("运行进度")
            self.context_stack.setCurrentWidget(self.run_progress_panel)
            return
        if self._selected_event and not self._prefer_layer_context:
            self._show_event_context()
            return
        self.inspector_title.setText("结果概览")
        active_layer = self._spatial_layers.get(self._active_layer_id)
        if (
            active_layer
            and active_layer.layer_id in _THEMATIC_LAYER_IDS
            and active_layer.available
            and active_layer.visible
            and self._prefer_layer_context
        ):
            self._show_layer_context(active_layer)
            return
        self.context_stack.setCurrentWidget(self.result_overview_panel)

    def _show_event_context(self) -> None:
        self.inspector_title.setText("事件检查器")
        self.context_stack.setCurrentWidget(self.event_inspector_panel)

    def _show_layer_context(self, layer: SpatialLayerState | None = None) -> None:
        target = layer or self._spatial_layers.get(self._active_layer_id)
        if not target or target.layer_id not in _THEMATIC_LAYER_IDS:
            self.context_stack.setCurrentWidget(self.result_overview_panel)
            return
        self._render_layer_inspector(target)
        self.inspector_title.setText("图层解释器")
        self.context_stack.setCurrentWidget(self.layer_inspector_panel)

    def _render_layer_inspector(self, layer: SpatialLayerState) -> None:
        profile = self._layer_inspector_profile(layer)
        self.layer_name_label.setText(str(profile.get("title") or layer.name))
        self.layer_meta_label.setText(str(profile.get("object") or "表达对象：—"))
        self.layer_data_text.setPlainText(
            "\n".join(
                [
                    f"时间范围：{profile.get('time_label') or self._active_layer_time_info.get('label') or '全日'}",
                    f"数据来源：{profile.get('source') or '当前任务结果'}",
                    f"聚合方式：{profile.get('aggregation') or layer.aggregation or '—'}",
                    f"单位：{profile.get('unit') or layer.unit or '与结果文件一致'}",
                    f"可用状态：{'可用' if layer.available else '不可用'}",
                    f"说明：{profile.get('time_note') or self._active_layer_time_info.get('note') or '未发生时间范围降级。'}",
                ]
            )
        )
        legend = profile.get("legend") or layer.legend
        legend_text = " / ".join(text for _, text in legend) if legend else "—"
        summary_lines = list(profile.get("summary_lines") or [])
        summary_lines.append(f"图例：{legend_text}")
        self.layer_summary_text.setPlainText("\n".join(summary_lines))
        self.layer_limit_text.setText(str(profile.get("limit") or "该图层用于辅助空间态势理解。"))

    def _layer_inspector_profile(self, layer: SpatialLayerState) -> dict:
        if layer.layer_id == "roti_station_stat":
            source_values = self._active_station_stat_values or self._station_stat_values
            values = [value for value in source_values.values() if math.isfinite(value)]
            summary = self._numeric_summary_lines(values, "测站数")
            return {
                "title": "ROTI 测站统计",
                "object": "表达对象：测站级 TEC 变化率扰动统计",
                "source": "当前任务 ROTI 结果",
                "aggregation": str(layer.aggregation or self._station_stat_aggregation or "P95"),
                "unit": layer.unit or self._station_stat_unit or "与结果文件一致",
                "legend": layer.legend,
                "summary_lines": summary,
                "time_label": self._active_layer_time_info.get("label"),
                "time_note": self._active_layer_time_info.get("note"),
                "limit": "该图层按测站显示 ROTI 统计值，用于比较不同测站的扰动强度，不代表连续空间电离层场。",
            }
        if layer.layer_id == "dixsg_grid":
            active_grid = self._active_dixsg_grid_layer or self._dixsg_grid_layer
            grid = active_grid.get("grid") if isinstance(active_grid, dict) else []
            rows = len(grid) if isinstance(grid, list) else 0
            cols = max((len(row) for row in grid if isinstance(row, list)), default=0)
            values = []
            for row in grid if isinstance(grid, list) else []:
                if not isinstance(row, list):
                    continue
                for raw in row:
                    number = self._safe_float(raw)
                    if number is not None and number > 0:
                        values.append(number)
            source_count = int(active_grid.get("source_count") or 0)
            readable_count = int(active_grid.get("readable_count") or 0)
            summary = [
                f"网格尺寸：{rows} × {cols}",
                f"有效格元：{len(values)}",
                f"最大值：{self._number(max(values)) if values else '—'}",
                f"多份 grid：{'是' if source_count > 1 else '否'}（可读 {readable_count or source_count} 份）",
            ]
            return {
                "title": "DIXSG 网格",
                "object": "表达对象：空间扰动网格",
                "source": "当前任务已保存 DIXSG grid",
                "aggregation": str(active_grid.get("aggregation") or "全日最大值"),
                "unit": layer.unit or "index",
                "legend": layer.legend,
                "summary_lines": summary,
                "time_label": self._active_layer_time_info.get("label"),
                "time_note": self._active_layer_time_info.get("note"),
                "limit": "该图层显示已有 DIXSG 网格聚合结果，不代表由测站插值得到的连续电离层场，也不表示精确扰动边界。",
            }
        if layer.layer_id == "ipp_points":
            active_points = self._active_ipp_points_layer or self._ipp_points_layer
            original = int(active_points.get("original_count") or 0)
            display = int(active_points.get("display_count") or 0)
            sampled = bool(active_points.get("sampled"))
            metric = str(active_points.get("source_metric") or "结果")
            station = str(active_points.get("source_station") or "")
            return {
                "title": "IPP 覆盖点",
                "object": "表达对象：电离层穿刺点",
                "source": f"{metric}{' · ' + station if station else ''}",
                "aggregation": "已有 IPP 点均匀抽样显示" if sampled else "已有 IPP 点",
                "unit": "经纬度位置",
                "legend": layer.legend,
                "summary_lines": [
                    f"原始点数：{original}",
                    f"显示点数：{display}",
                    f"是否抽样：{'是' if sampled else '否'}",
                ],
                "time_label": self._active_layer_time_info.get("label"),
                "time_note": self._active_layer_time_info.get("note"),
                "limit": "IPP 点表示 GNSS 信号路径在薄壳模型下的观测覆盖位置，不代表扰动强度，也不代表连续空间覆盖。",
            }
        if layer.layer_id == "observation_support":
            details = self._observation_support_layer.get("details") if isinstance(self._observation_support_layer, dict) else {}
            grade_counts = {"high": 0, "medium": 0, "low": 0}
            for item in details.values() if isinstance(details, dict) else []:
                grade = str((item or {}).get("support_grade") or "low")
                grade_counts[grade] = grade_counts.get(grade, 0) + 1
            summary = self._observation_support_layer.get("summary") if isinstance(self._observation_support_layer, dict) else {}
            return {
                "title": "观测支持度",
                "object": "表达对象：站点级数据支持情况",
                "source": "OBS 文件、结果数量、缺失率摘要",
                "aggregation": self._observation_support_layer.get("aggregation") or "站点级综合评分",
                "unit": "0-1 综合评分",
                "legend": layer.legend,
                "summary_lines": [
                    f"高支持站点：{grade_counts.get('high', 0)}",
                    f"中支持站点：{grade_counts.get('medium', 0)}",
                    f"低支持站点：{grade_counts.get('low', 0)}",
                    f"OBS 文件：{int((summary or {}).get('obs_total') or 0)}",
                    f"结果记录：{int((summary or {}).get('result_total') or 0)}",
                ],
                "time_label": "全日",
                "time_note": "观测支持度当前按任务全日数据计算，暂不随事件窗口变化。",
                "limit": "该图层用于辅助判断当前结论的数据支撑情况，不代表电离层扰动强度，也不代表空间连续观测覆盖。",
            }
        return {
            "title": layer.name,
            "object": f"表达对象：{layer.layer_type}",
            "source": "当前任务数据",
            "aggregation": layer.aggregation,
            "unit": layer.unit,
            "legend": layer.legend,
            "summary_lines": ["暂无更多摘要。"],
            "limit": "该图层用于辅助空间态势理解。",
        }

    def _numeric_summary_lines(self, values: list[float], count_label: str) -> list[str]:
        if not values:
            return [f"{count_label}：0", "最小值：—", "最大值：—", "平均值：—"]
        return [
            f"{count_label}：{len(values)}",
            f"最小值：{self._number(min(values))}",
            f"最大值：{self._number(max(values))}",
            f"平均值：{self._number(sum(values) / len(values))}",
        ]

    def _render_overview_panel(self, status: str) -> None:
        highest_risk = self._highest_risk_label()
        avg_confidence = self._average_event_confidence()
        regional_count = len(self._regional_events)
        station_count = len(self._station_events)
        self.overview_conclusion_title.setText(
            f"形成 {regional_count} 个区域级扰动" if regional_count else "未形成区域级扰动"
        )
        self.overview_conclusion_detail.setText(
            f"发现 {station_count} 个站点级关注事件" if station_count else "暂无站点级关注事件"
        )
        self.overview_station_events_value.setText(str(station_count))
        self.overview_regional_events_value.setText(str(regional_count))
        self.overview_risk_value.setText(highest_risk)
        self.overview_confidence_value.setText(avg_confidence)

        condition = self._condition or {}
        obs_count = sum(1 for file_row in self._files if str(file_row.get("kind") or "").upper() == "OBS")
        data_line = f"{len(self._stations)} 个站点 · {obs_count or len(self._files)} 个 {'OBS 文件' if obs_count else '数据文件'}"
        self.data_grade.setText(data_line)
        self.data_summary.setText("")
        can_run = bool(condition.get("can_run"))
        if can_run:
            self.overview_hint.setText("当前数据可进行标准扰动分析；若涉及闪烁接收机标准 S4 / σφ，请使用高频数据。")
        else:
            self.overview_hint.setText(str(condition.get("summary") or "当前项目尚未形成可分析的数据条件，请先检查数据。"))
        has_events = bool(self._regional_events or self._station_events)
        self.view_events_btn.setEnabled(has_events)
        self.view_events_btn.setText("查看事件" if has_events else "暂无事件")

        if status == "RUNNING":
            self.workflow_hint.setText("任务正在运行，工作区会自动刷新进度。")
        elif status in _SUCCESS_STATUSES:
            self.workflow_hint.setText("任务已完成。可选择左侧事件查看证据，或生成报告。")
        else:
            self.workflow_hint.setText("可先检查数据条件，再重新分析或打开更多入口。")

    def _highest_risk_label(self) -> str:
        order = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}
        best = "NORMAL"
        for event in self._regional_events:
            level = str(event.get("risk_level") or "NORMAL")
            if order.get(level, 0) > order.get(best, 0):
                best = level
        for event in self._station_events:
            assessment = event.get("assessment") or {}
            level = str(assessment.get("risk_level") or "NORMAL")
            if order.get(level, 0) > order.get(best, 0):
                best = level
        return self._risk_label(best) if (self._regional_events or self._station_events) else "—"

    def _average_event_confidence(self) -> str:
        values: list[float] = []
        for event in self._regional_events:
            try:
                values.append(float(event.get("confidence_score")))
            except (TypeError, ValueError):
                pass
        for event in self._station_events:
            assessment = event.get("assessment") or {}
            try:
                values.append(float(assessment.get("confidence_score")))
            except (TypeError, ValueError):
                pass
        return self._percent(sum(values) / len(values)) if values else "—"

    def _focus_primary_event(self) -> None:
        if not (self._regional_events or self._station_events):
            self.view_events_btn.setEnabled(False)
            self.view_events_btn.setText("暂无事件")
            return
        self.left_tabs.setCurrentWidget(self.event_list)
        best_row = -1
        best_score = -1
        for row in range(self.event_list.count()):
            item = self.event_list.item(row)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(data, dict):
                continue
            score = self._event_priority(data)
            if score > best_score:
                best_score = score
                best_row = row
        if best_row >= 0:
            self.event_list.setCurrentRow(best_row)
            self.event_list.scrollToItem(self.event_list.item(best_row))

    def _on_map_object_selected(self, kind: str, payload: dict) -> None:
        if kind == "regional":
            if self._select_event_item("regional", str(payload.get("id") or "")):
                return
            self._render_regional_event(payload)
            return
        if kind == "station_event":
            if self._select_event_item("station", str(payload.get("id") or "")):
                return
            self._render_station_event(payload)
            return
        if kind == "station":
            self._render_station_map_selection(payload)

    def _select_event_item(self, event_type: str, event_id: str) -> bool:
        if not event_id:
            return False
        self.left_tabs.setCurrentWidget(self.event_list)
        for row in range(self.event_list.count()):
            item = self.event_list.item(row)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(data, dict) or str(data.get("type") or "") != event_type:
                continue
            event = data.get("event") if isinstance(data.get("event"), dict) else {}
            if str(event.get("id") or "") == event_id:
                self.event_list.setCurrentRow(row)
                return True
        return False

    def _render_station_map_selection(self, station: dict) -> None:
        station_code = str(station.get("station_code") or station.get("id") or "—")
        self._selected_event_type = None
        self._selected_event = None
        self.open_event_detail_btn.setEnabled(False)
        self.event_report_btn.setEnabled(False)
        self.event_interpretation_btn.setEnabled(False)
        self._show_event_context()
        self.map_canvas.set_selected_event("station", {"station_id": station_code})
        self.event_conclusion.setText(f"测站 {station_code} 当前未选中站点级关注事件。")
        self.event_evidence.setPlainText(
            "\n".join(
                [
                    "对象类型    普通测站",
                    f"经度        {self._number(station.get('longitude'))}",
                    f"纬度        {self._number(station.get('latitude'))}",
                    "数据说明    可在左侧事件列表选择关注事件，或进入数据管理查看文件情况。",
                ]
            )
        )
        self._clear_result_focus()

    def _open_evidence_drawer(self) -> None:
        if not self._selected_event:
            QMessageBox.information(self, "请先选择事件", "请先在左侧事件列表或地图上选择一个扰动事件。")
            return
        self.bottom_title.setText("事件证据")
        self.bottom_text.setText("展示当前事件的指标证据摘要。")
        self._select_bottom_tab_after_event_update()
        self._resize_bottom_dock_for_current_tab()
        self.bottom_dock_panel.show()
        self.bottom_dock_panel.raise_()

    def _close_bottom_drawer(self) -> None:
        self.bottom_dock_panel.hide()

    def _on_bottom_tab_changed(self, index: int) -> None:
        _ = index
        self._resize_bottom_dock_for_current_tab()

    def _resize_bottom_dock_for_current_tab(self) -> None:
        if not hasattr(self, "bottom_dock_panel"):
            return
        current_tab = self.bottom_tabs.currentIndex() if hasattr(self, "bottom_tabs") else -1
        if current_tab == 1:
            target_height = _BOTTOM_DOCK_CURVE_HEIGHT
        elif current_tab == 0:
            target_height = _BOTTOM_DOCK_EVIDENCE_HEIGHT
        else:
            target_height = _BOTTOM_DOCK_DEFAULT_HEIGHT
        self._place_bottom_overlay(target_height)
        if hasattr(self, "event_curve_tabs"):
            self._refresh_event_curve_layout()

    def _place_bottom_overlay(self, requested_height: int | None = None) -> None:
        if not hasattr(self, "bottom_dock_panel") or not hasattr(self, "main_splitter"):
            return
        splitter_rect = self.main_splitter.geometry()
        if splitter_rect.width() <= 0 or splitter_rect.height() <= 0:
            return
        left_width = 0
        left_widget = self.main_splitter.widget(0)
        map_widget = self.main_splitter.widget(1)
        if map_widget is not None and map_widget.geometry().x() > 0:
            left_width = map_widget.geometry().x()
        elif left_widget is not None:
            left_width = left_widget.geometry().width()
        x = splitter_rect.x() + max(0, left_width)
        width = max(320, splitter_rect.width() - max(0, left_width))
        max_height = max(280, int(splitter_rect.height() * 0.5))
        desired = requested_height if requested_height is not None else self.bottom_dock_panel.height()
        height = max(280, min(int(desired), max_height, splitter_rect.height()))
        y = splitter_rect.y() + splitter_rect.height() - height
        self.bottom_dock_panel.setMinimumHeight(280)
        self.bottom_dock_panel.setMaximumHeight(height)
        self.bottom_dock_panel.setFixedHeight(height)
        self.bottom_dock_panel.setGeometry(x, y, width, height)
        self.bottom_dock_panel.raise_()

    def _refresh_event_curve_layout(self) -> None:
        if not hasattr(self, "event_curve_tabs"):
            return
        self.event_curve_tabs.setMinimumHeight(235)
        self.event_curve_tabs.updateGeometry()
        for index in range(self.event_curve_tabs.count()):
            widget = self.event_curve_tabs.widget(index)
            if widget is None:
                continue
            widget.setMinimumHeight(210)
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            widget.updateGeometry()
            widget.update()

    def _open_evidence_interpretation_dialog(self) -> None:
        package_payload = self._build_selected_event_package()
        if package_payload is None:
            return
        package, issues = package_payload
        interpretation = EvidenceInterpretationService().interpret_package(package, issues)
        dialog = EvidenceInterpretationDialog(self, package, issues, interpretation, bus=self.bus)
        dialog.exec()

    def _build_selected_event_package(self) -> tuple[dict, list[str]] | None:
        if not self.project or not self._selected_event:
            QMessageBox.information(self, "请先选择事件", "请先在左侧事件列表或地图上选择一个扰动事件。")
            return None
        project_id = str(self.project.get("id") or "")
        event_id = str(self._selected_event.get("id") or "")
        if not project_id or not event_id:
            QMessageBox.warning(self, "无法生成证据包", "当前事件缺少必要上下文，无法生成 Evidence Package。")
            return None
        event_type = "regional_event" if self._selected_event_type == "regional" else "station_event"
        latest_task = self._latest_task() or {}
        task_id = str(self._selected_event.get("task_id") or latest_task.get("id") or "")
        try:
            service = EvidencePackageService(self.bus)
            package = service.build_event_package(
                project_id,
                event_id,
                event_type,
                task_id=task_id or None,
            )
            issues = service.validate_evidence_package(package)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "证据包生成失败", f"Evidence Package 生成失败：{exc}")
            return None
        return package, issues

    def _open_event_summary_preview(self) -> None:
        if not self._selected_event:
            QMessageBox.information(self, "请先选择事件", "请先在左侧事件列表或地图上选择一个扰动事件。")
            return
        summary_text = self._build_event_summary_text()
        dialog = QDialog(self)
        dialog.setWindowTitle("事件摘要预览")
        dialog.resize(720, 560)
        dialog.setStyleSheet(
            f"""
            QDialog {{
                background: #111827;
                color: {C.TEXT_PRIMARY};
            }}
            QTextEdit {{
                background: #0d1422;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #344052;
                border-radius: 10px;
                padding: 14px;
                font-size: 14px;
                line-height: 1.5;
            }}
            QLabel {{
                color: {C.TEXT_PRIMARY};
                background: transparent;
            }}
            """
        )
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("事件摘要预览")
        title.setStyleSheet(f"font-size: 22px; font-weight: 900; color: {C.TEXT_PRIMARY};")
        hint = QLabel("该摘要基于当前选中事件生成，可复制后用于汇报或继续进入报告中心。")
        hint.setStyleSheet(f"font-size: 13px; color: {C.TEXT_SECONDARY};")
        layout.addWidget(title)
        layout.addWidget(hint)

        include_interpretation = QCheckBox("包含证据约束解读")
        include_interpretation.setToolTip("基于当前事件 Evidence Package 生成，不参与事件判定。")
        include_interpretation.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        layout.addWidget(include_interpretation)

        preview = QTextEdit()
        preview.setReadOnly(False)
        preview.setPlainText(summary_text)
        layout.addWidget(preview, 1)

        include_interpretation.toggled.connect(
            lambda checked: preview.setPlainText(self._build_event_summary_text(include_interpretation=checked))
        )

        actions = QHBoxLayout()
        copy_btn = QPushButton("复制摘要")
        copy_btn.clicked.connect(lambda: self._copy_event_summary(preview.toPlainText()))
        report_btn = QPushButton("打开报告中心")
        report_btn.setProperty("secondary", "true")
        report_btn.clicked.connect(lambda: (dialog.accept(), self._open_report_dialog(True)))
        close_btn = QPushButton("关闭")
        close_btn.setProperty("secondary", "true")
        close_btn.clicked.connect(dialog.reject)
        actions.addStretch()
        actions.addWidget(copy_btn)
        actions.addWidget(report_btn)
        actions.addWidget(close_btn)
        layout.addLayout(actions)
        dialog.exec()

    def _copy_event_summary(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        QMessageBox.information(self, "已复制", "事件摘要已复制到剪贴板。")

    def _build_event_summary_text(self, include_interpretation: bool = False) -> str:
        if not self._selected_event:
            return "请先选择事件。"
        if self._selected_event_type == "regional":
            summary = self._build_regional_summary_text(self._selected_event)
        else:
            summary = self._build_station_summary_text(self._selected_event)
        if include_interpretation:
            interpretation = self._build_event_interpretation_summary_text()
            if interpretation:
                summary = f"{summary}\n\n{interpretation}"
        return summary

    def _build_event_interpretation_summary_text(self) -> str:
        package_payload = self._build_selected_event_package()
        if package_payload is None:
            return "证据约束解读\n当前事件暂无可用于证据约束解读的证据包。"
        package, issues = package_payload
        summary = EvidenceInterpretationService().build_output_summary(package, issues)
        if not summary.get("valid"):
            return f"证据约束解读\n{summary.get('message') or '证据约束解读未通过校验，已跳过写入。'}"
        return str(summary.get("text") or "")

    def _build_regional_summary_text(self, event: dict) -> str:
        risk = self._risk_label(event.get("risk_level"))
        confidence = self._percent(event.get("confidence_score"))
        stations = [str(item) for item in (event.get("station_ids") or [])]
        evidence = self._load_regional_member_evidence(event)
        evidence_text = self._summary_evidence_sentence(evidence)
        return "\n".join(
            [
                "事件结论",
                f"{self._time_range(event.get('start_at'), event.get('end_at'))} 检出{risk}区域电离层扰动事件，"
                f"{len(stations)} 个测站参与区域融合。",
                "",
                "关键证据",
                evidence_text or "当前事件暂无可展示指标证据。",
                f"事件可信度：{confidence}",
                "",
                "数据说明",
                "该事件表现为多站点在相近时间窗内出现空间一致扰动特征。",
                "",
                "观测影响",
                self._event_impact_text("regional", event, evidence),
                "",
                "建议",
                "该事件由多个测站在相近时间窗内共同支持，建议对该区域和时段内的 CORS 站网观测质量进行复核，并结合外部空间天气信息和定位解算质量进一步研判。",
            ]
        )

    def _build_station_summary_text(self, event: dict) -> str:
        assessment = event.get("assessment") or {}
        risk = self._risk_label(assessment.get("risk_level"))
        confidence = self._percent(assessment.get("confidence_score"))
        station = str(event.get("station_id") or "—")
        metrics = [str(item) for item in (event.get("triggered_metrics") or [])]
        evidence = self._selected_event_evidence()
        evidence_text = self._summary_evidence_sentence(evidence)
        return "\n".join(
            [
                "事件结论",
                f"{station} 站在 {self._time_range(event.get('start_at'), event.get('end_at'))} "
                f"检出{risk}电离层扰动关注事件。",
                "",
                "关键证据",
                f"触发指标：{self._display_metric_list(metrics) or '—'}",
                evidence_text or "当前事件暂无可展示指标证据。",
                f"事件可信度：{confidence}",
                "",
                "数据说明",
                "该事件为站点级关注事件，尚未形成多站一致的区域扰动。",
                "",
                "观测影响",
                self._event_impact_text("station", event, evidence, metrics),
                "",
                "建议",
                "该事件在指标结果层面表现出明显超阈特征，建议对该时间段内的高精度 GNSS 作业数据进行质量复核；若涉及标准闪烁监测，应结合高频观测数据进一步判断。",
            ]
        )

    @staticmethod
    def _gnss_impact_text(event_type: str, metrics: list[str] | None = None) -> str:
        metric_set = {str(item).upper() for item in (metrics or [])}
        s4c_note = "S4C 为 SNR 波动代理指标，不等同于专业闪烁接收机输出的标准 S4。"
        if event_type == "regional":
            return (
                "多个测站在相近时间出现异常，说明扰动具有一定空间一致性；"
                "建议对区域内 CORS 站网观测质量进行时段筛查，并结合外部空间天气信息和定位解算质量辅助研判。"
            )
        base = (
            "该时段存在指标超阈，可能提示局部 GNSS 观测质量波动；"
            "建议对该时间段内的高精度 GNSS 作业数据进行质量复核。"
        )
        if "S4C" in metric_set:
            return f"{base}{s4c_note} 若涉及标准闪烁监测，应结合高频观测数据进一步判断。"
        return f"{base}若涉及标准闪烁监测，应结合高频观测数据进一步判断。"

    def _selected_event_evidence(self) -> list[dict]:
        if not self._selected_event:
            return []
        if self._selected_event_type == "regional":
            return self._load_regional_member_evidence(self._selected_event)
        detail = self._load_station_event_detail(str(self._selected_event.get("id") or ""))
        return (detail or {}).get("evidence") or []

    def _summary_evidence_sentence(self, evidence: list[dict]) -> str:
        parts: list[str] = []
        for item in evidence[:6]:
            metric = self._metric_display(str(item.get("metric") or "指标"))
            ratio = self._ratio_text(item.get("exceedance_ratio"))
            if ratio == "—":
                continue
            ratio_number = self._safe_float(item.get("exceedance_ratio"))
            if ratio_number is None:
                continue
            parts.append(self._trigger_phrase(metric, ratio_number))
        return "，".join(parts) + "。" if parts else ""

    def _event_priority(self, data: dict) -> int:
        event = data.get("event") if isinstance(data.get("event"), dict) else {}
        if data.get("type") == "regional":
            level = event.get("risk_level")
        else:
            level = (event.get("assessment") or {}).get("risk_level")
        return self._risk_score(level)

    @staticmethod
    def _regional_event_sort_key(event: dict) -> tuple[int, str]:
        return (-ProjectWorkspacePage._risk_score(event.get("risk_level")), str(event.get("start_at") or ""))

    @staticmethod
    def _station_event_sort_key(event: dict) -> tuple[int, str]:
        return (
            -ProjectWorkspacePage._risk_score((event.get("assessment") or {}).get("risk_level")),
            str(event.get("start_at") or ""),
        )

    @staticmethod
    def _risk_score(level: object) -> int:
        return {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}.get(str(level or ""), 0)

    @staticmethod
    def _time_range(start: object, end: object) -> str:
        left = ProjectWorkspacePage._short_time(start)
        right = ProjectWorkspacePage._short_time(end)
        return f"{left}—{right}" if right else left

    @staticmethod
    def _short_time(value: object) -> str:
        text = str(value or "").strip()
        if not text:
            return "—"
        if "T" in text:
            text = text.split("T", 1)[1]
        elif " " in text:
            text = text.split(" ", 1)[1]
        text = text.replace("Z", "").replace("+00:00", "")
        return text[:5] if len(text) >= 5 else text

    def _render_event_list(self) -> None:
        self.event_list.blockSignals(True)
        self.event_list.clear()
        if not self._regional_events and not self._station_events:
            self.event_list.addItem("暂无事件；完成分析后自动刷新")
            self.event_list.blockSignals(False)
            self._render_empty_event_panel()
            return
        if self._regional_events:
            header = QListWidgetItem(f"区域事件（{len(self._regional_events)}）")
            header.setFlags(header.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            header.setForeground(QColor(C.TEXT_SECONDARY))
            self.event_list.addItem(header)
            for event in sorted(self._regional_events, key=self._regional_event_sort_key)[:20]:
                stations = event.get("station_ids") or []
                item = QListWidgetItem(
                    f"{self._risk_label(event.get('risk_level'))} · 区域扰动\n"
                    f"{self._time_range(event.get('start_at'), event.get('end_at'))}\n"
                    f"{len(stations)} 个支持站点 · 可信度 {self._percent(event.get('confidence_score'))}"
                )
                item.setData(Qt.ItemDataRole.UserRole, {"type": "regional", "event": event})
                self.event_list.addItem(item)
        if self._station_events:
            header = QListWidgetItem(f"站点关注事件（{len(self._station_events)}）")
            header.setFlags(header.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            header.setForeground(QColor(C.TEXT_SECONDARY))
            self.event_list.addItem(header)
            for event in sorted(self._station_events, key=self._station_event_sort_key)[:30]:
                assessment = event.get("assessment") or {}
                metrics = [str(item) for item in (event.get("triggered_metrics") or [])]
                item = QListWidgetItem(
                    f"{self._risk_label(assessment.get('risk_level'))} · {event.get('station_id', '—')}\n"
                    f"{self._time_range(event.get('start_at'), event.get('end_at'))}\n"
                    f"{self._join_values(metrics, sep=' / ') or '触发指标待确认'} · 可信度 {self._percent(assessment.get('confidence_score'))}"
                )
                item.setData(Qt.ItemDataRole.UserRole, {"type": "station", "event": event})
                self.event_list.addItem(item)
        self.event_list.blockSignals(False)
        self.event_list.clearSelection()
        self._render_empty_event_panel()

    def _on_event_selected(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        _ = previous
        data = current.data(Qt.ItemDataRole.UserRole) if current else None
        if not isinstance(data, dict):
            self._render_empty_event_panel()
            return
        event_type = str(data.get("type") or "")
        event = data.get("event") if isinstance(data.get("event"), dict) else {}
        if event_type == "regional":
            self.workspace_context.set_event(str(event.get("id") or ""))
            self._render_regional_event(event)
        elif event_type == "station":
            self.workspace_context.set_event(str(event.get("id") or ""))
            self._render_station_event(event)
        else:
            self._render_empty_event_panel()

    def _render_empty_event_panel(self) -> None:
        self._selected_event_type = None
        self._selected_event = None
        self.open_event_detail_btn.setEnabled(False)
        self.event_report_btn.setEnabled(False)
        self.event_interpretation_btn.setEnabled(False)
        if self._regional_events or self._station_events:
            self.event_conclusion.setText("请选择左侧一个事件查看研判结论。")
            self.event_evidence.setPlainText("事件选中后会显示关键证据、支持站点和质量说明。")
        else:
            self.event_conclusion.setText("当前项目暂无扰动事件。")
            self.event_evidence.setPlainText("完成分析后，系统会自动生成站点风险事件，并进一步融合区域扰动事件。")
        self.map_canvas.set_selected_event(None, None)
        self._populate_evidence_table([])
        self._clear_result_focus()
        self.bottom_text.setText("选中事件后，这里将显示事件时段、关键指标曲线和证据时间轴。")
        self._show_default_context()

    def _render_regional_event(self, event: dict) -> None:
        self._prefer_layer_context = False
        self._selected_event_type = "regional"
        self._selected_event = event
        self.open_event_detail_btn.setEnabled(True)
        self.event_report_btn.setEnabled(True)
        self.event_interpretation_btn.setEnabled(True)
        self._show_event_context()
        self.map_canvas.set_selected_event("regional", event)
        risk = self._risk_label(event.get("risk_level"))
        stations = [str(item) for item in (event.get("station_ids") or [])]
        confidence = self._percent(event.get("confidence_score"))
        self.event_conclusion.setText(
            f"{self._time_range(event.get('start_at'), event.get('end_at'))} 检出 {risk} 区域电离层扰动事件。\n"
            f"{len(stations)} 个站点参与区域融合"
        )
        evidence_lines = [
            f"风险等级：{risk}",
            f"可信度：{confidence}",
            f"支持站点：{self._join_values(stations[:6]) or '—'}",
            "数据说明：多站点在相近时间窗内出现空间一致扰动特征。",
            "",
            "GNSS观测影响：",
            self._event_impact_text("regional", event, member_evidence := self._load_regional_member_evidence(event)),
        ]
        self.event_evidence.setPlainText("\n".join(evidence_lines))
        self._populate_evidence_table(member_evidence)
        self._focus_results_for_event("regional", event, member_evidence)
        self.bottom_text.setText(
            f"已选中区域事件：{event.get('start_at', '—')} → {event.get('end_at', '—')}。"
            f" 支持站点 {len(stations)} 个，已汇总 {len(member_evidence)} 条成员证据。"
        )
        self._select_bottom_tab_after_event_update()

    def _render_station_event(self, event: dict) -> None:
        self._prefer_layer_context = False
        self.map_canvas.set_selected_event("station", event)
        self._show_event_context()
        detail = self._load_station_event_detail(str(event.get("id") or ""))
        full_event = (detail or {}).get("event") or event
        self._selected_event_type = "station"
        self._selected_event = full_event
        self.open_event_detail_btn.setEnabled(True)
        self.event_report_btn.setEnabled(True)
        self.event_interpretation_btn.setEnabled(True)
        evidence = (detail or {}).get("evidence") or []
        assessment = full_event.get("assessment") or {}
        risk = self._risk_label(assessment.get("risk_level"))
        confidence = self._percent(assessment.get("confidence_score"))
        station = full_event.get("station_id") or "—"
        metrics = [str(item) for item in (full_event.get("triggered_metrics") or [])]
        self.event_conclusion.setText(
            f"{station} 在 {self._time_range(full_event.get('start_at'), full_event.get('end_at'))} "
            f"检出 {risk}电离层扰动关注事件。"
        )
        evidence_lines = [
            f"触发指标：{self._display_metric_list(metrics) or '—'}",
            f"风险等级：{risk}",
            f"可信度：{confidence}",
        ]
        if evidence:
            for item in evidence[:3]:
                metric_line = self._evidence_metric_line(item)
                if metric_line:
                    evidence_lines.append(metric_line)
        else:
            evidence_lines.append("证据明细：可进入完整研判页查看")
        evidence_lines.append("数据说明：该事件为站点级关注事件，尚未形成多站一致的区域扰动。")
        evidence_lines.extend(["", "GNSS观测影响：", self._event_impact_text("station", full_event, evidence, metrics)])
        self.event_evidence.setPlainText("\n".join(evidence_lines))
        self._populate_evidence_table(evidence)
        self._focus_results_for_event("station", full_event, evidence)
        self.bottom_text.setText(
            f"已选中站点事件：{station}。时段 {full_event.get('start_at', '—')} → {full_event.get('end_at', '—')}；"
            f"触发指标：{self._display_metric_list(metrics, sep='、') or '—'}。"
        )
        self._select_bottom_tab_after_event_update()

    def _load_station_event_detail(self, event_id: str) -> dict | None:
        if not event_id:
            return None
        response = self.bus.dispatch(channels.RISK_EVENT_GET, {"eventId": event_id})
        return response.data if response.success and isinstance(response.data, dict) else None

    def _select_bottom_tab_after_event_update(self) -> None:
        if not hasattr(self, "bottom_tabs"):
            return
        keep_curve_tab = not self.bottom_dock_panel.isHidden() and self.bottom_tabs.currentIndex() == 1
        self.bottom_tabs.setCurrentIndex(1 if keep_curve_tab else 0)
        self._resize_bottom_dock_for_current_tab()
        QTimer.singleShot(0, self._resize_bottom_dock_for_current_tab)

    def _load_regional_member_evidence(self, event: dict) -> list[dict]:
        evidence: list[dict] = []
        member_ids = [str(item) for item in (event.get("member_event_ids") or [])[:10]]
        for event_id in member_ids:
            detail = self._load_station_event_detail(event_id)
            if not detail:
                continue
            station_event = detail.get("event") or {}
            station_code = station_event.get("station_id")
            for item in detail.get("evidence") or []:
                row = dict(item)
                row.setdefault("station_id", station_code)
                evidence.append(row)
        return sorted(evidence, key=lambda row: float(row.get("weight") or 0), reverse=True)[:24]

    def _populate_evidence_table(self, evidence: list[dict]) -> None:
        self.evidence_table.setRowCount(0)
        self.evidence_table.clearSpans()
        self._populate_impact_table(evidence)
        if not evidence:
            self.evidence_summary_label.clear()
            self._populate_event_curve_tabs([])
            self.evidence_table.setRowCount(1)
            item = QTableWidgetItem("当前事件暂无可展示证据项")
            self.evidence_table.setItem(0, 0, item)
            self.evidence_table.setSpan(0, 0, 1, 6)
            return
        self.evidence_summary_label.setText(self._evidence_summary_sentence(evidence))
        self._populate_event_curve_tabs(evidence)
        self.evidence_table.setRowCount(len(evidence))
        for row, item in enumerate(evidence):
            values = [
                self._metric_display(str(item.get("metric") or "—")),
                self._number(item.get("peak_value")),
                self._number(item.get("threshold")),
                self._ratio_text(item.get("exceedance_ratio")),
                self._number(item.get("weight")),
                self._evidence_drawer_note(item),
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if col in {1, 2, 3, 4}:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.evidence_table.setItem(row, col, cell)
        self.evidence_table.resizeColumnsToContents()

    def _populate_impact_table(self, evidence: list[dict]) -> None:
        self.impact_table.clear()
        self.impact_table.setRowCount(0)
        self.impact_table.clearSpans()
        if not self._selected_event:
            self.impact_summary_label.setText("事件前后对比将在选中事件后显示。")
            self.impact_table.setColumnCount(1)
            self.impact_table.setHorizontalHeaderLabels(["说明"])
            self._set_single_impact_message("请先选择一个事件。")
            return
        if self._selected_event_type == "regional":
            rows = self._regional_impact_rows(self._selected_event, evidence)
            headers = ["站点", "触发指标", "事件窗口结果缺失率", "有效样本", "最高超阈倍数", "说明"]
            self.impact_summary_label.setText(
                "成员站点对比：仅汇总区域事件成员站点的指标结果，不代表原始观测完整率或定位误差。"
            )
        else:
            rows = self._station_impact_rows(self._selected_event, evidence)
            headers = [
                "指标",
                "事件前 P95",
                "事件中 P95",
                "事件后 P95",
                "事件窗口结果缺失率",
                "有效样本",
                "有效指标卫星数",
                "超阈倍数",
            ]
            self.impact_summary_label.setText(
                "事件前后对比：事件前/后各取约 30 分钟；统计基于指标结果序列，不等同于原始观测质量结论。"
            )
        self.impact_table.setColumnCount(len(headers))
        self.impact_table.setHorizontalHeaderLabels(headers)
        if not rows:
            self._set_single_impact_message("当前事件暂无可计算的事件前后指标序列。")
            return
        self.impact_table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            for col_idx, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                if col_idx >= 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.impact_table.setItem(row_idx, col_idx, item)
        self.impact_table.resizeColumnsToContents()

    def _set_single_impact_message(self, message: str) -> None:
        self.impact_table.setColumnCount(1)
        self.impact_table.setHorizontalHeaderLabels(["说明"])
        self.impact_table.setRowCount(1)
        item = QTableWidgetItem(message)
        self.impact_table.setItem(0, 0, item)
        self.impact_table.setSpan(0, 0, 1, 1)

    def _event_impact_text(
        self,
        event_type: str,
        event: dict,
        evidence: list[dict],
        metrics: list[str] | None = None,
    ) -> str:
        if event_type == "regional":
            stations = [str(item) for item in (event.get("station_ids") or []) if str(item)]
            rows = self._regional_impact_items(event, evidence)
            missing_values = [row.get("missing_ratio") for row in rows if row.get("missing_ratio") is not None]
            valid_total = sum(int(row.get("valid_samples") or 0) for row in rows)
            strongest = self._strongest_trigger_text(evidence)
            lines = [
                f"支持站点：{self._join_values(stations, sep='、') or '—'}",
                f"成员站点事件窗口结果缺失率：{self._mean_percent_text(missing_values)}",
                f"成员站点有效指标样本：{valid_total if valid_total else '—'}",
                f"最高触发强度：{strongest or '—'}",
                "提示：多个测站在相近时间窗内出现异常，说明扰动具有一定空间一致性。建议对该区域和时段内的 CORS 站网观测质量进行复核。",
                "说明：以上为指标结果层面的观测支持与扰动风险，不等同于定位误差或原始观测质量结论。",
            ]
            return "\n".join(lines)

        rows = self._station_impact_items(event, evidence)
        missing_values = [row.get("event_missing_ratio") for row in rows if row.get("event_missing_ratio") is not None]
        valid_total = sum(int(row.get("valid_samples") or 0) for row in rows)
        sat_values = [row.get("avg_valid_satellites") for row in rows if row.get("avg_valid_satellites") is not None]
        trigger = self._trigger_strength_text(evidence, metrics)
        lines = [
            f"事件窗口结果缺失率：{self._mean_percent_text(missing_values)}",
            f"有效指标样本数：{valid_total if valid_total else '—'}",
            f"有效指标卫星数：{self._mean_number_text(sat_values, '平均 ')}",
            f"触发强度：{trigger or '—'}",
            "提示：该结果反映指标结果层面的观测支持与扰动风险，不等同于定位误差。建议对该时段内的高精度 GNSS 作业数据进行质量复核。",
            "说明：有效指标卫星数基于当前指标结果中的有效数值列统计，不等同于原始观测文件中的可见卫星数。",
        ]
        if any(str(item.get("metric") or "").upper() == "S4C" for item in evidence) or "S4C" in {
            str(item).upper() for item in (metrics or [])
        }:
            lines.append("S4C（SNR 波动代理）不等同于专业闪烁接收机输出的标准 S4。")
        return "\n".join(lines)

    def _station_impact_rows(self, event: dict, evidence: list[dict]) -> list[list[str]]:
        rows: list[list[str]] = []
        for item in self._unique_evidence(evidence):
            metric = str(item.get("metric") or "").upper()
            if not metric:
                continue
            impact = self._impact_item_for_evidence(event, item)
            rows.append(
                [
                    self._metric_display(metric),
                    self._number(impact.get("before_p95")),
                    self._number(impact.get("event_p95")),
                    self._number(impact.get("after_p95")),
                    self._percent_or_dash(impact.get("event_missing_ratio")),
                    self._int_or_dash(impact.get("valid_samples")),
                    self._number(impact.get("avg_valid_satellites")),
                    self._ratio_text(item.get("exceedance_ratio")),
                ]
            )
        return rows[:8]

    def _station_impact_items(self, event: dict, evidence: list[dict]) -> list[dict]:
        return [self._impact_item_for_evidence(event, item) for item in self._unique_evidence(evidence)]

    def _regional_impact_rows(self, event: dict, evidence: list[dict]) -> list[list[str]]:
        rows = []
        for item in self._regional_impact_items(event, evidence):
            rows.append(
                [
                    item.get("station") or "—",
                    item.get("metrics") or "—",
                    self._percent_or_dash(item.get("missing_ratio")),
                    self._int_or_dash(item.get("valid_samples")),
                    self._ratio_text(item.get("max_ratio")),
                    item.get("note") or "指标结果层面摘要",
                ]
            )
        return rows

    def _regional_impact_items(self, event: dict, evidence: list[dict]) -> list[dict]:
        station_set = {str(item).upper() for item in (event.get("station_ids") or []) if str(item)}
        grouped: dict[str, list[dict]] = {}
        for item in evidence:
            station = str(item.get("station_id") or "").upper()
            if station_set and station not in station_set:
                continue
            if not station:
                continue
            grouped.setdefault(station, []).append(item)
        rows: list[dict] = []
        for station, items in sorted(grouped.items()):
            metrics = sorted({self._metric_display(str(item.get("metric") or "").upper()) for item in items if item.get("metric")})
            impacts = [self._impact_item_for_evidence(event, item) for item in self._unique_evidence(items)]
            missing = [impact.get("event_missing_ratio") for impact in impacts if impact.get("event_missing_ratio") is not None]
            valid_total = sum(int(impact.get("valid_samples") or 0) for impact in impacts)
            ratios = [self._safe_float(item.get("exceedance_ratio")) for item in items]
            ratios = [item for item in ratios if item is not None]
            rows.append(
                {
                    "station": station,
                    "metrics": " / ".join(metrics[:4]) if metrics else "—",
                    "missing_ratio": sum(missing) / len(missing) if missing else None,
                    "valid_samples": valid_total if valid_total else None,
                    "max_ratio": max(ratios) if ratios else None,
                    "note": "成员站点指标结果摘要",
                }
            )
        return rows[:12]

    def _impact_item_for_evidence(self, event: dict, evidence: dict) -> dict:
        result = self._find_result_for_evidence(evidence)
        impact = {
            "metric": str(evidence.get("metric") or "").upper(),
            "before_p95": None,
            "event_p95": None,
            "after_p95": None,
            "event_missing_ratio": None,
            "valid_samples": None,
            "avg_valid_satellites": None,
            "degraded_reason": "",
        }
        if not result:
            impact["degraded_reason"] = "未匹配到结果序列"
            return impact
        payload = self._load_result_series_payload(result)
        if not payload:
            impact["degraded_reason"] = "结果序列不可读"
            stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
            impact["event_missing_ratio"] = self._safe_float(stats.get("missing_ratio"))
            return impact
        try:
            values_array = np.asarray(payload.get("values"), dtype=float)
            time_array = np.asarray(payload.get("time"), dtype=float).reshape(-1)
        except (TypeError, ValueError):
            impact["degraded_reason"] = "结果序列格式不可解析"
            return impact
        if values_array.size == 0 or time_array.size == 0 or values_array.shape[0] != time_array.size:
            impact["degraded_reason"] = "结果时间轴与数值序列无法可靠对齐"
            return impact
        masks = self._event_neighbor_masks(time_array, event)
        if not bool(np.any(masks.get("event", []))):
            impact["degraded_reason"] = "当前结果时间索引无法可靠映射到事件窗口"
            stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
            impact["event_p95"] = self._safe_float(stats.get("p95"))
            impact["event_missing_ratio"] = self._safe_float(stats.get("missing_ratio"))
            return impact
        before = self._window_result_stats(values_array, masks["before"])
        during = self._window_result_stats(values_array, masks["event"])
        after = self._window_result_stats(values_array, masks["after"])
        impact.update(
            {
                "before_p95": before.get("p95"),
                "event_p95": during.get("p95"),
                "after_p95": after.get("p95"),
                "event_missing_ratio": during.get("missing_ratio"),
                "valid_samples": during.get("valid_samples"),
                "avg_valid_satellites": during.get("avg_valid_satellites"),
            }
        )
        return impact

    def _event_neighbor_masks(self, time_array: np.ndarray, event: dict) -> dict[str, np.ndarray]:
        event_mask, _ = self._event_time_mask(time_array, event)
        n = int(time_array.size)
        before = np.zeros(n, dtype=bool)
        after = np.zeros(n, dtype=bool)
        if not bool(np.any(event_mask)):
            return {"before": before, "event": event_mask, "after": after}
        idx = np.flatnonzero(event_mask)
        start_idx = int(idx[0])
        end_idx = int(idx[-1])
        window_count = max(1, int(round(30.0 / max(1440.0 / max(n, 1), 1e-6))))
        before[max(0, start_idx - window_count) : start_idx] = True
        after[end_idx + 1 : min(n, end_idx + 1 + window_count)] = True
        return {"before": before, "event": event_mask, "after": after}

    @staticmethod
    def _window_result_stats(values_array: np.ndarray, mask: np.ndarray) -> dict:
        if values_array.size == 0 or mask.size == 0 or not bool(np.any(mask)):
            return {"p95": None, "missing_ratio": None, "valid_samples": None, "avg_valid_satellites": None}
        window = values_array[mask]
        finite = np.isfinite(window)
        total = int(window.size)
        valid = int(finite.sum())
        p95 = None
        if valid:
            with np.errstate(all="ignore"):
                p95 = float(np.nanpercentile(window[finite], 95))
        avg_sat = None
        if window.ndim >= 2:
            by_epoch = finite.reshape(window.shape[0], -1).sum(axis=1)
            avg_sat = float(np.mean(by_epoch)) if by_epoch.size else None
        return {
            "p95": p95,
            "missing_ratio": 1.0 - valid / total if total else None,
            "valid_samples": valid,
            "avg_valid_satellites": avg_sat,
        }

    def _find_result_for_evidence(self, evidence: dict) -> dict | None:
        result_id = str(evidence.get("result_id") or "")
        if result_id:
            for result in self._results:
                if str(result.get("id") or "") == result_id:
                    return result
        station = str(evidence.get("station_id") or self._selected_event.get("station_id") if self._selected_event else "").upper()
        metric = str(evidence.get("metric") or "").upper()
        if station and metric:
            return self._find_result_for_curve(station, metric)
        return None

    @staticmethod
    def _unique_evidence(evidence: list[dict]) -> list[dict]:
        out: list[dict] = []
        seen: set[tuple[str, str, str]] = set()
        for item in evidence:
            key = (
                str(item.get("station_id") or "").upper(),
                str(item.get("metric") or "").upper(),
                str(item.get("result_id") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    @staticmethod
    def _metric_display(metric: str) -> str:
        return "S4C（SNR 波动代理）" if str(metric).upper() == "S4C" else str(metric or "—")

    def _display_metric_list(self, metrics: list[object], sep: str = " / ") -> str:
        return sep.join(self._metric_display(str(item).upper()) for item in metrics if str(item))

    def _trigger_strength_text(self, evidence: list[dict], metrics: list[str] | None = None) -> str:
        items = []
        allowed = {str(item).upper() for item in (metrics or []) if str(item)}
        for item in evidence:
            metric = str(item.get("metric") or "").upper()
            if allowed and metric not in allowed:
                continue
            ratio = self._safe_float(item.get("exceedance_ratio"))
            if ratio is None:
                continue
            items.append((ratio, self._metric_display(metric)))
        items.sort(reverse=True)
        return "，".join(self._trigger_phrase(metric, ratio) for ratio, metric in items[:4])

    def _strongest_trigger_text(self, evidence: list[dict]) -> str:
        items = []
        for item in evidence:
            ratio = self._safe_float(item.get("exceedance_ratio"))
            if ratio is not None:
                items.append((ratio, self._metric_display(str(item.get("metric") or "").upper())))
        if not items:
            return ""
        ratio, metric = max(items, key=lambda row: row[0])
        return self._trigger_phrase(metric, ratio)

    @staticmethod
    def _percent_or_dash(value: object) -> str:
        try:
            return f"{float(value):.0%}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _int_or_dash(value: object) -> str:
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _mean_percent_text(values: list[float]) -> str:
        values = [float(item) for item in values if item is not None and math.isfinite(float(item))]
        return f"平均 {sum(values) / len(values):.0%}" if values else "—"

    @staticmethod
    def _mean_number_text(values: list[float], prefix: str = "") -> str:
        values = [float(item) for item in values if item is not None and math.isfinite(float(item))]
        return f"{prefix}{sum(values) / len(values):.1f}" if values else "—"

    @staticmethod
    def _trigger_phrase(metric: str, ratio: float) -> str:
        spacer = "" if "（" in metric else " "
        return f"{metric}{spacer}超阈 {ratio:.2f} 倍"

    def _populate_event_curve_tabs(self, evidence: list[dict]) -> None:
        while self.event_curve_tabs.count():
            widget = self.event_curve_tabs.widget(0)
            self.event_curve_tabs.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        profiles = self._build_event_curve_profiles(evidence)
        if not profiles:
            chart = ResultSparklineWidget()
            chart.setMinimumHeight(210)
            chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            chart.clear("当前事件暂无可展示的指标时序。")
            self.event_curve_tabs.addTab(chart, "暂无曲线")
            self.event_curve_summary_label.setText("当前事件暂无可展示的指标时序；未生成任何模拟曲线。")
            self._refresh_event_curve_layout()
            QTimer.singleShot(0, self._refresh_event_curve_layout)
            return
        self.event_curve_summary_label.setText(f"指标曲线：{len(profiles)} 条 · 含阈值线、峰值点和事件时段。")
        for profile in profiles:
            chart = ResultSparklineWidget()
            chart.setMinimumHeight(210)
            chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            chart.set_series(
                profile["values"],
                profile["title"],
                threshold=profile.get("threshold"),
                event_range=profile.get("event_range"),
                note=profile.get("note", ""),
            )
            self.event_curve_tabs.addTab(chart, profile["tab"])
        self._refresh_event_curve_layout()
        QTimer.singleShot(0, self._refresh_event_curve_layout)

    def _build_event_curve_profiles(self, evidence: list[dict], limit: int = 3) -> list[dict]:
        if not self._selected_event:
            return []
        ranked = sorted(evidence, key=self._evidence_curve_priority, reverse=True)
        profiles: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for item in ranked:
            metric = str(item.get("metric") or "").upper()
            station = str(item.get("station_id") or self._selected_event.get("station_id") or "").upper()
            if not metric or not station or (station, metric) in seen:
                continue
            result = self._find_result_for_curve(station, metric)
            if not result:
                continue
            payload = self._load_result_series_payload(result)
            profile = self._curve_profile_from_payload(payload, station, metric, item)
            if profile:
                profiles.append(profile)
                seen.add((station, metric))
            if len(profiles) >= limit:
                break
        return profiles

    def _curve_profile_from_payload(self, payload: dict, station: str, metric: str, evidence: dict) -> dict | None:
        if not isinstance(payload, dict):
            return None
        values_raw = payload.get("values")
        if values_raw is None:
            return None
        try:
            values_array = np.asarray(values_raw, dtype=float)
        except (TypeError, ValueError):
            return None
        series = self._collapse_series_values(values_array)
        if not series:
            return None
        event_range, note = self._curve_event_range(payload)
        threshold = self._safe_float(evidence.get("threshold"))
        return {
            "title": f"{station} · {metric}",
            "tab": f"{station} {metric}",
            "values": series,
            "threshold": threshold,
            "event_range": event_range,
            "note": note,
        }

    def _collapse_series_values(self, values_array: np.ndarray) -> list[float]:
        if values_array.size == 0:
            return []
        with np.errstate(all="ignore"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", category=RuntimeWarning)
                if values_array.ndim == 1:
                    series = values_array
                else:
                    series = np.nanmax(values_array.reshape(values_array.shape[0], -1), axis=1)
        return [float(item) for item in np.asarray(series).reshape(-1) if math.isfinite(float(item))]

    def _curve_event_range(self, payload: dict) -> tuple[tuple[float, float] | None, str]:
        if not self._selected_event:
            return None, "全日曲线。"
        try:
            time_array = np.asarray(payload.get("time", []), dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return None, "当前结果时间索引无法可靠映射到事件时间，已显示全日曲线作为参考。"
        if time_array.size == 0:
            return None, "当前结果缺少 time 字段，已显示全日曲线作为参考。"
        mask, reason = self._event_time_mask(time_array, self._selected_event)
        if reason or not bool(np.any(mask)):
            return None, "当前结果时间索引无法可靠映射到事件时间，已显示全日曲线作为参考。"
        indices = np.flatnonzero(mask)
        start = float(indices[0]) / max(time_array.size - 1, 1)
        end = float(indices[-1]) / max(time_array.size - 1, 1)
        return (start, end), f"事件时段：{self._event_time_label(self._selected_event)}"

    def _find_result_for_curve(self, station: str, metric: str) -> dict | None:
        for result in self._results:
            if str(result.get("station_id") or "").upper() == station and str(result.get("metric") or "").upper() == metric:
                return result
        return None

    @staticmethod
    def _evidence_curve_priority(item: dict) -> float:
        for key in ("exceedance_ratio", "weight", "peak_value"):
            try:
                value = float(item.get(key))
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                return value
        return 0.0

    def _focus_results_for_event(self, event_type: str, event: dict, evidence: list[dict]) -> None:
        stations = self._event_station_ids(event_type, event, evidence)
        metrics = self._event_metric_keys(event, evidence)
        focused = self._match_result_ids(stations, metrics)
        if not focused and stations:
            focused = self._match_result_ids(stations, set())
        self._focused_result_ids = focused
        station_text = self._join_values(sorted(stations)[:8]) or "—"
        metric_text = self._join_values(sorted(metrics)[:8]) or "全部指标"
        if focused:
            self._result_focus_text = (
                f"已根据当前事件聚焦 {len(focused)} 条成果：测站 {station_text}；指标 {metric_text}。"
            )
        else:
            self._result_focus_text = f"当前事件暂无可匹配成果：测站 {station_text}；指标 {metric_text}。"
        self._render_result_table()

    def _clear_result_focus(self) -> None:
        if not self._focused_result_ids and self._result_focus_text == "显示当前项目最新成果。":
            return
        self._focused_result_ids = set()
        self._result_focus_text = "显示当前项目最新成果。"
        self._render_result_table()

    @staticmethod
    def _event_station_ids(event_type: str, event: dict, evidence: list[dict]) -> set[str]:
        stations: set[str] = set()
        if event_type == "regional":
            stations.update(str(item) for item in (event.get("station_ids") or []) if item)
        else:
            station = event.get("station_id")
            if station:
                stations.add(str(station))
        stations.update(str(item.get("station_id")) for item in evidence if item.get("station_id"))
        return stations

    @staticmethod
    def _event_metric_keys(event: dict, evidence: list[dict]) -> set[str]:
        metrics = {str(item).upper() for item in (event.get("triggered_metrics") or []) if item}
        metrics.update(str(item.get("metric")).upper() for item in evidence if item.get("metric"))
        return metrics

    def _match_result_ids(self, stations: set[str], metrics: set[str]) -> set[str]:
        station_keys = {station.upper() for station in stations}
        metric_keys = {metric.upper() for metric in metrics}
        matched: set[str] = set()
        for result in self._results:
            station_ok = not station_keys or str(result.get("station_id") or "").upper() in station_keys
            metric_ok = not metric_keys or str(result.get("metric") or "").upper() in metric_keys
            if station_ok and metric_ok:
                result_id = str(result.get("id") or "")
                if result_id:
                    matched.add(result_id)
        return matched

    def _render_result_table(self) -> None:
        self.result_table.blockSignals(True)
        self.result_focus_hint.setText(self._result_focus_text)
        self.result_table.setRowCount(0)
        if not self._results:
            self.result_table.setRowCount(1)
            item = QTableWidgetItem("暂无成果结果；完成分析后这里会展示各指标、测站和系统结果。")
            self.result_table.setItem(0, 0, item)
            self.result_table.setSpan(0, 0, 1, 5)
            self.result_table.blockSignals(False)
            self._render_empty_result_panel()
            return
        self.result_table.clearSpans()
        focused_ids = set(self._focused_result_ids)
        ordered = sorted(
            self._results,
            key=lambda row: (
                0 if str(row.get("id") or "") in focused_ids else 1,
                str(row.get("station_id") or ""),
                str(row.get("metric") or ""),
                str(row.get("system") or ""),
            ),
        )
        self.result_table.setRowCount(len(ordered))
        for row_index, result in enumerate(ordered):
            result_id = str(result.get("id") or "")
            values = [
                str(result.get("metric") or "—"),
                str(result.get("station_id") or "—"),
                str(result.get("system") or "—"),
                str(result.get("chain_level") or "—"),
                str(result.get("sampling_mode") or "—"),
            ]
            is_focused = result_id in focused_ids
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.ItemDataRole.UserRole, result_id)
                if is_focused:
                    cell.setBackground(QColor(28, 76, 112))
                    cell.setForeground(QColor(C.TEXT_PRIMARY))
                self.result_table.setItem(row_index, col, cell)
        self.result_table.resizeColumnsToContents()
        self.result_table.blockSignals(False)
        self.result_table.selectRow(0)
        if focused_ids:
            self.result_table.scrollToItem(self.result_table.item(0, 0))

    def _on_result_selected(self) -> None:
        selected = self.result_table.selectedItems()
        if not selected:
            self._render_empty_result_panel()
            return
        result_id = str(selected[0].data(Qt.ItemDataRole.UserRole) or "")
        result = next((row for row in self._results if str(row.get("id") or "") == result_id), None)
        if not result:
            self._render_empty_result_panel()
            return
        self._selected_result = result
        self._render_result_detail(result)

    def _render_empty_result_panel(self) -> None:
        self._selected_result = None
        self.export_result_btn.setEnabled(False)
        self.result_summary.setText("在底部“成果表”中选择结果，可查看趋势、质量标记，并打开完整成果详情。")
        self.result_chart.clear()
        self.result_bottom_chart.clear()
        self.result_detail.setPlainText("暂无选中成果。")

    def _render_result_detail(self, result: dict) -> None:
        self.export_result_btn.setEnabled(True)
        metric = str(result.get("metric") or "—")
        station = str(result.get("station_id") or "—")
        system = str(result.get("system") or "—")
        self.result_summary.setText(f"{metric} · {station} · {system}")
        profile = self._load_result_series_profile(result)
        stats = profile["lines"]
        chart_title = f"{metric} · {station}"
        self.result_chart.set_series(profile["values"], chart_title)
        self.result_bottom_chart.set_series(profile["values"], f"{chart_title} · {system}")
        flags = self._quality_labels(derive_result_risk_flags(result))
        lines = [
            f"指标：{metric}",
            f"测站：{station}",
            f"卫星系统：{system}",
            f"处理链：{result.get('chain_level') or '—'}",
            f"采样模式：{result.get('sampling_mode') or '—'}",
            f"坐标来源：{result.get('coordinate_source') or '—'}",
            f"参数来源：{self._compact_text(result.get('parameter_source_summary'))}",
            f"质量标记：{flags}",
            "",
            "数据统计：",
            *stats,
        ]
        self.result_detail.setPlainText("\n".join(lines))

    def _load_result_series_profile(self, result: dict) -> dict:
        if not self.project:
            return {"lines": ["- 未打开项目。"], "values": []}
        response = self.bus.dispatch(
            channels.RESULT_GET_SERIES,
            {
                "projectId": str(self.project.get("id") or ""),
                "resultId": str(result.get("id") or ""),
            },
        )
        if not response.success or not isinstance(response.data, dict):
            message = response.error.message if response.error else "该结果不包含可直接读取的时序数据。"
            return {"lines": [f"- {message}"], "values": []}
        values = self._flatten_numeric(response.data.get("values"))
        if not values:
            return {"lines": ["- 未读取到有效数值。"], "values": []}
        sample = "、".join(self._number(value) for value in values[:6])
        lines = [
            f"- 有效样本：{len(values)}",
            f"- 最小值：{self._number(min(values))}",
            f"- 最大值：{self._number(max(values))}",
            f"- 平均值：{self._number(sum(values) / len(values))}",
            f"- 前若干样本：{sample}",
        ]
        return {"lines": lines, "values": values}

    def _export_selected_result(self) -> None:
        if not self.project or not self._selected_result:
            QMessageBox.information(self, "未选择成果", "请先在底部成果表中选择一个结果。")
            return
        default_path = self._default_result_export_path(self._selected_result)
        output, _ = QFileDialog.getSaveFileName(
            self,
            "导出成果结果",
            str(default_path),
            "Parquet (*.parquet);;JSON (*.json);;NumPy NPZ (*.npz);;MATLAB MAT (*.mat)",
        )
        if not output:
            return
        response = self.bus.dispatch(
            channels.RESULT_EXPORT,
            {
                "projectId": str(self.project.get("id") or ""),
                "resultId": str(self._selected_result.get("id") or ""),
                "outputPath": output,
            },
        )
        if not response.success:
            QMessageBox.critical(self, "导出失败", response.error.message if response.error else "成果导出失败")
            return
        exported = str((response.data or {}).get("outputPath") or output)
        QMessageBox.information(self, "导出完成", f"成果已导出：\n{exported}")

    def _render_run_info(self) -> None:
        latest_task = self._latest_task() or {}
        detail = self._latest_task_detail or {}
        task = detail.get("task") or latest_task
        subtasks = detail.get("subTasks") or []
        runtime = detail.get("runtime") or {}
        if not task:
            self.run_info_text.setPlainText("当前项目暂无分析运行记录。")
            return
        lines = [
            f"最近分析：{task.get('name') or '未命名分析'}",
            f"状态：{self._status_label(str(task.get('status') or 'UNKNOWN'))}",
            f"子任务：{self._subtask_text(subtasks)}",
        ]
        if runtime:
            lines.append(f"运行进度：{self._percent(runtime.get('progress'))}")
        if task.get("created_at"):
            lines.append(f"创建时间：{task.get('created_at')}")
        if task.get("started_at"):
            lines.append(f"开始时间：{task.get('started_at')}")
        if task.get("finished_at"):
            lines.append(f"结束时间：{task.get('finished_at')}")
        if subtasks:
            lines.extend(["", "子任务概况："])
            for subtask in subtasks[:10]:
                lines.append(
                    f"- {subtask.get('station_id') or '站点'} · {subtask.get('date') or '日期'} · "
                    f"{self._status_label(str(subtask.get('status') or 'UNKNOWN'))}"
                )
        self.run_info_text.setPlainText("\n".join(lines))

    @staticmethod
    def _evidence_note(item: dict) -> str:
        ratio = item.get("exceedance_ratio")
        if ratio is not None:
            try:
                return f"超阈 {float(ratio):.2f} 倍"
            except (TypeError, ValueError):
                pass
        return "触发" if item.get("triggered", True) else "未触发"

    def _evidence_metric_line(self, item: dict) -> str:
        metric = self._metric_display(str(item.get("metric") or "指标"))
        parts: list[str] = []
        if item.get("peak_value") is not None:
            parts.append(f"峰值 {self._number(item.get('peak_value'))}")
        if item.get("threshold") is not None:
            parts.append(f"阈值 {self._number(item.get('threshold'))}")
        if item.get("exceedance_ratio") is not None:
            parts.append(self._evidence_note(item))
        return f"{metric}：{' / '.join(parts)}" if parts else ""

    def _evidence_drawer_note(self, item: dict) -> str:
        station = str(item.get("station_id") or "").strip()
        note = self._evidence_note(item)
        return f"{station} · {note}" if station else note

    def _evidence_summary_sentence(self, evidence: list[dict]) -> str:
        ranked = []
        for item in evidence:
            try:
                ratio = float(item.get("exceedance_ratio"))
            except (TypeError, ValueError):
                continue
            ranked.append((ratio, self._metric_display(str(item.get("metric") or "指标"))))
        if not ranked:
            return ""
        ranked.sort(reverse=True)
        parts = [self._trigger_phrase(metric, ratio) for ratio, metric in ranked[:3]]
        if len(parts) == 1:
            return f"该事件由 {parts[0]} 触发。"
        return f"该事件由{'、'.join(parts)}共同触发。"

    @staticmethod
    def _ratio_text(value: object) -> str:
        try:
            return f"{float(value):.2f}x"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _flatten_numeric(value: object) -> list[float]:
        values: list[float] = []

        def visit(item: object) -> None:
            if isinstance(item, list | tuple):
                for child in item:
                    visit(child)
                return
            try:
                number = float(item)
            except (TypeError, ValueError):
                return
            if math.isfinite(number):
                values.append(number)

        visit(value)
        return values

    @staticmethod
    def _quality_labels(flags: list[str]) -> str:
        labels = {
            "FORMAL_PIPELINE": "正式流程",
            "NON_FORMAL_CHAIN_LEVEL": "非正式处理链",
            "EXPERIMENTAL_CHAIN_LEVEL": "实验处理链",
            "DEGRADED_CHAIN_LEVEL": "降级处理链",
            "NON_STANDARD_SAMPLING_MODE": "非标准采样",
            "NON_GPS_SIGMAPHI_EXPERIMENT": "非 GPS σφf 实验结果",
            "NAV_FALLBACK_ENABLED": "导航星历回退",
        }
        return "、".join(labels.get(flag, flag) for flag in flags) if flags else "正式流程"

    @staticmethod
    def _compact_text(value: object, limit: int = 120) -> str:
        text = str(value or "—").strip() or "—"
        return text if len(text) <= limit else text[:limit] + "…"

    @staticmethod
    def _default_result_export_path(result: dict) -> Path:
        metric = str(result.get("metric") or "result")
        station = str(result.get("station_id") or "station")
        system = str(result.get("system") or "system")
        result_id = str(result.get("id") or "")[:8]
        stem = "_".join(part.replace(" ", "_") for part in [station, metric, system, result_id] if part)
        return Path("workspace") / "exports" / f"{stem}.parquet"

    def _render_data_list(self, status: str) -> None:
        self.data_list.clear()
        self.data_list.addItem(f"数据状态：{self._status_label(status)}")
        self.data_list.addItem(f"测站数量：{len(self._stations)}")
        self.data_list.addItem(f"文件数量：{len(self._files)}")
        condition = self._condition or {}
        available_metrics = condition.get("available_metrics") or []
        if available_metrics:
            self.data_list.addItem("可用指标：" + "、".join(str(metric) for metric in available_metrics))
        else:
            self.data_list.addItem("可用指标：暂无")
        if self._files:
            kind_counts: dict[str, int] = {}
            for file_row in self._files:
                kind = str(file_row.get("kind") or "UNKNOWN")
                kind_counts[kind] = kind_counts.get(kind, 0) + 1
            self.data_list.addItem("文件类型：" + "、".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items())))
            self.data_list.addItem("— 文件预览 —")
            for file_row in self._files[:12]:
                station = file_row.get("station_id") or "共享"
                kind = file_row.get("kind") or "文件"
                name = file_row.get("file_name") or Path(str(file_row.get("file_path") or "")).name
                status_text = self._file_status_label(file_row.get("validation_status"))
                self.data_list.addItem(f"{kind} · {station} · {status_text}\n{name}")
            if len(self._files) > 12:
                self.data_list.addItem(f"还有 {len(self._files) - 12} 个文件，可打开“本地管理”查看。")
        else:
            self.data_list.addItem("文件预览：暂无")

    def _render_data_panel(self) -> None:
        condition = self._condition or {}
        grade_label = str(condition.get("grade_label") or "未评估")
        can_run = bool(condition.get("can_run"))
        summary = str(condition.get("summary") or "当前项目尚未形成数据条件摘要。")
        limitations = [str(item) for item in (condition.get("limitations") or [])[:2]]
        recommendations = [str(item) for item in (condition.get("recommendations") or [])[:2]]
        metrics = [str(item) for item in (condition.get("available_metrics") or [])]
        self.data_grade.setText(f"分析等级：{grade_label} · {'可启动分析' if can_run else '暂不可分析'}")
        lines = [summary]
        if metrics:
            lines.append("可用指标：" + "、".join(metrics[:8]))
        if limitations:
            lines.append("限制：" + "；".join(limitations))
        if recommendations:
            lines.append("建议：" + "；".join(recommendations))
        self.data_summary.setText("\n".join(lines))

    def _render_analysis_panel(self, fallback_status: str) -> None:
        latest_task = self._latest_task() or {}
        task_detail = self._latest_task_detail or {}
        task = task_detail.get("task") or latest_task
        runtime = task_detail.get("runtime") or {}
        subtasks = task_detail.get("subTasks") or []
        status = str(task.get("status") or fallback_status)
        task_name = str(task.get("name") or "暂无分析运行记录")
        progress = self._progress_value(status, runtime, subtasks)
        status_label = self._status_label(status)
        warnings = self._warning_count(task, subtasks)
        self.run_state_label.setText(status_label)
        self.analysis_progress.setValue(int(progress * 100))
        self.analysis_progress.setFormat(f"{progress:.0%}")
        self.current_step_label.setText(f"当前步骤：{self._current_step_text(subtasks, status)}")
        self.run_done_label.setText(f"已完成子任务：{self._subtask_text(subtasks)}")
        self.run_warning_label.setText(f"警告数量：{warnings}")
        if task:
            self.analysis_status.setText(
                f"最近分析：{task_name}\n"
                f"状态：{status_label}；子任务：{self._subtask_text(subtasks)}。"
            )
        else:
            condition = self._condition or {}
            self.analysis_status.setText(
                "当前项目还没有分析运行记录。\n"
                f"数据条件：{condition.get('grade_label') or '未评估'}。"
            )
        running = status == "RUNNING"
        terminal = status in _TERMINAL_STATUSES
        can_run = bool((self._condition or {}).get("can_run")) and not running
        self.start_native_btn.setEnabled(can_run)
        self.reanalyze_btn.setEnabled(can_run)
        self.validate_btn.setEnabled(not running)
        self.warning_btn.setEnabled(bool(task))
        self.stop_task_btn.setEnabled(False)
        if running:
            self.workflow_hint.setText("分析正在运行，工作区会自动刷新进度。完成后将更新事件和结果摘要。")
        elif terminal:
            self.workflow_hint.setText("分析已结束。可以查看事件摘要，或重新启动一次分析。")
        else:
            self.workflow_hint.setText("建议先预检数据条件，再启动标准扰动分析。")
        self._update_command_bar_actions(status)

    def perform_action(self, action: str) -> None:
        """Execute a state-aware entry action requested by the task center."""

        action = str(action or "open")
        if action == "add_data":
            self._open_data_entry()
            return
        if action in {"start_analysis", "reanalyze"}:
            self._open_analysis_entry()
            return
        if action == "report":
            self._handle_report_button()
            return
        if action in {"run", "issues"}:
            self._open_task_management_dialog()
            return

    def _handle_analysis_button(self) -> None:
        status = self._effective_status()
        if not self._files:
            self._open_data_entry("当前任务暂无可分析数据，请先添加数据。")
            return
        if status == "RUNNING":
            QMessageBox.information(self, "任务运行中", "当前任务正在运行，暂不能重新分析。")
            self.context_stack.setCurrentWidget(self.run_progress_panel)
            return
        self._open_analysis_entry()

    def _handle_report_button(self) -> None:
        if not self._has_report_material():
            QMessageBox.information(self, "暂无报告内容", "当前任务暂无可生成报告的结果。")
            return
        self._open_report_dialog(False)

    def _handle_top_action_button(self) -> None:
        action = self.sender().property("workspaceAction") if self.sender() else ""
        self.perform_action(str(action or "open"))

    def _open_data_entry(self, message: str | None = None) -> None:
        if message:
            QMessageBox.information(self, "请先添加数据", message)
        self.left_tabs.setCurrentWidget(self.data_list)
        self._open_data_center(WorkspaceDataDialog.OVERVIEW_TAB)

    def _open_analysis_entry(self) -> None:
        if not self._files:
            self._open_data_entry("当前任务暂无可分析数据，请先添加数据。")
            return
        if self._effective_status() == "RUNNING":
            QMessageBox.information(self, "任务运行中", "当前任务正在运行，暂不能重新启动分析。")
            self._open_task_management_dialog()
            return
        if not self.project:
            QMessageBox.information(self, "未打开任务", "请先打开一个任务。")
            return
        dialog = AnalysisStartDialog(
            self.bus,
            self.project,
            self._stations,
            self._files,
            self._condition,
            parent=self,
        )
        dialog.add_data_requested.connect(lambda: self._open_data_entry("请添加 OBS 观测数据后扫描项目数据。"))
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted and dialog.started_task_id:
            self.workspace_context.set_run(dialog.started_task_id)
            self.context_stack.setCurrentWidget(self.run_progress_panel)
            self.refresh()

    def _update_command_bar_actions(self, status: str | None = None) -> None:
        status = status or self._effective_status()
        running = status == "RUNNING"
        has_data = bool(self._files)
        can_run = bool((self._condition or {}).get("can_run")) and not running
        has_report = self._has_report_material()

        self.more_btn.show()
        self.overview_report_btn.setEnabled(has_report and not running)
        self.overview_report_btn.setToolTip("" if has_report else "当前任务暂无可生成报告的结果")

        if not has_data:
            self.report_btn.hide()
            self.reanalyze_btn.setText("添加数据")
            self.reanalyze_btn.setProperty("workspaceAction", "add_data")
            self.reanalyze_btn.setEnabled(True)
            self.reanalyze_btn.setToolTip("打开数据管理入口，添加本地 RINEX 或下载观测数据")
            return
        if running:
            self.report_btn.hide()
            self.reanalyze_btn.setText("查看运行")
            self.reanalyze_btn.setProperty("workspaceAction", "run")
            self.reanalyze_btn.setEnabled(True)
            self.reanalyze_btn.setToolTip("查看当前任务运行进度和记录")
            return
        if status in {"FAILED", "CANCELLED"}:
            self.report_btn.show()
            self.report_btn.setText("查看问题")
            self.report_btn.setProperty("workspaceAction", "run")
            self.report_btn.setEnabled(True)
            self.report_btn.setToolTip("查看失败任务的运行记录和问题")
            self.reanalyze_btn.setText("重新运行")
            self.reanalyze_btn.setProperty("workspaceAction", "start_analysis")
            self.reanalyze_btn.setEnabled(can_run)
            self.reanalyze_btn.setToolTip("" if can_run else "当前数据条件暂不可重新运行")
            return
        if status in {"COMPLETED", "PARTIAL_COMPLETED"}:
            self.report_btn.show()
            self.report_btn.setText("生成报告")
            self.report_btn.setProperty("workspaceAction", "report")
            self.report_btn.setEnabled(has_report)
            self.report_btn.setToolTip("" if has_report else "当前任务暂无可生成报告的结果")
            self.reanalyze_btn.setText("重新分析")
            self.reanalyze_btn.setProperty("workspaceAction", "start_analysis")
            self.reanalyze_btn.setEnabled(can_run)
            self.reanalyze_btn.setToolTip("" if can_run else "当前数据条件暂不可分析")
            return
        self.report_btn.hide()
        self.reanalyze_btn.setText("重新分析")
        self.reanalyze_btn.setProperty("workspaceAction", "start_analysis")
        self.reanalyze_btn.setText("开始分析")
        self.reanalyze_btn.setEnabled(can_run)
        self.reanalyze_btn.setToolTip("" if can_run else "当前数据条件暂不可分析")

    def _effective_status(self) -> str:
        latest_task = self._latest_task() or {}
        return str(latest_task.get("status") or ("READY" if self._files else "EMPTY"))

    def _has_report_material(self) -> bool:
        return bool(self._results or self._station_events or self._regional_events)

    def _open_report_dialog(self, event_summary: bool = False) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        selected_event_type = self._selected_event_type
        selected_event = self._selected_event
        if event_summary and not selected_event:
            QMessageBox.information(self, "未选择事件", "请先在左侧事件列表选择一个扰动事件。")
            return
        if not event_summary:
            selected_event_type = None
            selected_event = None
        dialog = WorkspaceReportDialog(
            self.bus,
            self.project,
            latest_task=self._latest_task(),
            selected_event_type=selected_event_type,
            selected_event=selected_event,
            parent=self,
        )
        dialog.exec()

    def _open_result_center(self) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        dialog = WorkspaceResultDialog(
            self.bus,
            self.project,
            latest_task=self._latest_task(),
            selected_event_type=self._selected_event_type,
            selected_event=self._selected_event,
            parent=self,
        )
        dialog.exec()
        self.refresh()

    def _open_settings_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("软件设置")
        dialog.resize(900, 760)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        settings_page = SettingsPage(self.bus)
        layout.addWidget(settings_page)
        dialog.exec()

    def _open_more_actions_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            f"""
            QMenu {{
                background: #151b26;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #344052;
                padding: 6px;
            }}
            QMenu::item {{
                padding: 7px 28px 7px 12px;
                font-size: 13px;
            }}
            QMenu::item:selected {{
                background: #26344d;
            }}
            QMenu::item:disabled {{
                color: {C.TEXT_MUTED};
                font-weight: 800;
            }}
            QMenu::separator {{
                height: 1px;
                background: #2c3548;
                margin: 6px 4px;
            }}
            """
        )

        def add_heading(text: str) -> None:
            action = menu.addAction(text)
            action.setEnabled(False)

        def add_action(text: str, callback, enabled: bool = True) -> None:
            action = menu.addAction(text)
            action.setEnabled(enabled)
            action.triggered.connect(callback)

        has_data = bool(self._files)
        running = self._effective_status() == "RUNNING"
        has_report = self._has_report_material()

        add_heading("数据")
        add_action("数据管理", self._open_data_dialog)
        add_action("在线下载", self._open_download_dialog)
        add_action("质量检查", self._open_preprocess_dialog)
        add_action("打开项目目录", self._open_project_directory, bool(self.project))
        menu.addSeparator()

        add_heading("运行")
        add_action("运行记录", self._open_task_management_dialog)
        add_action("分析配置 / 重新分析", self._open_analysis_entry, has_data and not running)
        menu.addSeparator()

        add_heading("成果")
        add_action("成果详情", self._open_result_center, bool(self.project))
        add_action("生成报告", self._handle_report_button, has_report and not running)
        menu.addSeparator()

        add_heading("研判")
        add_action("研判助手", self._open_copilot_qa_dialog, bool(self.project))
        menu.addSeparator()

        add_heading("系统")
        add_action("软件设置", self._open_settings_dialog)
        add_action("旧版工作区", lambda: self.open_legacy_requested.emit("workspace"))

        add_action("旧版研判助手", self._open_legacy_copilot_qa_dialog, bool(self.project))

        self._more_menu = menu
        pos = self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft())
        menu.popup(pos)

    def _open_copilot_qa_dialog(self) -> None:
        if QmlCopilotDialog is None:
            self._open_legacy_copilot_qa_dialog()
            return
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        ui_context = self._build_copilot_ui_context()
        evidence_package = self._build_selected_event_package_silent()
        try:
            dialog = QmlCopilotDialog(
                ui_context=ui_context,
                evidence_package=evidence_package,
                action_executor=CopilotActionExecutor(self),
                current_context_provider=self._build_copilot_ui_context,
                parent=self,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(
                self,
                "QML 研判助手不可用",
                f"QML 版助手加载失败，将打开旧版助手。\n\n{exc}",
            )
            self._open_legacy_copilot_qa_dialog()
            return
        dialog.exec()

    def _open_legacy_copilot_qa_dialog(self) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        ui_context = self._build_copilot_ui_context()
        evidence_package = self._build_selected_event_package_silent()
        dialog = CopilotQADialog(
            ui_context=ui_context,
            evidence_package=evidence_package,
            action_executor=CopilotActionExecutor(self),
            current_context_provider=self._build_copilot_ui_context,
            parent=self,
        )
        dialog.exec()

    def _build_copilot_ui_context(self):
        active_layer = self._spatial_layers.get(self._active_layer_id)
        active_layer_payload = None
        if active_layer is not None:
            active_layer_payload = {
                "layer_id": active_layer.layer_id,
                "name": active_layer.name,
                "visible": active_layer.visible,
                "available": active_layer.available,
                "unavailable_reason": active_layer.unavailable_reason,
                "layer_type": active_layer.layer_type,
                "aggregation": active_layer.aggregation,
                "unit": active_layer.unit,
                "legend": active_layer.legend,
            }
        overlay = {"visible": False}
        if hasattr(self, "bottom_dock_panel"):
            overlay["visible"] = bool(self.bottom_dock_panel.isVisible())
            if hasattr(self, "bottom_tabs"):
                overlay["active_tab"] = self.bottom_tabs.tabText(self.bottom_tabs.currentIndex())
            try:
                overlay["height"] = int(self.bottom_dock_panel.height())
            except Exception:
                pass
        project_name = str((self.project or {}).get("name") or "")
        if not project_name and hasattr(self, "project_title"):
            project_name = self.project_title.text()
        project_status = None
        if hasattr(self, "project_meta"):
            project_status = self.project_meta.text()
        task = {
            "name": project_name or "当前任务",
            "status": project_status,
            "station_count": len(self._stations),
            "station_event_count": len(self._station_events),
            "regional_event_count": len(self._regional_events),
            "has_results": bool(self._results),
        }
        visible_panel = "event_inspector" if self._selected_event else (
            "layer_inspector" if self._prefer_layer_context else "result_overview"
        )
        package = UIContextService().build_workspace_context(
            task=task,
            selected_event=self._selected_event,
            active_layer=active_layer_payload,
            time_scope=self._active_layer_time_info,
            visible_panel=visible_panel,
            evidence_overlay=overlay,
        )
        payload = package.to_dict()
        task_event_context = self.build_copilot_task_event_context(
            task_summary=task,
            selected_event=self._selected_event,
            ui_context=payload,
        )
        payload["task_event_context"] = task_event_context
        payload["station_events"] = task_event_context.get("station_events") or []
        payload["regional_events"] = task_event_context.get("regional_events") or []
        if payload.get("task"):
            payload["task"]["result_count"] = len(self._results)
            payload["task"]["obs_file_count"] = task_event_context.get("obs_file_count")
        return payload

    def build_copilot_task_event_context(
        self,
        *,
        task_summary: dict | None = None,
        selected_event: dict | None = None,
        ui_context: dict | None = None,
    ) -> dict:
        return CopilotTaskContextService().build_task_event_context(
            workspace=self,
            task_summary=task_summary,
            selected_event=selected_event if selected_event is not None else self._selected_event,
            ui_context=ui_context,
        )

    def open_selected_event_evidence_table(self) -> tuple[bool, str]:
        if not self._selected_event:
            return False, "当前未选中事件，无法打开证据表。"
        self._open_evidence_drawer()
        self.bottom_tabs.setCurrentIndex(0)
        self._resize_bottom_dock_for_current_tab()
        return True, "已打开证据表。"

    def open_selected_event_metric_curve(
        self,
        *,
        metric: str | None = None,
        station: str | None = None,
    ) -> tuple[bool, str]:
        if not self._selected_event:
            return False, "当前未选中事件，无法打开指标曲线。"
        self._open_evidence_drawer()
        self.bottom_tabs.setCurrentIndex(1)
        if metric and hasattr(self, "event_curve_tabs"):
            metric_upper = str(metric).upper()
            for index in range(self.event_curve_tabs.count()):
                tab_text = str(self.event_curve_tabs.tabText(index) or "").upper()
                if metric_upper in tab_text:
                    self.event_curve_tabs.setCurrentIndex(index)
                    break
        self._resize_bottom_dock_for_current_tab()
        if self.event_curve_tabs.count() == 1 and "暂无" in str(self.event_curve_tabs.tabText(0)):
            return False, "当前事件暂无可展示的指标时序。"
        return True, "已打开指标曲线。"

    def open_selected_event_evidence_package(self) -> tuple[bool, str]:
        payload = self._build_selected_event_package_payload_silent()
        if payload is None:
            return False, "当前未选中事件，无法打开证据包。"
        package, issues = payload
        dialog = EvidencePackageDialog(
            self,
            package,
            issues,
            default_filename=evidence_package_filename(package),
        )
        dialog.exec()
        return True, "已打开证据包。"

    def open_selected_event_summary(self) -> tuple[bool, str]:
        if not self._selected_event:
            return False, "当前未选中事件，无法打开事件摘要。"
        self._open_event_summary_preview()
        return True, "已打开事件摘要。"

    def open_selected_event_interpretation(self) -> tuple[bool, str]:
        if not self._selected_event:
            return False, "当前未选中事件，无法打开智能解读。"
        self._open_evidence_interpretation_dialog()
        return True, "已打开智能解读。"

    def switch_workspace_layer(self, *, layer_id: str | None = None) -> tuple[bool, str]:
        target_layer = str(layer_id or "")
        if not target_layer:
            return False, "缺少目标图层，无法切换。"
        layer = self._spatial_layers.get(target_layer)
        if not layer:
            return False, "目标图层不存在。"
        if not layer.available:
            reason = layer.unavailable_reason or "目标图层当前不可用。"
            return False, reason
        for item in self._spatial_layers.values():
            if item.layer_type != "base":
                item.visible = False
        layer.visible = True
        self._active_layer_id = target_layer
        self._prefer_layer_context = layer.layer_id in _THEMATIC_LAYER_IDS
        self._layer_notice = self._layer_notice_for(layer)
        self._render_layer_list()
        self._apply_active_layer_to_map()
        if self._prefer_layer_context:
            self._show_layer_context(layer)
        return True, f"已切换到{layer.name}。"

    def _build_selected_event_package_payload_silent(self) -> tuple[dict, list[str]] | None:
        if not self.project or not self._selected_event:
            return None
        project_id = str(self.project.get("id") or "")
        event_id = str(self._selected_event.get("id") or "")
        if not project_id or not event_id:
            return None
        event_type = "regional_event" if self._selected_event_type == "regional" else "station_event"
        latest_task = self._latest_task() or {}
        task_id = str(self._selected_event.get("task_id") or latest_task.get("id") or "")
        try:
            service = EvidencePackageService(self.bus)
            package = service.build_event_package(
                project_id,
                event_id,
                event_type,
                task_id=task_id or None,
            )
            issues = service.validate_evidence_package(package)
        except Exception:  # noqa: BLE001
            return None
        return package, issues

    def _build_selected_event_package_silent(self) -> dict | None:
        payload = self._build_selected_event_package_payload_silent()
        if payload is None:
            return None
        package, issues = payload
        if issues:
            package = dict(package)
            package["validation_issues"] = issues
        return package

    def _open_project_directory(self) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        path = Path(str(self.project.get("root_path") or "workspace/projects")).resolve()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _open_more_actions_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        dialog.setModal(True)
        dialog.resize(460, 360)
        dialog.setStyleSheet(
            f"""
            QDialog {{
                background: #151b26;
                border: 1px solid #344052;
                border-radius: 12px;
            }}
            QPushButton {{
                background: #202a3f;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #344052;
                border-radius: 8px;
                padding: 8px 10px;
                font-size: 13px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background: #26344d;
                border-color: #466384;
            }}
            QPushButton#WeakAction {{
                color: {C.TEXT_SECONDARY};
                background: #1b2230;
            }}
            """
        )
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("更多操作")
        title.setStyleSheet(f"font-size: 18px; font-weight: 800; color: {C.TEXT_PRIMARY};")
        close_btn = QPushButton("×")
        close_btn.setFixedSize(30, 30)
        close_btn.setObjectName("WeakAction")
        close_btn.clicked.connect(dialog.reject)
        header.addWidget(title, 1)
        header.addWidget(close_btn)
        layout.addLayout(header)

        def add_group(name: str) -> None:
            label = QLabel(name)
            label.setStyleSheet(f"font-size: 13px; font-weight: 800; color: {C.TEXT_SECONDARY};")
            layout.addWidget(label)

        def add_button(grid: QGridLayout, row: int, col: int, label: str, handler, *, weak: bool = False) -> None:
            btn = QPushButton(label)
            btn.setFixedHeight(40)
            if weak:
                btn.setObjectName("WeakAction")
            btn.clicked.connect(lambda _checked=False, h=handler: (dialog.accept(), h()))
            grid.addWidget(btn, row, col)

        add_group("数据与运行")
        data_grid = QGridLayout()
        data_grid.setHorizontalSpacing(10)
        data_grid.setVerticalSpacing(10)
        add_button(data_grid, 0, 0, "数据概览", lambda: self._open_data_center(WorkspaceDataDialog.OVERVIEW_TAB))
        add_button(data_grid, 0, 1, "在线下载", self._open_download_dialog)
        add_button(data_grid, 1, 0, "质量检查", self._open_preprocess_dialog)
        add_button(data_grid, 1, 1, "运行详情", self._open_task_management_dialog)
        layout.addLayout(data_grid)

        add_group("成果")
        result_grid = QGridLayout()
        result_grid.setHorizontalSpacing(10)
        add_button(result_grid, 0, 0, "成果详情", self._open_result_center)
        add_button(result_grid, 0, 1, "报告生成", self._open_report_dialog)
        layout.addLayout(result_grid)

        add_group("系统")
        system_grid = QGridLayout()
        system_grid.setHorizontalSpacing(10)
        add_button(system_grid, 0, 0, "软件设置", self._open_settings_dialog)
        add_button(system_grid, 0, 1, "旧版工作区", lambda: self.open_legacy_requested.emit("workspace"), weak=True)
        layout.addLayout(system_grid)
        layout.addStretch()
        dialog.exec()

    def _open_data_dialog(self) -> None:
        self._open_data_center(WorkspaceDataDialog.ADVANCED_TAB)

    def _open_download_dialog(self) -> None:
        self._open_data_center(WorkspaceDataDialog.DOWNLOAD_TAB)

    def _open_preprocess_dialog(self) -> None:
        self._open_data_center(WorkspaceDataDialog.PREPROCESS_TAB)

    def _open_data_center(self, initial_tab: int = WorkspaceDataDialog.OVERVIEW_TAB) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        download_plan = {}
        preprocess_plan = {}
        if initial_tab == WorkspaceDataDialog.DOWNLOAD_TAB:
            download_plan = dict(getattr(self.workspace_context, "current_download_plan", {}) or {})
        if initial_tab in {WorkspaceDataDialog.PREPROCESS_TAB, WorkspaceDataDialog.LEGACY_PREPROCESS_TAB}:
            preprocess_plan = dict(getattr(self.workspace_context, "current_preprocess_plan", {}) or {})
        dialog = WorkspaceDataDialog(
            self.bus,
            self.project,
            initial_tab=initial_tab,
            parent=self,
            download_plan=download_plan,
            preprocess_plan=preprocess_plan,
        )
        dialog.exec()
        self.refresh()

    def _open_task_management_dialog(self) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        dialog = WorkspaceRunDialog(self.bus, self.project, parent=self)
        dialog.exec()
        self.refresh()

    def _open_embedded_dialog(self, title: str, widget: QWidget, width: int = 1100, height: int = 760) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(width, height)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget)
        dialog.exec()

    def _validate_analysis(self) -> bool:
        config = self._build_analysis_config()
        if not config:
            return False
        response = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
        if not response.success or not response.data:
            QMessageBox.critical(self, "预检失败", response.error.message if response.error else "分析预检失败")
            return False
        issues = response.data.get("issues") or []
        blocking = [issue for issue in issues if issue.get("blocking")]
        can_run = bool(response.data.get("canRun")) and not blocking
        if can_run:
            detail = "预检通过，可以启动分析。"
            if issues:
                detail += "\n\n非阻断提示：\n" + "\n".join(
                    f"- {issue.get('message')}" for issue in issues[:5]
                )
            QMessageBox.information(self, "预检通过", detail)
            return True
        detail = "\n".join(f"- {issue.get('message')}" for issue in blocking[:8]) or "存在阻断问题。"
        QMessageBox.warning(self, "预检未通过", detail)
        return False

    def _start_analysis(self) -> None:
        config = self._build_analysis_config()
        if not config:
            return
        validation = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
        if not validation.success or not validation.data:
            QMessageBox.critical(self, "启动失败", validation.error.message if validation.error else "分析预检失败")
            return
        issues = validation.data.get("issues") or []
        blocking = [issue for issue in issues if issue.get("blocking")]
        if not validation.data.get("canRun") or blocking:
            detail = "\n".join(f"- {issue.get('message')}" for issue in blocking[:8]) or "存在阻断问题。"
            QMessageBox.warning(self, "暂不能启动分析", detail)
            return
        project_name = str((self.project or {}).get("name") or "未命名项目")
        plan_name = self.plan_combo.currentText().split("（", 1)[0]
        created = self.bus.dispatch(channels.TASK_CREATE, {"name": f"{project_name} · {plan_name}", "config": config})
        if not created.success or not created.data:
            QMessageBox.critical(self, "启动失败", created.error.message if created.error else "创建分析运行记录失败")
            return
        task_id = str((created.data.get("task") or {}).get("id") or "")
        started = self.bus.dispatch(channels.TASK_START, {"taskId": task_id})
        if not started.success:
            QMessageBox.critical(self, "启动失败", started.error.message if started.error else "分析启动失败")
            return
        self.workspace_context.set_run(task_id)
        self.refresh()
        QMessageBox.information(self, "分析已启动", "分析已开始运行，工作区会自动刷新进度。")

    def _build_analysis_config(self) -> dict | None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return None
        if not self._stations:
            QMessageBox.warning(self, "缺少站点", "该项目还没有可用站点。请先扫描或下载数据。")
            return None
        condition = self._condition or {}
        if condition and not condition.get("can_run"):
            QMessageBox.warning(
                self,
                "数据暂不可分析",
                str(condition.get("summary") or "当前项目尚不具备可启动分析的数据条件。"),
            )
            return None
        return build_quick_monitoring_config(self.project, self._stations)

    def _scan_project_files(self) -> None:
        if not self.project:
            QMessageBox.information(self, "未打开项目", "请先打开一个项目。")
            return
        project_id = str(self.project.get("id") or "")
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("扫描中…")
        response = self.bus.dispatch(
            channels.PROJECT_SCAN_FILES,
            {
                "projectId": project_id,
                "metrics": ["ROTI", "AATR", "IAATR", "S4C", "DIXSG", "SIGMA_PHI_F"],
            },
        )
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("扫描数据")
        if not response.success:
            QMessageBox.critical(self, "扫描失败", response.error.message if response.error else "项目数据扫描失败")
            return
        summary = (response.data or {}).get("summary") or {}
        QMessageBox.information(
            self,
            "扫描完成",
            f"发现 {summary.get('stationCount', 0)} 个站点、{summary.get('fileCount', 0)} 个数据文件。",
        )
        self.refresh()

    def _refresh_running_state(self) -> None:
        if not self.project:
            return
        latest_task = self._latest_task()
        if latest_task and latest_task.get("status") == "RUNNING":
            self.refresh()

    def _load_task_detail(self, task_id: str) -> dict | None:
        response = self.bus.dispatch(channels.TASK_GET, {"taskId": task_id})
        return response.data if response.success and isinstance(response.data, dict) else None

    def _load_results(self, project_id: str, task_id: str = "") -> list[dict]:
        payload = {"projectId": project_id}
        if task_id:
            payload["taskId"] = task_id
        results = self._safe_list(channels.RESULT_LIST, payload)
        if not results and task_id:
            results = self._safe_list(channels.RESULT_LIST, {"projectId": project_id})
        return results

    def _safe_list(self, channel: str, payload: dict) -> list[dict]:
        response = self.bus.dispatch(channel, payload)
        return response.data if response.success and isinstance(response.data, list) else []

    def _latest_task(self) -> dict | None:
        if not self._tasks:
            return None
        return sorted(self._tasks, key=lambda row: row.get("started_at") or row.get("created_at") or "", reverse=True)[0]

    @staticmethod
    def _progress_value(status: str, runtime: dict, subtasks: list[dict]) -> float:
        if runtime and runtime.get("progress") is not None:
            return max(0.0, min(1.0, float(runtime.get("progress") or 0.0)))
        if status in _SUCCESS_STATUSES:
            return 1.0
        if status in {"FAILED", "CANCELLED"}:
            return 1.0
        if subtasks:
            done = sum(1 for item in subtasks if item.get("status") in _SUCCESS_STATUSES)
            return max(0.05, min(0.95, done / max(len(subtasks), 1)))
        if status == "RUNNING":
            return 0.2
        return 0.0

    @staticmethod
    def _subtask_text(subtasks: list[dict]) -> str:
        if not subtasks:
            return "0"
        done = sum(1 for item in subtasks if item.get("status") in _SUCCESS_STATUSES)
        return f"{done}/{len(subtasks)}"

    @staticmethod
    def _current_step_text(subtasks: list[dict], status: str) -> str:
        if status == "RUNNING":
            running = next((item for item in subtasks if item.get("status") == "RUNNING"), None)
            if running:
                station = running.get("station_id") or "站点"
                date = running.get("date") or "当前批次"
                return f"{station} · {date}"
            return "任务调度中"
        if status in _SUCCESS_STATUSES:
            return "已完成"
        if status == "FAILED":
            return "失败，请查看运行详情"
        if status == "CANCELLED":
            return "已取消"
        return "等待启动"

    @staticmethod
    def _warning_count(task: dict, subtasks: list[dict]) -> int:
        count = 0
        for key in ("warnings", "warning_count", "warningCount"):
            value = task.get(key)
            if isinstance(value, list):
                count += len(value)
            else:
                try:
                    count += int(value or 0)
                except (TypeError, ValueError):
                    pass
        for subtask in subtasks:
            if str(subtask.get("status") or "") in {"FAILED", "PARTIAL_COMPLETED"}:
                count += 1
        return count

    @staticmethod
    def _risk_label(level: object) -> str:
        return {
            "NORMAL": "正常",
            "LOW": "低风险",
            "MEDIUM": "中风险",
            "HIGH": "高风险",
            "SEVERE": "严重",
        }.get(str(level or ""), str(level or "风险"))

    @staticmethod
    def _file_status_label(status: object) -> str:
        return {
            "VALID": "可用",
            "INVALID": "不可用",
            "WARNING": "需注意",
            "MISSING": "缺失",
            "UNKNOWN": "未检查",
            "PENDING": "待检查",
        }.get(str(status or "UNKNOWN"), "未检查")

    @staticmethod
    def _percent(value: object) -> str:
        try:
            return f"{float(value):.0%}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _number(value: object) -> str:
        try:
            return f"{float(value):.3g}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _join_values(values: list[object], sep: str = "、") -> str:
        return sep.join(str(item) for item in values if str(item))

    @staticmethod
    def _status_label(status: str) -> str:
        return {
            "EMPTY": "待添加数据",
            "READY": "可开始分析",
            "DRAFT": "待启动",
            "QUEUED": "排队中",
            "RUNNING": "正在分析",
            "COMPLETED": "已完成",
            "PARTIAL_COMPLETED": "部分完成",
            "FAILED": "分析失败",
            "CANCELLED": "已取消",
        }.get(status, status)

    def _conclusion_text(self, status: str) -> str:
        if status == "EMPTY":
            return "当前项目还没有可用数据。请先添加本地 RINEX 数据，或使用在线下载准备数据。"
        if status == "RUNNING":
            return "项目正在分析。完成后将自动刷新站点风险、区域扰动事件和证据摘要。"
        if self._regional_events:
            return f"分析已形成 {len(self._regional_events)} 个区域扰动事件，可进入事件研判查看证据。"
        if self._station_events:
            return f"发现 {len(self._station_events)} 个站点级关注事件，暂未形成多站一致的区域扰动。"
        if status in {"COMPLETED", "PARTIAL_COMPLETED"}:
            return "分析已完成，未识别到满足区域融合条件的扰动事件。"
        return "项目数据已准备，可以开始一次标准扰动分析。"
