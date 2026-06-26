# Copilot Architecture

## 架构图

```mermaid
flowchart TD
  UI[PySide UI] --> UIC[UIContextService]
  UI --> EP[EvidencePackageService]
  KB[Knowledge JSON] --> KBS[KnowledgeBaseService]
  Q[User Question] --> IR[CopilotIntentRouter]
  UIC --> CO[CopilotOrchestrator]
  EP --> CO
  KBS --> CO
  IR --> CO
  CO --> V[CopilotResponseValidator]
  CO --> AR[ActionRegistry]
  V --> ANS[Local Controlled Answer]
  ANS --> CH[Optional Cloud Enhancer]
  CH --> V
  ANS --> AX[ActionExecutor L1 only]
```

## 【已确认事实】

- Knowledge Base 位于 `src/isd/knowledge/*.json`，由 `KnowledgeBaseService` 加载、搜索和校验。
- `UIContextPackage` 是只读上下文，不执行动作，不改变任务、事件、结果或 UI 状态。
- `CopilotOrchestrator` 不调用云模型、不执行动作，只生成结构化回答计划。
- `CopilotCloudEnhancer` 只改善自然表达；事实、引用和动作仍来自本地回答。
- `CopilotActionRegistry` 定义 L1/L2 动作；`CopilotActionExecutor` 只执行白名单内 L1 只读导航，阻断报告、数据管理、下载、分析启动等写操作。
- `EvidenceInterpretationService` 可本地解释，也可通过受控 Agent 增强；云端不可用时回退本地解释。
- DeepSeek/OpenAI-compatible 配置在 `SettingsPage` 与 `agent_config_service.py` 中出现，API key 优先支持环境变量。

来源：

```text
src/isd/domain/ui_context.py
src/isd/application/knowledge_base_service.py
src/isd/application/copilot_orchestrator.py
src/isd/application/copilot_cloud_enhancer.py
src/isd/application/copilot_action_registry.py
src/isd/application/copilot_action_executor.py
src/isd/application/evidence_interpretation_service.py
src/isd/application/agent_config_service.py
src/isd/application/agent_adapter.py
src/isd/ui/project_shell/copilot_qa_dialog.py
src/isd/ui/pages/settings_page.py
```

## AI 实际能做什么

- 解释当前任务、当前事件、指标、图层和数据要求。
- 基于 Evidence Package 解释风险原因、关键证据、限制和建议。
- 生成任务简报、事件比较、站点/区域时间线。
- 建议下一步操作。
- 执行少量 L1 只读导航，如打开证据表、指标曲线、证据包、事件摘要、智能解读、切换图层。

## AI 不能做什么

- 不能修改风险等级、事件结论、阈值或算法结果。
- 不能自动启动分析、重新分析、下载数据、导出报告、删除数据。
- 不能用 S4C 宣称标准 S4。
- 不能在无定位解算结果时量化定位误差。
- 不能把区域事件说成精确扰动边界。

## 问题

## 【合理推断】

- 当前存在两个智能入口：Copilot QA 与 Evidence Interpretation，价值相近但交互分散。
- Copilot 作为弹窗不如常驻上下文检查器自然。
- 当前无 Web/API routes，因此“API routes / Web UI Copilot”在当前目录中不可确认。

