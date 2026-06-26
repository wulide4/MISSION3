from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CopilotAction:
    action_id: str
    help_id: str
    label: str
    permission_level: str
    description: str
    requires_confirmation: bool

    @property
    def enabled_by_default(self) -> bool:
        return self.permission_level in {"L0", "L1", "L2"}

    def to_suggestion(
        self,
        *,
        enabled: bool,
        reason: str | None = None,
        params: dict | None = None,
    ) -> dict:
        payload = {
            "action_id": self.action_id,
            "help_id": self.help_id,
            "label": self.label,
            "permission_level": self.permission_level,
            "enabled": enabled and self.permission_level != "L3",
            "requires_confirmation": self.requires_confirmation or self.permission_level == "L2",
            "description": self.description,
            "disabled_reason": reason,
        }
        if params:
            payload["params"] = params
        return payload


class CopilotActionRegistry:
    def __init__(self) -> None:
        self._actions = {
            action.action_id: action
            for action in [
                CopilotAction(
                    "workspace.evidence.open_table",
                    "HELP-RESULT-002",
                    "查看证据表",
                    "L1",
                    "打开当前事件的证据表。",
                    False,
                ),
                CopilotAction(
                    "workspace.evidence.open_chart",
                    "HELP-RESULT-003",
                    "查看指标曲线",
                    "L1",
                    "打开当前事件的指标曲线。",
                    False,
                ),
                CopilotAction(
                    "workspace.layer.switch",
                    "HELP-RESULT-004",
                    "切换空间图层",
                    "L1",
                    "切换当前工作区空间图层。",
                    False,
                ),
                CopilotAction(
                    "workspace.event.summary",
                    "HELP-RESULT-005",
                    "生成事件摘要",
                    "L1",
                    "打开当前事件摘要预览。",
                    False,
                ),
                CopilotAction(
                    "workspace.evidence.open_package",
                    "HELP-RESULT-006",
                    "查看证据包",
                    "L1",
                    "打开当前事件 Evidence Package。",
                    False,
                ),
                CopilotAction(
                    "workspace.evidence_package.open",
                    "HELP-RESULT-006",
                    "查看证据包",
                    "L1",
                    "打开当前事件 Evidence Package。",
                    False,
                ),
                CopilotAction(
                    "workspace.report.open",
                    "HELP-RESULT-007",
                    "生成报告",
                    "L1",
                    "打开任务级报告生成入口。",
                    False,
                ),
                CopilotAction(
                    "workspace.interpretation.open",
                    "HELP-RESULT-006",
                    "打开智能解读",
                    "L1",
                    "打开当前事件的证据约束解读入口。",
                    False,
                ),
                CopilotAction(
                    "workspace.data.manage",
                    "HELP-DATA-001",
                    "添加本地数据",
                    "L1",
                    "打开数据管理入口。",
                    False,
                ),
                CopilotAction(
                    "workspace.data.download",
                    "HELP-DATA-002",
                    "在线下载",
                    "L1",
                    "打开在线下载入口。",
                    False,
                ),
                CopilotAction(
                    "workspace.analysis.reanalysis_dialog",
                    "HELP-TASK-003",
                    "重新分析",
                    "L2",
                    "打开分析启动向导并等待用户确认。",
                    True,
                ),
                CopilotAction(
                    "workspace.analysis.start_dialog",
                    "HELP-TASK-002",
                    "开始分析",
                    "L2",
                    "打开分析启动向导并等待用户确认。",
                    True,
                ),
                CopilotAction(
                    "task_center.open_task",
                    "HELP-TASK-001",
                    "打开任务",
                    "L1",
                    "进入选中任务工作区。",
                    False,
                ),
                CopilotAction(
                    "task_center.create_task",
                    "HELP-TASK-001",
                    "新建任务",
                    "L2",
                    "打开新建任务流程并等待用户确认。",
                    True,
                ),
                CopilotAction(
                    "settings.agent_config",
                    "HELP-SETTINGS-001",
                    "配置云端增强",
                    "L1",
                    "打开云端增强解读设置说明。",
                    False,
                ),
            ]
        }

    def get(self, action_id: str) -> CopilotAction | None:
        return self._actions.get(action_id)

    def all(self) -> list[CopilotAction]:
        return list(self._actions.values())

    def match_question(self, question: str) -> list[CopilotAction]:
        text = "".join(str(question or "").lower().split())
        matches: list[CopilotAction] = []
        if "证据包" in text or "evidencepackage" in text:
            return [self._actions["workspace.evidence_package.open"]]
        if "证据表" in text or "查看证据" in text:
            matches.append(self._actions["workspace.evidence.open_table"])
        if "指标曲线" in text or "显示曲线" in text or "iaatr曲线" in text:
            matches.append(self._actions["workspace.evidence.open_chart"])
        if "切换" in text and ("图层" in text or "dixsg" in text or "ipp" in text or "roti" in text):
            matches.append(self._actions["workspace.layer.switch"])
        if "报告" in text:
            matches.append(self._actions["workspace.report.open"])
        if "证据包" in text:
            matches.append(self._actions["workspace.evidence_package.open"])
        if "重新分析" in text:
            matches.append(self._actions["workspace.analysis.reanalysis_dialog"])
        if "添加数据" in text:
            matches.append(self._actions["workspace.data.manage"])
        if "在线下载" in text or "下载" in text:
            matches.append(self._actions["workspace.data.download"])
        if "事件摘要" in text or "生成摘要" in text:
            matches.append(self._actions["workspace.event.summary"])
        if "智能解读" in text or "证据解读" in text:
            matches.append(self._actions["workspace.interpretation.open"])
        if "证据表" in text:
            matches.append(self._actions["workspace.evidence.open_table"])
        if "指标曲线" in text or "曲线" in text:
            matches.append(self._actions["workspace.evidence.open_chart"])
        return list(dict.fromkeys(matches))
