# PySide Component Options

本文件只做候选分析，不安装、不联网、不做最终技术决策。

## 路线 A：纯 PySide6 Widgets 重构

| 选项 | 能解决什么 | 当前支持证据 | 风险 | 建议 |
|---|---|---|---|---|
| QSS Design Tokens | 统一色彩/圆角/间距 | `theme.py`, `style.py` 已有 tokens | 需执行一致 | 采用 |
| 自定义 Card/Nav/Drawer/Dialog | 统一产品壳 | 当前已有 TopBar/SideNav/Card 类雏形 | 需拆组件 | 采用 |
| QSplitter | 主工作区/侧栏可拖拽 | `main_window.py` 使用 legacy_shell | 控制尺寸复杂 | 局部采用 |
| QStackedWidget | 页面切换稳定 | 主窗口已使用 | 页面过多会继续堆积 | 采用但精简 |
| QDockWidget | 右侧检查器/底部证据栏 | 当前未见主用 | 设计复杂 | 待验证 |
| QGraphicsView | 地图/态势自绘 | 当前有自绘 map canvas | 交互成本 | 局部采用 |
| PyQtGraph | 曲线性能 | 已依赖并用于页面 | 视觉需定制 | 采用 |
| Matplotlib/Cartopy | 报告和地图图像 | 已依赖 | 渲染较重 | 保留 |
| 自绘控件 | 地图点、图例、时间轴 | 当前已有 | 维护成本 | 局部采用 |

## 路线 B：PySide6 + 开源组件库

| 组件 | 能解决什么 | 当前环境确认 | 许可证 | 打包风险 | 建议 |
|---|---|---|---|---|---|
| QFluentWidgets / PySide6-Fluent-Widgets | 更现代的控件体系 | 当前未安装 | 待联网核实 | 需验证 | 待验证 |
| qdarktheme | 快速统一深色主题 | 当前未安装 | 待联网核实 | 较低但需验证 | 待验证 |
| qt-material | Material 风格主题 | 当前未安装 | 待联网核实 | 主题覆盖可能冲突 | 不建议作为主路线 |
| superqt | 补充高级控件 | 当前未安装 | 待联网核实 | 中等 | 局部待验证 |
| pyqtgraph | 高性能曲线 | 已安装/依赖声明 | 已在项目中使用，许可证仍待正式核实 | 已可用 | 采用 |
| qframelesswindow | 无边框高端窗口 | 当前未安装 | 待联网核实 | Windows 打包需验证 | 待验证 |

## 路线 C：PySide6 + QML/Qt Quick 局部页面

## 【已确认事实】

- 当前代码未见 QML 文件。
- 设计文档中出现 `QWebEngineView` 方向，但当前实现和依赖未确认。
- 当前 UI 全部以 QWidget/PySide6 Widgets 为主。

来源：

```text
src/isd/ui/**/*.py
设计文档/ISD大疆智图式任务中心与任务工作区重构实施指南.md
pyproject.toml
environment.yml
```

## 评估

- 可替换高价值页面：任务中心、地图态势、右侧检查器、Copilot 抽屉。
- 嵌入方式：QWidget 可通过 QQuickWidget/QQuickView 嵌入，但需建立清晰的状态桥接。
- 服务连接：仍应通过 CommandBus 或 ViewModel，不允许 QML 直接查 DB 或调算法。
- 打包风险：QML 资源、Qt Quick 模块、显卡兼容、PyInstaller 数据收集都需验证。
- 学习维护成本：当前团队已有 QWidget 代码基础，QML 会增加双技术栈。
- 当前时限建议：不作为 A1 主路线；可在后续做单页原型验证。

