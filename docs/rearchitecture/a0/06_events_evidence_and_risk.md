# Events Evidence And Risk

## 风险诊断流程

```mermaid
flowchart TD
  R[ResultStore 序列] --> M[按指标阈值形成 mask]
  M --> W[5 分钟窗口内至少 2 个指标触发]
  W --> E[站点 RiskEvent]
  E --> EV[RiskEvidence]
  E --> L[风险等级 LOW/MEDIUM/HIGH/SEVERE]
```

## 区域融合流程

```mermaid
flowchart TD
  A[MEDIUM/HIGH/SEVERE 站点事件] --> B[测站坐标过滤]
  B --> C[时间间隔 <= 10 分钟]
  C --> D[站间距离 <= 1000 km]
  D --> E[至少 2 个支持站点]
  E --> F[RegionalRiskEvent]
  F --> G[DisturbanceProcess]
```

## 【已确认事实】

- 风险等级枚举为 NORMAL、LOW、MEDIUM、HIGH、SEVERE。
- 站点事件规则版本为 `rules-v1`。
- 诊断窗口为 5 分钟，最小事件持续 2 分钟，至少 2 个触发指标。
- 站点事件诊断指标权重：SIGMA_PHI_F 0.40、S4C 0.30、ROTI 0.20、IAATR 0.10。
- 风险等级计算：score >= 0.9 为 SEVERE，>= 0.7 为 HIGH，>= 0.5 为 MEDIUM，否则 LOW。
- 可信度取链路等级分和证据数量分的较低值，并因高缺失率降低 0.05。
- 区域融合规则版本为 `regional-rules-v1`，至少 2 个站点，站间距离 <= 1000 km，时间 gap <= 10 分钟，区域最长 60 分钟。
- 扰动过程规则版本为 `process-rules-v1`，区域事件间最大 gap 30 分钟，过程距离阈值 1200 km，站点重叠比例 0.25。
- Evidence Package 的 `EV-001` 等编号由包内顺序生成，不是数据库主键。

来源：

```text
src/isd/domain/enums.py
src/isd/application/diagnosis_service.py
src/isd/application/regional_event_service.py
src/isd/application/disturbance_process_service.py
src/isd/application/evidence_package_service.py
workspace/isd.sqlite3
```

## 确定性结论与解释性内容

| 类型 | 结论来源 | 是否参与判定 |
|---|---|---|
| 指标结果 | Worker + algorithms | 是，作为诊断输入 |
| 站点事件风险等级 | `DiagnosisService` | 是 |
| 区域事件风险等级 | `RegionalEventService` | 是 |
| 扰动过程 | `DisturbanceProcessService` | 是，规则融合 |
| Evidence Package | `EvidencePackageService` | 否，只读组装 |
| 智能解读 | `EvidenceInterpretationService` / Agent | 否 |
| Copilot 回答 | `CopilotOrchestrator` / Cloud Enhancer | 否 |

## 【待确认事项】

- 文档中的风险规则是否需要与 `设计文档/风险诊断规则v1.md` 做逐条一致性审校。
- 区域融合规则是否需要增加地理投影或边界多边形；当前代码只生成中心点和支持站点集合。

