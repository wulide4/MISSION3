from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from isd.application.agent_config_service import AgentConfig
from isd.application.agent_response_validator import coerce_agent_response


class AgentAdapter:
    def generate(self, prompt: str, *, timeout_sec: int = 20) -> dict:
        raise NotImplementedError


class AgentResponseFormatError(RuntimeError):
    """Raised when the provider responds but does not return valid JSON."""


@dataclass
class TemplateAgentAdapter(AgentAdapter):
    """Local deterministic adapter used as a safe fallback."""

    def generate(self, prompt: str, *, timeout_sec: int = 20) -> dict:  # noqa: ARG002
        payload = json.loads(prompt)
        package = payload.get("compact_evidence_package") or payload.get("evidence_package") or {}
        question_id = str(payload.get("question_id") or "")
        evidence = _top_evidence(package)
        evidence_ids = [str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")]
        event = package.get("event") or {}
        risk = str(event.get("risk_level") or "当前风险")
        event_type = str(event.get("event_type") or "")
        metrics = _metric_names(evidence)
        key_rows = [{"evidence_id": item.get("evidence_id"), "text": _evidence_sentence(item)} for item in evidence]

        if question_id == "regional_reason":
            if event_type == "regional_event":
                stations = "、".join(str(item) for item in event.get("stations") or []) or "多个成员测站"
                conclusion = f"该区域事件由 {stations} 在相近时间窗内共同支持，满足当前区域融合条件。"
                impact = "建议对该区域和时段内 CORS 站网观测质量进行复核。"
            else:
                conclusion = "该事件为站点级关注事件，当前证据包未显示多站时空一致性支持，因此尚未形成区域事件。"
                impact = "建议先复核该站点事件窗口内的 GNSS 作业质量。"
        elif question_id == "key_evidence":
            conclusion = "最关键证据按超阈倍数和权重排序，优先关注超阈倍数较高的触发指标。"
            impact = _impact_brief(package)
        elif question_id == "gnss_impact":
            conclusion = "该事件可作为 GNSS 作业质量复核的风险提示，但不能直接推断定位结果异常。"
            impact = _impact_brief(package)
        elif question_id == "limitations":
            conclusion = "当前解读只解释确定性分析结果，不修改风险等级、可信度或事件结论。"
            impact = "当前版本不量化定位误差，结果缺失率也不等同于原始观测缺失率。"
        else:
            conclusion = f"该事件风险等级为{risk}，风险等级来自确定性规则和证据链，受控 Agent 不参与判定。"
            impact = _impact_brief(package)

        return {
            "question_id": question_id,
            "conclusion": conclusion,
            "key_evidence": key_rows,
            "limitations": _limitations_brief(package),
            "gnss_impact": impact,
            "recommended_checks": f"建议结合证据表、指标曲线和事件窗口复核 {metrics} 等触发指标。",
            "evidence_ids": evidence_ids,
            "adapter": "template",
        }


@dataclass
class ExternalAgentAdapter(AgentAdapter):
    base_url: str
    api_key: str = ""
    model: str = ""
    provider: str = "OpenAI-compatible"
    max_tokens: int = 600
    temperature: float = 0.2

    @property
    def endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        return base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    @classmethod
    def from_env(cls) -> "ExternalAgentAdapter | None":
        endpoint = os.getenv("ISD_AGENT_ENDPOINT", "").strip()
        base_url = os.getenv("ISD_AGENT_BASE_URL", "").strip() or endpoint
        if not base_url:
            return None
        return cls(
            base_url=base_url,
            api_key=os.getenv("ISD_AGENT_API_KEY", "").strip(),
            model=os.getenv("ISD_AGENT_MODEL", "").strip(),
            provider=os.getenv("ISD_AGENT_PROVIDER", "OpenAI-compatible").strip() or "OpenAI-compatible",
        )

    @classmethod
    def from_config(cls, config: AgentConfig) -> "ExternalAgentAdapter | None":
        api_key = os.getenv("ISD_AGENT_API_KEY", "").strip() or config.api_key
        base_url = os.getenv("ISD_AGENT_BASE_URL", "").strip() or config.base_url
        model = os.getenv("ISD_AGENT_MODEL", "").strip() or config.model
        if not config.enabled and not os.getenv("ISD_AGENT_ENDPOINT") and not os.getenv("ISD_AGENT_BASE_URL"):
            return None
        if not api_key:
            return None
        if not base_url:
            return None
        return cls(base_url=base_url, api_key=api_key, model=model, provider=config.provider)

    def generate(self, prompt: str, *, timeout_sec: int = 20) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {
            "model": self.model or None,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是受控证据解读器。只能输出合法 JSON，不得输出 Markdown。"
                        "不要使用“定位失败”“固定失败”等词组，即使是否定句；"
                        "请改写为“暂不量化定位结果”或“仅作为质量复核提示”。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        body = {key: value for key, value in body.items() if value is not None}
        last_format_error: AgentResponseFormatError | None = None
        for attempt in range(2):
            request = urllib.request.Request(
                self.endpoint,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout_sec) as response:  # noqa: S310 - user-configured endpoint
                    raw = response.read().decode("utf-8")
                data = json.loads(raw)
                return self._parse_chat_response(data)
            except AgentResponseFormatError as exc:
                last_format_error = exc
                if attempt == 0:
                    continue
                raise RuntimeError("云端返回格式异常，已自动重试一次后仍无法解析为 JSON。") from exc
            except json.JSONDecodeError as exc:
                last_format_error = AgentResponseFormatError("provider response is not valid JSON")
                if attempt == 0:
                    continue
                raise RuntimeError("云端返回格式异常，已自动重试一次后仍无法解析为 JSON。") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise RuntimeError(f"受控 Agent 调用失败：{exc}") from exc
        if last_format_error is not None:
            raise RuntimeError("云端返回格式异常，已自动重试一次后仍无法解析为 JSON。") from last_format_error
        raise RuntimeError("受控 Agent 调用失败。")

    @staticmethod
    def _parse_chat_response(data: Any) -> dict:
        if isinstance(data, dict) and "choices" in data:
            content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            parsed = coerce_agent_response(content)
            if parsed is None:
                return {"message": content}
            return parsed
        if isinstance(data, dict) and "output" in data and isinstance(data["output"], str):
            parsed = coerce_agent_response(data["output"])
            if parsed is None:
                return {"message": data["output"].strip()}
            return parsed
        if isinstance(data, dict):
            return data
        raise AgentResponseFormatError("provider response is not a JSON object")

    def test_connection(self, *, timeout_sec: int = 10) -> tuple[bool, str]:
        if not self.api_key:
            return False, "API Key 未配置。"
        prompt = '请只返回 JSON：{"ok": true}'
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "只输出合法 JSON。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_sec) as response:  # noqa: S310 - user-configured endpoint
                raw = response.read().decode("utf-8")
        except TimeoutError:
            return False, "请求超时，请检查网络或 Timeout 设置。"
        except urllib.error.HTTPError as exc:
            status = getattr(exc, "code", "")
            return False, f"模型服务返回错误（HTTP {status}），请检查 API Key、Base URL 或模型名称。"
        except urllib.error.URLError:
            return False, "网络连接失败，请检查 Base URL 或网络环境。"
        except OSError:
            return False, "连接失败，请检查网络环境。"
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and "choices" in data:
                content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
                parsed = coerce_agent_response(content)
            elif isinstance(data, dict):
                parsed = data
            else:
                return False, "返回格式不正确。"
        except Exception:
            return False, "返回格式不正确，模型未返回合法 JSON。"
        if isinstance(parsed, dict):
            return True, "连接成功，模型可用。"
        return False, "返回格式不正确。"


def _top_evidence(package: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
    evidence = [item for item in package.get("evidence") or [] if isinstance(item, dict)]
    return sorted(
        evidence,
        key=lambda item: (float(item.get("exceedance_ratio") or 0), float(item.get("weight") or 0)),
        reverse=True,
    )[:limit]


def _metric_names(evidence: list[dict[str, Any]]) -> str:
    names: list[str] = []
    for item in evidence:
        name = str(item.get("metric_label") or item.get("metric") or "指标")
        if name not in names:
            names.append(name)
    return "、".join(names) if names else "关键指标"


def _evidence_sentence(item: dict[str, Any]) -> str:
    metric = str(item.get("metric_label") or item.get("metric") or "指标")
    station = str(item.get("station") or "—")
    ratio = item.get("exceedance_ratio")
    peak = item.get("peak")
    threshold = item.get("threshold")
    return (
        f"{station} 的 {metric} 峰值 {peak if peak is not None else '—'}，"
        f"阈值 {threshold if threshold is not None else '—'}，"
        f"超阈 {ratio if ratio is not None else '—'} 倍"
    )


def _limitations_brief(package: dict[str, Any]) -> str:
    limitations = package.get("limitations") or []
    return "；".join(str(item) for item in limitations[:3]) or "当前证据包未提供更多限制说明。"


def _impact_brief(package: dict[str, Any]) -> str:
    impact = package.get("observation_impact") or {}
    return str(impact.get("statement") or "当前证据包中的观测影响信息不足。")
