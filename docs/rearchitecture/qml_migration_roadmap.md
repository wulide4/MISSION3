# ISD QML UI Migration Roadmap

本路线用于将 ISD 的主要界面逐步迁移为 QML，同时保持现有 PySide Widgets 主程序、CommandBus、Application Service、数据库、算法、风险规则和报告能力稳定。

## 迁移原则

- 只迁移 UI 层，不重写业务系统。
- Python 侧继续通过 CommandBus / Application Service 提供数据和动作。
- QML 只负责展示、布局、动画和用户交互。
- QML 页面不得直接查询 SQLite，不得直接调用算法函数。
- 风险等级、阈值、区域融合、事件诊断、证据包、报告生成逻辑保持不变。
- 每个 QML 页面必须保留 Widgets fallback，直到该页面通过验收。
- 迁移过程按页面推进，不做一次性全量替换。

## 目标架构

```text
PySide6 MainWindow / Shell
    |
    |-- QQuickWidget 页面容器
    |       |
    |       |-- QML Task Center
    |       |-- QML Workspace
    |       |-- QML Copilot Drawer
    |       |-- QML Report Preview Shell
    |
    |-- Legacy Widgets fallback
            |
            |-- ProjectCenterPage
            |-- ProjectWorkspacePage
            |-- Data / Report / Settings dialogs

QML
    |
Python QObject ViewModel / Controller
    |
CommandBus / Application Service
    |
Domain / Repository / Infrastructure
    |
SQLite / Result Store / Filesystem
```

## 阶段 A1：QML 任务中心稳定基线

目标：保留原任务中心的信息架构，用 QML 重构视觉表达。

范围：

- 顶部品牌栏；
- 左侧任务列表；
- 当前任务摘要；
- 指标概览；
- 任务概览、事件分布、数据概况；
- 底部时间轴样式区；
- 旧版中心 fallback。

不做：

- 不引入完整门户导航；
- 不做复杂快捷跳转入口；
- 不改创建任务、打开任务、报告等业务逻辑；
- 不删除旧 ProjectCenterPage。

验收：

- 1366x768 可用；
- 打开程序默认进入 QML 任务中心；
- 旧版中心可回退；
- 真实项目数据能展示；
- 空项目状态不报错；
- QML 离屏加载 `Status.Ready`。

## 阶段 A2：QML 分析工作区原型壳

目标：用 QML 新增并行的分析工作区视觉壳，对齐“地图最大、左图层、右研判、顶操作”的产品结构。

范围：

- 顶部项目状态栏；
- 左侧图层控制；
- 中央态势地图区域；
- 右侧分析结果概览；
- 区域事件列表；
- 数据条件卡片；
- 底部时间轴；
- 旧 Widgets 工作区 fallback。

不做：

- 不改变 `ProjectWorkspacePage.set_project()` 的业务加载逻辑；
- 不改变任务执行逻辑；
- 不改地图图层规则；
- 不改事件、证据、报告服务。

验收：

- 从任务中心打开项目进入 QML 工作区；
- 旧版工作区可回退；
- 可以展示站点、站点事件、区域事件、指标概览；
- 地图区域是最大视觉区域；
- QML 页面不直接访问数据库。

## 阶段 A3：工作区真实图层与选择联动

目标：把 A2 原型从静态壳变成可用的只读态势工作区。

范围：

- 站点点位；
- 站点事件点；
- 区域事件边界或范围提示；
- 图层显隐；
- 选中事件；
- 右侧详情同步；
- 时间范围显示。

不做：

- 不重新实现风险诊断；
- 不重新实现区域融合；
- 不生成新分析结果；
- 不改变 Result Store。

验收：

- 图层开关能影响 QML 展示；
- 选中区域事件后右侧同步详情；
- 可进入旧 Widgets 的证据表、曲线、证据包入口；
- 空数据、无结果、运行中、失败状态都有可读提示。

## 阶段 A4：QML Copilot 抽屉与事件研判面板

目标：把当前 QML Copilot 原型从弹窗演进为工作区右侧抽屉或内嵌面板。

范围：

- 只读权限提示；
- 快捷问题；
- 逐段回答；
- L1 只读建议动作；
- Evidence Package 上下文；
- 当前选中事件上下文。

不做：

- Copilot 不参与事件判定；
- 不允许云端模型新增 action；
- 不执行 L2/L3 写操作；
- 不修改风险等级和证据。

验收：

- QML Copilot 可基于当前事件回答；
- 建议动作仍由 CopilotActionExecutor 校验；
- 旧 CopilotQADialog 保留。

## 阶段 A5：低频页面迁移与统一组件库

目标：迁移数据中心、报告入口、设置等低频页面，同时沉淀统一 QML 组件。

范围：

- QML Design Tokens；
- 按钮、卡片、列表、面板、抽屉、弹窗；
- 数据中心视觉重构；
- 报告预览壳；
- 设置页视觉重构。

不做：

- 不重写下载器；
- 不重写报告服务；
- 不改配置结构和数据库结构。

验收：

- 新旧入口行为一致；
- 常用组件不再散落复制；
- 打包后 QML 文件完整。

## 阶段 A6：收口、打包和回归

目标：在 QML 页面稳定后，决定哪些 Widgets 页面冻结、隐藏或保留 fallback。

范围：

- PyInstaller spec；
- QML 资源路径；
- fallback 策略；
- 启动异常回退；
- 1366x768、1480x900、1920x1080 布局检查；
- 关键流程回归。

验收：

- 启动稳定；
- 无 QML 加载错误；
- 任务中心、工作区、Copilot、报告入口可用；
- 旧 Widgets fallback 仍可进入；
- 没有算法、风险规则、数据库结构变更。

## 当前建议执行顺序

1. 完成 A1 任务中心基线清理。
2. 新增 A2 QML 工作区，不替换旧工作区。
3. 让任务中心支持“打开 QML 工作区 / 打开旧工作区”两条链路。
4. 接入 A2 真实站点、事件和概览数据。
5. 把 Copilot 从弹窗迁入右侧抽屉。
6. 再评估是否隐藏旧 Widgets 工作区。

## 每阶段完成后必须回答

- 是否改动了算法、风险规则、数据库或任务执行逻辑；
- 是否保留 fallback；
- QML 是否只通过 ViewModel / CommandBus 取数；
- 空数据、运行中、失败状态是否可展示；
- 1366x768 是否可用；
- 是否建议进入下一阶段。
