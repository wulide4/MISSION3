# QML Migration B8 Acceptance Checklist

本清单用于当前 QML 主流程迁移后的交付验收。目标是确认 QML 页面可启动、可回退、可打包，并且没有越过算法、数据库和风险规则边界。

## 已由 QML 接管的主流程

| 模块 | QML 状态 | 入口 | Fallback |
| -- | -- | -- | -- |
| 任务中心 | 已接管 | 程序启动默认页 | 旧 ProjectCenterPage |
| 任务工作区 | 已接管 | 打开任务 | 旧 ProjectWorkspacePage |
| 态势地图 | 已接管 | 工作区主视图 | 旧工作区/态势页 |
| 数据中心 | 已接管主入口 | 功能中心 -> 数据 | 旧数据中心、下载、预处理 |
| 分析启动 | 已接管主入口 | 功能中心 -> 分析 | 旧高级分析向导 |
| 运行中心 | 已接管主入口 | 功能中心 -> 运行 | 旧运行中心 |
| 事件研判 | 已接管主入口 | 功能中心 -> 事件 | 旧工作区/报告摘要 |
| 报告与成果 | 已接管主入口 | 功能中心 -> 报告 | 旧报告中心 |
| 系统管理 | 已接管常用设置 | 功能中心 -> 设置 | 旧高级设置 |
| Copilot | 已接管主助手 | 右侧助手/事件页 | 旧 Copilot 窗口 |

## 仍由旧版承接的能力

- 真实联网下载、认证、Hatanaka 转换和导入扫描细节。
- 高级预处理天空图、卫星高度角和细节图。
- 高级设置、复杂阈值和算法参数管理。
- 部分旧报告窗口、旧结果窗口和旧运行管理细节。
- 需要人工确认的写操作和异常恢复流程。

## 硬边界

- QML 不直接查询 SQLite。
- QML 不直接调用算法函数。
- QML 不修改 GNSS 指标公式、阈值、风险诊断规则或区域融合规则。
- Copilot 只做解释和 L1 只读导航，不参与事件判定。
- 数据库结构不修改，不新增迁移。
- 打包时必须带上 `src/isd/ui/project_shell/qml` 和 `src/isd/knowledge`。

## 快速验收命令

```powershell
$env:PYTHONPATH='src'
conda run -n isd-mvp python -m py_compile src/isd/ui/project_shell/qml_project_workspace_page.py src/isd/ui/project_shell/qml_project_center_page.py src/isd/ui/main_window.py
```

```powershell
$env:PYTHONPATH='src'
$env:QT_QPA_PLATFORM='offscreen'
conda run -n isd-mvp python -c "import sys; from pathlib import Path; from PySide6.QtWidgets import QApplication; from isd.application.bootstrap import bootstrap; from isd.ui.main_window import MainWindow; app=QApplication.instance() or QApplication(sys.argv); ctx=bootstrap(Path('src/isd').resolve()); win=MainWindow(ctx); print(type(win.project_center_page).__name__, type(win.project_workspace_page).__name__)"
```

## 必查场景

- 启动默认进入 QML 任务中心。
- 双击任务进入 QML 工作区。
- 功能中心可打开数据、运行、分析、事件、报告和设置。
- 事件列表可选择区域事件和站点事件。
- Evidence Package 摘要、证据项和只读摘要可展示。
- Copilot 可基于当前事件回答，并只给出 L1 导航动作。
- 报告预览可生成，导出仍走旧服务。
- 旧版中心、旧版工作区和旧版高级页面仍可打开。
- 1366x768 和 1920x1010 两种尺寸可加载。
- PyInstaller spec 包含 QML 与知识库数据。
- 若 QML 加载失败，程序应回退到旧版 Widgets，并在 `workspace/logs/qml_fallback.log` 记录失败面、QML 文件和错误信息。

## 当前打包关注点

- `isd.spec` 已收集 `isd/ui/project_shell/qml`。
- `isd.spec` 已收集 `isd/knowledge`，用于本地 Copilot 知识库。
- `isd.spec` 已补充 QML 工作区依赖的 Copilot、Evidence Package、Task Template 和相关 domain hiddenimports。
- `isd.ui.project_shell.qml_diagnostics` 负责记录 QML fallback 诊断信息。
- 打包前仍建议执行一次真实 PyInstaller 构建，并在无源码环境下打开 Copilot 和事件研判页。
