from __future__ import annotations

import json
import re
from typing import Any


REQUIRED_FIELDS = {
    "question_id",
    "conclusion",
    "key_evidence",
    "limitations",
    "gnss_impact",
    "recommended_checks",
    "evidence_ids",
}

INTERNAL_FIELD_PATTERNS = (
    r"task_id",
    r"result_id",
    r"project_id",
    r"数据库主键",
)

FORBIDDEN_TEXT_PATTERNS = (
    r"定位一定失败",
    r"定位失败",
    r"固定失败",
    r"定位误差\s*[:：]?\s*\d",
    r"\d+(\.\d+)?\s*(cm|厘米|m|米)\s*定位",
)


def coerce_agent_response(response: Any) -> dict[str, Any] | None:
    if isinstance(response, dict):
        return response
    if not isinstance(response, str):
        return None
    text = response.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"```$", "", text).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def validate_agent_response(
    response: Any,
    evidence_package: dict[str, Any],
    expected_question_id: str,
) -> list[str]:
    data = coerce_agent_response(response)
    if data is None:
        return ["Agent 输出不是合法 JSON 对象。"]

    issues: list[str] = []
    missing = sorted(REQUIRED_FIELDS - set(data.keys()))
    if missing:
        issues.append("Agent 输出缺少必需字段：" + "、".join(missing))

    if data.get("question_id") != expected_question_id:
        issues.append("Agent 输出 question_id 与当前固定问题不一致。")

    valid_ids = {
        str(item.get("evidence_id"))
        for item in evidence_package.get("evidence") or []
        if item.get("evidence_id")
    }
    response_ids = [str(item) for item in data.get("evidence_ids") or [] if item]
    if not response_ids:
        issues.append("Agent 输出缺少 evidence_id。")
    for evidence_id in response_ids:
        if evidence_id not in valid_ids:
            issues.append(f"Agent 引用了不存在的 evidence_id：{evidence_id}")

    key_evidence = data.get("key_evidence")
    if not isinstance(key_evidence, list):
        issues.append("key_evidence 必须是列表。")
    else:
        for item in key_evidence:
            if not isinstance(item, dict):
                issues.append("key_evidence 每一项必须是对象。")
                continue
            evidence_id = str(item.get("evidence_id") or "")
            if not evidence_id:
                issues.append("key_evidence 存在缺少 evidence_id 的证据项。")
            elif evidence_id not in valid_ids:
                issues.append(f"key_evidence 引用了不存在的 evidence_id：{evidence_id}")

    all_text = _flatten_text(data)
    for pattern in INTERNAL_FIELD_PATTERNS:
        if re.search(pattern, all_text, flags=re.IGNORECASE):
            issues.append(f"Agent 输出包含内部字段：{pattern}")
            break

    for pattern in FORBIDDEN_TEXT_PATTERNS:
        if re.search(pattern, all_text, flags=re.IGNORECASE):
            issues.append(f"Agent 输出包含禁用影响表述：{pattern}")
            break

    if "S4C" in all_text and not _has_s4c_proxy_label(all_text):
        issues.append("S4C 必须表述为 S4C（SNR 波动代理）。")
    if "S4C" in all_text and re.search(r"标准\s*S4|幅度闪烁指数\s*S4", all_text) and "不等同" not in all_text:
        issues.append("不得把 S4C 写成标准 S4。")
    if "精确扰动边界" in all_text and not any(
        phrase in all_text for phrase in ("不代表精确扰动边界", "不是精确扰动边界")
    ):
        issues.append("不得把区域事件范围写成精确扰动边界。")

    event = evidence_package.get("event") or {}
    source_risk = str(event.get("risk_level") or "")
    if data.get("risk_level") and str(data.get("risk_level")) != source_risk:
        issues.append("Agent 输出试图修改风险等级。")
    if data.get("confidence") is not None and not _confidence_value_matches(data.get("confidence"), event.get("confidence")):
        issues.append("Agent 输出试图修改可信度。")

    return issues


def _flatten_text(value: Any) -> str:
    if isinstance(value, dict):
        return "\n".join(_flatten_text(item) for item in value.values())
    if isinstance(value, list):
        return "\n".join(_flatten_text(item) for item in value)
    return str(value)


def _has_s4c_proxy_label(text: str) -> bool:
    normalized = text.lower()
    return any(token in text for token in ("代理", "SNR 波动", "信噪比波动")) or "proxy" in normalized


def _confidence_value_matches(value: Any, expected: Any) -> bool:
    try:
        expected_number = float(expected)
    except (TypeError, ValueError):
        return True
    expected_percent = expected_number * 100 if expected_number <= 1 else expected_number
    expected_fraction = expected_number if expected_number <= 1 else expected_number / 100
    text = str(value).strip()
    percent_match = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    if percent_match:
        return abs(float(percent_match.group(1)) - expected_percent) <= 0.51
    numeric_match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not numeric_match:
        return True
    number = float(numeric_match.group(1))
    return abs(number - expected_percent) <= 0.51 or abs(number - expected_fraction) <= 0.005
