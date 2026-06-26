from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from isd.application import channels
from isd.application.risk_flags import derive_result_risk_flags
from isd.ui.project_shell.report_dialog import WorkspaceReportDialog
from isd.ui.project_shell.result_chart import ResultSparklineWidget
from isd.ui.project_shell.style import (
    apply_product_table_style,
    product_caption_style,
    product_dialog_stylesheet,
    product_section_label_style,
    product_title_style,
    product_workspace_text_box_style,
)


class WorkspaceResultDialog(QDialog):
    """Workspace-native result and report center."""

    def __init__(
        self,
        bus,
        project: dict,
        latest_task: dict | None = None,
        selected_event_type: str | None = None,
        selected_event: dict | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.bus = bus
        self.project = project
        self.latest_task = latest_task or {}
        self.selected_event_type = selected_event_type
        self.selected_event = selected_event or {}
        self.project_id = str(project.get("id") or "")
        self.project_name = str(project.get("name") or "未命名项目")
        self._results: list[dict] = []
        self._selected_result: dict | None = None

        self.setWindowTitle(f"成果中心 · {self.project_name}")
        self.resize(1260, 820)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self.setStyleSheet(product_dialog_stylesheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel(f"成果中心 · {self.project_name}")
        title.setStyleSheet(product_title_style())
        self.subtitle = QLabel("集中查看成果、趋势、质量标记，并生成项目报告或事件摘要。")
        self.subtitle.setStyleSheet(product_caption_style())
        title_box.addWidget(title)
        title_box.addWidget(self.subtitle)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("secondary", "true")
        self.refresh_btn.clicked.connect(self.refresh)
        self.report_btn = QPushButton("项目报告")
        self.report_btn.clicked.connect(lambda: self.open_report(event_summary=False))
        self.event_report_btn = QPushButton("事件摘要")
        self.event_report_btn.setProperty("secondary", "true")
        self.event_report_btn.setEnabled(bool(self.selected_event))
        self.event_report_btn.clicked.connect(lambda: self.open_report(event_summary=True))
        header.addLayout(title_box, 1)
        header.addWidget(self.refresh_btn)
        header.addWidget(self.report_btn)
        header.addWidget(self.event_report_btn)
        layout.addLayout(header)

        self.summary_box = QTextEdit()
        self.summary_box.setReadOnly(True)
        self.summary_box.setMaximumHeight(105)
        self.summary_box.setStyleSheet(product_workspace_text_box_style())
        layout.addWidget(self.summary_box)

        body = QHBoxLayout()
        body.setSpacing(12)

        left = QVBoxLayout()
        self.result_table = QTableWidget(0, 8)
        self.result_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.result_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.result_table.setHorizontalHeaderLabels(["指标", "测站", "系统", "最小值", "最大值", "均值", "缺失率", "结果ID"])
        self.result_table.horizontalHeader().setStretchLastSection(True)
        apply_product_table_style(self.result_table)
        self.result_table.itemSelectionChanged.connect(self._on_result_selected)
        result_label = QLabel("成果清单")
        result_label.setStyleSheet(product_section_label_style())
        left.addWidget(result_label)
        left.addWidget(self.result_table, 1)
        body.addLayout(left, 3)

        right = QVBoxLayout()
        detail_label = QLabel("成果解释")
        detail_label.setStyleSheet(product_section_label_style())
        right.addWidget(detail_label)
        self.chart = ResultSparklineWidget()
        self.chart.setMinimumHeight(210)
        right.addWidget(self.chart)
        self.detail_box = QTextEdit()
        self.detail_box.setReadOnly(True)
        self.detail_box.setStyleSheet(product_workspace_text_box_style())
        right.addWidget(self.detail_box, 1)
        self.tech_toggle = QPushButton("高级详情 ▸")
        self.tech_toggle.setProperty("secondary", "true")
        self.tech_toggle.setCheckable(True)
        self.tech_toggle.clicked.connect(self._toggle_technical_detail)
        right.addWidget(self.tech_toggle)
        self.technical_box = QTextEdit()
        self.technical_box.setReadOnly(True)
        self.technical_box.setMaximumHeight(86)
        self.technical_box.setStyleSheet(product_workspace_text_box_style())
        self.technical_box.hide()
        right.addWidget(self.technical_box)
        action_row = QHBoxLayout()
        self.export_btn = QPushButton("导出选中成果")
        self.export_btn.setProperty("secondary", "true")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_selected_result)
        action_row.addWidget(self.export_btn)
        action_row.addStretch()
        right.addLayout(action_row)
        body.addLayout(right, 2)

        layout.addLayout(body, 1)

    def refresh(self) -> None:
        payload = {"projectId": self.project_id}
        latest_task_id = str(self.latest_task.get("id") or "")
        if latest_task_id:
            payload["taskId"] = latest_task_id
        response = self.bus.dispatch(channels.RESULT_LIST, payload)
        self._results = response.data if response.success and isinstance(response.data, list) else []
        if not self._results and latest_task_id:
            fallback = self.bus.dispatch(channels.RESULT_LIST, {"projectId": self.project_id})
            self._results = fallback.data if fallback.success and isinstance(fallback.data, list) else []
        self._render_summary()
        self._render_table()

    def _render_summary(self) -> None:
        metrics: dict[str, int] = {}
        stations: set[str] = set()
        systems: set[str] = set()
        for result in self._results:
            metrics[str(result.get("metric") or "UNKNOWN")] = metrics.get(str(result.get("metric") or "UNKNOWN"), 0) + 1
            if result.get("station_id"):
                stations.add(str(result.get("station_id")))
            if result.get("system"):
                systems.add(str(result.get("system")))
        latest_text = self.latest_task.get("name") or self.latest_task.get("id") or "全部运行"
        lines = [
            f"项目：{self.project_name}",
            f"成果数量：{len(self._results)}；测站：{len(stations)}；系统：{self._join(sorted(systems)) or '—'}",
            "指标覆盖：" + ("、".join(f"{metric}×{count}" for metric, count in sorted(metrics.items())) or "暂无"),
            f"成果来源：{latest_text}",
        ]
        if self.selected_event:
            event_type = "区域事件" if self.selected_event_type == "regional" else "站点事件"
            lines.append(f"当前事件：{event_type}")
        self.summary_box.setPlainText("\n".join(lines))

    def _render_table(self) -> None:
        self.result_table.blockSignals(True)
        ordered = sorted(
            self._results,
            key=lambda row: (
                str(row.get("station_id") or ""),
                str(row.get("metric") or ""),
                str(row.get("system") or ""),
            ),
        )
        self.result_table.setRowCount(len(ordered))
        for row, result in enumerate(ordered):
            stats = result.get("stats") or {}
            result_id = str(result.get("id") or "")
            values = [
                result.get("metric") or "—",
                result.get("station_id") or "—",
                result.get("system") or "—",
                self._number(stats.get("min")),
                self._number(stats.get("max")),
                self._number(stats.get("mean")),
                self._percent(stats.get("missing_ratio")),
                result_id,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, result_id)
                if col in {3, 4, 5, 6}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == 7:
                    item.setToolTip(str(value))
                self.result_table.setItem(row, col, item)
        self.result_table.resizeColumnsToContents()
        self.result_table.setColumnHidden(7, True)
        self.result_table.blockSignals(False)
        if ordered:
            self.result_table.selectRow(0)
        else:
            self._render_empty_detail()

    def _on_result_selected(self) -> None:
        selected = self.result_table.selectedItems()
        if not selected:
            self._render_empty_detail()
            return
        result_id = str(selected[0].data(Qt.ItemDataRole.UserRole) or "")
        result = next((item for item in self._results if str(item.get("id") or "") == result_id), None)
        if not result:
            self._render_empty_detail()
            return
        self._selected_result = result
        self._render_detail(result)

    def _render_detail(self, result: dict) -> None:
        self.export_btn.setEnabled(True)
        values = self._load_series_values(result)
        self.chart.set_series(values, f"{result.get('metric') or '指标'} · {result.get('station_id') or '测站'}")
        stats = result.get("stats") or {}
        lines = [
            f"指标：{result.get('metric') or '—'}",
            f"测站：{result.get('station_id') or '—'}",
            f"系统：{result.get('system') or '—'}",
            f"处理链：{result.get('chain_level') or '—'}",
            f"采样模式：{result.get('sampling_mode') or '—'}",
            f"阈值来源：{result.get('threshold_source') or '—'}",
            f"参数来源：{self._compact(result.get('parameter_source_summary'))}",
            f"质量标记：{self._quality_labels(derive_result_risk_flags(result))}",
            "",
            "统计：",
            f"- 最小值：{self._number(stats.get('min'))}",
            f"- 最大值：{self._number(stats.get('max'))}",
            f"- 平均值：{self._number(stats.get('mean'))}",
            f"- P95：{self._number(stats.get('p95'))}",
            f"- 缺失率：{self._percent(stats.get('missing_ratio'))}",
            f"- 时序样本：{len(values)}",
        ]
        self.detail_box.setPlainText("\n".join(lines))
        self.technical_box.setPlainText(
            "\n".join(
                [
                    f"结果 ID：{result.get('id') or '—'}",
                    f"项目 ID：{self.project_id or '—'}",
                    f"结果来源：{self.latest_task.get('name') or '全部运行'}",
                ]
            )
        )

    def _render_empty_detail(self) -> None:
        self._selected_result = None
        self.export_btn.setEnabled(False)
        self.chart.clear()
        self.detail_box.setPlainText("当前项目暂无成果。")
        if hasattr(self, "technical_box"):
            self.technical_box.setPlainText("")

    def _toggle_technical_detail(self) -> None:
        visible = self.tech_toggle.isChecked()
        self.technical_box.setVisible(visible)
        self.tech_toggle.setText("高级详情 ▾" if visible else "高级详情 ▸")

    def export_selected_result(self) -> None:
        if not self._selected_result:
            QMessageBox.information(self, "未选择成果", "请先选择一个成果。")
            return
        default_path = self._default_export_path(self._selected_result)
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
                "projectId": self.project_id,
                "resultId": str(self._selected_result.get("id") or ""),
                "outputPath": output,
            },
        )
        if not response.success:
            QMessageBox.critical(self, "导出失败", response.error.message if response.error else "成果导出失败")
            return
        exported = str((response.data or {}).get("outputPath") or output)
        QMessageBox.information(self, "导出完成", f"成果已导出：\n{exported}")

    def open_report(self, event_summary: bool = False) -> None:
        if event_summary and not self.selected_event:
            QMessageBox.information(self, "未选择事件", "当前没有选中的事件，无法生成事件摘要。")
            return
        dialog = WorkspaceReportDialog(
            self.bus,
            self.project,
            latest_task=self.latest_task,
            selected_event_type=self.selected_event_type if event_summary else None,
            selected_event=self.selected_event if event_summary else None,
            parent=self,
        )
        dialog.exec()

    def _load_series_values(self, result: dict) -> list[float]:
        response = self.bus.dispatch(
            channels.RESULT_GET_SERIES,
            {"projectId": self.project_id, "resultId": str(result.get("id") or "")},
        )
        if not response.success or not isinstance(response.data, dict):
            return []
        return self._flatten_numeric(response.data.get("values"))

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
            if number == number and number not in {float("inf"), float("-inf")}:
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
    def _default_export_path(result: dict) -> Path:
        metric = str(result.get("metric") or "result")
        station = str(result.get("station_id") or "station")
        system = str(result.get("system") or "system")
        result_id = str(result.get("id") or "")[:8]
        stem = "_".join(part.replace(" ", "_") for part in [station, metric, system, result_id] if part)
        return Path("workspace") / "exports" / f"{stem}.parquet"

    @staticmethod
    def _number(value: object) -> str:
        try:
            return f"{float(value):.4g}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _percent(value: object) -> str:
        try:
            return f"{float(value):.0%}"
        except (TypeError, ValueError):
            return "—"

    @staticmethod
    def _compact(value: object, limit: int = 120) -> str:
        text = str(value or "—").strip() or "—"
        return text if len(text) <= limit else text[:limit] + "…"

    @staticmethod
    def _join(values: list[object]) -> str:
        return "、".join(str(item) for item in values if item)
