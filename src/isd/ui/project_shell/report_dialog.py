from __future__ import annotations

import html
import re
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.application.evidence_interpretation_service import EvidenceInterpretationService
from isd.application.evidence_package_service import EvidencePackageService
from isd.ui.theme import C


class WorkspaceReportDialog(QDialog):
    """Task-level report entry for the project workspace.

    The dialog only adapts report UI around the current project/task context.
    It keeps using the existing report service through CommandBus and does not
    change report generation, analysis or persistence behavior.
    """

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
        self._preview_html = ""
        self._results: list[dict] = []
        self._stations: list[dict] = []
        self._files: list[dict] = []
        self._station_events: list[dict] = []
        self._regional_events: list[dict] = []

        self.setWindowTitle(f"项目综合报告 · {self._project_name()}")
        self.resize(900, 680)
        self.setMinimumSize(760, 560)
        self._load_context()
        self._build_ui()
        self._load_results()
        self._refresh_summary()

    def _build_ui(self) -> None:
        self.setStyleSheet(
            f"""
            QDialog {{
                background: {C.BG_SURFACE};
                color: {C.TEXT_PRIMARY};
            }}
            QLabel {{
                color: {C.TEXT_PRIMARY};
                font-size: 13px;
            }}
            QLineEdit, QTextEdit, QListWidget {{
                background: {C.BG_BASE};
                color: {C.TEXT_PRIMARY};
                border: 1px solid {C.BORDER};
                border-radius: 6px;
                padding: 7px;
                selection-background-color: {C.ACCENT};
            }}
            QListWidget {{
                padding: 4px;
            }}
            QPushButton {{
                min-height: 32px;
                padding: 6px 14px;
                border-radius: 6px;
                border: 1px solid {C.ACCENT};
                background: {C.ACCENT};
                color: white;
                font-weight: 700;
            }}
            QPushButton[secondary="true"] {{
                background: {C.BG_BASE};
                color: {C.TEXT_PRIMARY};
                border: 1px solid {C.BORDER};
                font-weight: 600;
            }}
            QPushButton:disabled {{
                background: {C.BG_ELEVATED};
                color: {C.TEXT_MUTED};
                border-color: {C.BORDER};
            }}
            QCheckBox {{
                color: {C.TEXT_SECONDARY};
                font-size: 13px;
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel(f"项目综合报告 · {self._project_name()}")
        title.setStyleSheet(f"font-size: 21px; font-weight: 800; color: {C.TEXT_PRIMARY};")
        layout.addWidget(title)

        hint = QLabel(
            "报告将自动汇总当前任务的最新分析结果，包括数据概况、风险事件、区域扰动、关键证据和参数信息。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {C.TEXT_SECONDARY}; line-height: 150%;")
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 2px;
            }}
            QScrollBar::handle:vertical {{
                background: {C.BORDER_LIGHT};
                border-radius: 4px;
                min-height: 28px;
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 6, 0)
        content_layout.setSpacing(12)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        self.no_result_notice = QLabel("当前任务暂无可生成报告的分析结果。\n请先添加数据并完成一次分析。")
        self.no_result_notice.setWordWrap(True)
        self.no_result_notice.setStyleSheet(
            f"background: {C.BG_BASE}; color: {C.TEXT_SECONDARY}; "
            f"border: 1px solid {C.BORDER}; border-radius: 8px; padding: 12px;"
        )
        content_layout.addWidget(self.no_result_notice)

        summary_card = self._card()
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(14, 12, 14, 12)
        summary_layout.setSpacing(8)
        summary_layout.addWidget(self._section_title("任务摘要"))
        self.object_grid = QGridLayout()
        self.object_grid.setHorizontalSpacing(28)
        self.object_grid.setVerticalSpacing(8)
        summary_layout.addLayout(self.object_grid)
        content_layout.addWidget(summary_card)

        report_content_card = self._card()
        report_content_layout = QVBoxLayout(report_content_card)
        report_content_layout.setContentsMargins(14, 12, 14, 12)
        report_content_layout.setSpacing(8)
        report_content_layout.addWidget(self._section_title("报告内容"))
        self.report_content_checks: list[QCheckBox] = []
        for text in ["分析概况", "数据质量摘要", "风险事件摘要", "区域事件摘要", "参数快照", "关键证据摘要"]:
            check = QCheckBox(text)
            check.setChecked(True)
            check.setEnabled(False)
            check.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
            self.report_content_checks.append(check)
            report_content_layout.addWidget(check)
        self.include_interpretation = QCheckBox("证据约束解读")
        self.include_interpretation.setChecked(bool(self.selected_event))
        self.include_interpretation.setEnabled(bool(self.selected_event))
        self.include_interpretation.setToolTip(
            "基于当前选中事件的 Evidence Package 生成；不参与风险等级和事件结论判定。"
            if self.selected_event
            else "选择事件后可将证据约束解读写入事件报告。"
        )
        self.include_interpretation.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        report_content_layout.addWidget(self.include_interpretation)
        content_layout.addWidget(report_content_card)

        output_card = self._card()
        output_layout = QVBoxLayout(output_card)
        output_layout.setContentsMargins(14, 12, 14, 12)
        output_layout.setSpacing(8)
        output_layout.addWidget(self._section_title("输出设置"))
        self.title_edit = QLineEdit(self._default_title())
        self.output_edit = QLineEdit(str(self._default_output_path()))
        self.browse_btn = QPushButton("选择路径")
        self.browse_btn.setProperty("secondary", "true")
        self.browse_btn.clicked.connect(self._browse_output)
        output_layout.addWidget(self._field("报告标题", self.title_edit))
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.browse_btn)
        output_layout.addWidget(self._field("输出路径", output_row))
        content_layout.addWidget(output_card)

        self.advanced_toggle = QPushButton("高级设置 ▸")
        self.advanced_toggle.setProperty("secondary", "true")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.clicked.connect(self._toggle_advanced)
        content_layout.addWidget(self.advanced_toggle)

        self.advanced_panel = QFrame()
        self.advanced_panel.setObjectName("ReportAdvancedPanel")
        self.advanced_panel.setStyleSheet(
            f"QFrame#ReportAdvancedPanel {{ background: {C.BG_BASE}; border: 1px solid {C.BORDER}; border-radius: 8px; }}"
        )
        advanced_layout = QVBoxLayout(self.advanced_panel)
        advanced_layout.setContentsMargins(12, 10, 12, 12)
        advanced_layout.setSpacing(8)

        self.reload_btn = QPushButton("重新读取结果")
        self.reload_btn.setProperty("secondary", "true")
        self.reload_btn.clicked.connect(self._load_results)
        self.select_all_btn = QPushButton("全选结果")
        self.select_all_btn.setProperty("secondary", "true")
        self.select_all_btn.clicked.connect(self._select_all_results)
        advanced_action_row = QHBoxLayout()
        advanced_action_row.addWidget(QLabel("手动选择参与报告的结果"))
        advanced_action_row.addStretch()
        advanced_action_row.addWidget(self.reload_btn)
        advanced_action_row.addWidget(self.select_all_btn)
        advanced_layout.addLayout(advanced_action_row)

        self.result_list = QListWidget()
        self.result_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.result_list.itemSelectionChanged.connect(self._update_state)
        self.result_list.setMinimumHeight(110)
        advanced_layout.addWidget(self.result_list)

        self.template_edit = QLineEdit("项目综合报告模板")
        self.include_stats = QCheckBox("包含统计摘要")
        self.include_stats.setChecked(True)
        self.include_params = QCheckBox("包含参数快照")
        self.include_params.setChecked(True)
        self.open_after_export = QCheckBox("导出后打开文件")
        self.open_after_export.setChecked(True)
        advanced_layout.addWidget(self._field("模板名称", self.template_edit))
        advanced_layout.addWidget(self.include_stats)
        advanced_layout.addWidget(self.include_params)
        advanced_layout.addWidget(self.open_after_export)
        self.advanced_panel.hide()
        content_layout.addWidget(self.advanced_panel)

        preview_card = self._card()
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(14, 12, 14, 12)
        preview_layout.setSpacing(8)
        preview_layout.addWidget(self._section_title("报告预览"))
        self.preview_box = QTextEdit()
        self.preview_box.setReadOnly(True)
        self.preview_box.setMinimumHeight(150)
        self.preview_box.setMaximumHeight(210)
        self.preview_box.setHtml(self._placeholder_preview_html())
        preview_layout.addWidget(self.preview_box)
        content_layout.addWidget(preview_card)
        content_layout.addStretch()

        self.state_hint = QLabel("正在读取当前任务结果…")
        self.state_hint.setStyleSheet(f"color: {C.TEXT_SECONDARY};")
        layout.addWidget(self.state_hint)

        action_row = QHBoxLayout()
        action_row.addStretch()
        self.open_task_btn = QPushButton("打开任务")
        self.open_task_btn.setProperty("secondary", "true")
        self.open_task_btn.clicked.connect(self.accept)
        self.preview_btn = QPushButton("预览报告")
        self.preview_btn.setProperty("secondary", "true")
        self.preview_btn.clicked.connect(self.preview)
        self.export_btn = QPushButton("导出报告")
        self.export_btn.clicked.connect(self.export)
        self.close_btn = QPushButton("关闭")
        self.close_btn.setProperty("secondary", "true")
        self.close_btn.clicked.connect(self.accept)
        action_row.addWidget(self.open_task_btn)
        action_row.addWidget(self.preview_btn)
        action_row.addWidget(self.export_btn)
        action_row.addWidget(self.close_btn)
        layout.addLayout(action_row)

    def _load_context(self) -> None:
        project_id = self._project_id()
        task_id = self._latest_task_id()
        self._stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        self._files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": project_id})
        event_payload = {"projectId": project_id}
        if task_id:
            event_payload["taskId"] = task_id
        self._station_events = self._safe_list(channels.RISK_EVENT_LIST, event_payload)
        self._regional_events = self._safe_list(channels.REGIONAL_EVENT_LIST, event_payload)

    def _load_results(self) -> None:
        project_id = self._project_id()
        latest_task_id = self._latest_task_id()
        payload = {"projectId": project_id}
        if latest_task_id:
            payload["taskId"] = latest_task_id

        response = self.bus.dispatch(channels.RESULT_LIST, payload)
        rows = response.data if response.success and isinstance(response.data, list) else []
        if not rows and latest_task_id:
            fallback = self.bus.dispatch(channels.RESULT_LIST, {"projectId": project_id})
            rows = fallback.data if fallback.success and isinstance(fallback.data, list) else []

        self._results = rows
        self.result_list.clear()
        for row in rows:
            item = QListWidgetItem(self._result_label(row))
            item.setData(Qt.ItemDataRole.UserRole, str(row.get("id") or ""))
            self.result_list.addItem(item)
            item.setSelected(True)
        self._update_state()
        self._refresh_summary()

    def _select_all_results(self) -> None:
        for row in range(self.result_list.count()):
            self.result_list.item(row).setSelected(True)
        self._update_state()

    def _browse_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "选择报告输出路径",
            self.output_edit.text(),
            "HTML 报告 (*.html);;PDF 报告 (*.pdf);;文本报告 (*.txt)",
        )
        if path:
            self.output_edit.setText(path)

    def preview(self) -> None:
        if not self._selected_result_ids():
            QMessageBox.information(self, "暂无可预览结果", "当前任务暂无可生成报告的分析结果。")
            return
        response = self.bus.dispatch(channels.REPORT_PREVIEW, self._payload())
        if not response.success:
            QMessageBox.critical(
                self,
                "预览失败",
                response.error.message if response.error else "无法生成预览",
            )
            return
        data = response.data or {}
        self._preview_html = self._render_preview_html(data)
        self.preview_box.setHtml(self._preview_html)
        self.state_hint.setText(f"预览已生成：{len(self._selected_result_ids())} 个结果参与报告。")

    def export(self) -> None:
        if not self._selected_result_ids():
            QMessageBox.information(self, "暂无可导出结果", "当前任务暂无可生成报告的分析结果。")
            return
        output = self.output_edit.text().strip()
        if not output:
            QMessageBox.warning(self, "缺少输出路径", "请先设置报告输出路径。")
            return
        payload = self._payload()
        payload["outputPath"] = output
        response = self.bus.dispatch(channels.REPORT_EXPORT, payload)
        if not response.success:
            QMessageBox.critical(
                self,
                "导出失败",
                response.error.message if response.error else "无法导出报告",
            )
            return

        exported = str((response.data or {}).get("outputPath") or output)
        warning = (response.data or {}).get("warning")
        interpretation_warning = self._inject_interpretation_into_export(exported)
        message = f"报告已导出：\n{exported}"
        if warning:
            message += f"\n\n提示：{warning}"
        if interpretation_warning:
            message += f"\n\n提示：{interpretation_warning}"
        QMessageBox.information(self, "导出完成", message)
        if self.open_after_export.isChecked():
            webbrowser.open(str(Path(exported).resolve()))

    def _payload(self) -> dict:
        return {
            "projectId": self._project_id(),
            "templateId": self._template_id(),
            "resultIds": self._selected_result_ids(),
            "options": self._build_options(),
        }

    def _build_options(self) -> dict:
        options = {
            "title": self.title_edit.text().strip() or self._default_title(),
            "includeStats": self.include_stats.isChecked(),
            "includeParameterSnapshot": self.include_params.isChecked(),
            "includeParams": self.include_params.isChecked(),
            "workspaceReport": True,
            "taskId": self._latest_task_id() or None,
            "taskName": self._task_name(),
        }
        if self.selected_event:
            options["selectedEventId"] = self.selected_event.get("id")
            options["selectedEventType"] = self.selected_event_type
            options["selectedEventSummary"] = self.selected_event.get("summary")
        options["includeEvidenceInterpretation"] = (
            bool(getattr(self, "include_interpretation", None))
            and self.include_interpretation.isChecked()
            and bool(self.selected_event)
        )
        return options

    def _selected_result_ids(self) -> list[str]:
        return [
            str(item.data(Qt.ItemDataRole.UserRole) or "")
            for item in self.result_list.selectedItems()
            if item.data(Qt.ItemDataRole.UserRole)
        ]

    def _update_state(self) -> None:
        selected = len(self._selected_result_ids())
        total = self.result_list.count()
        if total:
            self.state_hint.setText(f"已自动选择当前任务的 {selected}/{total} 个分析结果。")
        else:
            self.state_hint.setText("当前任务暂无可生成报告的分析结果。")

    def _refresh_summary(self) -> None:
        if not hasattr(self, "object_grid"):
            return
        self._clear_grid(self.object_grid)
        status = self._status_label(str(self.latest_task.get("status") or ("READY" if self._files else "EMPTY")))
        values = [
            ("当前任务", self._task_name()),
            ("分析状态", status),
            ("站点", str(len(self._stations))),
            ("结果", str(len(self._results))),
            ("站点事件", str(len(self._station_events))),
            ("区域事件", str(len(self._regional_events))),
        ]
        for index, (label, value) in enumerate(values):
            row = index // 2
            col = (index % 2) * 2
            self.object_grid.addWidget(self._muted_label(label), row, col)
            self.object_grid.addWidget(self._value_label(value), row, col + 1)
        has_results = bool(self._results)
        self.no_result_notice.setVisible(not has_results)
        self.preview_btn.setVisible(has_results)
        self.export_btn.setVisible(has_results)
        self.open_task_btn.setVisible(not has_results)
        self.advanced_toggle.setVisible(has_results)
        if not has_results:
            self.advanced_panel.hide()
            self.advanced_toggle.setChecked(False)
            self.advanced_toggle.setText("高级设置 ▸")
            self.preview_box.setHtml(self._no_result_preview_html())

    def _render_preview_html(self, data: dict) -> str:
        title = html.escape(self.title_edit.text().strip() or self._default_title())
        conclusion = self._conclusion_text()
        highest_risk = self._highest_risk_label()
        confidence = self._average_confidence_text()
        station_count = len(self._stations)
        station_event_count = len(self._station_events)
        regional_event_count = len(self._regional_events)
        key_note = (
            "未形成区域级扰动，报告将重点呈现站点级关注事件和指标证据。"
            if regional_event_count == 0
            else "已识别区域级扰动事件，报告将纳入区域事件摘要和成员站点信息。"
        )
        service_summary = data.get("summary") or {}
        result_count = service_summary.get("resultCount", len(self._selected_result_ids()))
        return f"""
        <div style="font-family:'Microsoft YaHei',sans-serif; color:#e8edf7; line-height:1.65;">
          <h2 style="margin:0 0 10px 0; color:#68d8ff;">{title}</h2>
          <div style="background:#101826; border:1px solid #283650; border-radius:8px; padding:12px;">
            <b>当前结论</b><br/>
            {html.escape(conclusion)}
          </div>
          <div style="margin-top:12px;">
            <b>报告摘要</b><br/>
            站点数：{station_count}<br/>
            参与结果：{html.escape(str(result_count))}<br/>
            站点事件数：{station_event_count}<br/>
            区域事件数：{regional_event_count}<br/>
            最高风险：{html.escape(highest_risk)}<br/>
            平均可信度：{html.escape(confidence)}
          </div>
          <div style="margin-top:12px; color:#9fb0c8;">
            <b>关键说明</b><br/>
            {html.escape(key_note)}
          </div>
          {self._render_event_context_html()}
          {self._render_interpretation_html()}
        </div>
        """

    def _render_event_context_html(self) -> str:
        if not self.selected_event:
            return ""
        event = self.selected_event
        event_type = "区域事件" if self.selected_event_type == "regional" else "站点事件"
        risk = self._risk_label(event.get("risk_level") or (event.get("assessment") or {}).get("risk_level"))
        start = self._short_time(event.get("start_at"))
        end = self._short_time(event.get("end_at"))
        summary = event.get("summary") or "当前摘要聚焦工作区中选中的扰动事件。"
        return (
            "<div style='background:#121f34; border:1px solid #355070; border-radius:8px; "
            "padding:10px; margin:12px 0 0 0;'>"
            f"<b style='color:#68d8ff;'>当前选中{event_type}</b><br/>"
            f"等级：{html.escape(str(risk))}；时段：{html.escape(start)}—{html.escape(end)}<br/>"
            f"{html.escape(str(summary))}"
            "</div>"
        )

    def _render_interpretation_html(self) -> str:
        if not self.selected_event or not getattr(self, "include_interpretation", None):
            return ""
        if not self.include_interpretation.isChecked():
            return ""
        summary = self._build_interpretation_summary()
        if not summary.get("valid"):
            self.state_hint.setText(summary.get("message") or "证据约束解读未通过校验，已跳过写入。")
            return ""
        text = html.escape(str(summary.get("text") or "")).replace("\n", "<br/>")
        return (
            "<div style='background:#101826; border:1px solid #355070; border-radius:8px; "
            "padding:12px; margin:12px 0 0 0;'>"
            "<h3 style='margin:0 0 8px 0; color:#68d8ff;'>证据约束解读</h3>"
            "<div style='color:#9fb0c8; margin-bottom:8px;'>"
            "该部分由当前事件的 Evidence Package 约束生成，仅用于辅助解释确定性分析结果，"
            "不参与风险等级和事件结论判定。"
            "</div>"
            f"<div>{text}</div>"
            "</div>"
        )

    def _build_interpretation_summary(self) -> dict:
        if not self.selected_event:
            return {"valid": False, "message": "当前未选择事件，已跳过证据约束解读。"}
        event_id = str(self.selected_event.get("id") or "")
        if not event_id:
            return {"valid": False, "message": "当前事件缺少可用事件标识，已跳过证据约束解读。"}
        try:
            package_service = EvidencePackageService(self.bus)
            package = package_service.build_event_package(
                self._project_id(),
                event_id,
                self.selected_event_type or "station_event",
                task_id=self._latest_task_id() or None,
            )
            issues = package_service.validate_evidence_package(package)
            return EvidenceInterpretationService().build_output_summary(package, issues)
        except Exception as exc:  # noqa: BLE001
            return {"valid": False, "message": f"证据约束解读生成失败，已跳过写入：{exc}"}

    def _inject_interpretation_into_export(self, exported: str) -> str:
        if not self.selected_event or not getattr(self, "include_interpretation", None):
            return ""
        if not self.include_interpretation.isChecked():
            return ""
        path = Path(exported)
        suffix = path.suffix.lower()
        summary = self._build_interpretation_summary()
        if not summary.get("valid"):
            return "证据约束解读未通过校验，已跳过写入。"
        try:
            if suffix == ".html":
                section = self._render_interpretation_html()
                text = path.read_text(encoding="utf-8")
                marker = "</body>"
                if marker in text:
                    text = text.replace(marker, f"{section}\n{marker}", 1)
                else:
                    text = f"{text}\n{section}"
                path.write_text(text, encoding="utf-8")
            elif suffix == ".txt":
                text = path.read_text(encoding="utf-8")
                text = f"{text.rstrip()}\n\n{summary.get('text') or ''}\n"
                path.write_text(text, encoding="utf-8")
            else:
                return "证据约束解读目前仅自动写入 HTML / TXT 报告，已跳过该文件格式。"
        except Exception as exc:  # noqa: BLE001
            return f"证据约束解读写入失败：{exc}"
        return ""

    def _result_label(self, row: dict) -> str:
        metric = row.get("metric") or "指标"
        station = row.get("station_id") or row.get("station") or "全站"
        system = row.get("system") or "综合"
        created = self._short_datetime(row.get("created_at") or row.get("updated_at"))
        suffix = f" · {created}" if created else ""
        return f"{metric} · {station} · {system}{suffix}"

    def _default_title(self) -> str:
        project_name = self._project_name()
        if self.selected_event:
            return f"{project_name} 电离层扰动事件摘要"
        return f"{project_name} 电离层扰动监测分析报告"

    def _default_output_path(self) -> Path:
        safe_name = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", self._project_name()).strip("_") or self._project_id()
        suffix = "事件摘要" if self.selected_event else "项目报告"
        return Path("workspace") / "reports" / f"{safe_name}_{suffix}.html"

    def _placeholder_preview_html(self) -> str:
        return (
            f"<div style='font-family:Microsoft YaHei; color:{C.TEXT_SECONDARY}; padding:12px;'>"
            "点击“预览报告”后将在此显示报告摘要。"
            "</div>"
        )

    def _no_result_preview_html(self) -> str:
        return (
            f"<div style='font-family:Microsoft YaHei; color:{C.TEXT_SECONDARY}; padding:12px; line-height:1.7;'>"
            "<b style='color:#e8edf7;'>暂无可生成报告的结果</b><br/>"
            "请先添加数据并完成一次分析。完成后，这里会展示报告摘要预览。"
            "</div>"
        )

    def _toggle_advanced(self) -> None:
        visible = self.advanced_toggle.isChecked()
        self.advanced_panel.setVisible(visible)
        self.advanced_toggle.setText("高级设置 ▾" if visible else "高级设置 ▸")

    def _section_title(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {C.TEXT_PRIMARY}; margin-top: 4px;")
        return label

    def _card(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("ReportCard")
        frame.setStyleSheet(
            f"QFrame#ReportCard {{ background: {C.BG_ELEVATED}; border: 1px solid {C.BORDER}; border-radius: 8px; }}"
        )
        return frame

    def _field(self, label: str, widget_or_layout) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet("QFrame { border: none; background: transparent; }")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self._muted_label(label))
        if isinstance(widget_or_layout, QHBoxLayout):
            layout.addLayout(widget_or_layout)
        else:
            layout.addWidget(widget_or_layout)
        return frame

    def _muted_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {C.TEXT_MUTED}; font-size: 12px;")
        return label

    def _value_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {C.TEXT_PRIMARY}; font-size: 13px; font-weight: 700;")
        return label

    @staticmethod
    def _clear_grid(grid: QGridLayout) -> None:
        while grid.count():
            item = grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _template_id(self) -> str:
        visible_name = self.template_edit.text().strip()
        if not visible_name or visible_name == "项目综合报告模板":
            return "default_template"
        return visible_name

    def _conclusion_text(self) -> str:
        if self._regional_events:
            return f"发现 {len(self._regional_events)} 个区域级扰动事件。"
        if self._station_events:
            return f"未形成区域级扰动，发现 {len(self._station_events)} 个站点级关注事件。"
        return "当前任务未发现明显扰动事件。"

    def _highest_risk_label(self) -> str:
        risks = [
            event.get("risk_level") or (event.get("assessment") or {}).get("risk_level")
            for event in [*self._station_events, *self._regional_events]
        ]
        order = {"CRITICAL": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "NORMAL": 1}
        risk = max((r for r in risks if r), key=lambda r: order.get(str(r).upper(), 0), default="NORMAL")
        return self._risk_label(risk)

    def _average_confidence_text(self) -> str:
        values: list[float] = []
        for event in [*self._station_events, *self._regional_events]:
            value = event.get("confidence")
            if value is None:
                value = (event.get("assessment") or {}).get("confidence")
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            values.append(number)
        if not values:
            return "—"
        average = sum(values) / len(values)
        if average <= 1:
            average *= 100
        return f"{average:.0f}%"

    def _safe_list(self, channel: str, payload: dict) -> list[dict]:
        try:
            response = self.bus.dispatch(channel, payload)
        except Exception:
            return []
        return response.data if response.success and isinstance(response.data, list) else []

    def _latest_task_id(self) -> str:
        return str(self.latest_task.get("id") or "")

    def _task_name(self) -> str:
        return str(self.latest_task.get("name") or self._project_name())

    def _project_id(self) -> str:
        return str(self.project.get("id") or "")

    def _project_name(self) -> str:
        return str(self.project.get("name") or "未命名任务")

    @staticmethod
    def _status_label(status: str) -> str:
        labels = {
            "EMPTY": "待添加数据",
            "READY": "可分析",
            "PENDING": "等待中",
            "RUNNING": "运行中",
            "COMPLETED": "已完成",
            "FAILED": "异常",
            "CANCELLED": "已取消",
        }
        return labels.get(str(status or "").upper(), str(status or "未知"))

    @staticmethod
    def _risk_label(risk: object) -> str:
        labels = {
            "CRITICAL": "极高风险",
            "HIGH": "高风险",
            "MEDIUM": "中风险",
            "LOW": "低风险",
            "NORMAL": "正常",
        }
        return labels.get(str(risk or "").upper(), str(risk or "—"))

    @staticmethod
    def _short_datetime(value: object) -> str:
        text = str(value or "")
        if not text:
            return ""
        text = text.replace("T", " ").replace("Z", "")
        return text[:16]

    @staticmethod
    def _short_time(value: object) -> str:
        text = str(value or "")
        if not text:
            return "—"
        text = text.replace("T", " ").replace("Z", "")
        if " " in text:
            return text.split(" ", 1)[1][:5]
        return text[:5]
