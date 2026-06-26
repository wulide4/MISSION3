from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.ui.theme import C


class EvidencePackageDialog(QDialog):
    """Read-only viewer/exporter for deterministic Evidence Packages."""

    def __init__(
        self,
        parent,
        package: dict[str, Any],
        validation_issues: list[str],
        *,
        default_dir: str | Path = "workspace/evidence_packages",
        default_filename: str = "evidence_package.json",
    ) -> None:
        super().__init__(parent)
        self.package = package
        self.validation_issues = validation_issues
        self.default_dir = Path(default_dir)
        self.default_filename = default_filename
        self.json_text = json.dumps(package, ensure_ascii=False, indent=2)

        self.setWindowTitle("证据包 · 当前事件")
        self.resize(820, 640)
        self.setMinimumSize(720, 520)
        self.setStyleSheet(
            f"""
            QDialog {{
                background: #111827;
                color: {C.TEXT_PRIMARY};
            }}
            QLabel {{
                color: {C.TEXT_PRIMARY};
                font-size: 13px;
            }}
            QTextEdit {{
                background: #0d1422;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #2d3a4f;
                border-radius: 10px;
                padding: 10px;
                font-size: 13px;
                selection-background-color: #2d75bd;
            }}
            QTabWidget::pane {{
                border: 1px solid #2d3a4f;
                border-radius: 10px;
                top: -1px;
            }}
            QTabBar::tab {{
                background: #182233;
                color: {C.TEXT_SECONDARY};
                padding: 8px 18px;
                border: 1px solid #2d3a4f;
                border-bottom: none;
                min-width: 88px;
            }}
            QTabBar::tab:selected {{
                background: #256fb8;
                color: white;
            }}
            QPushButton {{
                background: #1f2937;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #344052;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background: #273449;
            }}
            QPushButton[primary="true"] {{
                background: #2d8cff;
                border-color: #2d8cff;
                color: white;
            }}
            QFrame#SummaryCard {{
                background: #162033;
                border: 1px solid #2d3a4f;
                border-radius: 12px;
            }}
            """
        )
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        title = QLabel("Evidence Package 证据包")
        title.setStyleSheet(f"font-size: 20px; font-weight: 900; color: {C.TEXT_PRIMARY};")
        root.addWidget(title)

        description = QLabel("该窗口展示当前事件的确定性证据包，用于受控智能解读或报告辅助输入。")
        description.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")
        root.addWidget(description)

        root.addWidget(self._build_summary_card())

        tabs = QTabWidget()
        tabs.addTab(self._text_page(self._summary_text()), "摘要视图")
        tabs.addTab(self._json_page(), "JSON 视图")
        tabs.addTab(self._text_page(self._validation_text()), "校验结果")
        root.addWidget(tabs, 1)

        actions = QHBoxLayout()
        actions.addStretch()
        copy_btn = QPushButton("复制 JSON")
        copy_btn.clicked.connect(self._copy_json)
        export_btn = QPushButton("导出 JSON")
        export_btn.setProperty("primary", "true")
        export_btn.clicked.connect(self._export_json)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        actions.addWidget(copy_btn)
        actions.addWidget(export_btn)
        actions.addWidget(close_btn)
        root.addLayout(actions)

    def _build_summary_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("SummaryCard")
        layout = QGridLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setHorizontalSpacing(18)
        layout.setVerticalSpacing(8)

        event = self.package.get("event") or {}
        task = self.package.get("task") or {}
        provenance = self.package.get("provenance") or {}
        labels = [
            ("包类型", self._package_type_label()),
            ("事件类型", self._event_type_label(event.get("event_type"))),
            ("风险等级", str(event.get("risk_level") or "—")),
            ("可信度", self._percent(event.get("confidence"))),
            ("证据数量", str(len(self.package.get("evidence") or []))),
            ("校验状态", "通过" if not self.validation_issues else f"{len(self.validation_issues)} 个问题"),
            ("任务", str(task.get("task_name") or "—")),
            ("生成时间", str(provenance.get("generated_at") or "—")),
        ]
        for index, (name, value) in enumerate(labels):
            row = index // 2
            col = (index % 2) * 2
            key = QLabel(name)
            key.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
            val = QLabel(value)
            val.setWordWrap(True)
            val.setStyleSheet(f"color: {C.TEXT_PRIMARY}; font-size: 13px; font-weight: 800;")
            layout.addWidget(key, row, col)
            layout.addWidget(val, row, col + 1)
        return card

    def _json_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        text.setPlainText(self.json_text)
        layout.addWidget(text)
        return page

    def _text_page(self, content: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(content)
        layout.addWidget(text)
        return page

    def _summary_text(self) -> str:
        task = self.package.get("task") or {}
        event = self.package.get("event") or {}
        impact = self.package.get("observation_impact") or {}
        conclusion = self.package.get("deterministic_conclusion") or {}
        limitations = self.package.get("limitations") or []
        lines = [
            "任务名称",
            str(task.get("task_name") or "—"),
            "",
            "事件时间",
            f"{event.get('start_time') or '—'}—{event.get('end_time') or '—'}",
            "",
            "站点 / 成员站点",
            "、".join(str(item) for item in event.get("stations") or []) or "—",
            "",
            "风险与可信度",
            f"{event.get('risk_level') or '—'} · 可信度 {self._percent(event.get('confidence'))}",
            "",
            "触发指标",
            " / ".join(str(item) for item in event.get("trigger_metrics") or []) or "—",
            "",
            "确定性结论",
            str(conclusion.get("summary") or "—"),
            str(conclusion.get("regional_support") or ""),
            "",
            "证据项数量",
            str(len(self.package.get("evidence") or [])),
            "",
            "观测影响范围",
            str(impact.get("scope") or "—"),
            str(impact.get("statement") or ""),
            "",
            "主要限制说明",
        ]
        lines.extend(f"- {item}" for item in limitations[:6])
        return "\n".join(line for line in lines if line is not None)

    def _validation_text(self) -> str:
        if not self.validation_issues:
            return "校验通过。该证据包可作为受控智能解读和报告辅助的输入。"
        return "校验发现以下问题：\n\n" + "\n".join(f"- {item}" for item in self.validation_issues)

    def _copy_json(self) -> None:
        QGuiApplication.clipboard().setText(self.json_text)
        QMessageBox.information(self, "已复制", "证据包 JSON 已复制到剪贴板。")

    def _export_json(self) -> None:
        self.default_dir.mkdir(parents=True, exist_ok=True)
        default_path = self.default_dir / self.default_filename
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出证据包 JSON",
            str(default_path),
            "JSON 文件 (*.json)",
        )
        if not path:
            return
        try:
            Path(path).write_text(self.json_text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", f"证据包导出失败：{exc}")
            return
        QMessageBox.information(self, "导出完成", f"证据包已导出：\n{path}")

    def _package_type_label(self) -> str:
        return {"event": "事件级", "task": "任务级"}.get(str(self.package.get("package_type") or ""), "未知")

    @staticmethod
    def _event_type_label(value: Any) -> str:
        return {"station_event": "站点事件", "regional_event": "区域事件"}.get(str(value or ""), "—")

    @staticmethod
    def _percent(value: Any) -> str:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return "—"
        return f"{numeric:.0%}"


def evidence_package_filename(package: dict[str, Any]) -> str:
    task = package.get("task") or {}
    event = package.get("event") or {}
    task_name = str(task.get("task_name") or "task").split("·")[0].strip() or "task"
    event_type = "regional" if event.get("event_type") == "regional_event" else (
        str((event.get("stations") or ["station"])[0]) or "station"
    )
    start = str(event.get("start_time") or "event").replace(":", "")
    raw = f"event_{task_name}_{event_type}_{start}.json"
    return re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", raw)
