from __future__ import annotations

from datetime import datetime
import json
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from isd.application.copilot_action_executor import CopilotActionExecutor
from isd.application import channels
from isd.application.agent_adapter import ExternalAgentAdapter
from isd.application.agent_config_service import agent_config_from_settings
from isd.application.copilot_cloud_enhancer import CopilotCloudEnhancer, normalize_cloud_text
from isd.application.copilot_orchestrator import CopilotOrchestrator
from isd.application.ui_context_service import UIContextService
from isd.domain.copilot_request import CopilotRequest
from isd.domain.copilot_response import CopilotResponse
from isd.domain.ui_context import UIContextPackage
from isd.ui.theme import C


_SECTION_TITLES = {
    "system_fact": "当前事实",
    "knowledge_explanation": "解释",
    "limitation": "限制",
    "suggested_next_step": "下一步",
    "unsupported": "暂不支持",
}

_PANEL_LABELS = {
    "result_overview": "结果概览",
    "event_inspector": "事件详情",
    "layer_inspector": "图层说明",
    "run_progress": "运行进度",
    "task_center": "任务中心",
}

_LAYER_LABELS = {
    "station_distribution": "测站分布",
    "station_event_risk": "站点事件风险",
    "regional_event": "区域事件",
    "roti_station_stat": "ROTI 测站统计",
    "dixsg_grid": "DIXSG 网格",
    "ipp_points": "IPP 覆盖点",
    "observation_support": "观测支持度",
}

_TIME_SCOPE_LABELS = {
    "full_day": "全日",
    "selected_event": "当前事件窗口",
}

_GROUNDING_LABELS = {
    "evidence": "基于当前事件证据",
    "knowledge": "基于本地知识库",
    "mixed": "基于当前证据与知识库",
    "general": "通用专业说明",
    "insufficient": "当前证据不足",
    "clarification": "需要进一步说明",
    "unsupported": "暂不支持该请求",
}

_UI_REF_LABELS = {
    "UI-CONTEXT": "当前界面上下文",
    "UI-TASK": "当前任务",
    "UI-SELECTED-OBJECT": "当前选中事件",
    "UI-ACTIVE-LAYER": "当前图层",
    "UI-TIME-SCOPE": "当前时间范围",
    "UI-EVIDENCE-OVERLAY": "证据浮层",
}


class CopilotQADialog(QDialog):
    """Lightweight controlled Copilot Q&A dialog.

    The dialog uses the deterministic CopilotOrchestrator and can execute a
    small whitelist of read-only L1 navigation actions. It does not call
    DeepSeek and does not mutate analysis results.
    """

    def __init__(
        self,
        *,
        ui_context: UIContextPackage | dict[str, Any] | None,
        evidence_package: dict[str, Any] | None,
        orchestrator: CopilotOrchestrator | None = None,
        action_executor: CopilotActionExecutor | None = None,
        current_context_provider: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("GNSS 研判助手")
        self.resize(900, 640)
        self.setMinimumSize(760, 520)
        self._ui_context = ui_context.to_dict() if isinstance(ui_context, UIContextPackage) else (ui_context or {})
        self._evidence_package = evidence_package
        self._orchestrator = orchestrator or CopilotOrchestrator()
        self._action_executor = action_executor
        self._current_context_provider = current_context_provider
        self._last_response: CopilotResponse | None = None
        self._last_question: str = ""
        self._turns: list[tuple[str, CopilotResponse | None]] = []
        self._cloud_thread: QThread | None = None
        self._cloud_worker: QObject | None = None

        self._setup_ui()
        self._render_context_chips()
        self._render_recommended_questions()
        self._render_welcome()

    def _setup_ui(self) -> None:
        self.setStyleSheet(
            f"""
            QDialog {{
                background: #101722;
                color: {C.TEXT_PRIMARY};
            }}
            QLabel {{
                color: {C.TEXT_PRIMARY};
                font-size: 13px;
            }}
            QLineEdit {{
                background: #111b2a;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #2f3d54;
                border-radius: 9px;
                padding: 10px 12px;
                font-size: 13px;
            }}
            QPushButton {{
                background: #172235;
                color: {C.TEXT_PRIMARY};
                border: 1px solid #31415b;
                border-radius: 14px;
                padding: 6px 11px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background: #20304a;
            }}
            QPushButton[primary="true"] {{
                background: {C.ACCENT};
                border-color: {C.ACCENT};
                border-radius: 9px;
                padding: 9px 15px;
                font-weight: 700;
            }}
            QPushButton[actionButton="true"] {{
                background: #172a44;
                color: {C.TEXT_PRIMARY};
                border-color: #31577e;
            }}
            QPushButton[actionButton="weak"] {{
                background: #121b2a;
                color: {C.TEXT_SECONDARY};
                border-color: #2b3a52;
            }}
            QScrollArea {{
                border: none;
                background: transparent;
            }}
            """
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        title = QLabel("GNSS 研判助手")
        title.setStyleSheet("font-size: 20px; font-weight: 850;")
        root.addWidget(title)

        subtitle = QLabel("Copilot 可解释当前结果并提供只读导航；回答不会修改风险等级、可信度或事件结论。")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color: {C.TEXT_SECONDARY};")
        root.addWidget(subtitle)

        context_bar = QHBoxLayout()
        context_bar.setSpacing(6)
        self.context_row = QHBoxLayout()
        self.context_row.setSpacing(6)
        context_bar.addLayout(self.context_row, 1)
        context_btn = QPushButton("查看上下文")
        context_btn.setToolTip(self._context_tooltip())
        context_btn.clicked.connect(lambda: self.status_label.setText(self._context_tooltip()))
        context_bar.addWidget(context_btn)
        root.addLayout(context_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.answer_widget = QWidget()
        self.answer_layout = QVBoxLayout(self.answer_widget)
        self.answer_layout.setContentsMargins(0, 0, 0, 0)
        self.answer_layout.setSpacing(10)
        self.answer_layout.addStretch()
        self.scroll.setWidget(self.answer_widget)
        root.addWidget(self.scroll, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        root.addWidget(self.status_label)

        cloud_row = QHBoxLayout()
        self.cloud_btn = QPushButton("生成云端自然回答")
        self.cloud_btn.clicked.connect(self._start_cloud_natural_answer)
        self.cloud_btn.setEnabled(False)
        self.cloud_status = QLabel("本地回答优先显示；云端只优化表达，不修改分析结果。")
        self.cloud_status.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        cloud_row.addWidget(self.cloud_btn)
        cloud_row.addWidget(self.cloud_status, 1)
        root.addLayout(cloud_row)

        self.recommend_row = QHBoxLayout()
        self.recommend_row.setSpacing(6)
        root.addLayout(self.recommend_row)

        input_row = QHBoxLayout()
        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText("请输入你想了解的问题…")
        self.question_input.returnPressed.connect(self._submit_question)
        self.submit_btn = QPushButton("提问")
        self.submit_btn.setProperty("primary", "true")
        self.submit_btn.clicked.connect(self._submit_question)
        input_row.addWidget(self.question_input, 1)
        input_row.addWidget(self.submit_btn)
        root.addLayout(input_row)

    def closeEvent(self, event) -> None:  # noqa: N802, ANN001
        if self._cloud_thread is not None and self._cloud_thread.isRunning():
            self.cloud_status.setText("云端自然回答生成中，请等待完成或超时后再关闭。")
            event.ignore()
            return
        super().closeEvent(event)

    def _render_context_chips(self) -> None:
        for text, tooltip in self._context_chips():
            chip = self._chip(text, tooltip=tooltip)
            self.context_row.addWidget(chip)
        self.context_row.addStretch()

    def _context_chips(self) -> list[tuple[str, str]]:
        context = self._ui_context
        task = context.get("task") or {}
        selected = context.get("selected_object") or {}
        layer = context.get("active_layer") or {}
        time_scope = context.get("time_scope") or {}
        panel = context.get("visible_panel")
        event_label = self._short_selected_label(selected)
        layer_label = self._layer_label(layer)
        panel_label = _PANEL_LABELS.get(str(panel or ""), str(panel or "结果概览"))
        time_label = self._time_scope_label(time_scope)
        chips = [
            (f"任务 {task.get('name') or '当前任务'}", str(task)),
            (event_label, str(selected) if selected else "当前未选中事件"),
            (layer_label, str(layer) if layer else "未启用专题图层"),
            (panel_label, str(panel or "")),
            (time_label, str(time_scope or {})),
        ]
        return [(label, tooltip) for label, tooltip in chips if label and "None" not in label]

    def _context_tooltip(self) -> str:
        labels = [label for label, _tooltip in self._context_chips()]
        return "当前上下文：" + "；".join(labels)

    def _short_selected_label(self, selected: dict[str, Any]) -> str:
        if not selected:
            return "未选中事件"
        event_type = str(selected.get("type") or selected.get("event_type") or "")
        start = selected.get("start_time") or selected.get("start_at")
        end = selected.get("end_time") or selected.get("end_at")
        time_text = self._short_time_range(start, end)
        if event_type == "regional_event":
            members = selected.get("member_stations") or []
            count = len(members) if isinstance(members, list) else 0
            return f"区域事件 {time_text}" if not count else f"区域事件 {time_text} · 成员 {count}"
        station = selected.get("station") or selected.get("station_code")
        return f"{station or '站点事件'} {time_text}".strip()

    @staticmethod
    def _short_time_range(start: Any, end: Any) -> str:
        left = CopilotQADialog._short_time(start)
        right = CopilotQADialog._short_time(end)
        return f"{left}—{right}" if left and right else ""

    @staticmethod
    def _short_time(value: Any) -> str:
        if not value:
            return ""
        text = str(value)
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%H:%M")
        except ValueError:
            pass
        if "T" in text:
            text = text.split("T", 1)[1]
        return text[:5]

    @staticmethod
    def _layer_label(layer: dict[str, Any]) -> str:
        layer_id = str(layer.get("layer_id") or layer.get("id") or "")
        return str(layer.get("name") or _LAYER_LABELS.get(layer_id) or "未启用专题图层")

    @staticmethod
    def _time_scope_label(time_scope: dict[str, Any]) -> str:
        scope = str(time_scope.get("scope") or "")
        return str(time_scope.get("label") or _TIME_SCOPE_LABELS.get(scope) or "全日")

    def _render_recommended_questions(self) -> None:
        self._clear_layout(self.recommend_row)
        label = QLabel("试试问：")
        label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        self.recommend_row.addWidget(label)
        for question in self._recommended_questions()[:4]:
            btn = QPushButton(question)
            btn.setToolTip(question)
            btn.clicked.connect(lambda _checked=False, q=question: self._ask_recommended(q))
            self.recommend_row.addWidget(btn)
        self.recommend_row.addStretch()

    def _recommended_questions(self) -> list[str]:
        selected = self._ui_context.get("selected_object") or {}
        layer = self._ui_context.get("active_layer") or {}
        questions: list[str] = []
        if selected:
            questions.extend(
                [
                    "这个事件为什么是当前风险等级？",
                    "哪些证据最关键？",
                    "这个事件对 GNSS 作业有什么潜在影响？",
                    "如何查看指标曲线？",
                ]
            )
            if str(selected.get("type") or "").lower() == "regional_event":
                questions.extend(["这个事件为什么有区域支持？", "成员站点起什么作用？"])
        if str(layer.get("layer_id") or "") == "dixsg_grid":
            questions.extend(["这张 DIXSG 图怎么看？", "切换到 DIXSG 图层"])
        if not questions:
            questions.extend(
                [
                    "我现在看到的是什么？",
                    "OBS、SP3、CLK、ATX 哪些是必需的？",
                    "如何启动一次标准扰动分析？",
                    "云端增强会改变风险等级吗？",
                ]
            )
        return list(dict.fromkeys(questions))

    def _ask_recommended(self, question: str) -> None:
        self.question_input.setText(question)
        self._submit_question()

    def _submit_question(self) -> None:
        question = self.question_input.text().strip()
        if not question:
            self.status_label.setText("请输入问题。")
            return
        self.status_label.setText("正在检索当前上下文、证据和知识库…")
        try:
            response = self._orchestrator.answer(
                CopilotRequest(
                    question=question,
                    ui_context=self._ui_context,
                    evidence_package=self._evidence_package,
                    allow_cloud=False,
                    allow_unreviewed_knowledge=False,
                )
            )
        except Exception:  # noqa: BLE001
            response = CopilotResponse(
                intent="unsupported",
                confidence=0.0,
                answer_mode="safe_fallback",
                sections=[
                    {
                        "type": "unsupported",
                        "title": "暂不支持",
                        "content": "当前回答未通过安全校验，已使用本地安全回复。",
                    }
                ],
                status="fallback",
            )
        self._last_response = response
        self._last_question = question
        self.status_label.setText("已生成本地回答。")
        self.cloud_btn.setEnabled(True)
        self.cloud_status.setText("可生成云端自然回答；云端只优化表达，不修改分析结果。")
        self._append_turn(question, response)
        self.question_input.clear()

    def _render_welcome(self) -> None:
        self._clear_answer()
        card = self._assistant_card()
        layout = card.layout()
        self._add_text(layout, "我可以帮你解释当前结果、指标含义和可查看的证据。", bold=True)
        self._add_text(layout, "不会修改分析结论，也不会改变风险等级、可信度或阈值。", muted=True)
        self.answer_layout.insertWidget(0, card)

    def _append_turn(self, question: str, response: CopilotResponse) -> None:
        self._turns.append((question, response))
        self._turns = self._turns[-3:]
        self._render_turns()

    def _render_turns(self) -> None:
        self._clear_answer()
        for question, response in self._turns:
            self.answer_layout.insertWidget(max(0, self.answer_layout.count() - 1), self._user_bubble(question))
            self.answer_layout.insertWidget(max(0, self.answer_layout.count() - 1), self._response_card(response))
        self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum())

    def _clear_answer(self) -> None:
        while self.answer_layout.count():
            item = self.answer_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self.answer_layout.addStretch()

    @staticmethod
    def _clear_layout(layout: QHBoxLayout | QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _user_bubble(self, text: str) -> QWidget:
        frame = QFrame()
        frame.setStyleSheet(
            """
            QFrame {
                background: #1b2a40;
                border: 1px solid #31415b;
                border-radius: 14px;
            }
            """
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)
        self._add_text(layout, f"用户：{text}", bold=True)
        return frame

    def _assistant_card(self) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            """
            QFrame {
                background: #151f2e;
                border: 1px solid rgba(120, 136, 160, 0.28);
                border-radius: 14px;
            }
            """
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(13, 11, 13, 11)
        layout.setSpacing(8)
        return frame

    def _response_card(self, response: CopilotResponse) -> QFrame:
        card = self._assistant_card()
        layout = card.layout()
        self._add_text(layout, "Copilot：", bold=True)
        if response.natural_response:
            natural = response.natural_response
            self._add_text(layout, self._safe_display_message_text(natural.get("message") or natural))
            mode = str(natural.get("grounding_mode") or "mixed")
            status = "缓存命中" if natural.get("status") == "cache_hit" else "已校验"
            source_ids = [str(item) for item in (natural.get("source_ids") or []) if item]
            self._add_source_summary(layout, source_ids, mode, status)
            self._add_collapsible_references(layout, source_ids)
            notes = natural.get("safety_notes") or []
            if notes:
                self._add_safety_summary(layout, notes)
            actions = natural.get("actions") or response.suggested_actions
            self._add_actions(layout, actions)
            if natural.get("follow_up_suggestions"):
                self._add_followups(layout, natural.get("follow_up_suggestions")[:3])
            return card
        if not response.sections:
            self._add_text(layout, "当前问题没有生成可展示内容。", muted=True)
        for section in response.sections:
            section_type = str(section.get("type") or "")
            title = _SECTION_TITLES.get(section_type, str(section.get("title") or "回答"))
            content = str(section.get("content") or "")
            self._add_text(layout, title, bold=True, small=True)
            self._add_text(layout, content or "—", muted=section_type == "limitation")
        if response.limitations:
            self._add_text(layout, "限制", bold=True, small=True)
            self._add_text(layout, "；".join(str(item) for item in response.limitations), muted=True)
        self._add_references(layout, response.references)
        self._add_actions(layout, response.suggested_actions)
        return card

    def _add_source_summary(self, layout: QVBoxLayout, source_ids: list[str], mode: str, status: str) -> None:
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(f"基于：{_GROUNDING_LABELS.get(mode, '本地受控上下文')} · {status}")
        label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        row.addWidget(label)
        if source_ids:
            count_label = QLabel(f"依据 {len(source_ids)} 项")
            count_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
            row.addWidget(count_label)
        result_label = QLabel("不会修改分析结果")
        result_label.setStyleSheet(
            "color: #9bd6ff; background: #12243a; border: 1px solid #29445f; "
            "border-radius: 10px; padding: 3px 8px; font-size: 12px;"
        )
        row.addWidget(result_label)
        row.addStretch()
        layout.addLayout(row)

    def _add_collapsible_references(self, layout: QVBoxLayout, source_ids: list[str]) -> None:
        if not source_ids:
            return
        details = QFrame()
        details.setVisible(False)
        details.setStyleSheet(
            """
            QFrame {
                background: #111b2a;
                border: 1px solid #26364d;
                border-radius: 10px;
            }
            """
        )
        details_layout = QHBoxLayout(details)
        details_layout.setContentsMargins(8, 7, 8, 7)
        details_layout.setSpacing(5)
        for source_id in source_ids[:12]:
            details_layout.addWidget(self._chip(f"[{self._source_label(source_id)}]", tooltip=source_id, muted=False))
        details_layout.addStretch()

        btn = QPushButton(f"展开依据（{len(source_ids)} 项）")
        btn.setProperty("actionButton", "weak")

        def toggle() -> None:
            visible = not details.isVisible()
            details.setVisible(visible)
            btn.setText(f"{'收起' if visible else '展开'}依据（{len(source_ids)} 项）")

        btn.clicked.connect(toggle)
        row = QHBoxLayout()
        row.addWidget(btn)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(details)

    def _add_safety_summary(self, layout: QVBoxLayout, notes: list[Any]) -> None:
        visible_notes = [str(item) for item in notes if str(item).strip()]
        if not visible_notes:
            return
        important = any("证据不足" in item or "不能量化" in item or "不代表当前任务结论" in item for item in visible_notes)
        if important:
            self._add_text(layout, "说明：" + "；".join(visible_notes[:3]), muted=True, small=True)
            return
        details = QFrame()
        details.setVisible(False)
        details.setStyleSheet("background: #111b2a; border: 1px solid #26364d; border-radius: 10px;")
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(8, 7, 8, 7)
        self._add_text(details_layout, "；".join(visible_notes[:5]), muted=True, small=True)
        btn = QPushButton("展开说明")
        btn.setProperty("actionButton", "weak")

        def toggle() -> None:
            visible = not details.isVisible()
            details.setVisible(visible)
            btn.setText("收起说明" if visible else "展开说明")

        btn.clicked.connect(toggle)
        row = QHBoxLayout()
        row.addWidget(btn)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(details)

    def _add_followups(self, layout: QVBoxLayout, suggestions: list[Any]) -> None:
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel("你还可以问：")
        label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        row.addWidget(label)
        for suggestion in suggestions[:3]:
            btn = QPushButton(str(suggestion))
            btn.clicked.connect(lambda _checked=False, q=str(suggestion): self._ask_recommended(q))
            row.addWidget(btn)
        row.addStretch()
        layout.addLayout(row)

    @staticmethod
    def _safe_display_message_text(message: Any) -> str:
        text, _followups, _reason = normalize_cloud_text(message)
        if text:
            return text
        return "云端回答暂不可用，已保留本地回答。"

    @staticmethod
    def _source_label(source_id: str) -> str:
        if source_id in _UI_REF_LABELS:
            return _UI_REF_LABELS[source_id]
        if source_id.startswith("EV-"):
            return source_id
        if source_id.startswith("KB-"):
            return "知识库"
        if source_id.startswith("SAFE-"):
            return "安全规则"
        if source_id.startswith("HELP-"):
            return "操作帮助"
        return source_id

    def _add_natural_sources(self, layout: QVBoxLayout, source_ids: list[Any]) -> None:
        if not source_ids:
            return
        row = QHBoxLayout()
        row.setSpacing(5)
        label = QLabel("基于：")
        label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        row.addWidget(label)
        for source_id in source_ids[:10]:
            row.addWidget(self._chip(f"[{source_id}]", tooltip=str(source_id), muted=False))
        row.addStretch()
        layout.addLayout(row)

    def _add_text(self, layout: QVBoxLayout, text: str, *, bold: bool = False, muted: bool = False, small: bool = False) -> None:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        color = C.TEXT_SECONDARY if muted else C.TEXT_PRIMARY
        size = "12px" if small else "13px"
        weight = "800" if bold else "500"
        label.setStyleSheet(f"color: {color}; font-size: {size}; font-weight: {weight}; line-height: 1.38;")
        layout.addWidget(label)

    def _add_references(self, layout: QVBoxLayout, references: list[dict[str, Any]]) -> None:
        if not references:
            return
        row = QHBoxLayout()
        row.setSpacing(5)
        label = QLabel("依据：")
        label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        row.addWidget(label)
        for ref in references[:8]:
            ref_id = str(ref.get("id") or "")
            if not ref_id:
                continue
            row.addWidget(self._chip(f"[{ref_id}]", tooltip=str(ref.get("title") or ref.get("type") or ref_id), muted=False))
        row.addStretch()
        layout.addLayout(row)

    def _add_actions(self, layout: QVBoxLayout, actions: list[dict[str, Any]]) -> None:
        visible_actions = [action for action in actions if str(action.get("permission_level") or "") != "L3"]
        if not visible_actions:
            return
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel("可执行操作：")
        label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        row.addWidget(label)
        for action in visible_actions:
            level = str(action.get("permission_level") or "")
            enabled = bool(action.get("enabled", True))
            action_label = str(action.get("label") or action.get("action_id") or "操作")
            if level == "L2":
                action_label = f"{action_label}（需要确认）"
            btn = QPushButton(action_label)
            btn.setProperty("actionButton", "true" if level == "L1" and enabled else "weak")
            if level == "L1" and enabled and self._action_executor is not None:
                btn.setToolTip("执行只读导航，不修改分析结果。")
                btn.clicked.connect(lambda _checked=False, a=dict(action): self._execute_suggested_action(a))
            elif level == "L2":
                btn.setToolTip("该操作需要用户确认，当前不会自动执行。")
                btn.clicked.connect(self._show_l2_action_notice)
            else:
                btn.setEnabled(False)
                btn.setToolTip(str(action.get("disabled_reason") or "该操作当前不可用。"))
            row.addWidget(btn)
        row.addStretch()
        layout.addLayout(row)

    def _show_l2_action_notice(self) -> None:
        self.status_label.setText("该操作需要用户确认，当前不会自动执行。")

    def _execute_suggested_action(self, action: dict[str, Any]) -> None:
        if self._action_executor is None or self._last_response is None:
            self.status_label.setText("当前没有可执行的候选操作。")
            return
        result = self._action_executor.execute(
            action,
            self._ui_context,
            self._last_response,
            current_ui_context=self._current_context(),
        )
        self.status_label.setText(result.message)

    def _start_cloud_natural_answer(self) -> None:
        if self._cloud_thread is not None:
            return
        if self._last_response is None or not self._last_question:
            self.cloud_status.setText("请先提问并生成本地回答。")
            return
        agent_config = self._load_agent_config()
        if ExternalAgentAdapter.from_config(agent_config) is None:
            self.cloud_status.setText("尚未配置云端模型 API Key，已保留本地回答。")
            return
        self.cloud_btn.setEnabled(False)
        self.cloud_btn.setText("生成中...")
        self.cloud_status.setText("云端自然回答生成中，最长等待 10 秒。")
        thread = QThread(self)
        worker = _CopilotNaturalWorker(
            question=self._last_question,
            local_response=self._last_response,
            ui_context=self._ui_context,
            evidence_package=self._evidence_package,
            agent_config=agent_config,
            knowledge_base=getattr(self._orchestrator, "knowledge_base", None),
        )
        self._cloud_thread = thread
        self._cloud_worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_cloud_natural_result)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_cloud_worker_refs)
        thread.start()

    def _on_cloud_natural_result(self, payload: str) -> None:
        try:
            result = json.loads(payload)
        except Exception:
            result = {"natural_response": None, "fallback_reason": "云端自然回答格式异常，已保留本地回答。"}
        if not isinstance(result, dict):
            result = {"natural_response": None, "fallback_reason": "云端自然回答格式异常，已保留本地回答。"}
        try:
            self._apply_cloud_natural_result(result)
        except Exception as exc:  # noqa: BLE001
            self.cloud_status.setText(f"云端回答暂不可用，已保留本地回答：{exc}")

    def _apply_cloud_natural_result(self, result: dict[str, Any]) -> None:
        self.cloud_btn.setText("生成云端自然回答")
        self.cloud_btn.setEnabled(self._last_response is not None)
        natural = result.get("natural_response")
        reason = result.get("fallback_reason")
        if natural and self._last_response is not None:
            natural = self._normalized_natural_payload(natural)
            if not natural:
                self.cloud_status.setText("云端自然回答格式异常，已保留本地回答。")
                return
            updated_response = replace(self._last_response, natural_response=natural)
            self._last_response = updated_response
            if self._turns:
                last_question, _last_response = self._turns[-1]
                self._turns[-1] = (last_question, updated_response)
            self._render_turns()
            if natural.get("status") == "cache_hit":
                self.cloud_status.setText("已使用缓存的云端回答。")
            else:
                self.cloud_status.setText("云端回答已校验。")
        else:
            self.cloud_status.setText(str(reason or "云端回答不可用，已保留本地回答。"))

    @staticmethod
    def _normalized_natural_payload(natural: Any) -> dict[str, Any] | None:
        if not isinstance(natural, dict):
            message, followups, _reason = normalize_cloud_text(natural)
            if not message:
                return None
            return {
                "message": message,
                "grounding_mode": "mixed",
                "source_ids": [],
                "actions": [],
                "follow_up_suggestions": followups,
                "safety_notes": [],
                "status": "cloud_enhanced_text",
            }
        message, followups, _reason = normalize_cloud_text(natural)
        if not message:
            return None
        payload = dict(natural)
        payload["message"] = message
        if followups and not payload.get("follow_up_suggestions"):
            payload["follow_up_suggestions"] = followups
        payload.setdefault("grounding_mode", "mixed")
        payload.setdefault("source_ids", [])
        payload.setdefault("actions", [])
        payload.setdefault("safety_notes", [])
        payload.setdefault("status", "cloud_enhanced")
        return payload

    def _clear_cloud_worker_refs(self) -> None:
        self._cloud_thread = None
        self._cloud_worker = None

    def _load_agent_config(self):
        parent = self.parent()
        bus = getattr(parent, "bus", None)
        if bus is None:
            return agent_config_from_settings(None)
        try:
            response = bus.dispatch(channels.SETTINGS_GET, {})
        except Exception:
            return agent_config_from_settings(None)
        return agent_config_from_settings(response.data if response.success else None)

    def _current_context(self) -> dict[str, Any]:
        if self._current_context_provider is not None:
            try:
                context = self._current_context_provider()
                return context.to_dict() if isinstance(context, UIContextPackage) else dict(context or {})
            except Exception:
                return {}
        parent = self.parent()
        if parent is not None:
            try:
                return UIContextService().build_from_workspace(parent).to_dict()
            except Exception:
                return {}
        return dict(self._ui_context)

    @staticmethod
    def _chip(text: str, *, tooltip: str = "", muted: bool = True) -> QLabel:
        chip = QLabel(text)
        chip.setToolTip(tooltip)
        chip.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        chip.setStyleSheet(
            f"""
            QLabel {{
                background: {'#111b2a' if muted else '#172a44'};
                color: {C.TEXT_SECONDARY if muted else C.TEXT_PRIMARY};
                border: 1px solid #2f3d54;
                border-radius: 12px;
                padding: 4px 8px;
                font-size: 12px;
            }}
            """
        )
        return chip


class _CopilotNaturalWorker(QObject):
    finished = Signal(str)

    def __init__(
        self,
        *,
        question: str,
        local_response: CopilotResponse,
        ui_context: dict[str, Any],
        evidence_package: dict[str, Any] | None,
        agent_config: Any,
        knowledge_base: Any | None,
    ) -> None:
        super().__init__()
        self.question = question
        self.local_response = local_response
        self.ui_context = ui_context
        self.evidence_package = evidence_package
        self.agent_config = agent_config
        self.knowledge_base = knowledge_base

    def run(self) -> None:
        try:
            enhancer = CopilotCloudEnhancer(agent_config=self.agent_config, timeout_sec=10, max_tokens=800)
            natural, reason = enhancer.enhance(
                question=self.question,
                local_response=self.local_response,
                ui_context=self.ui_context,
                evidence_package=self.evidence_package,
                knowledge_base=self.knowledge_base,
            )
            payload = {
                "natural_response": natural.to_dict() if natural is not None else None,
                "fallback_reason": reason,
            }
        except Exception as exc:  # noqa: BLE001
            payload = {
                "natural_response": None,
                "fallback_reason": f"云端自然回答不可用，已保留本地回答：{exc}",
            }
        self.finished.emit(json.dumps(payload, ensure_ascii=False, default=str))
