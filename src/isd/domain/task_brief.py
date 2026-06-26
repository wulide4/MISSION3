from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class TaskBrief:
    task_name: str
    task_status: str
    station_count: int | None
    obs_file_count: int | None
    result_count: int | None
    station_event_count: int
    regional_event_count: int
    highest_risk: str | None
    overall_summary: str
    key_findings: list[dict[str, Any]] = field(default_factory=list)
    priority_events: list[dict[str, Any]] = field(default_factory=list)
    data_limitations: list[str] = field(default_factory=list)
    recommended_checks: list[dict[str, Any]] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EventComparison:
    compared_events: list[dict[str, Any]]
    comparison_summary: str
    difference_table: list[dict[str, Any]] = field(default_factory=list)
    priority_suggestion: dict[str, Any] | None = None
    shared_limitations: list[str] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
