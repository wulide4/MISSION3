# PySide UI Inventory

## 当前主窗口结构

```text
MainWindow
├── TopBar
└── shell_stack
    ├── ProjectCenterPage
    ├── ProjectWorkspacePage
    └── legacy_shell
        ├── SideNav
        └── legacy_stack
            ├── SituationPage
            ├── WorkspacePage
            ├── EventPage
            └── ReportCenterPage
```

来源：`src/isd/ui/main_window.py`

## 页面清单

| 页面/窗口 | 入口 | 服务读取 | 成熟度 | 问题 | 建议 |
|---|---|---|---|---|---|
| ProjectCenterPage | 启动后默认 shell | PROJECT_LIST, ANALYSIS_CONDITION | 原型到可用 | 项目/任务概念混合 | 保留思路，重做信息架构 |
| ProjectWorkspacePage | 打开项目 | 多数频道 | 原型迁移中 | 212 KB，职责过多 | 拆分 |
| WorkspaceDataDialog | 工作区数据入口 | PROJECT_GET_FILES/STATIONS 等 | 可用 | 内嵌旧下载页 | 保留能力，改壳 |
| AnalysisStartDialog | 开始/重新分析 | TASK_VALIDATE/CREATE/START | 可用 | 向导感不足 | 保留服务，重做交互 |
| WorkspaceRunDialog | 运行中心 | TASK_LIST/GET/RESULT_LIST | 可用 | 与 TaskManagementPage 重复 | 合并入口 |
| WorkspaceResultDialog | 成果中心 | RESULT_LIST/SERIES/EXPORT | 可用 | 与 VisualizationPage 重复 | 合并 |
| WorkspaceReportDialog | 报告 | RESULT_LIST/REPORT_PREVIEW/EXPORT | 可用 | 同步导出风险 | 保留，异步化 |
| SituationPage | legacy 态势 | PROJECT/RISK/REGIONAL/PROCESS/STATION | 原型 | 地图/事件另有工作区版本 | 可吸收为总览 |
| EventPage | legacy 事件 | RISK_EVENT/REGIONAL_EVENT | 可用 | 与右侧事件检查器重复 | 合并为检查器 |
| ReportCenterPage | legacy 报告 | REPORT_* | 可用 | 与工作区报告重复 | 保留服务入口，去重 |
| WorkspacePage | legacy 容器 | 子页面 | 过渡层 | 包含 task wizard/download/preprocess/project/result | 不作为主 UI |
| DataDownloadPage | 下载 | SETTINGS_GET + 下载模块 | 可用 | 网络下载复杂 | 保留为低频抽屉/窗口 |
| DataUploadPage | legacy 上传/计算 | PROJECT/TASK | 可用但重 | 61 KB，重复分析流程 | 冻结或拆功能 |
| VisualizationPage | 结果可视化 | RESULT_* | 可用但重 | 78 KB，地图计算在 UI | 保留图表能力 |
| PreprocessPage | 预处理查看 | PROJECT/FILES + 直接算法 | 原型/调试 | UI 直接调用算法 | 重构为服务 |
| SettingsPage | 设置/Agent | SETTINGS_* | 可用 | Agent 配置暴露在设置 | 保留 |
| CopilotQADialog | 工作区 Copilot | UI Context/Evidence/Copilot | 原型可用 | 独立弹窗，非常驻 | 改为上下文抽屉 |
| EvidencePackageDialog | 证据包 | 已生成 package | 可用 | 信息密度高 | 保留 |
| EvidenceInterpretationDialog | 智能解读 | Evidence + Agent | 可用 | 与 Copilot 重复 | 合并入口 |

## 【已确认事实】

- `MainWindow` 默认显示 `ProjectCenterPage`，并保留 legacy shell。
- UI 主题有集中 `theme.py` 与 `project_shell/style.py`，但 `P` tokens 映射回深色主题。
- `ProjectWorkspacePage` 文件体量远大于其他 UI 文件，职责高度集中。
- 多个 legacy 页面仍作为工作区弹窗或 Tab 被复用。

## 【合理推断】

- 当前 UI 不是“颜色没调好”这么简单，而是产品信息架构未收敛。
- 主工作区应保留地图最大区域、右侧上下文检查器、底部证据/时间轴等思路，但需要重新切分组件。

## 【待确认事项】

- 哪些 legacy 页面在竞赛版必须保留可见入口。
- 是否允许将低频功能全部移入“更多/高级”。

