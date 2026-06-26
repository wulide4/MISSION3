from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import warnings

import numpy as np

from isd.domain.models import ApiResponse, ErrorBody
from isd.infrastructure.filesystem.result_store import ResultStore
from isd.infrastructure.repositories.result_repository import ResultRepository


@dataclass
class ResultService:
    repo: ResultRepository
    store: ResultStore
    workspace_root: Path = field(default_factory=lambda: Path("workspace"))

    def _resolve_data_path(self, data_path: str) -> Path:
        """Resolve a data_path to an absolute path, trying workspace root if relative."""
        p = Path(data_path)
        if p.is_absolute() and p.exists():
            return p
        if p.exists():
            return p
        # Try workspace_root parent first (for paths that already include 'workspace')
        parent_candidate = self.workspace_root.parent / p
        if parent_candidate.exists():
            return parent_candidate
        # Try relative to workspace root
        workspace_candidate = self.workspace_root / p
        if workspace_candidate.exists():
            return workspace_candidate
        # Results may be moved together with the workspace. Preserve the path
        # segment below ``workspace`` when an old absolute path no longer exists.
        # This keeps historical projects readable after relocating the app.
        parts = p.parts
        workspace_index = next(
            (index for index, part in enumerate(parts) if part.lower() == "workspace"),
            None,
        )
        if workspace_index is not None:
            relocated_candidate = self.workspace_root.parent.joinpath(*parts[workspace_index:])
            if relocated_candidate.exists():
                return relocated_candidate
        # Return original path as last resort (will fail with clear error)
        return p

    def list_results(self, payload: dict) -> ApiResponse[list[dict]]:
        rows = self.repo.list_results(payload["projectId"], payload.get("taskId"))
        return ApiResponse(success=True, data=[r.model_dump(mode="json") for r in rows])

    def get_series(self, payload: dict) -> ApiResponse[dict]:
        project_id = payload.get("projectId")
        if not project_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_PROJECT_ID", message="projectId is required"),
            )

        result_id = payload.get("resultId")
        if not result_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_RESULT_ID", message="resultId is required"),
            )

        result = self._get_result(result_id, project_id)
        if not result:
            return ApiResponse(success=False, error=ErrorBody(code="RESULT_NOT_FOUND", message="Result not found"))

        resolved_path = self._resolve_data_path(result["data_path"])
        if not resolved_path.exists():
            return ApiResponse(
                success=False,
                error=ErrorBody(code="DATA_FILE_NOT_FOUND", message=f"Data file not found: {result['data_path']}"),
            )

        try:
            data = self.store.load(str(resolved_path))
        except Exception as exc:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="DATA_LOAD_FAILED", message=f"Failed to load data: {exc}"),
            )

        if "values" not in data:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="SERIES_NOT_AVAILABLE", message="Current result does not contain series values"),
            )

        values = np.asarray(data["values"], dtype=float)
        if values.ndim == 0:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="SERIES_FORMAT_INVALID", message="Series values shape is invalid"),
            )

        time_axis = np.asarray(data.get("time", np.arange(values.shape[0], dtype=float)), dtype=float)
        if time_axis.shape[0] != values.shape[0]:
            time_axis = np.arange(values.shape[0], dtype=float)

        out = {k: np.asarray(v).tolist() for k, v in data.items()}
        out["time"] = time_axis.tolist()
        out["values"] = values.tolist()
        out["seriesLength"] = int(values.shape[0])
        return ApiResponse(success=True, data=out)

    def get_grid(self, payload: dict) -> ApiResponse[dict]:
        project_id = payload.get("projectId")
        if not project_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_PROJECT_ID", message="projectId is required"),
            )

        result_id = payload.get("resultId")
        if not result_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_RESULT_ID", message="resultId is required"),
            )

        result = self._get_result(result_id, project_id)
        if not result:
            return ApiResponse(success=False, error=ErrorBody(code="RESULT_NOT_FOUND", message="Result not found"))

        resolved_path = self._resolve_data_path(result["data_path"])
        if not resolved_path.exists():
            return ApiResponse(
                success=False,
                error=ErrorBody(code="DATA_FILE_NOT_FOUND", message=f"Data file not found: {result['data_path']}"),
            )

        try:
            data = self.store.load(str(resolved_path))
        except Exception as exc:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="DATA_LOAD_FAILED", message=f"Failed to load data: {exc}"),
            )

        if "grid" not in data:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="GRID_NOT_AVAILABLE", message="Current result does not contain grid values"),
            )

        grid = np.asarray(data["grid"], dtype=float)
        if grid.ndim == 0:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="GRID_FORMAT_INVALID", message="Grid shape is invalid"),
            )

        total = int(grid.size)
        valid = int(np.isfinite(grid).sum())
        coverage = float(valid / total) if total > 0 else 0.0
        response_data = {
            "grid": grid.tolist(),
            "shape": list(grid.shape),
            "validCount": valid,
            "totalCount": total,
            "coverage": coverage,
            "metric": str(result.get("metric") or ""),
        }
        finite = grid[np.isfinite(grid)]
        if finite.size:
            response_data["min"] = float(np.nanmin(finite))
            response_data["max"] = float(np.nanpercentile(finite, 98))
        result_metric = str(result.get("metric") or "").upper()
        if result_metric in {"ROTI", "AATR", "IAATR", "S4C", "REGIONAL_ROTI"}:
            response_data["source"] = "regional_roti_ipp_grid_binning"
            response_data["aggregation"] = f"{result_metric or 'Metric'} IPP grid binning mean"
        # Pass through coordinate metadata if present
        for key in ("lat_range", "lon_range"):
            val = data.get(key)
            if val is not None:
                response_data[key] = np.asarray(val, dtype=float).ravel().tolist()
        # Fallback: extract from mbl array [maxlon, minlon, maxlat, minlat, levels]
        if "lat_range" not in response_data and "mbl" in data:
            mbl = np.asarray(data["mbl"]).flatten()
            if len(mbl) >= 5:
                response_data["lon_range"] = [float(mbl[1]), float(mbl[0])]
                response_data["lat_range"] = [float(mbl[3]), float(mbl[2])]
        return ApiResponse(success=True, data=response_data)

    def get_regional_grid(self, payload: dict) -> ApiResponse[dict]:
        project_id = payload.get("projectId")
        if not project_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_PROJECT_ID", message="projectId is required"),
            )

        result_id = payload.get("resultId")
        if not result_id:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_RESULT_ID", message="resultId is required"),
            )

        selected = self._get_result(result_id, project_id)
        if not selected:
            return ApiResponse(success=False, error=ErrorBody(code="RESULT_NOT_FOUND", message="Result not found"))

        metric = str(selected.get("metric") or "").upper()
        if metric in {"DIXSG", "REGIONAL_ROTI"}:
            return self.get_grid(payload)
        if metric in {"ROTI", "AATR", "IAATR", "S4C"}:
            loaded = self._load_result_payload(selected)
            if loaded is not None and "grid" in loaded:
                return self.get_grid(payload)
        if metric not in {"ROTI", "AATR", "IAATR", "S4C", "SIGMA_PHI_F"}:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="REGIONAL_GRID_UNSUPPORTED", message=f"{metric or 'Current result'} is not supported"),
            )

        station_rows = payload.get("stations") if isinstance(payload.get("stations"), list) else []
        selected_task_id = str(selected.get("task_id") or "")
        all_results = [
            row.model_dump(mode="json")
            for row in self.repo.list_results(project_id, selected_task_id or None)
        ]
        metric_results = [row for row in all_results if str(row.get("metric") or "").upper() == metric]
        if selected not in metric_results:
            metric_results.insert(0, selected)

        ipp_lats: list[np.ndarray] = []
        ipp_lons: list[np.ndarray] = []
        values: list[np.ndarray] = []
        loaded_stations: set[str] = set()
        messages: list[str] = []
        for row in metric_results:
            station_id = str(row.get("station_id") or "").upper()
            if station_id and station_id in loaded_stations:
                continue
            loaded = self._load_result_payload(row)
            if loaded is None:
                messages.append(f"{station_id or row.get('id')}: result file unavailable")
                continue
            metric_values = self._regional_metric_values(loaded, metric)
            lat = self._numeric_array(loaded.get("ipp_b"))
            lon = self._numeric_array(loaded.get("ipp_l"))
            aligned = self._align_regional_arrays(metric_values, lat, lon)
            if aligned is None:
                messages.append(f"{station_id or row.get('id')}: values and IPP coordinates are not aligned")
                continue
            val_arr, lat_arr, lon_arr = aligned
            values.append(val_arr)
            ipp_lats.append(lat_arr)
            ipp_lons.append(lon_arr)
            if station_id:
                loaded_stations.add(station_id)

        if not values:
            detail = "; ".join(messages[:3])
            return ApiResponse(
                success=False,
                error=ErrorBody(
                    code="REGIONAL_GRID_NOT_AVAILABLE",
                    message=detail or "Current results do not contain values + ipp_b/ipp_l for regional grid binning",
                ),
            )

        bounds = self._regional_grid_bounds(
            self._station_rows_for_loaded_results(station_rows, loaded_stations),
            ipp_lats,
            ipp_lons,
        )
        if bounds is None:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="REGIONAL_GRID_BOUNDS_INVALID", message="Regional grid bounds are invalid"),
            )
        lat_lo, lat_hi, lon_lo, lon_hi = bounds
        grid_res = float(payload.get("gridResolution") or 1.0)
        grid_res = max(0.25, min(5.0, grid_res))
        lat_edges = np.arange(lat_lo, lat_hi + grid_res * 0.5, grid_res)
        lon_edges = np.arange(lon_lo, lon_hi + grid_res * 0.5, grid_res)
        if len(lat_edges) < 2 or len(lon_edges) < 2:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="REGIONAL_GRID_BOUNDS_INVALID", message="Regional grid bounds are too small"),
            )
        grid_3d = self._bin_regional_grid(ipp_lats, ipp_lons, values, lat_edges, lon_edges, n_hours=24)
        with np.errstate(invalid="ignore"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", category=RuntimeWarning)
                grid_2d = np.nanmean(grid_3d, axis=0)
        finite = grid_2d[np.isfinite(grid_2d)]
        if finite.size == 0:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="REGIONAL_GRID_EMPTY", message="Regional grid has no finite cells"),
            )
        vmax = max(float(np.nanpercentile(finite, 98)), 0.01)
        return ApiResponse(
            success=True,
            data={
                "grid": grid_2d.tolist(),
                "lat_range": [float(lat_edges[0]), float(lat_edges[-1])],
                "lon_range": [float(lon_edges[0]), float(lon_edges[-1])],
                "shape": [int(grid_2d.shape[0]), int(grid_2d.shape[1])],
                "validCount": int(finite.size),
                "totalCount": int(grid_2d.size),
                "coverage": float(finite.size / grid_2d.size) if grid_2d.size else 0.0,
                "metric": metric,
                "stationCount": len(loaded_stations),
                "source": "IPP grid binning",
                "aggregation": "24小时 IPP 分箱均值",
                "min": float(np.nanmin(finite)),
                "max": vmax,
            },
        )

    def get_intermediate(self, payload: dict) -> ApiResponse[dict]:
        task_id = payload["taskId"]
        project_id = payload.get("projectId")
        sub_id = payload.get("subTaskId")
        step_key = payload.get("stepKey", "ROTI")

        bases: list[Path] = []
        if project_id:
            bases.append(Path("workspace") / "projects" / project_id / "tasks" / task_id / "intermediate")
        else:
            projects_root = Path("workspace") / "projects"
            if projects_root.exists():
                for project_root in projects_root.iterdir():
                    if project_root.is_dir():
                        bases.append(project_root / "tasks" / task_id / "intermediate")

        patterns: list[str] = []
        if sub_id and step_key:
            patterns.extend(
                [
                    f"{sub_id}_{step_key}.json",
                    f"{sub_id}_{step_key}.csv",
                    f"{sub_id}_{step_key}.png",
                    f"{sub_id}_{step_key}.npz",
                ]
            )
        if sub_id:
            patterns.extend([f"{sub_id}_*.json", f"{sub_id}_*.csv", f"{sub_id}_*.png", f"{sub_id}_*.npz"])
        if not patterns:
            patterns.extend(["*.json", "*.csv", "*.png", "*.npz"])

        candidates: list[Path] = []
        for base in bases:
            if not base.exists():
                continue
            for pattern in patterns:
                candidates.extend(base.rglob(pattern))

        unique = {c.resolve(): c for c in candidates}
        ordered = sorted(unique.values(), key=lambda p: p.name)

        if not ordered:
            return ApiResponse(
                success=True,
                data={
                    "step": step_key,
                    "files": [],
                    "note": "No intermediate artifacts found for current selection.",
                },
            )

        return ApiResponse(
            success=True,
            data={
                "step": step_key,
                "files": [self._file_meta(p) for p in ordered],
            },
        )

    def export_result(self, payload: dict) -> ApiResponse[dict]:
        output_path = payload.get("outputPath")
        if not output_path:
            return ApiResponse(
                success=False,
                error=ErrorBody(code="MISSING_OUTPUT_PATH", message="outputPath is required"),
            )

        data_path = payload.get("dataPath")
        if not data_path:
            result_id = payload.get("resultId")
            project_id = payload.get("projectId")
            if not result_id or not project_id:
                return ApiResponse(
                    success=False,
                    error=ErrorBody(
                        code="MISSING_RESULT_REFERENCE",
                        message="Either dataPath or (resultId + projectId) is required",
                    ),
                )
            result = self._get_result(result_id, project_id)
            if not result:
                return ApiResponse(
                    success=False,
                    error=ErrorBody(code="RESULT_NOT_FOUND", message="Result not found"),
                )
            data_path = result["data_path"]

        resolved = self._resolve_data_path(data_path)
        if not resolved.exists():
            return ApiResponse(
                success=False,
                error=ErrorBody(code="DATA_FILE_NOT_FOUND", message=f"Data file not found: {data_path}"),
            )

        try:
            exported_path = self.store.export(str(resolved), output_path)
        except Exception as exc:  # noqa: BLE001
            return ApiResponse(
                success=False,
                error=ErrorBody(code="EXPORT_FAILED", message=str(exc)),
            )
        return ApiResponse(success=True, data={"outputPath": exported_path})

    def _get_result(self, result_id: str, project_id: str):
        rows = self.repo.list_results(project_id)
        for r in rows:
            if r.id == result_id:
                return r.model_dump(mode="json")
        return None

    def _load_result_payload(self, result: dict[str, Any]) -> dict[str, np.ndarray] | None:
        data_path = str(result.get("data_path") or "")
        if not data_path:
            return None
        resolved_path = self._resolve_data_path(data_path)
        if not resolved_path.exists():
            return None
        try:
            return self.store.load(str(resolved_path))
        except Exception:
            return None

    @staticmethod
    def _numeric_array(value: Any) -> np.ndarray:
        try:
            return np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return np.asarray([], dtype=float)

    def _regional_metric_values(self, data: dict[str, np.ndarray], metric: str) -> np.ndarray:
        if metric == "AATR" and data.get("iaatr_raw") is not None:
            raw = self._numeric_array(data.get("iaatr_raw"))
            if raw.size:
                return raw
        return self._numeric_array(data.get("values"))

    @staticmethod
    def _align_regional_arrays(
        values: np.ndarray,
        lat: np.ndarray,
        lon: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        if values.size == 0 or lat.size == 0 or lon.size == 0:
            return None
        if lat.ndim == 0 or lon.ndim == 0:
            return None
        if lat.shape != lon.shape:
            return None
        val = np.asarray(values, dtype=float)
        if val.ndim == 0:
            return None
        if val.shape[0] != lat.shape[0] and val.shape[0] > 0 and lat.shape[0] > 0:
            step = val.shape[0] / lat.shape[0]
            indices = np.arange(0, val.shape[0], step, dtype=int)[: lat.shape[0]]
            val = val[indices]
        if val.shape != lat.shape:
            return None
        return val, lat, lon

    @staticmethod
    def _regional_grid_bounds(
        stations: list[dict[str, Any]],
        ipp_lats: list[np.ndarray],
        ipp_lons: list[np.ndarray],
    ) -> tuple[float, float, float, float] | None:
        station_lats = []
        station_lons = []
        for row in stations:
            lat = ResultService._float_or_none(row.get("latitude"))
            lon = ResultService._float_or_none(row.get("longitude"))
            if lat is not None and lon is not None:
                station_lats.append(lat)
                station_lons.append(lon)
        if station_lats and station_lons:
            station_bounds = (
                max(-90.0, min(station_lats) - 8.0),
                min(90.0, max(station_lats) + 8.0),
                max(-180.0, min(station_lons) - 12.0),
                min(180.0, max(station_lons) + 12.0),
            )
            if station_bounds[0] < station_bounds[1] and station_bounds[2] < station_bounds[3]:
                return station_bounds
        lat_parts = [arr[np.isfinite(arr)].ravel() for arr in ipp_lats if arr.size]
        lon_parts = [arr[np.isfinite(arr)].ravel() for arr in ipp_lons if arr.size]
        if not lat_parts or not lon_parts:
            return None
        lat_values = np.concatenate(lat_parts)
        lon_values = np.concatenate(lon_parts)
        if lat_values.size == 0 or lon_values.size == 0:
            return None
        return (
            max(-90.0, float(np.min(lat_values)) - 5.0),
            min(90.0, float(np.max(lat_values)) + 5.0),
            max(-180.0, float(np.min(lon_values)) - 8.0),
            min(180.0, float(np.max(lon_values)) + 8.0),
        )

    @staticmethod
    def _station_rows_for_loaded_results(
        stations: list[dict[str, Any]],
        loaded_stations: set[str],
    ) -> list[dict[str, Any]]:
        if not loaded_stations:
            return stations
        selected_rows: list[dict[str, Any]] = []
        for row in stations:
            candidates = {
                str(row.get("station_code") or "").upper(),
                str(row.get("id") or "").upper(),
            }
            if candidates & loaded_stations:
                selected_rows.append(row)
        return selected_rows or stations

    @staticmethod
    def _bin_regional_grid(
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
                    grid[lat_idx[filled], lon_idx[filled]] = (grid[lat_idx[filled], lon_idx[filled]] + val_v[filled]) / 2.0
            grid_3d[hour] = grid
        return grid_3d

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if np.isfinite(number) else None

    def _file_meta(self, path: Path) -> dict[str, Any]:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            file_type = "CSV"
        elif suffix == ".png":
            file_type = "PNG"
        elif suffix == ".npz":
            file_type = "NPZ"
        else:
            file_type = "JSON"
        return {"filePath": str(path), "fileType": file_type, "label": path.name}
