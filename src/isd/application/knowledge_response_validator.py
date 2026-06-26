from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from isd.domain.knowledge_entry import (
    KnowledgeEntry,
    VALID_AUTHORITY_LEVELS,
    VALID_PERMISSION_LEVELS,
    VALID_REVIEW_STATUSES,
)


@dataclass(frozen=True)
class KnowledgeValidationResult:
    errors: list[str]
    warnings: list[str]
    entry_count: int
    approved_count: int
    review_required_count: int
    blocked_count: int

    @property
    def ok(self) -> bool:
        return not self.errors


_CATEGORY_PREFIXES: dict[str, tuple[str, ...]] = {
    "metric": ("KB-METRIC-",),
    "layer": ("KB-LAYER-",),
    "data_requirement": ("KB-DATA-",),
    "analysis_term": ("KB-TERM-",),
    "help_task": ("HELP-TASK-", "HELP-DATA-", "HELP-RESULT-", "HELP-SETTINGS-"),
    "safety_rule": ("SAFE-",),
}

_INTERNAL_ID_PATTERN = re.compile(r"\b(task_id|result_id|project_id)\b|任务\s*ID|结果\s*ID|项目\s*ID", re.I)
_POSITIONING_ERROR_PATTERN = re.compile(r"定位误差\s*[:：]?\s*\d|定位.*\d+(\.\d+)?\s*(cm|厘米|m|米)", re.I)
_FORBIDDEN_AGENT_CLAIMS = ("Copilot 修改风险等级", "Copilot 修改事件结论", "Agent 修改风险等级", "Agent 修改事件结论")


class KnowledgeResponseValidator:
    """Validate local knowledge entries before they are exposed to help retrieval."""

    def validate(self, entries: Iterable[KnowledgeEntry]) -> KnowledgeValidationResult:
        entry_list = list(entries)
        errors: list[str] = []
        warnings: list[str] = []
        ids: set[str] = set()
        alias_owner: dict[str, str] = {}

        for entry in entry_list:
            self._validate_entry(entry, ids, alias_owner, errors, warnings)

        known_ids = {entry.id for entry in entry_list}
        for entry in entry_list:
            for related_id in entry.related_entries:
                if related_id not in known_ids:
                    errors.append(f"{entry.id}: related_entries 引用不存在：{related_id}")

        approved_count = sum(1 for entry in entry_list if entry.review_status == "approved")
        review_required_count = sum(1 for entry in entry_list if entry.review_status == "review_required")
        blocked_count = sum(1 for entry in entry_list if entry.review_status == "blocked")
        return KnowledgeValidationResult(
            errors=errors,
            warnings=warnings,
            entry_count=len(entry_list),
            approved_count=approved_count,
            review_required_count=review_required_count,
            blocked_count=blocked_count,
        )

    def _validate_entry(
        self,
        entry: KnowledgeEntry,
        ids: set[str],
        alias_owner: dict[str, str],
        errors: list[str],
        warnings: list[str],
    ) -> None:
        if not entry.id:
            errors.append("存在空 ID 条目")
            return
        if entry.id in ids:
            errors.append(f"{entry.id}: ID 重复")
        ids.add(entry.id)

        if not entry.version:
            errors.append(f"{entry.id}: version 缺失")
        if entry.authority_level not in VALID_AUTHORITY_LEVELS:
            errors.append(f"{entry.id}: authority_level 非法")
        if entry.review_status not in VALID_REVIEW_STATUSES:
            errors.append(f"{entry.id}: review_status 非法")
        if entry.permission_level and entry.permission_level not in VALID_PERMISSION_LEVELS:
            errors.append(f"{entry.id}: permission_level 非法")
        if not entry.source_type:
            errors.append(f"{entry.id}: source_type 缺失")
        if not entry.source_refs:
            errors.append(f"{entry.id}: source_refs 缺失")
        if not entry.title:
            errors.append(f"{entry.id}: title 缺失")

        prefixes = _CATEGORY_PREFIXES.get(entry.category)
        if not prefixes:
            errors.append(f"{entry.id}: category 非法或未登记：{entry.category}")
        elif not entry.id.startswith(prefixes):
            errors.append(f"{entry.id}: ID 前缀与 category={entry.category} 不一致")

        if entry.review_status == "approved" and entry.authority_level == "D":
            errors.append(f"{entry.id}: D 类冲突条目不得 approved")
        if entry.review_status == "approved" and entry.authority_level == "C":
            errors.append(f"{entry.id}: C 类领域知识未经外部审核不得 approved")
        if entry.authority_level == "D" and entry.review_status not in {"blocked", "draft", "review_required"}:
            errors.append(f"{entry.id}: D 类条目状态应为 blocked/draft/review_required")

        if entry.action_id and not re.match(r"^[a-z][a-z0-9_\\.:-]*$", str(entry.action_id)):
            errors.append(f"{entry.id}: action_id 格式非法")

        text = self._entry_text(entry)
        self._validate_safety_text(entry, text, errors)

        for alias in entry.aliases:
            key = alias.strip().lower()
            if not key:
                continue
            if key in alias_owner and alias_owner[key] != entry.id:
                warnings.append(f"{entry.id}: alias 与 {alias_owner[key]} 冲突：{alias}")
            alias_owner[key] = entry.id

    def _validate_safety_text(self, entry: KnowledgeEntry, text: str, errors: list[str]) -> None:
        if _INTERNAL_ID_PATTERN.search(text):
            errors.append(f"{entry.id}: 不应出现 task_id / result_id / project_id 或默认内部 ID 文案")
        if _POSITIONING_ERROR_PATTERN.search(text):
            errors.append(f"{entry.id}: 不得量化定位误差")
        if "定位一定失败" in text or "固定失败" in text:
            errors.append(f"{entry.id}: 不得宣称定位一定失败或固定失败")
        if "S4C" in text and re.search(r"S4C\s*(是|为)\s*标准\s*S4", text):
            errors.append(f"{entry.id}: 不得把 S4C 写成标准 S4")
        elif "S4C" in text and re.search(r"标准\s*S4|幅度闪烁指数\s*S4", text) and "不等同" not in text:
            errors.append(f"{entry.id}: 不得把 S4C 写成标准 S4")
        if "精确扰动边界" in text and not any(phrase in text for phrase in ("不代表精确扰动边界", "不是精确扰动边界")):
            errors.append(f"{entry.id}: 不得把区域范围写成精确扰动边界")
        if any(claim in text for claim in _FORBIDDEN_AGENT_CLAIMS):
            errors.append(f"{entry.id}: 不得宣称 Copilot/Agent 修改风险等级或事件结论")

    @staticmethod
    def _entry_text(entry: KnowledgeEntry) -> str:
        parts = [
            entry.id,
            entry.title,
            *entry.aliases,
            *entry.keywords,
            entry.short_definition,
            entry.detailed_explanation,
            entry.implementation_note,
            *entry.limitations,
        ]
        return "\n".join(str(part) for part in parts if part is not None)
