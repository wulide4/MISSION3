from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QInputDialog, QMessageBox, QVBoxLayout, QWidget

from isd.application import channels
from isd.ui.project_shell.qml_diagnostics import qml_error_text, qml_file_url
from isd.ui.project_shell.qml_project_workspace_page import QmlWorkspaceBackend


class QmlProjectCenterBackend(QObject):
    """Read-only ViewModel for the QML task center prototype."""

    projectsChanged = Signal(list)
    selectedProjectChanged = Signal(dict)
    statusChanged = Signal(str)
    openProjectRequested = Signal(str, str)
    openLegacyRequested = Signal(str)

    def __init__(self, bus: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.bus = bus
        self._projects: list[dict[str, Any]] = []
        self._selected_project_id = ""

    @Slot()
    def refresh(self) -> None:
        previous = self._selected_project_id
        response = self.bus.dispatch(channels.PROJECT_LIST, {})
        rows = response.data if response.success and isinstance(response.data, list) else []
        self._projects = [self._build_project_card(project) for project in rows]
        if previous and any(item["id"] == previous for item in self._projects):
            selected = previous
        elif self._projects:
            selected = self._projects[0]["id"]
        else:
            selected = ""
        self.projectsChanged.emit(self._projects)
        self.selectProject(selected)
        self.statusChanged.emit(f"已加载 {len(self._projects)} 个任务")

    @Slot(str)
    def selectProject(self, project_id: str) -> None:
        self._selected_project_id = str(project_id or "")
        selected = self._project_by_id(self._selected_project_id)
        self.selectedProjectChanged.emit(selected or self._empty_selection())

    @Slot(str, str)
    def openProject(self, project_id: str, action: str = "open") -> None:
        project_id = str(project_id or self._selected_project_id or "")
        if not project_id:
            self.statusChanged.emit("请先选择一个任务。")
            return
        self.openProjectRequested.emit(project_id, str(action or "open"))

    @Slot()
    def openSelectedProject(self) -> None:
        self.openProject(self._selected_project_id, "open")

    @Slot()
    def openLegacyCenter(self) -> None:
        self.openLegacyRequested.emit("project_center")

    def create_project(self, parent: QWidget) -> None:
        name, ok = QInputDialog.getText(parent, "新建任务", "请输入任务名称：")
        if not ok or not name.strip():
            return
        root_path = Path("workspace/projects").resolve()
        root_path.mkdir(parents=True, exist_ok=True)
        response = self.bus.dispatch(
            channels.PROJECT_CREATE,
            {
                "name": name.strip(),
                "description": "从 QML 任务中心创建",
                "rootPath": str(root_path),
            },
        )
        if not response.success:
            message = response.error.message if response.error else "创建任务失败"
            QMessageBox.critical(parent, "创建失败", message)
            return
        project_id = str((response.data or {}).get("id") or "")
        self._selected_project_id = project_id
        self.refresh()

    def _build_project_card(self, project: dict[str, Any]) -> dict[str, Any]:
        project_id = str(project.get("id") or "")
        stations = self._safe_list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        files = self._safe_list(channels.PROJECT_GET_FILES, {"projectId": project_id})
        tasks = self._safe_list(channels.TASK_LIST, {"projectId": project_id})
        latest_task = self._latest_task(tasks)
        task_id = str((latest_task or {}).get("id") or "")
        regional_events = (
            self._safe_list(channels.REGIONAL_EVENT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        station_events = (
            self._safe_list(channels.RISK_EVENT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        results = (
            self._safe_list(channels.RESULT_LIST, {"projectId": project_id, "taskId": task_id})
            if task_id
            else []
        )
        condition_response = self.bus.dispatch(channels.PROJECT_ANALYSIS_CONDITION, {"projectId": project_id})
        condition = condition_response.data if condition_response.success and isinstance(condition_response.data, dict) else {}
        status = self._project_status(files, latest_task)
        station_event_count = len(station_events)
        regional_event_count = len(regional_events)
        highest_risk = self._highest_risk(regional_events, station_events)
        confidence = self._average_confidence(regional_events, station_events)
        station_points = self._station_points(stations, station_events)
        updated = project.get("updated_at") or project.get("created_at") or ""
        return {
            "id": project_id,
            "name": str(project.get("name") or "未命名任务"),
            "description": str(project.get("description") or "区域闪烁监测与事件研判"),
            "projectPath": str(project.get("root_path") or project.get("path") or project.get("workspace_path") or "-"),
            "status": status,
            "statusLabel": self._status_label(status),
            "statusColor": self._status_color(status),
            "createdAt": self._short_datetime(project.get("created_at")),
            "updatedAt": self._short_datetime(updated),
            "latestTaskId": task_id,
            "latestTaskStatus": self._status_label(str((latest_task or {}).get("status") or "")),
            "stationCount": len(stations),
            "fileCount": len(files),
            "obsCount": sum(1 for row in files if str(row.get("kind") or "").upper() == "OBS"),
            "navCount": sum(1 for row in files if str(row.get("kind") or "").upper() == "NAV"),
            "clkCount": sum(1 for row in files if str(row.get("kind") or "").upper() == "CLK"),
            "sp3Count": sum(1 for row in files if str(row.get("kind") or "").upper() == "SP3"),
            "taskCount": len(tasks),
            "stationEventCount": station_event_count,
            "regionalEventCount": regional_event_count,
            "eventCount": station_event_count + regional_event_count,
            "resultCount": len(results),
            "risk": highest_risk or "NORMAL",
            "riskLabel": self._risk_label(highest_risk),
            "riskColor": self._risk_color(highest_risk),
            "confidence": round(confidence or 0, 3),
            "confidencePercent": self._percent(confidence),
            "metricsText": " / ".join(str(item) for item in (condition.get("available_metrics") or [])[:6]) or "暂无",
            "canRun": bool(condition.get("can_run")),
            "qualityGrade": str(condition.get("grade_label") or "未评估"),
            "limitations": "；".join(str(item) for item in (condition.get("limitations") or [])[:3]) or "暂无明显阻断项",
            "stationPoints": station_points,
            "basemapSource": QmlWorkspaceBackend._workspace_basemap_source(stations),
            "normalEventCount": max(station_event_count - self._medium_or_above_count(station_events), 0),
            "mediumEventCount": self._risk_count(station_events, {"MEDIUM"}),
            "highEventCount": self._risk_count(station_events, {"HIGH", "SEVERE"}),
            "actionLabel": self._primary_action_label(status, files, results, station_events, regional_events),
            "action": self._primary_action(status, files, results, station_events, regional_events),
            "secondaryActionLabel": "运行中心" if tasks else "数据服务",
            "secondaryAction": "run" if tasks else "add_data",
            "reportActionLabel": "报告中心" if results else "分析启动",
            "reportAction": "report" if results else "start_analysis",
        }

    def _safe_list(self, channel: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        response = self.bus.dispatch(channel, payload)
        return response.data if response.success and isinstance(response.data, list) else []

    def _project_by_id(self, project_id: str) -> dict[str, Any] | None:
        return next((project for project in self._projects if project["id"] == project_id), None)

    @staticmethod
    def _empty_selection() -> dict[str, Any]:
        return {
            "id": "",
            "name": "暂无任务",
            "description": "请创建或选择一个任务。",
            "status": "EMPTY",
            "statusLabel": "待添加数据",
            "statusColor": "#64748B",
            "createdAt": "-",
            "updatedAt": "-",
            "stationCount": 0,
            "fileCount": 0,
            "obsCount": 0,
            "navCount": 0,
            "clkCount": 0,
            "sp3Count": 0,
            "stationEventCount": 0,
            "regionalEventCount": 0,
            "eventCount": 0,
            "resultCount": 0,
            "risk": "NORMAL",
            "riskLabel": "暂无",
            "riskColor": "#64748B",
            "confidence": 0,
            "confidencePercent": "0%",
            "metricsText": "暂无",
            "qualityGrade": "未评估",
            "limitations": "暂无",
            "stationPoints": [],
            "basemapSource": "",
            "normalEventCount": 0,
            "mediumEventCount": 0,
            "highEventCount": 0,
            "actionLabel": "打开任务",
            "action": "open",
            "secondaryActionLabel": "数据服务",
            "secondaryAction": "add_data",
            "reportActionLabel": "分析启动",
            "reportAction": "start_analysis",
        }

    @staticmethod
    def _latest_task(tasks: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not tasks:
            return None
        return sorted(tasks, key=lambda row: row.get("started_at") or row.get("created_at") or "", reverse=True)[0]

    @staticmethod
    def _project_status(files: list[dict[str, Any]], latest_task: dict[str, Any] | None) -> str:
        if latest_task:
            return str(latest_task.get("status") or "READY")
        return "READY" if files else "EMPTY"

    @staticmethod
    def _highest_risk(regional_events: list[dict[str, Any]], station_events: list[dict[str, Any]]) -> str:
        best = "NORMAL"
        for event in regional_events:
            best = QmlProjectCenterBackend._max_risk(best, str(event.get("risk_level") or "NORMAL"))
        for event in station_events:
            best = QmlProjectCenterBackend._max_risk(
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
    def _station_points(stations: list[dict[str, Any]], station_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        event_by_station = {}
        for event in station_events:
            station_id = str(event.get("station_id") or "").upper()
            if station_id:
                event_by_station[station_id] = event
        output: list[dict[str, Any]] = []
        for station in stations:
            lon = QmlProjectCenterBackend._float_or_none(station.get("longitude"))
            lat = QmlProjectCenterBackend._float_or_none(station.get("latitude"))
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
                    "risk": risk or "NORMAL",
                    "color": QmlProjectCenterBackend._risk_color(risk) if event else "#38BDF8",
                }
            )
        return output

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _max_risk(left: str, right: str) -> str:
        order = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}
        return right if order.get(right, 0) > order.get(left, 0) else left

    @staticmethod
    def _risk_count(station_events: list[dict[str, Any]], levels: set[str]) -> int:
        return sum(1 for event in station_events if str((event.get("assessment") or {}).get("risk_level") or "") in levels)

    @staticmethod
    def _medium_or_above_count(station_events: list[dict[str, Any]]) -> int:
        return QmlProjectCenterBackend._risk_count(station_events, {"MEDIUM", "HIGH", "SEVERE"})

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
            "COMPLETED": "已完成",
            "PARTIAL_COMPLETED": "部分完成",
            "FAILED": "异常",
            "CANCELLED": "已取消",
        }
        return labels.get(str(status or ""), str(status or "未知"))

    @staticmethod
    def _status_color(status: str) -> str:
        colors = {
            "EMPTY": "#64748B",
            "READY": "#38BDF8",
            "RUNNING": "#22D3EE",
            "COMPLETED": "#14B8A6",
            "PARTIAL_COMPLETED": "#F59E0B",
            "FAILED": "#EF4444",
            "CANCELLED": "#94A3B8",
        }
        return colors.get(str(status or ""), "#64748B")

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
    def _short_datetime(value: object) -> str:
        text = str(value or "")
        if not text:
            return "-"
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return text[:16]

    @staticmethod
    def _primary_action(
        status: str,
        files: list[dict[str, Any]],
        results: list[dict[str, Any]],
        station_events: list[dict[str, Any]],
        regional_events: list[dict[str, Any]],
    ) -> str:
        if not files:
            return "add_data"
        if status == "RUNNING":
            return "run"
        if status in {"FAILED", "CANCELLED"}:
            return "issues"
        if results or station_events or regional_events:
            return "report"
        return "start_analysis"

    @staticmethod
    def _primary_action_label(
        status: str,
        files: list[dict[str, Any]],
        results: list[dict[str, Any]],
        station_events: list[dict[str, Any]],
        regional_events: list[dict[str, Any]],
    ) -> str:
        action = QmlProjectCenterBackend._primary_action(status, files, results, station_events, regional_events)
        return {
            "add_data": "添加数据",
            "run": "查看运行",
            "issues": "查看问题",
            "report": "生成报告",
            "start_analysis": "开始分析",
        }.get(action, "打开任务")


class QmlProjectCenterPage(QWidget):
    """QML task-center prototype hosted by the existing Widgets shell."""

    open_project_requested = Signal(str, str)
    open_legacy_requested = Signal(str)

    def __init__(self, bus: Any) -> None:
        super().__init__()
        self.backend = QmlProjectCenterBackend(bus, self)
        self.backend.openProjectRequested.connect(self.open_project_requested)
        self.backend.openLegacyRequested.connect(self.open_legacy_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.view.rootContext().setContextProperty("projectCenter", self.backend)
        self.view.rootContext().setContextProperty("projectCenterHost", self)
        qml_file = Path(__file__).with_name("qml") / "TaskOverview.qml"
        self.view.setSource(QUrl.fromLocalFile(str(qml_file)))
        if self.view.status() == QQuickWidget.Status.Error:
            raise RuntimeError(f"QML task center failed to load: {qml_error_text(self.view)}; file={qml_file_url(qml_file)}")
        layout.addWidget(self.view)
        QTimer.singleShot(0, self.refresh)

    @Slot()
    def refresh(self) -> None:
        self.backend.refresh()

    @Slot()
    def createProject(self) -> None:
        self.backend.create_project(self)
