# Product Purpose And Users

## 产品定位

### 一句话定位

ISD 是一个把 GNSS/CORS 观测数据转化为电离层扰动事件、空间证据和报告的桌面研判平台。

### 50 字定位

ISD 面向 GNSS/CORS 观测数据，完成数据导入、质量检查、扰动指标计算、风险事件诊断、空间图层展示、证据包解释与报告导出。

### 200 字定位

ISD 试图解决普通 GNSS 指标脚本“只算数值、不形成任务闭环”的问题。它把项目、测站、观测文件、分析任务、指标结果、站点事件、区域事件、证据链、报告和受控 Copilot 串成一个可追溯流程。确定性程序负责计算 ROTI、AATR、IAATR、S4C、DIXSG、SIGMA_PHI_F 等结果，并基于规则生成风险等级和区域融合结果；Copilot 与 Agent 只读取 Evidence Package、UI Context 和知识库，帮助用户理解结果、打开证据或生成解释，不修改风险结论。

### 面向竞赛评委的描述

这是一个“能展示完整业务闭环”的 GNSS 电离层扰动监测软件：从数据进入系统，到任务运行、算法计算、风险诊断、区域融合、空间态势、证据链解释、报告导出均有代码和数据支撑。与单一算法脚本相比，它强调工程可用性、可解释性和产品展示。

### 面向实际 GNSS/CORS 使用者的描述

用户可以把 CORS/GNSS 站点的 OBS、NAV、SP3、CLK、ATX 等数据导入项目，查看可分析性，启动标准或降级分析，识别一段时间内哪些测站出现指标异常，查看事件证据和空间分布，并导出任务报告。

## 核心业务问题

## 【已确认事实】

- 软件核心对象包括 Project、Station、ProjectFile、Task、SubTask、ResultSet、RiskEvent、EvidenceItem、RegionalRiskEvent、DisturbanceProcess、Template、CopilotRequest/Response。
- `DataConditionService` 会根据 OBS、NAV、SP3、CLK、ATX、SNR、多站条件判断可分析等级和可用指标。
- `DiagnosisService` 使用确定性规则形成站点事件；`RegionalEventService` 使用时间距离和测站距离形成区域事件；`DisturbanceProcessService` 将区域事件进一步合并为扰动过程。
- `EvidencePackageService` 明确写有“不直接查询 SQLite、不修改结果、不运行算法”的只读职责，并在限制中说明 S4C、区域边界、定位误差等边界。
- `CopilotOrchestrator` 明确不调用云模型、不执行动作，只构建受控回答计划；`CopilotActionExecutor` 只执行白名单内 L1 只读导航。

来源：

```text
src/isd/domain/models.py
src/isd/application/data_condition_service.py
src/isd/application/diagnosis_service.py
src/isd/application/regional_event_service.py
src/isd/application/disturbance_process_service.py
src/isd/application/evidence_package_service.py
src/isd/application/copilot_orchestrator.py
src/isd/application/copilot_action_executor.py
```

## 【合理推断】

- 主要用户包括竞赛评委、GNSS/CORS 数据处理人员、电离层扰动研究或工程展示人员。
- 软件价值不只是指标计算，而是将科学分析、证据链、空间表达和报告输出组合为可展示的任务工作流。
- “科学分析”承担确定性计算；“证据链”承担可追溯解释；“空间表达”承担站点/区域态势表达；“Copilot”承担受控辅助理解和只读导航。

## 【待确认事项】

- 真实长期用户是科研人员、CORS 运维人员还是竞赛评审，需要产品负责人确认优先级。
- 首页最核心展示对象是“任务”还是“项目”，当前代码两者并存。
- 是否要把普通用户术语统一为“任务/分析运行/项目”，当前命名仍混杂。

## 必须保留的科学边界

| 边界 | 当前代码是否有证据 | 来源 |
|---|---|---|
| Copilot/Agent 不参与事件判定 | 是 | `copilot_orchestrator.py`, `copilot_action_executor.py`, `diagnosis_service.py` |
| 风险等级由确定性规则得到 | 是 | `diagnosis_service.py` |
| S4C 不等同于标准 S4 | 是 | `data_condition_service.py`, `evidence_package_service.py`, `threshold.presets.json` |
| 区域事件范围不是精确扰动边界 | 是 | `evidence_package_service.py` |
| IPP 覆盖点不代表扰动强度 | 有知识库/图层限制线索，仍需逐条核验 | `src/isd/knowledge/layers.json`, `project_workspace_page.py` |
| 无定位解算结果时不能量化定位误差 | 是 | `evidence_package_service.py` |

