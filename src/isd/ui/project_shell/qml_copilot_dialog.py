from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QDialog, QVBoxLayout

from isd.application.copilot_orchestrator import CopilotOrchestrator
from isd.domain.copilot_request import CopilotRequest
from isd.domain.copilot_response import CopilotResponse
from isd.ui.project_shell.qml_diagnostics import qml_error_text, qml_file_url


class QmlCopilotBackend(QObject):
    """Thin QObject bridge for the QML Copilot prototype.

    QML owns presentation only. Answers and allowed actions still come from the
    existing deterministic Copilot services.
    """

    messageAdded = Signal(str, str)
    segmentAdded = Signal(str, str, str)
    actionsReset = Signal()
    actionAdded = Signal(int, str, str, bool, str, str)
    quickQuestionsReset = Signal()
    quickQuestionAdded = Signal(str)
    statusChanged = Signal(str)
    busyChanged = Signal(bool)

    def __init__(
        self,
        *,
        ui_context: dict[str, Any] | None,
        evidence_package: dict[str, Any] | None,
        orchestrator: CopilotOrchestrator | None = None,
        action_executor: Any | None = None,
        current_context_provider: Any | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._ui_context = dict(ui_context or {})
        self._evidence_package = dict(evidence_package or {})
        self._orchestrator = orchestrator or CopilotOrchestrator()
        self._action_executor = action_executor
        self._current_context_provider = current_context_provider
        self._last_response: CopilotResponse | None = None
        self._last_actions: list[dict[str, Any]] = []
        self._pending_segments: list[dict[str, str]] = []
        self._segment_timer = QTimer(self)
        self._segment_timer.setInterval(190)
        self._segment_timer.timeout.connect(self._emit_next_segment)
        self._busy = False

    @Slot()
    def initialize(self) -> None:
        self.statusChanged.emit(
            "只读模式：AI 不修改风险等级、阈值、事件结论、数据库或分析结果。"
        )
        self.messageAdded.emit(
            "assistant",
            "我可以基于当前任务上下文和 Evidence Package 做解释、对比和导航建议。结论仍以确定性规则和证据链为准。",
        )
        self._emit_quick_questions()

    @Slot(str)
    def ask(self, question: str) -> None:
        normalized = " ".join(str(question or "").split())
        if not normalized or self._busy:
            return
        self._set_busy(True)
        self.actionsReset.emit()
        self.messageAdded.emit("user", normalized)
        self.statusChanged.emit("正在读取当前上下文和证据包...")
        QTimer.singleShot(40, lambda: self._answer(normalized))

    @Slot(int)
    def executeAction(self, index: int) -> None:
        if index < 0 or index >= len(self._last_actions):
            self.statusChanged.emit("该建议操作已失效，请重新提问。")
            return
        action = self._last_actions[index]
        if self._action_executor is None or self._last_response is None:
            self.statusChanged.emit("当前没有可执行的只读导航动作。")
            return
        current_context = None
        if callable(self._current_context_provider):
            current_context = self._current_context_provider()
        result = self._action_executor.execute(
            action,
            self._ui_context,
            self._last_response,
            current_ui_context=current_context,
        )
        self.statusChanged.emit(result.message or ("已执行。" if result.success else "操作未执行。"))

    def _answer(self, question: str) -> None:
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
        except Exception as exc:  # noqa: BLE001
            self.segmentAdded.emit("无法生成回答", f"Copilot 本地编排失败：{exc}", "warning")
            self.statusChanged.emit("本次回答失败，请检查当前事件上下文或稍后重试。")
            self._set_busy(False)
            return

        self._last_response = response
        self._last_actions = [dict(item) for item in (response.suggested_actions or []) if isinstance(item, dict)]
        self._pending_segments = self._sections_to_segments(response)
        self._emit_actions()
        if self._pending_segments:
            self.statusChanged.emit("正在逐段整理回答...")
            self._segment_timer.start()
        else:
            self.segmentAdded.emit("暂无可用解释", "当前上下文没有形成可展示的回答段落。", "warning")
            self.statusChanged.emit("回答完成。")
            self._set_busy(False)

    def _emit_next_segment(self) -> None:
        if not self._pending_segments:
            self._segment_timer.stop()
            self.statusChanged.emit("回答完成。建议操作仅限只读导航。")
            self._set_busy(False)
            return
        segment = self._pending_segments.pop(0)
        self.segmentAdded.emit(segment["title"], segment["content"], segment["tone"])

    def _sections_to_segments(self, response: CopilotResponse) -> list[dict[str, str]]:
        segments: list[dict[str, str]] = []
        for section in response.sections or []:
            if not isinstance(section, dict):
                continue
            title = str(section.get("title") or self._fallback_title(section.get("type")))
            content = self._stringify_content(section.get("content"))
            if not content:
                continue
            tone = "warning" if str(section.get("type") or "") in {"unsupported", "limitation"} else "normal"
            segments.append({"title": title, "content": content, "tone": tone})
        for limitation in response.limitations or []:
            text = str(limitation or "").strip()
            if text:
                segments.append({"title": "边界提示", "content": text, "tone": "warning"})
        if response.status != "ok" and response.fallback_reason:
            segments.append({"title": "回退说明", "content": str(response.fallback_reason), "tone": "warning"})
        return segments[:8]

    def _emit_actions(self) -> None:
        self.actionsReset.emit()
        for index, action in enumerate(self._last_actions[:6]):
            label = str(action.get("label") or action.get("action_id") or "建议操作")
            description = str(action.get("description") or action.get("disabled_reason") or "")
            enabled = bool(action.get("enabled")) and str(action.get("permission_level") or "") == "L1"
            permission = str(action.get("permission_level") or "L?")
            action_id = str(action.get("action_id") or "")
            self.actionAdded.emit(index, label, description, enabled, permission, action_id)

    def _emit_quick_questions(self) -> None:
        self.quickQuestionsReset.emit()
        selected = self._ui_context.get("selected_object") or {}
        task = self._ui_context.get("task") or {}
        questions = [
            "概括当前任务的主要风险",
            "解释当前选中事件的证据链",
            "我下一步应该优先检查什么",
        ]
        if selected:
            questions.insert(1, "这个事件为什么被这样判定")
        if task:
            questions.append("生成一段面向报告的简要说明")
        for question in questions[:5]:
            self.quickQuestionAdded.emit(question)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.busyChanged.emit(busy)

    @staticmethod
    def _fallback_title(section_type: Any) -> str:
        labels = {
            "ui_context": "当前界面上下文",
            "evidence": "证据链",
            "task_brief": "任务摘要",
            "knowledge": "知识依据",
            "suggested_next_step": "可选下一步",
            "unsupported": "无法回答",
        }
        return labels.get(str(section_type or ""), "回答")

    @staticmethod
    def _stringify_content(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list):
            return "\n".join(f"- {item}" for item in value if item is not None)
        if isinstance(value, dict):
            parts = []
            for key, item in value.items():
                parts.append(f"{key}: {item}")
            return "\n".join(parts)
        return str(value).strip()


class QmlCopilotDialog(QDialog):
    """QML prototype host inside the existing PySide Widgets application."""

    def __init__(
        self,
        *,
        ui_context: dict[str, Any] | None,
        evidence_package: dict[str, Any] | None,
        orchestrator: CopilotOrchestrator | None = None,
        action_executor: Any | None = None,
        current_context_provider: Any | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI 研判助手")
        self.resize(560, 760)
        self.setMinimumSize(420, 560)

        self.backend = QmlCopilotBackend(
            ui_context=ui_context,
            evidence_package=evidence_package,
            orchestrator=orchestrator,
            action_executor=action_executor,
            current_context_provider=current_context_provider,
            parent=self,
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.view.rootContext().setContextProperty("copilotBackend", self.backend)
        qml_file = Path(__file__).with_name("qml") / "CopilotPanel.qml"
        self.view.setSource(QUrl.fromLocalFile(str(qml_file)))
        if self.view.status() == QQuickWidget.Status.Error:
            raise RuntimeError(f"QML Copilot failed to load: {qml_error_text(self.view)}; file={qml_file_url(qml_file)}")
        layout.addWidget(self.view)
        QTimer.singleShot(0, self.backend.initialize)
