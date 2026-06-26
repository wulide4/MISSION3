"""Regional ROTI mapping per M_ISSION get_RegionalROTI.m.

Maps per-satellite ROTI values onto a geographic grid using IPP coordinates.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class RegionalRotiResult:
    grid: np.ndarray
    hourly_grids: list[np.ndarray | None]
    lat_edges: np.ndarray
    lon_edges: np.ndarray
    n_lats: int
    n_lons: int


def _bin_to_grid(
    values: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    lat_edges: np.ndarray,
    lon_edges: np.ndarray,
) -> np.ndarray:
    """Bin scattered values onto a 2D lat/lon grid via averaging.

    Per get_RegionalROTI.m: for each valid point, compute grid cell index,
    accumulate sum and count, then divide.
    """
    n_lats = len(lat_edges) - 1
    n_lons = len(lon_edges) - 1
    grid_sum = np.zeros((n_lats, n_lons), dtype=float)
    grid_count = np.zeros((n_lats, n_lons), dtype=int)

    flat_val = values.ravel()
    flat_lat = lat.ravel()
    flat_lon = lon.ravel()

    valid = np.isfinite(flat_val) & np.isfinite(flat_lat) & np.isfinite(flat_lon)
    flat_val = flat_val[valid]
    flat_lat = flat_lat[valid]
    flat_lon = flat_lon[valid]

    if len(flat_val) == 0:
        return np.full((n_lats, n_lons), np.nan, dtype=float)

    # Digitize to find bin indices
    lat_idx = np.digitize(flat_lat, lat_edges) - 1
    lon_idx = np.digitize(flat_lon, lon_edges) - 1

    # Clip to valid range
    lat_idx = np.clip(lat_idx, 0, n_lats - 1)
    lon_idx = np.clip(lon_idx, 0, n_lons - 1)

    # Accumulate using np.add.at for efficiency
    np.add.at(grid_sum, (lat_idx, lon_idx), flat_val)
    np.add.at(grid_count, (lat_idx, lon_idx), 1)

    with np.errstate(invalid='ignore', divide='ignore'):
        grid = np.where(grid_count > 0, grid_sum / grid_count, np.nan)

    return grid


def compute_regional_roti(
    roti: np.ndarray,
    ipp_lat: np.ndarray,
    ipp_lon: np.ndarray,
    lat_min: float = -90.0,
    lat_max: float = 90.0,
    lon_min: float = -180.0,
    lon_max: float = 180.0,
    lat_resolution: float = 1.0,
    lon_resolution: float = 1.0,
    epochs_per_hour: int = 120,
    total_hours: int = 24,
) -> RegionalRotiResult:
    """Regional ROTI mapping per M_ISSION get_RegionalROTI.m.

    1. Divide the day into hourly segments
    2. For each hour, bin ROTI values onto a lat/lon grid using IPP coordinates
    3. Merge all hourly grids into a final grid
    4. Return both hourly grids and the merged result
    """
    if roti.ndim == 1:
        roti = roti.reshape(-1, 1)
    if ipp_lat.ndim == 1:
        ipp_lat = ipp_lat.reshape(-1, 1)
    if ipp_lon.ndim == 1:
        ipp_lon = ipp_lon.reshape(-1, 1)

    n_lats = max(1, int(np.ceil((lat_max - lat_min) / lat_resolution)))
    n_lons = max(1, int(np.ceil((lon_max - lon_min) / lon_resolution)))
    lat_edges = np.linspace(lat_min, lat_max, n_lats + 1)
    lon_edges = np.linspace(lon_min, lon_max, n_lons + 1)

    hourly_grids: list[np.ndarray | None] = []

    for h in range(total_hours):
        t_start = h * epochs_per_hour
        t_end = min((h + 1) * epochs_per_hour, roti.shape[0])

        if t_start >= roti.shape[0]:
            hourly_grids.append(None)
            continue

        roti_seg = roti[t_start:t_end, :]
        lat_seg = ipp_lat[t_start:t_end, :]
        lon_seg = ipp_lon[t_start:t_end, :]

        grid = _bin_to_grid(roti_seg, lat_seg, lon_seg, lat_edges, lon_edges)
        hourly_grids.append(grid)

    # Merge hourly grids: average non-NaN values
    merged_sum = np.zeros((n_lats, n_lons), dtype=float)
    merged_count = np.zeros((n_lats, n_lons), dtype=int)

    for grid in hourly_grids:
        if grid is None:
            continue
        valid = np.isfinite(grid)
        merged_sum[valid] += grid[valid]
        merged_count[valid] += 1

    with np.errstate(invalid='ignore', divide='ignore'):
        merged = np.where(merged_count > 0, merged_sum / merged_count, np.nan)

    return RegionalRotiResult(
        grid=merged,
        hourly_grids=hourly_grids,
        lat_edges=lat_edges,
        lon_edges=lon_edges,
        n_lats=n_lats,
        n_lons=n_lons,
    )


def merge_station_regional_grids(
    station_results: list[RegionalRotiResult],
) -> np.ndarray:
    """Merge regional ROTI grids from multiple stations.

    Per M_ISSION: average overlapping valid cells across stations.
    """
    if not station_results:
        return np.array([[]], dtype=float)

    ref = station_results[0]
    n_lats = ref.n_lats
    n_lons = ref.n_lons

    merged_sum = np.zeros((n_lats, n_lons), dtype=float)
    merged_count = np.zeros((n_lats, n_lons), dtype=int)

    for result in station_results:
        grid = result.grid
        if grid.shape != (n_lats, n_lons):
            continue
        valid = np.isfinite(grid)
        merged_sum[valid] += grid[valid]
        merged_count[valid] += 1

    with np.errstate(invalid='ignore', divide='ignore'):
        return np.where(merged_count > 0, merged_sum / merged_count, np.nan)
