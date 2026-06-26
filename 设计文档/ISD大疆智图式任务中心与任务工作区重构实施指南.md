# ISD“大疆智图式任务中心 + 任务工作区”重构实施指南

> 项目：GNSS 电离层扰动监测、区域事件融合与证据研判平台  
> 文档定位：面向现有 PySide6 程序的可落地重构说明  
> 核心目标：不重写现有算法与数据库，在保留数据下载、导入、预处理、指标计算、风险诊断、区域融合和报告能力的基础上，将软件重构为简洁、高效、地图驱动的专业任务型应用。

---

## 1. 结论先行

ISD 完全可以采用类似大疆智图的交互范式，但应借鉴的是：

> **任务中心 + 专业任务工作区 + 地图主画布 + 上下文属性面板**

而不是照搬三维重建功能或界面皮肤。

最终软件只保留两个顶层场景：

```text
任务中心
  ↓ 点击任务
任务工作区
```

任务中心负责：

- 新建任务；
- 查找任务；
- 查看任务状态；
- 预览任务成果；
- 打开任务。

任务工作区负责：

- 准备数据；
- 配置分析；
- 运行任务；
- 展示地图结果；
- 查看扰动事件；
- 检查指标证据；
- 生成报告。

现有的“运行态势、数据与任务、事件研判、报告中心”不再作为四个割裂的一级页面，而是被重新组织进同一个任务工作区。

---

# 2. 为什么这一结构比当前结构更合适

当前软件已经具备较完整的处理闭环：

```text
数据准备
  ↓
指标计算
  ↓
站点级风险诊断
  ↓
区域事件融合
  ↓
运行态势展示
  ↓
事件证据研判
  ↓
报告输出
```

真正的问题不是缺少功能，而是这些能力仍然分别位于不同页面，用户需要自行理解：

- 项目；
- 数据文件；
- 任务；
- 子任务；
- 预处理；
- 计算结果；
- 站点事件；
- 区域事件；
- 报告结果。

采用任务中心模式后，用户只需要理解一个主要对象：

> **一个任务，就是一组数据、一次或多次分析运行、对应的扰动结果和最终成果。**

内部仍然保留现有的 `Project、Dataset、Task、Result、RiskEvent、RegionalRiskEvent、Report`，但界面统一以“任务”作为用户心智入口。

---

# 3. 重构目标与非目标

## 3.1 本次重构要实现的目标

1. 软件启动后首先进入任务中心；
2. 创建或打开任务后进入地图驱动的任务工作区；
3. 当前任务的所有数据、运行、结果、事件和报告都在同一上下文内；
4. 中央始终保留地图主画布；
5. 左侧负责对象和图层管理；
6. 右侧根据当前状态显示分析配置、运行进度、事件结论或指标信息；
7. 底部按需显示时间轴、指标曲线或运行日志；
8. 任务完成后，地图自动呈现站点和区域扰动结果；
9. 点击事件后，地图、时间轴、曲线和右侧结论同步联动；
10. 原始日志、结果 ID、任务 ID 和规则细节默认隐藏。

## 3.2 本次重构不应做的事情

- 不重写 ROTI、AATR、IAATR、S4C、DIXSG 等算法；
- 不推翻当前 SQLite 数据库；
- 不删除现有项目、任务、结果、风险事件模型；
- 不为追求视觉效果开发复杂三维地球；
- 不把原有五个页面简单塞入右侧栏；
- 不让 UI 页面直接调用数据库或算法模块；
- 不依赖现场网络加载在线底图；
- 不在主界面默认展示全部高级参数和日志；
- 不同时维护两套长期并行的新旧主流程。

---

# 4. 最终产品结构

## 4.1 顶层结构

```text
MainWindow
└── QStackedWidget
    ├── TaskCenterPage
    └── TaskWorkspacePage
```

软件启动流程：

```text
启动软件
  ↓
加载任务摘要
  ↓
进入 TaskCenterPage
  ↓
用户新建或打开任务
  ↓
设置全局 WorkspaceContext
  ↓
进入 TaskWorkspacePage
```

## 4.2 用户完整路径

```text
创建任务
  ↓
进入任务工作区
  ↓
添加本地数据或在线下载数据
  ↓
自动扫描和质量检查
  ↓
右侧选择分析方案
  ↓
启动计算
  ↓
查看实时进度
  ↓
完成后地图自动显示扰动结果
  ↓
点击区域事件
  ↓
查看空间范围、时间过程和指标证据
  ↓
生成一页摘要或完整报告
```

---

# 5. 用户可见的“任务”应该是什么

界面中的“任务”是一个聚合概念：

```text
WorkspaceTask
├── 基本信息
├── 数据集
├── 分析方案
├── 历次运行
├── 指标结果
├── 站点风险事件
├── 区域风险事件
└── 报告成果
```

内部模型仍然可以保持：

```text
Project
└── Dataset / ProjectFiles
    └── AnalysisRun（当前 tasks 表）
        ├── SubTasks
        ├── Results
        ├── RiskEvents
        ├── RegionalRiskEvents
        └── Reports
```

## 5.1 不要为了新界面重命名全部数据库实体

推荐做法：

- 数据库继续使用现有 `projects`、`tasks`、`results` 等表；
- 应用层增加一个 `WorkspaceTaskQueryService`；
- 该服务将项目、当前任务、数据摘要和事件摘要聚合成 UI DTO；
- UI 中统一显示“任务”，内部仍保留原模型。

## 5.2 任务摘要 DTO

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

@dataclass(frozen=True)
class TaskSummaryDTO:
    workspace_task_id: str
    project_id: str
    display_name: str
    active_run_id: Optional[str]

    status: str
    station_count: int
    file_count: int
    start_time: Optional[datetime]
    end_time: Optional[datetime]

    highest_risk: str
    station_event_count: int
    regional_event_count: int
    confidence: Optional[float]

    updated_at: datetime
    thumbnail_path: Optional[str]
```

`workspace_task_id` 可以直接等于 `project_id`。不必增加一张新的任务聚合表。

---

# 6. 任务中心详细设计

## 6.1 页面结构

建议采用左右布局：

```text
┌───────────────────────────────────────────────────────────────┐
│ ISD                                      搜索  设置  关于     │
├────────────────────┬──────────────────────────────────────────┤
│ 任务筛选           │                                          │
│ 全部               │                                          │
│ 运行中             │             当前任务预览                 │
│ 已完成             │                                          │
│ 异常               │       地图缩略图 / 站点分布预览          │
│                    │                                          │
│ 搜索框             │                                          │
│                    │                                          │
│ 任务列表           │       任务摘要、最高风险、事件数量       │
│ Canada North       │                                          │
│ 中国区域分析       │                     [打开任务]           │
│ 安静日对照         │                                          │
│                    │                                          │
│ [+ 新建任务]       │                                          │
└────────────────────┴──────────────────────────────────────────┘
```

## 6.2 TaskCenterPage 组件树

```text
TaskCenterPage
├── TaskCenterTopBar
│   ├── Brand
│   ├── GlobalSearchButton
│   ├── SettingsButton
│   └── AboutButton
└── QSplitter
    ├── TaskSidebar
    │   ├── StatusFilter
    │   ├── SearchEdit
    │   ├── TaskListView
    │   └── CreateTaskButton
    └── TaskPreviewPanel
        ├── TaskPreviewMap
        ├── TaskTitleAndStatus
        ├── SummaryMetrics
        ├── LastRunSummary
        └── OpenTaskButton
```

建议左栏宽度固定在 320—380 px，中心预览自动占据剩余空间。

## 6.3 任务列表项只显示必要信息

每个任务项建议显示：

```text
Canada North
已完成 · 2024-05-11
8 个站点 · 18 个区域事件
最高风险：严重
```

不要默认显示：

- 数据库 ID；
- task ID；
- 子任务数；
- 结果 ID；
- 原始路径；
- 规则版本。

## 6.4 任务状态

统一状态枚举：

```python
class WorkspaceTaskStatus(str, Enum):
    EMPTY = "EMPTY"           # 已创建但没有数据
    READY = "READY"           # 数据可分析
    VALIDATING = "VALIDATING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
```

主界面中文显示：

| 内部状态 | 用户显示 |
|---|---|
| EMPTY | 待添加数据 |
| READY | 可开始分析 |
| VALIDATING | 正在检查 |
| RUNNING | 正在分析 |
| COMPLETED | 已完成 |
| FAILED | 分析失败 |
| CANCELLED | 已取消 |

## 6.5 新建任务行为

点击“新建任务”时，不要打开复杂的大型向导，只创建任务壳：

```text
任务名称
数据来源
● 稍后添加
○ 本地数据
○ 在线下载

[取消] [创建并打开]
```

创建完成后直接进入任务工作区，由右侧设置面板继续完成数据准备和分析配置。

这样更接近专业任务型软件，而不是先填完所有参数才能进入主界面。

## 6.6 任务中心 ViewModel

```python
class TaskCenterViewModel(QObject):
    tasks_changed = Signal(list)
    selected_task_changed = Signal(object)
    loading_changed = Signal(bool)
    error_occurred = Signal(str)
    open_task_requested = Signal(str)

    def __init__(self, query_service, create_task_use_case):
        super().__init__()
        self._query_service = query_service
        self._create_task_use_case = create_task_use_case
        self._tasks = []
        self._selected_id = None

    @Slot()
    def refresh(self) -> None:
        ...

    @Slot(str)
    def select_task(self, workspace_task_id: str) -> None:
        ...

    @Slot(str)
    def open_task(self, workspace_task_id: str) -> None:
        self.open_task_requested.emit(workspace_task_id)
```

任务中心不得直接查询 SQLite。

---

# 7. 任务工作区总体布局

## 7.1 推荐布局

```text
┌────────────────────────────────────────────────────────────────────┐
│ ← 任务中心  Canada North  已完成    重新分析  生成报告  更多      │
├───────────────┬───────────────────────────────────┬────────────────┤
│ 图层/事件/数据│                                   │ 上下文面板     │
│               │                                   │                │
│ 测站          │                                   │ 当前结论       │
│ 区域事件      │           地图主画布              │ 扰动等级       │
│ 站点事件      │                                   │ 可信度         │
│ ROTI 图层     │                                   │ 观测支持度     │
│ DIXSG 图层    │                                   │                │
│ IPP 图层      │                                   │ 关键证据       │
│               │                                   │                │
├───────────────┴───────────────────────────────────┴────────────────┤
│ 时间轴 / 指标曲线 / 运行信息 / 技术日志                           │
└────────────────────────────────────────────────────────────────────┘
```

## 7.2 PySide6 布局结构

```text
TaskWorkspacePage
├── WorkspaceTopBar
└── QSplitter(Qt.Horizontal)
    ├── WorkspaceLeftPanel
    ├── QSplitter(Qt.Vertical)
    │   ├── MapWorkspace
    │   └── BottomDockPanel
    └── WorkspaceRightPanel
```

推荐初始尺寸：

- 左栏：260 px；
- 右栏：360 px；
- 底部面板：220 px；
- 中央地图占据主要空间；
- 左右栏均支持折叠；
- 底部面板默认按需打开。

## 7.3 TaskWorkspacePage 代码骨架

```python
class TaskWorkspacePage(QWidget):
    def __init__(
        self,
        view_model: "TaskWorkspaceViewModel",
        map_view: "IMapView",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self._vm = view_model
        self._top_bar = WorkspaceTopBar()
        self._left_panel = WorkspaceLeftPanel()
        self._map_view = map_view
        self._bottom_panel = BottomDockPanel()
        self._right_panel = WorkspaceRightPanel()

        center_splitter = QSplitter(Qt.Vertical)
        center_splitter.addWidget(self._map_view)
        center_splitter.addWidget(self._bottom_panel)
        center_splitter.setStretchFactor(0, 1)
        center_splitter.setStretchFactor(1, 0)

        main_splitter = QSplitter(Qt.Horizontal)
        main_splitter.addWidget(self._left_panel)
        main_splitter.addWidget(center_splitter)
        main_splitter.addWidget(self._right_panel)
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setStretchFactor(2, 0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._top_bar)
        layout.addWidget(main_splitter, 1)
```

## 7.4 工作区不要再保留左侧全局导航

进入任务工作区后：

- 左上角只保留“返回任务中心”；
- 左侧栏属于当前任务，不再是全局功能导航；
- 设置放在右上角；
- 报告作为当前任务的顶部操作；
- 不再显示“运行态势、数据与任务、事件研判、报告中心”四项主导航。

---

# 8. 顶部命令栏

顶部命令栏只显示当前任务级操作：

```text
← 任务中心
Canada North
已完成
数据时段：2024-05-11
[重新分析] [生成报告] [更多]
```

## 8.1 顶部操作规则

### EMPTY / READY 状态

```text
[添加数据] [开始分析]
```

### RUNNING 状态

```text
正在分析 68% [停止]
```

### COMPLETED 状态

```text
[重新分析] [生成报告] [更多]
```

### FAILED 状态

```text
分析失败 [查看问题] [重新运行]
```

## 8.2 “更多”菜单

可包含：

- 重命名任务；
- 打开任务目录；
- 导出数据；
- 查看技术信息；
- 删除任务。

删除不应直接显示为醒目的红色主按钮。

---

# 9. 左侧栏：图层、事件、数据

左侧栏不是另一个页面导航，而是当前任务对象管理器。

建议使用三个标签：

```text
图层 | 事件 | 数据
```

## 9.1 图层标签

图层树建议包含：

```text
基础图层
├── 行政边界
├── 经纬网
└── 站点名称

观测图层
├── 测站分布
├── IPP 穿刺点
└── 观测支持度

扰动结果
├── 测站风险
├── 区域扰动事件
├── ROTI 空间分布
├── DIXSG 空间分布
└── 当前事件成员连线
```

每个图层具有：

- 可见性；
- 图例；
- 透明度；
- 时间过滤条件；
- 数据是否可用；
- 加载状态。

## 9.2 图层模型

不要使用大量普通 `QCheckBox` 堆叠，建议基于 `QAbstractItemModel`：

```python
@dataclass
class LayerItem:
    layer_id: str
    name: str
    group: str
    visible: bool
    available: bool
    loading: bool = False
    legend: str | None = None
```

```python
class LayerTreeModel(QAbstractItemModel):
    visibility_changed = Signal(str, bool)
    layer_selected = Signal(str)
```

## 9.3 事件标签

建议结构：

```text
区域事件（3）
├── 区域事件 01 · 严重 · 21:20—22:05
├── 区域事件 02 · 高 · 18:40—19:10
└── 区域事件 03 · 中 · 15:20—15:45

站点关注事件（65）
├── NOVM · 中 · 23:08
├── BADG · 中 · 22:57
└── ZECK · 中 · 20:30
```

事件列表支持：

- 按时间排序；
- 按风险等级筛选；
- 只看当前时间范围；
- 搜索站点；
- 单击选中；
- 双击聚焦地图；
- 右键或更多按钮导出摘要。

## 9.4 数据标签

只显示摘要，不默认展示原始文件清单：

```text
数据概况
8 个站点
32 个 OBS 文件
时间范围：2024-05-11
采样率：30 s
完整率：96%

可用指标
ROTI        可计算
AATR        可计算
IAATR       可计算
S4C         代理指标
SIGMA_PHI   数据不足

[管理数据] [查看质量]
```

点击“管理数据”后打开数据抽屉或对话框，不跳离工作区。

---

# 10. 中央地图主画布

## 10.1 地图的职责

中央地图是任务工作区的稳定核心，应展示：

- 测站位置；
- 测站风险；
- 区域事件中心；
- 区域事件支持范围；
- 成员测站；
- 事件中心与成员站连线；
- ROTI 或 DIXSG 空间结果；
- IPP 轨迹；
- 观测支持度；
- 当前时间窗内的空间变化。

## 10.2 地图图层顺序

建议从下到上：

```text
底图
行政区边界
经纬网
观测支持度
指标栅格 / 热力层
IPP 轨迹
区域事件包络
区域事件成员连线
测站点
选中高亮
标签与图例
```

## 10.3 地图不是结果页面，而是所有对象的共同画布

无论用户正在：

- 配置任务；
- 检查数据；
- 运行计算；
- 查看结果；
- 研判事件；

中央都尽量保留地图。

不同状态只是图层和右侧面板变化，而不是切换到完全不同的页面。

---

# 11. 地图技术方案

## 11.1 推荐最终方案

推荐：

```text
QWebEngineView
+
MapLibre GL JS
+
离线 GeoJSON / 离线瓦片
+
QWebChannel
```

适合实现：

- 平滑缩放和平移；
- 多图层管理；
- 点、线、面展示；
- 热力图；
- 浮动提示；
- 风险颜色；
- 站点和事件拾取；
- 地图与 Python 双向通信；
- 时间变化更新。

## 11.2 必须保留渲染器抽象

为避免 MapLibre 打包或 WebEngine 出现问题，先定义统一接口：

```python
from typing import Protocol

class IMapView(Protocol):
    def set_base_style(self, style_id: str) -> None: ...
    def set_layer_data(self, layer_id: str, geojson: dict) -> None: ...
    def set_layer_visible(self, layer_id: str, visible: bool) -> None: ...
    def set_time_cursor(self, timestamp_ms: int) -> None: ...
    def focus_station(self, station_id: str) -> None: ...
    def focus_event(self, event_id: str) -> None: ...
    def clear_selection(self) -> None: ...
```

实现两个版本：

```text
MapLibreMapView      最终专业版本
CanvasFallbackMapView 稳定后备版本
```

这样 UI 和业务逻辑不依赖某一个地图组件。

## 11.3 MapLibre 资源应离线打包

建议目录：

```text
src/isd/presentation/map_web/
├── index.html
├── map.js
├── map.css
├── vendor/
│   ├── maplibre-gl.js
│   └── maplibre-gl.css
├── styles/
│   └── isd-light.json
└── data/
    ├── world_boundary.geojson
    └── china_boundary.geojson
```

不要在比赛现场依赖 CDN。

## 11.4 Python 与地图通信

### Python 侧

```python
class MapBridge(QObject):
    station_clicked = Signal(str)
    event_clicked = Signal(str)
    map_ready = Signal()
    camera_changed = Signal(dict)

    @Slot(str)
    def on_station_clicked(self, station_id: str) -> None:
        self.station_clicked.emit(station_id)

    @Slot(str)
    def on_event_clicked(self, event_id: str) -> None:
        self.event_clicked.emit(event_id)

    @Slot()
    def on_map_ready(self) -> None:
        self.map_ready.emit()
```

### JavaScript 侧消息

```javascript
map.on("click", "stations", (e) => {
  const stationId = e.features[0].properties.station_id;
  bridge.on_station_clicked(stationId);
});

map.on("click", "regional-events", (e) => {
  const eventId = e.features[0].properties.event_id;
  bridge.on_event_clicked(eventId);
});
```

## 11.5 GeoJSON 数据契约

### 站点

```json
{
  "type": "Feature",
  "geometry": {
    "type": "Point",
    "coordinates": [-123.1, 49.2]
  },
  "properties": {
    "station_id": "NOVM",
    "code": "NOVM",
    "risk_level": "MEDIUM",
    "confidence": 0.75,
    "selected": false,
    "has_data": true
  }
}
```

### 区域事件

```json
{
  "type": "Feature",
  "geometry": {
    "type": "Polygon",
    "coordinates": []
  },
  "properties": {
    "event_id": "regional_001",
    "risk_level": "HIGH",
    "confidence": 0.86,
    "station_count": 5,
    "start_time": "2024-05-11T18:40:00Z",
    "end_time": "2024-05-11T19:15:00Z"
  }
}
```

## 11.6 地图数据不要一次加载全部原始序列

应先在 Python 层完成：

- 时间分箱；
- 空间聚合；
- 曲线降采样；
- 当前时间窗过滤；
- 事件范围生成；
- GeoJSON 转换。

地图只接收当前需要展示的图形数据。

---

# 12. 右侧上下文面板

右栏不应该永远只显示指标参数，而应随任务状态和当前选择变化。

## 12.1 面板模式

```python
class InspectorMode(str, Enum):
    TASK_SETUP = "TASK_SETUP"
    DATA_HEALTH = "DATA_HEALTH"
    RUN_PROGRESS = "RUN_PROGRESS"
    RESULT_OVERVIEW = "RESULT_OVERVIEW"
    EVENT_INSPECTOR = "EVENT_INSPECTOR"
    STATION_INSPECTOR = "STATION_INSPECTOR"
    METRIC_INSPECTOR = "METRIC_INSPECTOR"
```

右侧使用 `QStackedWidget`：

```text
WorkspaceRightPanel
└── QStackedWidget
    ├── TaskSetupPanel
    ├── DataHealthPanel
    ├── RunProgressPanel
    ├── ResultOverviewPanel
    ├── EventInspectorPanel
    ├── StationInspectorPanel
    └── MetricInspectorPanel
```

## 12.2 面板切换优先级

```text
当前选中区域事件
  → EventInspectorPanel

当前选中站点
  → StationInspectorPanel

当前选中指标图层
  → MetricInspectorPanel

任务正在运行
  → RunProgressPanel

任务尚未配置完成
  → TaskSetupPanel

任务已完成且无具体选择
  → ResultOverviewPanel
```

## 12.3 TaskSetupPanel

建议内容：

```text
数据来源
8 个站点 · 32 个文件
[添加数据] [查看数据]

分析方案
● 标准扰动分析
○ 快速监测
○ 自定义分析

指标
✓ ROTI
✓ AATR
✓ IAATR
✓ S4C
□ SIGMA_PHI
□ DIXSG

数据条件
ROTI        可计算
AATR        可计算
S4C         代理指标
SIGMA_PHI   缺少高频数据

[高级参数]

[开始分析]
```

高级参数默认折叠。

## 12.4 DataHealthPanel

显示：

- 数据完整率；
- 站点数量；
- 文件数量；
- 时间范围；
- 采样率；
- 缺失文件；
- 不可用指标；
- 警告和阻断问题。

问题分级：

```text
阻断：必须解决后才能计算
警告：可以计算，但影响部分指标
提示：不影响当前方案
```

## 12.5 RunProgressPanel

```text
标准扰动分析
总进度 68%

✓ 数据读取
✓ 质量检查
● 指标计算
○ 站点风险诊断
○ 区域事件融合
○ 成果汇总

当前：
NOVM · GPS · ROTI

发现 2 条警告
[查看问题]

[停止分析]
```

日志放到底部面板，不要铺满右栏。

## 12.6 ResultOverviewPanel

```text
当前结论
发现 3 个区域扰动事件
最高等级：严重

研判可信度
86%

观测支持度
良好 · 6 个站点

GNSS 观测影响
周跳率升高
有效卫星数下降

[查看最严重事件]
[生成报告]
```

## 12.7 EventInspectorPanel

固定回答四个问题：

1. 发生了什么；
2. 有哪些证据；
3. 结论是否可靠；
4. 对 GNSS 观测有什么影响。

示例：

```text
区域性电离层扰动
等级：高
时间：18:40—19:15
支持站点：5
可信度：A
观测支持度：良好

主要证据
• 5 个邻近站点在 10 分钟内同步异常
• ROTI 与 AATR 异常时段高度重合
• 异常持续 35 分钟
• 数据完整率 96%

观测影响
• 事件时段周跳率升高
• 有效卫星数较背景下降

[查看全部证据]
[生成事件摘要]
```

## 12.8 MetricInspectorPanel

当用户选中 ROTI 或 DIXSG 图层时显示：

- 指标名称；
- 单位；
- 当前时间；
- 当前区域最小值、最大值、均值；
- 阈值；
- 色带图例；
- 数据条件；
- 参数摘要；
- “查看时序”按钮。

不要在主界面默认显示所有算法参数。

---

# 13. 底部面板

底部面板按需切换：

```text
时间轴 | 指标曲线 | 运行信息 | 技术日志
```

## 13.1 默认状态

- 任务尚未运行：默认折叠；
- 任务运行中：展开运行信息；
- 任务已完成：展开时间轴；
- 选中事件：展开指标曲线；
- 用户主动查看日志：切换技术日志。

## 13.2 时间轴

时间轴支持：

- 拖动当前时刻；
- 选择时间范围；
- 点击事件标记；
- 播放历史过程；
- 跳转到最严重事件；
- 回到全日范围。

时间轴变化后同步：

```text
TimelineController
  ↓
MapController.set_time_cursor()
  ↓
EventListModel.set_time_filter()
  ↓
InspectorViewModel.refresh_for_time()
```

## 13.3 指标曲线

推荐继续使用 PyQtGraph。

曲线要求：

- 事件时段阴影高亮；
- 阈值线；
- 峰值点；
- 单位和图例；
- 鼠标十字线；
- 时间轴同步；
- 只显示最重要的 2—3 条曲线；
- 大量点使用降采样或 min/max 分桶。

## 13.4 技术日志

技术日志默认隐藏，仅提供：

- 级别筛选；
- 复制；
- 导出；
- 跳转错误；
- 查看完整堆栈。

普通用户提示与技术日志必须分开。

---

# 14. 统一工作区上下文

## 14.1 WorkspaceContext

```python
from dataclasses import dataclass
from typing import Optional

@dataclass
class WorkspaceSelection:
    layer_id: Optional[str] = None
    station_id: Optional[str] = None
    regional_event_id: Optional[str] = None
    station_event_id: Optional[str] = None
    metric: Optional[str] = None

@dataclass
class TimeRange:
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    cursor_ms: Optional[int] = None
```

```python
class WorkspaceContext(QObject):
    task_changed = Signal(str)
    run_changed = Signal(str)
    selection_changed = Signal(object)
    time_range_changed = Signal(object)
    inspector_mode_changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.workspace_task_id: str | None = None
        self.project_id: str | None = None
        self.active_run_id: str | None = None
        self.selection = WorkspaceSelection()
        self.time_range = TimeRange()

    def open_task(
        self,
        workspace_task_id: str,
        project_id: str,
        active_run_id: str | None,
    ) -> None:
        self.workspace_task_id = workspace_task_id
        self.project_id = project_id
        self.active_run_id = active_run_id
        self.selection = WorkspaceSelection()
        self.task_changed.emit(workspace_task_id)

    def select_event(self, event_id: str) -> None:
        self.selection = WorkspaceSelection(regional_event_id=event_id)
        self.selection_changed.emit(self.selection)
```

## 14.2 页面和组件不得维护互相冲突的当前任务

所有组件均从 `WorkspaceContext` 读取：

- 当前任务；
- 当前运行；
- 当前事件；
- 当前站点；
- 当前指标；
- 当前时间范围。

禁止：

- 报告面板自己保存一份项目 ID；
- 地图自己保存另一份事件 ID；
- 左侧事件列表和右侧面板分别查询不同任务；
- 页面之间直接调用对方的刷新方法。

---

# 15. 路由与页面切换

## 15.1 Router

```python
class AppRoute(str, Enum):
    TASK_CENTER = "TASK_CENTER"
    TASK_WORKSPACE = "TASK_WORKSPACE"
```

```python
class AppRouter(QObject):
    route_changed = Signal(str)

    def __init__(self, stack: QStackedWidget, context: WorkspaceContext):
        super().__init__()
        self._stack = stack
        self._context = context

    def show_task_center(self) -> None:
        self._stack.setCurrentWidget(self._task_center_page)
        self.route_changed.emit(AppRoute.TASK_CENTER.value)

    def open_workspace(self, task_summary: TaskSummaryDTO) -> None:
        self._context.open_task(
            workspace_task_id=task_summary.workspace_task_id,
            project_id=task_summary.project_id,
            active_run_id=task_summary.active_run_id,
        )
        self._stack.setCurrentWidget(self._workspace_page)
        self.route_changed.emit(AppRoute.TASK_WORKSPACE.value)
```

## 15.2 不再使用页面之间的直接跳转

例如不要：

```python
situation_page.open_event_page(event_id)
```

而应：

```python
workspace_context.select_event(event_id)
```

对应组件监听 `selection_changed` 后各自更新。

---

# 16. ViewModel 结构

建议每个主要区域拥有自己的 ViewModel：

```text
TaskCenterViewModel
TaskWorkspaceViewModel
LayerPanelViewModel
EventPanelViewModel
DataPanelViewModel
MapViewModel / MapController
TimelineViewModel
InspectorViewModel
RunProgressViewModel
ReportViewModel
```

## 16.1 TaskWorkspaceViewModel

```python
class TaskWorkspaceViewModel(QObject):
    snapshot_changed = Signal(object)
    layers_changed = Signal(list)
    events_changed = Signal(list)
    map_payload_changed = Signal(str, dict)
    inspector_changed = Signal(object)
    task_status_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(
        self,
        context: WorkspaceContext,
        workspace_query,
        event_query,
        layer_service,
        run_use_case,
    ) -> None:
        super().__init__()
        self._context = context
        self._workspace_query = workspace_query
        self._event_query = event_query
        self._layer_service = layer_service
        self._run_use_case = run_use_case

        context.task_changed.connect(self.load_workspace)
        context.selection_changed.connect(self.refresh_selection)
        context.time_range_changed.connect(self.refresh_time_range)

    @Slot(str)
    def load_workspace(self, workspace_task_id: str) -> None:
        ...

    @Slot(object)
    def refresh_selection(self, selection: WorkspaceSelection) -> None:
        ...

    @Slot()
    def start_analysis(self) -> None:
        ...
```

## 16.2 ViewModel 只返回界面需要的 DTO

不要让界面直接接触 ORM、数据库行或算法对象。

---

# 17. 应用层用例

建议保留现有服务，同时增加清晰的用例入口。

```text
CreateWorkspaceTaskUseCase
RenameWorkspaceTaskUseCase
DeleteWorkspaceTaskUseCase

AttachLocalDataUseCase
SearchRemoteDataUseCase
DownloadAndAttachDataUseCase
ValidateDatasetUseCase

CreateAnalysisPlanUseCase
StartAnalysisUseCase
CancelAnalysisUseCase
RetryAnalysisUseCase

GetTaskCenterSummariesQuery
GetWorkspaceSnapshotQuery
GetMapLayerDataQuery
GetRegionalEventDetailQuery
GetStationEventDetailQuery
GetMetricSeriesQuery

GenerateTaskReportUseCase
GenerateEventSummaryUseCase
```

## 17.1 工作区快照

```python
@dataclass(frozen=True)
class WorkspaceSnapshotDTO:
    task: TaskSummaryDTO
    data_summary: "DataSummaryDTO"
    active_run: "RunSummaryDTO | None"
    result_summary: "ResultSummaryDTO | None"
    available_layers: list["LayerDTO"]
    regional_events: list["EventSummaryDTO"]
    station_events: list["EventSummaryDTO"]
```

进入工作区时先加载快照，避免每个面板分别查询一次数据库。

---

# 18. 任务运行与后台进程

## 18.1 UI 与计算隔离

推荐结构：

```text
PySide6 主进程
├── 页面和交互
├── WorkspaceContext
├── ViewModel
└── JobRunner 客户端
        ↓
独立计算进程
├── 数据读取
├── 指标计算
├── 结果保存
├── 风险诊断
└── 区域事件融合
```

## 18.2 JobRunner 接口

```python
from typing import Protocol, Callable

class JobRunner(Protocol):
    def start(
        self,
        run_id: str,
        config_path: str,
        on_message: Callable[[dict], None],
    ) -> None: ...

    def cancel(self, run_id: str) -> None: ...

    def is_running(self, run_id: str) -> bool: ...
```

现有线程实现可以先包装为 `ThreadJobRunner`，以后再替换为 `ProcessJobRunner`。

## 18.3 标准任务消息

```json
{"type": "run_started", "run_id": "run_001"}

{"type": "stage_started", "stage": "metric_compute"}

{
  "type": "progress",
  "stage": "metric_compute",
  "percent": 64,
  "station": "NOVM",
  "metric": "ROTI"
}

{
  "type": "warning",
  "code": "LOW_COMPLETENESS",
  "message": "2 个站点数据完整率低于 80%"
}

{
  "type": "layer_ready",
  "layer_id": "station-risk"
}

{
  "type": "run_completed",
  "regional_event_count": 3,
  "station_event_count": 65
}

{
  "type": "run_failed",
  "message": "缺少可用观测文件"
}
```

## 18.4 任务完成后的自动闭环

```text
计算结果保存
  ↓
自动站点风险诊断
  ↓
自动区域事件融合
  ↓
保存事件和证据
  ↓
发布 layer_ready / run_completed
  ↓
WorkspaceViewModel 刷新快照
  ↓
地图显示风险结果
  ↓
右侧切换 ResultOverviewPanel
```

---

# 19. 分析方案与指标配置

## 19.1 分析方案模型

```python
@dataclass
class AnalysisPlan:
    name: str
    systems: list[str]
    metrics: list[str]
    station_ids: list[str]
    start_date: str
    end_date: str
    parameters: dict
    regional_fusion_enabled: bool = True
```

## 19.2 推荐三种方案

### 快速监测

- ROTI；
- AATR；
- IAATR；
- 数据质量；
- 站点风险诊断；
- 区域事件融合。

### 标准扰动分析（默认推荐）

- ROTI；
- AATR；
- IAATR；
- S4C；
- DIXSG；
- 数据质量；
- 风险诊断；
- 区域融合；
- 观测影响摘要。

### 自定义分析

允许修改：

- 指标；
- GNSS 系统；
- 高度角；
- 时间窗口；
- 阈值；
- 区域融合参数；
- 输出粒度。

## 19.3 数据条件感知

每个指标应返回：

```python
@dataclass(frozen=True)
class MetricAvailabilityDTO:
    metric: str
    available: bool
    mode: str
    reason: str | None
```

例如：

```text
ROTI       可计算
AATR       可计算
S4C        可计算，但属于 SNR 波动代理指标
SIGMA_PHI  缺少高频数据或精密改正数据
DIXSG      可计算，需要至少两个有效站点
```

---

# 20. 事件研判如何嵌入工作区

事件研判不再是独立一级页面，而是工作区的一种选择状态。

## 20.1 点击区域事件后的联动

```text
用户点击左侧区域事件
  ↓
WorkspaceContext.select_event(event_id)
  ↓
地图聚焦事件范围
  ↓
地图高亮成员站点
  ↓
时间轴定位事件时段
  ↓
底部打开证据曲线
  ↓
右侧显示 EventInspectorPanel
```

## 20.2 事件详情查询 DTO

```python
@dataclass(frozen=True)
class RegionalEventDetailDTO:
    event_id: str
    risk_level: str
    risk_score: float
    confidence: float
    support_quality: str

    start_time: str
    end_time: str
    center_lon: float
    center_lat: float

    station_ids: list[str]
    dominant_metrics: list[str]
    evidence: list["EvidenceDTO"]

    observation_impact: list[str]
    quality_notes: list[str]
    rule_version: str
```

## 20.3 证据默认只显示最重要的三项

优先顺序可以是：

1. 多站空间一致性；
2. TEC 扰动证据；
3. 信号起伏证据；
4. GNSS 观测质量变化；
5. 数据质量支持。

完整阈值、权重和结果来源放入“全部证据”抽屉。

---

# 21. 报告功能如何迁移

报告不再作为长期占用主导航的独立中心。

## 21.1 入口

任务工作区顶部：

```text
[生成报告]
```

区域事件右侧面板：

```text
[生成事件摘要]
```

## 21.2 报告对话框

```text
报告对象
● 当前任务
○ 当前区域事件

报告类型
● 完整分析报告
○ 一页研判摘要
○ 数据质量报告

输出格式
✓ HTML
✓ PDF

[生成并预览]
```

## 21.3 自动选择结果

用户不再手动选择几十条 `Result`。

报告服务根据：

- 当前任务；
- 当前运行；
- 当前事件；

自动查询需要的结果、事件和证据。

---

# 22. 统一设计系统

建议采用：

> **深色工具框架 + 浅色地图画布 + 克制的专业状态色**

## 22.1 推荐颜色

```text
顶部与侧栏背景      #101317
侧栏二级背景        #171B21
浅色地图背景        #E7E9EC
深色面板背景        #1C222B
普通边框            #303844

主文字（深色区）    #F4F6F8
次文字（深色区）    #AAB4C0
主文字（浅色区）    #1B2530

主操作色            #2F80ED
成功                #2BB673
关注                #E9C46A
中风险              #F4A261
高风险              #E76F51
严重                #D64545
```

## 22.2 使用规则

- 蓝色只用于主要操作和选中状态；
- 绿色只用于成功；
- 黄、橙、红只用于风险；
- 不使用整行高饱和渐变按钮；
- 不使用条纹进度条；
- 不使用发光边框；
- 不在卡片内继续嵌套多层卡片；
- 同一页面最多一个主要按钮；
- 所有风险颜色同时配文字或图标。

## 22.3 字体和间距

```text
应用主标题      18—20 px
任务标题        16—18 px
面板标题        14—16 px
正文            13—14 px
辅助文字        12 px
关键数字        24—30 px

基础间距        4 / 8 / 12 / 16 / 24 / 32
```

## 22.4 统一组件

建议封装：

```text
PrimaryButton
SecondaryButton
IconButton
StatusBadge
RiskBadge
TaskListItem
SectionHeader
EmptyState
ErrorState
LoadingState
StatItem
LayerTree
EventListItem
InspectorSection
ProgressStageList
MetricLegend
Toast
ConfirmDialog
BottomDrawer
```

## 22.5 QSS 不应分散在每个页面

目录：

```text
presentation/design_system/
├── tokens.py
├── theme.qss
├── widgets.qss
├── icons.py
└── style_helpers.py
```

通过动态属性实现变体：

```python
button.setProperty("variant", "primary")
badge.setProperty("status", "running")
risk_badge.setProperty("risk", "high")
```

---

# 23. 推荐目录结构

```text
src/isd/
├── presentation/
│   ├── shell/
│   │   ├── main_window.py
│   │   ├── router.py
│   │   └── workspace_context.py
│   │
│   ├── task_center/
│   │   ├── page.py
│   │   ├── view_model.py
│   │   ├── task_list_model.py
│   │   ├── task_sidebar.py
│   │   └── task_preview.py
│   │
│   ├── workspace/
│   │   ├── page.py
│   │   ├── view_model.py
│   │   ├── top_bar.py
│   │   ├── left_panel/
│   │   │   ├── panel.py
│   │   │   ├── layer_tree_model.py
│   │   │   ├── event_list_model.py
│   │   │   └── data_summary.py
│   │   ├── right_panel/
│   │   │   ├── panel.py
│   │   │   ├── task_setup.py
│   │   │   ├── data_health.py
│   │   │   ├── run_progress.py
│   │   │   ├── result_overview.py
│   │   │   ├── event_inspector.py
│   │   │   ├── station_inspector.py
│   │   │   └── metric_inspector.py
│   │   ├── bottom_panel/
│   │   │   ├── panel.py
│   │   │   ├── timeline.py
│   │   │   ├── metric_chart.py
│   │   │   ├── run_messages.py
│   │   │   └── technical_log.py
│   │   └── map/
│   │       ├── interface.py
│   │       ├── maplibre_view.py
│   │       ├── fallback_view.py
│   │       ├── bridge.py
│   │       ├── controller.py
│   │       └── geojson_builder.py
│   │
│   ├── dialogs/
│   │   ├── create_task.py
│   │   ├── manage_data.py
│   │   ├── advanced_analysis.py
│   │   └── generate_report.py
│   │
│   ├── components/
│   └── design_system/
│
├── application/
│   ├── use_cases/
│   ├── queries/
│   ├── dto/
│   └── ports/
│
├── domain/
│   ├── project.py
│   ├── dataset.py
│   ├── analysis_run.py
│   ├── disturbance_event.py
│   ├── evidence.py
│   └── report.py
│
├── algorithms/
│   ├── metrics/
│   ├── pipeline/
│   ├── diagnosis/
│   └── regional_fusion/
│
└── infrastructure/
    ├── sqlite/
    ├── files/
    ├── downloader/
    ├── jobs/
    └── reporting/
```

---

# 24. 现有页面向新结构的迁移关系

| 当前功能 | 新结构中的位置 |
|---|---|
| 运行态势 | 任务工作区地图 + ResultOverviewPanel |
| 数据与任务 | 任务中心 + TaskSetupPanel + 数据标签 |
| 快速启动 | TaskSetupPanel |
| 数据下载 | 添加数据对话框中的“在线下载” |
| 项目与数据 | 左侧“数据”标签 + 管理数据对话框 |
| 预处理检查 | DataHealthPanel |
| 项目运行 | RunProgressPanel + 底部运行信息 |
| 事件研判 | 左侧事件标签 + EventInspectorPanel + 证据曲线 |
| 报告中心 | 顶部生成报告 + 报告对话框 |
| 可视化页面 | 地图图层 + 底部指标曲线 |
| 设置页面 | 右上角设置按钮 |
| 原始日志 | 底部技术日志 |

---

# 25. 可复用内容与需要重写的内容

## 25.1 可以直接复用

- RINEX 文件扫描和读取；
- `.gz`、`.Z`、Hatanaka 支持；
- 数据下载服务；
- 项目和文件 Repository；
- 预处理检查服务；
- 任务创建与运行服务；
- 指标算法；
- 站点风险诊断；
- 区域事件融合；
- 风险事件和证据链表；
- 报告渲染服务；
- 现有任务进度和日志数据。

## 25.2 需要增加适配层

- WorkspaceTask 聚合查询；
- WorkspaceSnapshot 查询；
- 地图图层数据构建；
- 当前任务上下文；
- 右侧面板状态机；
- 时间轴控制器；
- 报告自动选取结果；
- 现有任务消息到标准消息协议的适配器。

## 25.3 需要重写或替换

- 当前 MainWindow 导航壳；
- “数据与任务”的五页签布局；
- 独立的运行态势页面；
- 独立的事件研判页面框架；
- 旧报告中心的结果选择逻辑；
- 各页面分散 QSS；
- 页面间直接跳转和重复项目选择逻辑。

---

# 26. 推荐实施顺序

本节是依赖关系顺序，不是时间表。

## 第一步：冻结业务对象和页面结构

先确定：

```text
TaskCenterPage
TaskWorkspacePage
WorkspaceContext
```

不要在结构未确定前继续精修旧页面。

验收：

- 软件启动只进入任务中心；
- 能打开一个任务并进入空工作区；
- 能返回任务中心；
- 不涉及算法改动。

## 第二步：建立统一设计系统和基础组件

完成：

- 颜色、字体、间距令牌；
- 按钮、状态标签、空状态；
- 面板标题；
- 任务列表项；
- QSS 集中加载。

验收：

- 任务中心和空工作区视觉一致；
- 不再为新页面编写大量局部 QSS。

## 第三步：建立 WorkspaceContext 和 ViewModel

完成：

- 当前任务；
- 当前运行；
- 当前选择；
- 当前时间范围；
- 右侧模式。

验收：

- 左侧选择事件后，右侧和底部能收到统一状态；
- 页面之间不直接调用。

## 第四步：实现任务中心

完成：

- 任务摘要聚合查询；
- 状态筛选；
- 搜索；
- 新建任务；
- 任务预览；
- 打开任务。

验收：

- 现有项目可作为任务显示；
- 不修改旧数据库也能展示状态和事件摘要。

## 第五步：搭建工作区壳

完成：

- 顶部命令栏；
- 左侧三标签；
- 中央地图占位；
- 右侧 StackedWidget；
- 底部抽屉；
- Splitter 尺寸记忆。

验收：

- 左右栏可折叠；
- 页面缩放时地图优先占据空间；
- 任务上下文切换正常。

## 第六步：迁移数据准备

完成：

- 本地导入；
- 在线下载；
- 数据扫描；
- 数据摘要；
- 数据质量；
- 指标可用性。

验收：

- 用户不离开工作区即可完成数据准备；
- 无数据、缺文件、可分析三种状态清楚。

## 第七步：迁移分析配置和任务运行

完成：

- 分析方案；
- 高级参数；
- 预检；
- 开始、停止、失败重试；
- 任务进度；
- 用户提示；
- 技术日志。

验收：

- 任务运行时界面不阻塞；
- 任务完成后自动刷新结果；
- 日志默认不干扰用户。

## 第八步：接入地图结果

先接入：

1. 测站点；
2. 风险颜色；
3. 区域事件中心；
4. 成员站点；
5. 事件包络；
6. 图例。

再接入：

- ROTI；
- DIXSG；
- IPP；
- 观测支持度。

验收：

- 点击地图站点和事件能够驱动上下文；
- 左侧列表选择能够聚焦地图。

## 第九步：迁移事件研判

完成：

- 区域事件详情；
- 站点事件下钻；
- 关键证据；
- 可信度；
- 观测支持度；
- GNSS 观测影响；
- 证据曲线。

验收：

- 一次点击即可从地图进入完整事件解释；
- 不再需要打开独立事件页面。

## 第十步：迁移报告

完成：

- 当前任务报告；
- 当前事件摘要；
- 自动选择结果；
- 预览；
- 导出。

验收：

- 用户不手工选择结果 ID；
- 报告内容与当前工作区选择一致。

## 第十一步：下线旧页面

确认新流程覆盖后，将旧页面移入：

```text
presentation/legacy/
```

随后逐步删除。

---

# 27. 状态与交互验收矩阵

| 场景 | 中央地图 | 左侧 | 右侧 | 底部 |
|---|---|---|---|---|
| 新建空任务 | 空地图 + 添加数据提示 | 数据摘要为空 | TaskSetupPanel | 折叠 |
| 已有数据未分析 | 站点分布 | 图层、数据 | DataHealth / TaskSetup | 折叠 |
| 正在分析 | 已有站点和逐步产出图层 | 图层可见 | RunProgressPanel | 运行信息 |
| 分析失败 | 保留已加载内容 | 数据与图层 | 失败原因和重试 | 错误日志 |
| 分析完成 | 风险和区域事件 | 图层、事件 | ResultOverviewPanel | 时间轴 |
| 选中区域事件 | 聚焦事件并高亮成员 | 事件选中 | EventInspectorPanel | 证据曲线 |
| 选中站点 | 聚焦站点 | 站点选中 | StationInspectorPanel | 站点时序 |
| 选中指标图层 | 指标图层高亮 | 图层选中 | MetricInspectorPanel | 指标统计 |

---

# 28. 性能和稳定性要求

## 28.1 UI 线程禁止执行

- RINEX 解析；
- 大型 Parquet 读取；
- 指标计算；
- 大量 GeoJSON 生成；
- 报告渲染；
- 下载任务；
- 大型数据库聚合。

## 28.2 地图性能

- 只传递当前时间窗数据；
- 站点数据一次加载，状态增量更新；
- 大型 IPP 轨迹按时间和空间降采样；
- 栅格结果按展示分辨率聚合；
- 不在每次鼠标移动时查询数据库；
- 地图更新采用 100—300 ms 防抖。

## 28.3 曲线性能

- 长序列降采样；
- 只渲染可见时间范围；
- 事件切换时取消旧查询；
- 同时显示不超过三条主曲线；
- 完整数据进入高级查看。

## 28.4 状态恢复

应保存：

- 最近打开任务；
- Splitter 尺寸；
- 左右栏折叠状态；
- 当前图层可见性；
- 地图相机位置；
- 当前时间范围。

任务运行状态仍以数据库为准，UI 不单独伪造完成状态。

---

# 29. 测试建议

## 29.1 ViewModel 单元测试

- 任务加载；
- 状态切换；
- 事件选择；
- 时间范围变化；
- 失败恢复；
- 右侧模式选择。

## 29.2 应用层测试

- 项目聚合为 TaskSummary；
- 工作区快照；
- 指标可用性；
- 地图图层数据；
- 当前事件详情；
- 报告自动结果选择。

## 29.3 UI 冒烟测试

至少覆盖：

```text
启动软件
→ 新建任务
→ 添加数据
→ 预检
→ 开始分析
→ 查看进度
→ 完成
→ 点击事件
→ 生成报告
```

## 29.4 地图桥接测试

- Python 向 JS 发送图层；
- JS 点击站点回传 Python；
- JS 点击事件回传 Python；
- 时间更新；
- 图层显隐；
- 地图未就绪时消息缓存。

---

# 30. 必须避免的实现错误

1. 把五个旧页面全部塞入右侧栏；
2. 每个面板单独查询当前项目；
3. 地图组件直接查询数据库；
4. View 直接调用算法函数；
5. 继续暴露 task ID 和 result ID；
6. 用户点击一次事件却需要再打开新页面；
7. 每种指标单独做一套页面；
8. 日志一直占据主界面；
9. 任务失败后清空全部结果；
10. 地图依赖在线服务；
11. 同时维护新旧两套主流程太久；
12. 在新壳完成前持续精修旧页面；
13. 将所有按钮都做成蓝色主按钮；
14. 把“指标越多”当作界面完整度；
15. 为模仿大疆智图而开发与业务无关的三维功能。

---

# 31. 最终完成形态

软件达到较高完成度后，用户应形成以下直观认知：

## 打开软件

看到所有任务及其状态，而不是一组功能菜单。

## 打开任务

看到该任务的数据范围、站点分布和地图画布。

## 开始分析

只需在右侧选择分析方案，系统自动检查数据条件并运行。

## 分析完成

地图自动出现：

- 风险站点；
- 区域扰动范围；
- 事件时间；
- 支持站点；
- 指标空间结果。

## 点击事件

右侧直接说明：

- 发生了什么；
- 风险等级；
- 可信度；
- 观测支持度；
- 主要证据；
- 对 GNSS 观测的影响。

底部同步展示关键指标曲线。

## 输出成果

顶部一键生成当前任务报告或当前事件摘要。

---

# 32. 最核心的架构判断

本次重构不应被理解为“再做一次界面美化”，而应被理解为：

> **将原本按功能页面组织的软件，重构为按任务对象和用户上下文组织的软件。**

需要优先建立的四个核心是：

```text
TaskCenterPage
TaskWorkspacePage
WorkspaceContext
IMapView
```

在此基础上，现有数据下载、项目管理、预处理、指标计算、风险诊断、区域融合、事件研判和报告能力都可以通过适配方式逐步接入。

最终 ISD 应呈现为：

> 一套以地图为中心、以任务为载体、以扰动事件为结果、以指标证据为解释、以报告为成果的 GNSS 电离层扰动分析软件。

这才是“大疆智图式结构”真正值得借鉴的部分。
