from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


GROUNDING_MODES = {
    "evidence",
    "knowledge",
    "mixed",
    "general",
    "insufficient",
    "clarification",
    "unsupported",
}


@dataclass(frozen=True)
class CopilotNaturalResponse:
    message: str
    grounding_mode: str
    source_ids: list[str] = field(default_factory=list)
    claims: list[dict[str, Any]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    follow_up_suggestions: list[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    safety_notes: list[str] = field(default_factory=list)
    status: str = "ok"
    fallback_reason: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CopilotNaturalResponse":
        return cls(
            message=str(data.get("message") or ""),
            grounding_mode=str(data.get("grounding_mode") or "unsupported"),
            source_ids=[str(item) for item in data.get("source_ids") or [] if item],
            claims=[dict(item) for item in data.get("claims") or [] if isinstance(item, dict)],
            actions=[dict(item) for item in data.get("actions") or [] if isinstance(item, dict)],
            follow_up_suggestions=[str(item) for item in data.get("follow_up_suggestions") or [] if item],
            needs_clarification=bool(data.get("needs_clarification")),
            clarification_question=(
                str(data.get("clarification_question")) if data.get("clarification_question") else None
            ),
            safety_notes=[str(item) for item in data.get("safety_notes") or [] if item],
            status=str(data.get("status") or "ok"),
            fallback_reason=str(data.get("fallback_reason")) if data.get("fallback_reason") else None,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
