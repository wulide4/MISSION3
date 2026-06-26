from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CopilotResponse:
    intent: str
    confidence: float
    answer_mode: str
    sections: list[dict[str, Any]] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)
    suggested_actions: list[dict[str, Any]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    natural_response: dict[str, Any] | None = None
    status: str = "ok"
    fallback_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "confidence": self.confidence,
            "answer_mode": self.answer_mode,
            "sections": list(self.sections),
            "references": list(self.references),
            "suggested_actions": list(self.suggested_actions),
            "limitations": list(self.limitations),
            "natural_response": dict(self.natural_response) if isinstance(self.natural_response, dict) else None,
            "status": self.status,
            "fallback_reason": self.fallback_reason,
        }
