# Web API And Frontend Inventory

## 【已确认事实】

- 当前目录未发现 `frontend/` 目录。
- 当前目录未发现 `src/isd/api/` 目录。
- 当前目录未发现 `start_web_beta.bat`、`start_product_ui.bat`、`start_product_overview.bat`。
- `pyproject.toml` 和 `environment.yml` 未声明 FastAPI、uvicorn、httpx、React/Vite/Node 相关依赖。
- 搜索 `FastAPI`、`APIRouter`、`uvicorn` 无当前实现命中。
- `isd.spec` 是 PyInstaller 桌面打包配置，没有 Web/Tauri 打包配置。

来源：

```text
当前目录列表
pyproject.toml
environment.yml
isd.spec
rg FastAPI/APIRouter/uvicorn
```

## Web 页面状态矩阵

| 提示词中的页面 | 当前目录状态 | 结论 |
|---|---|---|
| legacy-beta | 未发现 | 待确认是否在其他分支 |
| product | 未发现 | 待确认是否在其他目录 |
| 任务中心 | PySide 有 ProjectCenterPage | Web 未发现 |
| 态势总览 | PySide 有 SituationPage/Workspace Map | Web 未发现 |
| 任务分析 | PySide 有 Task/Analysis UI | Web 未发现 |
| 事件研判 | PySide 有 EventPage/检查器 | Web 未发现 |
| 历史复盘 | 未见独立 Web | 待确认 |
| 数据与运行 | PySide 有 Data/Run Dialog | Web 未发现 |
| 报告中心 | PySide 有 ReportCenter/WorkspaceReportDialog | Web 未发现 |
| 设置 | PySide 有 SettingsPage | Web 未发现 |
| Copilot | PySide 有 CopilotQADialog | Web 未发现 |

## 【合理推断】

- 当前可交付产品链路是 PySide6 桌面端。
- 如果存在 Web/API，应位于另一个仓库副本、未拷贝目录或尚未合并分支；不能把它写入当前现状。

## 【待确认事项】

- 是否还有另一个“0513/0614/ISD”目录包含 Web/API。
- 当前重构是否应冻结 Web 方向，避免多前端分散资源。
- 是否保留未来 API 层作为桌面端/网页端共同后端，需要后续设计阶段确认。

## 当前多前端架构图

```mermaid
flowchart TD
  P[PySide6 Desktop<br/>已确认存在] --> BUS[CommandBus]
  BUS --> APP[Application Services]
  APP --> DB[(SQLite/Filesystem)]
  W[React/Web<br/>当前目录未发现] -.待确认.-> API[FastAPI<br/>当前目录未发现]
  API -.待确认.-> APP
```

