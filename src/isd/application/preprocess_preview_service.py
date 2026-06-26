from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from isd.algorithms.rinex_compute import compute_scintillation_from_rinex
from isd.settings import settings


class PreprocessPreviewService:
    """Read-only preprocessing preview for station/system coverage and sky geometry.

    This service intentionally does not persist results, create tasks, or change
    thresholds. It wraps existing RINEX computation so QML does not call
    algorithms directly.
    """

    _SYS_OBS_SUFFIX = {
        "GPS": ("_go.rnx", "_mo.rnx", ".26o", ".25o", ".24o"),
        "GLO": ("_ro.rnx", "_mo.rnx", ".26o", ".25o", ".24o"),
        "GAL": ("_eo.rnx", "_mo.rnx", ".26o", ".25o", ".24o"),
        "BDS": ("_co.rnx", "_mo.rnx", ".26o", ".25o", ".24o"),
    }
    _SYS_NAV_SUFFIX = {
        "GPS": (".26n", ".25n", ".24n", "_gn.rnx", "_mn.rnx"),
        "GLO": (".26g", ".25g", ".24g", "_rn.rnx"),
        "GAL": (".26l", ".25l", ".24l", "_en.rnx"),
        "BDS": (".26c", ".25c", ".24c", "_cn.rnx"),
    }
    _SYS_PREFIX = {"GPS": "G", "GLO": "R", "GAL": "E", "BDS": "C"}

    def build_preview(
        self,
        *,
        files: list[dict[str, Any]],
        station: str,
        system: str,
    ) -> dict[str, Any]:
        station = str(station or "").upper()
        system = str(system or "GPS").upper()
        obs_path = self._find_obs_file(files, station, system)
        if not obs_path:
            return self._blocked(
                "未找到站点 OBS 文件",
                f"{station or '未选择站点'} · {system} 未找到可读取的 OBS 文件。",
            )

        sp3_paths = self._paths_for_kind(files, "SP3")
        nav_paths = self._find_nav_files(files, system)
        orbit_source = "SP3 精密星历" if sp3_paths else ("NAV 广播星历" if nav_paths else "未提供星历")

        result = compute_scintillation_from_rinex(
            obs_path,
            compute_metrics=[],
            sp3_paths=sp3_paths,
            gnss_system=system,
            nav_paths=nav_paths,
        )
        if result.elevation_rad is None or result.azimuth_rad is None:
            return self._blocked(
                "接口未提供真实天空图",
                "已读取 OBS，但未能得到卫星方位角/高度角序列；通常需要匹配 SP3 或 NAV 星历。",
                station=station or result.station_code,
                system=system,
                obs_path=obs_path,
                orbit_source=orbit_source,
                epochs=result.num_epochs,
                satellites=result.num_satellites,
            )

        sky_points = self._sky_points(result.elevation_rad, result.azimuth_rad, result.satellite_ids or [], system)
        sky_tracks = self._sky_tracks(result.elevation_rad, result.azimuth_rad, result.satellite_ids or [], system)
        sat_counts = self._sat_count_series(result.elevation_rad, result.satellite_ids or [], system)
        elevation_series = self._mean_elevation_series(result.elevation_rad, result.satellite_ids or [], system)
        elevation_tracks = self._elevation_tracks(result.elevation_rad, result.satellite_ids or [], system)
        if not sky_points:
            return self._blocked(
                "当前系统无可见卫星",
                f"{station or result.station_code or '-'} · {system} 未筛选到高于地平线的卫星。",
                station=station or result.station_code,
                system=system,
                obs_path=obs_path,
                orbit_source=orbit_source,
                epochs=result.num_epochs,
                satellites=result.num_satellites,
            )
        return {
            "status": "ready",
            "title": "真实预处理预览已生成",
            "summary": (
                f"{station or result.station_code or '-'} · {system} · "
                f"{len(sky_points)} 颗可见卫星 · {result.num_epochs} 个历元"
            ),
            "detail": "已基于现有 RINEX OBS 与星历计算卫星天空图摘要；未写入数据库，也未启动分析任务。",
            "station": station or result.station_code or "-",
            "system": system,
            "obsPath": str(obs_path),
            "orbitSource": orbit_source,
            "epochs": int(result.num_epochs or 0),
            "satellites": int(result.num_satellites or len(result.satellite_ids or [])),
            "visibleSatellites": len(sky_points),
            "realSkyAvailable": True,
            "serviceReady": True,
            "skyPoints": sky_points,
            "skyTracks": sky_tracks,
            "satCountSeries": sat_counts,
            "elevationSeries": elevation_series,
            "elevationTracks": elevation_tracks,
        }

    def _find_obs_file(self, files: list[dict[str, Any]], station: str, system: str) -> str:
        candidates = []
        for row in files:
            if str(row.get("kind") or "").upper() != "OBS":
                continue
            sid = str(row.get("station_id") or row.get("station_code") or "").upper()
            code = str(row.get("station_code") or "").upper()
            path = self._resolved_path_for_row(row)
            if not path or station not in {sid, code}:
                continue
            candidates.append(path)
        if not candidates:
            return ""
        suffixes = self._SYS_OBS_SUFFIX.get(system, self._SYS_OBS_SUFFIX["GPS"])
        for suffix in suffixes:
            for path in candidates:
                if path.lower().endswith(suffix):
                    return path
        return candidates[0]

    def _find_nav_files(self, files: list[dict[str, Any]], system: str) -> list[str]:
        suffixes = self._SYS_NAV_SUFFIX.get(system, self._SYS_NAV_SUFFIX["GPS"])
        matching = []
        fallback = []
        for row in files:
            if str(row.get("kind") or "").upper() != "NAV":
                continue
            path = self._resolved_path_for_row(row)
            if not path:
                continue
            if any(path.lower().endswith(suffix) for suffix in suffixes):
                matching.append(path)
            else:
                fallback.append(path)
        return matching or fallback

    def _paths_for_kind(self, files: list[dict[str, Any]], kind: str) -> list[str]:
        paths = [
            self._resolved_path_for_row(row)
            for row in files
            if str(row.get("kind") or "").upper() == kind and row.get("file_path")
        ]
        return self._prefer_plain_files(paths)

    @staticmethod
    def _prefer_plain_files(paths: list[str]) -> list[str]:
        plain_keys = set()
        resolved: list[Path] = []
        for item in paths:
            path = Path(str(item or ""))
            if not str(path):
                continue
            resolved.append(path)
            suffix = path.suffix.lower()
            if suffix not in {".gz", ".z"}:
                plain_keys.add(str(path).lower())

        output = []
        seen = set()
        for path in resolved:
            suffix = path.suffix.lower()
            key = str(path).lower()
            if suffix in {".gz", ".z"}:
                plain = str(path.with_suffix("")).lower()
                if plain in plain_keys:
                    continue
            if key in seen:
                continue
            seen.add(key)
            output.append(str(path))
        return output

    @staticmethod
    def _resolved_path_for_row(row: dict[str, Any]) -> str:
        original = Path(str(row.get("file_path") or ""))
        if original.exists():
            return str(original)

        project_id = str(row.get("project_id") or row.get("projectId") or "")
        if project_id:
            parts = list(original.parts)
            if project_id in parts:
                rel_parts = parts[parts.index(project_id) + 1 :]
                relocated = settings.workspace_path / "projects" / project_id
                for part in rel_parts:
                    relocated /= part
                if relocated.exists():
                    return str(relocated)

            file_name = str(row.get("file_name") or original.name or "")
            kind_dir = str(row.get("kind") or "").lower()
            if file_name and kind_dir:
                relocated = settings.workspace_path / "projects" / project_id / "raw" / kind_dir / file_name
                if relocated.exists():
                    return str(relocated)

        return str(original)

    def _filtered_indices(self, satellite_ids: list[str], system: str, size: int) -> list[int]:
        prefix = self._SYS_PREFIX.get(system, "G")
        indices = [i for i, sat in enumerate(satellite_ids[:size]) if str(sat).upper().startswith(prefix)]
        return indices or list(range(min(len(satellite_ids), size)))

    def _sky_points(self, elevation: np.ndarray, azimuth: np.ndarray, satellite_ids: list[str], system: str) -> list[dict[str, Any]]:
        if elevation.ndim == 1:
            elevation = elevation.reshape((-1, 1))
        if azimuth.ndim == 1:
            azimuth = azimuth.reshape((-1, 1))
        size = min(elevation.shape[1], azimuth.shape[1])
        indices = self._filtered_indices(satellite_ids, system, size)
        points = []
        for col in indices[:24]:
            elev_col = elevation[:, col]
            az_col = azimuth[:, col]
            mask = np.isfinite(elev_col) & np.isfinite(az_col) & (elev_col > 0)
            if not mask.any():
                continue
            last = int(np.where(mask)[0][-1])
            elev_deg = float(np.degrees(elev_col[last]))
            az_deg = float(np.degrees(az_col[last])) % 360
            points.append(
                {
                    "sat": satellite_ids[col] if col < len(satellite_ids) else f"S{col + 1:02d}",
                    "az": round(az_deg, 2),
                    "el": round(elev_deg, 2),
                }
            )
        return points

    def _sky_tracks(
        self,
        elevation: np.ndarray,
        azimuth: np.ndarray,
        satellite_ids: list[str],
        system: str,
        max_tracks: int = 12,
        limit: int = 72,
    ) -> list[dict[str, Any]]:
        if elevation.ndim == 1:
            elevation = elevation.reshape((-1, 1))
        if azimuth.ndim == 1:
            azimuth = azimuth.reshape((-1, 1))
        size = min(elevation.shape[1], azimuth.shape[1])
        indices = self._filtered_indices(satellite_ids, system, size)
        tracks = []
        for col in indices[:max_tracks]:
            elev_col = elevation[:, col]
            az_col = azimuth[:, col]
            mask = np.isfinite(elev_col) & np.isfinite(az_col) & (elev_col > 0)
            if not mask.any():
                continue
            sampled = self._sample_indices(np.where(mask)[0], limit)
            points = [
                {
                    "az": round(float(np.degrees(az_col[idx])) % 360, 2),
                    "el": round(float(np.degrees(elev_col[idx])), 2),
                }
                for idx in sampled
            ]
            if len(points) >= 2:
                tracks.append(
                    {
                        "sat": satellite_ids[col] if col < len(satellite_ids) else f"S{col + 1:02d}",
                        "points": points,
                    }
                )
        return tracks

    def _sat_count_series(self, elevation: np.ndarray, satellite_ids: list[str], system: str) -> list[dict[str, Any]]:
        if elevation.ndim == 1:
            elevation = elevation.reshape((-1, 1))
        size = elevation.shape[1]
        indices = self._filtered_indices(satellite_ids, system, size)
        filtered = elevation[:, indices] if indices else elevation
        counts = (np.isfinite(filtered) & (filtered > 0)).sum(axis=1).astype(float)
        return self._sample_series(counts)

    def _mean_elevation_series(self, elevation: np.ndarray, satellite_ids: list[str], system: str) -> list[dict[str, Any]]:
        if elevation.ndim == 1:
            elevation = elevation.reshape((-1, 1))
        size = elevation.shape[1]
        indices = self._filtered_indices(satellite_ids, system, size)
        filtered = elevation[:, indices] if indices else elevation
        valid = np.where(np.isfinite(filtered) & (filtered > 0), np.degrees(filtered), np.nan)
        counts = np.isfinite(valid).sum(axis=1)
        sums = np.nansum(valid, axis=1)
        mean_elev = np.divide(sums, counts, out=np.zeros_like(sums, dtype=float), where=counts > 0)
        return self._sample_series(np.nan_to_num(mean_elev, nan=0.0))

    def _elevation_tracks(
        self,
        elevation: np.ndarray,
        satellite_ids: list[str],
        system: str,
        max_tracks: int = 10,
        limit: int = 72,
    ) -> list[dict[str, Any]]:
        if elevation.ndim == 1:
            elevation = elevation.reshape((-1, 1))
        size = elevation.shape[1]
        indices = self._filtered_indices(satellite_ids, system, size)
        tracks = []
        for col in indices[:max_tracks]:
            elev_col = elevation[:, col]
            mask = np.isfinite(elev_col) & (elev_col > 0)
            if not mask.any():
                continue
            sampled = self._sample_indices(np.where(mask)[0], limit)
            values = [
                {
                    "x": int(idx),
                    "value": round(float(np.degrees(elev_col[idx])), 3),
                }
                for idx in sampled
            ]
            if len(values) >= 2:
                tracks.append(
                    {
                        "sat": satellite_ids[col] if col < len(satellite_ids) else f"S{col + 1:02d}",
                        "values": values,
                    }
                )
        return tracks

    @staticmethod
    def _sample_series(values: np.ndarray, limit: int = 48) -> list[dict[str, Any]]:
        if values.size == 0:
            return []
        if values.size <= limit:
            indices = np.arange(values.size)
        else:
            indices = np.linspace(0, values.size - 1, limit).round().astype(int)
        return [{"x": int(idx), "value": round(float(values[idx]), 3)} for idx in indices]

    @staticmethod
    def _sample_indices(indices: np.ndarray, limit: int) -> np.ndarray:
        if indices.size <= limit:
            return indices
        sampled = np.linspace(0, indices.size - 1, limit).round().astype(int)
        return indices[sampled]

    @staticmethod
    def _blocked(
        title: str,
        summary: str,
        *,
        station: str = "",
        system: str = "GPS",
        obs_path: str = "",
        orbit_source: str = "",
        epochs: int = 0,
        satellites: int = 0,
    ) -> dict[str, Any]:
        return {
            "status": "blocked",
            "title": title,
            "summary": summary,
            "detail": "未生成真实天空图；界面将继续显示文件覆盖检查，不伪造卫星几何结果。",
            "station": station or "-",
            "system": system,
            "obsPath": str(obs_path),
            "orbitSource": orbit_source or "未提供",
            "epochs": int(epochs or 0),
            "satellites": int(satellites or 0),
            "visibleSatellites": 0,
            "realSkyAvailable": False,
            "serviceReady": True,
            "skyPoints": [],
            "skyTracks": [],
            "satCountSeries": [],
            "elevationSeries": [],
            "elevationTracks": [],
        }
