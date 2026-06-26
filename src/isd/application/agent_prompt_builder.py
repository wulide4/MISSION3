from __future__ import annotations

import json
from typing import Any


AGENT_OUTPUT_SCHEMA = {
    "question_id": "risk_reason",
    "conclusion": "只基于 compact Evidence Package 的结论解释",
    "key_evidence": [{"evidence_id": "EV-001", "text": "证据说明"}],
    "limitations": "数据限制与科学表达边界",
    "gnss_impact": "GNSS 作业风险提示，不量化定位误差",
    "recommended_checks": "建议检查项",
    "evidence_ids": ["EV-001"],
}

COMPACT_INSTRUCTIONS = [
    "只能依据 compact_evidence_package 回答。",
    "不得修改风险等级、可信度、阈值、事件结论或证据项。",
    "所有关键证据必须引用 compact_evidence_package 中存在的 evidence_id。",
    "S4C 必须写为 S4C（SNR 波动代理），不得写成标准 S4。",
    "不得量化定位误差，不得写定位失败、定位一定失败、固定失败。",
    "不得把区域事件范围写成精确扰动边界。",
    "输出必须是合法 JSON，不要输出 Markdown 或额外说明。",
]


def build_agent_prompt(question_id: str, evidence_package: dict[str, Any]) -> str:
    """Build a compact controlled prompt for one fixed question."""

    compact_package = build_agent_compact_package(evidence_package, question_id)
    payload = {
        "role": "controlled_evidence_interpreter",
        "question_id": question_id,
        "instructions": COMPACT_INSTRUCTIONS,
        "output_schema": {**AGENT_OUTPUT_SCHEMA, "question_id": question_id},
        "compact_evidence_package": compact_package,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def build_agent_compact_package(package: dict[str, Any], question_id: str) -> dict[str, Any]:
    """Return only the Evidence Package fields needed by the current question.

    The compact package deliberately excludes internal ids, local paths, full
    series summaries and verbose provenance. It is still traceable because all
    evidence rows keep their evidence_id.
    """

    event = package.get("event") or {}
    conclusion = package.get("deterministic_conclusion") or {}
    evidence = _top_evidence(package, limit=3)
    limitations = [str(item) for item in (package.get("limitations") or [])[:4]]
    impact = package.get("observation_impact") or {}
    spatial = package.get("spatial_context") or {}

    base: dict[str, Any] = {
        "schema_version": package.get("schema_version"),
        "package_type": package.get("package_type"),
        "event": _compact_event(event),
        "required_evidence_ids": [str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")],
    }

    if question_id == "risk_reason":
        base.update(
            {
                "deterministic_conclusion": {
                    "summary": conclusion.get("summary"),
                    "decision_source": conclusion.get("decision_source"),
                },
                "evidence": evidence,
                "limitations": limitations[:2],
            }
        )
    elif question_id == "key_evidence":
        base.update({"evidence": evidence, "limitations": limitations[:2]})
    elif question_id == "regional_reason":
        base.update(
            {
                "deterministic_conclusion": {
                    "regional_support": conclusion.get("regional_support"),
                    "summary": conclusion.get("summary"),
                },
                "regional_context": {
                    "member_stations": event.get("stations") or [],
                    "regional_extent_note": spatial.get("regional_support_area"),
                },
                "evidence": evidence,
                "limitations": [item for item in limitations if "边界" in item or "区域" in item][:2]
                or limitations[:2],
            }
        )
    elif question_id == "gnss_impact":
        base.update(
            {
                "observation_impact": _compact_impact(impact),
                "evidence": evidence,
                "limitations": limitations,
            }
        )
    elif question_id == "limitations":
        base.update(
            {
                "limitations": limitations,
                "science_constraints": {
                    "s4c": "S4C 为 SNR 波动代理，不等同于专业闪烁接收机输出的标准 S4。",
                    "positioning": "当前版本未接入定位解算结果，不能量化定位误差。",
                    "regional_boundary": "区域事件范围不是精确扰动边界。",
                },
                "observation_impact": _compact_impact(impact),
                "spatial_note": spatial.get("regional_support_area"),
                "evidence": evidence[:2],
            }
        )
    else:
        base.update({"evidence": evidence, "limitations": limitations[:2]})

    return _drop_empty(base)


def _compact_event(event: dict[str, Any]) -> dict[str, Any]:
    return _drop_empty(
        {
            "event_type": event.get("event_type"),
            "risk_level": event.get("risk_level"),
            "confidence": event.get("confidence"),
            "start_time": event.get("start_time"),
            "end_time": event.get("end_time"),
            "stations": event.get("stations") or [],
            "trigger_metrics": event.get("trigger_metrics") or [],
        }
    )


def _compact_impact(impact: dict[str, Any]) -> dict[str, Any]:
    return _drop_empty(
        {
            "scope": impact.get("scope"),
            "supporting_stations": impact.get("supporting_stations"),
            "result_missing_ratio": impact.get("result_missing_ratio"),
            "valid_samples": impact.get("valid_samples"),
            "effective_metric_satellites": impact.get("effective_metric_satellites"),
            "trigger_strength": impact.get("trigger_strength"),
            "statement": impact.get("statement"),
        }
    )


def _top_evidence(package: dict[str, Any], *, limit: int) -> list[dict[str, Any]]:
    evidence = [item for item in package.get("evidence") or [] if isinstance(item, dict)]
    selected = sorted(
        evidence,
        key=lambda item: (
            float(item.get("exceedance_ratio") or 0),
            float(item.get("weight") or 0),
        ),
        reverse=True,
    )[:limit]
    return [_compact_evidence(item) for item in selected]


def _compact_evidence(item: dict[str, Any]) -> dict[str, Any]:
    return _drop_empty(
        {
            "evidence_id": item.get("evidence_id"),
            "metric": item.get("metric"),
            "metric_label": item.get("metric_label") or item.get("metric"),
            "station": item.get("station"),
            "peak": item.get("peak"),
            "threshold": item.get("threshold"),
            "exceedance_ratio": item.get("exceedance_ratio"),
            "weight": item.get("weight"),
            "s4c_proxy": item.get("s4c_proxy"),
        }
    )


def _drop_empty(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _drop_empty(item)
            for key, item in value.items()
            if item not in (None, "", [], {})
        }
    if isinstance(value, list):
        return [_drop_empty(item) for item in value if item not in (None, "", [], {})]
    return value
