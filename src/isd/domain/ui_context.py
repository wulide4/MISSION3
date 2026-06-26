from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class UIContextPackage:
    """Read-only UI context package for future Copilot usage.

    The package describes what the user is currently looking at and which
    product actions are available. It never executes actions and never changes
    task, event, result, or UI state.
    """

    schema_version: str
    page: str
    task: dict[str, Any] | None = None
    selected_object: dict[str, Any] | None = None
    active_layer: dict[str, Any] | None = None
    time_scope: dict[str, Any] | None = None
    visible_panel: str | None = None
    evidence_overlay: dict[str, Any] | None = None
    available_actions: list[dict[str, Any]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "page": self.page,
            "task": self.task,
            "selected_object": self.selected_object,
            "active_layer": self.active_layer,
            "time_scope": self.time_scope,
            "visible_panel": self.visible_panel,
            "evidence_overlay": self.evidence_overlay,
            "available_actions": list(self.available_actions),
            "limitations": list(self.limitations),
            "generated_at": self.generated_at,
        }

