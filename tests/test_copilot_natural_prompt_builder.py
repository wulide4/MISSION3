from __future__ import annotations

import json

from isd.application.copilot_natural_prompt_builder import CopilotNaturalPromptBuilder
from isd.domain.copilot_response import CopilotResponse


def _local_response() -> CopilotResponse:
    return CopilotResponse(
        intent="current_event_explanation",
        confidence=0.9,
        answer_mode="local_controlled_plan",
        sections=[{"type": "system_fact", "title": "事件", "content": "SHAO 与 WUHN 支持区域事件。"}],
        references=[
            {"type": "EV", "id": "EV-003", "title": "证据"},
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


def test_prompt_builder_compacts_and_sanitizes_inputs() -> None:
    prompt = CopilotNaturalPromptBuilder().build(
        question="这个事件为什么有区域支持？",
        local_response=_local_response(),
        ui_context={
            "page": "project_workspace",
            "task": {"name": "0621", "task_id": "secret", "station_count": 9},
            "selected_object": {"type": "regional_event", "label": "09:46—10:41", "member_stations": ["SHAO", "WUHN"]},
            "active_layer": {"layer_id": "dixsg_grid", "name": "DIXSG 网格"},
            "time_scope": {"scope": "selected_event", "label": "当前事件"},
        },
        evidence_package={
            "evidence": [
                {"evidence_id": "EV-003", "metric": "IAATR", "station": "WUHN", "exceedance_ratio": 23.8}
            ]
        },
    )
    payload = json.loads(prompt)

    assert payload["input"]["grounding_hint_local_only"] == "mixed"
    assert "task_id" not in prompt
    assert "EV-003" in prompt
    assert payload["input"]["local_controlled_answer"]["available_actions"][0]["action_id"] == "workspace.evidence.open_chart"
    assert "preferred" not in payload["output"]
    assert "grounding_mode" not in payload["output"]
    assert payload["output"]["message"] == "自然语言回答"
    assert "source_ids" not in payload["output"]


def test_grounding_hint_general_for_general_professional_question() -> None:
    hint = CopilotNaturalPromptBuilder().grounding_hint(
        question="PPP 收敛一般会受哪些电离层因素影响？",
        local_response=CopilotResponse(
            intent="metric_explanation",
            confidence=0.8,
            answer_mode="local_controlled_plan",
            references=[],
        ),
        ui_context={},
        evidence_package=None,
    )

    assert hint == "general"
