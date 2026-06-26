from __future__ import annotations

from isd.application.copilot_cloud_enhancer import CopilotCloudEnhancer, normalize_cloud_text
from isd.application.copilot_response_validator import CopilotResponseValidator
from isd.domain.copilot_response import CopilotResponse


class FakeAdapter:
    model = "fake-model"

    def __init__(self, response):
        self.response = response
        self.calls = 0
        self.max_tokens = 600
        self.temperature = 0.2

    def generate(self, prompt: str, *, timeout_sec: int = 20):
        assert "task_id" not in prompt
        self.calls += 1
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _local_response(intent: str = "current_event_explanation") -> CopilotResponse:
    return CopilotResponse(
        intent=intent,
        confidence=0.9,
        answer_mode="local_controlled_plan",
        sections=[{"type": "system_fact", "title": "事件", "content": "SHAO 与 WUHN 支持区域事件。"}],
        references=[
            {"type": "EV", "id": "EV-003", "title": "证据"},
            {"type": "EV", "id": "EV-006", "title": "证据"},
            {"type": "SAFE", "id": "SAFE-007", "title": "区域范围限制"},
            {"type": "UI", "id": "UI-SELECTED-OBJECT", "title": "当前事件"},
        ],
        suggested_actions=[
            {
                "action_id": "workspace.evidence.open_chart",
                "help_id": "HELP-RESULT-003",
                "label": "查看指标曲线",
                "permission_level": "L1",
                "enabled": True,
                "requires_confirmation": False,
                "params": {"metric": "IAATR"},
            }
        ],
        limitations=["区域支持范围不是精确扰动边界。"],
    )


def _evidence() -> dict:
    return {
        "evidence": [
            {"evidence_id": "EV-003", "metric": "IAATR"},
            {"evidence_id": "EV-006", "metric": "IAATR"},
        ]
    }


def test_json_success_uses_cloud_message_but_local_sources_actions_and_cache() -> None:
    adapter = FakeAdapter({"message": "这次区域事件由 SHAO 和 WUHN 在相近时间窗内共同支持。", "follow_up_suggestions": ["查看 DIXSG 图层"]})
    enhancer = CopilotCloudEnhancer(adapter=adapter)

    result, reason = enhancer.enhance(
        question="这个事件为什么有区域支持？",
        local_response=_local_response(),
        ui_context={"selected_object": {"type": "regional_event"}},
        evidence_package=_evidence(),
    )
    cached, cached_reason = enhancer.enhance(
        question="这个事件为什么有区域支持？",
        local_response=_local_response(),
        ui_context={"selected_object": {"type": "regional_event"}},
        evidence_package=_evidence(),
    )

    assert reason is None
    assert result is not None
    assert result.message.startswith("这次区域事件")
    assert result.grounding_mode == "mixed"
    assert "EV-003" in result.source_ids
    assert result.actions[0]["action_id"] == "workspace.evidence.open_chart"
    assert result.status == "cloud_enhanced"
    assert adapter.calls == 1
    assert cached_reason is None
    assert cached is not None
    assert cached.status == "cache_hit"


def test_normalize_standard_message_json() -> None:
    message, followups, reason = normalize_cloud_text('{"message": "自然回答"}')

    assert message == "自然回答"
    assert followups == []
    assert reason is None


def test_normalize_preferred_message_json() -> None:
    raw = {
        "preferred": {
            "message": "当前监测时段总览：任务 0621 已完成。",
            "follow_up_suggestions": ["可以查看某个站点吗？"],
        }
    }

    message, followups, reason = normalize_cloud_text(raw)

    assert message == "当前监测时段总览：任务 0621 已完成。"
    assert followups == ["可以查看某个站点吗？"]
    assert reason is None


def test_normalize_python_dict_string() -> None:
    raw = "{'preferred': {'message': '当前监测时段总览：任务 0621 已完成。', 'follow_up_suggestions': ['可以查看某个站点吗？']}}"

    message, followups, reason = normalize_cloud_text(raw)

    assert message == "当前监测时段总览：任务 0621 已完成。"
    assert followups == ["可以查看某个站点吗？"]
    assert reason is None


def test_normalize_code_fence_json() -> None:
    raw = '```json\n{"preferred": {"message": "自然回答"}}\n```'

    message, _followups, reason = normalize_cloud_text(raw)

    assert message == "自然回答"
    assert reason is None


def test_normalize_message_dict() -> None:
    message, _followups, reason = normalize_cloud_text({"message": {"content": "自然回答"}})

    assert message == "自然回答"
    assert reason is None


def test_normalize_plain_safe_text() -> None:
    raw = "当前任务已识别多个站点事件和区域事件，建议优先查看成员站点曲线。"

    message, followups, reason = normalize_cloud_text(raw)

    assert message == raw
    assert followups == []
    assert reason is None


def test_screenshot_like_preferred_shell_is_unwrapped() -> None:
    raw = '{"preferred": {"message": "当前监测时段总览：任务0621已完成，覆盖17个站点。", "follow_up_suggestions": ["可以查看某个站点的详细事件吗？", "哪些区域有扰动事件？"]}}'

    message, followups, reason = normalize_cloud_text(raw)

    assert message == "当前监测时段总览：任务0621已完成，覆盖17个站点。"
    assert followups == ["可以查看某个站点的详细事件吗？", "哪些区域有扰动事件？"]
    assert reason is None
    assert "preferred" not in message


def test_code_fence_json_is_accepted_without_format_error() -> None:
    text = '```json\n{"message": "这次事件可以先查看成员站点曲线。"}\n```'
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter(text)).enhance(
        question="这个事件怎么看？",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )

    assert reason is None
    assert result is not None
    assert "成员站点曲线" in result.message


def test_non_json_safe_text_is_accepted_as_message() -> None:
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter("这次区域事件主要由两个成员站点共同支持，建议先查看证据表和指标曲线。")).enhance(
        question="自然回答",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )

    assert reason is None
    assert result is not None
    assert result.status == "cloud_enhanced_text"


def test_non_json_unsafe_text_falls_back() -> None:
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter("该事件造成约 10 cm 定位误差。")).enhance(
        question="影响多大？",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )

    assert result is None
    assert reason and "安全处理" in reason


def test_general_missing_scope_note_is_soft_repaired() -> None:
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter({"message": "PPP 通常会受到电离层延迟、卫星几何和观测质量影响。"})).enhance(
        question="PPP 一般受什么影响？",
        local_response=_local_response(intent="metric_explanation"),
        evidence_package=None,
    )

    assert reason is None
    assert result is not None
    assert "通用专业说明，不代表当前任务结论。" in result.safety_notes


def test_new_action_and_ev999_are_blocked() -> None:
    bad = {
        "message": "可以参考 EV-999，并打开删除事件操作。",
        "source_ids": ["EV-999"],
        "actions": [{"action_id": "danger.delete", "permission_level": "L3"}],
    }
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter(bad)).enhance(
        question="这个事件怎么看？",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )

    assert result is None
    assert reason and "安全处理" in reason


def test_s4c_standard_s4_is_blocked() -> None:
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter({"message": "S4C 是标准 S4 幅度闪烁指数。"})).enhance(
        question="S4C 是什么？",
        local_response=_local_response(intent="metric_explanation"),
        evidence_package=None,
    )

    assert result is None
    assert reason and "安全处理" in reason


def test_validator_cloud_message_hard_and_soft_rules() -> None:
    validator = CopilotResponseValidator()
    hard = validator.validate_cloud_message(
        "定位误差 10 cm，区域是精确扰动边界。",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )
    soft = validator.validate_cloud_message(
        "S4C 在这个事件中有超阈表现。",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )

    assert hard.errors
    assert not soft.errors
    assert soft.warnings


def test_adapter_failure_keeps_local_answer() -> None:
    result, reason = CopilotCloudEnhancer(adapter=FakeAdapter(RuntimeError("timeout"))).enhance(
        question="这个事件怎么看？",
        local_response=_local_response(),
        evidence_package=_evidence(),
    )

    assert result is None
    assert reason and "本地回答" in reason
