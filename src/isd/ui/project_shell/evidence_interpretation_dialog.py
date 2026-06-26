from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from isd.application.evidence_interpretation_service import EvidenceInterpretationService
from isd.application.agent_config_service import agent_config_from_settings
from isd.application.agent_adapter import ExternalAgentAdapter
from isd.application import channels
from isd.ui.project_shell.evidence_package_dialog import EvidencePackageDialog, evidence_package_filename
from isd.ui.theme import C


class _AgentInterpretationWorker(QObject):
    finished = Signal(dict)

    def __init__(self, package: dict[str, Any], package_issues: list[str], agent_config, question_id: str | None) -> None:
        super().__init__()
        self.package = package
        self.package_issues = package_issues
        self.agent_config = agent_config
        self.question_id = question_id

    def run(self) -> None:
        result = EvidenceInterpretationService().interpret_package_with_agent(
            self.package,
            self.package_issues,
            use_agent=True,
            agent_config=self.agent_config,
            question_ids=[self.question_id] if self.question_id else None,
        )
        self.finished.emit(result)


class EvidenceInterpretationDialog(QDialog):
    """Controlled deterministic interpretation dialog.

    This dialog displays template-based interpretation results generated from
    an Evidence Package. It does not call any model or external service.
    """

    def __init__(
        self,
        parent,
        package: dict[str, Any],
        package_issues: list[str],
        interpretation: dict[str, Any],
        bus=None,
    ) -> None:
        super().__init__(parent)
        self.bus = bus
        self.package = package
        self.package_issues = package_issues
        self.local_interpretation = interpretation
        self.interpretation = interpretation
        self.answers: list[dict[str, Any]] = list(interpretation.get("answers") or [])
        self._agent_thread: QThread | None = None
        self._agent_worker: _AgentInterpretationWorker | None = None
        self._ignore_agent_result = False

        self.setWindowTitle("智能解读 · 当前事件")
        self.resize(900, 650)
        self.setMinimumSize(760, 540)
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
            QListWidget {{
                background: #121b2b;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #263247;
                border-radius: 10px;
                padding: 6px;
                outline: none;
            }}
            QListWidget::item {{
                padding: 9px 10px;
                border-radius: 6px;
                margin: 1px 2px;
                border-bottom: 1px solid #202c3e;
                color: {C.TEXT_SECONDARY};
            }}
            QListWidget::item:selected {{
                background: #1a2a40;
                border-left: 3px solid #2d8cff;
                color: white;
            }}
            QTextEdit {{
                background: #0d1422;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #2d3a4f;
                border-radius: 10px;
                padding: 12px;
                font-size: 14px;
                selection-background-color: #2d75bd;
            }}
            QScrollArea {{
                background: transparent;
                border: none;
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
            QPushButton[secondary="true"] {{
                background: #172235;
                border-color: #31425b;
                color: {C.TEXT_SECONDARY};
            }}
            QPushButton[mode="true"] {{
                padding: 7px 12px;
                border-radius: 15px;
                background: #172235;
                color: {C.TEXT_SECONDARY};
            }}
            QPushButton[mode="true"][active="true"] {{
                background: #203f63;
                border-color: #2d8cff;
                color: white;
            }}
            QPushButton:disabled {{
                color: #6f7d91;
                background: #182233;
                border-color: #273449;
            }}
            QProgressBar {{
                min-height: 6px;
                max-height: 6px;
                border: none;
                border-radius: 3px;
                background: #0d1422;
            }}
            QProgressBar::chunk {{
                border-radius: 3px;
                background: #2d8cff;
            }}
            QFrame#NoticeCard {{
                background: #172033;
                border: 1px solid #28364d;
                border-radius: 10px;
            }}
            QFrame#AnswerCard {{
                background: #162033;
                border: 1px solid #26364d;
                border-radius: 12px;
            }}
            QLabel#CardTitle {{
                color: #9fb3ce;
                font-size: 12px;
                font-weight: 800;
            }}
            QLabel#CardBody {{
                color: {C.TEXT_PRIMARY};
                font-size: 14px;
                line-height: 1.45;
            }}
            QLabel#StatusBadge {{
                background: #132238;
                color: #b8d8ff;
                border: 1px solid #2f5682;
                border-radius: 12px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 800;
            }}
            QPushButton[evidence="true"] {{
                padding: 4px 9px;
                border-radius: 13px;
                background: #20304a;
                border: 1px solid #3a5f8d;
                color: #b8d8ff;
                font-size: 12px;
            }}
            QPushButton[evidence="true"]:hover {{
                background: #2d75bd;
                color: white;
            }}
            """
        )
        self.current_answer_text = ""
        self._build_ui()
        self._load_questions()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        title = QLabel("智能解读 · 当前事件")
        title.setStyleSheet(f"font-size: 20px; font-weight: 900; color: {C.TEXT_PRIMARY};")
        root.addWidget(title)

        notice = QFrame()
        notice.setObjectName("NoticeCard")
        notice_layout = QVBoxLayout(notice)
        notice_layout.setContentsMargins(12, 8, 12, 8)
        notice_layout.setSpacing(7)
        self.notice_text = QLabel()
        self.notice_text.setWordWrap(True)
        self.notice_text.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        notice_layout.addWidget(self.notice_text)
        mode_row = QHBoxLayout()
        mode_title = QLabel("解读方式：")
        mode_title.setStyleSheet(f"color: {C.TEXT_MUTED}; font-size: 12px;")
        self.local_mode_btn = QPushButton("本地证据解读")
        self.local_mode_btn.setProperty("mode", "true")
        self.local_mode_btn.clicked.connect(self._show_local_interpretation)
        self.cloud_btn = QPushButton("生成云端增强解读")
        self.cloud_btn.setProperty("primary", "true")
        self.cloud_btn.setEnabled(not bool(self.package_issues))
        self.cloud_btn.clicked.connect(self._start_agent_interpretation)
        self.cancel_cloud_btn = QPushButton("取消显示结果")
        self.cancel_cloud_btn.setProperty("secondary", "true")
        self.cancel_cloud_btn.clicked.connect(self._cancel_agent_interpretation)
        self.cancel_cloud_btn.hide()
        self.mode_label = QLabel("")
        self.mode_label.setObjectName("StatusBadge")
        mode_row.addWidget(mode_title)
        mode_row.addWidget(self.local_mode_btn)
        mode_row.addWidget(self.cloud_btn)
        mode_row.addWidget(self.cancel_cloud_btn)
        mode_row.addStretch()
        mode_row.addWidget(self.mode_label)
        notice_layout.addLayout(mode_row)
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.hide()
        notice_layout.addWidget(self.loading_bar)
        root.addWidget(notice)
        self._update_notice()

        body = QHBoxLayout()
        body.setSpacing(12)
        self.question_list = QListWidget()
        self.question_list.setFixedWidth(270)
        self.question_list.currentRowChanged.connect(self._show_answer)
        body.addWidget(self.question_list)

        self.answer_scroll = QScrollArea()
        self.answer_scroll.setWidgetResizable(True)
        self.answer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.answer_container = QWidget()
        self.answer_layout = QVBoxLayout(self.answer_container)
        self.answer_layout.setContentsMargins(0, 0, 0, 0)
        self.answer_layout.setSpacing(10)
        self.answer_scroll.setWidget(self.answer_container)
        body.addWidget(self.answer_scroll, 1)
        root.addLayout(body, 1)

        actions = QHBoxLayout()
        actions.addStretch()
        copy_btn = QPushButton("复制解读")
        copy_btn.clicked.connect(self._copy_answer)
        package_btn = QPushButton("查看证据包")
        package_btn.clicked.connect(self._open_package_dialog)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        actions.addWidget(copy_btn)
        actions.addWidget(package_btn)
        actions.addWidget(close_btn)
        root.addLayout(actions)

    def _update_notice(self) -> None:
        mode = self._display_mode(self.interpretation)
        fallback = bool(self.interpretation.get("fallback"))
        status = self._product_status(str(self.interpretation.get("agent_status") or ""))
        self.notice_text.setText(
            "证据约束解读，不参与事件判定。内容基于 Evidence Package 生成；"
            "云端增强仅优化表达，不修改风险等级、可信度和事件结论。"
        )
        self.local_mode_btn.setProperty("active", str(mode == "本地证据解读" or fallback).lower())
        self.local_mode_btn.style().unpolish(self.local_mode_btn)
        self.local_mode_btn.style().polish(self.local_mode_btn)
        if status:
            self.mode_label.setText(self._badge_text(status, fallback))
            self.mode_label.setToolTip(status)
        else:
            self.mode_label.setText(f"当前解读方式：{mode}")
            self.mode_label.setToolTip("")

    @staticmethod
    def _display_mode(interpretation: dict[str, Any]) -> str:
        mode = str(interpretation.get("mode") or "")
        if "Agent" in mode or "受控" in mode:
            return "云端增强解读"
        return "本地证据解读"

    @staticmethod
    def _product_status(status: str) -> str:
        return (
            status.replace("受控 Agent 输出", "云端增强解读")
            .replace("受控 Agent 调用", "云端增强解读请求")
            .replace("受控 Agent", "云端增强解读")
            .replace("本地证据约束解读", "本地证据解读")
        )

    @staticmethod
    def _badge_text(status: str, fallback: bool) -> str:
        if "已使用缓存" in status:
            return "缓存命中"
        if "已通过" in status:
            return "云端增强 · 已校验"
        if "API Key" in status or "未配置" in status:
            return "已回退本地解读 · 未配置 API"
        if "网络" in status or "连接" in status:
            return "已回退本地解读 · 网络连接失败"
        if "超时" in status:
            return "已回退本地解读 · 请求超时"
        if "格式异常" in status or "JSON" in status:
            return "已回退本地解读 · 返回格式异常"
        if "校验" in status:
            return "已回退本地解读 · 校验未通过"
        if fallback:
            return "已回退本地解读"
        return status[:28] + ("…" if len(status) > 28 else "")

    def _show_local_interpretation(self) -> None:
        self._ignore_agent_result = True
        self._set_cloud_busy(False)
        self._set_interpretation(self.local_interpretation)
        self.mode_label.setText("当前解读方式：本地证据解读")

    def _start_agent_interpretation(self) -> None:
        if self._agent_thread is not None:
            return
        agent_config = self._load_agent_config()
        if ExternalAgentAdapter.from_config(agent_config) is None:
            self._set_interpretation(self.local_interpretation)
            self.mode_label.setText(
                "尚未配置云端模型 API Key。请前往设置页配置 DeepSeek 或 OpenAI-compatible 服务。"
            )
            return
        question_id = self._current_question_id()
        self._ignore_agent_result = False
        self._set_cloud_busy(True)
        self.mode_label.setText(
            "云端增强 · 生成中，最长等待 10 秒。"
        )
        self._agent_thread = QThread(self)
        self._agent_worker = _AgentInterpretationWorker(self.package, self.package_issues, agent_config, question_id)
        self._agent_worker.moveToThread(self._agent_thread)
        self._agent_thread.started.connect(self._agent_worker.run)
        self._agent_worker.finished.connect(self._on_agent_result)
        self._agent_worker.finished.connect(self._agent_thread.quit)
        self._agent_worker.finished.connect(self._agent_worker.deleteLater)
        self._agent_thread.finished.connect(self._agent_thread.deleteLater)
        self._agent_thread.start()

    def _on_agent_result(self, result: dict[str, Any]) -> None:
        self._agent_thread = None
        self._agent_worker = None
        self._set_cloud_busy(False)
        if self._ignore_agent_result:
            self._ignore_agent_result = False
            return
        self._set_interpretation(result)
        if not result.get("fallback") and self._display_mode(result) == "云端增强解读":
            if result.get("agent_cache_hit"):
                self.mode_label.setText("已使用缓存的云端增强解读。")
            else:
                self.mode_label.setText("云端增强解读 · 已通过证据约束校验。")

    def _cancel_agent_interpretation(self) -> None:
        self._ignore_agent_result = True
        self._set_cloud_busy(False)
        self._set_interpretation(self.local_interpretation)
        self.mode_label.setText("已取消云端增强解读显示，继续使用本地证据解读。")

    def _set_cloud_busy(self, busy: bool) -> None:
        self.cloud_btn.setEnabled((not busy) and not bool(self.package_issues))
        self.cloud_btn.setText("生成中..." if busy else "生成云端增强解读")
        self.cancel_cloud_btn.setVisible(busy)
        self.loading_bar.setVisible(busy)

    def _current_question_id(self) -> str | None:
        item = self.question_list.currentItem() if hasattr(self, "question_list") else None
        if item is None:
            return None
        payload = item.data(256) or {}
        question_id = payload.get("id")
        return str(question_id) if question_id else None

    def _load_agent_config(self):
        if self.bus is None:
            return agent_config_from_settings(None)
        try:
            response = self.bus.dispatch(channels.SETTINGS_GET, {})
        except Exception:
            return agent_config_from_settings(None)
        return agent_config_from_settings(response.data if response.success else None)

    def _set_interpretation(self, interpretation: dict[str, Any]) -> None:
        current_row = self.question_list.currentRow() if hasattr(self, "question_list") else 0
        self.interpretation = interpretation
        self.answers = list(interpretation.get("answers") or [])
        self._update_notice()
        self._load_questions()
        if 0 <= current_row < self.question_list.count():
            self.question_list.setCurrentRow(current_row)

    def _load_questions(self) -> None:
        self.question_list.clear()
        if self.package_issues:
            item = QListWidgetItem("证据包校验问题")
            item.setData(256, {"question": "证据包校验问题", "answer": self._package_issue_text()})
            self.question_list.addItem(item)
        elif not self.answers:
            item = QListWidgetItem("智能解读不可用")
            item.setData(256, {"question": "智能解读不可用", "answer": "当前事件暂无可用于智能解读的证据包。"})
            self.question_list.addItem(item)
        else:
            for answer in self.answers:
                item = QListWidgetItem(str(answer.get("question") or "未命名问题"))
                item.setData(256, answer)
                self.question_list.addItem(item)
        self.question_list.setCurrentRow(0)

    def _show_answer(self, row: int) -> None:
        item = self.question_list.item(row)
        if item is None:
            self._clear_answer_cards()
            self.current_answer_text = ""
            return
        payload = item.data(256) or {}
        answer = str(payload.get("answer") or "")
        issues = payload.get("validation_issues") or []
        self.current_answer_text = self._copy_text_for_payload(payload, issues)
        self._clear_answer_cards()
        self._add_answer_card("问题", str(payload.get("question") or item.text()))
        sections = self._parse_answer_sections(answer)
        for title in ("结论", "关键证据", "数据限制", "GNSS 观测影响", "建议检查项", "依据"):
            content = sections.get(title)
            if not content:
                continue
            if title == "依据":
                self._add_basis_card(content, payload.get("evidence_ids") or [])
            else:
                self._add_answer_card(title, content)
        if issues:
            self._add_answer_card("校验提示", "\n".join(f"- {issue}" for issue in issues))
        self.answer_layout.addStretch(1)

    def _copy_answer(self) -> None:
        text = self.current_answer_text.strip()
        if not text:
            QMessageBox.information(self, "暂无内容", "当前没有可复制的解读文本。")
            return
        QGuiApplication.clipboard().setText(text)
        QMessageBox.information(self, "已复制", "智能解读已复制到剪贴板。")

    def _open_package_dialog(self) -> None:
        dialog = EvidencePackageDialog(
            self,
            self.package,
            self.package_issues,
            default_dir=Path("workspace") / "evidence_packages",
            default_filename=evidence_package_filename(self.package),
        )
        dialog.exec()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._ignore_agent_result = True
        self._set_cloud_busy(False)
        super().closeEvent(event)

    def _package_issue_text(self) -> str:
        if not self.package_issues:
            return "证据包校验通过。"
        return "当前 Evidence Package 未通过校验，暂不生成智能解读：\n\n" + "\n".join(
            f"- {issue}" for issue in self.package_issues
        )

    def _clear_answer_cards(self) -> None:
        while self.answer_layout.count():
            item = self.answer_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _add_answer_card(self, title: str, content: str) -> None:
        card = QFrame()
        card.setObjectName("AnswerCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(7)
        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        body_label = QLabel(self._highlight_content(content))
        body_label.setObjectName("CardBody")
        body_label.setWordWrap(True)
        body_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(title_label)
        layout.addWidget(body_label)
        self.answer_layout.addWidget(card)

    def _add_basis_card(self, content: str, evidence_ids: list[str]) -> None:
        card = QFrame()
        card.setObjectName("AnswerCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        title_label = QLabel("依据")
        title_label.setObjectName("CardTitle")
        layout.addWidget(title_label)

        row = QHBoxLayout()
        row.setSpacing(8)
        ids = evidence_ids or [part.strip() for part in content.replace("、", ",").split(",") if part.strip()]
        if ids:
            for evidence_id in ids:
                btn = QPushButton(evidence_id)
                btn.setProperty("evidence", "true")
                btn.clicked.connect(lambda _, eid=evidence_id: self._show_evidence_detail(eid))
                row.addWidget(btn)
            row.addStretch()
            layout.addLayout(row)
        else:
            body = QLabel(content or "当前证据包暂无 evidence_id")
            body.setObjectName("CardBody")
            body.setWordWrap(True)
            layout.addWidget(body)

        hint = QLabel("点击 evidence_id 可查看指标、站点、峰值、阈值和超阈倍数；也可在证据包或证据表中追溯。")
        hint.setObjectName("CardBody")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        layout.addWidget(hint)
        self.answer_layout.addWidget(card)

    def _show_evidence_detail(self, evidence_id: str) -> None:
        evidence = next(
            (item for item in self.package.get("evidence") or [] if str(item.get("evidence_id")) == evidence_id),
            None,
        )
        if not evidence:
            QMessageBox.information(self, "证据未找到", f"当前证据包中未找到 {evidence_id}。")
            return
        lines = [
            f"证据编号：{evidence.get('evidence_id') or '—'}",
            f"指标：{evidence.get('metric_label') or evidence.get('metric') or '—'}",
            f"站点：{evidence.get('station') or '—'}",
            f"峰值：{evidence.get('peak') if evidence.get('peak') is not None else '—'}",
            f"阈值：{evidence.get('threshold') if evidence.get('threshold') is not None else '—'}",
            f"超阈倍数：{evidence.get('exceedance_ratio') if evidence.get('exceedance_ratio') is not None else '—'}",
            f"权重：{evidence.get('weight') if evidence.get('weight') is not None else '—'}",
            f"来源：{evidence.get('source') or 'risk_evidence'}",
        ]
        QMessageBox.information(self, f"证据追溯 · {evidence_id}", "\n".join(lines))

    @staticmethod
    def _parse_answer_sections(answer: str) -> dict[str, str]:
        headers = ("结论", "关键证据", "数据限制", "GNSS 观测影响", "建议检查项", "依据")
        sections: dict[str, list[str]] = {}
        current = ""
        for raw_line in answer.splitlines():
            line = raw_line.strip()
            if line in headers:
                current = line
                sections.setdefault(current, [])
                continue
            if current:
                sections[current].append(raw_line)
        if not sections and answer.strip():
            sections["结论"] = [answer.strip()]
        return {key: "\n".join(value).strip() for key, value in sections.items()}

    @staticmethod
    def _copy_text_for_payload(payload: dict[str, Any], issues: list[str]) -> str:
        question = str(payload.get("question") or "")
        answer = str(payload.get("answer") or "")
        text = f"问题：\n{question}\n\n{answer}".strip()
        if issues:
            text += "\n\n校验提示\n" + "\n".join(f"- {issue}" for issue in issues)
        return text

    @staticmethod
    def _highlight_content(content: str) -> str:
        safe = (
            content.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )
        safe = re.sub(r"(EV-\d{3})", r"<b>\1</b>", safe)
        safe = re.sub(r"(\d+(?:\.\d+)?\s*倍)", r"<b>\1</b>", safe)
        safe = re.sub(r"(\d+(?:\.\d+)?%)", r"<b>\1</b>", safe)
        return safe
