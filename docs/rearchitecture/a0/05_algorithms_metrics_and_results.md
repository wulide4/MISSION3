# Algorithms Metrics And Results

## 指标能力盘点

| 指标 | 当前是否可见/可算 | 算法/来源 | 输入 | 输出 | 参与诊断 | 空间/图层 | 主要限制 |
|---|---|---|---|---|---|---|---|
| ROTI | 是 | `metrics.py`, `rinex_compute.py` | 双频相位 OBS | 时序/矩阵、stats | 是，阈值 0.5，权重 0.20 | 可做测站统计 | 30s 数据更适合 TEC 扰动监测 |
| AATR | 是 | `metrics.py`, `rinex_compute.py` | 双频相位、仰角 | 时序/小时 RMS | v1 不作为高时效触发 | 曲线可显示 | 作为诊断上下文 |
| IAATR | 是 | `metrics.py`, `rinex_compute.py` | 双频相位、仰角 | 时序 | 是，阈值 0.2，权重 0.10 | 曲线可显示 | 受仰角/映射影响 |
| S4C | 是 | `metrics.py`, `rinex_compute.py` | SNR 观测 | 时序 | 是，阈值 0.25，权重 0.30 | 曲线可显示 | 代理指标，不等同标准 S4 |
| SIGMA_PHI_F | 是 | `metrics.py`, `preprocess.py`, `rinex_compute.py` | 相位组合、滤波 | 时序 | 是，阈值 0.5，权重 0.40 | 曲线可显示 | 普通 30s 数据需谨慎解释 |
| DIXSG | 是 | `dixsg.py`, `metrics.py` | 多站 cROT/IPP | 网格/指数 | v1 不直接触发站点事件 | DIXSG 网格 | 至少两个站点，空间边界非精确扰动边界 |
| CROT | 内部能力 | `rinex_compute.py`, `metrics.py` | 双频相位 | DIXSG 输入 | 否 | IPP/网格支撑 | 中间指标 |
| IPP | 内部/图层能力 | `rinex_compute.py`, `regional_roti.py` | 仰角方位、站点坐标 | ipp_b/ipp_l | 否 | IPP 覆盖点 | 覆盖点不代表扰动强度 |
| REGIONAL_ROTI | 可见算法 | `regional_roti.py` | ROTI + IPP | 区域网格 | 未见纳入诊断规则 | 潜在图层 | 当前产品化程度待确认 |

## 【已确认事实】

- `MetricKey` 包含 ROTI、AATR、IAATR、DIXSG、SIGMA_PHI_F、S4C、CCL_STEC、PPP_STEC、REGIONAL_ROTI。
- `DiagnosisService.METRIC_RULES` 实际参与站点事件诊断的指标为 SIGMA_PHI_F、S4C、ROTI、IAATR。
- `threshold.presets.json` 包含 ROTI、AATR、IAATR、DIXSG、SIGMA_PHI_F、S4C 的默认阈值说明。
- `TaskWorkerManager` 直接调用 `rinex_compute`, `dixsg`, `metrics`, `preprocess` 等算法模块。
- `ResultStore` 与 `ResultService` 支持 series、grid、intermediate、export 等读取。

来源：

```text
src/isd/domain/enums.py
src/isd/application/diagnosis_service.py
src/isd/workers/task_worker.py
src/isd/algorithms/*.py
src/isd/application/result_service.py
config/defaults/threshold.presets.json
```

## 【合理推断】

- 当前算法层已有较多确定性实现，应在 UI 重构中保持不变。
- DIXSG、IPP、区域 ROTI 的价值主要在空间表达和辅助研判，而不是直接给出精确扰动范围。
- S4C 和 SIGMA_PHI_F 的产品文字必须突出“代理/增强/数据条件限制”，否则容易过度宣称。

## 【待确认事项】

- 每个指标在当前演示项目中的完整可用性，需要按项目/任务逐项读取结果确认。
- REGIONAL_ROTI 是否已接入正式 UI 和报告，当前仅确认算法文件存在。

