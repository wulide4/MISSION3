from __future__ import annotations

import ast
import hashlib
import json
import re
from typing import Any

from isd.application.agent_adapter import ExternalAgentAdapter
from isd.application.agent_config_service import AgentConfig
from isd.application.copilot_natural_prompt_builder import CopilotNaturalPromptBuilder
from isd.application.copilot_response_validator import CopilotResponseValidator
from isd.domain.copilot_natural_response import CopilotNaturalResponse
from isd.domain.copilot_response import CopilotResponse


def normalize_cloud_text(raw: Any) -> tuple[str | None, list[str], str | None]:
    """Extract a user-facing cloud message from common model wrappers.

    Returns ``(message, follow_up_suggestions, reason)``.  The function is
    intentionally permissive for safe formatting variants (JSON string, code
    fence JSON, nested ``preferred.message``, Python ``dict`` repr), but never
    uses ``eval`` and never returns dict/list repr as a message.
    """

    payload = _parse_structured_payload(raw)
    if isinstance(payload, dict):
        message = _extract_message(payload)
        suggestions = _extract_followups(payload)
        if message:
            return message, suggestions, None
        return None, suggestions, "cloud_message_missing"
    if isinstance(payload, list):
        message = _join_text_items(payload)
        return (message, [], None) if message else (None, [], "cloud_message_missing")
    if isinstance(payload, str):
        text = payload.strip()
        reparsed = _parse_structured_payload(text)
        if isinstance(reparsed, (dict, list)):
            return normalize_cloud_text(reparsed)
        if _looks_like_unrendered_structured_text(text):
            return None, [], "cloud_message_structured_text_unparsed"
        return (text, [], None) if text else (None, [], "cloud_message_empty")
    if raw is None:
        return None, [], "cloud_message_empty"
    return None, [], "cloud_message_unsupported_type"


def _parse_structured_payload(raw: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str):
        return raw
    text = raw.strip()
    if not text:
        return ""
    for candidate in _structured_candidates(text):
        try:
            return json.loads(candidate)
        except Exception:
            pass
        try:
            parsed = ast.literal_eval(candidate)
        except Exception:
            continue
        if isinstance(parsed, (dict, list, str)):
            return parsed
    return text


def _structured_candidates(text: str) -> list[str]:
    stripped = text.strip()
    candidates = [stripped]
    fence = re.search(r"```(?:json|python|text)?\s*(.*?)\s*```", stripped, flags=re.S | re.I)
    if fence:
        candidates.append(fence.group(1).strip())
    first_curly = stripped.find("{")
    last_curly = stripped.rfind("}")
    if first_curly >= 0 and last_curly > first_curly:
        candidates.append(stripped[first_curly : last_curly + 1])
    first_square = stripped.find("[")
    last_square = stripped.rfind("]")
    if first_square >= 0 and last_square > first_square:
        candidates.append(stripped[first_square : last_square + 1])
    return list(dict.fromkeys(item for item in candidates if item))


def _extract_message(data: dict[str, Any]) -> str | None:
    for key in ("message", "preferred", "answer", "response", "content", "text", "summary", "conclusion"):
        if key not in data:
            continue
        message = _message_from_value(data.get(key))
        if message:
            return message
    for key in ("alternative", "result", "output"):
        nested = data.get(key)
        if isinstance(nested, dict):
            message = _extract_message(nested)
            if message:
                return message
    return None


def _message_from_value(value: Any) -> str | None:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        parsed = _parse_structured_payload(text)
        if parsed is not value and isinstance(parsed, (dict, list)):
            return _extract_message(parsed) if isinstance(parsed, dict) else _join_text_items(parsed)
        return None if _looks_like_unrendered_structured_text(text) else text
    if isinstance(value, dict):
        return _extract_message(value)
    if isinstance(value, list):
        return _join_text_items(value)
    if value is None:
        return None
    text = str(value).strip()
    return text if text and not _looks_like_unrendered_structured_text(text) else None


def _extract_followups(data: dict[str, Any]) -> list[str]:
    for key in ("follow_up_suggestions", "followups", "follow_up", "suggestions", "next_questions"):
        suggestions = _coerce_followups(data.get(key))
        if suggestions:
            return suggestions
    preferred = data.get("preferred")
    if isinstance(preferred, dict):
        suggestions = _extract_followups(preferred)
        if suggestions:
            return suggestions
    message = data.get("message")
    if isinstance(message, dict):
        suggestions = _extract_followups(message)
        if suggestions:
            return suggestions
    return []


def _coerce_followups(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        output: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                output.append(item.strip())
            elif isinstance(item, dict):
                text = _extract_message(item)
                if text:
                    output.append(text)
        return output[:3]
    return []


def _join_text_items(value: list[Any]) -> str | None:
    parts: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            parts.append(item.strip())
        elif isinstance(item, dict):
            text = _extract_message(item)
            if text:
                parts.append(text)
    return "\n".join(parts).strip() or None


def _looks_like_unrendered_structured_text(text: str) -> bool:
    stripped = str(text or "").strip()
    if not stripped:
        return False
    lower = stripped.lower()
    return (
        (stripped.startswith("{") and any(key in lower for key in ('"message"', "'message'", '"preferred"', "'preferred'", "follow_up_suggestions")))
        or stripped.startswith("{'")
        or stripped.startswith("[{")
        or "follow_up_suggestions" in lower
    )


class CopilotCloudEnhancer:
    """Cloud natural-language enhancer with local grounding assembly.

    The cloud model only supplies `message` and optional follow-up suggestions.
    References, grounding mode, actions and safety notes are always assembled
    from the local deterministic Copilot response.
    """

    def __init__(
        self,
        *,
        agent_config: AgentConfig | None = None,
        adapter: Any | None = None,
        prompt_builder: CopilotNaturalPromptBuilder | None = None,
        validator: CopilotResponseValidator | None = None,
        timeout_sec: int = 10,
        max_tokens: int = 600,
    ) -> None:
        self.agent_config = agent_config
        self.adapter = adapter
        self.prompt_builder = prompt_builder or CopilotNaturalPromptBuilder()
        self.validator = validator or CopilotResponseValidator()
        self.timeout_sec = timeout_sec
        self.max_tokens = max_tokens
        self._cache: dict[str, CopilotNaturalResponse] = {}

    def is_available(self) -> bool:
        if self.adapter is not None:
            return True
        if self.agent_config is None:
            return ExternalAgentAdapter.from_env() is not None
        return ExternalAgentAdapter.from_config(self.agent_config) is not None

    def enhance(
        self,
        *,
        question: str,
        local_response: CopilotResponse,
        ui_context: dict[str, Any] | None = None,
        evidence_package: dict[str, Any] | None = None,
        knowledge_base: Any | None = None,
        task_brief: dict[str, Any] | None = None,
        event_comparison: dict[str, Any] | None = None,
    ) -> tuple[CopilotNaturalResponse | None, str | None]:
        prompt = self.prompt_builder.build(
            question=question,
            local_response=local_response,
            ui_context=ui_context,
            evidence_package=evidence_package,
            knowledge_base=knowledge_base,
            task_brief=task_brief,
            event_comparison=event_comparison,
        )
        grounding_hint = self.prompt_builder.grounding_hint(
            question=question,
            local_response=local_response,
            ui_context=ui_context,
            evidence_package=evidence_package,
        )
        adapter = self.adapter or self._adapter_from_config()
        if adapter is None:
            return None, "云端自然回答未配置，已保留本地回答。"
        cache_key = self._cache_key(
            question=question,
            intent=local_response.intent,
            grounding_hint=grounding_hint,
            local_response=local_response,
            ui_context=ui_context,
            evidence_package=evidence_package,
            knowledge_base=knowledge_base,
            model=getattr(adapter, "model", ""),
        )
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            return CopilotNaturalResponse(
                **{**cached.to_dict(), "status": "cache_hit", "fallback_reason": None}
            ), None
        try:
            raw = adapter.generate(prompt, timeout_sec=self._timeout())
        except Exception as exc:  # noqa: BLE001
            return None, self._safe_error(exc)

        parsed = self._parse_cloud_output(raw)
        message = str(parsed.get("message") or "").strip()
        raw_payload = parsed.get("raw_payload") if isinstance(parsed.get("raw_payload"), dict) else {}
        validation = self.validator.validate_cloud_message(
            message,
            local_response=local_response,
            evidence_package=evidence_package,
            raw_payload=raw_payload,
        )
        if validation.errors:
            return None, "云端回答未通过安全处理，已保留本地回答。"

        natural = self._assemble_final_response(
            message=message,
            suggestions=parsed.get("follow_up_suggestions"),
            status=str(parsed.get("status") or "cloud_enhanced"),
            grounding_mode=grounding_hint,
            local_response=local_response,
        )
        self._cache[cache_key] = natural
        return natural, None

    def _assemble_final_response(
        self,
        *,
        message: str,
        suggestions: Any,
        status: str,
        grounding_mode: str,
        local_response: CopilotResponse,
    ) -> CopilotNaturalResponse:
        followups = [str(item) for item in (suggestions or []) if str(item).strip()][:3]
        source_ids = [str(ref.get("id")) for ref in local_response.references if ref.get("id")]
        safety_notes = list(local_response.limitations or [])
        safety_notes.extend(
            self.validator.repair_cloud_safety_notes(
                message=message,
                grounding_mode=grounding_mode,
                local_response=local_response,
            )
        )
        safety_notes = list(dict.fromkeys(str(item) for item in safety_notes if str(item).strip()))[:8]
        return CopilotNaturalResponse(
            message=message,
            grounding_mode=grounding_mode,
            source_ids=source_ids,
            claims=[],
            actions=list(local_response.suggested_actions or []),
            follow_up_suggestions=followups,
            needs_clarification=False,
            clarification_question=None,
            safety_notes=safety_notes,
            status=status,
        )

    def _adapter_from_config(self) -> Any | None:
        if self.agent_config is not None:
            adapter = ExternalAgentAdapter.from_config(self.agent_config)
        else:
            adapter = ExternalAgentAdapter.from_env()
        if adapter is not None:
            if hasattr(adapter, "max_tokens"):
                adapter.max_tokens = self.max_tokens
            if hasattr(adapter, "temperature"):
                adapter.temperature = 0.2
        return adapter

    def _timeout(self) -> int:
        configured = self.agent_config.timeout_sec if self.agent_config is not None else self.timeout_sec
        return max(5, min(int(configured or self.timeout_sec), self.timeout_sec))

    @staticmethod
    def _parse_cloud_output(raw: Any) -> dict[str, Any]:
        message, suggestions, reason = normalize_cloud_text(raw)
        payload = _parse_structured_payload(raw)
        raw_payload = payload if isinstance(payload, dict) else {}
        if message:
            return {
                "message": message,
                "follow_up_suggestions": suggestions,
                "raw_payload": raw_payload,
                "status": "cloud_enhanced_text" if not raw_payload else "cloud_enhanced",
                "normalize_reason": reason,
            }
        return {
            "message": "",
            "follow_up_suggestions": [],
            "raw_payload": raw_payload,
            "status": "cloud_parse_failed",
            "normalize_reason": reason,
        }

    @staticmethod
    def _try_parse_json_text(text: str) -> dict[str, Any] | None:
        for candidate in CopilotCloudEnhancer._json_candidates(text):
            try:
                parsed = json.loads(candidate)
            except Exception:
                continue
            if isinstance(parsed, dict):
                return parsed
        return None

    @staticmethod
    def _json_candidates(text: str) -> list[str]:
        stripped = text.strip()
        candidates = [stripped]
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.S | re.I)
        if fence:
            candidates.append(fence.group(1).strip())
        first = stripped.find("{")
        last = stripped.rfind("}")
        if first >= 0 and last > first:
            candidates.append(stripped[first : last + 1])
        return list(dict.fromkeys(item for item in candidates if item))

    @staticmethod
    def _safe_error(exc: Exception) -> str:
        text = str(exc).replace("\n", " ")
        if "401" in text:
            return "云端自然回答鉴权失败，已保留本地回答。"
        if "timeout" in text.lower() or "超时" in text:
            return "云端自然回答请求超时，已保留本地回答。"
        return "云端自然回答不可用，已保留本地回答。"

    @staticmethod
    def _cache_key(
        *,
        question: str,
        intent: str,
        grounding_hint: str,
        local_response: CopilotResponse,
        ui_context: dict[str, Any] | None,
        evidence_package: dict[str, Any] | None,
        knowledge_base: Any | None,
        model: str,
    ) -> str:
        kb_version = ""
        manifest = getattr(knowledge_base, "manifest", None)
        if isinstance(manifest, dict):
            kb_version = str(manifest.get("version") or manifest.get("schema_version") or "")
        payload = {
            "question": question,
            "intent": intent,
            "grounding_hint": grounding_hint,
            "local_response": local_response.to_dict(),
            "ui_context": ui_context or {},
            "evidence_package": evidence_package or {},
            "knowledge_base_version": kb_version,
            "model": model,
        }
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()
