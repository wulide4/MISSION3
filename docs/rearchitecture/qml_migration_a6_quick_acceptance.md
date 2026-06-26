# QML Migration A6 Quick Acceptance

本记录对应当前 QML 迁移的快速收口状态。目标是确认已完成页面、fallback 策略和禁止越界事项。

## 已完成页面

| 页面 | 状态 | 入口 | fallback |
| --- | --- | --- | --- |
| 任务中心 | QML 已接入 | MainWindow 默认首页 | 旧 ProjectCenterPage |
| 分析工作区 | QML 已接入 | 任务中心打开任务 | 旧 ProjectWorkspacePage |
| AI 研判助手 | QML 已接入 | 工作区右侧抽屉、旧弹窗仍可用 | CopilotQADialog |

## 当前 QML 工作区能力

- 显示项目名、状态、站点数量、文件数量、事件数量、风险等级、可信度。
- 显示只读态势地图。
- 支持站点、站点标签、站点事件、区域边界的 QML 图层开关。
- 显示区域事件列表。
- 点击区域事件后同步右侧事件研判卡。
- 右侧 Copilot 抽屉可基于当前选中事件提问。
- Copilot 回答通过 `CopilotOrchestrator` 生成。
- Evidence Package 通过 `EvidencePackageService` 构建。

## 保留 fallback 的功能

- 数据导入；
- 在线下载；
- 质量检查；
- 分析启动；
- 重新分析；
- 证据表；
- 指标曲线；
- Evidence Package 详情窗口；
- 报告生成；
- 旧版 Copilot 弹窗。

这些功能当前仍由旧 Widgets 页面承接，QML 不直接实现写操作。

## 禁止越界确认

- 未修改 GNSS 算法。
- 未修改指标公式。
- 未修改阈值。
- 未修改风险诊断规则。
- 未修改区域融合规则。
- 未修改数据库表结构。
- 未新增迁移。
- 未修改任务执行逻辑。
- QML 页面不直接查询 SQLite。
- QML 页面不直接调用算法函数。

## 当前主链路

```text
启动 ISD
→ QML 任务中心
→ 打开任务
→ QML 分析工作区
→ 只读地图/事件/AI 研判
```

复杂动作链路：

```text
QML 页面点击生成报告/重新分析/旧版工作区
→ Legacy ProjectWorkspacePage
→ 现有 Widgets 功能
```

## 验收命令

```text
conda run -n isd-mvp python -m py_compile src/isd/ui/project_shell/qml_project_workspace_page.py src/isd/ui/main_window.py
conda run -n isd-mvp python -c "... QmlProjectWorkspacePage ... "
conda run -n isd-mvp python -c "... MainWindow ... "
```

## 后续建议

下一轮不建议继续堆页面。应先做一次人工视觉验收：

- 1366x768 是否可用；
- 任务中心是否比旧版更清晰；
- 工作区地图区域是否足够大；
- 右侧事件研判是否信息过密；
- Copilot 抽屉是否应该默认展开；
- 哪些旧 Widgets 功能应继续保留 fallback。
