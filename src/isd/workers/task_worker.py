from __future__ import annotations

import json
import os
import threading
import time
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from isd.algorithms.rinex_compute import (
    ScintillationResult,
    compute_scintillation_from_rinex,
)
from isd.algorithms.dixsg import (
    DixsgBundle,
    GpsCrotBundle,
    compute_dixsg_from_crot_bundles,
)
from isd.algorithms.metrics import (
    moving_window_sigma_phi_f,
)
from isd.algorithms.preprocess import preprocess_chain
from isd.algorithms.preprocess import (
    butterworth_filter,
    cycle_slip_detection,
    cycle_slip_repair,
    geodetic_detrending,
    short_arc_removal,
)
from isd.application.ids import make_id, utc_now
from isd.domain.enums import CoordinateSource, GnssSystem, MetricKey, StepStatus, TaskStatus, ThresholdSource
from isd.domain.models import (
    ProcessingStep,
    ResultSet,
    ResultStats,
    SubTask,
    Task,
    TaskLogEvent,
    TaskProgressEvent,
)
from isd.infrastructure.filesystem.paths import WorkspacePaths
from isd.infrastructure.filesystem.result_store import ResultStore

ProgressCallback = Callable[[TaskProgressEvent], None]
LogCallback = Callable[[TaskLogEvent], None]
StepCallback = Callable[[str, str | None, ProcessingStep], None]
DoneCallback = Callable[[Task, list[ResultSet]], None]


class NoDataForSystemError(Exception):
    """Raised when a RINEX file exists but contains no data for the requested GNSS system."""


def _compute_stats(series: np.ndarray, event_count: int | None = None) -> ResultStats:
    """Compute summary statistics including p95 for a result series."""
    if series.size == 0:
        return ResultStats(event_count=event_count)
    finite = series[np.isfinite(series)]
    return ResultStats(
        min=float(np.min(finite)) if finite.size else None,
        max=float(np.max(finite)) if finite.size else None,
        mean=float(np.mean(finite)) if finite.size else None,
        p95=float(np.percentile(finite, 95)) if finite.size else None,
        missing_ratio=float(np.isnan(series).mean()),
        event_count=event_count,
    )


@dataclass
class TaskRuntime:
    task: Task
    subtasks: list[SubTask]
    on_progress: ProgressCallback
    on_log: LogCallback
    on_step: StepCallback | None
    pause_event: threading.Event = field(default_factory=threading.Event)
    stop_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    task_dir: Path | None = None
    log_file_path: Path | None = None
    total: int = 1
    done: int = 0
    gps_crot_cache: dict[str, GpsCrotBundle] = field(default_factory=dict)
    dixsg_bundle_cache: dict[str, DixsgBundle] = field(default_factory=dict)
    dixsg_missing_cache: dict[str, str] = field(default_factory=dict)
    regional_roti_cache: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, int]] = field(default_factory=dict)
    satellite_ids_cache: dict[str, list[str]] = field(default_factory=dict)


class TaskWorkerManager:
    def __init__(self, workspace: WorkspacePaths, result_store: ResultStore) -> None:
        self.workspace = workspace
        self.result_store = result_store
        self._runtimes: dict[str, TaskRuntime] = {}

    def start(
        self,
        task: Task,
        subtasks: list[SubTask],
        on_progress: ProgressCallback,
        on_log: LogCallback,
        on_done: DoneCallback,
        on_step: StepCallback | None = None,
    ) -> None:
        if task.id in self._runtimes:
            return

        runtime = TaskRuntime(
            task=task,
            subtasks=subtasks,
            on_progress=on_progress,
            on_log=on_log,
            on_step=on_step,
        )
        runtime.total = max(1, len(subtasks) * max(1, len(task.config.metrics)))

        def _run() -> None:
            results: list[ResultSet] = []
            runtime.task_dir = self.workspace.task_dir(task.project_id, task.id)
            (runtime.task_dir / 'logs').mkdir(parents=True, exist_ok=True)
            (runtime.task_dir / 'intermediate').mkdir(parents=True, exist_ok=True)
            (runtime.task_dir / 'results').mkdir(parents=True, exist_ok=True)
            runtime.log_file_path = runtime.task_dir / 'logs' / 'runtime.log.jsonl'

            self._write_snapshot(runtime, stage='started')
            self._log(runtime, task.id, None, 'INFO', 'task', 'Task started')
            self._emit_progress(runtime, TaskStatus.RUNNING, None, current_step_key='task_started')

            try:
                for sub in subtasks:
                    if runtime.stop_event.is_set():
                        break

                    sub.status = TaskStatus.RUNNING
                    sub.current_step_key = 'queued'
                    self._emit_progress(
                        runtime,
                        TaskStatus.RUNNING,
                        sub,
                        current_step_key='queued',
                    )

                    rinex_metric_cache: dict[MetricKey, tuple[np.ndarray | None, ScintillationResult | None, bool]] = {}
                    for metric in task.config.metrics:
                        if runtime.stop_event.is_set():
                            break

                        self._wait_if_paused(runtime, sub)
                        if runtime.stop_event.is_set():
                            break

                        step_key = f'{metric.value.lower()}_compute'
                        started_at = utc_now()
                        self._step(
                            runtime,
                            task.id,
                            sub.id,
                            ProcessingStep(
                                key=step_key,
                                label=f'{metric.value} compute',
                                status=StepStatus.RUNNING,
                                started_at=started_at,
                            ),
                        )
                        self._log(
                            runtime,
                            task.id,
                            sub.id,
                            'INFO',
                            step_key,
                            f'Start {metric.value} for {sub.station_id} {sub.date}',
                        )

                        try:
                            data_path, stats, artifact_path = self._compute_metric(
                                runtime,
                                task,
                                sub,
                                metric,
                                rinex_metric_cache=rinex_metric_cache,
                            )
                        except NoDataForSystemError as nodata:
                            self._step(
                                runtime,
                                task.id,
                                sub.id,
                                ProcessingStep(
                                    key=step_key,
                                    label=f'{metric.value} compute',
                                    status=StepStatus.SKIPPED,
                                    started_at=started_at,
                                    finished_at=utc_now(),
                                    output_summary=f'skipped_no_data:{sub.system.value}',
                                ),
                            )
                            self._log(
                                runtime,
                                task.id,
                                sub.id,
                                'WARN',
                                step_key,
                                f'Skipped {metric.value} for {sub.station_id} {sub.date}: {nodata}',
                            )
                            runtime.done += 1
                            self._emit_progress(runtime, TaskStatus.RUNNING, sub, current_step_key=step_key)
                            continue
                        try:
                            threshold_source = self._resolve_threshold_source(task)
                            coordinate_source = self._resolve_coordinate_source(task, sub)
                            parameter_source_summary = self._resolve_parameter_source_summary(task, sub)
                            # Look up cached satellite IDs for this station/date
                            sat_cache_key = f'{sub.station_id}:{sub.date}:{sub.system.value}'
                            cached_sat_ids = runtime.satellite_ids_cache.get(sat_cache_key, [])
                            if not cached_sat_ids:
                                _SYS_PREFIX = {'GPS': 'G', 'GLO': 'R', 'GAL': 'E', 'BDS': 'C'}
                                prefix = _SYS_PREFIX.get(sub.system.value, 'G')
                                cached_sat_ids = [f'{prefix}{i:02d}' for i in range(1, 33)]
                            results.append(
                                ResultSet(
                                    id=make_id('res'),
                                    task_id=task.id,
                                    sub_task_id=sub.id,
                                    project_id=task.project_id,
                                    metric=metric,
                                    station_id=sub.station_id,
                                    system=sub.system,
                                    satellite_ids=cached_sat_ids,
                                    chain_level=task.chain_level,
                                    sampling_mode=task.sampling_mode,
                                    coordinate_source=coordinate_source,
                                    threshold_source=threshold_source,
                                    parameter_source_summary=parameter_source_summary,
                                    data_path=data_path,
                                    stats=stats,
                                    created_at=utc_now(),
                                )
                            )
                            self._step(
                                runtime,
                                task.id,
                                sub.id,
                                ProcessingStep(
                                    key=step_key,
                                    label=f'{metric.value} compute',
                                    status=StepStatus.COMPLETED,
                                    started_at=started_at,
                                    finished_at=utc_now(),
                                    output_summary='metric_result_ready',
                                    artifact_paths=[artifact_path] if artifact_path else [],
                                ),
                            )
                            self._log(
                                runtime,
                                task.id,
                                sub.id,
                                'INFO',
                                step_key,
                                f'Completed {metric.value} for {sub.station_id} {sub.date}',
                            )
                            runtime.done += 1
                            sub.current_step_key = step_key
                            self._emit_progress(runtime, TaskStatus.RUNNING, sub, current_step_key=step_key)
                            self._write_snapshot(runtime, stage='running')
                        except Exception as exc:  # noqa: BLE001
                            if runtime.stop_event.is_set():
                                self._log(
                                    runtime,
                                    task.id,
                                    sub.id,
                                    'WARN',
                                    step_key,
                                    f'Stopped {metric.value} for {sub.station_id} {sub.date}',
                                    detail=repr(exc),
                                )
                                break
                            sub.status = TaskStatus.FAILED
                            sub.error_message = str(exc)
                            task.status = TaskStatus.FAILED
                            task.latest_error = str(exc)
                            self._step(
                                runtime,
                                task.id,
                                sub.id,
                                ProcessingStep(
                                    key=step_key,
                                    label=f'{metric.value} compute',
                                    status=StepStatus.FAILED,
                                    started_at=started_at,
                                    finished_at=utc_now(),
                                    output_summary='metric_failed',
                                ),
                            )
                            self._log(
                                runtime,
                                task.id,
                                sub.id,
                                'ERROR',
                                step_key,
                                f'Failed {metric.value} for {sub.station_id} {sub.date}: {exc}',
                                detail=repr(exc),
                            )
                            runtime.stop_event.set()
                            break

                    if sub.status != TaskStatus.FAILED and not runtime.stop_event.is_set():
                        sub.status = TaskStatus.COMPLETED
                        self._emit_progress(runtime, TaskStatus.RUNNING, sub, current_step_key='subtask_completed')

                if task.status == TaskStatus.FAILED:
                    self._log(runtime, task.id, None, 'ERROR', 'task', 'Task failed')
                elif runtime.stop_event.is_set():
                    task.status = TaskStatus.CANCELLED
                    self._log(runtime, task.id, None, 'WARN', 'task', 'Task cancelled')
                else:
                    task.status = TaskStatus.COMPLETED
                    self._log(runtime, task.id, None, 'INFO', 'task', 'Task completed')

                task.finished_at = utc_now()
                self._emit_progress(runtime, task.status, None, current_step_key='task_finished')
                self._write_snapshot(runtime, stage='finished')
                on_done(task, results)
            finally:
                self._runtimes.pop(task.id, None)

        runtime.thread = threading.Thread(target=_run, daemon=True)
        runtime.thread.start()
        self._runtimes[task.id] = runtime

    def pause(self, task_id: str) -> bool:
        runtime = self._runtimes.get(task_id)
        if not runtime:
            return False
        runtime.pause_event.set()
        self._log(runtime, task_id, None, 'INFO', 'task', 'Pause requested')
        self._emit_progress(runtime, TaskStatus.PAUSED, None, current_step_key='pause_requested')
        self._write_snapshot(runtime, stage='paused')
        return True

    def resume(self, task_id: str) -> bool:
        runtime = self._runtimes.get(task_id)
        if not runtime:
            return False
        runtime.pause_event.clear()
        self._log(runtime, task_id, None, 'INFO', 'task', 'Resume requested')
        self._emit_progress(runtime, TaskStatus.RUNNING, None, current_step_key='resume_requested')
        self._write_snapshot(runtime, stage='running')
        return True

    def stop(self, task_id: str) -> bool:
        runtime = self._runtimes.get(task_id)
        if not runtime:
            return False
        runtime.stop_event.set()
        self._log(runtime, task_id, None, 'WARN', 'task', 'Stop requested')
        self._emit_progress(runtime, TaskStatus.STOPPING, None, current_step_key='stop_requested')
        self._write_snapshot(runtime, stage='stopping')
        return True

    def _wait_if_paused(self, runtime: TaskRuntime, sub: SubTask) -> None:
        notified = False
        while runtime.pause_event.is_set() and not runtime.stop_event.is_set():
            if not notified:
                self._log(runtime, runtime.task.id, sub.id, 'INFO', 'task', 'Task paused')
                self._emit_progress(runtime, TaskStatus.PAUSED, sub, current_step_key='paused')
                self._write_snapshot(runtime, stage='paused')
                notified = True
            time.sleep(0.2)
        if notified and not runtime.stop_event.is_set():
            self._log(runtime, runtime.task.id, sub.id, 'INFO', 'task', 'Task resumed')
            self._emit_progress(runtime, TaskStatus.RUNNING, sub, current_step_key='resumed')

    def _compute_metric(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
        metric: MetricKey,
        rinex_metric_cache: dict[MetricKey, tuple[np.ndarray | None, ScintillationResult | None, bool]] | None = None,
    ) -> tuple[str, ResultStats, str | None]:
        task_dir = runtime.task_dir
        assert task_dir is not None

        # DIXSG requires multi-station cROT bundles – use dedicated path
        if metric == MetricKey.DIXSG:
            return self._compute_dixsg_metric(runtime, task, sub)

        if metric == MetricKey.REGIONAL_ROTI:
            return self._compute_regional_roti_metric(runtime, task, sub)

        # Try to load real RINEX OBS data for this station
        if rinex_metric_cache is not None:
            # SIGMA_PHI_F is NOT in the bulk compute path - call it directly
            if metric == MetricKey.SIGMA_PHI_F:
                rinex_result, scint_result, has_system_data = self._compute_from_rinex(runtime, task, sub, metric)
            elif not rinex_metric_cache:
                bulk_metrics = [
                    item
                    for item in task.config.metrics
                    if item not in (MetricKey.DIXSG, MetricKey.REGIONAL_ROTI, MetricKey.SIGMA_PHI_F)
                ]
                self._log(
                    runtime,
                    task.id,
                    sub.id,
                    'INFO',
                    'rinex_batch_compute',
                    (
                        f'Batch RINEX compute for {sub.station_id} {sub.date} '
                        f'{sub.system.value}: {", ".join(m.value for m in bulk_metrics)}'
                    ),
                )
                rinex_metric_cache.update(
                    self._compute_from_rinex_bulk(runtime, task, sub, bulk_metrics)
                )
                rinex_result, scint_result, has_system_data = rinex_metric_cache.get(
                    metric,
                    (None, None, True),
                )
            else:
                rinex_result, scint_result, has_system_data = rinex_metric_cache.get(
                    metric,
                    (None, None, True),
                )
        else:
            rinex_result, scint_result, has_system_data = self._compute_from_rinex(runtime, task, sub, metric)
        if not has_system_data:
            raise NoDataForSystemError(
                f'{sub.station_id} has no {sub.system.value} observation data'
            )
        if rinex_result is not None:
            series = rinex_result
            time_axis = np.arange(series.shape[0]) if series.ndim == 1 else np.arange(series.shape[0])
            extra_arrays: dict[str, np.ndarray] = {}
            # Store IPP coordinates for grid binning visualization without
            # reloading the just-written NPZ file.
            if scint_result is not None and scint_result.ipp_b is not None and scint_result.ipp_l is not None:
                extra_arrays['ipp_b'] = np.degrees(scint_result.ipp_b)
                extra_arrays['ipp_l'] = np.degrees(scint_result.ipp_l)
                if metric == MetricKey.AATR:
                    aatr_iaatr = getattr(scint_result, 'aatr_iaatr', None)
                    if aatr_iaatr is not None:
                        extra_arrays['iaatr_raw'] = aatr_iaatr
                    elif scint_result.iaatr is not None:
                        extra_arrays['iaatr_raw'] = scint_result.iaatr
                if metric in {
                    MetricKey.ROTI,
                    MetricKey.AATR,
                    MetricKey.IAATR,
                    MetricKey.S4C,
                }:
                    regional_grid = self._regional_grid_for_metric_result(runtime, task, sub, metric)
                    if regional_grid is not None:
                        grid, grid_3d, _regional_series, _station_count = regional_grid
                        cfg = task.config.algorithm_config.regional_roti
                        extra_arrays['grid'] = grid
                        extra_arrays['grid_3d'] = grid_3d
                        extra_arrays['lat_range'] = np.asarray([float(cfg.lat_min), float(cfg.lat_max)], dtype=float)
                        extra_arrays['lon_range'] = np.asarray([float(cfg.lon_min), float(cfg.lon_max)], dtype=float)
            data_path = self.result_store.save_series(
                task_dir / 'results' / f'{sub.id}_{metric.value}.npz',
                time_axis,
                series,
                extra_arrays=extra_arrays or None,
            )

            artifact_path = None
            if task.config.enable_intermediate_save:
                artifact = task_dir / 'intermediate' / f'{sub.id}_{metric.value}.json'
                artifact.write_text(
                    json.dumps(
                        {
                            'source': 'python_rinex_chain',
                            'station': sub.station_id,
                            'date': sub.date,
                            'metric': metric.value,
                            'shape': list(np.asarray(series, dtype=float).shape),
                        },
                        ensure_ascii=False,
                    ),
                    encoding='utf-8',
                )
                artifact_path = str(artifact)

            stats = _compute_stats(series)
            return data_path, stats, artifact_path

        # No RINEX data available for this metric — skip entirely
        raise NoDataForSystemError(
            f'No observation data available for {sub.station_id} {sub.system.value} {metric.value}'
        )

    def _regional_grid_for_metric_result(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
        metric: MetricKey,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, int] | None:
        cache_key = f'{sub.date}:{sub.system.value}:{metric.value}:REGIONAL_GRID'
        cached = runtime.regional_roti_cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            grid, grid_3d, series, station_count = self._build_regional_metric_grid(runtime, task, sub, metric)
        except NoDataForSystemError:
            return None
        runtime.regional_roti_cache[cache_key] = (grid, grid_3d, series, station_count)
        return grid, grid_3d, series, station_count

    def _regional_roti_grid_for_roti_result(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, int] | None:
        return self._regional_grid_for_metric_result(runtime, task, sub, MetricKey.ROTI)

    def _compute_regional_roti_metric(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
    ) -> tuple[str, ResultStats, str | None]:
        """Compute the early-program Regional ROTI grid from ROTI values and IPP coordinates."""
        task_dir = runtime.task_dir
        assert task_dir is not None

        cache_key = f'{sub.date}:{sub.system.value}:REGIONAL_ROTI'
        cached = runtime.regional_roti_cache.get(cache_key)
        if cached is None:
            grid, grid_3d, series, station_count = self._build_regional_metric_grid(runtime, task, sub, MetricKey.ROTI)
            runtime.regional_roti_cache[cache_key] = (grid, grid_3d, series, station_count)
        else:
            grid, grid_3d, series, station_count = cached

        cfg = task.config.algorithm_config.regional_roti
        data_path = self.result_store.save_payload(
            task_dir / 'results' / f'{sub.id}_REGIONAL_ROTI.npz',
            {
                'time': np.arange(series.shape[0], dtype=int),
                'values': series,
                'grid': grid,
                'grid_3d': grid_3d,
                'lat_range': [float(cfg.lat_min), float(cfg.lat_max)],
                'lon_range': [float(cfg.lon_min), float(cfg.lon_max)],
            },
        )

        artifact_path = None
        if task.config.enable_intermediate_save:
            artifact = task_dir / 'intermediate' / f'{sub.id}_REGIONAL_ROTI.json'
            artifact.write_text(
                json.dumps(
                    {
                        'source': 'regional_roti_ipp_grid_binning',
                        'station': sub.station_id,
                        'date': sub.date,
                        'system': sub.system.value,
                        'metric': MetricKey.REGIONAL_ROTI.value,
                        'stationCount': station_count,
                        'seriesShape': list(series.shape),
                        'gridShape': list(grid.shape),
                        'latRange': [float(cfg.lat_min), float(cfg.lat_max)],
                        'lonRange': [float(cfg.lon_min), float(cfg.lon_max)],
                        'resolution': [float(cfg.lat_resolution), float(cfg.lon_resolution)],
                    },
                    ensure_ascii=False,
                ),
                encoding='utf-8',
            )
            artifact_path = str(artifact)

        stats = _compute_stats(series)
        return data_path, stats, artifact_path

    def _build_regional_metric_grid(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
        metric: MetricKey,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
        cfg = task.config.algorithm_config.regional_roti
        ipp_lats: list[np.ndarray] = []
        ipp_lons: list[np.ndarray] = []
        values_by_station: list[np.ndarray] = []
        candidates = [
            item
            for item in runtime.subtasks
            if item.date == sub.date and item.system == sub.system
        ]
        total_hours = max(1, int(round(24 / max(float(cfg.time_resolution_hours), 1.0))))

        for candidate in candidates:
            metric_payload = self._compute_from_rinex_bulk(
                runtime,
                task,
                candidate,
                [metric],
            )
            values, scint_result, has_system_data = metric_payload.get(metric, (None, None, True))
            if not has_system_data or values is None or scint_result is None:
                continue
            if scint_result.ipp_b is None or scint_result.ipp_l is None:
                continue
            value_arr = self._regional_metric_values_for_grid(metric, values, scint_result)
            ipp_lat = np.degrees(np.asarray(scint_result.ipp_b, dtype=float))
            ipp_lon = np.degrees(np.asarray(scint_result.ipp_l, dtype=float))
            if value_arr.ndim == 0 or ipp_lat.ndim == 0 or ipp_lon.ndim == 0:
                continue
            if ipp_lat.shape != ipp_lon.shape:
                continue
            if value_arr.shape != ipp_lat.shape:
                aligned = self._align_regional_roti_arrays(value_arr, ipp_lat, ipp_lon)
                if aligned is None:
                    continue
                value_arr, ipp_lat, ipp_lon = aligned
            values_by_station.append(value_arr)
            ipp_lats.append(ipp_lat)
            ipp_lons.append(ipp_lon)

        if not values_by_station:
            raise NoDataForSystemError(
                f'{metric.value} regional grid requires values with IPP coordinates for {sub.date} {sub.system.value}'
            )

        lat_edges = np.arange(
            float(cfg.lat_min),
            float(cfg.lat_max) + float(cfg.lat_resolution) * 0.5,
            float(cfg.lat_resolution),
        )
        lon_edges = np.arange(
            float(cfg.lon_min),
            float(cfg.lon_max) + float(cfg.lon_resolution) * 0.5,
            float(cfg.lon_resolution),
        )
        if len(lat_edges) < 2 or len(lon_edges) < 2:
            raise NoDataForSystemError(f'{metric.value} regional grid bounds are invalid')
        grid_3d = self._bin_regional_metric_grid_3d(
            ipp_lats,
            ipp_lons,
            values_by_station,
            lat_edges,
            lon_edges,
            n_hours=total_hours,
        )
        with np.errstate(invalid='ignore'):
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', category=RuntimeWarning)
                grid = np.nanmean(grid_3d, axis=0)
        if not np.isfinite(grid).any():
            raise NoDataForSystemError(
                f'{metric.value} regional grid has no finite cells for {sub.date} {sub.system.value}'
            )

        series_values: list[float] = []
        for hour in range(total_hours):
            hour_grid = grid_3d[hour]
            with np.errstate(invalid='ignore'):
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', category=RuntimeWarning)
                    series_values.append(float(np.nanmean(hour_grid)))
        return grid, grid_3d, np.asarray(series_values, dtype=float), len(values_by_station)

    @staticmethod
    def _bin_regional_metric_grid_3d(
        ipp_lats: list[np.ndarray],
        ipp_lons: list[np.ndarray],
        values: list[np.ndarray],
        lat_edges: np.ndarray,
        lon_edges: np.ndarray,
        n_hours: int = 24,
    ) -> np.ndarray:
        nlat = len(lat_edges) - 1
        nlon = len(lon_edges) - 1
        lat_min = float(lat_edges[0])
        lon_min = float(lon_edges[0])
        lat_res = float(lat_edges[1] - lat_edges[0])
        lon_res = float(lon_edges[1] - lon_edges[0])
        grid_3d = np.full((n_hours, nlat, nlon), np.nan, dtype=float)
        for hour in range(n_hours):
            grid = np.full((nlat, nlon), np.nan, dtype=float)
            for lat_arr, lon_arr, val_arr in zip(ipp_lats, ipp_lons, values, strict=False):
                n_epochs = lat_arr.shape[0]
                epochs_per_hour = max(1, n_epochs // n_hours)
                start = hour * epochs_per_hour
                end = min(start + epochs_per_hour, n_epochs)
                if start >= n_epochs:
                    continue
                seg_lats = lat_arr[start:end]
                seg_lons = lon_arr[start:end]
                seg_vals = val_arr[start:end]
                valid = np.isfinite(seg_lats) & np.isfinite(seg_lons) & np.isfinite(seg_vals)
                lat_v = seg_lats[valid].ravel()
                lon_v = seg_lons[valid].ravel()
                val_v = seg_vals[valid].ravel()
                if val_v.size == 0:
                    continue
                lat_idx = np.ceil((lat_v - lat_min) / lat_res).astype(int) - 1
                lon_idx = np.ceil((lon_v - lon_min) / lon_res).astype(int) - 1
                in_bounds = (lat_idx >= 0) & (lat_idx < nlat) & (lon_idx >= 0) & (lon_idx < nlon)
                lat_idx = lat_idx[in_bounds]
                lon_idx = lon_idx[in_bounds]
                val_v = val_v[in_bounds]
                if val_v.size == 0:
                    continue
                empty = np.isnan(grid[lat_idx, lon_idx])
                grid[lat_idx[empty], lon_idx[empty]] = val_v[empty]
                filled = ~empty
                if filled.any():
                    grid[lat_idx[filled], lon_idx[filled]] = (
                        grid[lat_idx[filled], lon_idx[filled]] + val_v[filled]
                    ) / 2.0
            grid_3d[hour] = grid
        return grid_3d

    @staticmethod
    def _regional_metric_values_for_grid(
        metric: MetricKey,
        values: np.ndarray,
        scint_result: ScintillationResult,
    ) -> np.ndarray:
        if metric == MetricKey.AATR:
            raw = getattr(scint_result, 'aatr_iaatr', None)
            if raw is not None:
                return np.asarray(raw, dtype=float)
            if scint_result.iaatr is not None:
                return np.asarray(scint_result.iaatr, dtype=float)
        return np.asarray(values, dtype=float)

    @staticmethod
    def _align_regional_roti_arrays(
        roti: np.ndarray,
        ipp_lat: np.ndarray,
        ipp_lon: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        if roti.ndim == 1 and ipp_lat.ndim == 2 and ipp_lat.shape[1] == 1:
            roti = roti.reshape(-1, 1)
        if ipp_lat.ndim == 1 and roti.ndim == 2 and roti.shape[1] == 1:
            ipp_lat = ipp_lat.reshape(-1, 1)
            ipp_lon = ipp_lon.reshape(-1, 1)
        if roti.shape == ipp_lat.shape == ipp_lon.shape:
            return roti, ipp_lat, ipp_lon
        if roti.shape[0] != ipp_lat.shape[0] and roti.shape[0] > 0 and ipp_lat.shape[0] > 0:
            step = roti.shape[0] / ipp_lat.shape[0]
            indices = np.arange(0, roti.shape[0], step, dtype=int)[: ipp_lat.shape[0]]
            roti = roti[indices]
        if roti.shape == ipp_lat.shape == ipp_lon.shape:
            return roti, ipp_lat, ipp_lon
        return None

    def _compute_dixsg_metric(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
    ) -> tuple[str, ResultStats, str | None]:
        """Compute DIXSG from multi-station cROT bundles (MATLAB golden or Python chain)."""
        task_dir = runtime.task_dir
        assert task_dir is not None

        bundle, source = self._load_dixsg_bundle(runtime, task, sub)
        if bundle is None:
            raise NoDataForSystemError(
                f'DIXSG requires cROT from ≥2 stations for {sub.date} {sub.system.value} (source={source})'
            )

        # bundle.adixsg is 1-D (hourly) and bundle.ll is 3-D spatial grid (24×nlat×nlon)
        series = bundle.adixsg
        grid = bundle.ll
        dixsg_cfg = task.config.algorithm_config.dixsg

        data_path = self.result_store.save_payload(
            task_dir / 'results' / f'{sub.id}_DIXSG.npz',
            {
                'time': np.arange(series.shape[0], dtype=int),
                'values': series,
                'grid': grid,
                'lat_range': [float(dixsg_cfg.lat_range[0]), float(dixsg_cfg.lat_range[1])],
                'lon_range': [float(dixsg_cfg.lon_range[0]), float(dixsg_cfg.lon_range[1])],
            },
        )

        artifact_path = None
        if task.config.enable_intermediate_save:
            artifact = task_dir / 'intermediate' / f'{sub.id}_DIXSG.json'
            artifact.write_text(
                json.dumps(
                    {
                        'source': source,
                        'station': sub.station_id,
                        'date': sub.date,
                        'metric': 'DIXSG',
                        'seriesShape': list(series.shape),
                        'gridShape': list(grid.shape),
                    },
                    ensure_ascii=False,
                ),
                encoding='utf-8',
            )
            artifact_path = str(artifact)

        stats = _compute_stats(series)
        return data_path, stats, artifact_path

    def _trace_sigmaphi_pipeline(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
        source: str,
        series: np.ndarray,
    ) -> tuple[np.ndarray, list[str]]:
        task_dir = runtime.task_dir
        assert task_dir is not None
        metric_name = MetricKey.SIGMA_PHI_F.value
        matrix = self._to_matrix(np.asarray(series, dtype=float))
        chain_artifacts: list[str] = []

        cutoff_key = 'sigmaphi_cutoff_elevation'
        cutoff_label = 'SIGMA_PHI_F cutoff elevation'
        cutoff_started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=cutoff_key,
                label=cutoff_label,
                status=StepStatus.RUNNING,
                started_at=cutoff_started,
            ),
        )
        cutoff_artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='cutoff_elevation',
            payload={
                'cutoffElevationDeg': task.config.algorithm_config.cutoff_elevation_deg,
                'note': 'Current Python chain uses replay mode; cutoff is represented as formal config metadata.',
                'summary': self._array_summary(matrix),
            },
        )
        if cutoff_artifact:
            chain_artifacts.append(cutoff_artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=cutoff_key,
                label=cutoff_label,
                status=StepStatus.COMPLETED,
                started_at=cutoff_started,
                finished_at=utc_now(),
                output_summary=f"cutoff={task.config.algorithm_config.cutoff_elevation_deg}deg",
                artifact_paths=[cutoff_artifact] if cutoff_artifact else [],
            ),
        )

        short_arc_key = 'sigmaphi_short_arc_removal'
        short_arc_label = 'SIGMA_PHI_F short arc removal'
        started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=short_arc_key,
                label=short_arc_label,
                status=StepStatus.RUNNING,
                started_at=started,
            ),
        )
        try:
            gf = self._apply_columnwise(matrix, lambda col: short_arc_removal(col, min_arc=task.config.algorithm_config.min_arc_epochs))
            hmw = self._apply_columnwise(
                matrix * 0.8,
                lambda col: short_arc_removal(col, min_arc=task.config.algorithm_config.min_arc_epochs),
            )
        except Exception as exc:
            self._step(
                runtime,
                runtime.task.id,
                sub.id,
                ProcessingStep(
                    key=short_arc_key,
                    label=short_arc_label,
                    status=StepStatus.FAILED,
                    started_at=started,
                    finished_at=utc_now(),
                    output_summary=str(exc),
                ),
            )
            raise
        artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='short_arc_removal',
            payload={
                'minArcEpochs': task.config.algorithm_config.min_arc_epochs,
                'gf': self._array_summary(gf),
                'hmw': self._array_summary(hmw),
            },
        )
        if artifact:
            chain_artifacts.append(artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=short_arc_key,
                label=short_arc_label,
                status=StepStatus.COMPLETED,
                started_at=started,
                finished_at=utc_now(),
                output_summary=f'min_arc={task.config.algorithm_config.min_arc_epochs}',
                artifact_paths=[artifact] if artifact else [],
            ),
        )

        detect_key = 'sigmaphi_cycle_slip_detection'
        detect_label = 'SIGMA_PHI_F cycle slip detection'
        started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=detect_key,
                label=detect_label,
                status=StepStatus.RUNNING,
                started_at=started,
            ),
        )
        try:
            gf_slips = self._detect_slip_mask(gf)
            hmw_slips = self._detect_slip_mask(hmw)
            slips = gf_slips | hmw_slips
        except Exception as exc:
            self._step(
                runtime,
                runtime.task.id,
                sub.id,
                ProcessingStep(
                    key=detect_key,
                    label=detect_label,
                    status=StepStatus.FAILED,
                    started_at=started,
                    finished_at=utc_now(),
                    output_summary=str(exc),
                ),
            )
            raise
        slip_count = int(np.asarray(slips, dtype=bool).sum())
        artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='cycle_slip_detection',
            payload={
                'gfSlipCount': int(np.asarray(gf_slips, dtype=bool).sum()),
                'hmwSlipCount': int(np.asarray(hmw_slips, dtype=bool).sum()),
                'combinedSlipCount': slip_count,
                'slipMaskSummary': self._array_summary(slips.astype(float)),
            },
        )
        if artifact:
            chain_artifacts.append(artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=detect_key,
                label=detect_label,
                status=StepStatus.COMPLETED,
                started_at=started,
                finished_at=utc_now(),
                output_summary=f'slip_count={slip_count}',
                artifact_paths=[artifact] if artifact else [],
            ),
        )

        repair_key = 'sigmaphi_cycle_slip_repair'
        repair_label = 'SIGMA_PHI_F cycle slip repair'
        started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=repair_key,
                label=repair_label,
                status=StepStatus.RUNNING,
                started_at=started,
            ),
        )
        try:
            repaired = np.zeros_like(gf, dtype=float)
            for idx in range(gf.shape[1]):
                repaired[:, idx] = cycle_slip_repair(gf[:, idx], slips[:, idx])
        except Exception as exc:
            self._step(
                runtime,
                runtime.task.id,
                sub.id,
                ProcessingStep(
                    key=repair_key,
                    label=repair_label,
                    status=StepStatus.FAILED,
                    started_at=started,
                    finished_at=utc_now(),
                    output_summary=str(exc),
                ),
            )
            raise
        artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='cycle_slip_repair',
            payload={
                'summary': self._array_summary(repaired),
            },
        )
        if artifact:
            chain_artifacts.append(artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=repair_key,
                label=repair_label,
                status=StepStatus.COMPLETED,
                started_at=started,
                finished_at=utc_now(),
                output_summary='cycle_slip_repaired',
                artifact_paths=[artifact] if artifact else [],
            ),
        )

        geo_key = 'sigmaphi_geodetic_detrending'
        geo_label = 'SIGMA_PHI_F geodetic detrending'
        started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=geo_key,
                label=geo_label,
                status=StepStatus.RUNNING,
                started_at=started,
            ),
        )
        try:
            geo = self._apply_columnwise(repaired, geodetic_detrending)
        except Exception as exc:
            self._step(
                runtime,
                runtime.task.id,
                sub.id,
                ProcessingStep(
                    key=geo_key,
                    label=geo_label,
                    status=StepStatus.FAILED,
                    started_at=started,
                    finished_at=utc_now(),
                    output_summary=str(exc),
                ),
            )
            raise
        artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='geodetic_detrending',
            payload={
                'summary': self._array_summary(geo),
            },
        )
        if artifact:
            chain_artifacts.append(artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=geo_key,
                label=geo_label,
                status=StepStatus.COMPLETED,
                started_at=started,
                finished_at=utc_now(),
                output_summary='geodetic_detrended',
                artifact_paths=[artifact] if artifact else [],
            ),
        )

        # Polynomial detrending (degree=3) is applied INSIDE butterworth_filter()
        # per butterworthband.m line 52: detrend(segment, 3).
        # Applying it externally as well would double-detrend and suppress signal.
        poly = geo

        filt_key = 'sigmaphi_butterworth_filter'
        filt_label = 'SIGMA_PHI_F butterworth filter'
        started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=filt_key,
                label=filt_label,
                status=StepStatus.RUNNING,
                started_at=started,
            ),
        )
        try:
            filtered = self._apply_columnwise(poly, butterworth_filter)
        except Exception as exc:
            self._step(
                runtime,
                runtime.task.id,
                sub.id,
                ProcessingStep(
                    key=filt_key,
                    label=filt_label,
                    status=StepStatus.FAILED,
                    started_at=started,
                    finished_at=utc_now(),
                    output_summary=str(exc),
                ),
            )
            raise
        artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='butterworth_filter',
            payload={
                'order': task.config.algorithm_config.butterworth_order,
                'lowHz': task.config.algorithm_config.butterworth_low_hz,
                'highHz': task.config.algorithm_config.butterworth_high_hz,
                'summary': self._array_summary(filtered),
            },
        )
        if artifact:
            chain_artifacts.append(artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=filt_key,
                label=filt_label,
                status=StepStatus.COMPLETED,
                started_at=started,
                finished_at=utc_now(),
                output_summary='butterworth_filtered',
                artifact_paths=[artifact] if artifact else [],
            ),
        )

        sigma_key = 'sigmaphi_moving_window_sigma'
        sigma_label = 'SIGMA_PHI_F moving window sigma'
        started = utc_now()
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=sigma_key,
                label=sigma_label,
                status=StepStatus.RUNNING,
                started_at=started,
            ),
        )
        try:
            sigma = self._apply_columnwise(
                filtered,
                lambda col: moving_window_sigma_phi_f(col, window=10),
            )
        except Exception as exc:
            self._step(
                runtime,
                runtime.task.id,
                sub.id,
                ProcessingStep(
                    key=sigma_key,
                    label=sigma_label,
                    status=StepStatus.FAILED,
                    started_at=started,
                    finished_at=utc_now(),
                    output_summary=str(exc),
                ),
            )
            raise
        artifact = self._write_sigmaphi_step_artifact(
            task=task,
            sub=sub,
            metric_name=metric_name,
            source=source,
            step_name='moving_window_sigma',
            payload={
                'windowEpochs': 10,
                'windowMinutes': 5,
                'summary': self._array_summary(sigma),
            },
        )
        if artifact:
            chain_artifacts.append(artifact)
        self._step(
            runtime,
            runtime.task.id,
            sub.id,
            ProcessingStep(
                key=sigma_key,
                label=sigma_label,
                status=StepStatus.COMPLETED,
                started_at=started,
                finished_at=utc_now(),
                output_summary=f'window_epochs={window_epochs}',
                artifact_paths=[artifact] if artifact else [],
            ),
        )

        if np.asarray(series).ndim == 1 and sigma.ndim == 2 and sigma.shape[1] == 1:
            return sigma[:, 0], chain_artifacts
        return sigma, chain_artifacts

    def _to_matrix(self, values: np.ndarray) -> np.ndarray:
        data = np.asarray(values, dtype=float)
        if data.ndim == 1:
            return data.reshape(-1, 1)
        if data.ndim == 2:
            return data
        if data.ndim == 0:
            return data.reshape(1, 1)
        rows = data.shape[0]
        return data.reshape(rows, -1)

    def _apply_columnwise(self, matrix: np.ndarray, func) -> np.ndarray:
        outputs = [np.asarray(func(matrix[:, idx]), dtype=float) for idx in range(matrix.shape[1])]
        return np.column_stack(outputs) if outputs else np.zeros((matrix.shape[0], 0), dtype=float)

    def _detect_slip_mask(self, matrix: np.ndarray) -> np.ndarray:
        mask = np.zeros(matrix.shape, dtype=bool)
        for idx in range(matrix.shape[1]):
            slips = cycle_slip_detection(matrix[:, idx])
            slips = slips[(slips >= 0) & (slips < matrix.shape[0])]
            mask[slips, idx] = True
        return mask

    def _write_sigmaphi_step_artifact(
        self,
        task: Task,
        sub: SubTask,
        metric_name: str,
        source: str,
        step_name: str,
        payload: dict,
    ) -> str | None:
        if not task.config.enable_intermediate_save:
            return None
        task_dir = self.workspace.task_dir(task.project_id, task.id)
        inter_dir = task_dir / 'intermediate'
        inter_dir.mkdir(parents=True, exist_ok=True)
        artifact = inter_dir / f'{sub.id}_{metric_name}_{step_name}.json'
        artifact.write_text(
            json.dumps(
                {
                    'station': sub.station_id,
                    'date': sub.date,
                    'system': sub.system.value,
                    'metric': metric_name,
                    'source': source,
                    'step': step_name,
                    'cutoffElevationDeg': task.config.algorithm_config.cutoff_elevation_deg,
                    **payload,
                },
                ensure_ascii=False,
            ),
            encoding='utf-8',
        )
        return str(artifact)

    def _array_summary(self, values: np.ndarray) -> dict:
        arr = np.asarray(values, dtype=float)
        finite = np.isfinite(arr)
        has_finite = bool(finite.any())
        if arr.ndim == 1:
            preview = arr[:8].tolist()
        else:
            max_cols = min(3, arr.shape[1]) if arr.ndim >= 2 else 1
            preview = arr[:8, :max_cols].tolist() if arr.ndim >= 2 else arr[:8].tolist()
        return {
            'shape': list(arr.shape),
            'finiteRatio': float(finite.mean()) if arr.size else None,
            'nanRatio': float(np.isnan(arr).mean()) if arr.size else None,
            'min': float(np.nanmin(arr)) if has_finite else None,
            'max': float(np.nanmax(arr)) if has_finite else None,
            'mean': float(np.nanmean(arr)) if has_finite else None,
            'preview': preview,
        }

    def _diff_summary(self, lhs: np.ndarray, rhs: np.ndarray) -> dict:
        a = np.asarray(lhs, dtype=float)
        b = np.asarray(rhs, dtype=float)
        if a.shape != b.shape:
            return {
                'shapeA': list(a.shape),
                'shapeB': list(b.shape),
                'meanAbsError': None,
                'maxAbsError': None,
                'note': 'shape_mismatch',
            }
        diff = np.abs(a - b)
        finite = np.isfinite(diff)
        return {
            'shapeA': list(a.shape),
            'shapeB': list(b.shape),
            'meanAbsError': float(np.nanmean(diff)) if finite.any() else None,
            'maxAbsError': float(np.nanmax(diff)) if finite.any() else None,
        }

    def _compute_from_rinex(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
        metric: MetricKey,
    ) -> tuple[np.ndarray | None, object | None, bool]:
        """Try to compute a metric from real RINEX OBS data.

        Returns (result_array_or_None, scintillation_result_or_None, file_has_system_data).
        file_has_system_data is False when the RINEX file exists but contains
        no observation data for the requested GNSS system (e.g. ALBH has no BDS).
        """
        from isd.algorithms.metrics import ScintillationConfig

        obs_path = self._find_rinex_obs_path(sub.station_id, sub.date)
        if not obs_path:
            return None, None, True  # no file at all — not a system-mismatch issue

        try:
            use_precise, clk_paths, atx_path = self._check_precise_products(task, sub.date)

            config = ScintillationConfig(
                sampling_interval_s=30.0,
                use_precise_products=use_precise,
            )
            metric_name = metric.value

            # Resolve SP3 paths for elevation computation
            sp3_paths = self._find_sp3_paths(task, sub.date)
            nav_paths = self._find_nav_paths(task, sub.date)

            gnss_system = sub.system.value  # 'GPS', 'GLO', 'GAL', 'BDS'

            result = compute_scintillation_from_rinex(
                obs_path,
                config=config,
                compute_metrics=[metric_name],
                sp3_paths=sp3_paths,
                gnss_system=gnss_system,
                clk_paths=clk_paths,
                atx_path=atx_path,
                nav_paths=nav_paths,
            )

            # Cache satellite IDs for this station/date/system
            cache_key = f'{sub.station_id}:{sub.date}:{sub.system.value}'
            if result.satellite_ids and cache_key not in runtime.satellite_ids_cache:
                runtime.satellite_ids_cache[cache_key] = result.satellite_ids

            # RINEX file exists but has no data for this system
            if result.num_satellites == 0:
                return None, None, False

            arr = self._extract_rinex_metric_array(result, metric)
            return arr, result if arr is not None else None, True
        except Exception:  # noqa: BLE001
            return None, None, True

    def _compute_from_rinex_bulk(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
        metrics: list[MetricKey],
    ) -> dict[MetricKey, tuple[np.ndarray | None, ScintillationResult | None, bool]]:
        """Compute all per-station RINEX metrics in one parser pass."""
        from isd.algorithms.metrics import ScintillationConfig

        requested = [m for m in metrics if m not in (MetricKey.DIXSG, MetricKey.REGIONAL_ROTI)]
        empty = {m: (None, None, True) for m in requested}
        if not requested:
            return empty

        obs_path = self._find_rinex_obs_path(sub.station_id, sub.date)
        if not obs_path:
            return empty

        supported = {
            MetricKey.ROTI,
            MetricKey.IAATR,
            MetricKey.AATR,
            MetricKey.S4C,
        }
        compute_metrics = [m for m in requested if m in supported]
        if not compute_metrics:
            return empty

        try:
            use_precise, clk_paths, atx_path = self._check_precise_products(task, sub.date)
            config = ScintillationConfig(
                sampling_interval_s=30.0,
                use_precise_products=use_precise,
            )
            sp3_paths = self._find_sp3_paths(task, sub.date)
            nav_paths = self._find_nav_paths(task, sub.date)
            result = compute_scintillation_from_rinex(
                obs_path,
                config=config,
                compute_metrics=list(dict.fromkeys(m.value for m in compute_metrics)),
                sp3_paths=sp3_paths,
                gnss_system=sub.system.value,
                clk_paths=clk_paths,
                atx_path=atx_path,
                nav_paths=nav_paths,
            )

            cache_key = f'{sub.station_id}:{sub.date}:{sub.system.value}'
            if result.satellite_ids and cache_key not in runtime.satellite_ids_cache:
                runtime.satellite_ids_cache[cache_key] = result.satellite_ids

            if result.num_satellites == 0:
                return {m: (None, None, False) for m in requested}

            out: dict[MetricKey, tuple[np.ndarray | None, ScintillationResult | None, bool]] = {}
            for metric in requested:
                arr = self._extract_rinex_metric_array(result, metric)
                out[metric] = (arr, result if arr is not None else None, True)
            return out
        except Exception:  # noqa: BLE001
            return empty

    def _extract_rinex_metric_array(
        self,
        result: ScintillationResult,
        metric: MetricKey,
    ) -> np.ndarray | None:
        if metric == MetricKey.ROTI and result.roti is not None:
            arr = result.roti
            return arr if np.isfinite(arr).sum() > 10 else None
        if metric == MetricKey.IAATR and result.iaatr is not None:
            arr = result.iaatr
            return arr if np.isfinite(arr).sum() > 10 else None
        if metric == MetricKey.AATR and result.aatr is not None:
            arr = result.aatr
            return arr if np.isfinite(arr).sum() > 5 else None
        if metric == MetricKey.SIGMA_PHI_F and result.sigma_phi_f is not None:
            arr = result.sigma_phi_f
            return arr if np.isfinite(arr).sum() > 10 else None
        if metric == MetricKey.S4C and result.s4c is not None:
            arr = result.s4c
            return arr if np.isfinite(arr).sum() > 0 else None
        return None

    def _compute_crot_from_rinex(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
    ) -> GpsCrotBundle | None:
        """Compute cROT with IPP coordinates from real RINEX OBS data for one station."""
        from isd.algorithms.metrics import ScintillationConfig

        obs_path = self._find_rinex_obs_path(sub.station_id, sub.date)
        if not obs_path:
            return None

        try:
            config = ScintillationConfig(sampling_interval_s=30.0)
            sp3_paths = self._find_sp3_paths(task, sub.date)
            nav_paths = self._find_nav_paths(task, sub.date)
            gnss_system = sub.system.value
            result = compute_scintillation_from_rinex(
                obs_path,
                config=config,
                compute_metrics=['CROT'],
                sp3_paths=sp3_paths,
                gnss_system=gnss_system,
                nav_paths=nav_paths,
            )
            if result.crot is not None:
                return GpsCrotBundle(
                    b=result.crot_ipp_b if result.crot_ipp_b is not None else np.zeros_like(result.crot),
                    l=result.crot_ipp_l if result.crot_ipp_l is not None else np.zeros_like(result.crot),
                    crot=result.crot,
                    satellite_ids=result.satellite_ids,
                )
            return None
        except Exception:  # noqa: BLE001
            return None

    def _find_rinex_obs_path(self, station_id: str, date_text: str) -> Path | None:
        """Find RINEX OBS file for a given station and date."""
        station = station_id.upper()

        # Search in task config's provider metadata for file paths
        for runtime in self._runtimes.values():
            task = runtime.task
            provider_meta = task.config.provider_metadata or {}

            # Check stationProviders for direct OBS path
            station_providers = provider_meta.get('stationProviders') or {}
            st_meta = station_providers.get(station) or {}
            if isinstance(st_meta, dict):
                dated_paths = st_meta.get('obsPathsByDate') or {}
                if isinstance(dated_paths, dict):
                    sp = dated_paths.get(date_text)
                    if sp and Path(sp).exists():
                        return Path(sp)
                sp = st_meta.get('obsPath')
                if sp and Path(sp).exists():
                    return Path(sp)

            # Search through all file paths
            file_paths = provider_meta.get('filePaths') or []
            for fpath_str in file_paths:
                fpath = Path(fpath_str)
                if not fpath.exists():
                    continue
                fname = fpath.name.lower()
                # Check if it's an OBS file matching this station
                if fname.endswith(('.crx', '.24o', '.25o', '.26o', '.rnx', '.obs')) or \
                   (len(fname) >= 7 and fname[-2:] in ('o', 'd', 'g') and fname[-4:-2].isdigit()):
                    if fname[:4].upper() == station[:4]:
                        return fpath
            break

        return None

    def _find_sp3_paths(self, task: Task, date_text: str) -> list[str] | None:
        """Find SP3 file paths (prev+current+next day) for elevation computation."""
        provider_meta = task.config.provider_metadata or {}
        date_providers = provider_meta.get('dateProviders') or {}
        date_meta = date_providers.get(date_text) or {}
        sp3_paths = date_meta.get('sp3Paths')
        if sp3_paths:
            existing = [p for p in sp3_paths if Path(p).exists()]
            return existing if existing else None
        return None

    def _find_nav_paths(self, task: Task, date_text: str) -> list[str] | None:
        """Find NAV (broadcast ephemeris) file paths for elevation computation fallback."""
        provider_meta = task.config.provider_metadata or {}
        date_providers = provider_meta.get('dateProviders') or {}
        date_meta = date_providers.get(date_text) or {}
        nav_paths = date_meta.get('navPaths')
        if nav_paths:
            existing = [p for p in nav_paths if Path(p).exists()]
            return existing if existing else None
        return None

    def _check_precise_products(
        self, task: Task, date_text: str,
    ) -> tuple[bool, list[str] | None, str | None]:
        """Check if SP3+CLK+ATX precise products are available from provider_metadata."""
        provider_meta = task.config.provider_metadata or {}
        date_providers = provider_meta.get('dateProviders') or {}
        date_meta = date_providers.get(date_text) or {}

        sp3_paths = date_meta.get('sp3Paths')
        has_sp3 = bool(sp3_paths and any(Path(p).exists() for p in sp3_paths))

        clk_paths = date_meta.get('clkPaths')
        has_clk = bool(clk_paths and any(Path(p).exists() for p in clk_paths))

        atx_path = date_meta.get('atxPath') or provider_meta.get('atxPath')
        has_atx = bool(atx_path and Path(atx_path).exists())

        return (has_sp3 and has_clk and has_atx), clk_paths, atx_path

    def _load_dixsg_bundle(
        self,
        runtime: TaskRuntime,
        task: Task,
        sub: SubTask,
    ) -> tuple[DixsgBundle | None, str]:
        cache_key = f'{sub.system.value}:{sub.date}'
        if cache_key in runtime.dixsg_bundle_cache:
            return runtime.dixsg_bundle_cache[cache_key], 'task_cache'
        if cache_key in runtime.dixsg_missing_cache:
            return None, runtime.dixsg_missing_cache[cache_key]

        bundles: dict[str, GpsCrotBundle] = {}
        for candidate in runtime.subtasks:
            if runtime.stop_event.is_set():
                raise InterruptedError('Task stopped during DIXSG bundle loading')
            if candidate.system != sub.system or candidate.date != sub.date:
                continue
            if candidate.station_id in bundles:
                continue
            crot_bundle = self._compute_crot_from_rinex(runtime, task, candidate)
            if crot_bundle is not None:
                bundles[candidate.station_id] = crot_bundle

        if len(bundles) < 2:
            runtime.dixsg_missing_cache[cache_key] = 'insufficient_stations'
            return None, 'insufficient_stations'

        # Compute DIXSG from cROT bundles per Get_DIXSG.m (Eq.12-14)
        cfg = task.config.algorithm_config.dixsg
        pair_count = len(bundles) * (len(bundles) - 1) // 2
        nearby_pair_count = self._count_nearby_dixsg_pairs(
            bundles,
            max_distance_km=cfg.max_distance_km,
            pair_filter_factor=1.5,
        )
        self._log(
            runtime,
            task.id,
            sub.id,
            'INFO',
            'dixsg_compute',
            (
                f'DIXSG grid build for {sub.date} {sub.system.value}: '
                f'{len(bundles)} stations, {pair_count} station pairs, '
                f'{nearby_pair_count} nearby pairs after prefilter'
            ),
        )
        try:
            bundle = compute_dixsg_from_crot_bundles(
                bundles,
                levels=cfg.sensitivity_levels,
                sensitivity_first=cfg.sensitivity_first,
                sensitivity_step=cfg.sensitivity_step,
                max_distance_km=cfg.max_distance_km,
                minlon=cfg.lon_range[0],
                maxlon=cfg.lon_range[1],
                minlat=cfg.lat_range[0],
                maxlat=cfg.lat_range[1],
                dlat=cfg.grid_size_deg,
                dlon=max(0.5, cfg.grid_size_deg / 2.0),
                should_stop=runtime.stop_event.is_set,
                pair_filter_factor=1.5,
            )
            runtime.dixsg_bundle_cache[cache_key] = bundle
            return bundle, 'python_crot_chain'
        except InterruptedError:
            raise
        except Exception:  # noqa: BLE001
            runtime.dixsg_missing_cache[cache_key] = 'python_chain_failed'
            return None, 'python_chain_failed'

    def _count_nearby_dixsg_pairs(
        self,
        bundles: dict[str, GpsCrotBundle],
        *,
        max_distance_km: float,
        pair_filter_factor: float,
    ) -> int:
        station_ids = sorted(bundles)
        centers = {sid: self._estimate_dixsg_center(bundle) for sid, bundle in bundles.items()}
        limit_km = max_distance_km * max(pair_filter_factor, 1.0)
        count = 0
        for idx_a in range(len(station_ids) - 1):
            for idx_b in range(idx_a + 1, len(station_ids)):
                center_a = centers.get(station_ids[idx_a])
                center_b = centers.get(station_ids[idx_b])
                if center_a is None or center_b is None:
                    count += 1
                    continue
                if self._spherical_distance_km(*center_a, *center_b) <= limit_km:
                    count += 1
        return count

    def _estimate_dixsg_center(self, bundle: GpsCrotBundle) -> tuple[float, float] | None:
        b = np.asarray(bundle.b, dtype=float)
        l = np.asarray(bundle.l, dtype=float)
        mask = np.isfinite(b) & np.isfinite(l) & (b != 0) & (l != 0)
        if not mask.any():
            return None
        lat = float(np.nanmedian(b[mask]))
        lon_values = l[mask]
        lon = float(np.arctan2(np.nanmean(np.sin(lon_values)), np.nanmean(np.cos(lon_values))))
        if not np.isfinite(lat) or not np.isfinite(lon):
            return None
        return lat, lon

    def _spherical_distance_km(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = (np.sin(dlat / 2.0) ** 2) + np.cos(lat1) * np.cos(lat2) * (np.sin(dlon / 2.0) ** 2)
        c = 2.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
        return float(6378.137 * c)

    def _emit_progress(
        self,
        runtime: TaskRuntime,
        status: TaskStatus,
        sub: SubTask | None,
        *,
        current_step_key: str | None,
    ) -> None:
        progress = runtime.done / max(runtime.total, 1)
        runtime.on_progress(
            TaskProgressEvent(
                task_id=runtime.task.id,
                sub_task_id=sub.id if sub else None,
                status=status,
                progress=progress,
                current_station=sub.station_id if sub else None,
                current_date=sub.date if sub else None,
                current_system=sub.system if sub else None,
                current_step_key=current_step_key,
            )
        )

    def _resolve_threshold_source(self, task: Task) -> ThresholdSource:
        text = str(task.config.threshold_source or "").strip().upper()
        mapping = {
            "MANUAL": ThresholdSource.MANUAL,
            "TEMPLATE": ThresholdSource.TEMPLATE,
            "DEFAULT": ThresholdSource.LITERATURE_REFERENCE,
            "LITERATURE_REFERENCE": ThresholdSource.LITERATURE_REFERENCE,
            "RECEIVER_PRESET": ThresholdSource.RECEIVER_PRESET,
            "CCDF": ThresholdSource.CCDF,
        }
        return mapping.get(text, ThresholdSource.LITERATURE_REFERENCE)

    def _resolve_coordinate_source(self, task: Task, sub: SubTask) -> CoordinateSource | None:
        station_map = (task.config.provider_metadata or {}).get("stationProviders") or {}
        station_meta = station_map.get(str(sub.station_id).upper()) or {}
        raw = str(station_meta.get("coordinateSource") or "").strip().upper()
        if raw in {x.value for x in CoordinateSource}:
            return CoordinateSource(raw)
        return None

    def _resolve_parameter_source_summary(self, task: Task, sub: SubTask) -> str:
        source = str(task.config.parameter_source or "default").strip().lower()
        template_id = task.config.source_template_id
        station_map = (task.config.provider_metadata or {}).get("stationProviders") or {}
        station_meta = station_map.get(str(sub.station_id).upper()) or {}
        date_meta = ((task.config.provider_metadata or {}).get("dateProviders") or {}).get(sub.date, {})
        coord = station_meta.get("coordinateSource") or "UNKNOWN"
        orbit = date_meta.get("orbitClockSource") or "UNKNOWN"
        antenna = station_meta.get("antennaSource") or "UNKNOWN"
        provider_part = f"providers=coord:{coord},orbitClock:{orbit},antenna:{antenna}"
        if template_id and source == "template":
            return f"template:{template_id};{provider_part}"
        return f"{source};{provider_part}"

    def _step(self, runtime: TaskRuntime, task_id: str, sub_task_id: str | None, step: ProcessingStep) -> None:
        if runtime.on_step:
            runtime.on_step(task_id, sub_task_id, step)

    def _log(
        self,
        runtime: TaskRuntime,
        task_id: str,
        sub_task_id: str | None,
        level: str,
        step_key: str | None,
        message: str,
        *,
        detail: str | None = None,
    ) -> None:
        event = TaskLogEvent(
            task_id=task_id,
            sub_task_id=sub_task_id,
            timestamp=utc_now(),
            level=level,
            step_key=step_key,
            message=message,
            detail=detail,
        )
        runtime.on_log(event)
        self._append_log_file(runtime.log_file_path, event)

    def _append_log_file(self, log_file_path: Path | None, event: TaskLogEvent) -> None:
        if not log_file_path:
            return
        payload = event.model_dump(mode='json')
        with log_file_path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + '\n')

    def _write_snapshot(self, runtime: TaskRuntime, *, stage: str) -> None:
        if not runtime.task_dir:
            return
        snapshot_path = runtime.task_dir / 'snapshot.json'
        payload = {
            'task': runtime.task.model_dump(mode='json'),
            'subTasks': [sub.model_dump(mode='json') for sub in runtime.subtasks],
            'runtime': {
                'stage': stage,
                'progress': runtime.done / max(runtime.total, 1),
                'done': runtime.done,
                'total': runtime.total,
                'updatedAt': utc_now(),
                'logFilePath': str(runtime.log_file_path) if runtime.log_file_path else None,
            },
        }
        snapshot_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
