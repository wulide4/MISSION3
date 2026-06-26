from __future__ import annotations

from dataclasses import replace

from isd.application.knowledge_base_service import KnowledgeBaseService
from isd.application.knowledge_response_validator import KnowledgeResponseValidator


def test_validator_blocks_d_level_approved_entry() -> None:
    base = KnowledgeBaseService().load().get_by_id("SAFE-001")
    assert base is not None
    bad = replace(base, id="SAFE-999", authority_level="D", review_status="approved")

    result = KnowledgeResponseValidator().validate([bad])

    assert any("D 类冲突条目不得 approved" in item for item in result.errors)


def test_validator_blocks_unreviewed_c_level_approved_entry() -> None:
    base = KnowledgeBaseService().load().get_by_id("KB-METRIC-001")
    assert base is not None
    bad = replace(base, review_status="approved")

    result = KnowledgeResponseValidator().validate([bad])

    assert any("C 类领域知识未经外部审核不得 approved" in item for item in result.errors)


def test_validator_blocks_internal_ids_and_positioning_claims() -> None:
    base = KnowledgeBaseService().load().get_by_id("SAFE-001")
    assert base is not None
    bad = replace(
        base,
        id="SAFE-998",
        detailed_explanation="这里暴露 task_id，并宣称定位误差 10 cm。",
    )

    result = KnowledgeResponseValidator().validate([bad])

    assert any("内部 ID" in item for item in result.errors)
    assert any("定位误差" in item for item in result.errors)


def test_validator_blocks_s4c_standard_s4_claim() -> None:
    base = KnowledgeBaseService().load().get_by_id("SAFE-001")
    assert base is not None
    bad = replace(base, id="SAFE-997", detailed_explanation="S4C 是标准 S4。")

    result = KnowledgeResponseValidator().validate([bad])

    assert any("S4C" in item and "标准 S4" in item for item in result.errors)


def test_validator_blocks_precise_boundary_claim() -> None:
    base = KnowledgeBaseService().load().get_by_id("SAFE-001")
    assert base is not None
    bad = replace(base, id="SAFE-996", detailed_explanation="区域范围是精确扰动边界。")

    result = KnowledgeResponseValidator().validate([bad])

    assert any("精确扰动边界" in item for item in result.errors)

