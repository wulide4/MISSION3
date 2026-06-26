# QML Migration Handoff

本文档用于在上下文过长或切换新对话时快速恢复当前迁移状态。后续工作应优先参考：

- `docs/rearchitecture/qml_full_parity_checklist.md`
- 本文档 `docs/rearchitecture/qml_migration_handoff.md`

## 当前目标

将 ISD 当前 PySide Widgets 主工作区逐步迁移为 QML 界面，但不改变算法、数据库、风险规则、区域融合规则和任务执行逻辑。

当前阶段：按 `qml_full_parity_checklist.md` 开展 **P1 成果中心完整对齐**。

## 硬性边界

- 不修改 GNSS 算法、指标公式、阈值、风险诊断规则、区域融合规则。
- 不修改数据库表结构，不新增迁移。
- 不修改任务执行逻辑和现有服务行为。
- 不删除旧 Widgets 功能；QML 未追平前，旧入口必须保留 fallback。
- QML 页面不得直接查 SQLite。
- QML 页面不得直接调用算法函数。
- Copilot 不参与事件判定，不修改风险等级。
- 风险等级、事件、证据、区域融合仍由现有确定性服务生成。

## 主要文件

### QML 页面

- `src/isd/ui/project_shell/qml/TaskWorkspace.qml`
  - 当前 QML 主工作区。
  - 包含地图、右侧检查器、功能中心、数据中心、运行中心、分析启动、事件研判、报告/成果、设置等。

- `src/isd/ui/project_shell/qml/TaskOverview.qml`
  - 当前 QML 任务中心。

- `src/isd/ui/project_shell/qml/CopilotPanel.qml`
  - 早期 QML Copilot 独立原型/fallback。

### QML 桥接层

- `src/isd/ui/project_shell/qml_project_workspace_page.py`
  - QML 工作区的 QObject 桥接层。
  - 负责把现有服务数据转换为 QML DTO。
  - 当前 P1 成果中心扩展主要在此文件。

- `src/isd/ui/project_shell/qml_project_center_page.py`
  - QML 任务中心桥接层。

- `src/isd/ui/project_shell/qml_copilot_dialog.py`
  - QML Copilot 独立窗口桥接层。

### 旧 Widgets fallback

- `src/isd/ui/project_shell/project_workspace_page.py`
  - 旧版主工作区，仍有更完整功能。
  - 包含旧版成果详情、报告、Copilot、Evidence Package 等成熟能力。

- `src/isd/ui/project_shell/result_dialog.py`
  - 旧版成果详情窗口。

- `src/isd/ui/project_shell/report_dialog.py`
  - 旧版报告窗口。

- `src/isd/ui/project_shell/copilot_qa_dialog.py`
  - 旧版 Copilot 问答窗口。

## 当前 QML 完成度判断

| 模块 | 当前状态 | 备注 |
| --- | --- | --- |
| 任务中心 | 基本可用 | QML 化程度较高 |
| 主地图工作区 | 可用但简化 | 不是完整 GIS/底图 |
| 数据中心 | 入口和结构已优化 | 仍需和预处理中心打通 |
| 预处理 | 部分完成 | 有站点/系统、天空图/支持度预览，但未完全追平旧版 |
| 分析启动 | 基本可用 | 三步式向导已有 |
| 运行中心 | 部分完成 | 任务/子任务/日志摘要已有 |
| 事件研判 | 部分完成 | 事件列表、证据包、摘要已有 |
| 成果中心 | P1 已开始 | 结果摘要、指标分布、结果列表前置已做 |
| 报告中心 | 部分完成 | 预览/导出入口已有，复杂报告结构未完全 |
| AI 研判 | 部分完成 | 嵌入式轻量版，未完全追平旧版 Copilot |

## 最近已完成的关键改动

### 1. 数据中心产品化整理

文件：

- `src/isd/ui/project_shell/qml/TaskWorkspace.qml`

完成内容：

- 数据中心结构调整为：
  - 当前结论
  - 关键数据
  - 数据流程
  - 数据状态
  - 更多数据细节
- 删除重复的分析跳转入口。
- 删除“推荐分析”段。
- 删除“刷新检查 / 刷新”等无意义重复入口。
- 四个数据功能入口顺序调整为：
  - 在线下载数据
  - 查看文件清单
  - 预处理数据
  - 扫描项目数据
- 普通功能入口降噪，不再全部强蓝高亮。

### 2. 成果中心 P1 第一批改动

文件：

- `src/isd/ui/project_shell/qml_project_workspace_page.py`
- `src/isd/ui/project_shell/qml/TaskWorkspace.qml`

完成内容：

- 新增 `resultSummaryChanged = Signal(dict)`。
- 新增 `resultMetricsChanged = Signal(list)`。
- 新增 `_result_summary(results)`。
- 新增 `_result_metric_rows(results)`。
- 扩展 `_result_rows(results)`：
  - `p95`
  - `status`
  - `coordinateSource`
  - `parameterSource`
  - `sampling`
  - `chain`
- 扩展 `_result_detail_payload(result)`：
  - `coordinateSource`
  - `parameterSource`
  - `qualityFlags`
- 新增 `_compact_text()`。
- 新增 `_result_quality_label()`。
- QML 新增：
  - `property var resultSummaryData`
  - `ListModel { id: resultMetricModel }`
  - `onResultSummaryChanged`
  - `onResultMetricsChanged`
  - `MetricDistributionRow`
- 成果区前置显示：
  - 成果概览
  - 指标分布
  - 可用结果
  - 成果详情
  - 曲线预览
  - 导出成果
  - 中间产物

## 当前 P1 还未完成的点

P1 成果中心还没有最终验收完成。剩余重点：

1. 成果表展示密度还需要进一步优化。
2. 曲线区域仍是基础 Canvas 折线，需要更接近旧版 `ResultSparklineWidget` 的表达。
3. 无数据、读取失败、曲线不可用状态需要更清晰。
4. 中间产物列表可读性还需要加强。
5. 导出反馈还可以更明确。
6. 报告中心和成果中心目前仍放在同一个 `opsMode === "report"` 里，后续需要决定是否拆分为：
   - 成果中心
   - 报告中心

## 建议下一步

继续执行 `qml_full_parity_checklist.md` 的 P1。

推荐下一步任务：

1. **成果中心结构拆分**
   - 将当前 `报告与成果` 区域内部重新整理成：
     - 成果中心
     - 报告中心
   - 如果暂不新增顶部模式，至少在同一个面板内先分清“成果”和“报告”。

2. **成果表增强**
   - 让结果列表显示：
     - 指标
     - 测站
     - 系统
     - 采样
     - 处理链
     - 状态
     - 缺失率
   - 避免每行信息拥挤。

3. **曲线预览增强**
   - 保持数据来源为 `RESULT_GET_SERIES`。
   - 不使用模拟曲线。
   - 增加无曲线数据、读取失败、已加载样本数提示。

4. **中间产物增强**
   - 保持数据来源为 `RESULT_GET_INTERMEDIATE`。
   - 展示步骤名、文件类型、路径、读取状态。

5. **P1 验收**
   - 按 `qml_full_parity_checklist.md` 中 P1 的验收标准逐项确认。

## 现有服务调用边界

成果中心相关调用已经接入：

- `channels.RESULT_GET_SERIES`
  - 通过 `QmlWorkspaceBackend.selectResult()` 调用。
  - 用于真实曲线预览。

- `channels.RESULT_GET_INTERMEDIATE`
  - 通过 `QmlWorkspaceBackend.refreshResultIntermediate()` 调用。
  - 用于中间产物列表。

- `channels.RESULT_EXPORT`
  - 通过 `QmlWorkspaceBackend.exportSelectedResult()` 调用。
  - 用于成果导出。

报告中心相关调用：

- `previewReport()`
- `exportReport()`
- 仍使用现有报告服务。

## 验证命令

### Python 编译检查

```powershell
$env:PYTHONPATH='src'
& 'F:\anaconda\anaconda\condabin\conda.bat' run --no-capture-output -n isd-mvp python -m py_compile src/isd/ui/project_shell/qml_project_workspace_page.py src/isd/ui/project_shell/qml_diagnostics.py
```

### QML 加载检查

可使用之前的离屏 `QQuickWidget` 脚本加载：

```text
src/isd/ui/project_shell/qml/TaskWorkspace.qml
```

期望结果：

```text
status Status.Ready
```

## 注意事项

- PowerShell 直接搜索中文时可能因为编码显示成问号，不一定代表文件乱码。
- 判断是否乱码应读取 UTF-8 后用 `unicode_escape` 打印。
- 若用户截图里出现真实 `????`，再检查 QML 文件中是否被写入问号。
- 不要用 Python 脚本随意批量重写 QML 中文文本，优先用 `apply_patch`。
- 当前普通 `python` 环境没有 PySide6，需要用 `conda run -n isd-mvp`。

## 后续执行顺序

当前建议顺序仍为：

1. P1 成果中心完整对齐。
2. P2 预处理中心完整对齐。
3. P4 AI 研判完整对齐。
4. P5 报告中心完整对齐。
5. P3 事件与证据链完整对齐。
6. P6 运行中心完整对齐。
7. P7 数据中心收尾。
8. P8 设置中心对齐。
9. P9 fallback 策略。
10. P10 最终一致性验收。

不要跳过 P1 验收直接进入 P2。
