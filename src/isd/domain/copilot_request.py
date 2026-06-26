from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from isd.domain.ui_context import UIContextPackage


@dataclass(frozen=True)
class CopilotRequest:
    question: str
    ui_context: UIContextPackage | dict[str, Any] | None = None
    evidence_package: dict[str, Any] | None = None
    conversation_mode: str = "single_turn"
    allow_cloud: bool = False
    allow_unreviewed_knowledge: bool = False

    def normalized_question(self) -> str:
        return " ".join(str(self.question or "").split())

