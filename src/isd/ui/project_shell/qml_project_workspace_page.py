from __future__ import annotations

import json
import math
import html
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QFileDialog, QVBoxLayout, QWidget

from isd.application import channels
from isd.application.agent_adapter import ExternalAgentAdapter
from isd.application.agent_config_service import agent_config_from_settings
from isd.application.copilot_cloud_enhancer import CopilotCloudEnhancer
from isd.application.copilot_orchestrator import CopilotOrchestrator
from isd.application.evidence_package_service import EvidencePackageService
from isd.application.preprocess_preview_service import PreprocessPreviewService
from isd.application.task_templates import build_quick_monitoring_config
from isd.domain.copilot_request import CopilotRequest
from isd.infrastructure.download.auth import earthdata_from_settings
from isd.infrastructure.download.station_registry import REGION_STATIONS, get_stations_by_region
from isd.ui.project_shell.context import WorkspaceContext
from isd.ui.project_shell.qml_diagnostics import qml_error_text, qml_file_url
from isd.workers.download_worker import CatalogThread, DownloadThread


DOWNLOAD_REGION_LABELS = [
    "中国",
    "东亚",
    "东南亚",
    "南亚",
    "俄罗斯及中亚",
    "大洋洲",
    "欧洲",
    "北美",
    "南美",
    "非洲",
    "中东",
    "南极",
    "全球",
]


class _CopilotNaturalWorker(QObject):
    finished = Signal(dict)

    def __init__(
        self,
        *,
        question: str,
        local_response: Any,
        ui_context: dict[str, Any],
        evidence_package: dict[str, Any] | None,
        agent_config: Any,
        knowledge_base: Any | None,
    ) -> None:
        super().__init__()
        self.question = question
        self.local_response = local_response
        self.ui_context = ui_context
        self.evidence_package = evidence_package
        self.agent_config = agent_config
        self.knowledge_base = knowledge_base

    def run(self) -> None:
        try:
            enhancer = CopilotCloudEnhancer(agent_config=self.agent_config, timeout_sec=10, max_tokens=800)
            natural, reason = enhancer.enhance(
                question=self.question,
                local_response=self.local_response,
                ui_context=self.ui_context,
                evidence_package=self.evidence_package,
                knowledge_base=self.knowledge_base,
            )
            self.finished.emit(
                {
                    "natural_response": natural.to_dict() if natural is not None else None,
                    "fallback_reason": reason,
                }
            )
        except Exception as exc:  # noqa: BLE001
            self.finished.emit(
                {
                    "natural_response": None,
                    "fallback_reason": f"云端自然回答不可用，已保留本地回答：{exc}",
                }
            )


class _PreprocessPreviewWorker(QObject):
    finished = Signal(dict)

    def __init__(self, *, files: list[dict[str, Any]], station: str, system: str) -> None:
        super().__init__()
        self.files = files
        self.station = station
        self.system = system

    def run(self) -> None:
        try:
            service = PreprocessPreviewService()
            payload = service.build_preview(files=self.files, station=self.station, system=self.system)
            self.finished.emit({"ok": True, "payload": payload})
        except Exception as exc:  # noqa: BLE001 - converted to UI state
            self.finished.emit(
                {
                    "ok": False,
                    "payload": {
                        "status": "error",
                        "title": "真实预处理预览失败",
                        "summary": str(exc) or "预处理预览计算失败。",
                        "detail": "未写入数据库，也未启动分析任务；请检查 OBS、SP3/NAV 文件是否匹配。",
                        "station": self.station,
                        "system": self.system,
                        "realSkyAvailable": False,
                        "serviceReady": True,
                        "skyPoints": [],
                        "skyTracks": [],
                        "satCountSeries": [],
                        "elevationSeries": [],
                        "elevationTracks": [],
                    },
                }
            )


class QmlWorkspaceBackend(QObject):
    workspaceChanged = Signal(dict)
    stationsChanged = Signal(list)
    eventsChanged = Signal(list)
    filesChanged = Signal(list)
    downloadRegionsChanged = Signal(list)
    downloadPlannerChanged = Signal(dict)
    downloadStationsChanged = Signal(list)
    downloadCandidatesChanged = Signal(list)
    preprocessPlannerChanged = Signal(dict)
    preprocessStationsChanged = Signal(list)
    preprocessStateChanged = Signal(dict)
    preprocessProductsChanged = Signal(list)
    preprocessLogsChanged = Signal(list)
    tasksChanged = Signal(list)
    resultsChanged = Signal(list)
    resultSummaryChanged = Signal(dict)
    resultMetricsChanged = Signal(list)
    templatesChanged = Signal(list)
    conditionChanged = Signal(dict)
    settingsChanged = Signal(dict)
    analysisChanged = Signal(dict)
    analysisBusyChanged = Signal(bool)
    reportPreviewChanged = Signal(dict)
    reportBusyChanged = Signal(bool)
    reportExportChanged = Signal(dict)
    reportExportBusyChanged = Signal(bool)
    dataActionChanged = Signal(dict)
    dataBusyChanged = Signal(bool)
    taskDetailChanged = Signal(dict)
    subTasksChanged = Signal(list)
    taskLogsChanged = Signal(list)
    taskLogStateChanged = Signal(dict)
    runActionChanged = Signal(dict)
    runBusyChanged = Signal(bool)
    settingsActionChanged = Signal(dict)
    settingsBusyChanged = Signal(bool)
    evidencePackageChanged = Signal(dict)
    evidenceRowsChanged = Signal(list)
    evidenceExportChanged = Signal(dict)
    evidenceExportBusyChanged = Signal(bool)
    eventSummaryChanged = Signal(dict)
    eventSummaryBusyChanged = Signal(bool)
    resultDetailChanged = Signal(dict)
    resultSeriesChanged = Signal(list)
    resultGridChanged = Signal(dict)
    resultGridStateChanged = Signal(dict)
    resultIppChanged = Signal(dict)
    resultIppStateChanged = Signal(dict)
    resultBusyChanged = Signal(bool)
    resultExportChanged = Signal(dict)
    resultExportBusyChanged = Signal(bool)
    resultIntermediateChanged = Signal(list)
    resultIntermediateStateChanged = Signal(dict)
    selectedEventChanged = Signal(dict)
    copilotReset = Signal()
    copilotMessageAdded = Signal(str, str)
    copilotBusyChanged = Signal(bool)
    copilotActionsChanged = Signal(list)
    copilotContextChanged = Signal(dict)
    statusChanged = Signal(str)
    panelRequested = Signal(str)
    backRequested = Signal()
    openLegacyRequested = Signal(str)

    def __init__(self, bus: Any, workspace_context: WorkspaceContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.bus = bus
        self.workspace_context = workspace_context
        self.project: dict[str, Any] | None = None
        self._workspace_payload: dict[str, Any] = {}
        self._stations: list[dict[str, Any]] = []
        self._files: list[dict[str, Any]] = []
        self._results: list[dict[str, Any]] = []
        self._templates: list[dict[str, Any]] = []
        self._condition: dict[str, Any] = {}
        self._last_analysis_config: dict[str, Any] | None = None
        self._last_analysis_validation: dict[str, Any] | None = None
        self._task_id = ""
        self._selected_run_task_id = ""
        self._selected_result_id = ""
        self._selected_result_grid_available = False
        self._event_lookup: dict[tuple[str, str], dict[str, Any]] = {}
        self._selected_event_id = ""
        self._selected_event_type = ""
        self._download_region_key = ""
        self._download_start_date = "2024-01-01"
        self._download_end_date = "2024-01-01"
        self._download_products = ["OBS", "SP3", "CLK"]
        self._preprocess_station = ""
        self._preprocess_system = "GPS"
        self._orchestrator = CopilotOrchestrator()
        self._copilot_cloud_thread: QThread | None = None
        self._copilot_cloud_worker: QObject | None = None
        self._preprocess_thread: QThread | None = None
        self._preprocess_worker: QObject | None = None
        self._download_catalog_thread: CatalogThread | None = None
        self._download_thread: DownloadThread | None = None
        self._download_candidates: list[Any] = []
        self._download_output_dir: Path | None = None
        self._data_busy = False

    @Slot(str)
    def setProject(self, project_id: str) -> None:
        response = self.bus.dispatch(channels.PROJECT_OPEN, {"projectId": project_id})
        if not response.success or not isinstance(response.data, dict):
            self.project = None
            self.statusChanged.emit("项目打开失败。")
            return
        self.project = response.data
        self.workspace_context.set_project(project_id, str(self.project.get("name") or ""))
        self._download_candidates = []
        self._download_output_dir = None
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        if not self.project:
            self.workspaceChanged.emit(self._empty_workspace())
            self.stationsChanged.emit([])
            self.eventsChanged.emit([])
            self.filesChanged.emit([])
            self.downloadRegionsChanged.emit(self._download_region_rows(""))
            self.downloadPlannerChanged.emit(self._download_planner_payload(""))
            self.downloadStationsChanged.emit([])
            self.downloadCandidatesChanged.emit([])
            self.preprocessPlannerChanged.emit(self._preprocess_plan_payload([]))
            self.preprocessStationsChanged.emit([])
            self.preprocessStateChanged.emit(self._preprocess_state_initial([], [], {}))
            self.preprocessProductsChanged.emit([])
            self.preprocessLogsChanged.emit([])
            self.tasksChanged.emit([])
            self.resultsChanged.emit([])
            self.templatesChanged.emit([])
            self.conditionChanged.emit({})
            self.settingsChanged.emit({})
            self.analysisChanged.emit(self._analysis_empty())
            self.reportPreviewChanged.emit(self._report_preview_empty())
            self.reportExportChanged.emit(self._report_export_initial())
            self.dataActionChanged.emit(self._data_action_empty())
            self.taskDetailChanged.emit(self._task_detail_empty())
            self.subTasksChanged.emit([])
            self.taskLogsChanged.emit([])
            self.taskLogStateChanged.emit(self._task_log_state_initial())
            self.runActionChanged.emit(self._run_action_initial())
            self.settingsActionChanged.emit(self._settings_action_initial())
            self.evidencePackageChanged.emit(self._evidence_package_empty())
            self.evidenceRowsChanged.emit([])
            self.evidenceExportChanged.emit(self._evidence_export_initial())
            self.eventSummaryChanged.emit(self._event_summary_initial())
            self.resultDetailChanged.emit(self._result_detail_empty())
            self.resultSeriesChanged.emit([])
            self.resultGridChanged.emit({})
            self.resultGridStateChanged.emit(self._result_grid_initial())
            self.resultIppChanged.emit({})
            self.resultIppStateChanged.emit(self._result_ipp_initial())
            self.resultExportChanged.emit(self._result_export_initial())
            self.resultIntermediateChanged.emit([])
            self.resultIntermediateStateChanged.emit(self._result_intermediate_initial())
            return
        project_id = str(self.project.get("id") or "")
        stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": project_id})
        tasks = self._safe_list(channels.TASK_LIST, {"projectId": project_id})
        condition = self._safe_dict(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": project_id})
        latest_task = self._latest_task(tasks)
        task_id = str((latest_task or {}).get("id") or "")
        results = self._safe_list(channels.RESULT_LIST, {"projectId": project_id, "taskId": task_id}) if task_id else []
        templates = self._safe_list(channels.REPORT_LIST_TEMPLATES, {})
        settings = self._safe_dict(channels.SETTINGS_GET, {})
        file_counts = self._file_kind_counts(files)
        station_events = (
            self._safe_list(channels.RISK_EVENT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        regional_events = (
            self._safe_list(channels.REGIONAL_EVENT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        confidence = self._average_confidence(regional_events, station_events)
        risk = self._highest_risk(regional_events, station_events)
        workspace = {
            "id": project_id,
            "name": str(self.project.get("name") or "未命名任务"),
            "description": str(self.project.get("description") or "区域闪烁监测与事件研判"),
            "projectPath": str(self.project.get("root_path") or self.project.get("path") or self.project.get("workspace_path") or "-"),
            "createdAt": self._short_datetime(self.project.get("created_at")),
            "updatedAt": self._short_datetime(self.project.get("updated_at") or self.project.get("created_at")),
            "status": str((latest_task or {}).get("status") or ("READY" if files else "EMPTY")),
            "statusLabel": self._status_label(str((latest_task or {}).get("status") or ("READY" if files else "EMPTY"))),
            "stationCount": len(stations),
            "fileCount": len(files),
            "obsCount": file_counts.get("OBS", 0),
            "navCount": file_counts.get("NAV", 0),
            "clkCount": file_counts.get("CLK", 0),
            "sp3Count": file_counts.get("SP3", 0),
            "taskCount": len(tasks),
            "runningTaskCount": sum(1 for row in tasks if str(row.get("status") or "").upper() == "RUNNING"),
            "failedTaskCount": sum(1 for row in tasks if str(row.get("status") or "").upper() == "FAILED"),
            "resultCount": len(results),
            "reportTemplateCount": len(templates),
            "latestTaskStatusLabel": self._status_label(str((latest_task or {}).get("status") or "")),
            "stationEventCount": len(station_events),
            "regionalEventCount": len(regional_events),
            "eventCount": len(station_events) + len(regional_events),
            "risk": risk or "NORMAL",
            "riskLabel": self._risk_label(risk),
            "riskColor": self._risk_color(risk),
            "confidence": round(confidence or 0, 3),
            "confidencePercent": self._percent(confidence),
            "latestTaskId": task_id,
            "timeLabel": self._time_range_label(latest_task),
            "hint": self._hint(len(results), len(station_events), len(regional_events)),
            "basemapSource": self._workspace_basemap_source(stations),
        }
        self._workspace_payload = workspace
        self._task_id = task_id
        self._stations = stations
        self._files = files
        self._results = results
        self._templates = templates
        self._condition = condition
        self._last_analysis_config = None
        self._last_analysis_validation = None
        self.workspaceChanged.emit(workspace)
        self.stationsChanged.emit(self._station_points(stations, station_events))
        self.filesChanged.emit(self._file_rows(files))
        self.downloadRegionsChanged.emit(self._download_region_rows(""))
        self.downloadPlannerChanged.emit(self._download_planner_payload(""))
        self.downloadStationsChanged.emit(self._download_station_rows(""))
        self.downloadCandidatesChanged.emit(self._download_candidate_rows(self._download_candidates))
        self.preprocessPlannerChanged.emit(self._preprocess_plan_payload(stations))
        self.preprocessStationsChanged.emit(self._preprocess_station_rows(stations))
        self.preprocessStateChanged.emit(self._preprocess_state_initial(files, stations, condition))
        self.preprocessProductsChanged.emit(self._preprocess_product_rows(files, stations))
        self.preprocessLogsChanged.emit(self._preprocess_log_rows(condition, files, stations))
        self.tasksChanged.emit(self._task_rows(tasks))
        self.resultsChanged.emit(self._result_rows(results))
        self.resultSummaryChanged.emit(self._result_summary(results))
        self.resultMetricsChanged.emit(self._result_metric_rows(results))
        self.templatesChanged.emit(self._template_rows(templates))
        self.conditionChanged.emit(self._condition_summary(condition, files, stations))
        self.settingsChanged.emit(self._settings_summary(settings))
        self.analysisChanged.emit(self._analysis_initial("standard"))
        self.reportPreviewChanged.emit(self._report_preview_initial(results, templates))
        self.reportExportChanged.emit(self._report_export_initial())
        self.evidenceExportChanged.emit(self._evidence_export_initial())
        self.eventSummaryChanged.emit(self._event_summary_initial())
        self.dataActionChanged.emit(self._data_action_initial(files, stations))
        if results:
            preferred_result = self._preferred_spatial_result(results)
            self.selectResult(str(preferred_result.get("id") or ""))
        else:
            self.resultDetailChanged.emit(self._result_detail_empty())
            self.resultSeriesChanged.emit([])
            self.resultGridChanged.emit({})
            self.resultGridStateChanged.emit(self._result_grid_initial())
            self.resultIppChanged.emit({})
            self.resultIppStateChanged.emit(self._result_ipp_initial())
            self.resultExportChanged.emit(self._result_export_initial())
            self.resultIntermediateStateChanged.emit(self._result_intermediate_initial())
            self.resultIntermediateChanged.emit([])
        if tasks:
            selected_task_id = self._selected_run_task_id or task_id or str(tasks[0].get("id") or "")
            self.selectTask(selected_task_id)
        else:
            self._selected_run_task_id = ""
            self.taskDetailChanged.emit(self._task_detail_empty())
            self.subTasksChanged.emit([])
            self.taskLogsChanged.emit([])
            self.taskLogStateChanged.emit(self._task_log_state_initial())
            self.runActionChanged.emit(self._run_action_initial())
        self.settingsActionChanged.emit(self._settings_action_initial())
        event_cards = [
            *self._regional_event_cards(regional_events),
            *self._station_event_cards(station_events),
        ]
        self._event_lookup = {
            (str(card.get("eventType") or ""), str(card.get("eventId") or "")): dict(card.get("raw") or {})
            for card in event_cards
        }
        self.eventsChanged.emit(event_cards)
        if event_cards:
            first = event_cards[0]
            self.selectEvent(str(first.get("eventId") or ""), str(first.get("eventType") or "regional_event"))
        else:
            self._selected_event_id = ""
            self._selected_event_type = ""
            self.selectedEventChanged.emit({})
            self.evidencePackageChanged.emit(self._evidence_package_empty())
            self.evidenceRowsChanged.emit([])
            self.evidenceExportChanged.emit(self._evidence_export_initial())
            self.eventSummaryChanged.emit(self._event_summary_initial())
            self.copilotContextChanged.emit(self._copilot_panel_context())
            self.copilotActionsChanged.emit(self._copilot_default_actions())
        self.statusChanged.emit("工作区数据已刷新。")

    @Slot()
    def backToTaskCenter(self) -> None:
        self.backRequested.emit()

    @Slot()
    def openLegacyWorkspace(self) -> None:
        self.openLegacyRequested.emit("workspace")

    @Slot(str)
    def openLegacyAction(self, action: str) -> None:
        if str(action or "") == "download":
            self.workspace_context.set_download_plan(self._download_planner_payload(self._download_region_key))
        if str(action or "") == "preprocess":
            self.workspace_context.set_preprocess_plan(self._preprocess_plan_payload(self._stations))
        self.openLegacyRequested.emit(str(action or "workspace"))

    @Slot(str)
    def openPanel(self, action: str) -> None:
        action = str(action or "open")
        panel = {
            "open": "",
            "workspace": "",
            "add_data": "data:overview",
            "data": "data:overview",
            "download": "data:download",
            "preprocess": "data:preprocess",
            "run": "run",
            "issues": "run",
            "start_analysis": "analysis",
            "reanalyze": "analysis",
            "analysis": "analysis",
            "event": "event",
            "events": "event",
            "report": "report",
            "settings": "settings",
        }.get(action, action)
        if panel:
            self.panelRequested.emit(panel)
            self.statusChanged.emit(f"已打开 {self._panel_label(panel)}。")

    @staticmethod
    def _panel_label(panel: str) -> str:
        panel = str(panel or "").split(":", 1)[0]
        return {
            "data": "数据服务",
            "run": "运行中心",
            "analysis": "分析启动",
            "event": "事件研判",
            "report": "报告中心",
            "settings": "系统管理",
        }.get(panel, "功能面板")

    @Slot(str)
    def validateAnalysis(self, plan: str = "standard") -> None:
        self.analysisBusyChanged.emit(True)
        try:
            config = self._build_analysis_config(plan)
            if not config:
                self.analysisChanged.emit(self._analysis_blocked("当前任务缺少可分析数据，请先补齐 OBS 文件和测站信息。"))
                return
            response = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "分析预检失败。"
                self.analysisChanged.emit(self._analysis_blocked(message))
                return
            self._last_analysis_config = config
            self._last_analysis_validation = response.data
            payload = self._analysis_from_validation(plan, config, response.data)
            self.analysisChanged.emit(payload)
            self.statusChanged.emit("分析预检完成。")
        finally:
            self.analysisBusyChanged.emit(False)

    @Slot(str)
    def startAnalysis(self, plan: str = "standard") -> None:
        self.analysisBusyChanged.emit(True)
        try:
            config = self._last_analysis_config or self._build_analysis_config(plan)
            if not config:
                self.analysisChanged.emit(self._analysis_blocked("当前任务缺少可分析数据，请先补齐 OBS 文件和测站信息。"))
                return
            validation = self._last_analysis_validation
            if not validation:
                response = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
                if not response.success or not isinstance(response.data, dict):
                    message = response.error.message if response.error else "分析预检失败。"
                    self.analysisChanged.emit(self._analysis_blocked(message))
                    return
                validation = response.data
            can_run = bool(validation.get("canRun")) and not any(bool(item.get("blocking")) for item in validation.get("issues") or [])
            if not can_run:
                self.analysisChanged.emit(self._analysis_from_validation(plan, config, validation))
                return
            name = f"{str((self.project or {}).get('name') or '未命名任务')} · QML分析"
            created = self.bus.dispatch(channels.TASK_CREATE, {"name": name, "config": config})
            if not created.success or not isinstance(created.data, dict):
                message = created.error.message if created.error else "创建分析任务失败。"
                self.analysisChanged.emit(self._analysis_blocked(message))
                return
            task_id = str((created.data.get("task") or {}).get("id") or "")
            started = self.bus.dispatch(channels.TASK_START, {"taskId": task_id})
            if not started.success:
                message = started.error.message if started.error else "启动分析任务失败。"
                self.analysisChanged.emit(self._analysis_blocked(message))
                return
            self.analysisChanged.emit(
                {
                    "status": "running",
                    "canStart": False,
                    "title": "分析已启动",
                    "summary": f"任务 {task_id} 已进入运行队列，运行进度请在运行页查看。",
                    "metrics": self._join(config.get("metrics") or []),
                    "issues": "无阻断问题",
                    "taskId": task_id,
                }
            )
            self.statusChanged.emit("分析任务已启动。")
            QTimer.singleShot(800, self.refresh)
        finally:
            self.analysisBusyChanged.emit(False)

    @Slot()
    def previewReport(self) -> None:
        self.reportBusyChanged.emit(True)
        try:
            if not self.project:
                self.reportPreviewChanged.emit(self._report_preview_blocked("请先打开一个任务。"))
                return
            result_ids = [str(row.get("id") or "") for row in self._results if row.get("id")]
            if not result_ids:
                self.reportPreviewChanged.emit(self._report_preview_blocked("当前任务暂无可用于报告的分析结果。"))
                return
            template_id = self._report_template_id()
            response = self.bus.dispatch(
                channels.REPORT_PREVIEW,
                {
                    "projectId": str(self.project.get("id") or ""),
                    "templateId": template_id,
                    "resultIds": result_ids,
                    "options": self._report_options(),
                },
            )
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "报告预览生成失败。"
                self.reportPreviewChanged.emit(self._report_preview_blocked(message))
                return
            self.reportPreviewChanged.emit(self._report_preview_from_service(response.data))
            self.statusChanged.emit("报告预览已生成。")
        finally:
            self.reportBusyChanged.emit(False)

    @Slot()
    def exportReport(self) -> None:
        if not self.project:
            self.reportExportChanged.emit(self._report_export_blocked("请先打开一个任务。"))
            return
        result_ids = [str(row.get("id") or "") for row in self._results if row.get("id")]
        if not result_ids:
            self.reportExportChanged.emit(self._report_export_blocked("当前任务暂无可导出的分析结果。"))
            return
        default_path = self._default_report_output_path()
        output_path, _ = QFileDialog.getSaveFileName(
            None,
            "导出报告",
            str(default_path),
            "HTML 报告 (*.html);;PDF 报告 (*.pdf);;文本报告 (*.txt)",
        )
        if not output_path:
            self.reportExportChanged.emit(self._report_export_initial("已取消导出。"))
            return
        self.reportExportBusyChanged.emit(True)
        try:
            response = self.bus.dispatch(
                channels.REPORT_EXPORT,
                {
                    "projectId": str(self.project.get("id") or ""),
                    "templateId": self._report_template_id(),
                    "resultIds": result_ids,
                    "options": self._report_options(),
                    "outputPath": output_path,
                },
            )
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "报告导出失败。"
                self.reportExportChanged.emit(self._report_export_blocked(message))
                return
            exported = str(response.data.get("outputPath") or output_path)
            fmt = str(response.data.get("format") or Path(exported).suffix.lstrip(".").upper() or "REPORT")
            warning = str(response.data.get("warning") or "")
            self.reportExportChanged.emit(
                {
                    "status": "done",
                    "title": "报告已导出",
                    "summary": exported,
                    "format": fmt,
                    "warning": warning,
                }
            )
            self.statusChanged.emit("报告已导出。")
        finally:
            self.reportExportBusyChanged.emit(False)

    @Slot()
    def scanProjectFiles(self) -> None:
        if not self.project:
            self.dataActionChanged.emit(self._data_action_blocked("请先打开一个任务。"))
            return
        self.dataBusyChanged.emit(True)
        self.dataActionChanged.emit(
            {
                "status": "running",
                "title": "正在扫描项目数据",
                "summary": "正在通过现有文件扫描服务识别测站、OBS/NAV/SP3/CLK/ATX 等文件。",
                "detail": "请稍候，扫描完成后会刷新数据页和工作区。",
            }
        )
        try:
            response = self.bus.dispatch(
                channels.PROJECT_SCAN_FILES,
                {
                    "projectId": str(self.project.get("id") or ""),
                    "metrics": ["ROTI", "AATR", "IAATR", "S4C", "DIXSG", "SIGMA_PHI_F"],
                },
            )
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "项目数据扫描失败。"
                self.dataActionChanged.emit(self._data_action_blocked(message))
                return
            summary = response.data.get("summary") or {}
            self.dataActionChanged.emit(self._data_action_from_scan(summary))
            self.statusChanged.emit("项目数据扫描完成。")
            self.refresh()
        finally:
            self.dataBusyChanged.emit(False)

    @Slot()
    def refreshDataQuality(self) -> None:
        if not self.project:
            self.dataActionChanged.emit(self._data_action_blocked("请先打开一个任务。"))
            return
        project_id = str(self.project.get("id") or "")
        self.dataBusyChanged.emit(True)
        try:
            condition = self._safe_dict(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": project_id})
            files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": project_id})
            stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
            self._condition = condition
            self._files = files
            self._stations = stations
            self.conditionChanged.emit(self._condition_summary(condition, files, stations))
            self.preprocessPlannerChanged.emit(self._preprocess_plan_payload(stations))
            self.preprocessStationsChanged.emit(self._preprocess_station_rows(stations))
            self.preprocessStateChanged.emit(self._preprocess_state_initial(files, stations, condition))
            self.preprocessProductsChanged.emit(self._preprocess_product_rows(files, stations))
            self.preprocessLogsChanged.emit(self._preprocess_log_rows(condition, files, stations))
            self.dataActionChanged.emit(
                {
                    "status": "done",
                    "title": "质量检查已刷新",
                    "summary": "已重新读取数据覆盖、可用指标和科学限制说明。",
                    "detail": "本检查只读取现有 DataConditionService 结果，不修改数据或启动分析。",
                }
            )
            self.statusChanged.emit("数据质量检查已刷新。")
        finally:
            self.dataBusyChanged.emit(False)

    @Slot(str)
    def selectDownloadRegion(self, region_key: str) -> None:
        region_key = str(region_key or "")
        self._download_region_key = region_key
        self._download_candidates = []
        self.workspace_context.set_download_plan(self._download_planner_payload(region_key))
        self.downloadRegionsChanged.emit(self._download_region_rows(region_key))
        self.downloadPlannerChanged.emit(self._download_planner_payload(region_key))
        self.downloadStationsChanged.emit(self._download_station_rows(region_key))
        self.downloadCandidatesChanged.emit([])

    @Slot(str, str, bool, bool, bool, bool, bool)
    def updateDownloadPlan(
        self,
        start_date: str,
        end_date: str,
        use_obs: bool,
        use_sp3: bool,
        use_clk: bool,
        use_atx: bool,
        use_nav: bool,
    ) -> None:
        self._download_start_date = self._normalize_download_date(start_date, "2024-01-01")
        self._download_end_date = self._normalize_download_date(end_date, self._download_start_date)
        if self._download_start_date > self._download_end_date:
            self._download_end_date = self._download_start_date
        selected = []
        for enabled, product in (
            (use_obs, "OBS"),
            (use_sp3, "SP3"),
            (use_clk, "CLK"),
            (use_atx, "ATX"),
            (use_nav, "NAV"),
        ):
            if enabled:
                selected.append(product)
        self._download_products = selected or ["OBS"]
        self._download_candidates = []
        payload = self._download_planner_payload(self._download_region_key)
        self.workspace_context.set_download_plan(payload)
        self.downloadPlannerChanged.emit(payload)
        self.downloadCandidatesChanged.emit([])
        self.statusChanged.emit("下载计划已更新。")

    @Slot(str, str)
    def selectPreprocessTarget(self, station: str, system: str) -> None:
        self._preprocess_station = str(station or "").upper()
        self._preprocess_system = str(system or "GPS").upper()
        payload = self._preprocess_plan_payload(self._stations)
        self.workspace_context.set_preprocess_plan(payload)
        self.preprocessPlannerChanged.emit(payload)
        self.preprocessStationsChanged.emit(self._preprocess_station_rows(self._stations))
        self.preprocessStateChanged.emit(self._preprocess_state_initial(self._files, self._stations, self._condition))
        self.preprocessProductsChanged.emit(self._preprocess_product_rows(self._files, self._stations))
        self.preprocessLogsChanged.emit(self._preprocess_log_rows(self._condition, self._files, self._stations))
        self.runPreprocessPlan()

    @Slot()
    def executeDownloadPlan(self) -> None:
        self.queryDownloadPlan()

    @Slot()
    def queryDownloadPlan(self) -> None:
        if not self.project:
            self.dataActionChanged.emit(self._data_action_blocked("请先打开一个任务。"))
            return
        if self._data_busy:
            return
        keys = list(REGION_STATIONS.keys())
        region_key = self._download_region_key if self._download_region_key in REGION_STATIONS else (keys[0] if keys else "")
        stations = get_stations_by_region(region_key) if region_key else []
        products = list(self._download_products or ["OBS"])
        if not stations:
            self.dataActionChanged.emit(self._data_action_blocked("当前下载计划没有候选站点。"))
            return
        days = self._download_day_count(self._download_start_date, self._download_end_date)
        estimated = self._estimate_download_items(len(stations), days, products)
        if estimated > 300:
            self.dataActionChanged.emit(
                self._data_action_blocked(
                    f"当前计划候选条目约 {estimated} 个。请缩短日期范围或减少产品后再执行。"
                )
            )
            return
        try:
            start_date = datetime.strptime(self._download_start_date, "%Y-%m-%d").date()
            end_date = datetime.strptime(self._download_end_date, "%Y-%m-%d").date()
        except ValueError:
            self.dataActionChanged.emit(self._data_action_blocked("下载日期格式无效，请使用 YYYY-MM-DD。"))
            return
        settings = self._safe_dict(channels.SETTINGS_GET, {})
        earthdata_auth = earthdata_from_settings(settings)
        self._data_busy = True
        self.dataBusyChanged.emit(True)
        self.dataActionChanged.emit(
            {
                "status": "running",
                "title": "正在查询下载候选",
                "summary": f"{len(stations)} 个站点 · {self._download_start_date} ~ {self._download_end_date} · {'/'.join(products)}",
                "detail": "正在通过现有 GNSS Catalog 查询可下载文件。",
            }
        )
        self._download_catalog_thread = CatalogThread(stations, start_date, end_date, products, earthdata_auth)
        self._download_catalog_thread.progress.connect(self._on_qml_download_query_progress)
        self._download_catalog_thread.finished.connect(self._on_qml_download_query_finished)
        self._download_catalog_thread.error.connect(self._on_qml_download_error)
        self._download_catalog_thread.start()

    @Slot()
    def executePreprocessPlan(self) -> None:
        self.reviewPreprocessPlan()

    @Slot()
    def reviewPreprocessPlan(self) -> None:
        if not self.project:
            self.dataActionChanged.emit(self._data_action_blocked("请先打开一个任务。"))
            return
        payload = self._preprocess_plan_payload(self._stations)
        self.workspace_context.set_preprocess_plan(payload)
        self.preprocessPlannerChanged.emit(payload)
        self.preprocessStateChanged.emit(self._preprocess_state_reviewed(payload, self._condition))
        self.preprocessProductsChanged.emit(self._preprocess_product_rows(self._files, self._stations))
        self.preprocessLogsChanged.emit(self._preprocess_log_rows(self._condition, self._files, self._stations, reviewed=True))
        self.dataActionChanged.emit(
            {
                "status": "done",
                "title": "预处理计划已复核",
                "summary": f"{payload.get('station') or '未选择站点'} · {payload.get('system') or 'GPS'} 已写入当前 QML 上下文。",
                "detail": "本步骤只复核覆盖条件并保存预处理选择；真实 RINEX 预处理需接入后端服务或打开高级预处理。",
            }
        )
        self.refreshDataQuality()

    @Slot()
    def runPreprocessPlan(self) -> None:
        if not self.project:
            self.dataActionChanged.emit(self._data_action_blocked("请先打开一个任务。"))
            return
        if self._data_busy:
            return
        payload = self._preprocess_plan_payload(self._stations)
        self.workspace_context.set_preprocess_plan(payload)
        station = str(payload.get("station") or "")
        system = str(payload.get("system") or self._preprocess_system or "GPS")
        if not station:
            self.dataActionChanged.emit(self._data_action_blocked("请先选择一个测站。"))
            return
        self._data_busy = True
        self.dataBusyChanged.emit(True)
        self.preprocessStateChanged.emit(
            {
                "status": "running",
                "title": "正在生成真实预处理预览",
                "summary": f"{station} · {system} 正在读取 OBS 与星历。",
                "detail": "只读计算卫星方位角/高度角摘要，不写入数据库，不启动分析任务。",
                "station": station,
                "system": system,
                "realSkyAvailable": False,
                "serviceReady": True,
                "skyPoints": [],
                "skyTracks": [],
                "satCountSeries": [],
                "elevationSeries": [],
                "elevationTracks": [],
            }
        )
        self.preprocessLogsChanged.emit(
            [
                {
                    "title": "只读预处理预览启动",
                    "meta": f"{station} · {system} · 读取现有项目文件。",
                    "tag": "运行中",
                    "subtag": "只读",
                },
            ]
        )
        self.dataActionChanged.emit(
            {
                "status": "running",
                "title": "正在生成真实预处理预览",
                "summary": f"{station} · {system}",
                "detail": "正在通过服务层复用既有 RINEX 计算能力。",
            }
        )
        thread = QThread(self)
        worker = _PreprocessPreviewWorker(files=list(self._files), station=station, system=system)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_preprocess_preview_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._preprocess_thread = thread
        self._preprocess_worker = worker
        thread.start()

    def _on_preprocess_preview_finished(self, result: dict[str, Any]) -> None:
        self._data_busy = False
        self.dataBusyChanged.emit(False)
        payload = dict(result.get("payload") or {})
        ok = bool(result.get("ok"))
        if (
            str(payload.get("station") or "").upper() != str(self._selected_preprocess_station(self._stations) or "").upper()
            or str(payload.get("system") or "").upper() != str(self._preprocess_system or "GPS").upper()
        ):
            self._preprocess_thread = None
            self._preprocess_worker = None
            return
        self.preprocessStateChanged.emit(payload)
        self.preprocessLogsChanged.emit(self._preprocess_preview_log_rows(payload, ok))
        self.dataActionChanged.emit(
            {
                "status": "done" if ok and payload.get("realSkyAvailable") else "blocked",
                "title": payload.get("title") or ("真实预处理预览已完成" if ok else "真实预处理预览失败"),
                "summary": payload.get("summary") or "-",
                "detail": payload.get("detail") or "-",
            }
        )
        self.statusChanged.emit(str(payload.get("title") or "预处理预览已更新。"))
        self._preprocess_thread = None
        self._preprocess_worker = None

    def _on_qml_download_query_progress(self, message: str) -> None:
        self.dataActionChanged.emit(
            {
                "status": "running",
                "title": "正在查询下载候选",
                "summary": str(message or "正在查询候选文件。"),
                "detail": "查询完成后可在 QML 中确认是否下载。",
            }
        )

    def _on_qml_download_query_finished(self, results: dict[str, Any]) -> None:
        all_files: list[Any] = []
        for station_info in (results or {}).values():
            all_files.extend(getattr(station_info, "files", []) or [])
        self._download_candidates = sorted(
            all_files,
            key=lambda item: (str(getattr(item, "kind", "")), str(getattr(item, "station", "")), str(getattr(item, "date", ""))),
        )
        if not self._download_candidates:
            self._data_busy = False
            self.dataBusyChanged.emit(False)
            self.dataActionChanged.emit(self._data_action_blocked("未查询到可下载文件，请调整站点、日期或产品组合。"))
            self.downloadCandidatesChanged.emit([])
            return
        project_id = str((self.project or {}).get("id") or "")
        self._download_output_dir = Path("workspace") / "projects" / project_id
        self._download_output_dir.mkdir(parents=True, exist_ok=True)
        total_size = sum(int(getattr(item, "size", 0) or 0) for item in self._download_candidates)
        kind_counts: dict[str, int] = {}
        for item in self._download_candidates:
            kind = str(getattr(item, "kind", "") or "FILE").upper()
            kind_counts[kind] = kind_counts.get(kind, 0) + 1
        breakdown = " / ".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items()))
        self._data_busy = False
        self.dataBusyChanged.emit(False)
        self.dataActionChanged.emit(
            {
                "status": "download_ready",
                "title": "候选文件已就绪",
                "summary": f"已查询到 {len(self._download_candidates)} 个文件 · {self._format_bytes(total_size)}",
                "detail": f"{breakdown or '无分类'}；确认后会下载到项目目录并自动扫描导入。",
            }
        )
        self.downloadCandidatesChanged.emit(self._download_candidate_rows(self._download_candidates))

    @Slot()
    def downloadQueriedFiles(self) -> None:
        if not self.project:
            self.dataActionChanged.emit(self._data_action_blocked("请先打开一个任务。"))
            return
        if self._data_busy:
            return
        if not self._download_candidates:
            self.dataActionChanged.emit(self._data_action_blocked("请先查询候选文件。"))
            return
        project_id = str((self.project or {}).get("id") or "")
        self._download_output_dir = self._download_output_dir or (Path("workspace") / "projects" / project_id)
        self._download_output_dir.mkdir(parents=True, exist_ok=True)
        settings = self._safe_dict(channels.SETTINGS_GET, {})
        earthdata_auth = earthdata_from_settings(settings)
        self._data_busy = True
        self.dataBusyChanged.emit(True)
        self.dataActionChanged.emit(
            {
                "status": "running",
                "title": "正在下载数据",
                "summary": f"正在下载 {len(self._download_candidates)} 个候选文件。",
                "detail": "下载完成后会自动扫描导入当前项目。",
            }
        )
        self._download_thread = DownloadThread(self._download_output_dir, self._download_candidates, earthdata_auth)
        self._download_thread.progress.connect(self._on_qml_download_progress)
        self._download_thread.finished.connect(self._on_qml_download_finished)
        self._download_thread.error.connect(self._on_qml_download_error)
        self._download_thread.start()

    def _on_qml_download_progress(self, progress: Any) -> None:
        current = int(getattr(progress, "current", 0) or 0)
        total = int(getattr(progress, "total", 0) or 0)
        phase = str(getattr(progress, "phase", "") or "DOWNLOAD")
        message = str(getattr(progress, "message", "") or "正在下载")
        percent = int(current * 100 / max(total, 1)) if total else 0
        self.dataActionChanged.emit(
            {
                "status": "running",
                "title": "正在下载数据",
                "summary": f"{phase} · {percent}% · {current}/{total}",
                "detail": message,
            }
        )

    def _on_qml_download_finished(self, results: list[Any]) -> None:
        success = sum(1 for item in results if bool(getattr(item, "success", False)))
        fail = len(results) - success
        imported_count = 0
        import_error = ""
        project_id = str((self.project or {}).get("id") or "")
        output_dir = self._download_output_dir or (Path("workspace") / "projects" / project_id)
        if project_id:
            scan_rsp = self.bus.dispatch(
                channels.PROJECT_SCAN_FILES,
                {"projectId": project_id, "paths": [str((output_dir / "raw").resolve())]},
            )
            if scan_rsp.success:
                summary = (scan_rsp.data or {}).get("summary") or {}
                imported_count = int(summary.get("fileCount") or 0)
            else:
                import_error = scan_rsp.error.message if scan_rsp.error else "扫描失败"
        detail = f"成功 {success} 个，失败 {fail} 个，扫描识别 {imported_count} 个。"
        if import_error:
            detail += f" 扫描提示：{import_error}"
        self.dataActionChanged.emit(
            {
                "status": "done" if fail == 0 else "blocked",
                "title": "下载执行完成" if fail == 0 else "下载部分完成",
                "summary": str(output_dir),
                "detail": detail,
            }
        )
        self.statusChanged.emit("下载计划执行完成。")
        self._data_busy = False
        self.dataBusyChanged.emit(False)
        self.refresh()

    def _on_qml_download_error(self, error: str) -> None:
        self._data_busy = False
        self.dataBusyChanged.emit(False)
        self.dataActionChanged.emit(self._data_action_blocked(f"下载执行失败：{error}"))
        self.statusChanged.emit("预处理视图计划已更新。")

    @Slot(str)
    def selectTask(self, task_id: str) -> None:
        task_id = str(task_id or "")
        if not task_id:
            self._selected_run_task_id = ""
            self.taskDetailChanged.emit(self._task_detail_empty())
            self.subTasksChanged.emit([])
            self.taskLogsChanged.emit([])
            self.taskLogStateChanged.emit(self._task_log_state_initial())
            return
        self._selected_run_task_id = task_id
        detail = self._safe_dict(channels.TASK_GET, {"taskId": task_id})
        if not detail:
            self.taskDetailChanged.emit(self._task_detail_empty("未找到选中的运行任务。"))
            self.subTasksChanged.emit([])
            self.taskLogsChanged.emit([])
            self.taskLogStateChanged.emit(self._task_log_state_blocked("未找到选中的运行任务。"))
            return
        self.taskDetailChanged.emit(self._task_detail_payload(detail))
        self.subTasksChanged.emit(self._subtask_rows(detail.get("subTasks") or []))
        self.refreshTaskLogs(task_id)

    @Slot(str)
    def refreshTaskLogs(self, task_id: str = "") -> None:
        task_id = str(task_id or self._selected_run_task_id or self._task_id or "")
        if not task_id:
            self.taskLogsChanged.emit([])
            self.taskLogStateChanged.emit(self._task_log_state_blocked("请先选择一条运行任务。"))
            return
        response = self.bus.dispatch(channels.TASK_GET_LOGS, {"taskId": task_id})
        if not response.success or not isinstance(response.data, list):
            message = response.error.message if response.error else "运行日志读取失败。"
            self.taskLogsChanged.emit([])
            self.taskLogStateChanged.emit(self._task_log_state_blocked(message))
            return
        rows = self._task_log_rows(response.data)
        self.taskLogsChanged.emit(rows)
        self.taskLogStateChanged.emit(
            {
                "status": "ready",
                "title": "运行日志",
                "summary": f"已读取 {len(rows)} 条任务日志。",
            }
        )

    @Slot()
    def refreshRunCenter(self) -> None:
        self.runActionChanged.emit(
            {
                "status": "ready",
                "title": "运行中心已刷新",
                "summary": "已重新读取任务、子任务和运行状态。",
            }
        )
        self.refresh()

    @Slot(str)
    def pauseTask(self, task_id: str = "") -> None:
        self._run_task_action(channels.TASK_PAUSE, task_id, "暂停")

    @Slot(str)
    def resumeTask(self, task_id: str = "") -> None:
        self._run_task_action(channels.TASK_RESUME, task_id, "恢复")

    @Slot(str)
    def stopTask(self, task_id: str = "") -> None:
        self._run_task_action(channels.TASK_STOP, task_id, "停止")

    @Slot(str)
    def retryTask(self, task_id: str = "") -> None:
        self._run_task_action(channels.TASK_RETRY, task_id, "重试")

    @Slot(str)
    def deleteTask(self, task_id: str = "") -> None:
        self._run_task_action(channels.TASK_DELETE, task_id, "删除")

    @Slot(str)
    def selectResult(self, result_id: str) -> None:
        result_id = str(result_id or "")
        result = next((row for row in self._results if str(row.get("id") or "") == result_id), None)
        if not result:
            self._selected_result_id = ""
            self.resultDetailChanged.emit(self._result_detail_empty("未找到选中的结果。"))
            self.resultSeriesChanged.emit([])
            self.resultGridChanged.emit({})
            self.resultGridStateChanged.emit(self._result_grid_blocked("未找到选中的结果。"))
            self.resultIppChanged.emit({})
            self.resultIppStateChanged.emit(self._result_ipp_blocked("未找到选中的结果。"))
            self.resultExportChanged.emit(self._result_export_blocked("未找到选中的结果。"))
            self.resultIntermediateChanged.emit([])
            self.resultIntermediateStateChanged.emit(self._result_intermediate_blocked("未找到选中的结果。"))
            return
        self._selected_result_id = result_id
        self.resultBusyChanged.emit(True)
        self.resultDetailChanged.emit(self._result_detail_payload(result, "正在读取曲线预览..."))
        self.resultExportChanged.emit(self._result_export_ready(result))
        self.refreshResultIntermediate(result_id)
        self.refreshResultGrid(result_id)
        try:
            response = self.bus.dispatch(
                channels.RESULT_GET_SERIES,
                {"projectId": str((self.project or {}).get("id") or ""), "resultId": result_id},
            )
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "当前结果没有可预览时序。"
                self.resultDetailChanged.emit(self._result_detail_payload(result, message))
                self.resultSeriesChanged.emit([])
                self.resultIppChanged.emit({})
                self.resultIppStateChanged.emit(self._result_ipp_blocked("未能读取 IPP 点位：曲线数据不可用。"))
                return
            values = self._sample_series_values(response.data.get("values"), response.data.get("time"))
            series_meta = self._result_series_meta(response.data.get("values"), response.data.get("time"))
            ipp_payload = self._result_ipp_payload(response.data, result)
            if ipp_payload.get("valid"):
                self.resultIppChanged.emit(ipp_payload)
                self.resultIppStateChanged.emit(
                    {
                        "status": "ready",
                        "title": "IPP 覆盖点",
                        "summary": (
                            f"当前显示 {ipp_payload.get('displayCount') or 0} 个已保存 IPP 点。"
                            + (" 已抽样显示。" if ipp_payload.get("sampled") else "")
                        ),
                    }
                )
            else:
                self.resultIppChanged.emit({})
                self.resultIppStateChanged.emit(self._result_ipp_blocked(ipp_payload.get("message") or "当前结果未保存 IPP 点位。"))
            is_dixsg = self._is_dixsg_result(result)
            if is_dixsg and not self._selected_result_grid_available:
                self.resultGridChanged.emit({})
                self.resultGridStateChanged.emit(
                    self._result_grid_blocked("当前任务未找到可读取的 DIXSG grid，不使用站点插值替代真实网格。")
                )
            if not values:
                self.resultDetailChanged.emit(
                    self._result_detail_payload(result, "服务返回了曲线数据，但没有可绘制的有效数值样本。")
                )
                self.resultSeriesChanged.emit([])
                return
            event_range = self._selected_event_series_range(response.data.get("time"))
            series_meta.update(event_range)
            self.resultDetailChanged.emit(
                self._result_detail_payload(
                    result,
                    f"已加载 {response.data.get('seriesLength') or len(values)} 个时序样本。",
                    series_meta=series_meta,
                )
            )
            self.resultSeriesChanged.emit(values)
            self.statusChanged.emit("结果曲线预览已加载。")
        finally:
            self.resultBusyChanged.emit(False)

    @Slot(str)
    def refreshResultIntermediate(self, result_id: str = "") -> None:
        result_id = str(result_id or self._selected_result_id or "")
        result = next((row for row in self._results if str(row.get("id") or "") == result_id), None)
        if not self.project or not self._task_id or not result:
            self.resultIntermediateChanged.emit([])
            self.resultIntermediateStateChanged.emit(self._result_intermediate_blocked("请先选择一个分析结果。"))
            return
        response = self.bus.dispatch(
            channels.RESULT_GET_INTERMEDIATE,
            {
                "projectId": str(self.project.get("id") or ""),
                "taskId": self._task_id,
                "stepKey": str(result.get("metric") or ""),
            },
        )
        if not response.success or not isinstance(response.data, dict):
            message = response.error.message if response.error else "中间产物读取失败。"
            self.resultIntermediateChanged.emit([])
            self.resultIntermediateStateChanged.emit(self._result_intermediate_blocked(message))
            return
        files = response.data.get("files") or []
        step = str(response.data.get("step") or result.get("metric") or "")
        rows = self._intermediate_rows(files, step)
        self.resultIntermediateChanged.emit(rows)
        self.resultIntermediateStateChanged.emit(
            {
                "status": "ready",
                "title": "中间产物",
                "summary": response.data.get("note") or f"已读取 {len(rows)} 个 {step or '当前步骤'} 中间产物。",
            }
        )

    @Slot(str)
    def refreshResultGrid(self, result_id: str = "") -> None:
        result_id = str(result_id or self._selected_result_id or "")
        result = next((row for row in self._results if str(row.get("id") or "") == result_id), None)
        self._selected_result_grid_available = False
        if not self.project or not result:
            self.resultGridChanged.emit({})
            self.resultGridStateChanged.emit(self._result_grid_blocked("请先选择一个分析结果。"))
            return
        if not self._is_dixsg_result(result):
            response = self.bus.dispatch(
                channels.RESULT_GET_REGIONAL_GRID,
                {
                    "projectId": str(self.project.get("id") or ""),
                    "resultId": result_id,
                    "stations": self._stations,
                },
            )
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "当前结果未提供可分箱的 IPP 区域栅格。"
                self.resultGridChanged.emit({})
                self.resultGridStateChanged.emit(self._result_grid_blocked(message))
                return
            payload = self._result_grid_payload(response.data, result)
            if not payload.get("valid"):
                self.resultGridChanged.emit({})
                self.resultGridStateChanged.emit(self._result_grid_blocked(payload.get("message") or "当前区域栅格不可绘制。"))
                return
            self._selected_result_grid_available = True
            self.resultGridChanged.emit(payload)
            self.resultGridStateChanged.emit(
                {
                    "status": "ready",
                    "title": f"{payload.get('metric') or '指标'} 区域栅格",
                    "summary": (
                        f"{payload.get('metric') or '指标'} · {payload.get('aggregation') or 'IPP 分箱'}"
                        f" · 有效格元 {payload.get('validCount') or 0} 个。"
                    ),
                }
            )
            return
        message = "当前结果未提供网格空间分布。"
        for candidate in self._grid_candidate_results(result):
            candidate_id = str(candidate.get("id") or "")
            if not candidate_id:
                continue
            response = self.bus.dispatch(
                channels.RESULT_GET_GRID,
                {
                    "projectId": str(self.project.get("id") or ""),
                    "resultId": candidate_id,
                },
            )
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else message
                continue
            payload = self._result_grid_payload(response.data, candidate)
            if not payload.get("valid"):
                message = str(payload.get("message") or "当前网格数据不可绘制。")
                continue
            if candidate_id != result_id:
                payload["sourceResultId"] = candidate_id
                payload["sourceLabel"] = self._grid_source_label(candidate)
            self._selected_result_grid_available = True
            self.resultGridChanged.emit(payload)
            source_note = f" · 来源 {payload.get('sourceLabel')}" if payload.get("sourceLabel") else ""
            self.resultGridStateChanged.emit(
                {
                    "status": "ready",
                    "title": "DIXSG 网格空间分布" if self._is_dixsg_result(candidate) else "网格空间分布",
                    "summary": (
                        f"{payload.get('metric') or '指标'} · {payload.get('aggregation') or '网格'}"
                        f" · 有效格元 {payload.get('validCount') or 0} 个{source_note}。"
                    ),
                }
            )
            return
        self.resultGridChanged.emit({})
        self.resultGridStateChanged.emit(self._result_grid_blocked(message))

    @Slot()
    def exportSelectedResult(self) -> None:
        result = next((row for row in self._results if str(row.get("id") or "") == self._selected_result_id), None)
        if not result and self._results:
            result = self._preferred_spatial_result(self._results)
            self._selected_result_id = str(result.get("id") or "")
        if not self.project or not result:
            self.resultExportChanged.emit(self._result_export_blocked("请先选择一个可导出的成果结果。"))
            return
        default_path = self._default_result_export_path(result)
        output_path, _ = QFileDialog.getSaveFileName(
            None,
            "导出成果结果",
            str(default_path),
            "Parquet (*.parquet);;JSON (*.json);;NumPy NPZ (*.npz);;MATLAB MAT (*.mat)",
        )
        if not output_path:
            self.resultExportChanged.emit(self._result_export_ready(result, "已取消导出。"))
            return
        self.resultExportBusyChanged.emit(True)
        try:
            response = self.bus.dispatch(
                channels.RESULT_EXPORT,
                {
                    "projectId": str(self.project.get("id") or ""),
                    "resultId": str(result.get("id") or ""),
                    "outputPath": output_path,
                },
            )
            if not response.success:
                message = response.error.message if response.error else "成果导出失败。"
                self.resultExportChanged.emit(self._result_export_blocked(message))
                return
            exported = str((response.data or {}).get("outputPath") or output_path)
            self.resultExportChanged.emit(
                {
                    "status": "done",
                    "title": "成果已导出",
                    "summary": exported,
                    "format": Path(exported).suffix.lstrip(".").upper() or "RESULT",
                }
            )
            self.statusChanged.emit("成果结果已导出。")
        finally:
            self.resultExportBusyChanged.emit(False)

    @Slot(str, bool, str, bool, str, str, str, str, str)
    def saveSettings(
        self,
        output_path: str,
        nav_enabled: bool,
        download_mode: str,
        agent_enabled: bool,
        provider: str,
        base_url: str,
        model: str,
        api_key: str,
        timeout_text: str,
    ) -> None:
        self.saveSettingsPayload(
            {
                "defaultOutputPath": output_path,
                "enableNavDegradedMode": nav_enabled,
                "download": {"preferredMode": download_mode},
                "agent": {
                    "enabled": agent_enabled,
                    "provider": provider,
                    "base_url": base_url,
                    "model": model,
                    "api_key": api_key,
                    "timeout_sec": timeout_text,
                },
            }
        )

    @Slot("QVariant")
    def saveSettingsPayload(self, payload: Any) -> None:
        self.settingsBusyChanged.emit(True)
        try:
            current = self._safe_dict(channels.SETTINGS_GET, {})
            converted = self._qml_to_python(payload)
            incoming = converted if isinstance(converted, dict) else {}
            update_payload = self._settings_payload_from_qml(incoming, current)
            response = self.bus.dispatch(channels.SETTINGS_UPDATE, update_payload)
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "保存设置失败。"
                self.settingsActionChanged.emit(self._settings_action_blocked(message))
                return
            summary = self._settings_summary(response.data)
            self.settingsChanged.emit(summary)
            self.settingsActionChanged.emit(
                {
                    "status": "done",
                    "title": "设置已保存",
                    "summary": "常用设置已通过现有 SettingsService 写入，复杂阈值和算法参数未被 QML 修改。",
                }
            )
            self.statusChanged.emit("设置已保存。")
        finally:
            self.settingsBusyChanged.emit(False)

    @Slot()
    def resetSettingsToDefaults(self) -> None:
        self.settingsBusyChanged.emit(True)
        try:
            response = self.bus.dispatch(channels.SETTINGS_GET_DEFAULTS, {})
            if not response.success or not isinstance(response.data, dict):
                message = response.error.message if response.error else "读取默认设置失败。"
                self.settingsActionChanged.emit(self._settings_action_blocked(message))
                return
            update_rsp = self.bus.dispatch(channels.SETTINGS_UPDATE, response.data)
            if not update_rsp.success or not isinstance(update_rsp.data, dict):
                message = update_rsp.error.message if update_rsp.error else "恢复默认设置失败。"
                self.settingsActionChanged.emit(self._settings_action_blocked(message))
                return
            summary = self._settings_summary(update_rsp.data)
            self.settingsChanged.emit(summary)
            self.settingsActionChanged.emit(
                {
                    "status": "done",
                    "title": "默认设置已载入",
                    "summary": "已按默认配置覆盖常用设置；未修改数据库结构或任务数据。",
                }
            )
            self.statusChanged.emit("默认设置已载入。")
        finally:
            self.settingsBusyChanged.emit(False)

    @Slot(str, str)
    def selectEvent(self, event_id: str, event_type: str = "regional_event") -> None:
        event_id = str(event_id or "")
        event_type = str(event_type or "regional_event")
        self._selected_event_id = event_id
        self._selected_event_type = event_type
        raw_event = self._event_lookup.get((event_type, event_id), {})
        self.workspace_context.set_event(event_id or None)
        payload = self._selected_event_payload(raw_event, event_type)
        self.selectedEventChanged.emit(payload)
        evidence_package = self._selected_evidence_package()
        if evidence_package:
            self.evidencePackageChanged.emit(self._evidence_package_summary(evidence_package))
            self.evidenceRowsChanged.emit(self._evidence_rows_for_qml(evidence_package.get("evidence") or []))
            self.evidenceExportChanged.emit(self._evidence_export_ready(evidence_package))
            self.eventSummaryChanged.emit(self._event_summary_from_package(evidence_package))
        else:
            self.evidencePackageChanged.emit(self._evidence_package_empty())
            self.evidenceRowsChanged.emit([])
            self.evidenceExportChanged.emit(self._evidence_export_blocked("当前事件暂无可导出的 Evidence Package。"))
            self.eventSummaryChanged.emit(self._event_summary_blocked("当前事件暂无可用于生成摘要的 Evidence Package。"))
        self.copilotReset.emit()
        self.copilotContextChanged.emit(self._copilot_panel_context(payload))
        self.copilotActionsChanged.emit(self._copilot_default_actions())
        if event_id:
            self.copilotMessageAdded.emit(
                "assistant",
                f"已选中{payload.get('title') or '事件'}。我可以基于当前 Evidence Package 做只读解释，不参与事件判定。",
            )

    @Slot()
    def previewEventSummary(self) -> None:
        self.eventSummaryBusyChanged.emit(True)
        try:
            package = self._selected_evidence_package()
            if not package:
                self.eventSummaryChanged.emit(self._event_summary_blocked("请先选择一个可生成证据包的事件。"))
                return
            self.eventSummaryChanged.emit(self._event_summary_from_package(package))
            self.statusChanged.emit("事件摘要预览已生成。")
        finally:
            self.eventSummaryBusyChanged.emit(False)

    @Slot()
    def copyEventSummary(self) -> None:
        package = self._selected_evidence_package()
        if not package:
            self.eventSummaryChanged.emit(self._event_summary_blocked("请先选择一个可复制摘要的事件。"))
            return
        summary = self._event_summary_from_package(package)
        QGuiApplication.clipboard().setText(str(summary.get("text") or ""))
        self.eventSummaryChanged.emit(
            {
                **summary,
                "status": "copied",
                "title": "事件摘要已复制",
                "summary": "摘要文本已复制到剪贴板，可用于汇报或报告草稿。",
            }
        )
        self.statusChanged.emit("事件摘要已复制。")

    @Slot()
    def exportEvidencePackage(self) -> None:
        package = self._selected_evidence_package()
        if not package:
            self.evidenceExportChanged.emit(self._evidence_export_blocked("请先选择一个可生成证据包的事件。"))
            return
        default_path = self._default_evidence_export_path(package)
        output_path, _ = QFileDialog.getSaveFileName(
            None,
            "导出 Evidence Package",
            str(default_path),
            "JSON 文件 (*.json)",
        )
        if not output_path:
            self.evidenceExportChanged.emit(self._evidence_export_ready(package, "已取消导出。"))
            return
        self.evidenceExportBusyChanged.emit(True)
        try:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            Path(output_path).write_text(
                json.dumps(package, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            self.evidenceExportChanged.emit(
                {
                    "status": "done",
                    "title": "证据包已导出",
                    "summary": str(output_path),
                    "format": "JSON",
                }
            )
            self.statusChanged.emit("Evidence Package 已导出。")
        except OSError as exc:
            self.evidenceExportChanged.emit(self._evidence_export_blocked(f"证据包导出失败：{exc}"))
        finally:
            self.evidenceExportBusyChanged.emit(False)

    @Slot(str)
    def askCopilot(self, question: str) -> None:
        question = " ".join(str(question or "").split())
        if not question:
            return
        if self._copilot_cloud_thread is not None:
            self.copilotMessageAdded.emit("assistant", "上一条云端增强回答仍在生成中，请稍后再试。")
            return
        self.copilotMessageAdded.emit("user", question)
        self.copilotBusyChanged.emit(True)
        try:
            ui_context = self._copilot_ui_context()
            evidence_package = self._selected_evidence_package()
            response = self._orchestrator.answer(
                CopilotRequest(
                    question=question,
                    ui_context=ui_context,
                    evidence_package=evidence_package,
                    allow_cloud=False,
                    allow_unreviewed_knowledge=False,
                )
            )
            if self._start_copilot_cloud_enhancement(question, response, ui_context, evidence_package):
                self.copilotMessageAdded.emit("status", "正在生成云端 AI 研判...")
                return
        except Exception as exc:  # noqa: BLE001
            self.copilotMessageAdded.emit("assistant", f"本次研判解释生成失败：{exc}")
            self.copilotActionsChanged.emit(self._copilot_default_actions())
        finally:
            if self._copilot_cloud_thread is None:
                self.copilotBusyChanged.emit(False)

    @Slot(str)
    def performCopilotAction(self, action_id: str) -> None:
        action_id = str(action_id or "")
        if action_id in {"workspace.evidence.open_table", "workspace.evidence.open_package", "workspace.evidence_package.open"}:
            self.openPanel("event")
            self.statusChanged.emit("已切换到事件证据链。")
            return
        if action_id == "workspace.evidence.open_chart":
            self.openPanel("report")
            self.statusChanged.emit("已切换到成果曲线预览。")
            return
        if action_id == "workspace.report.open":
            self.openPanel("report")
            self.statusChanged.emit("已切换到报告与成果。")
            return
        if action_id == "workspace.layer.switch":
            self.openPanel("event")
            self.statusChanged.emit("已保持在态势图层视图，请在左侧图层控制中复核。")
            return
        if action_id == "workspace.analysis.reanalysis_dialog":
            self.openPanel("start_analysis")
            self.statusChanged.emit("已切换到分析启动向导。")
            return
        if action_id == "workspace.data.manage":
            self.openPanel("data:files")
            self.statusChanged.emit("已切换到数据文件清单。")
            return
        if action_id == "workspace.data.download":
            self.openPanel("data:download")
            self.statusChanged.emit("已切换到下载计划。")
            return
        if action_id == "workspace.event.summary":
            self.previewEventSummary()
            self.openPanel("event")
            self.statusChanged.emit("已生成事件摘要预览。")
            return
        if action_id == "workspace.interpretation.open":
            self.askCopilot("基于当前证据包给出事件的证据约束解读")
            return
        self.statusChanged.emit("该 Copilot 建议动作当前仅作为只读提示展示。")

    def _start_copilot_cloud_enhancement(
        self,
        question: str,
        response: Any,
        ui_context: dict[str, Any],
        evidence_package: dict[str, Any] | None,
    ) -> bool:
        settings = self._safe_dict(channels.SETTINGS_GET, {})
        agent_config = agent_config_from_settings(settings)
        if ExternalAgentAdapter.from_config(agent_config) is None:
            self.copilotMessageAdded.emit(
                "assistant",
                "云端 AI 研判尚不可用。请在设置中启用受控 Agent，并确认 API Key、Base URL 和模型名称已配置。",
            )
            return False
        thread = QThread(self)
        worker = _CopilotNaturalWorker(
            question=question,
            local_response=response,
            ui_context=ui_context,
            evidence_package=evidence_package,
            agent_config=agent_config,
            knowledge_base=getattr(self._orchestrator, "knowledge_base", None),
        )
        self._copilot_cloud_thread = thread
        self._copilot_cloud_worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_copilot_cloud_result)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_copilot_cloud_worker_refs)
        thread.start()
        return True

    @Slot(dict)
    def _on_copilot_cloud_result(self, payload: dict[str, Any]) -> None:
        natural = payload.get("natural_response") if isinstance(payload, dict) else None
        reason = str((payload or {}).get("fallback_reason") or "") if isinstance(payload, dict) else ""
        if isinstance(natural, dict) and str(natural.get("message") or "").strip():
            self.copilotMessageAdded.emit("cloud", self._copilot_natural_answer_text(natural))
            self.copilotActionsChanged.emit(self._copilot_action_rows(natural.get("actions") or []))
        else:
            clean_reason = (reason or "云端自然回答不可用，请稍后重试。").replace("，已保留本地回答", "").replace("已保留本地回答", "请稍后重试")
            self.copilotMessageAdded.emit("assistant", clean_reason)
        self.copilotBusyChanged.emit(False)

    @Slot()
    def _clear_copilot_cloud_worker_refs(self) -> None:
        self._copilot_cloud_thread = None
        self._copilot_cloud_worker = None

    def _safe_list(self, channel: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        response = self.bus.dispatch(channel, payload)
        return response.data if response.success and isinstance(response.data, list) else []

    def _safe_dict(self, channel: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.bus.dispatch(channel, payload)
        return response.data if response.success and isinstance(response.data, dict) else {}

    @staticmethod
    def _analysis_empty() -> dict[str, Any]:
        return {
            "status": "empty",
            "canStart": False,
            "title": "未打开任务",
            "summary": "请先从任务中心打开一个项目。",
            "metrics": "-",
            "issues": "-",
            "taskId": "",
        }

    @staticmethod
    def _analysis_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "canStart": False,
            "title": "暂不可启动",
            "summary": str(message or "分析预检未通过。"),
            "metrics": "-",
            "issues": str(message or "存在阻断问题。"),
            "taskId": "",
        }

    def _analysis_initial(self, plan: str) -> dict[str, Any]:
        config = self._build_analysis_config(plan)
        if not config:
            return self._analysis_blocked("当前任务缺少可分析数据，请先补齐 OBS 文件和测站信息。")
        return {
            "status": "ready",
            "canStart": False,
            "title": "等待预检",
            "summary": f"将按 {len(config.get('station_ids') or [])} 个站点、{len(config.get('metrics') or [])} 个指标创建分析任务。",
            "metrics": self._join(config.get("metrics") or []),
            "issues": "请先执行预检。",
            "taskId": "",
        }

    def _analysis_from_validation(self, plan: str, config: dict[str, Any], validation: dict[str, Any]) -> dict[str, Any]:
        issues = validation.get("issues") or []
        blocking = [item for item in issues if bool(item.get("blocking"))]
        warnings = [item for item in issues if not bool(item.get("blocking"))]
        can_start = bool(validation.get("canRun")) and not blocking
        notes = [self._issue_text(item) for item in (blocking or warnings)[:5]]
        if not notes:
            notes = self._metric_notes(config.get("metrics") or [])
        status = "passed" if can_start else "blocked"
        title = "预检通过" if can_start else "预检未通过"
        summary = (
            f"{len(config.get('station_ids') or [])} 个站点，"
            f"{len(config.get('metrics') or [])} 个指标，"
            f"{self._plan_label(plan)}。"
        )
        return {
            "status": status,
            "canStart": can_start,
            "title": title,
            "summary": summary,
            "metrics": self._join(config.get("metrics") or []),
            "issues": "；".join(self._dedupe(notes[:6])) or "无阻断问题",
            "taskId": "",
        }

    @staticmethod
    def _report_preview_empty() -> dict[str, Any]:
        return {
            "status": "empty",
            "title": "未打开任务",
            "summary": "请先打开任务后再生成报告预览。",
            "resultCount": "0",
            "metrics": "-",
            "risk": "-",
            "confidence": "-",
            "template": "-",
            "templateCount": "0",
            "eventCount": "0",
            "source": "无任务",
            "formats": "HTML / PDF / TXT",
            "cards": [],
        }

    @staticmethod
    def _report_preview_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "暂不可预览",
            "summary": str(message or "当前缺少报告预览所需数据。"),
            "resultCount": "0",
            "metrics": "-",
            "risk": "-",
            "confidence": "-",
            "template": "-",
            "templateCount": "0",
            "eventCount": "0",
            "source": "报告预览不可用",
            "formats": "HTML / PDF / TXT",
            "cards": [],
        }

    def _report_preview_initial(self, results: list[dict[str, Any]], templates: list[dict[str, Any]]) -> dict[str, Any]:
        if not results:
            return self._report_preview_blocked("当前任务暂无可用于报告的分析结果。")
        metric_rows = self._result_metric_rows(results)
        metrics = " / ".join(str(row.get("label") or "") for row in metric_rows[:8] if row.get("label")) or "-"
        template = templates[0] if templates else {"name": "Default Report Template"}
        return {
            "status": "ready",
            "title": "等待生成预览",
            "summary": "将基于当前任务结果、站点事件、区域事件和证据约束生成报告预览。",
            "resultCount": str(len(results)),
            "metrics": metrics,
            "risk": self._workspace_payload.get("riskLabel") or "-",
            "confidence": self._workspace_payload.get("confidencePercent") or "-",
            "template": str(template.get("name") or template.get("id") or "报告模板"),
            "templateCount": str(len(templates)),
            "eventCount": str(self._workspace_payload.get("eventCount") or 0),
            "source": "当前任务结果 / 风险事件 / 证据约束",
            "formats": "HTML / PDF / TXT",
            "cards": self._report_card_rows(results[:4]),
        }

    def _report_preview_from_service(self, data: dict[str, Any]) -> dict[str, Any]:
        summary = data.get("summary") or {}
        regional = data.get("regionalRiskSummary") or {}
        cards = data.get("resultCards") or []
        metrics_breakdown = summary.get("metricsBreakdown") or {}
        metrics = " / ".join(f"{key}×{value}" for key, value in list(metrics_breakdown.items())[:8]) or "-"
        confidence = self._percent(regional.get("averageConfidence")) if regional.get("averageConfidence") is not None else "-"
        risk = self._risk_label(regional.get("highestRiskLevel") or self._workspace_payload.get("risk") or "")
        return {
            "status": "ready",
            "title": "报告预览已生成",
            "summary": "预览已基于当前仓库结果生成，导出时复用现有报告服务。",
            "resultCount": str(summary.get("resultCount") or 0),
            "metrics": metrics,
            "risk": risk,
            "confidence": confidence,
            "template": str(data.get("templateName") or data.get("templateId") or "报告模板"),
            "templateCount": str(self._workspace_payload.get("reportTemplateCount") or 0),
            "eventCount": str(self._workspace_payload.get("eventCount") or 0),
            "source": "REPORT_PREVIEW 服务返回",
            "formats": "HTML / PDF / TXT",
            "cards": self._report_card_rows(cards[:4]),
        }

    @staticmethod
    def _report_export_initial(message: str = "选择导出格式和路径后，可生成 HTML/PDF/TXT 报告。") -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "等待导出",
            "summary": message,
            "format": "-",
            "warning": "",
        }

    @staticmethod
    def _report_export_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "暂不可导出",
            "summary": str(message or "报告导出失败。"),
            "format": "-",
            "warning": "",
        }

    @staticmethod
    def _report_card_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in rows:
            output.append(
                {
                    "title": str(row.get("metric") or row.get("title") or "结果"),
                    "meta": str(row.get("station") or row.get("station_id") or row.get("system") or "-"),
                    "tag": str(row.get("riskLabel") or row.get("risk") or row.get("chainLevel") or "结果"),
                    "subtag": str(row.get("summary") or row.get("note") or ""),
                }
            )
        return output

    def _settings_payload_from_qml(self, incoming: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
        current_algo = dict(current.get("defaultAlgorithmConfig") or {})
        current_download = dict(current.get("download") or {})
        current_earthdata = dict(current_download.get("earthdata") or {})
        current_agent = dict(current.get("agent") or {})

        algo_in = dict(incoming.get("defaultAlgorithmConfig") or {})
        dixsg_in = dict(algo_in.get("dixsgConfig") or {})
        cs_in = dict(algo_in.get("cycleSlipConfig") or {})
        download_in = dict(incoming.get("download") or {})
        earthdata_in = dict(download_in.get("earthdata") or {})
        agent_in = dict(incoming.get("agent") or {})

        threshold_text = str(incoming.get("thresholdPresetsText") or "").strip()
        if threshold_text:
            threshold_presets = json.loads(threshold_text)
        else:
            threshold_presets = current.get("thresholdPresets") or {}

        earthdata_password = str(earthdata_in.get("password") or "")
        earthdata = {
            "enabled": bool(earthdata_in.get("enabled", current_earthdata.get("enabled", False))),
            "username": str(earthdata_in.get("username", current_earthdata.get("username", "")) or "").strip(),
        }
        if earthdata_password.strip():
            earthdata["password"] = earthdata_password
        elif current_earthdata.get("password"):
            earthdata["password"] = current_earthdata.get("password")

        api_key = str(agent_in.get("api_key") or agent_in.get("apiKey") or "")
        agent = {
            "enabled": bool(agent_in.get("enabled", current_agent.get("enabled", False))),
            "provider": str(agent_in.get("provider") or current_agent.get("provider") or "DeepSeek").strip() or "DeepSeek",
            "base_url": str(agent_in.get("base_url") or agent_in.get("baseUrl") or current_agent.get("base_url") or "https://api.deepseek.com").strip() or "https://api.deepseek.com",
            "model": str(agent_in.get("model") or current_agent.get("model") or "deepseek-v4-flash").strip() or "deepseek-v4-flash",
            "timeout_sec": self._int_setting(agent_in.get("timeout_sec") or agent_in.get("timeoutSec"), current_agent.get("timeout_sec") or 10),
        }
        agent["baseUrl"] = agent["base_url"]
        agent["timeoutSec"] = agent["timeout_sec"]
        if api_key.strip():
            agent["api_key"] = api_key.strip()
            agent["apiKey"] = api_key.strip()
        elif current_agent.get("api_key") or current_agent.get("apiKey"):
            saved_key = current_agent.get("api_key") or current_agent.get("apiKey")
            agent["api_key"] = saved_key
            agent["apiKey"] = saved_key

        return {
            "defaultOutputPath": str(incoming.get("defaultOutputPath") or current.get("defaultOutputPath") or "workspace/outputs").strip() or "workspace/outputs",
            "enableNavDegradedMode": bool(incoming.get("enableNavDegradedMode", current.get("enableNavDegradedMode", False))),
            "enableNonGpsSigmaPhiF": bool(incoming.get("enableNonGpsSigmaPhiF", current.get("enableNonGpsSigmaPhiF", False))),
            "rinexApproxSigmaPhiFPolicy": str(incoming.get("rinexApproxSigmaPhiFPolicy") or current.get("rinexApproxSigmaPhiFPolicy") or "WARNING").upper(),
            "defaultAlgorithmConfig": {
                "cutoffElevationDeg": self._float_setting(algo_in.get("cutoffElevationDeg"), current_algo.get("cutoffElevationDeg", 30)),
                "minArcEpochs": self._int_setting(algo_in.get("minArcEpochs"), current_algo.get("minArcEpochs", 10)),
                "rotiWindowMin": self._int_setting(algo_in.get("rotiWindowMin"), current_algo.get("rotiWindowMin", 5)),
                "sigmaPhiFWindowMin": self._int_setting(algo_in.get("sigmaPhiFWindowMin"), current_algo.get("sigmaPhiFWindowMin", 5)),
                "butterworthOrder": self._int_setting(algo_in.get("butterworthOrder"), current_algo.get("butterworthOrder", 6)),
                "butterworthLowHz": self._float_setting(algo_in.get("butterworthLowHz"), current_algo.get("butterworthLowHz", 0.001)),
                "butterworthHighHz": self._float_setting(algo_in.get("butterworthHighHz"), current_algo.get("butterworthHighHz", 0.015)),
                "dixsgConfig": {
                    "sensitivityLevels": self._int_setting(dixsg_in.get("sensitivityLevels"), 8),
                    "sensitivityFirst": self._float_setting(dixsg_in.get("sensitivityFirst"), 50),
                    "sensitivityStep": self._float_setting(dixsg_in.get("sensitivityStep"), 50),
                    "maxDistanceKm": self._float_setting(dixsg_in.get("maxDistanceKm"), 1000),
                    "gridSizeDeg": self._float_setting(dixsg_in.get("gridSizeDeg"), 1.0),
                    "latRange": self._range_setting(dixsg_in.get("latRange"), [-90, 90]),
                    "lonRange": self._range_setting(dixsg_in.get("lonRange"), [-180, 180]),
                },
                "cycleSlipConfig": {
                    "windowSize": self._int_setting(cs_in.get("windowSize"), 30),
                    "gfThresholdFactor": self._float_setting(cs_in.get("gfThresholdFactor"), 4.0),
                    "hmwThresholdFactor": self._float_setting(cs_in.get("hmwThresholdFactor"), 5.0),
                    "minObsForStats": self._int_setting(cs_in.get("minObsForStats"), 5),
                },
            },
            "thresholdPresets": threshold_presets,
            "download": {
                "preferredMode": str(download_in.get("preferredMode") or current_download.get("preferredMode") or "PUBLIC_FAST"),
                "earthdata": earthdata,
            },
            "agent": agent,
        }

    @classmethod
    def _qml_to_python(cls, value: Any) -> Any:
        if hasattr(value, "toVariant"):
            value = value.toVariant()
        if isinstance(value, dict):
            return {str(key): cls._qml_to_python(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [cls._qml_to_python(item) for item in value]
        return value

    @staticmethod
    def _float_setting(value: Any, fallback: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return float(fallback)

    @staticmethod
    def _int_setting(value: Any, fallback: Any) -> int:
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return int(float(fallback))

    @classmethod
    def _range_setting(cls, value: Any, fallback: list[float]) -> list[float]:
        if isinstance(value, str):
            parts = [item.strip() for item in value.split(",")]
        elif isinstance(value, (list, tuple)):
            parts = list(value)
        else:
            parts = []
        if len(parts) != 2:
            return fallback
        return [cls._float_setting(parts[0], fallback[0]), cls._float_setting(parts[1], fallback[1])]

    def _report_template_id(self) -> str:
        if self._templates:
            return str(self._templates[0].get("id") or "default_template")
        return "default_template"

    def _report_options(self) -> dict[str, Any]:
        name = str((self.project or {}).get("name") or "未命名任务")
        return {
            "title": f"{name} 电离层扰动分析报告",
            "includeStats": True,
            "includeParameterSnapshot": True,
            "includeParams": True,
            "workspaceReport": True,
            "taskId": self._task_id or None,
            "taskName": name,
            "includeEvidenceInterpretation": False,
        }

    def _default_report_output_path(self) -> Path:
        name = self._safe_filename(str((self.project or {}).get("name") or "isd_report"))
        settings = self._safe_dict(channels.SETTINGS_GET, {})
        root = Path(str(settings.get("defaultOutputPath") or "workspace/outputs"))
        return root / f"{name}_report.html"

    @staticmethod
    def _safe_filename(value: str) -> str:
        text = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in value.strip())
        return text.strip("_") or "isd_report"

    @staticmethod
    def _data_action_empty() -> dict[str, Any]:
        return {
            "status": "empty",
            "title": "未打开任务",
            "summary": "请先从任务中心打开一个项目。",
            "detail": "-",
        }

    @staticmethod
    def _data_action_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "数据操作未完成",
            "summary": str(message or "当前数据操作失败。"),
            "detail": "请检查项目目录、文件权限和数据格式后重试；需要时可打开稳定数据流程查看完整错误。",
        }

    @staticmethod
    def _data_action_initial(files: list[dict[str, Any]], stations: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "数据页已就绪",
            "summary": f"当前已识别 {len(stations)} 个测站、{len(files)} 个数据文件。",
            "detail": "可在 QML 中完成数据概览、文件核查、下载计划、预处理计划和质量复核。",
        }

    @staticmethod
    def _data_action_from_scan(summary: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "done",
            "title": "扫描完成",
            "summary": (
                f"发现 {summary.get('stationCount', 0)} 个测站、"
                f"{summary.get('fileCount', 0)} 个数据文件，"
                f"其中有效 {summary.get('validFileCount', 0)} 个。"
            ),
            "detail": (
                f"匹配文件 {summary.get('matchedFileCount', 0)} 个；"
                f"警告 {summary.get('warningFileCount', 0)} 个；"
                f"无效 {summary.get('invalidFileCount', 0)} 个；"
                f"可分析日期 {summary.get('readyDateCount', 0)} / {summary.get('dependencyDateCount', 0)}。"
            ),
        }

    @staticmethod
    def _task_detail_empty(message: str = "当前项目暂无运行记录。") -> dict[str, Any]:
        return {
            "id": "",
            "name": "未选择运行",
            "status": "-",
            "rawStatus": "",
            "progress": "0%",
            "metrics": "-",
            "systems": "-",
            "stations": "0",
            "dateRange": "-",
            "createdAt": "-",
            "startedAt": "-",
            "finishedAt": "-",
            "summary": message,
            "error": "-",
        }

    def _task_detail_payload(self, detail: dict[str, Any]) -> dict[str, Any]:
        task = detail.get("task") or {}
        subtasks = detail.get("subTasks") or []
        runtime = detail.get("runtime") or {}
        config = task.get("config") or {}
        progress = self._progress_value(str(task.get("status") or ""), subtasks, runtime)
        date_range = config.get("date_range") or {}
        return {
            "id": str(task.get("id") or ""),
            "name": str(task.get("name") or "未命名分析"),
            "status": self._status_label(str(task.get("status") or "")),
            "rawStatus": str(task.get("status") or ""),
            "progress": f"{progress:.0%}",
            "metrics": self._join(config.get("metrics") or []),
            "systems": self._join(config.get("systems") or []),
            "stations": str(len(config.get("station_ids") or [])),
            "dateRange": f"{date_range.get('start') or '-'} ~ {date_range.get('end') or '-'}",
            "createdAt": self._short_datetime(task.get("created_at")),
            "startedAt": self._short_datetime(task.get("started_at")),
            "finishedAt": self._short_datetime(task.get("finished_at")),
            "summary": str(task.get("summary") or "暂无摘要。"),
            "error": str(task.get("latest_error") or "-"),
        }

    def _subtask_rows(self, subtasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in subtasks[:16]:
            output.append(
                {
                    "id": str(row.get("id") or ""),
                    "status": self._status_label(str(row.get("status") or "")),
                    "station": str(row.get("station_id") or "-"),
                    "date": str(row.get("date") or "-"),
                    "system": str(row.get("system") or "-"),
                    "step": str(row.get("current_step_key") or "-"),
                    "error": str(row.get("error_message") or row.get("latest_error") or ""),
                }
            )
        return output

    @staticmethod
    def _task_log_state_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "运行日志",
            "summary": "选择运行任务后可查看最近日志。",
        }

    @staticmethod
    def _task_log_state_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "日志不可用",
            "summary": str(message or "运行日志不可用。"),
        }

    def _task_log_rows(self, logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in logs[-10:]:
            output.append(
                {
                    "time": self._short_datetime(row.get("timestamp")),
                    "level": str(row.get("level") or "INFO").upper(),
                    "step": str(row.get("step_key") or row.get("step") or "-"),
                    "message": str(row.get("message") or ""),
                }
            )
        return output

    @staticmethod
    def _run_action_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "运行中心已就绪",
            "summary": "选择一条运行记录查看子任务和状态。",
        }

    @staticmethod
    def _run_action_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "操作未完成",
            "summary": str(message or "运行操作失败。"),
        }

    def _run_task_action(self, channel: str, task_id: str, label: str) -> None:
        target_id = str(task_id or self._selected_run_task_id or self._task_id or "")
        if not target_id:
            self.runActionChanged.emit(self._run_action_blocked("请先选择一条运行记录。"))
            return
        self.runBusyChanged.emit(True)
        try:
            response = self.bus.dispatch(channel, {"taskId": target_id})
            if not response.success:
                message = response.error.message if response.error else f"{label}任务失败。"
                self.runActionChanged.emit(self._run_action_blocked(message))
                return
            self.runActionChanged.emit(
                {
                    "status": "done",
                    "title": f"任务已{label}",
                    "summary": f"运行任务 {target_id} 已提交{label}操作，页面将刷新状态。",
                }
            )
            self.refresh()
        finally:
            self.runBusyChanged.emit(False)

    @staticmethod
    def _progress_value(status: str, subtasks: list[dict[str, Any]], runtime: dict[str, Any]) -> float:
        if runtime and runtime.get("progress") is not None:
            try:
                return max(0.0, min(1.0, float(runtime.get("progress") or 0.0)))
            except (TypeError, ValueError):
                pass
        if status in {"COMPLETED", "PARTIAL_COMPLETED", "FAILED", "CANCELLED"}:
            return 1.0
        if subtasks:
            done = sum(1 for item in subtasks if str(item.get("status") or "") in {"COMPLETED", "PARTIAL_COMPLETED"})
            return max(0.05, min(0.95, done / max(len(subtasks), 1)))
        if status == "RUNNING":
            return 0.2
        return 0.0

    @staticmethod
    def _settings_action_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "设置页已就绪",
            "summary": "可编辑常用设置；阈值、算法细节和风险规则保持只读边界。",
        }

    @staticmethod
    def _settings_action_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "设置保存失败",
            "summary": str(message or "设置保存失败。"),
        }

    @staticmethod
    def _evidence_package_empty() -> dict[str, Any]:
        return {
            "status": "empty",
            "title": "未选择证据包",
            "summary": "请选择右侧事件列表中的区域事件。",
            "risk": "-",
            "confidence": "-",
            "time": "-",
            "metrics": "-",
            "evidenceCount": "0",
            "impact": "-",
            "limitations": "-",
        }

    def _evidence_package_summary(self, package: dict[str, Any]) -> dict[str, Any]:
        event = package.get("event") or {}
        conclusion = package.get("deterministic_conclusion") or {}
        impact = package.get("observation_impact") or {}
        limitations = [str(item) for item in package.get("limitations") or []]
        metrics = [str(item) for item in event.get("trigger_metrics") or []]
        time_text = f"{event.get('start_time') or '-'} ~ {event.get('end_time') or '-'}"
        return {
            "status": "ready",
            "title": "Evidence Package",
            "summary": str(conclusion.get("summary") or "当前事件证据包已生成。"),
            "regionalSupport": str(conclusion.get("regional_support") or ""),
            "risk": str(event.get("risk_level") or "-"),
            "confidence": self._percent(event.get("confidence")),
            "time": time_text,
            "metrics": " / ".join(metrics[:8]) or "-",
            "evidenceCount": str(len(package.get("evidence") or [])),
            "impact": str(impact.get("statement") or impact.get("scope") or "-"),
            "limitations": "；".join(limitations[:3]) or "-",
        }

    @staticmethod
    def _evidence_export_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "等待选择事件",
            "summary": "选择区域事件后，可导出只读 Evidence Package JSON。",
            "format": "JSON",
        }

    @staticmethod
    def _evidence_export_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "暂不可导出",
            "summary": str(message or "证据包导出失败。"),
            "format": "JSON",
        }

    def _evidence_export_ready(self, package: dict[str, Any], message: str | None = None) -> dict[str, Any]:
        evidence_count = len(package.get("evidence") or [])
        return {
            "status": "ready",
            "title": "证据包可导出",
            "summary": message or f"当前事件包含 {evidence_count} 条证据项，可导出为 JSON 供复核或报告辅助使用。",
            "format": "JSON",
        }

    def _default_evidence_export_path(self, package: dict[str, Any]) -> Path:
        event = package.get("event") or {}
        project_name = self._safe_filename(str((self.project or {}).get("name") or "isd"))
        event_id = self._safe_filename(str(event.get("event_id") or self._selected_event_id or "event"))
        return Path("workspace") / "exports" / f"{project_name}_{event_id}_evidence_package.json"

    @staticmethod
    def _event_summary_initial() -> dict[str, Any]:
        return {
            "status": "empty",
            "title": "等待选择事件",
            "summary": "选择事件后，可在此预览只读事件摘要。",
            "text": "请选择事件。",
        }

    @staticmethod
    def _event_summary_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "暂不可生成摘要",
            "summary": str(message or "当前事件暂无可用于摘要的数据。"),
            "text": str(message or "当前事件暂无可用于摘要的数据。"),
        }

    def _event_summary_from_package(self, package: dict[str, Any]) -> dict[str, Any]:
        event = package.get("event") or {}
        task = package.get("task") or {}
        conclusion = package.get("deterministic_conclusion") or {}
        impact = package.get("observation_impact") or {}
        evidence = package.get("evidence") or []
        limitations = [str(item) for item in package.get("limitations") or [] if item]
        event_type = str(event.get("event_type") or self._selected_event_type or "")
        event_label = "区域级扰动事件" if event_type == "regional_event" else "站点级关注事件"
        stations = [str(item) for item in event.get("stations") or [] if item]
        metrics = [str(item) for item in event.get("trigger_metrics") or [] if item]
        evidence_text = self._event_summary_evidence_sentence(evidence)
        limitation_text = "\n".join(f"- {item}" for item in limitations[:5]) or "- 当前证据包未提供更多限制说明。"
        text = "\n".join(
            [
                "事件结论",
                str(conclusion.get("summary") or f"当前选中事件为{event_label}。"),
                str(conclusion.get("regional_support") or ""),
                "",
                "基本信息",
                f"任务：{task.get('task_name') or self._workspace_payload.get('name') or '-'}",
                f"时间：{event.get('start_time') or '-'} ~ {event.get('end_time') or '-'}",
                f"风险等级：{event.get('risk_level') or '-'}",
                f"可信度：{self._percent(event.get('confidence'))}",
                f"涉及站点：{', '.join(stations[:12]) if stations else '-'}",
                f"触发指标：{', '.join(metrics[:10]) if metrics else '-'}",
                "",
                "关键证据",
                evidence_text or "当前事件暂无可展示指标证据。",
                "",
                "观测影响",
                str(impact.get("statement") or impact.get("scope") or "当前证据包中的观测影响信息不足。"),
                "",
                "限制说明",
                limitation_text,
                "",
                "建议",
                self._event_summary_suggestion(event_type, metrics),
            ]
        )
        return {
            "status": "ready",
            "title": "事件摘要预览",
            "summary": f"基于当前 Evidence Package 生成，共引用 {len(evidence)} 条证据项。",
            "text": "\n".join(line for line in text.splitlines() if line is not None),
        }

    @staticmethod
    def _event_summary_evidence_sentence(evidence: list[dict[str, Any]]) -> str:
        if not evidence:
            return ""
        rows: list[str] = []
        for item in evidence[:5]:
            parts = [
                str(item.get("evidence_id") or "EV"),
                str(item.get("metric_label") or item.get("metric") or "指标"),
                str(item.get("station") or "区域"),
            ]
            detail = []
            if item.get("peak") is not None:
                detail.append(f"峰值 {item.get('peak')}")
            if item.get("threshold") is not None:
                detail.append(f"阈值 {item.get('threshold')}")
            if item.get("exceedance_ratio") is not None:
                detail.append(f"超阈 {item.get('exceedance_ratio')} 倍")
            rows.append(" · ".join(parts) + ("：" + "，".join(detail) if detail else ""))
        return "\n".join(f"- {row}" for row in rows)

    @staticmethod
    def _event_summary_suggestion(event_type: str, metrics: list[str]) -> str:
        metric_set = {str(item).upper() for item in metrics}
        s4c_note = "S4C 为 SNR 波动代理指标，不等同于专业闪烁接收机输出的标准 S4。"
        if event_type == "regional_event":
            base = "建议结合外部空间天气信息、区域 CORS 站网观测质量和后续定位解算质量进行复核。"
        else:
            base = "建议优先复核该站点在对应时段的观测质量、周跳/信噪比异常和相关指标曲线。"
        if "S4C" in metric_set:
            return f"{base}{s4c_note}"
        return base

    @staticmethod
    def _evidence_rows_for_qml(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in rows[:6]:
            peak = row.get("peak")
            threshold = row.get("threshold")
            ratio = row.get("exceedance_ratio")
            detail_parts = []
            if peak is not None:
                detail_parts.append(f"峰值 {peak}")
            if threshold is not None:
                detail_parts.append(f"阈值 {threshold}")
            if ratio is not None:
                detail_parts.append(f"超阈 {ratio} 倍")
            if row.get("s4c_proxy"):
                detail_parts.append("S4C 代理指标")
            output.append(
                {
                    "id": str(row.get("evidence_id") or ""),
                    "title": f"{row.get('metric_label') or row.get('metric') or '指标'} · {row.get('station') or '区域'}",
                    "meta": " · ".join(detail_parts) or str(row.get("source") or "risk_evidence"),
                    "tag": str(row.get("metric") or "-"),
                    "subtag": str(row.get("source") or "证据"),
                }
            )
        return output

    @staticmethod
    def _result_detail_empty(message: str = "当前任务暂无可查看结果。") -> dict[str, Any]:
        return {
            "id": "",
            "title": "未选择结果",
            "metric": "-",
            "station": "-",
            "system": "-",
            "min": "-",
            "max": "-",
            "mean": "-",
            "p95": "-",
            "missing": "-",
            "chain": "-",
            "sampling": "-",
            "createdAt": "-",
            "coordinateSource": "-",
            "parameterSource": "-",
            "qualityFlags": "-",
            "storage": "-",
            "threshold": "-",
            "thresholdValue": None,
            "thresholdUnit": "",
            "thresholdSource": "-",
            "thresholdShort": "-",
            "note": message,
        }

    def _result_detail_payload(
        self,
        result: dict[str, Any],
        note: str = "",
        *,
        series_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        stats = result.get("stats") or {}
        metric = str(result.get("metric") or "-")
        station = str(result.get("station_id") or "区域")
        system = str(result.get("system") or "-")
        threshold = self._result_threshold_info(result)
        payload = {
            "id": str(result.get("id") or ""),
            "title": f"{metric} · {station}",
            "metric": metric,
            "station": station,
            "system": system,
            "min": self._number_label(stats.get("min")),
            "max": self._number_label(stats.get("max")),
            "mean": self._number_label(stats.get("mean")),
            "p95": self._number_label(stats.get("p95")),
            "minValue": self._float_or_none(stats.get("min")),
            "maxValue": self._float_or_none(stats.get("max")),
            "meanValue": self._float_or_none(stats.get("mean")),
            "p95Value": self._float_or_none(stats.get("p95")),
            "missing": self._percent(stats.get("missing_ratio") or stats.get("missingRate")),
            "chain": str(result.get("chain_level") or "-"),
            "sampling": str(result.get("sampling_mode") or "-"),
            "createdAt": self._short_datetime(result.get("created_at")),
            "coordinateSource": str(result.get("coordinate_source") or "-"),
            "parameterSource": self._compact_text(result.get("parameter_source_summary")),
            "qualityFlags": self._result_quality_label(result),
            "storage": str(result.get("storage_path") or result.get("file_path") or result.get("result_path") or "-"),
            "threshold": threshold.get("label", "-"),
            "thresholdValue": threshold.get("value"),
            "thresholdUnit": threshold.get("unit", ""),
            "thresholdSource": threshold.get("source", "-"),
            "thresholdShort": threshold.get("shortLabel", threshold.get("label", "-")),
            "note": note or "点击结果行可加载曲线预览。",
        }
        if series_meta:
            payload.update(series_meta)
        return payload

    def _result_threshold_info(self, result: dict[str, Any]) -> dict[str, Any]:
        metric = str(result.get("metric") or "").upper()
        raw_value = self._float_or_none(result.get("threshold"))
        if raw_value is not None:
            source = str(result.get("threshold_source") or result.get("thresholdSource") or "RESULT")
            return {
                "value": raw_value,
                "unit": str(result.get("threshold_unit") or result.get("thresholdUnit") or ""),
                "source": source,
                "label": self._threshold_label(raw_value, str(result.get("threshold_unit") or "")),
                "shortLabel": self._number_label(raw_value),
            }

        presets = self._threshold_presets()
        item = presets.get(metric) if isinstance(presets, dict) else None
        if not isinstance(item, dict):
            return {"value": None, "unit": "", "source": "-", "label": "-"}
        value = self._float_or_none(item.get("value"))
        if value is None:
            return {"value": None, "unit": "", "source": "-", "label": "-"}
        unit = str(item.get("unit") or "")
        source = str(item.get("source") or "thresholdPresets")
        return {
            "value": value,
            "unit": unit,
            "source": source,
            "label": self._threshold_label(value, unit),
            "shortLabel": self._number_label(value),
        }

    def _threshold_presets(self) -> dict[str, Any]:
        settings = self._safe_dict(channels.SETTINGS_GET, {})
        presets = settings.get("thresholdPresets")
        if isinstance(presets, dict) and presets:
            return presets
        default_path = Path("config") / "defaults" / "threshold.presets.json"
        try:
            data = json.loads(default_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _threshold_label(value: float, unit: str = "") -> str:
        text = QmlWorkspaceBackend._number_label(value)
        return f"{text} {unit}".strip()

    @staticmethod
    def _result_export_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "等待选择成果",
            "summary": "选择一条结果后，可导出 Parquet/JSON/NPZ/MAT。",
            "format": "-",
        }

    @staticmethod
    def _result_export_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "暂不可导出",
            "summary": str(message or "成果导出失败。"),
            "format": "-",
        }

    def _result_export_ready(self, result: dict[str, Any], message: str | None = None) -> dict[str, Any]:
        metric = str(result.get("metric") or "结果")
        station = str(result.get("station_id") or "区域")
        system = str(result.get("system") or "-")
        return {
            "status": "ready",
            "title": "成果可导出",
            "summary": message or f"当前选中 {metric} · {station} · {system}，可导出原始结果文件。",
            "format": "Parquet / JSON / NPZ / MAT",
        }

    def _default_result_export_path(self, result: dict[str, Any]) -> Path:
        metric = self._safe_filename(str(result.get("metric") or "result"))
        station = self._safe_filename(str(result.get("station_id") or "station"))
        system = self._safe_filename(str(result.get("system") or "system"))
        result_id = self._safe_filename(str(result.get("id") or ""))[:8]
        stem = "_".join(part for part in [station, metric, system, result_id] if part)
        return Path("workspace") / "exports" / f"{stem or 'result'}.parquet"

    @staticmethod
    def _result_intermediate_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "中间产物",
            "summary": "选择结果后可读取对应任务的中间产物清单。",
        }

    @staticmethod
    def _result_intermediate_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "中间产物不可用",
            "summary": str(message or "当前结果暂无中间产物。"),
        }

    @staticmethod
    def _result_grid_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "网格空间分布",
            "summary": "选择提供 grid 的成果后，可在中央地图叠加真实网格热力层。",
        }

    @staticmethod
    def _result_grid_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "网格不可用",
            "summary": str(message or "当前结果未提供网格空间分布。"),
        }

    @staticmethod
    def _result_ipp_initial() -> dict[str, Any]:
        return {
            "status": "ready",
            "title": "IPP 覆盖点",
            "summary": "选择保存 ipp_b/ipp_l 的成果后，可在中央地图叠加已保存 IPP 覆盖点。",
        }

    @staticmethod
    def _result_ipp_blocked(message: str) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": "IPP 不可用",
            "summary": str(message or "当前结果未保存 IPP 点位。"),
        }

    @staticmethod
    def _result_ipp_payload(data: dict[str, Any], result: dict[str, Any], max_points: int = 4000) -> dict[str, Any]:
        lat = QmlWorkspaceBackend._flatten_numeric_values(data.get("ipp_b"))
        lon = QmlWorkspaceBackend._flatten_numeric_values(data.get("ipp_l"))
        if not lat or not lon:
            return {"valid": False, "message": "当前结果未保存 ipp_b/ipp_l。"}
        count = min(len(lat), len(lon))
        points: list[dict[str, float]] = []
        for index in range(count):
            lat_value = lat[index]
            lon_value = lon[index]
            if not math.isfinite(lat_value) or not math.isfinite(lon_value):
                continue
            if not (-90 <= lat_value <= 90 and -180 <= lon_value <= 180):
                continue
            points.append({"lat": lat_value, "lon": lon_value})
        if not points:
            return {"valid": False, "message": "IPP 点位为空或坐标超出经纬度范围。"}
        original_count = len(points)
        sampled = original_count > max_points
        if sampled:
            if max_points <= 1:
                points = points[:1]
            else:
                step = (original_count - 1) / max(max_points - 1, 1)
                points = [points[min(int(round(index * step)), original_count - 1)] for index in range(max_points)]
        return {
            "valid": True,
            "metric": str(result.get("metric") or "-"),
            "station": str(result.get("station_id") or "-"),
            "resultId": str(result.get("id") or ""),
            "points": points,
            "originalCount": original_count,
            "displayCount": len(points),
            "sampled": sampled,
            "maxPoints": max_points,
            "limit": "IPP 点表示 GNSS 信号路径在薄壳模型下的观测覆盖位置，不代表扰动强度，也不代表连续空间覆盖。",
        }

    @staticmethod
    def _result_metric_grid_payload(
        data: dict[str, Any],
        result: dict[str, Any],
        stations: list[dict[str, Any]],
        grid_res: float = 1.0,
    ) -> dict[str, Any]:
        triples = QmlWorkspaceBackend._metric_grid_triples(data, result)
        if not triples:
            return {"valid": False, "message": "当前结果缺少可对齐的 values 与 ipp_b/ipp_l，无法生成指标栅格。"}

        station_lats = [
            parsed
            for row in stations
            for parsed in [QmlWorkspaceBackend._float_or_none(row.get("latitude"))]
            if parsed is not None
        ]
        station_lons = [
            parsed
            for row in stations
            for parsed in [QmlWorkspaceBackend._float_or_none(row.get("longitude"))]
            if parsed is not None
        ]
        if station_lats and station_lons:
            lat_lo = max(-90.0, min(station_lats) - 8.0)
            lat_hi = min(90.0, max(station_lats) + 8.0)
            lon_lo = max(-180.0, min(station_lons) - 12.0)
            lon_hi = min(180.0, max(station_lons) + 12.0)
        else:
            lat_values = [item[0] for item in triples]
            lon_values = [item[1] for item in triples]
            lat_lo = max(-90.0, min(lat_values) - 5.0)
            lat_hi = min(90.0, max(lat_values) + 5.0)
            lon_lo = max(-180.0, min(lon_values) - 8.0)
            lon_hi = min(180.0, max(lon_values) + 8.0)
        if lat_hi <= lat_lo or lon_hi <= lon_lo:
            return {"valid": False, "message": "指标栅格边界无效。"}

        nlat = max(1, int(math.ceil((lat_hi - lat_lo) / grid_res)))
        nlon = max(1, int(math.ceil((lon_hi - lon_lo) / grid_res)))
        sums = [[0.0 for _ in range(nlon)] for _ in range(nlat)]
        counts = [[0 for _ in range(nlon)] for _ in range(nlat)]
        for lat_value, lon_value, value in triples:
            row = int(math.ceil((lat_value - lat_lo) / grid_res) - 1)
            col = int(math.ceil((lon_value - lon_lo) / grid_res) - 1)
            if row < 0 or row >= nlat or col < 0 or col >= nlon:
                continue
            sums[row][col] += value
            counts[row][col] += 1

        grid: list[list[float | None]] = []
        finite_values: list[float] = []
        for row_index in range(nlat):
            output_row: list[float | None] = []
            for col_index in range(nlon):
                cell_count = counts[row_index][col_index]
                if cell_count <= 0:
                    output_row.append(None)
                    continue
                cell_value = sums[row_index][col_index] / cell_count
                output_row.append(cell_value)
                if math.isfinite(cell_value) and cell_value > 0:
                    finite_values.append(cell_value)
            grid.append(output_row)
        if not finite_values:
            return {"valid": False, "message": "指标栅格没有可绘制的正值格元。"}
        vmax = max(QmlWorkspaceBackend._percentile(finite_values, 98.0), 0.01)
        return {
            "valid": True,
            "metric": str(result.get("metric") or "-"),
            "resultId": str(result.get("id") or ""),
            "grid": grid,
            "latMin": lat_lo,
            "latMax": lat_lo + nlat * grid_res,
            "lonMin": lon_lo,
            "lonMax": lon_lo + nlon * grid_res,
            "min": 0.0,
            "max": vmax,
            "validCount": len(finite_values),
            "aggregation": "IPP 栅格均值",
            "shape": f"{nlat} x {nlon}",
        }

    @staticmethod
    def _metric_grid_triples(data: dict[str, Any], result: dict[str, Any]) -> list[tuple[float, float, float]]:
        metric = str(result.get("metric") or "").upper()
        raw_values = data.get("iaatr_raw") if metric == "AATR" and data.get("iaatr_raw") is not None else data.get("values")
        value_rows = QmlWorkspaceBackend._numeric_matrix(raw_values)
        lat_rows = QmlWorkspaceBackend._numeric_matrix(data.get("ipp_b"))
        lon_rows = QmlWorkspaceBackend._numeric_matrix(data.get("ipp_l"))
        if not value_rows or not lat_rows or not lon_rows:
            return []
        if len(value_rows) != len(lat_rows) and len(value_rows) > 0 and len(lat_rows) > 0:
            step = len(value_rows) / len(lat_rows)
            value_rows = [value_rows[min(int(index * step), len(value_rows) - 1)] for index in range(len(lat_rows))]
        if len(value_rows) != len(lat_rows) or len(lat_rows) != len(lon_rows):
            return []
        triples: list[tuple[float, float, float]] = []
        for value_row, lat_row, lon_row in zip(value_rows, lat_rows, lon_rows, strict=False):
            if len(value_row) != len(lat_row) or len(lat_row) != len(lon_row):
                continue
            for value, lat_value, lon_value in zip(value_row, lat_row, lon_row, strict=False):
                if not (math.isfinite(value) and math.isfinite(lat_value) and math.isfinite(lon_value)):
                    continue
                if not (-90 <= lat_value <= 90 and -180 <= lon_value <= 180):
                    continue
                triples.append((lat_value, lon_value, value))
        return triples

    @staticmethod
    def _numeric_matrix(value: Any) -> list[list[float]]:
        if isinstance(value, (int, float)):
            return [[float(value)]]
        if not isinstance(value, list) or not value:
            return []
        if all(not isinstance(item, list) for item in value):
            rows: list[list[float]] = []
            for item in value:
                parsed = QmlWorkspaceBackend._float_or_none(item)
                rows.append([parsed if parsed is not None else float("nan")])
            return rows
        rows = []
        for row in value:
            if isinstance(row, list):
                output_row = []
                for item in row:
                    parsed = QmlWorkspaceBackend._float_or_none(item)
                    output_row.append(parsed if parsed is not None else float("nan"))
                rows.append(output_row)
        return rows

    @staticmethod
    def _result_station_grid_payload(
        selected_result: dict[str, Any],
        results: list[dict[str, Any]],
        stations: list[dict[str, Any]],
        grid_res: float = 1.0,
    ) -> dict[str, Any]:
        metric = str(selected_result.get("metric") or "").upper()
        if not metric:
            return {"valid": False, "message": "缺少指标名称，无法生成站点统计栅格。"}
        station_lookup: dict[str, tuple[float, float]] = {}
        for station in stations:
            code = str(station.get("station_code") or station.get("id") or "").upper()
            lat = QmlWorkspaceBackend._float_or_none(station.get("latitude"))
            lon = QmlWorkspaceBackend._float_or_none(station.get("longitude"))
            if code and lat is not None and lon is not None:
                station_lookup[code] = (lat, lon)
        points: list[tuple[float, float, float]] = []
        for row in results:
            if str(row.get("metric") or "").upper() != metric:
                continue
            station_id = str(row.get("station_id") or "").upper()
            if station_id not in station_lookup:
                continue
            stats = row.get("stats") or {}
            value = QmlWorkspaceBackend._float_or_none(stats.get("p95"))
            if value is None:
                value = QmlWorkspaceBackend._float_or_none(stats.get("max"))
            if value is None:
                value = QmlWorkspaceBackend._float_or_none(stats.get("mean"))
            if value is None or not math.isfinite(value):
                continue
            lat, lon = station_lookup[station_id]
            points.append((lat, lon, value))
        if len(points) < 2:
            return {"valid": False, "message": "同指标可参与插值的测站少于 2 个。"}
        lat_values = [item[0] for item in points]
        lon_values = [item[1] for item in points]
        lat_lo = max(-90.0, min(lat_values) - 8.0)
        lat_hi = min(90.0, max(lat_values) + 8.0)
        lon_lo = max(-180.0, min(lon_values) - 12.0)
        lon_hi = min(180.0, max(lon_values) + 12.0)
        nlat = max(1, int(math.ceil((lat_hi - lat_lo) / grid_res)))
        nlon = max(1, int(math.ceil((lon_hi - lon_lo) / grid_res)))
        grid: list[list[float | None]] = []
        finite_values: list[float] = []
        for row_index in range(nlat):
            lat_center = lat_lo + (row_index + 0.5) * grid_res
            output_row: list[float | None] = []
            for col_index in range(nlon):
                lon_center = lon_lo + (col_index + 0.5) * grid_res
                weighted_sum = 0.0
                weight_total = 0.0
                exact_value: float | None = None
                for point_lat, point_lon, value in points:
                    distance_sq = (lat_center - point_lat) ** 2 + (lon_center - point_lon) ** 2
                    if distance_sq < 1e-9:
                        exact_value = value
                        break
                    weight = 1.0 / distance_sq
                    weighted_sum += value * weight
                    weight_total += weight
                cell_value = exact_value if exact_value is not None else (weighted_sum / weight_total if weight_total > 0 else None)
                output_row.append(cell_value)
                if cell_value is not None and math.isfinite(cell_value) and cell_value > 0:
                    finite_values.append(cell_value)
            grid.append(output_row)
        if not finite_values:
            return {"valid": False, "message": "站点统计插值栅格没有可绘制正值。"}
        return {
            "valid": True,
            "metric": metric,
            "resultId": str(selected_result.get("id") or ""),
            "grid": grid,
            "latMin": lat_lo,
            "latMax": lat_lo + nlat * grid_res,
            "lonMin": lon_lo,
            "lonMax": lon_lo + nlon * grid_res,
            "min": min(finite_values),
            "max": max(QmlWorkspaceBackend._percentile(finite_values, 98.0), 0.01),
            "validCount": len(finite_values),
            "stationCount": len(points),
            "aggregation": "站点 P95/最大/均值插值",
            "shape": f"{nlat} x {nlon}",
        }

    @staticmethod
    def _percentile(values: list[float], percentile: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        if len(ordered) == 1:
            return ordered[0]
        position = (len(ordered) - 1) * max(0.0, min(100.0, percentile)) / 100.0
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return ordered[lower]
        weight = position - lower
        return ordered[lower] * (1.0 - weight) + ordered[upper] * weight

    @staticmethod
    def _result_grid_payload(data: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        lat_range = QmlWorkspaceBackend._numeric_pair(data.get("lat_range"))
        lon_range = QmlWorkspaceBackend._numeric_pair(data.get("lon_range"))
        if lat_range is None or lon_range is None:
            return {"valid": False, "message": "网格缺少 lat_range/lon_range。"}
        rows, aggregation, shape = QmlWorkspaceBackend._aggregate_grid_2d(data.get("grid"))
        if not rows:
            return {"valid": False, "message": "网格为空或维度不支持。"}
        finite_values = [
            value
            for row in rows
            for value in row
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        if not finite_values:
            return {"valid": False, "message": "网格没有可绘制的正值格元。"}
        min_value = QmlWorkspaceBackend._float_or_none(data.get("min"))
        max_value = QmlWorkspaceBackend._float_or_none(data.get("max"))
        aggregation = str(data.get("aggregation") or aggregation)
        payload = {
            "valid": True,
            "metric": str(data.get("metric") or result.get("metric") or "-"),
            "resultId": str(result.get("id") or ""),
            "grid": rows,
            "latMin": min(lat_range),
            "latMax": max(lat_range),
            "lonMin": min(lon_range),
            "lonMax": max(lon_range),
            "min": min_value if min_value is not None else min(finite_values),
            "max": max_value if max_value is not None else max(finite_values),
            "validCount": int(data.get("validCount") or len(finite_values)),
            "aggregation": aggregation,
            "shape": " x ".join(str(item) for item in shape) if shape else "-",
        }
        payload["basemapSource"] = QmlWorkspaceBackend._grid_basemap_source(payload)
        return payload

    @staticmethod
    def _grid_basemap_source(payload: dict[str, Any]) -> str:
        try:
            lat_min = float(payload.get("latMin"))
            lat_max = float(payload.get("latMax"))
            lon_min = float(payload.get("lonMin"))
            lon_max = float(payload.get("lonMax"))
        except (TypeError, ValueError):
            return ""
        if not all(math.isfinite(v) for v in (lat_min, lat_max, lon_min, lon_max)):
            return ""
        if lat_min == lat_max or lon_min == lon_max:
            return ""

        lat_pad = max((lat_max - lat_min) * 0.18, 0.5)
        lon_pad = max((lon_max - lon_min) * 0.18, 0.5)
        extent = (
            max(-180.0, lon_min - lon_pad),
            min(180.0, lon_max + lon_pad),
            max(-90.0, lat_min - lat_pad),
            min(90.0, lat_max + lat_pad),
        )
        try:
            import hashlib

            key = hashlib.sha1(
                ",".join(f"{value:.3f}" for value in extent).encode("ascii")
            ).hexdigest()[:16]
            cache_dir = Path("workspace") / "cache" / "qml_basemaps"
            cache_dir.mkdir(parents=True, exist_ok=True)
            out_path = cache_dir / f"basemap_{key}.png"
            if not out_path.exists():
                QmlWorkspaceBackend._render_natural_earth_basemap(out_path, extent)
            return QUrl.fromLocalFile(str(out_path.resolve())).toString()
        except Exception:
            return ""

    @staticmethod
    def _render_natural_earth_basemap(out_path: Path, extent: tuple[float, float, float, float]) -> None:
        try:
            from PIL import Image, ImageDraw, ImageFont
            import shapefile
        except Exception as exc:  # pragma: no cover - optional runtime dependency guard
            raise RuntimeError("Pillow/pyshp are required for QML basemap rendering") from exc

        left, right, bottom, top = extent
        width = 1440
        height = 840
        earth_dir = QmlWorkspaceBackend._natural_earth_dir()
        land_path = earth_dir / "physical" / "ne_110m_land.shp"
        lake_path = earth_dir / "physical" / "ne_110m_lakes.shp"
        coast_path = earth_dir / "physical" / "ne_110m_coastline.shp"
        border_path = earth_dir / "cultural" / "ne_110m_admin_0_boundary_lines_land.shp"
        required = [land_path, lake_path, coast_path, border_path]
        if not all(path.exists() for path in required):
            raise FileNotFoundError("Natural Earth shapefiles are not available in the Cartopy cache")

        image = Image.new("RGB", (width, height), "#07111F")
        draw = ImageDraw.Draw(image, "RGBA")

        def intersects(bbox: list[float]) -> bool:
            min_lon, min_lat, max_lon, max_lat = bbox
            return max_lon >= left and min_lon <= right and max_lat >= bottom and min_lat <= top

        def project(point: tuple[float, float]) -> tuple[float, float]:
            lon, lat = point
            x = (lon - left) / (right - left) * width
            y = (top - lat) / (top - bottom) * height
            return (x, y)

        def shape_parts(shape: Any) -> list[list[tuple[float, float]]]:
            parts = list(shape.parts) + [len(shape.points)]
            output: list[list[tuple[float, float]]] = []
            for index in range(len(parts) - 1):
                segment = shape.points[parts[index] : parts[index + 1]]
                projected = [project((float(lon), float(lat))) for lon, lat in segment]
                if len(projected) >= 2:
                    output.append(projected)
            return output

        def draw_polygons(path: Path, fill: str, outline: str | None = None) -> None:
            reader = shapefile.Reader(str(path))
            for shape in reader.iterShapes():
                if not intersects(list(shape.bbox)):
                    continue
                for part in shape_parts(shape):
                    if len(part) >= 3:
                        draw.polygon(part, fill=fill, outline=outline)

        def draw_lines(path: Path, color: str, width_px: int = 1) -> None:
            reader = shapefile.Reader(str(path))
            for shape in reader.iterShapes():
                if not intersects(list(shape.bbox)):
                    continue
                for part in shape_parts(shape):
                    draw.line(part, fill=color, width=width_px, joint="curve")

        def nice_step(span: float, target: int) -> float:
            raw = max(span / max(target, 1), 0.1)
            for step in (0.5, 1, 2, 5, 10, 15, 20, 30, 45, 60):
                if raw <= step:
                    return float(step)
            return 90.0

        draw_polygons(land_path, fill="#12263AF2", outline=None)
        draw_polygons(lake_path, fill="#07111FE6", outline=None)
        draw_lines(coast_path, "#6F89A6CC", 1)
        draw_lines(border_path, "#54708D99", 1)

        font = ImageFont.load_default()
        grid_color = "#45627F66"
        label_color = "#8EA7C4CC"
        lon_step = nice_step(right - left, 6)
        lat_step = nice_step(top - bottom, 5)
        lon_value = math.ceil(left / lon_step) * lon_step
        while lon_value < right:
            x, _ = project((lon_value, bottom))
            draw.line([(x, 0), (x, height)], fill=grid_color, width=1)
            draw.text((x + 4, height - 18), f"{lon_value:g}E", fill=label_color, font=font)
            lon_value += lon_step
        lat_value = math.ceil(bottom / lat_step) * lat_step
        while lat_value < top:
            _, y = project((left, lat_value))
            draw.line([(0, y), (width, y)], fill=grid_color, width=1)
            draw.text((6, y + 3), f"{lat_value:g}N", fill=label_color, font=font)
            lat_value += lat_step

        out_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(out_path, format="PNG")

    @staticmethod
    def _natural_earth_dir() -> Path:
        local_dir = Path("workspace") / "cache" / "natural_earth"
        cartopy_dir = Path.home() / ".local" / "share" / "cartopy" / "shapefiles" / "natural_earth"
        required_relative = [
            Path("physical") / "ne_110m_land.shp",
            Path("physical") / "ne_110m_lakes.shp",
            Path("physical") / "ne_110m_coastline.shp",
            Path("cultural") / "ne_110m_admin_0_boundary_lines_land.shp",
        ]
        if all((local_dir / item).exists() for item in required_relative):
            return local_dir
        if all((cartopy_dir / item).exists() for item in required_relative):
            return cartopy_dir
        QmlWorkspaceBackend._download_natural_earth(local_dir)
        return local_dir

    @staticmethod
    def _download_natural_earth(target_dir: Path) -> None:
        import tempfile
        import urllib.request
        import zipfile

        packages = [
            ("physical", "ne_110m_land"),
            ("physical", "ne_110m_lakes"),
            ("physical", "ne_110m_coastline"),
            ("cultural", "ne_110m_admin_0_boundary_lines_land"),
        ]
        base_url = "https://naturalearth.s3.amazonaws.com/110m_{category}/{name}.zip"
        target_dir.mkdir(parents=True, exist_ok=True)
        for category, name in packages:
            destination = target_dir / category
            destination.mkdir(parents=True, exist_ok=True)
            if (destination / f"{name}.shp").exists():
                continue
            url = base_url.format(category=category, name=name)
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as handle:
                temp_path = Path(handle.name)
            try:
                urllib.request.urlretrieve(url, temp_path)
                with zipfile.ZipFile(temp_path) as archive:
                    archive.extractall(destination)
            finally:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def _workspace_basemap_source(stations: list[dict[str, Any]]) -> str:
        lats: list[float] = []
        lons: list[float] = []
        for station in stations:
            lat = QmlWorkspaceBackend._float_or_none(station.get("latitude"))
            lon = QmlWorkspaceBackend._float_or_none(station.get("longitude"))
            if lat is None or lon is None:
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            lats.append(lat)
            lons.append(lon)
        if not lats or not lons:
            return ""
        lat_min = min(lats)
        lat_max = max(lats)
        lon_min = min(lons)
        lon_max = max(lons)
        if lat_min == lat_max:
            lat_min = max(-90.0, lat_min - 1.0)
            lat_max = min(90.0, lat_max + 1.0)
        if lon_min == lon_max:
            lon_min = max(-180.0, lon_min - 1.0)
            lon_max = min(180.0, lon_max + 1.0)
        return QmlWorkspaceBackend._grid_basemap_source(
            {
                "latMin": lat_min,
                "latMax": lat_max,
                "lonMin": lon_min,
                "lonMax": lon_max,
            }
        )

    @staticmethod
    def _numeric_pair(value: Any) -> tuple[float, float] | None:
        if not isinstance(value, (list, tuple)) or len(value) < 2:
            return None
        first = QmlWorkspaceBackend._float_or_none(value[0])
        second = QmlWorkspaceBackend._float_or_none(value[1])
        if first is None or second is None or first == second:
            return None
        return (first, second)

    @staticmethod
    def _aggregate_grid_2d(value: Any) -> tuple[list[list[float | None]], str, list[int]]:
        if not isinstance(value, list) or not value:
            return [], "", []
        if all(isinstance(row, list) for row in value) and value and not any(
            isinstance(cell, list) for row in value for cell in row[:1]
        ):
            rows = QmlWorkspaceBackend._grid_2d_rows(value)
            return rows, "原始网格", [len(rows), max((len(row) for row in rows), default=0)]
        if not all(isinstance(layer, list) for layer in value):
            return [], "", []
        layers = [QmlWorkspaceBackend._grid_2d_rows(layer) for layer in value if isinstance(layer, list)]
        layers = [layer for layer in layers if layer]
        if not layers:
            return [], "", []
        row_count = max(len(layer) for layer in layers)
        col_count = max((len(row) for layer in layers for row in layer), default=0)
        rows: list[list[float | None]] = []
        for row_index in range(row_count):
            output_row: list[float | None] = []
            for col_index in range(col_count):
                best: float | None = None
                for layer in layers:
                    if row_index >= len(layer) or col_index >= len(layer[row_index]):
                        continue
                    candidate = layer[row_index][col_index]
                    if candidate is None:
                        continue
                    best = candidate if best is None else max(best, candidate)
                output_row.append(best)
            rows.append(output_row)
        return rows, "全日最大值", [len(layers), row_count, col_count]

    @staticmethod
    def _grid_2d_rows(value: Any) -> list[list[float | None]]:
        if not isinstance(value, list):
            return []
        rows: list[list[float | None]] = []
        for row in value:
            if not isinstance(row, list):
                continue
            output_row: list[float | None] = []
            for cell in row:
                parsed = QmlWorkspaceBackend._float_or_none(cell)
                output_row.append(parsed if parsed is not None and math.isfinite(parsed) else None)
            rows.append(output_row)
        return rows

    @staticmethod
    def _intermediate_rows(files: list[dict[str, Any]], step: str = "") -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in files[:12]:
            path = str(row.get("filePath") or "")
            file_path = Path(path) if path else None
            exists = bool(file_path and file_path.exists())
            output.append(
                {
                    "title": str(row.get("label") or Path(path).name or "中间产物"),
                    "step": str(row.get("step") or step or "-"),
                    "type": str(row.get("fileType") or Path(path).suffix.lstrip(".").upper() or "FILE"),
                    "path": path,
                    "status": "已定位" if exists else "路径待确认",
                    "readStatus": "可读取" if exists else "未找到文件",
                }
            )
        return output

    @staticmethod
    def _sample_series_values(value: Any, time_axis: Any = None, limit: int = 96) -> list[dict[str, float | str]]:
        raw = QmlWorkspaceBackend._collapse_series_by_epoch(value, time_axis)
        if not raw:
            return []
        if len(raw) <= limit:
            sample = list(raw)
            source_indexes = list(range(len(raw)))
        else:
            step = (len(raw) - 1) / max(limit - 1, 1)
            source_indexes = [min(int(round(index * step)), len(raw) - 1) for index in range(limit)]
            sample = [raw[index] for index in source_indexes]
        finite = [item for item in sample if item == item]
        if not finite:
            return []
        minimum = min(finite)
        maximum = max(finite)
        span = maximum - minimum if maximum != minimum else 1.0
        times = QmlWorkspaceBackend._flatten_numeric_values(time_axis)
        time_mode = QmlWorkspaceBackend._time_axis_mode(times)
        return [
            {
                "x": index / max(len(sample) - 1, 1),
                "y": 1.0 - ((value - minimum) / span if value == value else 0.0),
                "value": value,
                "time": times[source_indexes[index]] if source_indexes[index] < len(times) else source_indexes[index],
                "label": QmlWorkspaceBackend._series_time_label(
                    times[source_indexes[index]] if source_indexes[index] < len(times) else source_indexes[index],
                    time_mode,
                ),
            }
            for index, value in enumerate(sample)
        ]

    @staticmethod
    def _flatten_numeric_values(value: Any) -> list[float]:
        output: list[float] = []
        if isinstance(value, (int, float)):
            output.append(float(value))
        elif isinstance(value, list):
            for item in value:
                output.extend(QmlWorkspaceBackend._flatten_numeric_values(item))
        return output

    @staticmethod
    def _collapse_series_by_epoch(values: Any, time_axis: Any = None) -> list[float]:
        times = QmlWorkspaceBackend._flatten_numeric_values(time_axis)
        if isinstance(values, list) and times and len(values) == len(times):
            output: list[float] = []
            for item in values:
                flat = QmlWorkspaceBackend._flatten_numeric_values(item)
                finite = [number for number in flat if math.isfinite(number)]
                output.append(max(finite) if finite else math.nan)
            return output
        return QmlWorkspaceBackend._flatten_numeric_values(values)

    @staticmethod
    def _result_series_meta(values: Any, time_axis: Any = None) -> dict[str, Any]:
        collapsed = QmlWorkspaceBackend._collapse_series_by_epoch(values, time_axis)
        finite = [number for number in collapsed if math.isfinite(number)]
        times = QmlWorkspaceBackend._flatten_numeric_values(time_axis)
        time_mode = QmlWorkspaceBackend._time_axis_mode(times)
        meta: dict[str, Any] = {
            "seriesCount": str(len(collapsed)) if collapsed else "0",
            "seriesStart": QmlWorkspaceBackend._series_time_label(times[0], time_mode) if times else "-",
            "seriesEnd": QmlWorkspaceBackend._series_time_label(times[-1], time_mode) if times else "-",
            "seriesMinValue": min(finite) if finite else None,
            "seriesMaxValue": max(finite) if finite else None,
            "seriesMin": QmlWorkspaceBackend._number_label(min(finite)) if finite else "-",
            "seriesMax": QmlWorkspaceBackend._number_label(max(finite)) if finite else "-",
        }
        return meta

    def _selected_event_series_range(self, time_axis: Any) -> dict[str, Any]:
        event = self._event_lookup.get((self._selected_event_type, self._selected_event_id), {})
        if not event:
            return {"eventRangeMapped": False, "eventRangeNote": "未选择事件，曲线仅显示当前成果时序。"}
        times = [value for value in self._flatten_numeric_values(time_axis) if math.isfinite(value)]
        if len(times) < 2:
            return {"eventRangeMapped": False, "eventRangeNote": "结果时间轴不足，无法映射事件窗口。"}
        bounds = self._event_axis_bounds(event, times)
        if bounds is None:
            return {"eventRangeMapped": False, "eventRangeNote": "事件缺少可解析起止时间，未在曲线上高亮。"}
        start_value, end_value = bounds
        axis_min = min(times)
        axis_max = max(times)
        span = axis_max - axis_min
        if span <= 0:
            return {"eventRangeMapped": False, "eventRangeNote": "结果时间轴范围无效，未在曲线上高亮。"}
        if end_value < axis_min or start_value > axis_max:
            return {"eventRangeMapped": False, "eventRangeNote": "事件时间窗未命中当前结果时间轴。"}
        left = max(0.0, min(1.0, (start_value - axis_min) / span))
        right = max(left, min(1.0, (end_value - axis_min) / span))
        return {
            "eventRangeMapped": True,
            "eventRangeStart": left,
            "eventRangeEnd": right,
            "eventRangeNote": "当前事件时间窗已映射到曲线背景高亮。",
        }

    def _event_axis_bounds(self, event: dict[str, Any], times: list[float]) -> tuple[float, float] | None:
        start_epoch = self._float_or_none(event.get("start_epoch"))
        end_epoch = self._float_or_none(event.get("end_epoch"))
        max_time = max(times)
        if start_epoch is not None and end_epoch is not None and max_time >= max(start_epoch, end_epoch):
            return (min(start_epoch, end_epoch), max(start_epoch, end_epoch))
        minute_range = self._event_minute_range(event)
        if minute_range is None:
            return None
        start_minute, end_minute = minute_range
        mode = self._time_axis_mode(times)
        if mode == "hours":
            return (start_minute / 60.0, end_minute / 60.0)
        if mode == "minutes":
            return (start_minute, end_minute)
        if mode == "seconds":
            return (start_minute * 60.0, end_minute * 60.0)
        return (start_minute * 60.0, end_minute * 60.0)

    @staticmethod
    def _event_minute_range(event: dict[str, Any]) -> tuple[float, float] | None:
        start = QmlWorkspaceBackend._parse_event_datetime(event.get("start_at") or event.get("start_time"))
        end = QmlWorkspaceBackend._parse_event_datetime(event.get("end_at") or event.get("end_time"))
        if not start or not end:
            return None
        start_minute = start.hour * 60 + start.minute + start.second / 60.0
        end_minute = end.hour * 60 + end.minute + end.second / 60.0
        if end_minute < start_minute:
            end_minute += 24 * 60
        return start_minute, end_minute

    @staticmethod
    def _parse_event_datetime(value: object) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _time_axis_mode(times: list[float]) -> str:
        finite = [value for value in times if math.isfinite(value)]
        if not finite:
            return "index"
        max_time = max(finite)
        if max_time <= 24.5:
            return "hours"
        if max_time <= 1500 and (max_time > 1000 or len(finite) > 200):
            return "minutes"
        if max_time <= 86400:
            return "seconds"
        return "epoch"

    @staticmethod
    def _series_time_label(value: object, mode: str = "index") -> str:
        number = QmlWorkspaceBackend._float_or_none(value)
        if number is None:
            return "-"
        if mode == "hours":
            total_minutes = int(round(number * 60))
        elif mode == "minutes":
            total_minutes = int(round(number))
        elif mode == "seconds":
            total_minutes = int(round(number / 60))
        elif mode == "epoch":
            try:
                return datetime.utcfromtimestamp(number).strftime("%H:%M")
            except (OverflowError, OSError, ValueError):
                total_minutes = int(round(number / 60))
        else:
            total_minutes = int(round(number))
        hour = (total_minutes // 60) % 24
        minute = total_minutes % 60
        return f"{hour:02d}:{minute:02d}"

    def _build_analysis_config(self, plan: str) -> dict[str, Any] | None:
        if not self.project or not self._stations or self._obs_count() <= 0:
            return None
        config = build_quick_monitoring_config(self.project, self._stations)
        config["metrics"] = self._selected_analysis_metrics(plan)
        return config

    def _selected_analysis_metrics(self, plan: str) -> list[str]:
        plan = str(plan or "standard")
        available = [str(item) for item in self._condition.get("available_metrics") or [] if item]
        available_set = set(available)
        if plan.startswith("custom:"):
            metrics = [item.strip().upper() for item in plan.split(":", 1)[1].split(",") if item.strip()]
        elif plan == "quick":
            metrics = ["ROTI", "AATR", "IAATR"]
        elif plan == "all":
            metrics = available or ["ROTI", "AATR", "IAATR", "S4C", "DIXSG"]
        else:
            metrics = ["ROTI", "AATR", "IAATR", "S4C", "DIXSG"]
        metrics = [metric for metric in metrics if metric in {"ROTI", "AATR", "IAATR", "S4C", "DIXSG", "SIGMA_PHI_F"}]
        if not metrics:
            metrics = ["ROTI"]
        if available_set:
            filtered = [metric for metric in metrics if metric in available_set]
            return filtered or metrics
        return metrics

    def _obs_count(self) -> int:
        return sum(1 for row in self._files if str(row.get("kind") or "").upper() == "OBS")

    @staticmethod
    def _plan_label(plan: str) -> str:
        if str(plan or "").startswith("custom:"):
            return "自定义指标方案"
        return {
            "quick": "快速监测方案",
            "all": "全部可用指标方案",
            "standard": "标准扰动分析方案",
        }.get(str(plan or "standard"), "标准扰动分析方案")

    @staticmethod
    def _issue_text(issue: dict[str, Any]) -> str:
        code = str(issue.get("code") or "")
        message = str(issue.get("message") or "")
        translations = {
            "STATION_IDS_REQUIRED": "没有可用测站，暂不能启动分析。",
            "SYSTEMS_REQUIRED": "没有可用 GNSS 系统，暂不能启动分析。",
            "METRICS_REQUIRED": "没有可计算指标，暂不能启动分析。",
            "DIXSG_MULTI_STATION_REQUIRED": "DIXSG 需要至少 2 个测站共同参与。",
            "OBS_DATA_MISSING_FOR_DATE": "部分测站或日期缺少 OBS 文件。",
            "OUTPUT_DIR_NOT_WRITABLE": "输出目录不可写，请检查路径权限。",
            "NAV_FALLBACK_DEGRADED_MODE": "轨道或钟差数据不完整，将使用降级导航星历模式。",
            "SIGMAPHI_SIMPLIFIED_MODE": "σφ/S4 相关结果处于简化模式，不能等同标准闪烁结论。",
        }
        return translations.get(code) or message or "存在数据或配置提示。"

    @staticmethod
    def _metric_notes(metrics: list[str]) -> list[str]:
        selected = set(metrics)
        notes = []
        if "S4C" in selected:
            notes.append("S4C 是 SNR 波动代理指标，不等同于标准 S4。")
        if {"AATR", "IAATR"} & selected:
            notes.append("AATR/IAATR 是辅助扰动证据，需要结合 ROTI、S4C 等指标解释。")
        if "DIXSG" in selected:
            notes.append("DIXSG 需要多站支持，更适合区域扰动一致性判断。")
        return notes or ["ROTI 是基础扰动指标，可用于识别 TEC 变化率增强。"]

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        seen = set()
        output = []
        for item in items:
            text = str(item or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            output.append(text)
        return output

    @staticmethod
    def _empty_workspace() -> dict[str, Any]:
        return {
            "id": "",
            "name": "暂无任务",
            "description": "",
            "projectPath": "-",
            "createdAt": "-",
            "updatedAt": "-",
            "statusLabel": "未打开",
            "stationCount": 0,
            "fileCount": 0,
            "obsCount": 0,
            "navCount": 0,
            "clkCount": 0,
            "sp3Count": 0,
            "taskCount": 0,
            "runningTaskCount": 0,
            "failedTaskCount": 0,
            "resultCount": 0,
            "reportTemplateCount": 0,
            "latestTaskStatusLabel": "-",
            "stationEventCount": 0,
            "regionalEventCount": 0,
            "eventCount": 0,
            "riskLabel": "暂无",
            "riskColor": "#64748B",
            "confidence": 0,
            "confidencePercent": "0%",
            "timeLabel": "-",
            "basemapSource": "",
            "hint": "请先从任务中心打开一个任务。",
        }

    @staticmethod
    def _latest_task(tasks: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not tasks:
            return None
        return sorted(tasks, key=lambda row: row.get("started_at") or row.get("created_at") or "", reverse=True)[0]

    @staticmethod
    def _file_kind_counts(files: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in files:
            kind = str(row.get("kind") or row.get("type") or "OTHER").upper()
            counts[kind] = counts.get(kind, 0) + 1
        return counts

    def _download_region_rows(self, active_key: str = "") -> list[dict[str, Any]]:
        keys = list(REGION_STATIONS.keys())
        active = active_key if active_key in REGION_STATIONS else (keys[0] if keys else "")
        rows: list[dict[str, Any]] = []
        for index, key in enumerate(keys):
            stations = get_stations_by_region(key)
            rows.append(
                {
                    "key": str(key),
                    "label": DOWNLOAD_REGION_LABELS[index] if index < len(DOWNLOAD_REGION_LABELS) else f"区域 {index + 1}",
                    "count": len(stations),
                    "active": key == active,
                }
            )
        return rows

    def _download_planner_payload(self, region_key: str = "") -> dict[str, Any]:
        keys = list(REGION_STATIONS.keys())
        active = region_key if region_key in REGION_STATIONS else (keys[0] if keys else "")
        index = keys.index(active) if active in keys else 0
        label = DOWNLOAD_REGION_LABELS[index] if index < len(DOWNLOAD_REGION_LABELS) else "默认区域"
        stations = get_stations_by_region(active) if active else []
        output_dir = "-"
        if self.project:
            project_id = str(self.project.get("id") or "")
            output_dir = str((Path("workspace") / "projects" / project_id).as_posix()) if project_id else "-"
        products = list(self._download_products or ["OBS"])
        start_date = self._download_start_date
        end_date = self._download_end_date
        days = self._download_day_count(start_date, end_date)
        estimated_items = self._estimate_download_items(len(stations), days, products)
        return {
            "regionKey": str(active),
            "regionLabel": label,
            "stationCount": len(stations),
            "stations": stations,
            "stationPreview": ", ".join(stations[:10]) if stations else "-",
            "startDate": start_date,
            "endDate": end_date,
            "dateRange": f"{start_date} ~ {end_date}",
            "productList": products,
            "products": " / ".join(products),
            "productCount": len(products),
            "estimatedItems": estimated_items,
            "outputDir": output_dir,
            "mode": "稳定下载流程执行查询与下载",
            "executionNote": "QML 已写入下载计划；执行器会复用现有认证、查询、下载、转换和导入逻辑。",
            "summary": f"{label} · {len(stations)} 个候选站点 · {'/'.join(products)}",
        }

    def _download_station_rows(self, region_key: str = "") -> list[dict[str, Any]]:
        keys = list(REGION_STATIONS.keys())
        active = region_key if region_key in REGION_STATIONS else (keys[0] if keys else "")
        stations = get_stations_by_region(active) if active else []
        return [{"code": code, "label": code} for code in stations[:24]]

    def _download_candidate_rows(self, items: list[Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in items[:80]:
            size = int(getattr(item, "size", 0) or 0)
            station = str(getattr(item, "station", "") or "-")
            date = str(getattr(item, "date", "") or "-")
            rows.append(
                {
                    "id": str(getattr(item, "canonical_key", "") or getattr(item, "filename", "") or len(rows)),
                    "kind": str(getattr(item, "kind", "") or "FILE").upper(),
                    "station": station,
                    "date": date,
                    "filename": str(getattr(item, "filename", "") or "-"),
                    "size": self._format_bytes(size),
                    "source": str(getattr(item, "source", "") or "-"),
                    "meta": f"{station} · {date}",
                }
            )
        return rows

    def _preprocess_station_rows(self, stations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        active = self._selected_preprocess_station(stations)
        for row in stations[:24]:
            code = str(row.get("station_code") or row.get("id") or "").upper()
            if not code:
                continue
            rows.append(
                {
                    "code": code,
                    "label": code,
                    "text": code,
                    "active": code == active,
                }
            )
        return rows

    def _preprocess_plan_payload(self, stations: list[dict[str, Any]]) -> dict[str, Any]:
        station = self._selected_preprocess_station(stations)
        system = self._preprocess_system if self._preprocess_system in {"GPS", "GLO", "GAL", "BDS"} else "GPS"
        obs_files = [
            row
            for row in self._files
            if str(row.get("kind") or "").upper() == "OBS"
            and self._file_matches_station(row, station)
        ]
        obs_count = len(obs_files)
        nav_count = sum(1 for row in self._files if str(row.get("kind") or "").upper() == "NAV")
        sp3_count = sum(1 for row in self._files if str(row.get("kind") or "").upper() == "SP3")
        clk_count = sum(1 for row in self._files if str(row.get("kind") or "").upper() == "CLK")
        station_count = len(stations)
        obs_ratio = 1.0 if obs_count > 0 else 0.0
        orbit_count = sp3_count or nav_count
        orbit_ratio = 1.0 if orbit_count > 0 else 0.0
        clock_ratio = 1.0 if clk_count > 0 else 0.0
        support_ratio = min(1.0, (obs_ratio * 0.55) + (orbit_ratio * 0.30) + (clock_ratio * 0.15))
        orbit_support = "SP3 精密星历" if sp3_count else ("NAV 广播星历" if nav_count else "缺少星历")
        clock_support = "CLK 可用" if clk_count else "未识别 CLK"
        obs_source = Path(str(obs_files[0].get("file_path") or "")).name if obs_files else "未匹配 OBS"
        file_support = f"OBS {obs_count} · NAV {nav_count} · SP3 {sp3_count} · CLK {clk_count}"
        return {
            "station": station,
            "system": system,
            "stationCount": station_count,
            "obsCount": obs_count,
            "navCount": nav_count,
            "sp3Count": sp3_count,
            "clkCount": clk_count,
            "obsRatio": obs_ratio,
            "orbitRatio": orbit_ratio,
            "clockRatio": clock_ratio,
            "supportRatio": support_ratio,
            "supportPercent": self._percent(support_ratio),
            "orbitSupport": orbit_support,
            "clockSupport": clock_support,
            "obsSource": obs_source,
            "fileSupport": file_support,
            "summary": f"{station or '未选择站点'} · {system} · 当前站点 OBS {obs_count}",
            "detail": "QML 预处理视图基于当前站点 OBS 匹配和项目星历覆盖展示；真实天空图由预处理预览服务生成。",
            "previewOnly": True,
            "realSkyAvailable": False,
        }

    @staticmethod
    def _file_matches_station(row: dict[str, Any], station: str) -> bool:
        station = str(station or "").upper()
        if not station:
            return False
        return station in {
            str(row.get("station_id") or "").upper(),
            str(row.get("station_code") or "").upper(),
        }

    def _preprocess_state_initial(
        self,
        files: list[dict[str, Any]],
        stations: list[dict[str, Any]],
        condition: dict[str, Any],
    ) -> dict[str, Any]:
        obs_count = sum(1 for row in files if str(row.get("kind") or "").upper() == "OBS")
        nav_count = sum(1 for row in files if str(row.get("kind") or "").upper() == "NAV")
        sp3_count = sum(1 for row in files if str(row.get("kind") or "").upper() == "SP3")
        clk_count = sum(1 for row in files if str(row.get("kind") or "").upper() == "CLK")
        station_count = len(stations)
        can_run = bool(condition.get("can_run"))
        if not files:
            status = "empty"
            title = "等待项目数据"
            summary = "当前任务还没有可复核的 RINEX/星历文件。"
        elif can_run:
            status = "ready"
            title = "预处理条件可进入分析"
            summary = "覆盖检查通过，可继续复核站点/系统选择并进入分析预检。"
        else:
            status = "limited"
            title = "预处理条件仍有限制"
            summary = "已有数据可检查，但部分指标或标准流程仍受文件覆盖限制。"
        return {
            "status": status,
            "title": title,
            "summary": summary,
            "detail": "当前 QML 面板展示文件覆盖与可分析性检查；真实卫星天空图和高度角曲线尚未由 Bridge 提供。",
            "stationCount": station_count,
            "obsCount": obs_count,
            "navCount": nav_count,
            "sp3Count": sp3_count,
            "clkCount": clk_count,
            "canRun": can_run,
            "source": "文件覆盖检查",
            "boundary": "当前为覆盖预览，不等同于真实星历几何预处理结果。",
            "realSkyAvailable": False,
            "serviceReady": False,
        }

    @staticmethod
    def _preprocess_state_reviewed(payload: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
        can_run = bool(condition.get("can_run"))
        return {
            "status": "reviewed",
            "title": "预处理条件已复核",
            "summary": f"{payload.get('station') or '未选择站点'} · {payload.get('system') or 'GPS'} 已保存为当前预处理选择。",
            "detail": "本步骤不修改数据、不启动算法；后续真实预处理执行需要通过服务层接入。",
            "stationCount": int(payload.get("stationCount") or 0),
            "obsCount": int(payload.get("obsCount") or 0),
            "navCount": int(payload.get("navCount") or 0),
            "sp3Count": int(payload.get("sp3Count") or 0),
            "clkCount": int(payload.get("clkCount") or 0),
            "canRun": can_run,
            "source": "复核结果",
            "boundary": "已保存选择，但尚未执行真实 RINEX 预处理。",
            "realSkyAvailable": False,
            "serviceReady": False,
        }

    def _preprocess_product_rows(self, files: list[dict[str, Any]], stations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        station_count = max(len(stations), 1)
        counts: dict[str, int] = {}
        valid_counts: dict[str, int] = {}
        for row in files:
            kind = str(row.get("kind") or "OTHER").upper()
            counts[kind] = counts.get(kind, 0) + 1
            if str(row.get("validation_status") or "").upper() == "VALID":
                valid_counts[kind] = valid_counts.get(kind, 0) + 1
        rows = []
        for kind, label, required in [
            ("OBS", "观测文件", True),
            ("NAV", "广播星历", False),
            ("SP3", "精密星历", False),
            ("CLK", "钟差文件", False),
            ("ATX", "天线文件", False),
        ]:
            count = counts.get(kind, 0)
            valid = valid_counts.get(kind, 0)
            ratio = min(1.0, count / station_count) if kind == "OBS" else (1.0 if count > 0 else 0.0)
            if required and count <= 0:
                status = "缺失"
            elif count <= 0:
                status = "未提供"
            elif valid and valid < count:
                status = "部分有效"
            else:
                status = "可用"
            rows.append(
                {
                    "kind": kind,
                    "title": f"{kind} · {label}",
                    "meta": f"{count} 个文件；有效 {valid} 个；覆盖 {self._percent(ratio)}",
                    "tag": status,
                    "subtag": "必需" if required else "辅助",
                    "ratio": ratio,
                }
            )
        return rows

    @staticmethod
    def _preprocess_log_rows(
        condition: dict[str, Any],
        files: list[dict[str, Any]],
        stations: list[dict[str, Any]],
        reviewed: bool = False,
    ) -> list[dict[str, Any]]:
        rows = [
            {
                "title": "文件覆盖读取",
                "meta": f"已识别 {len(stations)} 个测站、{len(files)} 个文件。",
                "tag": "完成",
                "subtag": "只读",
            },
            {
                "title": "真实天空图数据",
                "meta": "当前 Bridge 未提供卫星方位角/高度角序列，界面不伪造真实天空图。",
                "tag": "未提供",
                "subtag": "待接入",
            },
        ]
        if reviewed:
            rows.append(
                {
                    "title": "预处理选择复核",
                    "meta": "站点与 GNSS 系统已写入工作区上下文，可用于后续分析预检。",
                    "tag": "已复核",
                    "subtag": "上下文",
                }
            )
        recommendations = [str(item) for item in condition.get("recommendations") or [] if item]
        if recommendations:
            rows.append(
                {
                    "title": "建议动作",
                    "meta": "；".join(recommendations[:2]),
                    "tag": "提示",
                    "subtag": "质量",
                }
            )
        return rows

    @staticmethod
    def _preprocess_preview_log_rows(payload: dict[str, Any], ok: bool) -> list[dict[str, Any]]:
        rows = [
            {
                "title": "真实预处理预览",
                "meta": str(payload.get("summary") or "-"),
                "tag": "完成" if ok else "失败",
                "subtag": "只读",
            },
            {
                "title": "轨道来源",
                "meta": str(payload.get("orbitSource") or "未提供"),
                "tag": "可用" if payload.get("realSkyAvailable") else "不足",
                "subtag": str(payload.get("system") or "-"),
            },
        ]
        if payload.get("realSkyAvailable"):
            rows.append(
                {
                    "title": "天空图摘要",
                    "meta": (
                        f"{payload.get('visibleSatellites') or 0} 颗可见卫星；"
                        f"{payload.get('epochs') or 0} 个历元；未写入数据库。"
                    ),
                    "tag": "真实",
                    "subtag": "预览",
                }
            )
        else:
            rows.append(
                {
                    "title": "未生成天空图",
                    "meta": str(payload.get("detail") or "接口未返回卫星几何序列。"),
                    "tag": "未提供",
                    "subtag": "提示",
                }
            )
        return rows

    def _selected_preprocess_station(self, stations: list[dict[str, Any]]) -> str:
        available = [
            str(row.get("station_code") or row.get("id") or "").upper()
            for row in stations
            if row.get("station_code") or row.get("id")
        ]
        if self._preprocess_station in available:
            return self._preprocess_station
        return available[0] if available else ""

    @staticmethod
    def _normalize_download_date(value: str, fallback: str) -> str:
        try:
            return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date().isoformat()
        except ValueError:
            return fallback

    @staticmethod
    def _download_day_count(start_date: str, end_date: str) -> int:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError:
            return 1
        return max(1, (end - start).days + 1)

    @staticmethod
    def _estimate_download_items(station_count: int, days: int, products: list[str]) -> int:
        total = 0
        selected = {str(item).upper() for item in products}
        if "OBS" in selected:
            total += station_count * days
        for product in ("SP3", "CLK", "NAV"):
            if product in selected:
                total += days
        if "ATX" in selected:
            total += 1
        return total

    @staticmethod
    def _file_rows(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in files[:200]:
            path = str(row.get("file_path") or "")
            systems = row.get("systems") or row.get("systems_json") or []
            if isinstance(systems, str):
                systems_text = systems or "-"
            else:
                systems_text = " / ".join(str(item) for item in systems if item) or "-"
            issues = row.get("issues") or []
            if isinstance(issues, str):
                issues_text = issues or "-"
            else:
                issues_text = "；".join(str(item) for item in issues[:3] if item) or "-"
            output.append(
                {
                    "id": str(row.get("id") or ""),
                    "kind": str(row.get("kind") or "OTHER").upper(),
                    "name": str(row.get("file_name") or Path(str(row.get("file_path") or "")).name or "-"),
                    "station": str(row.get("station_id") or "共享"),
                    "date": str(row.get("file_date") or "-"),
                    "status": str(row.get("validation_status") or "-"),
                    "matched": "已匹配" if bool(row.get("matched")) else "未匹配",
                    "path": path or "-",
                    "folder": str(Path(path).parent) if path else "-",
                    "rinex": str(row.get("rinex_version") or "-"),
                    "sampling": f"{row.get('sampling_interval_sec')}s" if row.get("sampling_interval_sec") else "-",
                    "systems": systems_text,
                    "issues": issues_text,
                }
            )
        return output

    @classmethod
    def _task_rows(cls, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        ordered = sorted(tasks, key=lambda row: row.get("started_at") or row.get("created_at") or "", reverse=True)
        for row in ordered[:8]:
            config = row.get("config") or {}
            output.append(
                {
                    "id": str(row.get("id") or ""),
                    "name": str(row.get("name") or "未命名分析"),
                    "status": cls._status_label(str(row.get("status") or "")),
                    "rawStatus": str(row.get("status") or ""),
                    "createdAt": cls._short_datetime(row.get("created_at")),
                    "startedAt": cls._short_datetime(row.get("started_at")),
                    "finishedAt": cls._short_datetime(row.get("finished_at")),
                    "metrics": cls._join(config.get("metrics") or []),
                    "systems": cls._join(config.get("systems") or []),
                    "stationCount": len(config.get("station_ids") or []),
                }
            )
        return output

    @staticmethod
    def _result_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in results:
            stats = row.get("stats") or {}
            quality = QmlWorkspaceBackend._result_quality_label(row)
            raw_status = str(row.get("status") or row.get("quality_status") or "RESULT").upper()
            output.append(
                {
                    "id": str(row.get("id") or ""),
                    "metric": str(row.get("metric") or "-"),
                    "station": str(row.get("station_id") or "区域"),
                    "system": str(row.get("system") or "-"),
                    "createdAt": QmlWorkspaceBackend._short_datetime(row.get("created_at")),
                    "mean": QmlWorkspaceBackend._number_label(stats.get("mean")),
                    "max": QmlWorkspaceBackend._number_label(stats.get("max")),
                    "p95": QmlWorkspaceBackend._number_label(stats.get("p95")),
                    "missing": QmlWorkspaceBackend._percent(stats.get("missing_ratio") or stats.get("missingRate")),
                    "meanValue": QmlWorkspaceBackend._float_or_none(stats.get("mean")),
                    "maxValue": QmlWorkspaceBackend._float_or_none(stats.get("max")),
                    "p95Value": QmlWorkspaceBackend._float_or_none(stats.get("p95")),
                    "missingValue": QmlWorkspaceBackend._float_or_none(stats.get("missing_ratio") or stats.get("missingRate")),
                    "chain": str(row.get("chain_level") or "-"),
                    "sampling": str(row.get("sampling_mode") or "-"),
                    "status": raw_status,
                    "quality": quality,
                    "coordinateSource": str(row.get("coordinate_source") or "-"),
                    "parameterSource": QmlWorkspaceBackend._compact_text(row.get("parameter_source_summary")),
                }
            )
        return output

    @staticmethod
    def _preferred_spatial_result(results: list[dict[str, Any]]) -> dict[str, Any]:
        for row in results:
            if str(row.get("metric") or "").upper() == "DIXSG":
                return row
        return results[0] if results else {}

    @staticmethod
    def _is_dixsg_result(result: dict[str, Any]) -> bool:
        return str(result.get("metric") or "").upper() == "DIXSG"

    def _grid_candidate_results(self, selected_result: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = [selected_result]
        if self._is_dixsg_result(selected_result):
            selected_id = str(selected_result.get("id") or "")
            candidates.extend(
                row
                for row in self._results
                if self._is_dixsg_result(row) and str(row.get("id") or "") != selected_id
            )
        return candidates

    @staticmethod
    def _grid_source_label(result: dict[str, Any]) -> str:
        station = str(result.get("station_id") or "区域")
        metric = str(result.get("metric") or "结果")
        return f"{metric} · {station}"

    @staticmethod
    def _result_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
        metrics = sorted({str(row.get("metric") or "").upper() for row in results if row.get("metric")})
        stations = sorted({str(row.get("station_id") or "").upper() for row in results if row.get("station_id")})
        systems = sorted({str(row.get("system") or "").upper() for row in results if row.get("system")})
        missing_values = []
        for row in results:
            stats = row.get("stats") or {}
            value = QmlWorkspaceBackend._float_or_none(stats.get("missing_ratio") or stats.get("missingRate"))
            if value is not None:
                missing_values.append(value)
        avg_missing = sum(missing_values) / len(missing_values) if missing_values else None
        return {
            "resultCount": str(len(results)),
            "metricCount": str(len(metrics)),
            "stationCount": str(len(stations)),
            "systemText": " / ".join(systems[:6]) if systems else "-",
            "metricsText": " / ".join(metrics[:8]) if metrics else "-",
            "averageMissing": QmlWorkspaceBackend._percent(avg_missing) if avg_missing is not None else "-",
            "summary": (
                f"当前共有 {len(results)} 条分析结果，覆盖 {len(metrics)} 类指标、{len(stations)} 个测站。"
                if results
                else "当前任务暂无可展示的分析结果。"
            ),
        }

    @staticmethod
    def _result_metric_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        for row in results:
            metric = str(row.get("metric") or "-").upper()
            counts[metric] = counts.get(metric, 0) + 1
        total = max(1, len(results))
        rows = []
        for metric, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
            rows.append(
                {
                    "metric": metric,
                    "count": str(count),
                    "ratio": count / total,
                    "label": f"{metric} x{count}",
                }
            )
        return rows

    @staticmethod
    def _compact_text(value: object, limit: int = 120) -> str:
        text = str(value or "").strip()
        if not text:
            return "-"
        return text if len(text) <= limit else text[: max(0, limit - 1)] + "..."

    @staticmethod
    def _result_quality_label(result: dict[str, Any]) -> str:
        stats = result.get("stats") or {}
        labels: list[str] = []
        missing = QmlWorkspaceBackend._float_or_none(stats.get("missing_ratio") or stats.get("missingRate"))
        if missing is not None and missing > 0.2:
            labels.append("缺失率偏高")
        chain = str(result.get("chain_level") or "").upper()
        if chain and chain not in {"FORMAL", "STANDARD", "OFFICIAL"}:
            labels.append("非正式处理链")
        sampling = str(result.get("sampling_mode") or "").upper()
        if sampling and "STANDARD" not in sampling and sampling not in {"-", "UNKNOWN"}:
            labels.append("采样模式需说明")
        if str(result.get("metric") or "").upper() == "S4C":
            labels.append("S4C 代理指标")
        return " / ".join(labels) if labels else "未发现明显质量标记"

    @staticmethod
    def _template_rows(templates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in templates[:8]:
            output.append(
                {
                    "id": str(row.get("id") or ""),
                    "name": str(row.get("name") or row.get("title") or "报告模板"),
                    "type": str(row.get("type") or row.get("format") or "HTML"),
                    "description": str(row.get("description") or "基于当前任务结果和事件证据生成报告。"),
                }
            )
        return output

    @staticmethod
    def _condition_summary(
        condition: dict[str, Any],
        files: list[dict[str, Any]] | None = None,
        stations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        files = files or []
        stations = stations or []
        available = [str(item) for item in condition.get("available_metrics") or []]
        limitations = [str(item) for item in condition.get("limitations") or []]
        strengths = [str(item) for item in condition.get("strengths") or []]
        recommendations = [str(item) for item in condition.get("recommendations") or []]
        unavailable_lines = []
        for item in condition.get("unavailable_metrics") or []:
            if isinstance(item, dict):
                unavailable_lines.append(f"{item.get('metric') or '指标'}：{item.get('reason') or '暂不可用'}")
            else:
                unavailable_lines.append(str(item))
        valid_count = sum(1 for row in files if str(row.get("validation_status") or "").upper() == "VALID")
        invalid_count = sum(1 for row in files if str(row.get("validation_status") or "").upper() == "INVALID")
        kind_counts: dict[str, int] = {}
        for row in files:
            kind = str(row.get("kind") or "UNKNOWN").upper()
            kind_counts[kind] = kind_counts.get(kind, 0) + 1
        systems = [str(item) for item in condition.get("systems") or []]
        sampling = condition.get("sampling_interval_sec")
        can_run = bool(condition.get("can_run"))
        if not recommendations:
            recommendations = ["可先使用标准扰动分析，并在报告中保留数据条件说明。"] if can_run else ["请先补齐观测文件或重新扫描项目。"]
        return {
            "grade": str(condition.get("grade_label") or "未评估"),
            "canRun": can_run,
            "stationCount": int(condition.get("station_count") or len(stations) or 0),
            "validObsFileCount": int(condition.get("valid_obs_file_count") or 0),
            "availableMetrics": " / ".join(available[:8]) if available else "暂无",
            "unavailableMetrics": "；".join(unavailable_lines[:6]) if unavailable_lines else "无明确阻断项",
            "limitations": "；".join(limitations[:3]) if limitations else "暂无明显阻断项",
            "strengths": "；".join(strengths[:4]) if strengths else "暂无单独列出的优势项",
            "recommendations": "；".join(recommendations[:4]),
            "validFiles": f"{valid_count} / {len(files)}",
            "invalidFileCount": invalid_count,
            "fileTypes": " / ".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items())) or "暂无",
            "systems": " / ".join(systems) if systems else "未识别",
            "sampling": f"{sampling} s" if sampling else "未识别",
        }

    @staticmethod
    def _settings_summary(settings: dict[str, Any]) -> dict[str, Any]:
        algo = settings.get("defaultAlgorithmConfig") or {}
        dixsg = algo.get("dixsgConfig") or {}
        cycle_slip = algo.get("cycleSlipConfig") or {}
        download = settings.get("download") or {}
        earthdata = download.get("earthdata") or {}
        agent = settings.get("agent") or settings.get("copilot") or {}
        output_path = str(settings.get("defaultOutputPath") or "workspace/outputs")
        nav_enabled = bool(settings.get("enableNavDegradedMode"))
        non_gps_enabled = bool(settings.get("enableNonGpsSigmaPhiF"))
        rinex_policy = str(settings.get("rinexApproxSigmaPhiFPolicy") or "WARNING").upper()
        download_mode = str(download.get("preferredMode") or "PUBLIC_FAST")
        earthdata_enabled = bool(earthdata.get("enabled"))
        earthdata_user = str(earthdata.get("username") or "")
        earthdata_password_configured = bool(earthdata.get("password"))
        agent_enabled = bool(agent.get("enabled"))
        provider = str(agent.get("provider") or "DeepSeek")
        base_url = str(agent.get("base_url") or agent.get("baseUrl") or "https://api.deepseek.com")
        model = str(agent.get("model") or "deepseek-v4-flash")
        timeout_sec = str(agent.get("timeout_sec") or agent.get("timeoutSec") or 10)
        api_key_configured = bool(agent.get("api_key") or agent.get("apiKey"))
        lat_range = dixsg.get("latRange") or [-90, 90]
        lon_range = dixsg.get("lonRange") or [-180, 180]
        return {
            "outputPath": output_path,
            "workspaceRoot": str(settings.get("workspacePath") or "workspace"),
            "navEnabled": nav_enabled,
            "navMode": "开启" if nav_enabled else "关闭",
            "nonGpsEnabled": non_gps_enabled,
            "nonGpsMode": "开启" if non_gps_enabled else "关闭",
            "rinexPolicy": rinex_policy,
            "cutoff": str(algo.get("cutoffElevationDeg", "-")),
            "rotiWindow": str(algo.get("rotiWindowMin", "-")),
            "sigmaWindow": str(algo.get("sigmaPhiFWindowMin", "-")),
            "butterworthOrder": str(algo.get("butterworthOrder", "-")),
            "butterworthLow": str(algo.get("butterworthLowHz", "-")),
            "butterworthHigh": str(algo.get("butterworthHighHz", "-")),
            "minArcEpochs": str(algo.get("minArcEpochs", "-")),
            "dixsgLevels": str(dixsg.get("sensitivityLevels", algo.get("dixsgSensitivityLevels", 8))),
            "dixsgFirst": str(dixsg.get("sensitivityFirst", algo.get("dixsgSensitivityFirst", 50))),
            "dixsgStep": str(dixsg.get("sensitivityStep", algo.get("dixsgSensitivityStep", 50))),
            "dixsgMaxDistance": str(dixsg.get("maxDistanceKm", algo.get("dixsgMaxDistanceKm", 1000))),
            "dixsgGridSize": str(dixsg.get("gridSizeDeg", algo.get("dixsgGridSizeDeg", 1.0))),
            "dixsgLatRange": f"{lat_range[0]},{lat_range[1]}" if isinstance(lat_range, list) and len(lat_range) == 2 else "-90,90",
            "dixsgLonRange": f"{lon_range[0]},{lon_range[1]}" if isinstance(lon_range, list) and len(lon_range) == 2 else "-180,180",
            "cycleSlipWindow": str(cycle_slip.get("windowSize", algo.get("cycleSlipWindow", 30))),
            "cycleSlipGf": str(cycle_slip.get("gfThresholdFactor", algo.get("gfThresholdFactor", 4.0))),
            "cycleSlipHmw": str(cycle_slip.get("hmwThresholdFactor", algo.get("hmwThresholdFactor", 5.0))),
            "cycleSlipMinObs": str(cycle_slip.get("minObsForStats", 5)),
            "thresholdPresetsText": json.dumps(settings.get("thresholdPresets") or {}, ensure_ascii=False, indent=2),
            "downloadMode": download_mode,
            "downloadSummary": f"首选模式：{download_mode}",
            "earthdataEnabled": earthdata_enabled,
            "earthdataUsername": earthdata_user,
            "earthdataPasswordConfigured": earthdata_password_configured,
            "earthdataStatus": (
                "已启用，账号已配置" if earthdata_enabled and earthdata_user
                else "已启用，缺少用户名" if earthdata_enabled
                else "未启用"
            ),
            "agentEnabled": agent_enabled,
            "agentMode": "开启" if agent_enabled else "关闭",
            "provider": provider,
            "baseUrl": base_url,
            "model": model,
            "timeout": timeout_sec,
            "apiKeyConfigured": api_key_configured,
            "apiKeyStatus": "已设置" if api_key_configured else "未设置",
            "agentSummary": f"{provider} / {model} / {'已配置 Key' if api_key_configured else '未配置 Key'}",
            "safetyBoundary": "Copilot 只读解释与导航，不参与事件判定、风险等级或规则修改。",
            "runtimeMode": "PySide6 主程序 + QML 主流程",
            "serviceBoundary": "UI 通过 CommandBus 调用服务，不直接查询 SQLite 或调用算法。",
            "fallbackStatus": "QML 主流程已接管核心功能；旧界面仅保留在代码中，不作为主流程入口。",
            "algorithmBoundary": "算法、阈值、风险规则、区域融合规则不由本页修改。",
            "databaseBoundary": "不修改数据库结构，不新增迁移。",
        }

    @staticmethod
    def _station_points(stations: list[dict[str, Any]], station_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        event_by_station: dict[str, dict[str, Any]] = {}
        for event in station_events:
            key = str(event.get("station_id") or "").upper()
            if key:
                event_by_station[key] = event
        output: list[dict[str, Any]] = []
        for station in stations:
            lon = QmlWorkspaceBackend._float_or_none(station.get("longitude"))
            lat = QmlWorkspaceBackend._float_or_none(station.get("latitude"))
            if lon is None or lat is None:
                continue
            code = str(station.get("station_code") or station.get("id") or "").upper()
            event = event_by_station.get(code) or event_by_station.get(str(station.get("id") or "").upper())
            risk = str((event or {}).get("assessment", {}).get("risk_level") or "")
            output.append(
                {
                    "code": code[:8] or "SITE",
                    "lon": lon,
                    "lat": lat,
                    "hasEvent": bool(event),
                    "eventId": str((event or {}).get("id") or ""),
                    "eventType": "station_event" if event else "",
                    "risk": risk or "NORMAL",
                    "color": QmlWorkspaceBackend._risk_color(risk) if event else "#22D3EE",
                }
            )
        return output

    @staticmethod
    def _regional_event_cards(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output = []
        for index, event in enumerate(events[:6], start=1):
            event_id = str(event.get("id") or "")
            stations = [str(item) for item in event.get("station_ids") or [] if item]
            output.append(
                {
                    "eventId": event_id,
                    "eventType": "regional_event",
                    "typeLabel": "区域事件",
                    "title": f"区域事件 #{index}",
                    "riskLabel": QmlWorkspaceBackend._risk_label(event.get("risk_level")),
                    "riskColor": QmlWorkspaceBackend._risk_color(event.get("risk_level")),
                    "time": QmlWorkspaceBackend._event_time(event),
                    "stationCount": len(stations),
                    "stationText": " / ".join(stations[:6]) or "-",
                    "supportStations": stations,
                    "metricText": "区域融合",
                    "evidenceText": f"{len(event.get('member_event_ids') or [])} 个成员事件",
                    "confidencePercent": QmlWorkspaceBackend._percent(event.get("confidence_score")),
                    "summary": str(event.get("summary") or "区域事件由站点级风险事件经确定性区域融合形成。"),
                    "raw": dict(event),
                }
            )
        return output

    @staticmethod
    def _station_event_cards(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output = []
        for index, event in enumerate(events[:12], start=1):
            event_id = str(event.get("id") or "")
            assessment = event.get("assessment") or {}
            metrics = [str(item) for item in event.get("triggered_metrics") or [] if item]
            station = str(event.get("station_id") or "-")
            output.append(
                {
                    "eventId": event_id,
                    "eventType": "station_event",
                    "typeLabel": "站点事件",
                    "title": f"{station} 站点事件 #{index}",
                    "riskLabel": QmlWorkspaceBackend._risk_label(assessment.get("risk_level")),
                    "riskColor": QmlWorkspaceBackend._risk_color(assessment.get("risk_level")),
                    "time": QmlWorkspaceBackend._event_time(event),
                    "stationCount": 1 if station != "-" else 0,
                    "stationText": station,
                    "metricText": " / ".join(metrics[:5]) or "-",
                    "evidenceText": f"{assessment.get('evidence_count') or 0} 条证据",
                    "confidencePercent": QmlWorkspaceBackend._percent(assessment.get("confidence_score")),
                    "summary": str(event.get("summary") or "站点事件由确定性风险诊断规则生成。"),
                    "raw": dict(event),
                }
            )
        return output

    def _selected_event_payload(self, event: dict[str, Any], event_type: str) -> dict[str, Any]:
        if not event:
            return {
                "eventId": "",
                "eventType": "",
                "title": "未选择事件",
                "typeLabel": "事件",
                "riskLabel": "暂无",
                "riskColor": "#64748B",
                "time": "-",
                "stationCount": 0,
                "stationText": "-",
                "metricText": "-",
                "evidenceText": "-",
                "confidencePercent": "0%",
                "summary": "请选择右侧事件列表中的区域事件。",
            }
        assessment = event.get("assessment") or {}
        if event_type == "regional_event":
            stations = [str(item) for item in event.get("station_ids") or [] if item]
            metrics = ["区域融合"]
            evidence_text = f"{len(event.get('member_event_ids') or [])} 个成员事件"
            confidence = event.get("confidence_score")
            risk = event.get("risk_level")
        else:
            stations = [str(event.get("station_id") or "-")]
            metrics = [str(item) for item in event.get("triggered_metrics") or [] if item]
            evidence_text = f"{assessment.get('evidence_count') or 0} 条证据"
            confidence = assessment.get("confidence_score")
            risk = assessment.get("risk_level")
        return {
            "eventId": str(event.get("id") or ""),
            "eventType": event_type,
            "typeLabel": "区域事件" if event_type == "regional_event" else "站点事件",
            "title": "区域事件" if event_type == "regional_event" else f"{stations[0]} 站点事件",
            "riskLabel": self._risk_label(risk),
            "riskColor": self._risk_color(risk),
            "time": self._event_time(event),
            "stationCount": len([item for item in stations if item and item != "-"]),
            "stationText": " / ".join(stations[:8]) or "-",
            "metricText": " / ".join(metrics[:8]) or "-",
            "evidenceText": evidence_text,
            "confidencePercent": self._percent(confidence),
            "summary": str(event.get("summary") or event.get("description") or "当前事件由确定性风险诊断和区域融合结果给出。"),
        }

    def _selected_evidence_package(self) -> dict[str, Any] | None:
        if not self.project or not self._selected_event_id:
            return None
        try:
            return EvidencePackageService(self.bus).build_event_package(
                str(self.project.get("id") or ""),
                self._selected_event_id,
                self._selected_event_type or "regional_event",
                task_id=self._task_id or None,
            )
        except Exception:
            return None

    def _copilot_ui_context(self) -> dict[str, Any]:
        selected = self._event_lookup.get((self._selected_event_type, self._selected_event_id), {})
        station_events = [
            dict(event)
            for (event_type, _event_id), event in self._event_lookup.items()
            if event_type == "station_event"
        ]
        regional_events = [
            dict(event)
            for (event_type, _event_id), event in self._event_lookup.items()
            if event_type == "regional_event"
        ]
        selected_result = next(
            (
                result
                for result in self._results
                if str(result.get("id") or "") == str(self._selected_result_id or "")
            ),
            {},
        )
        active_metric = str(selected_result.get("metric") or selected_result.get("name") or "当前态势图层")
        available_actions = [
            self._copilot_available_action("workspace.evidence.open_table", "查看证据链", "L1"),
            self._copilot_available_action("workspace.evidence.open_chart", "查看指标曲线", "L1"),
            self._copilot_available_action("workspace.evidence_package.open", "查看证据包", "L1"),
            self._copilot_available_action("workspace.event.summary", "生成事件摘要", "L1"),
            self._copilot_available_action("workspace.report.open", "打开报告中心", "L1"),
            self._copilot_available_action("workspace.data.manage", "打开数据清单", "L1"),
            self._copilot_available_action("workspace.data.download", "打开下载计划", "L1"),
            self._copilot_available_action("workspace.analysis.reanalysis_dialog", "打开分析向导", "L1"),
            self._copilot_available_action("workspace.layer.switch", "切换图层", "L1"),
            self._copilot_available_action("workspace.interpretation.open", "证据约束解读", "L1"),
        ]
        return {
            "panel": "workspace",
            "visible_panel": "event_inspector",
            "task": dict(self._workspace_payload or {}),
            "selected_object": self._selected_event_payload(selected, self._selected_event_type or "regional_event"),
            "active_layer": {
                "layer_id": active_metric,
                "name": active_metric,
                "available": True,
                "aggregation": "当前成果/事件叠加",
                "unit": "按指标结果",
            },
            "time_scope": {
                "scope": "current_task",
                "label": str(self._workspace_payload.get("timeLabel") or "-"),
            },
            "station_events": station_events,
            "regional_events": regional_events,
            "available_actions": available_actions,
            "limitations": [
                "Copilot 只解释当前只读上下文，不参与事件判定。",
                "风险等级、区域事件和可信度来自确定性程序结果。",
            ],
        }

    @staticmethod
    def _copilot_available_action(action_id: str, label: str, level: str) -> dict[str, Any]:
        return {"action_id": action_id, "label": label, "permission_level": level}

    def _copilot_panel_context(self, selected: dict[str, Any] | None = None) -> dict[str, Any]:
        selected = selected if selected is not None else self._selected_event_payload(
            self._event_lookup.get((self._selected_event_type, self._selected_event_id), {}),
            self._selected_event_type or "regional_event",
        )
        return {
            "title": selected.get("title") or "当前任务",
            "risk": selected.get("riskLabel") or self._workspace_payload.get("riskLabel") or "-",
            "confidence": selected.get("confidencePercent") or self._workspace_payload.get("confidencePercent") or "-",
            "time": selected.get("time") or self._workspace_payload.get("timeLabel") or "-",
            "metrics": selected.get("metricText") or "-",
            "evidence": selected.get("evidenceText") or f"{self._workspace_payload.get('eventCount') or 0} 个事件",
            "scope": selected.get("typeLabel") or "任务",
            "summary": selected.get("summary") or self._workspace_payload.get("hint") or "当前暂无选中事件。",
            "readonly": "只读解释 / L1 导航",
        }

    @staticmethod
    def _copilot_default_actions() -> list[dict[str, Any]]:
        return [
            {
                "id": "workspace.evidence.open_table",
                "title": "查看证据链",
                "summary": "打开当前事件证据包和证据项。",
                "level": "L1",
                "enabled": True,
            },
            {
                "id": "workspace.report.open",
                "title": "打开报告",
                "summary": "查看报告预览、成果曲线和导出状态。",
                "level": "L1",
                "enabled": True,
            },
            {
                "id": "workspace.data.manage",
                "title": "查看数据",
                "summary": "打开数据概览和文件清单。",
                "level": "L1",
                "enabled": True,
            },
        ]

    def _copilot_action_rows(self, actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for action in actions[:6]:
            action_id = str(action.get("action_id") or action.get("id") or "")
            title = str(action.get("label") or action.get("title") or self._copilot_action_label(action_id))
            reason = str(action.get("reason") or action.get("summary") or action.get("description") or "只读导航建议。")
            rows.append(
                {
                    "id": action_id,
                    "title": title,
                    "summary": reason,
                    "level": str(action.get("permission_level") or action.get("level") or "L1"),
                    "enabled": bool(action.get("enabled", True)) and action_id != "",
                }
            )
        return rows or self._copilot_default_actions()

    @staticmethod
    def _copilot_action_label(action_id: str) -> str:
        return {
            "workspace.evidence.open_table": "查看证据链",
            "workspace.evidence.open_chart": "查看指标曲线",
            "workspace.evidence.open_package": "查看证据包",
            "workspace.evidence_package.open": "查看证据包",
            "workspace.report.open": "打开报告",
            "workspace.layer.switch": "切换图层",
            "workspace.analysis.reanalysis_dialog": "打开分析向导",
            "workspace.data.manage": "打开数据清单",
            "workspace.data.download": "打开下载计划",
            "workspace.event.summary": "生成事件摘要",
            "workspace.interpretation.open": "证据约束解读",
        }.get(action_id, "建议操作")

    @staticmethod
    def _copilot_answer_text(sections: list[dict[str, Any]], limitations: list[str]) -> str:
        parts: list[str] = []
        for section in sections[:5]:
            if not isinstance(section, dict):
                continue
            title = str(section.get("title") or "回答")
            content = QmlWorkspaceBackend._stringify(section.get("content"))
            if content:
                parts.append(f"{title}\n{content}")
        for item in limitations[:3]:
            text = str(item or "").strip()
            if text:
                parts.append(f"边界提示\n{text}")
        return "\n\n".join(parts) if parts else "当前上下文不足，无法形成可靠解释。"

    @staticmethod
    def _copilot_natural_answer_text(natural: dict[str, Any]) -> str:
        message = str(natural.get("message") or "").strip()
        status = "缓存命中" if natural.get("status") == "cache_hit" else "已校验"
        mode = str(natural.get("grounding_mode") or "mixed")
        sources = [str(item) for item in natural.get("source_ids") or [] if item]
        notes = [str(item) for item in natural.get("safety_notes") or [] if item]
        followups = [str(item) for item in natural.get("follow_up_suggestions") or [] if item]
        parts = [
            "<div style='font-size:15px;font-weight:700;color:#EAF4FF;'>云端 AI 研判</div>",
            (
                "<div style='margin-top:4px;color:#38BDF8;font-size:12px;'>"
                f"{html.escape(status)} / {html.escape(mode)}</div>"
            ),
            (
                "<div style='margin-top:10px;line-height:1.45;color:#DCEEFF;'>"
                f"{html.escape(message).replace(chr(10), '<br>')}</div>"
            ),
        ]
        if sources:
            parts.append(
                "<div style='margin-top:10px;color:#8FD3FF;'><b>依据</b> "
                + html.escape("、".join(sources[:8]))
                + "</div>"
            )
        if notes:
            parts.append(
                "<div style='margin-top:8px;color:#FBBF24;'><b>边界</b> "
                + html.escape("；".join(notes[:3]))
                + "</div>"
            )
        if followups:
            parts.append(
                "<div style='margin-top:8px;color:#9CB3CD;'><b>可继续问</b> "
                + html.escape("；".join(followups[:3]))
                + "</div>"
            )
        return "".join(part for part in parts if part)

    @staticmethod
    def _stringify(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list):
            return "\n".join(f"- {item}" for item in value if item is not None)
        if isinstance(value, dict):
            return "\n".join(f"{key}: {item}" for key, item in value.items())
        return str(value).strip()

    @staticmethod
    def _event_time(event: dict[str, Any]) -> str:
        start = QmlWorkspaceBackend._short_time(event.get("start_at") or event.get("start_time"))
        end = QmlWorkspaceBackend._short_time(event.get("end_at") or event.get("end_time"))
        if start != "-" and end != "-":
            return f"{start} ~ {end}"
        return start if start != "-" else "-"

    @staticmethod
    def _highest_risk(regional_events: list[dict[str, Any]], station_events: list[dict[str, Any]]) -> str:
        best = "NORMAL"
        for event in regional_events:
            best = QmlWorkspaceBackend._max_risk(best, str(event.get("risk_level") or "NORMAL"))
        for event in station_events:
            best = QmlWorkspaceBackend._max_risk(
                best,
                str((event.get("assessment") or {}).get("risk_level") or "NORMAL"),
            )
        return best if regional_events or station_events else ""

    @staticmethod
    def _average_confidence(regional_events: list[dict[str, Any]], station_events: list[dict[str, Any]]) -> float | None:
        values: list[float] = []
        for event in regional_events:
            try:
                values.append(float(event.get("confidence_score")))
            except (TypeError, ValueError):
                pass
        for event in station_events:
            try:
                values.append(float((event.get("assessment") or {}).get("confidence_score")))
            except (TypeError, ValueError):
                pass
        return sum(values) / len(values) if values else None

    @staticmethod
    def _max_risk(left: str, right: str) -> str:
        order = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}
        return right if order.get(right, 0) > order.get(left, 0) else left

    @staticmethod
    def _risk_label(level: object) -> str:
        labels = {
            "NORMAL": "正常",
            "LOW": "低风险",
            "MEDIUM": "中风险",
            "HIGH": "高风险",
            "SEVERE": "严重",
            "": "暂无",
        }
        return labels.get(str(level or "").upper(), str(level or "暂无"))

    @staticmethod
    def _risk_color(level: object) -> str:
        colors = {
            "NORMAL": "#22C55E",
            "LOW": "#38BDF8",
            "MEDIUM": "#F97316",
            "HIGH": "#EF4444",
            "SEVERE": "#DC2626",
            "": "#64748B",
        }
        return colors.get(str(level or "").upper(), "#64748B")

    @staticmethod
    def _status_label(status: str) -> str:
        labels = {
            "EMPTY": "待添加数据",
            "READY": "可分析",
            "RUNNING": "运行中",
            "COMPLETED": "分析完成",
            "PARTIAL_COMPLETED": "部分完成",
            "FAILED": "异常",
            "CANCELLED": "已取消",
        }
        return labels.get(str(status or ""), str(status or "未知"))

    @staticmethod
    def _percent(value: object) -> str:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return "0%"
        if numeric <= 1:
            numeric *= 100
        return f"{numeric:.0f}%"

    @staticmethod
    def _number_label(value: object) -> str:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return "-"
        if abs(numeric) >= 100:
            return f"{numeric:.0f}"
        if abs(numeric) >= 1:
            return f"{numeric:.3g}"
        return f"{numeric:.3f}".rstrip("0").rstrip(".")

    @staticmethod
    def _format_bytes(value: object) -> str:
        try:
            size = float(value)
        except (TypeError, ValueError):
            return "-"
        units = ["B", "KB", "MB", "GB", "TB"]
        unit_index = 0
        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1
        return f"{size:.1f} {units[unit_index]}" if unit_index else f"{int(size)} B"

    @staticmethod
    def _join(values: list[Any]) -> str:
        return " / ".join(str(item) for item in values[:8] if item is not None) or "-"

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _short_datetime(value: object) -> str:
        text = str(value or "")
        if not text:
            return "-"
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return text[:16]

    @staticmethod
    def _short_time(value: object) -> str:
        text = QmlWorkspaceBackend._short_datetime(value)
        return text[-5:] if len(text) >= 5 else text

    @staticmethod
    def _time_range_label(task: dict[str, Any] | None) -> str:
        if not task:
            return "-"
        start = QmlWorkspaceBackend._short_datetime(task.get("started_at") or task.get("created_at"))
        end = QmlWorkspaceBackend._short_datetime(task.get("finished_at") or task.get("updated_at"))
        return f"{start} ~ {end}" if start != "-" and end != "-" else start

    @staticmethod
    def _hint(result_count: int, station_event_count: int, regional_event_count: int) -> str:
        if regional_event_count:
            return f"分析已形成 {regional_event_count} 个区域扰动事件，可在 QML 工作区查看证据包和曲线。"
        if station_event_count:
            return f"发现 {station_event_count} 个站点事件，暂未形成区域事件。"
        if result_count:
            return "已有指标结果，暂未发现需要关注的区域事件。"
        return "当前任务暂无分析结果，请进入 QML 工作区启动或查看分析。"


class QmlProjectWorkspacePage(QWidget):
    back_requested = Signal()
    open_legacy_requested = Signal(str)

    def __init__(self, bus: Any, workspace_context: WorkspaceContext) -> None:
        super().__init__()
        self.backend = QmlWorkspaceBackend(bus, workspace_context, self)
        self.backend.backRequested.connect(self.back_requested)
        self.backend.openLegacyRequested.connect(self.open_legacy_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.view.rootContext().setContextProperty("workspace", self.backend)
        qml_file = Path(__file__).with_name("qml") / "TaskWorkspace.qml"
        self.view.setSource(QUrl.fromLocalFile(str(qml_file)))
        if self.view.status() == QQuickWidget.Status.Error:
            raise RuntimeError(f"QML workspace failed to load: {qml_error_text(self.view)}; file={qml_file_url(qml_file)}")
        layout.addWidget(self.view)

    def set_project(self, project_id: str) -> None:
        self.backend.setProject(project_id)

    def refresh(self) -> None:
        self.backend.refresh()

    def perform_action(self, action: str) -> None:
        self.backend.openPanel(action)
