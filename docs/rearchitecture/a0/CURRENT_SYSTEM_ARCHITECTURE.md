# ISD Current System Architecture

审计阶段：A0 当前系统全景审计与重构输入文档  
审计日期：2026-06-22  
项目根目录：当前目录 `E:\2026_mapping_competition\备份0622\ISD`

## 1. 项目摘要

## 【已确认事实】

ISD 当前目录是一个 PySide6 桌面端 GNSS 电离层扰动分析系统。正式入口是 `python -m isd`，由 `启动ISD.bat` 调用 Conda 环境 `isd-mvp` 启动。系统包含项目管理、数据导入/下载/扫描、数据条件评估、任务创建和执行、指标结果保存、风险事件诊断、区域事件融合、扰动过程融合、证据包、报告和 Copilot/Agent 辅助解释。

来源：

```text
启动ISD.bat
src/isd/__main__.py
src/isd/application/bootstrap.py
src/isd/ui/main_window.py
```

## 【已确认事实】

当前目录未发现 FastAPI/React/Web 实现：无 `frontend/`、无 `src/isd/api/`，依赖文件也未包含 FastAPI、uvicorn、React/Vite。Web/API 只能列为待确认事项。

## 2. 程序目的

ISD 试图把 GNSS/CORS 观测数据从“文件和指标”转化为“任务、结果、事件、证据、空间态势和报告”。它比普通指标脚本多了项目管理、数据条件判断、任务追踪、结果检索、事件诊断、区域融合、证据链、受控解释和报告输出。

## 3. 用户与场景

## 【合理推断】

主要使用者可能是竞赛评委、GNSS/CORS 数据处理人员、电离层扰动研究人员和工程展示人员。典型任务是：导入或下载数据，判断是否可分析，启动任务，查看哪些测站在哪些时段出现异常，理解风险依据，生成报告。

## 4. 功能地图

```text
数据：创建项目、导入/下载、扫描、测站识别、质量检查
分析：预检、创建 Task/SubTask、后台 Worker、结果写入
结果：曲线、网格、中间结果、导出
事件：站点风险事件、风险证据、区域事件、扰动过程
空间：测站、事件、ROTI、DIXSG、IPP、观测支持度
证据：Evidence Package、事件摘要、智能解读
报告：预览、HTML/PDF/TXT 导出
AI：知识库、UI Context、Copilot、本地/云端受控解释、L1 导航
```

## 5. 总架构图

```mermaid
flowchart TD
  UI[PySide6 UI] --> BUS[CommandBus]
  BUS --> PS[Project/Data/Task/Result Services]
  BUS --> ES[Diagnosis/Regional/Process Services]
  BUS --> RS[Report/Evidence/Copilot Services]
  PS --> REPO[Repositories]
  ES --> REPO
  PS --> WORKER[TaskWorkerManager]
  WORKER --> ALG[Algorithms]
  WORKER --> STORE[ResultStore / Workspace Files]
  REPO --> DB[(SQLite)]
  RS --> STORE
  RS --> KB[Knowledge JSON]
```

## 6. 目录分层

## 【已确认事实】

- `domain`：领域对象和枚举。
- `application`：服务、CommandBus、Copilot、报告、证据、诊断、区域融合。
- `infrastructure`：SQLite、Repository、文件扫描、下载、ResultStore。
- `algorithms`：指标和预处理算法。
- `workers`：后台任务执行。
- `ui`：PySide6 主窗口、页面、项目工作区、控件和主题。
- `knowledge`：Copilot 知识库 JSON。
- `workspace`：运行数据、数据库、报告和日志。

## 7. 领域模型

核心对象关系：

```text
Project -> Station / ProjectFile / Task
Task -> SubTask -> Result
Result -> RiskEvidence -> RiskEvent
RiskEvent -> RegionalRiskEvent -> DisturbanceProcess
RiskEvent + Evidence + Result -> Evidence Package -> Report/Copilot
```

产品界面中的“任务”当前存在混用：有时是项目卡片，有时是 Task 分析运行，有时是项目工作区。重构前必须统一术语。

## 8. 数据库

## 【已确认事实】

数据库 `workspace/isd.sqlite3` 存在，schema migrations 共有 5 条。只读统计显示当前 workspace 包含 6 个项目、11 个任务、373 条结果、1202 条站点风险事件、2526 条风险证据、21 条区域事件和 10 条扰动过程。

关键表：

```text
projects, stations, project_files, tasks, sub_tasks, results,
risk_events, risk_evidence, regional_risk_events,
regional_risk_event_members, disturbance_processes,
disturbance_process_members, task_logs, task_steps,
settings, templates, validation_issues
```

## 9. 业务流程

### 数据进入

项目创建/选择 -> 添加或下载文件 -> 扫描文件 -> 识别测站 -> 数据质量检查 -> 可分析性判断。

服务：`ProjectService`, `DataConditionService`。保存：`projects`, `project_files`, `stations`。

### 启动分析

预检 -> Task -> SubTask -> Worker -> 算法 -> ResultStore -> `results`。

服务：`TaskService`, `TaskWorkerManager`。写数据库：是。

### 风险事件

指标结果 -> 阈值诊断 -> 站点事件 -> 风险证据 -> 区域融合 -> 区域事件 -> 扰动过程。

服务：`DiagnosisService`, `RegionalEventService`, `DisturbanceProcessService`。写数据库：是。

### 证据与报告

Event -> Evidence -> Evidence Package -> 智能解读/事件摘要 -> 报告预览/导出。

服务：`EvidencePackageService`, `EvidenceInterpretationService`, `ReportService`。预览不写 DB，导出写文件。

### Copilot

Knowledge Base + UI Context + Evidence Package + Task Brief/Timeline -> Local Orchestrator -> Validator -> Natural Answer -> L1 Navigation；云端增强可选且必须通过校验。

## 10. 算法和指标

## 【已确认事实】

当前可见指标包括 ROTI、AATR、IAATR、S4C、SIGMA_PHI_F、DIXSG、CROT、IPP、REGIONAL_ROTI 等。实际参与站点事件诊断的是 SIGMA_PHI_F、S4C、ROTI、IAATR。AATR 和 DIXSG 在 v1 中更多承担诊断上下文和空间表达。

来源：

```text
src/isd/domain/enums.py
src/isd/application/diagnosis_service.py
src/isd/algorithms/metrics.py
src/isd/algorithms/rinex_compute.py
src/isd/algorithms/dixsg.py
src/isd/algorithms/regional_roti.py
```

## 11. 风险和证据

## 【已确认事实】

风险等级由确定性规则得到。站点事件规则为 `rules-v1`，至少 2 个指标在 5 分钟窗口内触发，并满足最小持续时间。权重为 SIGMA_PHI_F 0.40、S4C 0.30、ROTI 0.20、IAATR 0.10。区域事件规则为 `regional-rules-v1`，过程融合规则为 `process-rules-v1`。

## 12. PySide UI

## 【已确认事实】

`MainWindow` 使用 `TopBar + shell_stack`，包含 `ProjectCenterPage`、`ProjectWorkspacePage` 和 legacy shell。legacy shell 内有 `SituationPage`、`WorkspacePage`、`EventPage`、`ReportCenterPage`。工作区还会打开数据、运行、结果、报告、证据包、智能解读、Copilot 等多个对话框。

主要问题是新壳和旧页面共存，`ProjectWorkspacePage` 体量过大，右侧上下文检查器与旧页面收纳箱边界不清，多个入口重复。

## 13. Web/API

## 【已确认事实】

当前目录未发现 Web/API。提示词要求审计 FastAPI、React/Web，但当前仓库实际代码无法支持这些结论。

## 14. Copilot

Copilot 当前是受控只读解释层。它读取 Knowledge Base、UI Context 和 Evidence Package，生成本地回答；可选 Cloud Enhancer 只改善自然表达。Action Executor 只允许 L1 只读导航，不执行 L2/L3 或写操作。

## 15. 报告

`ReportService` 支持预览和 HTML/PDF/TXT 导出。PDF 依赖 reportlab 或 weasyprint，但当前依赖文件未声明这些库。证据约束解读可写入 HTML/TXT，PDF 当前会跳过该部分。

## 16. 启动和打包

当前部署链：`启动ISD.bat -> conda env isd-mvp -> python -m isd -> bootstrap -> PySide6 MainWindow`。PyInstaller spec 存在，但需复核 knowledge JSON、Copilot 新模块和 PDF 动态依赖。

## 17. 当前成熟度

## 【已确认事实】

稳定或较稳定：算法、数据库、Repository、TaskWorker、CommandBus、核心服务、诊断/区域/过程规则、ResultStore、Evidence Package、本地 Copilot 约束、HTML/TXT 报告。

原型或迁移中：项目工作区 UI、任务中心产品化壳、Copilot 弹窗交互、智能解读入口、地图工作台视觉、报告 PDF、Web/API。

## 18. 主要问题

1. 当前目录没有 Web/API，但需求描述仍包含 Web/API。
2. UI 产品主线不够收敛。
3. `ProjectWorkspacePage` 职责过多。
4. legacy 页面与新工作区重复。
5. 部分 UI 越层读取结果或调用算法。
6. 主题 token 存在，但视觉执行混杂。
7. 报告 PDF 依赖不明确。
8. Agent/Copilot 入口重复。
9. 数据库样例存在旧绝对路径。
10. 打包配置可能未覆盖新增知识库和 AI 模块。

## 19. 可复用资产

1. algorithms
2. domain models/enums
3. SQLite schema 和 migrations
4. repositories
5. CommandBus/channels
6. Project/Task/Result services
7. Diagnosis/Regional/Process services
8. ResultStore
9. Evidence Package
10. Knowledge Base + Copilot validators
11. ReportService 的 HTML/TXT 输出
12. PyQtGraph/Matplotlib/Cartopy 可视化经验

## 20. 重构约束

必须遵守 `AGENTS.md`：不改算法、阈值、风险规则、区域融合、数据库结构、任务执行逻辑；UI 不直接查 SQLite、不直接调算法；任务工作区只能有一个品牌栏；右侧栏是上下文检查器；中央地图最大；每次只实现当前阶段。

## 21. 待确认问题

- Web/API 是否存在于其他目录。
- 是否冻结 Web。
- 竞赛版核心主流程是什么。
- 是否保留 legacy 页面可见入口。
- 是否引入 QML 或开源组件库。
- Copilot 常驻还是按需打开。
- 报告 PDF 是否必须。
- 是否清理 workspace 中旧绝对路径数据。
- UI 目标分辨率和演示机器配置。
- 任务/项目/分析运行术语如何统一。

## 22. 后续设计需要回答的问题

1. 程序最核心的三个用户任务是什么。
2. 首页只应该显示什么。
3. 哪些功能属于低频功能。
4. 是否保留 Web。
5. 是否试验 QML。
6. 是否采用开源 PySide 组件。
7. Copilot 应常驻还是按需打开。
8. 报告、数据导入、分析启动分别放在哪里。
9. 一个演示流程应该控制在几步。
10. 竞赛版和长期产品版是否分开。

