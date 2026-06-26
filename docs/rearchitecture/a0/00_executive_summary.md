# A0 Executive Summary

审计时间：2026-06-22  
项目根目录：当前目录 `E:\2026_mapping_competition\备份0622\ISD`

## 【已确认事实】

- 当前仓库是一个以 PySide6 桌面端为正式主入口的 GNSS 电离层扰动分析 MVP。入口为 `python -m isd`，启动脚本为 `启动ISD.bat`。
- 当前目录未发现 `frontend/`、`src/isd/api/`、`start_web_beta.bat`、`start_product_ui.bat` 或 `start_product_overview.bat`。`pyproject.toml` 与 `environment.yml` 也未声明 FastAPI、uvicorn、React/Vite/Node 依赖。
- 核心架构为 `PySide UI -> CommandBus -> Application Service -> Repository/Infrastructure -> SQLite/ResultStore/Filesystem`。
- 数据库 `workspace/isd.sqlite3` 已存在，并包含项目、任务、子任务、结果、站点事件、风险证据、区域事件、扰动过程、配置等表。
- 当前 workspace 只读统计：6 个项目、11 个任务、40 个测站、122 个项目文件、373 条结果、1202 条站点风险事件、2526 条风险证据、21 条区域风险事件、10 条扰动过程。
- 风险等级由 `DiagnosisService` 的确定性规则产生；Copilot/Agent 只读解释和导航，不参与事件判定。

来源：

```text
启动ISD.bat
pyproject.toml
environment.yml
src/isd/__main__.py
src/isd/application/bootstrap.py
src/isd/application/diagnosis_service.py
src/isd/application/copilot_orchestrator.py
src/isd/application/copilot_action_executor.py
workspace/isd.sqlite3
```

## 【合理推断】

- 当前可交付链路应是 PySide6 桌面端，而不是 Web/API。依据是正式入口、依赖文件、打包 spec 与目录结构均指向桌面端。
- 项目已从“传统多页工具”迁移到“任务中心 + 项目工作区”壳，但旧页面仍被嵌入和复用，因此 UI 处在迁移中期。
- 业务服务、Repository、算法与数据库结构相对可复用；最大问题集中在 UI 信息架构、页面边界和产品叙事。

## 【待确认事项】

- 提示词中提到的 FastAPI、React/Web、local API 子进程、token、Tauri、QtWebEngine 实现，在当前目录未找到，需要确认是否存在于另一个分支或旧目录。
- 当前 UI 参考图与运行截图需要产品负责人确认哪一版是目标方向。
- 是否继续保留 Web 方向、是否引入 QML 或开源 PySide 组件库，仍需后续决策。

## 当前一句话定位

ISD 是一个面向 GNSS/CORS 数据的电离层扰动分析、空间研判、证据解释与报告生成桌面平台。

## 当前主架构摘要

PySide6 负责用户交互；CommandBus 统一服务调用；Application Services 管理项目、任务、数据条件、结果、诊断、区域融合、证据包、报告和 Copilot；Repository 持久化到 SQLite；Worker 在线程中调用算法并写入 NPZ/文件结果；Copilot 读取 UI Context、Knowledge Base 与 Evidence Package 生成受控解释。

## 最大问题概览

1. 当前目录没有 Web/API 实现，但提示词和部分设计文档仍把 Web/API 当作现状，项目边界需要统一。
2. `ProjectWorkspacePage` 过大，聚合地图、图层、事件、证据、报告、Copilot、数据入口和旧页面跳转。
3. 新任务工作区与 legacy 页面并存，信息架构重复。
4. UI 层存在直接读取 NPZ 或调用算法的例外，不完全满足“UI 不越层”的目标。
5. 视觉系统有集中 token，但旧深色主题、迁移样式和局部产品化样式混杂。
6. 报告服务体量很大，同步导出 PDF/HTML/TXT 可能造成 UI 卡顿风险。
7. FastAPI/React/Web 在当前目录属于未实现或缺失，不应纳入当前可交付链。
8. 打包 spec 未覆盖 Copilot 新增模块和知识库 JSON 的完整性需要复核。
9. 数据库 schema 与旧路径样例混在 workspace 中，演示数据来源和迁移状态需要整理。
10. 产品主流程还没有收敛到“小而精”的三四个核心任务。

