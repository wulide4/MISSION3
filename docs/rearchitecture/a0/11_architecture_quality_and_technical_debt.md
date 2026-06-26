# Architecture Quality And Technical Debt

| 维度 | 等级 | 依据 | 影响 |
|---|---|---|---|
| 分层清晰度 | 可接受 | CommandBus/Service/Repository 架构明确，但 UI 存在越层读取 | 新 UI 可复用服务，但需清理例外 |
| UI 逻辑负担 | 严重 | `ProjectWorkspacePage` 212 KB，旧页复用多 | 难维护，难统一视觉和交互 |
| Application Service 可复用 | 良好 | 项目、任务、结果、诊断、区域、证据、报告服务齐全 | 可作为重构稳定底座 |
| CommandBus 一致性 | 可接受 | 多数页面通过 bus；少数页面直读/直调 | 需补齐服务边界 |
| DTO 稳定性 | 可接受 | Pydantic 模型完整；DB 表名和 Domain 命名有差异 | 设计文档需统一术语 |
| 前后端重复 | 当前不适用 | 当前目录无 Web/API | 若另有 Web 分支需另审 |
| 状态管理 | 风险 | WorkspaceContext、页面内字段、DB 状态并存 | 容易出现最新任务/选中事件混乱 |
| 错误处理 | 可接受 | CommandBus 捕获异常，UI 多处 QMessageBox | 提示风格不统一 |
| 后台任务 | 良好 | TaskWorkerManager 线程、QThread 下载/地图/Agent | 报告导出仍可能同步卡顿 |
| 配置管理 | 可接受 | SettingsService + defaults + DB settings | Agent/API key、安全展示需更清晰 |
| 测试覆盖 | 可接受 | tests 覆盖服务、诊断、Copilot、数据库 | UI 视觉/端到端覆盖不足 |
| 打包风险 | 风险 | PyInstaller spec 存在但依赖和新模块需复核 | 竞赛演示可能受缺依赖影响 |
| 技术债务 | 严重 | 旧页面、新壳、局部产品样式混合 | UI 重构不能只改颜色 |
| 维护成本 | 风险 | 大文件和重复入口多 | 后续迭代成本高 |

## 当前问题清单

| 类别 | 现象 | 根因 | 影响 | 文件 | 优先级 |
|---|---|---|---|---|---|
| 产品定位 | 项目/任务/分析运行概念混用 | 旧工具页迁移中 | 用户不知从哪开始 | `main_window.py`, `project_center_page.py`, `task_page.py` | P0 |
| 信息架构 | 工作区塞入过多入口 | 缺少产品主流程取舍 | 看起来像功能堆叠 | `project_workspace_page.py` | P0 |
| PySide UI | 深色主题与局部产品样式混合 | token 不统一执行 | 视觉割裂 | `theme.py`, `style.py` | P1 |
| Web UI | 当前目录无 Web | 目录缺失或分支不一致 | 无法作为现状设计依据 | 当前目录 | P0 |
| API | 当前目录无 FastAPI | 依赖和目录缺失 | 无法支撑 Web 说法 | 当前目录 | P0 |
| 数据层 | DB 有旧绝对路径样例 | workspace 从旧环境复制 | 演示迁移风险 | `workspace/isd.sqlite3` | P1 |
| 服务层 | 部分 UI 直读结果/算法 | 历史调试页遗留 | 违反 UI 边界 | `home_page.py`, `preprocess_page.py` | P1 |
| 算法边界 | S4C/SIGMA_PHI_F 容易被过度宣传 | 指标代理属性复杂 | 科学表述风险 | `data_condition_service.py`, `evidence_package_service.py` | P0 |
| 报告 | PDF 依赖未在环境声明 | reportlab/weasyprint 动态导入 | 导出失败风险 | `report_service.py`, `pyproject.toml` | P1 |
| Copilot | QA 与智能解读入口重复 | 两套交互并存 | 用户认知成本高 | `copilot_qa_dialog.py`, `evidence_interpretation_dialog.py` | P1 |
| 性能 | 大报告/地图/结果读取可能重 | UI 层处理较多 | 卡顿风险 | `report_service.py`, `visualization_page.py` | P2 |
| 异步进度 | Worker 有进度，报告缺统一异步 | 功能增量实现 | 长任务体验不稳 | `task_worker.py`, `report_dialog.py` | P2 |
| 打包 | spec 未显式包含 knowledge JSON | 新增 AI 资产后未复核 | 打包后 Copilot 可能缺资源 | `isd.spec`, `src/isd/knowledge` | P1 |
| 测试 | UI 视觉缺测试 | PySide 复杂 | 重构回归难控 | `tests/` | P2 |
| 命名 | EvidenceItem/risk_evidence/EV-001 多名 | DB、Domain、UI 分层命名 | 文档和 UI 混淆 | `models.py`, `evidence_package_service.py` | P2 |

