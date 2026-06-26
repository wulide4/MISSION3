from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from isd.application.knowledge_response_validator import (
    KnowledgeResponseValidator,
    KnowledgeValidationResult,
)
from isd.domain.knowledge_entry import KnowledgeEntry


@dataclass(frozen=True)
class KnowledgeSearchResult:
    entry: KnowledgeEntry
    score: float
    matched_by: str
    review_status: str


class KnowledgeBaseService:
    """Deterministic local JSON knowledge-base service.

    This service is intentionally read-only. It does not execute actions,
    query SQLite, call algorithms, or invoke external models.
    """

    def __init__(self, knowledge_dir: Path | None = None) -> None:
        self.knowledge_dir = knowledge_dir or Path(__file__).resolve().parents[1] / "knowledge"
        self.manifest: dict[str, Any] = {}
        self.entries: list[KnowledgeEntry] = []
        self._entries_by_id: dict[str, KnowledgeEntry] = {}
        self._alias_map: dict[str, KnowledgeEntry] = {}

    def load(self) -> "KnowledgeBaseService":
        manifest_path = self.knowledge_dir / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Knowledge manifest not found: {manifest_path}")
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries: list[KnowledgeEntry] = []
        for file_name in self.manifest.get("entry_files") or []:
            entry_path = self.knowledge_dir / str(file_name)
            if not entry_path.exists():
                raise FileNotFoundError(f"Knowledge entry file not found: {entry_path}")
            payload = json.loads(entry_path.read_text(encoding="utf-8"))
            raw_entries = payload.get("entries") if isinstance(payload, dict) else payload
            if not isinstance(raw_entries, list):
                raise ValueError(f"Knowledge entry file must contain an entries list: {entry_path}")
            entries.extend(KnowledgeEntry.from_dict(item) for item in raw_entries)
        self.entries = entries
        self._entries_by_id = {entry.id: entry for entry in entries}
        self._alias_map = {}
        for entry in entries:
            for alias in [entry.title, *entry.aliases]:
                key = self._normalize(alias)
                if key and key not in self._alias_map:
                    self._alias_map[key] = entry
        return self

    def reload(self) -> "KnowledgeBaseService":
        self.manifest = {}
        self.entries = []
        self._entries_by_id = {}
        self._alias_map = {}
        return self.load()

    def get_by_id(self, entry_id: str) -> KnowledgeEntry | None:
        if not self.entries:
            self.load()
        return self._entries_by_id.get(entry_id)

    def resolve_alias(self, text: str) -> KnowledgeEntry | None:
        if not self.entries:
            self.load()
        return self._alias_map.get(self._normalize(text))

    def search(
        self,
        query: str,
        categories: list[str] | None = None,
        include_unreviewed: bool = False,
    ) -> list[KnowledgeSearchResult]:
        if not self.entries:
            self.load()
        query_text = self._normalize(query)
        if not query_text:
            return []
        category_set = set(categories or [])
        results: list[KnowledgeSearchResult] = []
        for entry in self.entries:
            if category_set and entry.category not in category_set:
                continue
            if not include_unreviewed and entry.review_status != "approved":
                continue
            if entry.review_status in {"blocked", "deprecated"}:
                continue
            match = self._match(entry, query_text)
            if match:
                score, matched_by = match
                results.append(
                    KnowledgeSearchResult(
                        entry=entry,
                        score=score,
                        matched_by=matched_by,
                        review_status=entry.review_status,
                    )
                )
        return sorted(results, key=lambda item: (-item.score, item.entry.id))

    def get_related(self, entry_id: str) -> list[KnowledgeEntry]:
        entry = self.get_by_id(entry_id)
        if not entry:
            return []
        return [item for item_id in entry.related_entries if (item := self.get_by_id(item_id))]

    def get_entries_by_category(self, category: str) -> list[KnowledgeEntry]:
        if not self.entries:
            self.load()
        return [entry for entry in self.entries if entry.category == category]

    def get_safety_rules(self) -> list[KnowledgeEntry]:
        return self.get_entries_by_category("safety_rule")

    def validate_all(self) -> KnowledgeValidationResult:
        if not self.entries:
            self.load()
        return KnowledgeResponseValidator().validate(self.entries)

    def _match(self, entry: KnowledgeEntry, query: str) -> tuple[float, str] | None:
        entry_id = self._normalize(entry.id)
        title = self._normalize(entry.title)
        aliases = [self._normalize(alias) for alias in entry.aliases]
        keywords = [self._normalize(keyword) for keyword in entry.keywords]
        definition = self._normalize(entry.short_definition)

        if query == entry_id:
            return 100.0, "id"
        if query == title:
            return 90.0, "title"
        if query in aliases:
            return 85.0, "alias"
        if any(query in alias or alias in query for alias in aliases if alias):
            return 75.0, "alias_substring"
        if query in title or title in query:
            return 70.0, "title_substring"
        if any(keyword and (query in keyword or keyword in query) for keyword in keywords):
            return 50.0, "keyword"
        if query in definition:
            return 20.0, "short_definition"
        return None

    @staticmethod
    def _normalize(text: str) -> str:
        compact = "".join(str(text or "").strip().lower().split())
        return re.sub(r"[，。！？、；：,.!?;:（）()【】\\[\\]「」“”\"'`]", "", compact)
