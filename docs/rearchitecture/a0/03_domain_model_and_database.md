# Domain Model And Database

## 领域对象关系

```mermaid
erDiagram
  Project ||--o{ Station : has
  Project ||--o{ ProjectFile : contains
  Project ||--o{ Task : owns
  Task ||--o{ SubTask : splits
  Task ||--o{ Result : produces
  Result ||--o{ RiskEvidence : supports
  Task ||--o{ RiskEvent : diagnoses
  RiskEvent ||--o{ RiskEvidence : has
  RiskEvent }o--o{ RegionalRiskEvent : member
  RegionalRiskEvent }o--o{ DisturbanceProcess : member
```

## 【已确认事实】

- Domain 对象定义在 `src/isd/domain/models.py`，枚举定义在 `src/isd/domain/enums.py`。
- 数据库包含 19 张表：`projects`, `stations`, `project_files`, `tasks`, `sub_tasks`, `results`, `risk_events`, `risk_evidence`, `regional_risk_events`, `regional_risk_event_members`, `disturbance_processes`, `disturbance_process_members`, `task_logs`, `task_steps`, `settings`, `templates`, `validation_issues`, `recent_items`, `schema_migrations`。
- `risk_evidence` 表名与 Domain 中 `EvidenceItem` 命名不同；代码里多处使用 Evidence Package 作为派生 JSON 结构，而不是单独数据库表。
- `results` 表的 `data_path` 指向 ResultStore 文件，`stats_json` 保存 min/max/mean/p95/missing_ratio/event_count。
- `tasks.config_json` 保存 `TaskConfig`，`tasks.snapshot_path` 指向任务快照文件。

来源：

```text
src/isd/domain/models.py
src/isd/domain/enums.py
src/isd/infrastructure/db/migrations/*.sql
workspace/isd.sqlite3
```

## 关键字段

| 对象 | 关键字段 | 含义 |
|---|---|---|
| Project | id, name, root_path, status | 项目容器 |
| Station | station_code, latitude, longitude, systems_json | 测站和坐标 |
| ProjectFile | kind, station_id, file_date, sampling_interval_sec, metadata_json | OBS/NAV/SP3/CLK/ATX 等文件 |
| Task | id, project_id, status, chain_level, sampling_mode, config_json | 一次分析运行记录 |
| SubTask | task_id, station_id, date, system, metric_keys_json | 站点/日期/系统粒度子任务 |
| Result | metric, station_id, system, data_path, stats_json | 指标结果元数据 |
| RiskEvent | risk_level, score, confidence_score, triggered_metrics_json | 站点级风险事件 |
| RiskEvidence | event_id, result_id, metric, threshold, peak_value, weight | 事件证据 |
| RegionalRiskEvent | station_ids_json, score, centroid, method_version | 区域融合结果 |
| DisturbanceProcess | member_regional_event_ids, peak_at, phase_summary | 区域过程 |

## 对象生命周期

```text
Project 创建/打开
→ ProjectFile 扫描并识别 Station
→ DataConditionService 判断可分析性
→ Task 创建
→ SubTask 按站点/日期/系统拆分
→ Worker 调算法并写 ResultStore
→ Result 写入 SQLite
→ DiagnosisService 写 RiskEvent / RiskEvidence
→ RegionalEventService 写 RegionalRiskEvent / members
→ DisturbanceProcessService 写 DisturbanceProcess / members
→ EvidencePackageService 按需只读组装证据包
→ ReportService 按需预览/导出报告
→ Copilot 读取上下文和证据作解释
```

## 命名混淆点

## 【已确认事实】

- 产品界面的“任务”可能指 Project、Task 或当前 workspace，具体入口不同：`ProjectCenterPage` 面向项目，`TaskManagementPage` 面向 Task，`ProjectWorkspacePage` 面向项目工作区和最新分析。
- 数据表叫 `results`，Domain 对象叫 `ResultSet`，提示词里的 `Result` 需要映射。
- Domain 对象叫 `EvidenceItem`，DB 表叫 `risk_evidence`，UI 展示的 `EV-001` 是 Evidence Package 内部重编号。
- “latest analysis” 在 `EvidencePackageService._select_task` 中按 `finished_at` 或 `created_at` 排序取最后一个任务。

来源：

```text
src/isd/application/evidence_package_service.py
src/isd/ui/project_shell/project_center_page.py
src/isd/ui/pages/task_page.py
src/isd/ui/project_shell/project_workspace_page.py
workspace/isd.sqlite3
```

## 【待确认事项】

- “同名 0620/0621”应通过 project id/task id 区分，但 UI 是否稳定展示内部 ID 或日期，需要产品确认。
- 当前目录没有 Web public ref 映射实现，无法确认 public ref 到内部 ID 的规则。

