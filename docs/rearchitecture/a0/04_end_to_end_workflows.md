# End To End Workflows

## 流程 A：数据进入系统

```mermaid
flowchart LR
  A[创建/选择项目] --> B[添加或下载数据]
  B --> C[扫描文件]
  C --> D[识别测站]
  D --> E[数据质量检查]
  E --> F[可分析性判断]
```

| 项 | 内容 |
|---|---|
| 输入 | 本地 OBS/NAV/SP3/CLK/ATX 文件或在线下载结果 |
| 处理服务 | `ProjectService`, `FileScanner`, `ProductMatcher`, `DataConditionService` |
| 输出 | ProjectFile、Station、AnalysisConditionSummary |
| 保存位置 | SQLite `project_files`, `stations`; 项目目录 |
| UI 入口 | `ProjectCenterPage`, `WorkspaceDataDialog`, `DataDownloadPage`, legacy `DataUploadPage` |
| 失败降级 | 无 OBS/无站点则不可分析；缺 NAV/SP3 等则降级 |
| 写数据库 | 是，扫描和项目管理会写 |

## 流程 B：启动分析

```mermaid
flowchart LR
  A[预检] --> B[Task]
  B --> C[SubTask]
  C --> D[Worker]
  D --> E[算法]
  E --> F[Result Store]
  F --> G[数据库 results]
```

| 项 | 内容 |
|---|---|
| 输入 | TaskConfig：项目、站点、日期、系统、指标、参数 |
| 处理服务 | `TaskService`, `TaskWorkerManager`, `ResultStore` |
| 输出 | Task/SubTask 状态、ResultSet、日志、步骤 |
| 保存位置 | SQLite `tasks`, `sub_tasks`, `task_logs`, `task_steps`, `results`; workspace 文件 |
| UI 入口 | `AnalysisStartDialog`, `ProjectWorkspacePage`, `TaskWizardPage`, `DataUploadPage` |
| 失败降级 | 任务可失败、部分完成、停止；Worker 写 latest_error |
| 写数据库 | 是 |

## 流程 C：风险事件

```mermaid
flowchart LR
  A[指标结果] --> B[阈值诊断]
  B --> C[站点事件]
  C --> D[风险证据]
  C --> E[区域融合]
  E --> F[区域事件]
  F --> G[扰动过程]
```

| 项 | 内容 |
|---|---|
| 输入 | `results` 和 ResultStore 序列 |
| 处理服务 | `DiagnosisService`, `RegionalEventService`, `DisturbanceProcessService` |
| 输出 | RiskEvent、RiskEvidence、RegionalRiskEvent、DisturbanceProcess |
| 保存位置 | SQLite 对应事件/证据/过程表 |
| UI 入口 | 任务完成后自动触发；事件页/工作区可查看 |
| 失败降级 | 证据不足不生成事件；区域支持不足不生成区域事件 |
| 写数据库 | 是 |

## 流程 D：空间表达

```text
Stations / Results / Events
→ ProjectWorkspacePage / SpatialLayerState / MapCanvas
→ 测站、ROTI、DIXSG、IPP、观测支持度等图层
→ 地图展示
```

| 项 | 内容 |
|---|---|
| 输入 | 测站坐标、结果统计、事件、DIXSG 网格、IPP 数据 |
| 处理服务 | 主要由 UI 适配，部分读取 `ResultService` |
| 输出 | 地图点、图例、图层状态 |
| 保存位置 | 不新增保存；读取 DB/ResultStore |
| UI 入口 | `ProjectWorkspacePage`, `SituationPage`, `VisualizationPage` |
| 失败降级 | `FallbackMapCanvas` 可在缺图层时显示简化态势 |
| 写数据库 | 否 |

## 流程 E：证据与报告

```mermaid
flowchart LR
  A[Event] --> B[RiskEvidence]
  B --> C[Evidence Package]
  C --> D[事件摘要]
  C --> E[报告预览/导出]
```

| 项 | 内容 |
|---|---|
| 输入 | Project、Task、Result、RiskEvent、RiskEvidence、RegionalRiskEvent |
| 处理服务 | `EvidencePackageService`, `EvidenceInterpretationService`, `ReportService` |
| 输出 | 证据包 JSON 结构、摘要、HTML/PDF/TXT |
| 保存位置 | 报告导出路径；Evidence Package 可另存 |
| UI 入口 | 工作区事件检查器、报告窗口、智能解读窗口 |
| 失败降级 | 无事件/证据则提示；PDF 失败可回退 HTML |
| 写数据库 | 预览/证据包不写；导出写文件 |

## 流程 F：Copilot

```mermaid
flowchart LR
  KB[Knowledge Base] --> O[Local Orchestrator]
  UI[UI Context] --> O
  EP[Evidence Package] --> O
  TB[Task Brief / Timeline] --> O
  O --> V[Validator]
  V --> N[Natural Answer]
  O --> A[L1 Navigation]
  N --> C[Optional Cloud Enhancer]
  C --> V
```

| 项 | 内容 |
|---|---|
| 输入 | 知识库、UI Context、Evidence Package、问题文本 |
| 处理服务 | `CopilotIntentRouter`, `CopilotOrchestrator`, `CopilotResponseValidator`, `CopilotCloudEnhancer`, `CopilotActionExecutor` |
| 输出 | 本地受控回答、可选云端自然化回答、L1 只读导航动作 |
| 保存位置 | 云端增强缓存为内存 dict；不写数据库 |
| UI 入口 | `CopilotQADialog`, `EvidenceInterpretationDialog` |
| 失败降级 | 校验失败安全拒答；云端不可用回退本地回答 |
| 写数据库 | 否 |

