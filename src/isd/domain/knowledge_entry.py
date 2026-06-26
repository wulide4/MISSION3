from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


VALID_AUTHORITY_LEVELS = {"A", "B", "C", "D"}
VALID_REVIEW_STATUSES = {"approved", "draft", "review_required", "blocked", "deprecated"}
VALID_PERMISSION_LEVELS = {"L0", "L1", "L2", "L3"}


@dataclass(frozen=True)
class KnowledgeEntry:
    """Versioned local knowledge-base entry.

    The entry is intentionally data-only. It does not perform UI actions, query
    the database, call algorithms, or invoke an Agent.
    """

    id: str
    version: str
    category: str
    title: str
    aliases: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    short_definition: str = ""
    detailed_explanation: str = ""
    implementation_note: str = ""
    limitations: list[str] = field(default_factory=list)
    related_entries: list[str] = field(default_factory=list)
    source_type: str = ""
    source_refs: list[str] = field(default_factory=list)
    authority_level: str = "A"
    review_status: str = "draft"
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    updated_at: str = ""
    action_id: str | None = None
    permission_level: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KnowledgeEntry":
        return cls(
            id=str(data.get("id") or ""),
            version=str(data.get("version") or ""),
            category=str(data.get("category") or ""),
            title=str(data.get("title") or ""),
            aliases=[str(item) for item in data.get("aliases") or []],
            keywords=[str(item) for item in data.get("keywords") or []],
            short_definition=str(data.get("short_definition") or ""),
            detailed_explanation=str(data.get("detailed_explanation") or ""),
            implementation_note=str(data.get("implementation_note") or ""),
            limitations=[str(item) for item in data.get("limitations") or []],
            related_entries=[str(item) for item in data.get("related_entries") or []],
            source_type=str(data.get("source_type") or ""),
            source_refs=[str(item) for item in data.get("source_refs") or []],
            authority_level=str(data.get("authority_level") or "A"),
            review_status=str(data.get("review_status") or "draft"),
            reviewed_by=data.get("reviewed_by"),
            reviewed_at=data.get("reviewed_at"),
            updated_at=str(data.get("updated_at") or ""),
            action_id=data.get("action_id"),
            permission_level=data.get("permission_level"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "category": self.category,
            "title": self.title,
            "aliases": list(self.aliases),
            "keywords": list(self.keywords),
            "short_definition": self.short_definition,
            "detailed_explanation": self.detailed_explanation,
            "implementation_note": self.implementation_note,
            "limitations": list(self.limitations),
            "related_entries": list(self.related_entries),
            "source_type": self.source_type,
            "source_refs": list(self.source_refs),
            "authority_level": self.authority_level,
            "review_status": self.review_status,
            "reviewed_by": self.reviewed_by,
            "reviewed_at": self.reviewed_at,
            "updated_at": self.updated_at,
            "action_id": self.action_id,
            "permission_level": self.permission_level,
        }

