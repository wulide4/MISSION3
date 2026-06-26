from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from isd.application.agent_adapter import ExternalAgentAdapter
from isd.application.agent_config_service import AgentConfig
from isd.application.agent_prompt_builder import build_agent_prompt
from isd.application.agent_response_validator import validate_agent_response

AGENT_REQUEST_TIMEOUT_SEC = 10
_AGENT_RESPONSE_CACHE: dict[str, dict[str, Any]] = {}

FIXED_QUESTIONS = [
    ("risk_reason", "为什么判定为当前风险等级？"),
    ("key_evidence", "哪些证据最关键？"),
    ("regional_reason", "为什么形成 / 未形成区域事件？"),
    ("gnss_impact", "对 GNSS 作业有什么潜在影响？"),
    ("limitations", "当前结论有哪些限制？"),
]

UNSAFE_PATTERNS = (
    r"task_id",
    r"result_id",
    r"project_id",
    r"定位一定失败",
    r"定位失败",
    r"固定失败",
    r"定位误差\s*[:：]?\s*\d",
    r"\d+(\.\d+)?\s*(cm|厘米|m|米)\s*定位",
)


def _agent_cache_key(*, question_id: str, model: str, prompt: str) -> str:
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return f"{question_id}:{model}:{digest}"


def _has_s4c_proxy_label(text: str) -> bool:
    normalized = text.lower()
    return any(token in text for token in ("代理", "SNR 波动", "信噪比波动")) or "proxy" in normalized


def _friendly_agent_error(exc: Exception) -> str:
    text = str(exc)
    lower = text.lower()
    if "401" in text or "authorization" in lower or "unauthorized" in lower:
        return "API Key 无效或无权限。"
    if "timeout" in lower or "timed out" in lower or "超时" in text:
        return "请求超时。"
    if "返回格式异常" in text or "json" in lower:
        return "返回格式异常，已自动重试一次。"
    if "urlopen error" in lower or "connection" in lower or "network" in lower or "连接" in text:
        return "网络连接失败。"
    return "服务暂时不可用。"


@dataclass
class EvidenceInterpretationService:
    """Deterministic interpreter for Evidence Packages.

    This service does not call an LLM. It turns a validated package into fixed,
    evidence-referenced explanations.
    """

    def interpret_package(self, package: dict[str, Any], package_issues: list[str] | None = None) -> dict[str, Any]:
        package_issues = package_issues or []
        if package_issues:
            return {
                "title": "智能解读不可用",
                "notice": "当前证据包未通过校验，请先查看证据包。",
                "package_issues": package_issues,
                "answers": [],
                "valid": False,
            }

        answers = [
            self._answer_risk_reason(package),
            self._answer_key_evidence(package),
            self._answer_regional_reason(package),
            self._answer_gnss_impact(package),
            self._answer_limitations(package),
        ]

        valid_answers: list[dict[str, Any]] = []
        any_invalid = False
        for answer in answers:
            issues = self.validate_answer(answer.get("answer", ""), package, answer.get("evidence_ids") or [])
            answer["validation_issues"] = issues
            if issues:
                any_invalid = True
                answer["answer"] = "智能解读未通过证据约束校验，请查看证据包或确定性摘要。"
            valid_answers.append(answer)

        return {
            "title": "智能解读 · 当前事件",
            "notice": (
                "证据约束生成，不参与事件判定。当前内容基于确定性 Evidence Package 生成，"
                "并经过输出校验；不能修改风险等级、可信度和事件结论。"
            ),
            "mode": "本地证据约束解读",
            "future_mode": "受控 Agent 模型",
            "package_issues": [],
            "answers": valid_answers,
            "valid": not any_invalid,
        }

    def build_output_summary(
        self,
        package: dict[str, Any],
        package_issues: list[str] | None = None,
    ) -> dict[str, Any]:
        """Build a compact report/summary paragraph from a validated package.

        This is still deterministic and local: it only summarizes fields already
        present in the Evidence Package and keeps evidence_id references.
        """

        package_issues = package_issues or []
        if package_issues:
            return {
                "valid": False,
                "text": "",
                "evidence_ids": [],
                "validation_issues": package_issues,
                "message": "证据约束解读未通过校验，已跳过写入。",
            }

        event = package.get("event") or {}
        evidence = self._top_evidence(package, limit=3)
        evidence_ids = self._ids(evidence)
        if not evidence_ids:
            return {
                "valid": False,
                "text": "",
                "evidence_ids": [],
                "validation_issues": ["当前证据包暂无可引用的 evidence_id。"],
                "message": "证据约束解读未通过校验，已跳过写入。",
            }

        risk = str(event.get("risk_level") or "当前风险")
        event_type = str(event.get("event_type") or "")
        metric_names = self._metric_names(evidence)
        trigger_text = self._compact_trigger_text(evidence)
        basis = "、".join(evidence_ids)
        impact = self._impact_brief(package)

        if event_type == "regional_event":
            stations = [str(item) for item in (event.get("stations") or []) if item]
            station_text = "、".join(stations[:4]) if stations else "多个成员测站"
            if len(stations) > 4:
                station_text += "等"
            text = (
                "证据约束解读\n"
                "本节基于 Evidence Package 生成，不参与事件判定。\n"
                f"该区域事件由 {station_text} 在相近时间窗内共同支持，说明扰动具有一定空间一致性。"
                f"主要证据来自 {metric_names} 等指标超阈。{trigger_text}"
                "建议对该区域和时段内 CORS 站网观测质量进行复核，并结合外部空间天气信息和定位解算质量进一步研判。"
                "该解读不代表精确扰动边界，也不量化定位误差。\n"
                f"依据：{basis}"
            )
        else:
            station_values = [str(item) for item in (event.get("stations") or []) if item]
            station = str(event.get("station") or event.get("station_id") or (station_values[0] if station_values else "当前测站"))
            text = (
                "证据约束解读\n"
                "本节基于 Evidence Package 生成，不参与事件判定。\n"
                f"该事件为{risk}站点级关注事件，主要由 {metric_names} 共同触发。{trigger_text}"
                "当前事件尚未形成多站一致的区域扰动。"
                f"建议对 {station} 站该时段内的高精度 GNSS 作业数据进行质量复核。"
                f"{impact}该解读不量化定位误差。\n"
                f"依据：{basis}"
            )

        issues = self.validate_answer(text, package, evidence_ids)
        return {
            "valid": not issues,
            "text": text if not issues else "",
            "evidence_ids": evidence_ids,
            "validation_issues": issues,
            "message": "证据约束解读未通过校验，已跳过写入。" if issues else "",
        }

    def interpret_package_with_agent(
        self,
        package: dict[str, Any],
        package_issues: list[str] | None = None,
        *,
        use_agent: bool = False,
        agent_config: AgentConfig | None = None,
        timeout_sec: int = 20,
        question_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        local_result = self.interpret_package(package, package_issues)
        local_result["mode"] = "本地证据约束解读"
        local_result["fallback"] = False
        if package_issues:
            return local_result
        if not use_agent:
            return local_result

        external = ExternalAgentAdapter.from_config(agent_config) if agent_config is not None else ExternalAgentAdapter.from_env()
        if external is None:
            local_result["fallback"] = True
            local_result["agent_status"] = "受控 Agent 未启用或 API Key 未配置，已回退到本地证据约束解读。"
            return local_result
        configured_timeout = agent_config.timeout_sec if agent_config is not None else timeout_sec
        timeout = max(5, min(configured_timeout, AGENT_REQUEST_TIMEOUT_SEC))

        try:
            answer_map = {str(item.get("id")): dict(item) for item in local_result.get("answers") or []}
            requested = set(question_ids or [question_id for question_id, _ in FIXED_QUESTIONS])
            used_cache = False
            for question_id, question in FIXED_QUESTIONS:
                if question_id not in requested:
                    continue
                prompt = build_agent_prompt(question_id, package)
                cache_key = _agent_cache_key(
                    question_id=question_id,
                    model=external.model or "",
                    prompt=prompt,
                )
                cached_response = _AGENT_RESPONSE_CACHE.get(cache_key)
                if cached_response is not None:
                    response = dict(cached_response)
                    used_cache = True
                else:
                    response = external.generate(prompt, timeout_sec=timeout)
                response_issues = validate_agent_response(response, package, question_id)
                if response_issues:
                    return self._fallback_result(local_result, "受控 Agent 输出未通过证据约束校验，已回退到本地证据约束解读。", response_issues)
                answer = self._answer_from_agent_response(question_id, question, response)
                text_issues = self.validate_answer(answer.get("answer", ""), package, answer.get("evidence_ids") or [])
                if text_issues:
                    return self._fallback_result(local_result, "受控 Agent 输出未通过证据约束校验，已回退到本地证据约束解读。", text_issues)
                if cached_response is None:
                    _AGENT_RESPONSE_CACHE[cache_key] = dict(response)
                answer_map[question_id] = answer
        except Exception as exc:  # noqa: BLE001
            return self._fallback_result(
                local_result,
                f"云端增强解读不可用，已回退到本地证据约束解读：{_friendly_agent_error(exc)}",
                [],
            )

        answers = [answer_map.get(question_id) for question_id, _ in FIXED_QUESTIONS if answer_map.get(question_id)]
        return {
            "title": "智能解读 · 当前事件",
            "notice": (
                "受控 Agent 解读，不参与事件判定。当前内容基于确定性 Evidence Package 生成，"
                "并经过输出校验；不能修改风险等级、可信度和事件结论。"
            ),
            "mode": "受控 Agent 解读",
            "future_mode": "受控 Agent 模型",
            "package_issues": [],
            "answers": answers,
            "valid": True,
            "fallback": False,
            "agent_status": "已使用缓存的云端增强解读。" if used_cache else "受控 Agent 输出已通过证据约束校验。",
            "agent_cache_hit": used_cache,
        }

    def _fallback_result(self, local_result: dict[str, Any], message: str, issues: list[str]) -> dict[str, Any]:
        local_result = dict(local_result)
        local_result["fallback"] = True
        detail = "；".join(str(item) for item in issues[:2] if item)
        local_result["agent_status"] = f"{message} 校验问题：{detail}" if detail else message
        local_result["agent_validation_issues"] = issues
        local_result["mode"] = "本地证据约束解读"
        return local_result

    def _answer_from_agent_response(self, question_id: str, question: str, response: dict[str, Any]) -> dict[str, Any]:
        evidence_ids = [str(item) for item in response.get("evidence_ids") or [] if item]
        key_evidence_rows = []
        for item in response.get("key_evidence") or []:
            if isinstance(item, dict):
                evidence_id = str(item.get("evidence_id") or "")
                text = str(item.get("text") or "")
                if evidence_id and text:
                    key_evidence_rows.append(f"- {evidence_id}：{text}")
        answer = self._format_answer(
            conclusion=str(response.get("conclusion") or "当前证据包中缺少支撑该问题的确定性证据，无法给出进一步结论。"),
            key_evidence="\n".join(key_evidence_rows) or "当前证据包中缺少支撑该问题的确定性证据，无法给出进一步结论。",
            limitations=str(response.get("limitations") or "当前证据包未提供更多限制说明。"),
            impact=str(response.get("gnss_impact") or "当前证据包中的观测影响信息不足。"),
            suggestions=str(response.get("recommended_checks") or "请查看证据包、证据表或确定性摘要。"),
            evidence_ids=evidence_ids,
        )
        return {"id": question_id, "question": question, "answer": answer, "evidence_ids": evidence_ids}

    def validate_answer(self, answer: str, package: dict[str, Any], evidence_ids: list[str]) -> list[str]:
        issues: list[str] = []
        valid_ids = {str(item.get("evidence_id")) for item in package.get("evidence") or [] if item.get("evidence_id")}
        for evidence_id in evidence_ids:
            if evidence_id not in valid_ids:
                issues.append(f"引用了不存在的 evidence_id：{evidence_id}")

        for pattern in UNSAFE_PATTERNS:
            if re.search(pattern, answer, flags=re.IGNORECASE):
                issues.append(f"解读文本包含禁用表达：{pattern}")
                break

        if "S4C" in answer and not _has_s4c_proxy_label(answer):
            issues.append("S4C 必须标注为代理指标。")
        if "S4C" in answer and re.search(r"标准\s*S4|幅度闪烁指数\s*S4", answer) and "不等同" not in answer:
            issues.append("不得把 S4C 写成标准 S4。")
        if "精确扰动边界" in answer and not any(word in answer for word in ("不代表精确扰动边界", "不是精确扰动边界")):
            issues.append("不得把区域范围写成精确扰动边界。")

        event = package.get("event") or {}
        risk = str(event.get("risk_level") or "")
        confidence = self._percent(event.get("confidence"))
        if risk and risk not in answer and "当前结论有哪些限制" not in answer:
            # A soft guard: most explanatory answers should keep the source risk visible.
            pass
        if "重新判定" in answer or "调整为" in answer or "改为" in answer:
            issues.append("智能解读不得修改风险等级或事件结论。")
        if confidence != "—" and "可信度" in answer and not self._confidence_matches(answer, event.get("confidence")):
            issues.append("可信度表达与证据包不一致。")
        return issues

    def _answer_risk_reason(self, package: dict[str, Any]) -> dict[str, Any]:
        event = package.get("event") or {}
        conclusion = package.get("deterministic_conclusion") or {}
        evidence = self._top_evidence(package, limit=3)
        ids = self._ids(evidence)
        if not evidence:
            return self._unsupported_answer("risk_reason", "为什么判定为当前风险等级？")

        evidence_text = "；".join(self._evidence_sentence(item) for item in evidence)
        answer = self._format_answer(
            conclusion=(
                f"该事件风险等级为{event.get('risk_level') or '未知'}，可信度为{self._percent(event.get('confidence'))}。"
                "风险等级来自确定性规则和证据链，智能解读不参与判定。"
            ),
            key_evidence=evidence_text,
            limitations=self._limitations_brief(package),
            impact=self._impact_brief(package),
            suggestions="建议结合证据表、指标曲线和事件时段复核该结论。",
            evidence_ids=ids,
            extra=str(conclusion.get("summary") or ""),
        )
        return {"id": "risk_reason", "question": "为什么判定为当前风险等级？", "answer": answer, "evidence_ids": ids}

    def _answer_key_evidence(self, package: dict[str, Any]) -> dict[str, Any]:
        evidence = self._top_evidence(package, limit=3)
        ids = self._ids(evidence)
        if not evidence:
            return self._unsupported_answer("key_evidence", "哪些证据最关键？")
        rows = "\n".join(f"- {self._evidence_sentence(item)}" for item in evidence)
        answer = self._format_answer(
            conclusion="最关键证据按超阈倍数和权重排序，优先关注超阈倍数较高的触发指标。",
            key_evidence=rows,
            limitations=self._limitations_brief(package),
            impact=self._impact_brief(package),
            suggestions="建议优先查看这些证据对应的指标曲线和事件窗口。",
            evidence_ids=ids,
        )
        return {"id": "key_evidence", "question": "哪些证据最关键？", "answer": answer, "evidence_ids": ids}

    def _answer_regional_reason(self, package: dict[str, Any]) -> dict[str, Any]:
        event = package.get("event") or {}
        conclusion = package.get("deterministic_conclusion") or {}
        evidence = self._top_evidence(package, limit=3)
        ids = self._ids(evidence)
        if not evidence:
            return self._unsupported_answer("regional_reason", "为什么形成 / 未形成区域事件？")
        if event.get("event_type") == "regional_event":
            stations = "、".join(str(item) for item in event.get("stations") or []) or "多个测站"
            result = (
                f"该事件为区域事件，成员站点包括 {stations}。多个测站在相近时间窗内出现异常，"
                "满足当前确定性区域融合条件。"
            )
            impact = "建议对区域内 CORS 站网观测质量进行时段筛查，并结合外部空间天气信息辅助研判。"
        else:
            result = (
                "该事件为站点级关注事件，当前证据包未显示其满足多站时空一致性条件，"
                "因此尚未形成区域事件。"
            )
            impact = "建议先复核该站点事件窗口内的高精度 GNSS 作业质量。"
        answer = self._format_answer(
            conclusion=result,
            key_evidence=str(conclusion.get("regional_support") or self._evidence_line(evidence)),
            limitations="区域范围仅表示多站支持范围，不代表精确边界。",
            impact=impact,
            suggestions="建议查看地图中的区域事件或站点事件高亮，并核对成员站点证据。",
            evidence_ids=ids,
        )
        return {
            "id": "regional_reason",
            "question": "为什么形成 / 未形成区域事件？",
            "answer": answer,
            "evidence_ids": ids,
        }

    def _answer_gnss_impact(self, package: dict[str, Any]) -> dict[str, Any]:
        evidence = self._top_evidence(package, limit=3)
        ids = self._ids(evidence)
        if not evidence:
            return self._unsupported_answer("gnss_impact", "对 GNSS 作业有什么潜在影响？")
        impact = package.get("observation_impact") or {}
        statement = str(impact.get("statement") or "当前证据包中的观测影响信息不足。")
        details = [
            f"结果缺失率：{impact.get('result_missing_ratio') or '—'}",
            f"有效样本：{impact.get('valid_samples') if impact.get('valid_samples') is not None else '—'}",
            f"有效指标卫星数：{impact.get('effective_metric_satellites') if impact.get('effective_metric_satellites') is not None else '—'}",
            f"触发强度：{impact.get('trigger_strength') or '—'}",
        ]
        answer = self._format_answer(
            conclusion="该事件可作为 GNSS 作业质量复核的风险提示，但不能直接推断定位结果异常。",
            key_evidence="；".join(details),
            limitations=self._limitations_brief(package),
            impact=statement,
            suggestions="建议对事件时段内的高精度 GNSS 作业数据、CORS 站网质量和外部空间天气信息进行辅助复核。",
            evidence_ids=ids,
        )
        return {"id": "gnss_impact", "question": "对 GNSS 作业有什么潜在影响？", "answer": answer, "evidence_ids": ids}

    def _answer_limitations(self, package: dict[str, Any]) -> dict[str, Any]:
        evidence = self._top_evidence(package, limit=3)
        ids = self._ids(evidence)
        limitations = package.get("limitations") or []
        spatial = package.get("spatial_context") or {}
        limit_text = "\n".join(f"- {item}" for item in limitations) or "当前证据包未提供更多限制说明。"
        spatial_note = str(spatial.get("regional_support_area") or "")
        answer = self._format_answer(
            conclusion="当前结论为确定性规则输出，智能解读只负责解释，不改变事件判定。",
            key_evidence=self._evidence_line(evidence) if evidence else "当前证据包没有可引用的证据项。",
            limitations=f"{limit_text}\n- {spatial_note}".strip(),
            impact="当前版本不量化定位误差，结果缺失率也不等同于原始观测缺失率。",
            suggestions="建议在报告中保留这些限制说明，避免把风险提示表述为确定影响。",
            evidence_ids=ids,
        )
        return {"id": "limitations", "question": "当前结论有哪些限制？", "answer": answer, "evidence_ids": ids}

    @staticmethod
    def _format_answer(
        *,
        conclusion: str,
        key_evidence: str,
        limitations: str,
        impact: str,
        suggestions: str,
        evidence_ids: list[str],
        extra: str = "",
    ) -> str:
        basis = "、".join(evidence_ids) if evidence_ids else "当前证据包暂无 evidence_id"
        parts = [
            "结论",
            conclusion,
        ]
        if extra:
            parts.extend(["", extra])
        parts.extend(
            [
                "",
                "关键证据",
                key_evidence or "当前证据包中缺少支撑该问题的确定性证据，无法给出进一步结论。",
                "",
                "数据限制",
                limitations or "当前证据包未提供更多限制说明。",
                "",
                "GNSS 观测影响",
                impact or "当前证据包中的观测影响信息不足。",
                "",
                "建议检查项",
                suggestions,
                "",
                "依据",
                basis,
            ]
        )
        return "\n".join(parts)

    @staticmethod
    def _unsupported_answer(answer_id: str, question: str) -> dict[str, Any]:
        answer = (
            "结论\n"
            "当前证据包中缺少支撑该问题的确定性证据，无法给出进一步结论。\n\n"
            "关键证据\n"
            "—\n\n"
            "数据限制\n"
            "缺少可引用的 evidence_id。\n\n"
            "GNSS 观测影响\n"
            "当前证据包中的观测影响信息不足。\n\n"
            "建议检查项\n"
            "请查看证据包、证据表或确定性摘要。\n\n"
            "依据\n"
            "当前证据包暂无 evidence_id"
        )
        return {"id": answer_id, "question": question, "answer": answer, "evidence_ids": []}

    @staticmethod
    def _top_evidence(package: dict[str, Any], *, limit: int) -> list[dict[str, Any]]:
        evidence = [item for item in package.get("evidence") or [] if isinstance(item, dict)]
        return sorted(
            evidence,
            key=lambda item: (
                float(item.get("exceedance_ratio") or 0),
                float(item.get("weight") or 0),
            ),
            reverse=True,
        )[:limit]

    @staticmethod
    def _ids(evidence: list[dict[str, Any]]) -> list[str]:
        return [str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")]

    @staticmethod
    def _evidence_line(evidence: list[dict[str, Any]]) -> str:
        if not evidence:
            return "当前证据包中缺少支撑该问题的确定性证据，无法给出进一步结论。"
        return "；".join(EvidenceInterpretationService._evidence_sentence(item) for item in evidence)

    @staticmethod
    def _evidence_sentence(item: dict[str, Any]) -> str:
        metric = str(item.get("metric_label") or item.get("metric") or "指标")
        station = str(item.get("station") or "—")
        peak = item.get("peak")
        threshold = item.get("threshold")
        ratio = item.get("exceedance_ratio")
        weight = item.get("weight")
        return (
            f"{item.get('evidence_id')}：{station} 的 {metric} 峰值 {peak if peak is not None else '—'}，"
            f"阈值 {threshold if threshold is not None else '—'}，"
            f"超阈 {ratio if ratio is not None else '—'} 倍，权重 {weight if weight is not None else '—'}"
        )

    @staticmethod
    def _metric_names(evidence: list[dict[str, Any]]) -> str:
        names: list[str] = []
        for item in evidence:
            name = str(item.get("metric_label") or item.get("metric") or "指标")
            if name not in names:
                names.append(name)
        return "、".join(names) if names else "关键指标"

    @staticmethod
    def _compact_trigger_text(evidence: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for item in evidence[:3]:
            metric = str(item.get("metric_label") or item.get("metric") or "指标")
            ratio = item.get("exceedance_ratio")
            if ratio is None:
                continue
            parts.append(f"{metric} 超阈 {ratio} 倍")
        return "，".join(parts) + "。" if parts else ""

    @staticmethod
    def _limitations_brief(package: dict[str, Any]) -> str:
        limitations = package.get("limitations") or []
        return "；".join(str(item) for item in limitations[:3]) or "当前证据包未提供更多限制说明。"

    @staticmethod
    def _impact_brief(package: dict[str, Any]) -> str:
        impact = package.get("observation_impact") or {}
        return str(impact.get("statement") or "当前证据包中的观测影响信息不足。")

    @staticmethod
    def _percent(value: Any) -> str:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return "—"
        return f"{numeric:.0%}"

    @staticmethod
    def _confidence_matches(answer: str, expected: Any) -> bool:
        try:
            value = float(expected)
        except (TypeError, ValueError):
            return True
        expected_percent = value * 100 if value <= 1 else value
        expected_fraction = value if value <= 1 else value / 100
        index = answer.find("可信度")
        if index < 0:
            return True
        snippet = answer[index : index + 40]
        percent_values = [float(match) for match in re.findall(r"(\d+(?:\.\d+)?)\s*%", snippet)]
        if percent_values:
            return any(abs(number - expected_percent) <= 0.51 for number in percent_values)
        numeric_values = [float(match) for match in re.findall(r"(?<!EV-)(?<!EV)(\d+(?:\.\d+)?)", snippet)]
        if not numeric_values:
            return True
        return any(
            abs(number - expected_percent) <= 0.51 or abs(number - expected_fraction) <= 0.005
            for number in numeric_values
        )
