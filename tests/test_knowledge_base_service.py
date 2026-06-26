from __future__ import annotations

from isd.application.knowledge_base_service import KnowledgeBaseService


def test_knowledge_base_loads_and_validates() -> None:
    service = KnowledgeBaseService().load()
    result = service.validate_all()

    assert result.entry_count == 65
    assert result.approved_count == 57
    assert result.review_required_count == 8
    assert result.blocked_count == 0
    assert result.errors == []


def test_default_search_excludes_review_required_metrics() -> None:
    service = KnowledgeBaseService().load()

    default_results = service.search("ROTI")
    assert all(item.entry.review_status == "approved" for item in default_results)
    assert all(item.entry.id != "KB-METRIC-002" for item in default_results)

    unreviewed_results = service.search("ROTI", include_unreviewed=True)
    assert any(item.entry.id == "KB-METRIC-002" for item in unreviewed_results)


def test_safety_and_help_queries_return_expected_entries() -> None:
    service = KnowledgeBaseService().load()
    expectations = {
        "ROTI 图层表示什么？": "KB-LAYER-004",
        "S4C 是标准 S4 吗？": "SAFE-001",
        "为什么 DIXSG 图层不可用？": "KB-LAYER-005",
        "OBS、SP3、CLK、ATX 哪些是必需的？": "KB-DATA-002",
        "IPP 覆盖点能说明扰动强度吗？": "KB-LAYER-006",
        "为什么不能给出定位误差？": "SAFE-006",
        "如何查看事件证据表？": "HELP-RESULT-002",
        "如何查看指标曲线？": "HELP-RESULT-003",
        "如何生成包含证据约束解读的报告？": "HELP-RESULT-007",
        "云端增强解读会改变风险等级吗？": "SAFE-010",
    }

    for query, expected_id in expectations.items():
        results = service.search(query)
        assert results, query
        assert results[0].entry.id == expected_id


def test_help_entries_expose_action_and_permission() -> None:
    service = KnowledgeBaseService().load()
    result = service.search("如何查看指标曲线？")[0]

    assert result.entry.id == "HELP-RESULT-003"
    assert result.entry.action_id == "workspace.evidence.open_chart"
    assert result.entry.permission_level == "L1"


def test_related_entries_resolve() -> None:
    service = KnowledgeBaseService().load()
    related = service.get_related("KB-LAYER-005")

    assert {entry.id for entry in related} >= {"KB-METRIC-006", "SAFE-007"}

