"""Merge regional risk events into interpretable disturbance processes."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt

from isd.application.ids import make_id, utc_now
from isd.domain.enums import RiskLevel
from isd.domain.models import ApiResponse, DisturbanceProcess, ErrorBody, RegionalRiskEvent
from isd.infrastructure.repositories.disturbance_process_repository import DisturbanceProcessRepository
from isd.infrastructure.repositories.regional_risk_event_repository import RegionalRiskEventRepository
from isd.infrastructure.repositories.task_repository import TaskRepository

METHOD_VERSION = "process-rules-v1"
MAX_PROCESS_GAP = timedelta(minutes=30)
MAX_PROCESS_DISTANCE_KM = 1200.0
MIN_STATION_OVERLAP_RATIO = 0.25
_RISK_ORDER = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}


class DisturbanceProcessService:
    def __init__(
        self,
        *,
        task_repo: TaskRepository,
        regional_event_repo: RegionalRiskEventRepository,
        process_repo: DisturbanceProcessRepository,
    ) -> None:
        self.task_repo = task_repo
        self.regional_event_repo = regional_event_repo
        self.process_repo = process_repo

    def fuse_task(self, payload: dict) -> ApiResponse[dict]:
        task_id = str(payload.get("taskId") or "").strip()
        if not task_id:
            return ApiResponse(success=False, error=ErrorBody(code="MISSING_TASK_ID", message="taskId is required"))
        task = self.task_repo.get_task(task_id)
        if task is None:
            return ApiResponse(success=False, error=ErrorBody(code="TASK_NOT_FOUND", message="Task not found"))
        regional_events = self.regional_event_repo.list_by_project(task.project_id, task.id)
        processes = self._fuse(task.project_id, task.id, regional_events)
        self.process_repo.replace_for_task(task.id, processes)
        return ApiResponse(
            success=True,
            data={
                "taskId": task.id,
                "methodVersion": METHOD_VERSION,
                "processCount": len(processes),
                "processes": [process.model_dump(mode="json") for process in processes],
            },
        )

    def list_processes(self, payload: dict) -> ApiResponse[list[dict]]:
        project_id = str(payload.get("projectId") or "").strip()
        if not project_id:
            return ApiResponse(success=False, error=ErrorBody(code="MISSING_PROJECT_ID", message="projectId is required"))
        processes = self.process_repo.list_by_project(project_id, payload.get("taskId"))
        return ApiResponse(success=True, data=[process.model_dump(mode="json") for process in processes])

    def _fuse(
        self,
        project_id: str,
        task_id: str,
        regional_events: list[RegionalRiskEvent],
    ) -> list[DisturbanceProcess]:
        ordered = sorted(regional_events, key=lambda event: (event.start_at, event.end_at))
        if not ordered:
            return []
        clusters: list[list[RegionalRiskEvent]] = []
        current: list[RegionalRiskEvent] = []
        for event in ordered:
            if not current:
                current = [event]
                continue
            if self._can_merge(current, event):
                current.append(event)
            else:
                clusters.append(current)
                current = [event]
        if current:
            clusters.append(current)
        return [self._build_process(project_id, task_id, members) for members in clusters]

    def _can_merge(self, current: list[RegionalRiskEvent], candidate: RegionalRiskEvent) -> bool:
        current_start = min(self._parse(event.start_at) for event in current)
        current_end = max(self._parse(event.end_at) for event in current)
        candidate_start = self._parse(candidate.start_at)
        if candidate_start > current_end + MAX_PROCESS_GAP:
            return False
        # Prevent very long chained processes unless events keep overlapping in time.
        if candidate_start - current_start > timedelta(hours=3) and candidate_start > current_end:
            return False
        current_center = self._cluster_center(current)
        candidate_center = (candidate.centroid_latitude, candidate.centroid_longitude)
        if current_center and candidate_center[0] is not None and candidate_center[1] is not None:
            distance = self._distance_km(current_center[0], current_center[1], candidate_center[0], candidate_center[1])
            if distance > MAX_PROCESS_DISTANCE_KM:
                return False
        current_stations = {station for event in current for station in event.station_ids}
        candidate_stations = set(candidate.station_ids)
        if current_stations and candidate_stations:
            overlap = len(current_stations & candidate_stations) / max(len(candidate_stations), 1)
            if overlap >= MIN_STATION_OVERLAP_RATIO:
                return True
        return candidate_start <= current_end

    def _build_process(
        self,
        project_id: str,
        task_id: str,
        members: list[RegionalRiskEvent],
    ) -> DisturbanceProcess:
        ordered = sorted(members, key=lambda event: event.start_at)
        primary = max(ordered, key=lambda event: (event.score, _RISK_ORDER.get(event.risk_level.value, 0)))
        station_ids = sorted({station for event in ordered for station in event.station_ids})
        score = max(event.score for event in ordered)
        confidence = min(0.98, sum(event.confidence_score for event in ordered) / len(ordered) + 0.03 * (len(ordered) - 1))
        center = self._cluster_center(ordered)
        start_at = min(event.start_at for event in ordered)
        end_at = max(event.end_at for event in ordered)
        risk_level = self._risk_level(score)
        phase_summary = self._phase_summary(ordered)
        return DisturbanceProcess(
            id=make_id("process"),
            project_id=project_id,
            task_id=task_id,
            start_at=start_at,
            end_at=end_at,
            peak_at=primary.start_at,
            risk_level=risk_level,
            score=round(score, 4),
            confidence_score=round(confidence, 2),
            station_ids=station_ids,
            member_regional_event_ids=[event.id for event in ordered],
            primary_regional_event_id=primary.id,
            phase_summary=phase_summary,
            centroid_latitude=center[0] if center else None,
            centroid_longitude=center[1] if center else None,
            method_version=METHOD_VERSION,
            summary=(
                f"{start_at} 至 {end_at} 形成 1 次区域扰动过程，包含 {len(ordered)} 个区域子事件、"
                f"{len(station_ids)} 个支持站点；峰值风险 {risk_level.value}，可信度 {confidence:.0%}。"
            ),
            created_at=utc_now(),
        )

    @staticmethod
    def _phase_summary(members: list[RegionalRiskEvent]) -> str:
        if len(members) == 1:
            return "单阶段扰动：当前仅形成 1 个区域子事件。"
        if len(members) == 2:
            return "两阶段扰动：形成/增强后进入峰值或衰减阶段。"
        return "多阶段扰动：可按形成、增强、峰值、衰减进行时间回放。"

    @staticmethod
    def _cluster_center(members: list[RegionalRiskEvent]) -> tuple[float, float] | None:
        coords = [
            (event.centroid_latitude, event.centroid_longitude)
            for event in members
            if event.centroid_latitude is not None and event.centroid_longitude is not None
        ]
        if not coords:
            return None
        return (
            sum(float(lat) for lat, _ in coords) / len(coords),
            sum(float(lon) for _, lon in coords) / len(coords),
        )

    @staticmethod
    def _parse(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    @staticmethod
    def _distance_km(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
        lat_a, lon_a, lat_b, lon_b = map(radians, (lat_a, lon_a, lat_b, lon_b))
        haversine = sin((lat_b - lat_a) / 2) ** 2 + cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
        return 6371.0 * 2.0 * asin(sqrt(haversine))

    @staticmethod
    def _risk_level(score: float) -> RiskLevel:
        if score >= 0.9:
            return RiskLevel.SEVERE
        if score >= 0.7:
            return RiskLevel.HIGH
        if score >= 0.45:
            return RiskLevel.MEDIUM
        if score > 0:
            return RiskLevel.LOW
        return RiskLevel.NORMAL
