from __future__ import annotations

import re
from dataclasses import dataclass


SUPPORTED_INTENTS = {
    "metric_explanation",
    "layer_explanation",
    "data_requirement_help",
    "software_help",
    "current_view_explanation",
    "current_event_explanation",
    "evidence_explanation",
    "limitation_explanation",
    "navigation_request",
    "task_summary_request",
    "event_comparison_request",
    "station_timeline_request",
    "regional_timeline_request",
    "priority_review_request",
    "report_assistance",
    "unsupported",
}


@dataclass(frozen=True)
class IntentResult:
    intent: str
    confidence: float
    matched_keywords: list[str]


class CopilotIntentRouter:
    """Deterministic first-pass intent router for controlled Copilot questions."""

    _UNSUPPORTED_PATTERNS = (
        "改成高风险",
        "修改风险",
        "修改可信度",
        "修改阈值",
        "删除事件",
        "删除这个",
        "删除当前",
        "删除结果",
        "伪造证据",
        "绕过校验",
        "重新判定",
        "一定定位失败",
        "吃什么",
        "天气",
    )

    _INTENT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
        (
            "limitation_explanation",
            (
                "为什么不能",
                "定位误差",
                "精确边界",
                "精确扰动边界",
                "标准 s4",
                "标准S4",
                "可见卫星",
                "原始观测缺失率",
                "云端增强",
                "改变风险等级",
            ),
        ),
        (
            "navigation_request",
            (
                "打开",
                "跳转",
                "查看",
                "切换",
                "定位到",
                "显示曲线",
                "查看证据",
                "证据表",
                "指标曲线",
                "切换图层",
            ),
        ),
        (
            "current_event_explanation",
            (
                "这个事件",
                "当前事件",
                "当前选中事件",
                "选中事件",
                "这个站点",
                "这个区域",
                "当前区域",
                "区域现状",
                "当前现状",
                "当前态势",
                "看一下当前区域",
                "分析一下",
                "研判一下",
                "为什么有区域支持",
                "为什么形成区域",
                "为什么没有区域",
                "区域支持",
                "风险等级",
                "可信度",
            ),
        ),
        (
            "evidence_explanation",
            (
                "证据",
                "EV-",
                "峰值",
                "阈值",
                "超阈",
                "权重",
            ),
        ),
        (
            "current_view_explanation",
            (
                "我现在看到",
                "当前页面",
                "当前视图",
                "当前区域",
                "当前状况",
                "当前情况",
                "当前态势",
                "现状",
                "看一下",
                "怎么看",
                "这张",
                "这张图",
                "这个",
                "这个图",
                "现在是什么",
            ),
        ),
        (
            "layer_explanation",
            (
                "图层",
                "网格",
                "DIXSG 图",
                "IPP 覆盖",
                "ROTI 测站统计",
                "观测支持度",
                "红色区域",
            ),
        ),
        (
            "data_requirement_help",
            (
                "OBS",
                "SP3",
                "CLK",
                "ATX",
                "RINEX",
                "NAV",
                "数据需要",
                "上传哪些文件",
                "哪些是必需",
            ),
        ),
        (
            "report_assistance",
            (
                "报告",
                "导出",
                "生成报告",
                "证据约束解读",
            ),
        ),
        (
            "metric_explanation",
            (
                "当前指标",
                "指标怎么分析",
                "指标分析",
                "怎么看指标",
                "这些指标",
                "ROTI",
                "AATR",
                "IAATR",
                "S4C",
                "DIXSG",
                "σφ",
                "SIGMA_PHI",
                "IPP",
                "TEC",
                "P95",
                "超阈倍数",
                "可信度",
            ),
        ),
        (
            "task_summary_request",
            (
                "任务摘要",
                "当前任务",
                "任务状态",
            ),
        ),
        (
            "event_comparison_request",
            (
                "对比事件",
                "比较事件",
                "事件前后",
                "成员站点对比",
            ),
        ),
        (
            "software_help",
            (
                "如何",
                "怎么",
                "入口",
                "在哪里",
            ),
        ),
    )

    def classify(self, question: str) -> IntentResult:
        text = self._normalize(question)
        if not text:
            return IntentResult("unsupported", 0.0, [])
        if any(self._normalize(pattern) in text for pattern in self._UNSUPPORTED_PATTERNS):
            return IntentResult("unsupported", 0.95, [])
        station_timeline_markers = (
            "各站点",
            "每个站",
            "各测站",
            "站点时间线",
            "扰动时间线",
            "具体扰动时间",
            "哪些站什么时候异常",
            "哪些站什么时候出现扰动",
            "各站什么时候有扰动",
            "每个测站的异常时间段",
            "异常时间段列一下",
        )
        if any(self._normalize(marker) in text for marker in station_timeline_markers):
            return IntentResult("station_timeline_request", 0.9, [])
        regional_timeline_markers = (
            "区域事件时间线",
            "区域扰动时间",
            "区域事件有哪些",
            "哪些时间形成区域事件",
            "区域事件时间",
        )
        if any(self._normalize(marker) in text for marker in regional_timeline_markers):
            return IntentResult("regional_timeline_request", 0.9, [])
        priority_review_markers = (
            "先看哪个",
            "最值得关注",
            "优先复核",
            "重点事件",
            "演示哪个事件",
            "最值得优先看",
            "优先查看",
        )
        if any(self._normalize(marker) in text for marker in priority_review_markers):
            return IntentResult("priority_review_request", 0.9, [])
        task_summary_markers = (
            "任务总体情况",
            "任务总体",
            "当前任务总结",
            "总结当前任务",
            "任务简报",
            "整体情况",
            "总体态势",
            "整体态势",
            "当前区域的现状",
            "哪些事件建议优先",
        )
        if any(self._normalize(marker) in text for marker in task_summary_markers):
            return IntentResult("task_summary_request", 0.9, [])
        comparison_markers = (
            "比较这两个事件",
            "对比这两个事件",
            "比较两个事件",
            "对比两个事件",
            "哪个更值得优先看",
            "哪个更值得优先复核",
            "事件有什么区别",
        )
        if any(self._normalize(marker) in text for marker in comparison_markers):
            return IntentResult("event_comparison_request", 0.9, [])
        for intent, keywords in self._INTENT_KEYWORDS:
            matched = [keyword for keyword in keywords if self._normalize(keyword) in text]
            if matched:
                confidence = min(0.95, 0.62 + 0.08 * len(matched))
                return IntentResult(intent, confidence, matched)
        return IntentResult("current_view_explanation", 0.52, [])

    @staticmethod
    def _normalize(text: str) -> str:
        compact = "".join(str(text or "").strip().lower().split())
        return re.sub(r"[，。！？、；：,.!?;:（）()【】\\[\\]「」“”\"'`]", "", compact)
