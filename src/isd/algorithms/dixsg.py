"""DIXSG computation per M_ISSION Get_DIXSG.m (Eq.12-14).

Extracted from matlab_metrics.py after removing MATLAB .mat file I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

import numpy as np


@dataclass(frozen=True)
class GpsMetricsBundle:
    roti: np.ndarray
    aatr: np.ndarray
    raatr: np.ndarray
    iaatr: np.ndarray | None = None


@dataclass(frozen=True)
class GpsCrotBundle:
    b: np.ndarray
    l: np.ndarray
    crot: np.ndarray
    satellite_ids: list[str] | None = None


@dataclass(frozen=True)
class DixsgBundle:
    adixsg: np.ndarray
    ll: np.ndarray
    mbl: np.ndarray


@dataclass(frozen=True)
class GpsSigmaPhiBundle:
    l1: np.ndarray | None = None
    l2: np.ndarray | None = None


# ---------------------------------------------------------------------------
# DIXSG computation per Get_DIXSG.m (Eq.12-14)
# ---------------------------------------------------------------------------

def compute_dixsg_from_crot_bundles(
    crot_by_station: Mapping[str, GpsCrotBundle],
    *,
    levels: int = 8,
    sensitivity_first: float = 50.0,
    sensitivity_step: float = 50.0,
    max_distance_km: float = 1000.0,
    minlon: float = -180.0,
    minlat: float = -90.0,
    maxlon: float = 180.0,
    maxlat: float = 90.0,
    dlat: float = 1.0,
    dlon: float = 0.5,
    should_stop: Callable[[], bool] | None = None,
    pair_filter_factor: float = 1.5,
) -> DixsgBundle:
    """Compute DIXSG per M_ISSION Get_DIXSG.m (Eq.12-14).

    Algorithm:
    1. For each station pair, compute FDIXSG sensitivity across all levels per Eq.(12)
    2. FDIXSG = (|cROT1-cROT2|/level)^3 * (d/D)^-1, binarized to {0,1} per Eq.(13)
    3. Grid assignment using Get_grid.m spatial binning per Eq.(14)
    4. Hourly aggregation: max across pairs, mean across grid cells
    """
    station_ids = sorted(crot_by_station.keys())
    if len(station_ids) < 2:
        raise ValueError("DIXSG requires at least two stations")

    numlon = int(np.ceil((maxlon - minlon) / dlon))
    numlat = int(np.ceil((maxlat - minlat) / dlat))
    lon_edges = np.arange(minlon, maxlon + dlon, dlon)
    lat_edges = np.arange(minlat, maxlat + dlat, dlat)
    level_values = np.array(
        [sensitivity_first + idx * sensitivity_step for idx in range(levels)],
        dtype=float,
    )

    ll = np.full((24, numlat, numlon), np.nan, dtype=float)
    hour_sum = np.zeros(24, dtype=float)
    hour_count = np.zeros(24, dtype=int)
    has_pair_value = False
    centers = {
        station_id: _estimate_bundle_center(bundle)
        for station_id, bundle in crot_by_station.items()
    }
    prefilter_distance_km = max_distance_km * max(pair_filter_factor, 1.0)
    for idx_a in range(len(station_ids) - 1):
        for idx_b in range(idx_a + 1, len(station_ids)):
            if should_stop is not None and should_stop():
                raise InterruptedError("DIXSG computation stopped")
            sid_a = station_ids[idx_a]
            sid_b = station_ids[idx_b]
            center_a = centers.get(sid_a)
            center_b = centers.get(sid_b)
            if (
                center_a is not None
                and center_b is not None
                and _spherical_distance_km(*center_a, *center_b) > prefilter_distance_km
            ):
                continue
            f1 = crot_by_station[sid_a]
            f2 = crot_by_station[sid_b]
            tall = _compute_pair_tall(
                f1, f2,
                level_values=level_values,
                max_distance_km=max_distance_km,
                minlon=minlon, minlat=minlat, maxlon=maxlon, maxlat=maxlat,
                lon_edges=lon_edges, lat_edges=lat_edges,
                numlon=numlon, numlat=numlat,
            )
            if tall is None:
                continue
            has_pair_value = True
            for hour in range(24):
                grid = tall[hour]
                finite = np.isfinite(grid)
                if not finite.any():
                    continue
                hour_count[hour] += int(finite.sum())
                hour_sum[hour] += float(np.nansum(grid))
                ll[hour] = _nanmax_preserve(ll[hour], grid)

    if not has_pair_value:
        ll = np.full((24, numlat, numlon), np.nan, dtype=float)
        adixsg = np.full(24, np.nan, dtype=float)
        mbl = np.array([maxlon, minlon, maxlat, minlat, float(levels)], dtype=float)
        return DixsgBundle(adixsg=adixsg, ll=ll, mbl=mbl)

    adixsg = np.full(24, np.nan, dtype=float)
    valid_hours = hour_count > 0
    adixsg[valid_hours] = hour_sum[valid_hours] / hour_count[valid_hours]

    mbl = np.array([maxlon, minlon, maxlat, minlat, float(levels)], dtype=float)
    return DixsgBundle(adixsg=adixsg, ll=ll, mbl=mbl)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cal_dipp2(b1: np.ndarray, l1: np.ndarray, b2: np.ndarray, l2: np.ndarray) -> np.ndarray:
    """Inter-station IPP distance per M_ISSION cal_DIPP2.m (Haversine, R=6828.137 km)."""
    rows = min(b1.shape[0], b2.shape[0])
    cols = min(b1.shape[1], b2.shape[1])
    bb1, ll1 = b1[:rows, :cols], l1[:rows, :cols]
    bb2, ll2 = b2[:rows, :cols], l2[:rows, :cols]
    d = np.full((rows, cols), np.nan, dtype=float)
    radius_km = 6828.137

    for col in range(cols):
        for row in range(rows):
            if not (ll1[row, col] != 0 and ll2[row, col] != 0 and
                    bb1[row, col] != 0 and bb2[row, col] != 0 and
                    np.isfinite(bb1[row, col]) and np.isfinite(ll1[row, col]) and
                    np.isfinite(bb2[row, col]) and np.isfinite(ll2[row, col])):
                continue
            dlat = ll1[row, col] - ll2[row, col]
            dlon = bb1[row, col] - bb2[row, col]
            a = (np.sin(dlat / 2.0) ** 2) + np.cos(bb1[row, col]) * np.cos(bb2[row, col]) * (np.sin(dlon / 2.0) ** 2)
            c = 2.0 * np.arcsin(np.sqrt(a))
            d[row, col] = radius_km * c
    return d


def _align_satellite_columns(
    f1: GpsCrotBundle, f2: GpsCrotBundle, rows: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    ids1 = (f1.satellite_ids or []) if f1.satellite_ids else None
    ids2 = (f2.satellite_ids or []) if f2.satellite_ids else None

    if ids1 is not None and ids2 is not None:
        common = [s for s in ids1 if s in ids2]
        if not common:
            return None
        idx1 = [ids1.index(s) for s in common]
        idx2 = [ids2.index(s) for s in common]
        n = min(rows, f1.crot.shape[0], f2.crot.shape[0])
        return (f1.crot[:n, :][:, idx1], f2.crot[:n, :][:, idx2],
                f1.b[:n, :][:, idx1], f1.l[:n, :][:, idx1],
                f2.b[:n, :][:, idx2], f2.l[:n, :][:, idx2])

    cols = min(f1.crot.shape[1], f2.crot.shape[1])
    n = min(rows, f1.crot.shape[0], f2.crot.shape[0])
    return (f1.crot[:n, :cols], f2.crot[:n, :cols],
            f1.b[:n, :cols], f1.l[:n, :cols],
            f2.b[:n, :cols], f2.l[:n, :cols])


def _compute_pair_tall(
    f1: GpsCrotBundle, f2: GpsCrotBundle,
    *, level_values, max_distance_km, minlon, minlat,
    maxlon, maxlat, lon_edges, lat_edges, numlon, numlat,
) -> np.ndarray | None:
    rows = min(f1.crot.shape[0], f2.crot.shape[0])
    aligned = _align_satellite_columns(f1, f2, rows)
    if aligned is None:
        return None
    c1, c2, b1, l1, b2, l2 = aligned
    rows = c1.shape[0]

    d = _cal_dipp2(b1, l1, b2, l2)
    if np.isnan(d).all():
        return None

    d_filtered = d.copy()
    d_filtered[(d > max_distance_km) & np.isfinite(d)] = np.nan

    fdixsg = np.zeros_like(c1, dtype=float)
    for level in level_values:
        with np.errstate(invalid="ignore", divide="ignore"):
            value = ((np.abs(c1 - c2) / level) ** 3) * ((d_filtered / max_distance_km) ** -1)
        part = value.copy()
        part[part > 1] = 1
        part[~np.isfinite(part)] = 0
        part[part < 1] = 0
        fdixsg = fdixsg + part

    if np.isnan(fdixsg).all() and not (fdixsg > 0).any():
        return None

    l1_deg = np.mod(l1 * 180.0 / np.pi + 180.0, 360.0) - 180.0
    l2_deg = np.mod(l2 * 180.0 / np.pi + 180.0, 360.0) - 180.0
    b1_deg = b1 * 180.0 / np.pi
    b2_deg = b2 * 180.0 / np.pi

    lon = np.full_like(l1_deg, np.nan, dtype=float)
    lat = np.full_like(b1_deg, np.nan, dtype=float)
    valid = (l1_deg != 0) & (l2_deg != 0) & (b1_deg != 0) & (b2_deg != 0)
    lon[valid] = (l1_deg[valid] + l2_deg[valid]) / 2.0
    lat[valid] = (b1_deg[valid] + b2_deg[valid]) / 2.0

    tall = np.full((24, numlat, numlon), np.nan, dtype=float)
    has_value = False
    for hour in range(24):
        row_slice = slice(hour * 120, min((hour + 1) * 120, rows))
        lo, la, fd = lon[row_slice, :], lat[row_slice, :], fdixsg[row_slice, :]
        mask = (lo != 0) & (la != 0) & np.isfinite(fd) & np.isfinite(lo) & np.isfinite(la)
        if not mask.any():
            continue
        lo_v, la_v, fd_v = lo[mask], la[mask], fd[mask]
        lon_idx = np.searchsorted(lon_edges, lo_v, side="right") - 1
        lat_idx = np.searchsorted(lat_edges, la_v, side="right") - 1
        ok = ((lon_idx >= 0) & (lon_idx < numlon) & (lat_idx >= 0) & (lat_idx < numlat) &
              (lo_v > minlon) & (lo_v <= maxlon) & (la_v > minlat) & (la_v <= maxlat))
        if not ok.any():
            continue
        rows_idx = numlat - 1 - lat_idx[ok]
        cols_idx = lon_idx[ok]
        grid = tall[hour]
        for r, c, value in zip(rows_idx, cols_idx, fd_v[ok]):
            current = grid[r, c]
            if np.isnan(current) or value > current:
                grid[r, c] = value
        has_value = True

    if not has_value:
        return None
    return tall


def _nanmax_preserve(lhs: np.ndarray | None, rhs: np.ndarray) -> np.ndarray:
    if lhs is None:
        return rhs.copy()
    out = lhs.copy()
    lhs_nan, rhs_nan = np.isnan(lhs), np.isnan(rhs)
    out[lhs_nan] = rhs[lhs_nan]
    both = ~lhs_nan & ~rhs_nan
    out[both] = np.maximum(lhs[both], rhs[both])
    out[rhs_nan & lhs_nan] = np.nan
    return out


def _estimate_bundle_center(bundle: GpsCrotBundle) -> tuple[float, float] | None:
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


def _spherical_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = (np.sin(dlat / 2.0) ** 2) + np.cos(lat1) * np.cos(lat2) * (np.sin(dlon / 2.0) ** 2)
    c = 2.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    return float(6378.137 * c)
