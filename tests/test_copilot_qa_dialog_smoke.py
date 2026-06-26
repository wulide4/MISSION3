from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except ModuleNotFoundError:  # pragma: no cover - depends on local Qt runtime
    QApplication = None

if QApplication is not None:
    from isd.ui.project_shell.copilot_qa_dialog import CopilotQADialog
else:
    CopilotQADialog = None


def _require_qt() -> None:
    if QApplication is None or CopilotQADialog is None:
        return


def _app() -> QApplication:
    if QApplication is None:
        return None
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_copilot_qa_dialog_renders_and_answers() -> None:
    if QApplication is None or CopilotQADialog is None:
        return
    _app()
    dialog = CopilotQADialog(
        ui_context={
            "page": "project_workspace",
            "task": {
                "name": "0621",
                "status": "已完成",
                "station_count": 17,
                "station_event_count": 233,
                "regional_event_count": 3,
                "has_results": True,
            },
            "selected_object": {
                "type": "regional_event",
                "label": "09:46—10:41 区域事件",
                "risk_level": "中风险",
                "confidence": "85%",
            },
            "active_layer": {
                "layer_id": "dixsg_grid",
                "name": "DIXSG 网格",
                "available": True,
                "aggregation": "全日最大值",
                "unit": "index",
            },
            "time_scope": {"scope": "selected_event", "label": "当前事件 09:46—10:41"},
            "visible_panel": "event_inspector",
            "available_actions": [
                {"action_id": "workspace.evidence.open_table", "permission_level": "L1"},
                {"action_id": "workspace.evidence.open_chart", "permission_level": "L1"},
                {"action_id": "workspace.layer.switch", "permission_level": "L1"},
            ],
        },
        evidence_package={
            "event": {
                "event_type": "regional_event",
                "risk_level": "中风险",
                "confidence": "85%",
            },
            "evidence": [
                {"evidence_id": "EV-003", "metric": "IAATR", "exceedance_ratio": 23.8}
            ],
        },
    )

    assert dialog.windowTitle() == "GNSS 研判助手"
    assert dialog.question_input.placeholderText()
    dialog.question_input.setText("这张 DIXSG 图怎么看？")
    dialog._submit_question()
    assert "已生成" in dialog.status_label.text()
    assert dialog.answer_layout.count() > 1


def test_copilot_qa_dialog_handles_unsupported_question() -> None:
    if QApplication is None or CopilotQADialog is None:
        return
    _app()
    dialog = CopilotQADialog(ui_context={}, evidence_package=None)

    dialog.question_input.setText("今天晚上吃什么？")
    dialog._submit_question()

    assert "已生成" in dialog.status_label.text()
    texts = []
    for index in range(dialog.answer_layout.count()):
        item = dialog.answer_layout.itemAt(index)
        widget = item.widget()
        if widget:
            texts.append(widget.findChild(type(dialog.status_label)).text() if widget.findChild(type(dialog.status_label)) else "")
    assert dialog.answer_layout.count() > 1


def test_copilot_qa_dialog_applies_cloud_result_to_frozen_response() -> None:
    if QApplication is None or CopilotQADialog is None:
        return
    _app()
    dialog = CopilotQADialog(ui_context={}, evidence_package=None)

    dialog.question_input.setText("这个事件怎么看？")
    dialog._submit_question()
    dialog._apply_cloud_natural_result(
        {
            "natural_response": {
                "message": "云端自然回答已通过安全处理。",
                "grounding_mode": "mixed",
                "source_ids": [],
                "actions": [],
                "follow_up_suggestions": [],
                "safety_notes": [],
                "status": "cloud_enhanced",
            },
            "fallback_reason": None,
        }
    )

    assert dialog._last_response is not None
    assert dialog._last_response.natural_response is not None
    assert "云端自然回答" in dialog._last_response.natural_response["message"]


def test_copilot_qa_dialog_hides_raw_grounding_and_ui_refs_by_default() -> None:
    if QApplication is None or CopilotQADialog is None:
        return
    _app()
    dialog = CopilotQADialog(ui_context={}, evidence_package=None)

    dialog.question_input.setText("这个事件怎么看？")
    dialog._submit_question()
    dialog._apply_cloud_natural_result(
        {
            "natural_response": {
                "message": "这次事件可以先查看证据表和指标曲线。",
                "grounding_mode": "mixed",
                "source_ids": ["UI-CONTEXT", "UI-TASK", "UI-SELECTED-OBJECT", "EV-003"],
                "actions": [],
                "follow_up_suggestions": ["能否查看 S4C 曲线？"],
                "safety_notes": ["不会修改分析结果"],
                "status": "cloud_enhanced",
            },
            "fallback_reason": None,
        }
    )

    visible_text = []
    for label in dialog.answer_widget.findChildren(type(dialog.status_label)):
        visible_text.append(label.text())
    text = "\n".join(visible_text)
    assert "mixed" not in text
    assert "UI-CONTEXT" not in text
    assert "UI-TASK" not in text
    assert "基于当前证据与知识库" in text



def test_copilot_qa_dialog_safe_display_unwraps_preferred_dict() -> None:
    if QApplication is None or CopilotQADialog is None:
        return

    text = CopilotQADialog._safe_display_message_text(
        {"preferred": {"message": "????", "follow_up_suggestions": ["???"]}}
    )

    assert text == "????"
    assert "preferred" not in text
    assert "{" not in text
