from __future__ import annotations

from isd.application.copilot_response_validator import CopilotResponseValidator
from isd.domain.copilot_response import CopilotResponse


def _evidence() -> dict:
    return {"evidence": [{"evidence_id": "EV-001", "metric": "ROTI"}]}


def _ui() -> dict:
    return {
        "active_layer": {"layer_id": "roti_station_stat"},
        "available_actions": [{"action_id": "workspace.evidence.open_chart"}],
    }


def test_validator_accepts_valid_response() -> None:
    response = CopilotResponse(
        intent="evidence_explanation",
        confidence=0.8,
        answer_mode="local_controlled_plan",
        sections=[{"type": "system_fact", "title": "证据", "content": "EV-001 ROTI"}],
        references=[
            {"type": "EV", "id": "EV-001", "title": "证据"},
            {"type": "KB", "id": "KB-LAYER-004", "title": "ROTI 测站统计"},
            {"type": "UI", "id": "UI-ACTIVE-LAYER", "title": "当前图层"},
        ],
        suggested_actions=[
            {
                "action_id": "workspace.evidence.open_chart",
                "permission_level": "L1",
                "enabled": True,
                "requires_confirmation": False,
            }
        ],
    )

    result = CopilotResponseValidator().validate(response, evidence_package=_evidence(), ui_context=_ui())

    assert result.errors == []


def test_validator_rejects_unknown_ev() -> None:
    response = CopilotResponse(
        intent="evidence_explanation",
        confidence=0.8,
        answer_mode="local_controlled_plan",
        references=[{"type": "EV", "id": "EV-999", "title": "证据"}],
    )

    result = CopilotResponseValidator().validate(response, evidence_package=_evidence(), ui_context=_ui())

    assert any("EV-999" in item for item in result.errors)


def test_validator_rejects_unsafe_text_and_l2_without_confirmation() -> None:
    response = CopilotResponse(
        intent="navigation_request",
        confidence=0.8,
        answer_mode="local_controlled_plan",
        sections=[{"type": "system_fact", "title": "错误", "content": "S4C 是标准 S4，定位误差 10 cm。"}],
        suggested_actions=[
            {
                "action_id": "workspace.analysis.reanalysis_dialog",
                "permission_level": "L2",
                "enabled": True,
                "requires_confirmation": False,
            }
        ],
    )

    result = CopilotResponseValidator().validate(response, evidence_package=_evidence(), ui_context=_ui())

    assert any("定位误差" in item for item in result.errors)
    assert any("S4C" in item for item in result.errors)
    assert any("L2" in item for item in result.errors)


def test_validator_rejects_l3_enabled() -> None:
    response = CopilotResponse(
        intent="navigation_request",
        confidence=0.8,
        answer_mode="local_controlled_plan",
        suggested_actions=[
            {
                "action_id": "danger.delete",
                "permission_level": "L3",
                "enabled": True,
                "requires_confirmation": True,
            }
        ],
    )

    result = CopilotResponseValidator().validate(response, evidence_package=_evidence(), ui_context=_ui())

    assert any("L3" in item for item in result.errors)

