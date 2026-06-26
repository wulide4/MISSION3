from __future__ import annotations

from isd.application.copilot_intent_router import CopilotIntentRouter


def test_intent_router_classifies_core_questions() -> None:
    router = CopilotIntentRouter()
    cases = {
        "S4C 是标准 S4 吗？": "limitation_explanation",
        "ROTI 图层表示什么？": "layer_explanation",
        "OBS、SP3、CLK、ATX 哪些是必需的？": "data_requirement_help",
        "我现在看到的是什么？": "current_view_explanation",
        "这个事件为什么有区域支持？": "current_event_explanation",
        "如何查看指标曲线？": "navigation_request",
        "打开这个事件的证据表。": "navigation_request",
        "帮我把风险等级改成高风险。": "unsupported",
        "今天晚上吃什么？": "unsupported",
    }

    for question, expected in cases.items():
        result = router.classify(question)
        assert result.intent == expected
        assert result.confidence > 0

