# Reports Config Startup Packaging

## 启动与配置

## 【已确认事实】

- `启动ISD.bat` 设置 `PYTHONPATH=%CD%\src`，通过 `conda run --no-capture-output -n isd-mvp python -m isd` 启动。
- `settings.py` 默认 workspace 为项目根 `workspace`，数据库为 `workspace/isd.sqlite3`，日志为 `workspace/logs`。
- `__main__.py` 在启动前准备 workspace 和 crash hooks，异常写入 `workspace/logs/crash`。
- `environment.yml` 声明 Python 3.11、PySide6、numpy/scipy/pandas/pyarrow、pyqtgraph、matplotlib、cartopy、structlog、requests、pytest/ruff/mypy、pydantic-settings、hatanaka、unlzw3。
- `pyproject.toml` 没有 FastAPI/Web 依赖。

来源：

```text
启动ISD.bat
src/isd/settings.py
src/isd/__main__.py
environment.yml
pyproject.toml
```

## 报告能力

| 类型 | 当前证据 | 可用性 |
|---|---|---|
| 任务报告 | `ReportService.preview_report/export_report` | 可用 |
| 事件摘要 | `ProjectWorkspacePage`, `WorkspaceReportDialog` | 可用 |
| Evidence Package | `EvidencePackageService`, `EvidencePackageDialog` | 可用 |
| HTML | `ReportService._export_html` | 可用 |
| TXT | `ReportService._export_text` | 可用 |
| PDF | reportlab 主路径，weasyprint fallback | 有依赖风险 |
| Word | 未见 docx 导出实现 | 当前不支持 |

## 【已确认事实】

- PySide 报告保存对话框支持 HTML/PDF/TXT。
- 工作区报告窗口提示“证据约束解读不参与风险等级和事件结论判定”。
- 证据约束解读目前仅自动写入 HTML/TXT 报告，PDF 会跳过。
- PDF 导出需要 reportlab 或 weasyprint，但当前依赖文件未声明 reportlab/weasyprint。

来源：

```text
src/isd/application/report_service.py
src/isd/ui/project_shell/report_dialog.py
src/isd/ui/pages/report_page.py
pyproject.toml
environment.yml
```

## 打包

## 【已确认事实】

- `isd.spec` 使用 PyInstaller，入口为 `src/isd/__main__.py`。
- 打包 datas 包含 DB migrations 和 config defaults。
- hiddenimports 覆盖大量算法、服务、UI、下载、cartopy/matplotlib/pyqtgraph。
- `isd.spec` 中未见 QtWebEngine、FastAPI、uvicorn、React、Tauri 相关配置。

## 【待确认事项】

- `isd.spec` 是否已覆盖新增 Copilot/证据/知识库模块和 `src/isd/knowledge/*.json`。
- PDF 依赖 reportlab/weasyprint 是否应纳入环境或禁用 PDF。
- 当前 workspace 样例中的旧绝对路径是否影响演示机迁移。

## 部署图

```mermaid
flowchart TD
  BAT[启动ISD.bat] --> CONDA[conda env isd-mvp]
  CONDA --> MAIN[python -m isd]
  MAIN --> BOOT[bootstrap]
  BOOT --> UI[PySide6 MainWindow]
  BOOT --> DB[(workspace/isd.sqlite3)]
  BOOT --> FS[(workspace files/logs/reports)]
  SPEC[isd.spec] --> PYI[PyInstaller bundle]
```

