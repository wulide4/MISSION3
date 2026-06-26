# Repository And Layered Architecture

## 高层目录树

```text
ISD/
├── config/defaults/                默认算法、阈值、频率、UI 配置
├── docs/ui_reference/              UI 参考截图
├── src/isd/
│   ├── algorithms/                 指标、预处理、RINEX、轨道、DIXSG、区域 ROTI
│   ├── application/                CommandBus 与应用服务
│   ├── domain/                     Pydantic 领域对象、枚举、Copilot DTO
│   ├── infrastructure/             SQLite、Repository、文件系统、下载、日志
│   ├── knowledge/                  Copilot/知识库 JSON
│   ├── providers/                  站点/文件 Provider 接口与 stub
│   ├── runtime/                    启动准备与崩溃日志
│   ├── ui/                         PySide6 页面、任务工作区、控件、主题
│   └── workers/                    后台分析 Worker
├── tests/                          服务、算法边界、Copilot、数据库等测试
├── workspace/                      SQLite、项目文件、报告、日志、结果
├── 设计文档/                       既有产品/架构/规则/实施方案文档
├── pyproject.toml                  Python 包和依赖声明
├── environment.yml                 Conda 环境
├── isd.spec                        PyInstaller 打包配置
└── 启动ISD.bat                     当前桌面启动脚本
```

## 分层判断

```mermaid
flowchart TD
  UI[PySide6 UI<br/>main_window / pages / project_shell]
  BUS[CommandBus<br/>channels.py]
  APP[Application Services]
  DOMAIN[Domain Models / Enums]
  INFRA[Repositories / Filesystem / Download]
  DB[(SQLite workspace/isd.sqlite3)]
  STORE[(NPZ / reports / project files)]
  ALG[Algorithms]
  WORKER[TaskWorkerManager]

  UI --> BUS
  BUS --> APP
  APP --> DOMAIN
  APP --> INFRA
  APP --> WORKER
  WORKER --> ALG
  WORKER --> STORE
  INFRA --> DB
  INFRA --> STORE
```

## 【已确认事实】

- `bootstrap.py` 初始化 DB、WorkspacePaths、Repository、ResultStore、TaskWorkerManager 和各应用服务，然后把服务注册到 `CommandBus`。
- `channels.py` 定义项目、设置、任务、结果、诊断、区域事件、扰动过程、报告、模板等频道。
- 绝大多数 PySide 页面通过 `bus.dispatch(...)` 访问服务。
- 后台任务通过 `TaskWorkerManager` 线程运行，Worker 调用 `src/isd/algorithms/*` 并写 ResultStore 与任务状态。
- Repository 层负责 SQLite 表读写，数据库迁移位于 `src/isd/infrastructure/db/migrations`。

来源：

```text
src/isd/application/bootstrap.py
src/isd/application/channels.py
src/isd/application/command_bus.py
src/isd/workers/task_worker.py
src/isd/infrastructure/db/sqlite.py
src/isd/infrastructure/repositories/*.py
```

## 越层与边界模糊

## 【已确认事实】

- `src/isd/ui/pages/preprocess_page.py` 直接导入并调用 `isd.algorithms.rinex_compute.compute_scintillation_from_rinex`。
- `src/isd/ui/pages/home_page.py` 直接使用 `np.load(...)` 读取结果文件。
- `ProjectWorkspacePage` 体量约 212 KB，聚合大量地图、图层、事件、证据、报告、Copilot 和 legacy 跳转逻辑。
- `WorkspaceDataDialog` 明确说明复用成熟页面以便 UI 迁移期间保持功能可用。

来源：

```text
src/isd/ui/pages/preprocess_page.py
src/isd/ui/pages/home_page.py
src/isd/ui/project_shell/project_workspace_page.py
src/isd/ui/project_shell/data_dialog.py
```

## 【合理推断】

- 当前总体分层可用，但 UI 层已经承担过多产品编排和部分数据读取逻辑。
- `CommandBus` 是重构时最值得保留的边界，因为它可让新 UI 不直接碰算法和 SQLite。
- `ProjectWorkspacePage` 应拆成只读视图模型/适配器/子组件，而不是继续累积。

## 【待确认事项】

- 是否允许保留 `preprocess_page.py` 的直接算法调试能力，还是必须下沉到服务层。
- 是否把 ResultStore 读取全部纳入 `ResultService`，避免 UI 层直接 `np.load`。

