from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.ui.pages.download_page import DataDownloadPage
from isd.ui.pages.preprocess_page import PreprocessPage
from isd.ui.pages.project_page import DataUploadPage
from isd.ui.project_shell.style import (
    apply_product_table_style,
    product_caption_style,
    product_dialog_stylesheet,
    product_section_label_style,
    product_title_style,
    product_workspace_text_box_style,
)
from isd.ui.theme import P


class WorkspaceDataDialog(QDialog):
    """Workspace-native data center.

    The first tab is a new lightweight overview.  The remaining tabs embed the
    existing mature pages so data download, preprocessing and advanced local
    management remain fully usable while the UI is migrated progressively.
    """

    OVERVIEW_TAB = 0
    DOWNLOAD_TAB = 1
    PREPROCESS_TAB = 2
    ADVANCED_TAB = 3
    LEGACY_PREPROCESS_TAB = 4

    def __init__(
        self,
        bus,
        project: dict,
        initial_tab: int = OVERVIEW_TAB,
        parent=None,
        download_plan: dict | None = None,
        preprocess_plan: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.bus = bus
        self.project = project
        self.project_id = str(project.get("id") or "")
        self.project_name = str(project.get("name") or "未命名项目")
        self.download_plan = dict(download_plan or {})
        self.preprocess_plan = dict(preprocess_plan or {})
        self._stations: list[dict] = []
        self._files: list[dict] = []
        self._condition: dict | None = None

        self.setWindowTitle(f"数据中心 · {self.project_name}")
        self.resize(1280, 840)
        self._build_ui()
        self.refresh()
        self.tabs.setCurrentIndex(initial_tab)

    def _build_ui(self) -> None:
        self.setStyleSheet(product_dialog_stylesheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel(f"数据中心 · {self.project_name}")
        title.setStyleSheet(product_title_style())
        self.subtitle = QLabel("统一查看数据状态、文件清单、下载、预处理和高级管理。")
        self.subtitle.setStyleSheet(product_caption_style())
        title_box.addWidget(title)
        title_box.addWidget(self.subtitle)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("secondary", "true")
        self.refresh_btn.clicked.connect(self.refresh)
        self.open_dir_btn = QPushButton("打开项目目录")
        self.open_dir_btn.setProperty("secondary", "true")
        self.open_dir_btn.clicked.connect(self.open_project_directory)
        self.scan_btn = QPushButton("扫描项目数据")
        self.scan_btn.clicked.connect(self.scan_project_files)
        header_row.addLayout(title_box, 1)
        header_row.addWidget(self.refresh_btn)
        header_row.addWidget(self.open_dir_btn)
        header_row.addWidget(self.scan_btn)
        layout.addLayout(header_row)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_overview_tab(), "数据概览")
        self.download_page = DataDownloadPage(self.bus)
        self.download_page.set_project(self.project_id)
        if self.download_plan:
            self.download_page.apply_download_plan(self.download_plan)
        self.tabs.addTab(self.download_page, "在线下载")
        self.tabs.addTab(self._build_quality_tab(), "质量检查")
        self.data_page = DataUploadPage(self.bus)
        self._bind_data_page_project(self.data_page)
        self.tabs.addTab(self.data_page, "高级管理")
        self.preprocess_page = PreprocessPage(self.bus)
        self.preprocess_page.set_project(self.project_id)
        if self.preprocess_plan:
            self.preprocess_page.apply_preprocess_plan(self.preprocess_plan)
        self.tabs.addTab(self.preprocess_page, "高级预处理")
        layout.addWidget(self.tabs, 1)

    def _build_overview_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(10)

        self.summary_box = QTextEdit()
        self.summary_box.setReadOnly(True)
        self.summary_box.setMaximumHeight(120)
        self.summary_box.setStyleSheet(product_workspace_text_box_style())
        layout.addWidget(self.summary_box)

        self.station_table = QTableWidget(0, 7)
        self.station_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.station_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.station_table.setHorizontalHeaderLabels(["测站", "纬度", "经度", "高度", "系统", "时间覆盖", "接收机"])
        self.station_table.horizontalHeader().setStretchLastSection(True)
        apply_product_table_style(self.station_table)
        station_label = QLabel("测站清单")
        station_label.setStyleSheet(product_section_label_style())
        layout.addWidget(station_label)
        layout.addWidget(self.station_table, 1)

        self.file_table = QTableWidget(0, 7)
        self.file_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.file_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.file_table.setHorizontalHeaderLabels(["类型", "测站", "日期", "状态", "匹配", "文件名", "路径"])
        self.file_table.horizontalHeader().setStretchLastSection(True)
        apply_product_table_style(self.file_table)
        file_label = QLabel("文件清单")
        file_label.setStyleSheet(product_section_label_style())
        layout.addWidget(file_label)
        layout.addWidget(self.file_table, 2)
        return page

    def _build_quality_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(14)

        cards = QGridLayout()
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setHorizontalSpacing(12)
        cards.setVerticalSpacing(12)
        self.quality_grade_value, grade_card = self._quality_metric_card("分析等级", "未评估", "等待数据扫描结果")
        self.quality_station_value, station_card = self._quality_metric_card("可用站点", "0", "已识别站点数量")
        self.quality_obs_value, obs_card = self._quality_metric_card("OBS 数据", "0", "有效观测文件")
        self.quality_valid_value, valid_card = self._quality_metric_card("文件状态", "0 / 0", "有效 / 总文件")
        cards.addWidget(grade_card, 0, 0)
        cards.addWidget(station_card, 0, 1)
        cards.addWidget(obs_card, 0, 2)
        cards.addWidget(valid_card, 0, 3)
        layout.addLayout(cards)

        body = QHBoxLayout()
        body.setSpacing(12)
        left = QVBoxLayout()
        right = QVBoxLayout()
        left.setSpacing(10)
        right.setSpacing(10)

        left.addWidget(self._quality_block_title("可用分析能力"))
        self.quality_metrics_box = QTextEdit()
        self.quality_metrics_box.setReadOnly(True)
        self.quality_metrics_box.setMinimumHeight(170)
        self.quality_metrics_box.setStyleSheet(product_workspace_text_box_style())
        left.addWidget(self.quality_metrics_box)

        left.addWidget(self._quality_block_title("数据覆盖"))
        self.quality_coverage_box = QTextEdit()
        self.quality_coverage_box.setReadOnly(True)
        self.quality_coverage_box.setMinimumHeight(170)
        self.quality_coverage_box.setStyleSheet(product_workspace_text_box_style())
        left.addWidget(self.quality_coverage_box)

        right.addWidget(self._quality_block_title("限制说明"))
        self.quality_limit_box = QTextEdit()
        self.quality_limit_box.setReadOnly(True)
        self.quality_limit_box.setMinimumHeight(170)
        self.quality_limit_box.setStyleSheet(product_workspace_text_box_style())
        right.addWidget(self.quality_limit_box)

        right.addWidget(self._quality_block_title("建议动作"))
        self.quality_recommendation_box = QTextEdit()
        self.quality_recommendation_box.setReadOnly(True)
        self.quality_recommendation_box.setMinimumHeight(170)
        self.quality_recommendation_box.setStyleSheet(product_workspace_text_box_style())
        right.addWidget(self.quality_recommendation_box)

        body.addLayout(left, 1)
        body.addLayout(right, 1)
        layout.addLayout(body, 1)

        action_row = QHBoxLayout()
        action_row.addStretch()
        self.quality_rescan_btn = QPushButton("重新扫描数据")
        self.quality_rescan_btn.clicked.connect(self.scan_project_files)
        self.quality_legacy_btn = QPushButton("打开高级预处理")
        self.quality_legacy_btn.setProperty("secondary", "true")
        self.quality_legacy_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(self.LEGACY_PREPROCESS_TAB))
        action_row.addWidget(self.quality_legacy_btn)
        action_row.addWidget(self.quality_rescan_btn)
        layout.addLayout(action_row)
        return page

    def refresh(self) -> None:
        self._stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": self.project_id})
        self._files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": self.project_id})
        condition = self.bus.dispatch(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": self.project_id})
        self._condition = condition.data if condition.success and isinstance(condition.data, dict) else None
        self._render_summary()
        self._render_quality()
        self._render_station_table()
        self._render_file_table()

    def scan_project_files(self) -> None:
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("扫描中…")
        response = self.bus.dispatch(
            channels.PROJECT_SCAN_FILES,
            {
                "projectId": self.project_id,
                "metrics": ["ROTI", "AATR", "IAATR", "S4C", "DIXSG", "SIGMA_PHI_F"],
            },
        )
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("扫描项目数据")
        if not response.success:
            QMessageBox.critical(self, "扫描失败", response.error.message if response.error else "项目数据扫描失败")
            return
        summary = (response.data or {}).get("summary") or {}
        QMessageBox.information(
            self,
            "扫描完成",
            f"发现 {summary.get('stationCount', 0)} 个测站、{summary.get('fileCount', 0)} 个数据文件。",
        )
        self.refresh()

    def open_project_directory(self) -> None:
        directory = self._project_directory()
        if not directory.exists():
            QMessageBox.information(self, "目录不存在", f"暂未找到项目目录：\n{directory}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory.resolve())))

    def _render_summary(self) -> None:
        condition = self._condition or {}
        available_metrics = condition.get("available_metrics") or []
        limitations = condition.get("limitations") or []
        kind_counts: dict[str, int] = {}
        valid_count = 0
        for file_row in self._files:
            kind = str(file_row.get("kind") or "UNKNOWN")
            kind_counts[kind] = kind_counts.get(kind, 0) + 1
            if file_row.get("validation_status") == "VALID":
                valid_count += 1
        lines = [
            f"项目：{self.project_name}",
            f"数据条件：{condition.get('grade_label') or '未评估'} · {'可启动分析' if condition.get('can_run') else '暂不可分析'}",
            f"测站：{len(self._stations)} 个；文件：{len(self._files)} 个；有效文件：{valid_count} 个",
            "文件类型：" + ("、".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items())) or "暂无"),
            "可用指标：" + ("、".join(str(metric) for metric in available_metrics) or "暂无"),
        ]
        if limitations:
            lines.append("主要限制：" + "；".join(str(item) for item in limitations[:3]))
        self.summary_box.setPlainText("\n".join(lines))

    def _render_quality(self) -> None:
        if not hasattr(self, "quality_grade_value"):
            return
        condition = self._condition or {}
        valid_count = sum(1 for row in self._files if row.get("validation_status") == "VALID")
        invalid_count = sum(1 for row in self._files if row.get("validation_status") == "INVALID")
        obs_count = sum(1 for row in self._files if row.get("kind") == "OBS")
        kind_counts: dict[str, int] = {}
        for row in self._files:
            kind = str(row.get("kind") or "UNKNOWN")
            kind_counts[kind] = kind_counts.get(kind, 0) + 1

        grade = str(condition.get("grade_label") or "未评估")
        can_run = bool(condition.get("can_run"))
        self.quality_grade_value.setText(grade)
        self.quality_grade_value.setStyleSheet(
            f"font-size: 26px; font-weight: 900; color: {P.GREEN if can_run else P.RED}; background: transparent;"
        )
        self.quality_station_value.setText(str(condition.get("station_count") or len(self._stations)))
        self.quality_obs_value.setText(str(condition.get("valid_obs_file_count") or obs_count))
        self.quality_valid_value.setText(f"{valid_count} / {len(self._files)}")

        available_metrics = [str(item) for item in condition.get("available_metrics") or []]
        unavailable_metrics = condition.get("unavailable_metrics") or []
        unavailable_lines = []
        for item in unavailable_metrics[:6]:
            if isinstance(item, dict):
                unavailable_lines.append(f"- {item.get('metric') or '指标'}：{item.get('reason') or '暂不可用'}")
            else:
                unavailable_lines.append(f"- {item}")
        metric_lines = [
            "可用指标",
            "、".join(available_metrics) if available_metrics else "暂无可用指标",
            "",
            "暂不可用",
            "\n".join(unavailable_lines) if unavailable_lines else "无明确阻断项",
        ]
        self.quality_metrics_box.setPlainText("\n".join(metric_lines))

        systems = [str(item) for item in condition.get("systems") or []]
        sampling = condition.get("sampling_interval_sec")
        coverage_lines = [
            f"站点：{len(self._stations)} 个",
            f"文件：{len(self._files)} 个；有效：{valid_count}；无效：{invalid_count}",
            "文件类型：" + ("、".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items())) or "暂无"),
            "GNSS 系统：" + (" / ".join(systems) if systems else "未识别"),
            f"主采样间隔：{sampling} s" if sampling else "主采样间隔：未识别",
        ]
        self.quality_coverage_box.setPlainText("\n".join(coverage_lines))

        limitations = [str(item) for item in condition.get("limitations") or []]
        strengths = [str(item) for item in condition.get("strengths") or []]
        limit_lines = []
        if strengths:
            limit_lines.append("已满足")
            limit_lines.extend(f"- {item}" for item in strengths[:4])
            limit_lines.append("")
        limit_lines.append("需要注意")
        limit_lines.extend(f"- {item}" for item in limitations[:6])
        if not limitations:
            limit_lines.append("- 暂无主要限制。")
        self.quality_limit_box.setPlainText("\n".join(limit_lines))

        recommendations = [str(item) for item in condition.get("recommendations") or []]
        if not recommendations:
            recommendations = ["可先使用标准扰动分析，并在报告中保留数据条件说明。"]
        action_lines = [f"- {item}" for item in recommendations[:6]]
        if not can_run:
            action_lines.insert(0, "- 当前不建议启动分析，请先补齐观测文件或重新扫描项目。")
        self.quality_recommendation_box.setPlainText("\n".join(action_lines))

    def _render_station_table(self) -> None:
        self.station_table.setRowCount(len(self._stations))
        for row, station in enumerate(self._stations):
            coverage = station.get("time_coverage") or {}
            values = [
                station.get("station_code") or "—",
                self._number(station.get("latitude")),
                self._number(station.get("longitude")),
                self._number(station.get("height")),
                "、".join(str(item) for item in station.get("systems") or []) or "—",
                f"{coverage.get('start') or '—'} → {coverage.get('end') or '—'}",
                station.get("receiver_model") or "—",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col in {1, 2, 3}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.station_table.setItem(row, col, item)
        self.station_table.resizeColumnsToContents()

    def _render_file_table(self) -> None:
        self.file_table.setRowCount(len(self._files))
        for row, file_row in enumerate(self._files):
            path = str(file_row.get("file_path") or "")
            values = [
                file_row.get("kind") or "—",
                file_row.get("station_id") or "共享",
                file_row.get("file_date") or "—",
                file_row.get("validation_status") or "UNKNOWN",
                "是" if file_row.get("matched") else "否",
                file_row.get("file_name") or Path(path).name,
                self._compact_path(path),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 6:
                    item.setToolTip(path)
                self.file_table.setItem(row, col, item)
        self.file_table.resizeColumnsToContents()

    def _safe_list(self, channel: str, payload: dict) -> list[dict]:
        response = self.bus.dispatch(channel, payload)
        return response.data if response.success and isinstance(response.data, list) else []

    def _project_directory(self) -> Path:
        root = Path(str(self.project.get("root_path") or "workspace/projects"))
        candidate = root / self.project_id
        return candidate if candidate.exists() else root

    def _bind_data_page_project(self, page: DataUploadPage) -> None:
        if hasattr(page, "_load_tasks"):
            page._load_tasks()
        page.current_project_id = self.project_id
        page.current_task_id = None
        page.current_project_name = self.project_name
        combo = getattr(page, "_task_combo", None)
        if combo is None:
            return
        combo.blockSignals(True)
        for index in range(combo.count()):
            data = combo.itemData(index)
            if isinstance(data, dict) and str(data.get("id") or "") == self.project_id:
                combo.setCurrentIndex(index)
                break
        combo.blockSignals(False)

    def _quality_metric_card(self, title: str, value: str, note: str) -> tuple[QLabel, QFrame]:
        frame = QFrame()
        frame.setStyleSheet(
            f"""
            QFrame {{
                background: {P.PANEL};
                border: 1px solid {P.PANEL_BORDER};
                border-radius: {P.RADIUS_MD}px;
            }}
            QLabel {{
                background: transparent;
            }}
            """
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)
        title_label = QLabel(title)
        title_label.setStyleSheet(product_caption_style())
        value_label = QLabel(value)
        value_label.setStyleSheet(f"font-size: 26px; font-weight: 900; color: {P.TEXT}; background: transparent;")
        note_label = QLabel(note)
        note_label.setStyleSheet(f"font-size: 12px; color: {P.TEXT_MUTED}; background: transparent;")
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(note_label)
        return value_label, frame

    @staticmethod
    def _quality_block_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(product_section_label_style())
        return label

    @staticmethod
    def _number(value: object) -> str:
        try:
            return f"{float(value):.4g}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _compact_path(path: str, limit: int = 54) -> str:
        text = str(path or "").strip()
        if not text:
            return "—"
        if len(text) <= limit:
            return text
        tail = Path(text).name
        parent = Path(text).parent.name
        suffix = f"{parent}/{tail}" if parent else tail
        if len(suffix) >= limit - 4:
            suffix = suffix[-(limit - 4) :]
        return f"…/{suffix}"
