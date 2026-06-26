"""Rule-based, explainable ionospheric disturbance diagnosis."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from isd.application.ids import make_id, utc_now
from isd.application.risk_flags import derive_result_risk_flags
from isd.domain.enums import MetricKey, RiskLevel
from isd.domain.models import ApiResponse, ErrorBody, EvidenceItem, RiskAssessment, RiskEvent
from isd.infrastructure.filesystem.result_store import ResultStore
from isd.infrastructure.repositories.result_repository import ResultRepository
from isd.infrastructure.repositories.risk_event_repository import RiskEventRepository
from isd.infrastructure.repositories.task_repository import TaskRepository


METHOD_VERSION = "rules-v1"
SAMPLING_INTERVAL_SECONDS = 30.0
EVENT_WINDOW_MINUTES = 5.0
MIN_EVENT_DURATION_MINUTES = 2.0
MIN_TRIGGER_METRICS = 2

# AATR and DIXSG remain diagnostic context metrics in v1. They are not used as
# high-temporal-resolution event triggers, matching the existing report logic.
METRIC_RULES: dict[MetricKey, tuple[float, float]] = {
    MetricKey.SIGMA_PHI_F: (0.5, 0.40),
    MetricKey.S4C: (0.25, 0.30),
    MetricKey.ROTI: (0.5, 0.20),
    MetricKey.IAATR: (0.2, 0.10),
}


class DiagnosisService:
    def __init__(
        self,
        *,
        task_repo: TaskRepository,
        result_repo: ResultRepository,
        event_repo: RiskEventRepository,
        result_store: ResultStore,
        workspace_root: Path,
    ) -> None:
        self.task_repo = task_repo
        self.result_repo = result_repo
        self.event_repo = event_repo
        self.result_store = result_store
        self.workspace_root = workspace_root

    def diagnose_task(self, payload: dict) -> ApiResponse[dict]:
        task_id = str(payload.get("taskId") or "").strip()
        if not task_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_TASK_ID", message="taskId is required"),
            )
        task = self.task_repo.get_task(task_id)
        if task is None:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="TASK_NOT_FOUND", message="Task not found"),
            )

        results = self.result_repo.list_results(task.project_id, task.id)
        subtasks = {subtask.id: subtask for subtask in self.task_repo.list_subtasks(task.id)}
        events, evidence = self._derive_events(task, results, subtasks)
        self.event_repo.replace_for_task(task.id, events, evidence)
        return ApiResponse(
            success=True,
            data={
                "taskId": task.id,
                "methodVersion": METHOD_VERSION,
                "eventCount": len(events),
                "events": [event.model_dump(mode="json") for event in events],
            },
        )

    def list_events(self, payload: dict) -> ApiResponse[list[dict]]:
        project_id = str(payload.get("projectId") or "").strip()
        if not project_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_PROJECT_ID", message="projectId is required"),
            )
        events = self.event_repo.list_by_project(project_id, payload.get("taskId"))
        return ApiResponse(success=True, data=[event.model_dump(mode="json") for event in events])

    def get_event(self, payload: dict) -> ApiResponse[dict]:
        event_id = str(payload.get("eventId") or "").strip()
        if not event_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_EVENT_ID", message="eventId is required"),
            )
        event = self.event_repo.get(event_id)
        if event is None:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="RISK_EVENT_NOT_FOUND", message="Risk event not found"),
            )
        return ApiResponse(
            success=True,
            data={
                "event": event.model_dump(mode="json"),
                "evidence": [
                    item.model_dump(mode="json") for item in self.event_repo.list_evidence(event_id)
                ],
            },
        )

    def _derive_events(self, task, results, subtasks: dict) -> tuple[list[RiskEvent], list[EvidenceItem]]:
        groups: dict[tuple[str | None, str | None, str | None], list] = defaultdict(list)
        for result in results:
            if result.metric in METRIC_RULES:
                groups[(result.sub_task_id, result.station_id, result.system.value if result.system else None)].append(
                    result
                )

        events: list[RiskEvent] = []
        evidence_items: list[EvidenceItem] = []
        for (subtask_id, station_id, system), group_results in groups.items():
            event_date = getattr(subtasks.get(subtask_id), "date", task.config.date_range.start)
            group_events, group_evidence = self._derive_group_events(
                task=task,
                subtask_id=subtask_id,
                station_id=station_id,
                system=system,
                event_date=event_date,
                results=group_results,
            )
            events.extend(group_events)
            evidence_items.extend(group_evidence)
        return events, evidence_items

    def _derive_group_events(
        self,
        *,
        task,
        subtask_id: str | None,
        station_id: str | None,
        system: str | None,
        event_date: str,
        results: list,
    ) -> tuple[list[RiskEvent], list[EvidenceItem]]:
        masks: dict[MetricKey, np.ndarray] = {}
        peaks: dict[MetricKey, float | None] = {}
        result_by_metric: dict[MetricKey, object] = {}
        quality_notes: list[str] = []

        for result in results:
            signal = self._load_signal(result)
            if signal is None:
                quality_notes.append(f"{result.metric.value}:RESULT_DATA_UNAVAILABLE")
                continue
            mask, peak = signal
            if mask.any():
                masks[result.metric] = mask
                peaks[result.metric] = peak
                result_by_metric[result.metric] = result
            quality_notes.extend(derive_result_risk_flags(result.model_dump(mode="json")))
            if result.stats.missing_ratio is not None and result.stats.missing_ratio >= 0.9:
                quality_notes.append(f"{result.metric.value}:HIGH_MISSING_RATIO")

        if len(masks) < MIN_TRIGGER_METRICS:
            return [], []

        masks = self._align_masks(masks)
        raw_segments = self._event_segments(masks)
        if not raw_segments:
            return [], []

        quality_notes = list(dict.fromkeys(quality_notes))
        events: list[RiskEvent] = []
        evidence_items: list[EvidenceItem] = []
        for segment_start, segment_end in raw_segments:
            event_start, event_end, triggered = self._actual_event_bounds(
                masks, segment_start, segment_end
            )
            if len(triggered) < MIN_TRIGGER_METRICS:
                continue

            score = sum(METRIC_RULES[metric][1] for metric in triggered)
            risk_level = self._risk_level(score)
            confidence = self._confidence_score(results, triggered, quality_notes)
            event_id = make_id("risk")
            start_at = self._timestamp(event_date, event_start)
            end_at = self._timestamp(event_date, event_end)
            assessment = RiskAssessment(
                risk_level=risk_level,
                score=round(score, 4),
                confidence_score=confidence,
                evidence_count=len(triggered),
                method_version=METHOD_VERSION,
            )
            summary = self._summary(station_id, start_at, end_at, risk_level, triggered, confidence)
            event = RiskEvent(
                id=event_id,
                project_id=task.project_id,
                task_id=task.id,
                sub_task_id=subtask_id,
                station_id=station_id,
                system=system,
                start_epoch=event_start,
                end_epoch=event_end,
                start_at=start_at,
                end_at=end_at,
                assessment=assessment,
                triggered_metrics=sorted(triggered, key=lambda metric: -METRIC_RULES[metric][1]),
                summary=summary,
                quality_notes=quality_notes,
                created_at=utc_now(),
            )
            events.append(event)
            for metric in event.triggered_metrics:
                threshold, weight = METRIC_RULES[metric]
                peak = peaks.get(metric)
                evidence_items.append(
                    EvidenceItem(
                        id=make_id("evidence"),
                        event_id=event_id,
                        result_id=result_by_metric[metric].id,
                        metric=metric,
                        station_id=station_id,
                        threshold=threshold,
                        peak_value=peak,
                        exceedance_ratio=round(peak / threshold, 4) if peak is not None else None,
                        weight=weight,
                        detail={
                            "eventStartEpoch": event_start,
                            "eventEndEpoch": event_end,
                            "minimumDurationMinutes": MIN_EVENT_DURATION_MINUTES,
                            "windowMinutes": EVENT_WINDOW_MINUTES,
                        },
                    )
                )
        return events, evidence_items

    def _load_signal(self, result) -> tuple[np.ndarray, float | None] | None:
        try:
            data = self.result_store.load(str(self._resolve_data_path(result.data_path)))
            values = np.asarray(data.get("values"), dtype=float)
        except Exception:  # noqa: BLE001 - converted into an explicit quality note
            return None
        if values.ndim == 0 or values.shape[0] == 0:
            return None

        threshold, _ = METRIC_RULES[result.metric]
        min_epochs = max(1, int(MIN_EVENT_DURATION_MINUTES * 60 / SAMPLING_INTERVAL_SECONDS))
        if values.ndim == 1:
            mask = self._mask_consecutive_above(values, threshold, min_epochs)
        else:
            values = values.reshape(values.shape[0], -1)
            mask = np.zeros(values.shape[0], dtype=bool)
            for satellite_values in values.T:
                mask |= self._mask_consecutive_above(satellite_values, threshold, min_epochs)
        if not mask.any():
            return mask, None
        peak_values = values[mask] if values.ndim == 1 else values[mask, :]
        finite = peak_values[np.isfinite(peak_values)]
        return mask, float(np.max(finite)) if finite.size else None

    def _resolve_data_path(self, data_path: str) -> Path:
        path = Path(data_path)
        if path.exists():
            return path
        parts = path.parts
        workspace_index = next(
            (index for index, part in enumerate(parts) if part.lower() == "workspace"),
            None,
        )
        if workspace_index is not None:
            candidate = self.workspace_root.parent.joinpath(*parts[workspace_index:])
            if candidate.exists():
                return candidate
        return path

    @staticmethod
    def _mask_consecutive_above(values: np.ndarray, threshold: float, min_epochs: int) -> np.ndarray:
        mask = np.zeros(values.shape[0], dtype=bool)
        above = np.isfinite(values) & (values > threshold)
        start = 0
        while start < values.shape[0]:
            if not above[start]:
                start += 1
                continue
            end = start
            while end < values.shape[0] and above[end]:
                end += 1
            if end - start >= min_epochs:
                mask[start:end] = True
            start = end
        return mask

    @staticmethod
    def _align_masks(masks: dict[MetricKey, np.ndarray]) -> dict[MetricKey, np.ndarray]:
        length = max(mask.shape[0] for mask in masks.values())
        out: dict[MetricKey, np.ndarray] = {}
        for metric, mask in masks.items():
            if mask.shape[0] == length:
                out[metric] = mask
                continue
            padded = np.zeros(length, dtype=bool)
            padded[: mask.shape[0]] = mask
            out[metric] = padded
        return out

    @staticmethod
    def _event_segments(masks: dict[MetricKey, np.ndarray]) -> list[tuple[int, int]]:
        epoch_count = max(mask.shape[0] for mask in masks.values())
        window_epochs = max(1, int(EVENT_WINDOW_MINUTES * 60 / SAMPLING_INTERVAL_SECONDS))
        event_windows = np.zeros(epoch_count, dtype=bool)
        for start in range(max(0, epoch_count - window_epochs + 1)):
            trigger_count = sum(mask[start : start + window_epochs].any() for mask in masks.values())
            event_windows[start] = trigger_count >= MIN_TRIGGER_METRICS

        segments: list[tuple[int, int]] = []
        index = 0
        while index < event_windows.shape[0]:
            if not event_windows[index]:
                index += 1
                continue
            start = index
            while index < event_windows.shape[0] and event_windows[index]:
                index += 1
            segments.append((start, min(index + window_epochs - 2, epoch_count - 1)))
        return segments

    @staticmethod
    def _actual_event_bounds(
        masks: dict[MetricKey, np.ndarray], start: int, end: int
    ) -> tuple[int, int, set[MetricKey]]:
        union = np.zeros(end - start + 1, dtype=bool)
        triggered: set[MetricKey] = set()
        for metric, mask in masks.items():
            segment = mask[start : end + 1]
            if segment.any():
                triggered.add(metric)
                union |= segment
        indices = np.flatnonzero(union)
        return start + int(indices[0]), start + int(indices[-1]), triggered

    @staticmethod
    def _risk_level(score: float) -> RiskLevel:
        if score >= 0.9:
            return RiskLevel.SEVERE
        if score >= 0.7:
            return RiskLevel.HIGH
        if score >= 0.5:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    @staticmethod
    def _confidence_score(results: list, triggered: set[MetricKey], quality_notes: list[str]) -> float:
        chain_scores = {"FORMAL": 0.9, "DEGRADED": 0.65, "EXPERIMENTAL": 0.45}
        chain_score = min(
            (chain_scores.get(result.chain_level.value, 0.45) for result in results),
            default=0.45,
        )
        evidence_score = min(0.95, 0.55 + 0.1 * len(triggered))
        score = min(chain_score, evidence_score)
        if any(note.endswith("HIGH_MISSING_RATIO") for note in quality_notes):
            score -= 0.05
        return round(max(0.0, score), 2)

    @staticmethod
    def _timestamp(event_date: str, epoch: int) -> str | None:
        try:
            start = datetime.fromisoformat(event_date).replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        return (start + timedelta(seconds=epoch * SAMPLING_INTERVAL_SECONDS)).isoformat().replace(
            "+00:00", "Z"
        )

    @staticmethod
    def _summary(
        station_id: str | None,
        start_at: str | None,
        end_at: str | None,
        risk_level: RiskLevel,
        triggered: set[MetricKey],
        confidence: float,
    ) -> str:
        metrics = "、".join(metric.value for metric in sorted(triggered, key=lambda item: item.value))
        station = station_id or "未知站点"
        time_range = f"{start_at or '未知时间'} 至 {end_at or '未知时间'}"
        return (
            f"{station} 在 {time_range} 检出 {risk_level.value} 级电离层扰动风险；"
            f"触发指标：{metrics}；处理可信度 {confidence:.0%}。"
        )
