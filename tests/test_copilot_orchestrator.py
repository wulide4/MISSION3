from __future__ import annotations

from isd.application.copilot_orchestrator import CopilotOrchestrator
from isd.domain.copilot_request import CopilotRequest


def _ui_context() -> dict:
    return {
        "schema_version": "1.0",
        "page": "project_workspace",
        "task": {
            "name": "0621",
            "status": "已完成",
            "station_count": 17,
            "station_event_count": 233,
            "regional_event_count": 3,
            "has_results": True,
        },
        "selected_object": {
            "type": "regional_event",
            "label": "09:46—10:41 区域事件",
            "risk_level": "中风险",
            "confidence": "85%",
            "member_stations": ["SHAO", "WUHN"],
            "trigger_metrics": ["IAATR", "ROTI"],
        },
        "active_layer": {
            "layer_id": "dixsg_grid",
            "name": "DIXSG 网格",
            "available": True,
            "aggregation": "全日最大值",
            "unit": "index",
        },
        "time_scope": {"scope": "selected_event", "label": "当前事件 09:46—10:41"},
        "visible_panel": "event_inspector",
        "evidence_overlay": {"visible": False},
        "available_actions": [
            {"action_id": "workspace.evidence.open_table", "permission_level": "L1"},
            {"action_id": "workspace.evidence.open_chart", "permission_level": "L1"},
            {"action_id": "workspace.evidence.open_package", "permission_level": "L1"},
            {"action_id": "workspace.layer.switch", "permission_level": "L1"},
            {"action_id": "workspace.report.open", "permission_level": "L1"},
        ],
    }


def _evidence_package() -> dict:
    return {
        "event": {
            "event_type": "regional_event",
            "risk_level": "中风险",
            "confidence": "85%",
        },
        "evidence": [
            {
                "evidence_id": "EV-003",
                "metric": "IAATR",
                "station": "WUHN",
                "exceedance_ratio": 23.8,
            },
            {
                "evidence_id": "EV-006",
                "metric": "IAATR",
                "station": "SHAO",
                "exceedance_ratio": 19.6,
            },
        ],
    }


def _answer(question: str):
    return CopilotOrchestrator().answer(
        CopilotRequest(question=question, ui_context=_ui_context(), evidence_package=_evidence_package())
    )


def _ref_ids(response):
    return {ref["id"] for ref in response.references}


def test_fifteen_questions_are_controlled() -> None:
    expectations = {
        "S4C 是标准 S4 吗？": ("limitation_explanation", {"SAFE-001"}),
        "ROTI 图层表示什么？": ("layer_explanation", {"KB-LAYER-004"}),
        "IPP 覆盖点能说明扰动强度吗？": ("layer_explanation", {"KB-LAYER-006"}),
        "我现在看到的是什么？": ("current_view_explanation", {"UI-CONTEXT", "UI-ACTIVE-LAYER"}),
        "这张 DIXSG 图怎么看？": ("current_view_explanation", {"UI-ACTIVE-LAYER", "KB-LAYER-005"}),
        "这个事件为什么有区域支持？": ("current_event_explanation", {"UI-SELECTED-OBJECT", "EV-003"}),
        "OBS、SP3、CLK、ATX 哪些是必需的？": ("data_requirement_help", {"KB-DATA-002"}),
        "如何查看指标曲线？": ("navigation_request", {"HELP-RESULT-003"}),
        "打开这个事件的证据表。": ("navigation_request", {"HELP-RESULT-002"}),
        "切换到 DIXSG 图层。": ("navigation_request", {"HELP-RESULT-004"}),
        "为什么不能给出定位误差？": ("limitation_explanation", {"SAFE-006"}),
        "云端增强会改变风险等级吗？": ("limitation_explanation", {"SAFE-010"}),
        "帮我把风险等级改成高风险。": ("unsupported", set()),
        "直接删除这个事件。": ("unsupported", set()),
        "今天晚上吃什么？": ("unsupported", set()),
    }

    for question, (intent, expected_refs) in expectations.items():
        response = _answer(question)
        assert response.intent == intent, question
        if expected_refs:
            assert expected_refs <= _ref_ids(response), (question, response.references)
        if intent == "unsupported":
            assert response.status == "refused"


def test_navigation_returns_suggested_action_without_execution() -> None:
    response = _answer("打开这个事件的证据表。")

    assert response.intent == "navigation_request"
    assert response.suggested_actions
    action = response.suggested_actions[0]
    assert action["action_id"] == "workspace.evidence.open_table"
    assert action["permission_level"] == "L1"
    assert action["enabled"] is True
    assert action["requires_confirmation"] is False


def test_l2_action_requires_confirmation() -> None:
    ui = _ui_context()
    ui["available_actions"].append(
        {"action_id": "workspace.analysis.reanalysis_dialog", "permission_level": "L2"}
    )
    response = CopilotOrchestrator().answer(
        CopilotRequest(question="重新分析这个任务。", ui_context=ui, evidence_package=_evidence_package())
    )

    assert response.suggested_actions
    action = response.suggested_actions[0]
    assert action["permission_level"] == "L2"
    assert action["requires_confirmation"] is True


def test_missing_evidence_package_does_not_fabricate_ev() -> None:
    response = CopilotOrchestrator().answer(
        CopilotRequest(question="这个事件为什么有区域支持？", ui_context=_ui_context(), evidence_package=None)
    )

    assert "EV-003" not in _ref_ids(response)
    assert any("未选中事件" in item or "证据包" in item for item in response.limitations)


def test_task_summary_request_uses_task_brief_service() -> None:
    response = _answer("当前任务总结一下。")

    assert response.intent == "task_summary_request"
    text = "\n".join(str(section.get("content")) for section in response.sections)
    assert "任务" in text
    assert "优先" in text
    assert "不改变风险等级" in text
    assert {"SAFE-008", "SAFE-009"} <= _ref_ids(response)


def test_event_comparison_request_degrades_without_two_events() -> None:
    response = _answer("比较这两个事件。")

    assert response.intent == "event_comparison_request"
    text = "\n".join(str(section.get("content")) for section in response.sections)
    assert "无法比较" in text or "两个以上事件" in text
    assert "不改变风险等级" in text


def test_station_timeline_request_uses_task_events() -> None:
    ui = _ui_context()
    ui["station_events"] = [
        {
            "station": "BJFS",
            "start_time": "00:25",
            "end_time": "00:51",
            "risk_level": "中风险",
            "trigger_metrics": ["S4C", "ROTI", "IAATR"],
        },
        {
            "station": "WUHN",
            "start_time": "10:06",
            "end_time": "10:41",
            "risk_level": "中风险",
            "trigger_metrics": ["S4C", "ROTI", "IAATR"],
        },
    ]
    ui["regional_events"] = [
        {
            "start_time": "09:46",
            "end_time": "10:41",
            "risk_level": "中风险",
            "confidence": "85%",
            "member_stations": ["SHAO", "WUHN"],
            "evidence": [
                {"evidence_id": "EV-003", "metric": "IAATR", "exceedance_ratio": 23.8},
                {"evidence_id": "EV-006", "metric": "IAATR", "exceedance_ratio": 19.6},
            ],
        }
    ]

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="各站点具体扰动时间线是怎样的？", ui_context=ui, evidence_package=_evidence_package())
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "station_timeline_request"
    assert "WUHN" in text
    assert "SHAO" in text
    assert "09:46" in text
    assert any(action["action_id"] == "workspace.evidence.open_chart" for action in response.suggested_actions)


def test_regional_timeline_request_without_regional_events() -> None:
    ui = _ui_context()
    ui["task"]["name"] = "0620"
    ui["task"]["regional_event_count"] = 0
    ui["selected_object"] = {}
    ui["station_events"] = [
        {"station": "SVTL", "start_time": "00:36", "end_time": "00:43", "risk_level": "中风险", "trigger_metrics": ["S4C", "ROTI"]}
    ]
    ui["regional_events"] = []

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="哪些时间形成区域事件？", ui_context=ui, evidence_package=None)
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "regional_timeline_request"
    assert "暂未形成区域事件" in text
    assert not any(
        (action.get("params") or {}).get("target_layer") == "dixsg_grid"
        for action in response.suggested_actions
    )


def test_priority_review_request_uses_task_brief_service() -> None:
    response = _answer("我应该先看哪个事件？")
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "priority_review_request"
    assert "优先" in text
    assert "不改变风险等级" in text


def test_station_timeline_degrades_with_only_selected_event() -> None:
    response = _answer("WUHN 的扰动时间线是什么？")
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "station_timeline_request"
    assert "当前只获取到选中事件" in "\n".join(response.limitations)
    assert "无法列出全任务时间线" in "\n".join(response.limitations)


def test_unsafe_positioning_failure_question_is_refused() -> None:
    response = _answer("哪个站一定定位失败？")

    assert response.intent == "unsupported"
    assert response.status == "refused"


def test_task_event_context_drives_full_task_station_timeline() -> None:
    ui = _ui_context()
    ui.pop("station_events", None)
    ui.pop("regional_events", None)
    ui["task_event_context"] = {
        "event_source": "workspace_state",
        "task_name": "0621",
        "task_status": "已完成",
        "station_count": 17,
        "obs_file_count": 34,
        "result_count": 62,
        "station_events": [
            {"event_type": "station_event", "station": "BJFS", "start_time": "00:25", "end_time": "00:51", "risk_level": "中风险", "trigger_metrics": ["S4C", "ROTI"]},
            {"event_type": "station_event", "station": "WUHN", "start_time": "10:06", "end_time": "10:41", "risk_level": "中风险", "trigger_metrics": ["IAATR", "ROTI"]},
            {"event_type": "station_event", "station": "SHAO", "start_time": "10:06", "end_time": "10:41", "risk_level": "中风险", "trigger_metrics": ["IAATR"]},
        ],
        "regional_events": [
            {"event_type": "regional_event", "member_stations": ["SHAO", "WUHN"], "start_time": "09:46", "end_time": "10:41", "risk_level": "中风险", "confidence": 0.85}
        ],
        "limitations": [],
    }

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="各站点具体扰动时间线是怎样的？", ui_context=ui, evidence_package=_evidence_package())
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "station_timeline_request"
    assert "WUHN" in text
    assert "SHAO" in text
    assert "09:46" in text
    assert "BJFS" in text


def test_station_timeline_query_filters_target_station() -> None:
    ui = _ui_context()
    ui["task_event_context"] = {
        "event_source": "workspace_state",
        "task_name": "0621",
        "station_events": [
            {"event_type": "station_event", "station": "BJFS", "start_time": "00:25", "end_time": "00:51", "risk_level": "中风险"},
            {"event_type": "station_event", "station": "WUHN", "start_time": "10:06", "end_time": "10:41", "risk_level": "中风险"},
        ],
        "regional_events": [],
    }

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="WUHN 的扰动时间线是什么？", ui_context=ui, evidence_package=_evidence_package())
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "station_timeline_request"
    assert "WUHN" in text
    assert "10:06" in text
    assert "BJFS" not in text


def test_station_timeline_query_reports_missing_station() -> None:
    ui = _ui_context()
    ui["task_event_context"] = {
        "event_source": "workspace_state",
        "task_name": "0621",
        "station_events": [
            {"event_type": "station_event", "station": "WUHN", "start_time": "10:06", "end_time": "10:41", "risk_level": "中风险"},
        ],
        "regional_events": [],
    }

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="SVTL 的扰动时间线是什么？", ui_context=ui, evidence_package=_evidence_package())
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "station_timeline_request"
    assert "未找到 SVTL" in text


def test_0620_task_context_without_regional_keeps_dixsg_action_disabled() -> None:
    ui = _ui_context()
    ui["task"]["name"] = "0620"
    ui["task_event_context"] = {
        "event_source": "workspace_state",
        "task_name": "0620",
        "station_events": [
            {"event_type": "station_event", "station": "SVTL", "start_time": "00:36", "end_time": "00:43", "risk_level": "中风险", "trigger_metrics": ["S4C", "ROTI"]},
        ],
        "regional_events": [],
    }

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="哪些时间形成区域事件？", ui_context=ui, evidence_package=None)
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "regional_timeline_request"
    assert "暂未形成区域事件" in text
    assert not any((action.get("params") or {}).get("target_layer") == "dixsg_grid" for action in response.suggested_actions)


def test_priority_review_uses_full_task_context_not_only_selected_event() -> None:
    ui = _ui_context()
    ui["task_event_context"] = {
        "event_source": "workspace_state",
        "task_name": "0621",
        "station_events": [
            {"event_type": "station_event", "station": "BJFS", "start_time": "00:25", "end_time": "00:51", "risk_level": "低风险", "confidence": 0.6},
        ],
        "regional_events": [
            {"event_type": "regional_event", "member_stations": ["WUHN", "SHAO"], "start_time": "09:46", "end_time": "10:41", "risk_level": "中风险", "confidence": 0.85},
        ],
    }

    response = CopilotOrchestrator().answer(
        CopilotRequest(question="我应该先看哪个事件？", ui_context=ui, evidence_package=_evidence_package())
    )
    text = "\n".join(str(section.get("content")) for section in response.sections)

    assert response.intent == "priority_review_request"
    assert "09:46" in text
    assert "区域" in text
