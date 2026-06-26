"""Spatial-temporal aggregation of station-level diagnostic events."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt

from isd.application.ids import make_id, utc_now
from isd.domain.enums import RiskLevel
from isd.domain.models import ApiResponse, ErrorBody, RegionalRiskEvent
from isd.infrastructure.repositories.regional_risk_event_repository import (
    RegionalRiskEventRepository,
)
from isd.infrastructure.repositories.risk_event_repository import RiskEventRepository
from isd.infrastructure.repositories.station_repository import StationRepository
from isd.infrastructure.repositories.task_repository import TaskRepository


METHOD_VERSION = "regional-rules-v1"
MAX_TIME_GAP = timedelta(minutes=10)
MAX_REGIONAL_DURATION = timedelta(minutes=60)
MAX_STATION_DISTANCE_KM = 1000.0
MIN_SUPPORTING_STATIONS = 2
_RISK_ORDER = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}


class RegionalEventService:
    def __init__(
        self,
        *,
        task_repo: TaskRepository,
        station_repo: StationRepository,
        risk_event_repo: RiskEventRepository,
        regional_event_repo: RegionalRiskEventRepository,
    ) -> None:
        self.task_repo = task_repo
        self.station_repo = station_repo
        self.risk_event_repo = risk_event_repo
        self.regional_event_repo = regional_event_repo

    def fuse_task(self, payload: dict) -> ApiResponse[dict]:
        task_id = str(payload.get("taskId") or "").strip()
        if not task_id:
            return ApiResponse(
                success=False, error=ErrorBody(code="MISSING_TASK_ID", message="taskId is required")
            )
        task = self.task_repo.get_task(task_id)
        if task is None:
            return ApiResponse(
                success=False, error=ErrorBody(code="TASK_NOT_FOUND", message="Task not found")
            )
        station_map = {
            station.station_code: station
            for station in self.station_repo.list_by_project(task.project_id)
            if station.latitude is not None and station.longitude is not None
        }
        station_events = [
            event
            for event in self.risk_event_repo.list_by_project(task.project_id, task.id)
            if event.assessment.risk_level in {RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.SEVERE}
            and event.station_id in station_map
        ]
        regional_events = self._fuse(task.project_id, task.id, station_events, station_map)
        self.regional_event_repo.replace_for_task(task.id, regional_events)
        return ApiResponse(
            success=True,
            data={
                "taskId": task.id,
                "methodVersion": METHOD_VERSION,
                "regionalEventCount": len(regional_events),
                "events": [event.model_dump(mode="json") for event in regional_events],
            },
        )

    def list_events(self, payload: dict) -> ApiResponse[list[dict]]:
        project_id = str(payload.get("projectId") or "").strip()
        if not project_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_PROJECT_ID", message="projectId is required"),
            )
        events = self.regional_event_repo.list_by_project(project_id, payload.get("taskId"))
        return ApiResponse(success=True, data=[event.model_dump(mode="json") for event in events])

    def _fuse(
        self, project_id: str, task_id: str, events: list, station_map: dict
    ) -> list[RegionalRiskEvent]:
        if len(events) < MIN_SUPPORTING_STATIONS:
            return []
        parent = list(range(len(events)))

        def find(index: int) -> int:
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        def union(left: int, right: int) -> None:
            root_left, root_right = find(left), find(right)
            if root_left != root_right:
                parent[root_right] = root_left

        for left, event_left in enumerate(events):
            for right in range(left + 1, len(events)):
                event_right = events[right]
                if self._is_near(event_left, event_right, station_map):
                    union(left, right)

        clusters: dict[int, list] = {}
        for index, event in enumerate(events):
            clusters.setdefault(find(index), []).append(event)

        out: list[RegionalRiskEvent] = []
        for cluster_members in clusters.values():
            for members in self._split_long_cluster(cluster_members):
                event = self._build_regional_event(project_id, task_id, members, station_map)
                if event is not None:
                    out.append(event)
        return sorted(out, key=lambda event: event.start_at)

    def _build_regional_event(
        self,
        project_id: str,
        task_id: str,
        members: list,
        station_map: dict,
    ) -> RegionalRiskEvent | None:
        stations = sorted({event.station_id for event in members if event.station_id})
        if len(stations) < MIN_SUPPORTING_STATIONS:
            return None
        coordinates = [
            (station_map[code].latitude, station_map[code].longitude) for code in stations
        ]
        start_at = min(event.start_at for event in members if event.start_at)
        max_end_at = max(event.end_at for event in members if event.end_at)
        end_at = min(
            self._parse(max_end_at),
            self._parse(start_at) + MAX_REGIONAL_DURATION,
        ).isoformat().replace("+00:00", "Z")
        base_score = max(event.assessment.score for event in members)
        score = min(1.0, base_score + 0.05 * (len(stations) - MIN_SUPPORTING_STATIONS))
        confidence = min(
            0.95,
            sum(event.assessment.confidence_score for event in members) / len(members)
            + 0.05 * (len(stations) - MIN_SUPPORTING_STATIONS),
        )
        risk_level = self._risk_level(score)
        centroid_latitude = sum(latitude for latitude, _ in coordinates) / len(coordinates)
        centroid_longitude = sum(longitude for _, longitude in coordinates) / len(coordinates)
        return RegionalRiskEvent(
            id=make_id("region"),
            project_id=project_id,
            task_id=task_id,
            start_at=start_at,
            end_at=end_at,
            risk_level=risk_level,
            score=round(score, 4),
            confidence_score=round(confidence, 2),
            station_ids=stations,
            member_event_ids=[event.id for event in members],
            centroid_latitude=centroid_latitude,
            centroid_longitude=centroid_longitude,
            method_version=METHOD_VERSION,
            summary=(
                f"{len(stations)} 个站点在 {start_at} 至 {end_at} 出现时空一致扰动；"
                f"区域风险 {risk_level.value}，可信度 {confidence:.0%}。"
            ),
            created_at=utc_now(),
        )

    @staticmethod
    def _split_long_cluster(members: list) -> list[list]:
        ordered = sorted(members, key=lambda event: event.start_at or "")
        if not ordered:
            return []
        chunks: list[list] = []
        current = [ordered[0]]
        chunk_start = RegionalEventService._parse(ordered[0].start_at)
        for event in ordered[1:]:
            if RegionalEventService._parse(event.start_at) - chunk_start > MAX_REGIONAL_DURATION:
                chunks.append(current)
                current = [event]
                chunk_start = RegionalEventService._parse(event.start_at)
            else:
                current.append(event)
        chunks.append(current)
        return chunks

    def _is_near(self, left, right, station_map: dict) -> bool:
        if not left.start_at or not left.end_at or not right.start_at or not right.end_at:
            return False
        left_start, left_end = self._parse(left.start_at), self._parse(left.end_at)
        right_start, right_end = self._parse(right.start_at), self._parse(right.end_at)
        if left_start > right_end + MAX_TIME_GAP or right_start > left_end + MAX_TIME_GAP:
            return False
        left_station = station_map[left.station_id]
        right_station = station_map[right.station_id]
        return (
            self._distance_km(
                left_station.latitude,
                left_station.longitude,
                right_station.latitude,
                right_station.longitude,
            )
            <= MAX_STATION_DISTANCE_KM
        )

    @staticmethod
    def _parse(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    @staticmethod
    def _distance_km(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
        lat_a, lon_a, lat_b, lon_b = map(radians, (lat_a, lon_a, lat_b, lon_b))
        haversine = (
            sin((lat_b - lat_a) / 2) ** 2 + cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
        )
        return 6371.0 * 2.0 * asin(sqrt(haversine))

    @staticmethod
    def _risk_level(score: float) -> RiskLevel:
        if score >= 0.9:
            return RiskLevel.SEVERE
        if score >= 0.7:
            return RiskLevel.HIGH
        return RiskLevel.MEDIUM
