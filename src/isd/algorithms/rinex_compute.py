"""RINEX-based scintillation computation strictly following M_ISSION paper (wenxian.pdf).

Data flow per M_ISSION paper:
  RINEX OBS -> L4 = (c/f1)*L1 - (c/f2)*L2                    (Eq.6)
  -> STEC = L4 * para  (para = f1^2*f2^2 / ((f1^2-f2^2)*Kei))
  -> dSTEC(u) = STEC(u+1) - STEC(u)
  -> ROT = dSTEC * 2
  -> ROTI = std(ROT(m-10:m-1)) ddof=1 for m=11:2881          (Eq.7-8)
  -> AATR = 2*dSTEC / M  (M = mapping function per Eq.9)      (Eq.9)
  -> RMS AATR = hourly RMS per Eq.(10)                         (Eq.10)
  -> sigma_phi: preprocessing chain + Butterworth + std(ddof=0) (Eq.5)

All equations reference the paper's equation numbers.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from isd.algorithms.metrics import (
    GPS_F1,
    GPS_F2,
    GAL_F1,
    GAL_F5,
    BDS_F2,
    BDS_F6,
    LIGHT_SPEED,
    GLO_FREQ_CHANNELS,
    ScintillationConfig,
    aatr_from_dstec,
    check_anomalies,
    compute_l4,
    compute_rot,
    compute_s4c,
    compute_stec,
    compute_stec_for_crot,
    crot_compute,
    forward_diff_stec,
    rms_aatr_hourly,
    roti_from_rot,
    sigma_phi_from_filtered,
)
from isd.algorithms.preprocess import (
    butterworth_filter,
)
from isd.algorithms.sp3_orbit import (
    compute_elevation_azimuth,
    epoch_times_to_seconds,
    interpolate_sp3_to_epochs,
    parse_sp3,
)
from isd.infrastructure.filesystem.rinex_reader import read_rinex_obs

logger = logging.getLogger(__name__)

SYSTEM_FREQS = {
    'GPS': (GPS_F1, GPS_F2),
    'GAL': (GAL_F1, GAL_F5),
    'BDS': (BDS_F2, BDS_F6),
}

# IPP-related constants per M_ISSION Get_dif.m / cal_IPP2.m
EARTH_RADIUS_KM = 6371.0
IONO_HEIGHT_IPP_KM = 450.0
IPP_SPHERE_RADIUS_KM = 6371.0 + 450.0  # R_E + h_ion


def _xyz_to_blh(x: float, y: float, z: float) -> tuple[float, float]:
    """XYZ to geodetic (lat, lon) in radians per M_ISSION XYZtoBLH.m.

    WGS-84: a=6378137.0, b=6356752.3142. Iterative latitude.
    """
    a = 6378137.0
    b_val = 6356752.3142
    e2 = 1.0 - (b_val / a) ** 2
    lon = np.arctan2(y, x)
    lat = np.arctan(z / np.sqrt(x * x + y * y))
    err = 1e10
    while err > 0.00001 / 206265:
        w = np.sqrt(1.0 - e2 * (np.sin(lat) ** 2))
        n = a / w
        old = lat
        lat = np.arctan((z + n * e2 * np.sin(lat)) / np.sqrt(x * x + y * y))
        err = float(np.abs(lat - old))
    return lat, lon


def _get_system_freqs(system: str) -> tuple[float, float]:
    return SYSTEM_FREQS.get(system, (GPS_F1, GPS_F2))


def _compute_l4_stec(
    phase_l1: np.ndarray, phase_l2: np.ndarray, gnss_system: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute L4 geometry-free combination with system-specific frequencies.

    For GLONASS, each satellite has a different frequency channel.
    Returns (L4, placeholder_STEC) — actual STEC is computed separately for GLO.
    """
    if gnss_system == 'GLO':
        n_sats = phase_l1.shape[1] if phase_l1.ndim == 2 else 1
        l4 = np.full_like(phase_l1, np.nan, dtype=float)
        for i in range(min(n_sats, len(GLO_FREQ_CHANNELS))):
            k = GLO_FREQ_CHANNELS[i]
            f1 = (1602 + k * 0.5625) * 1e6
            f2 = (1246 + k * 0.4375) * 1e6
            if phase_l1.ndim == 2:
                l4[:, i] = (LIGHT_SPEED / f1) * phase_l1[:, i] - (LIGHT_SPEED / f2) * phase_l2[:, i]
            else:
                l4[i] = (LIGHT_SPEED / f1) * phase_l1[i] - (LIGHT_SPEED / f2) * phase_l2[i]
        return l4, l4  # STEC placeholder for GLO
    else:
        f1, f2 = _get_system_freqs(gnss_system)
        l4 = compute_l4(phase_l1, phase_l2, f1, f2)
        return l4, l4


def _compute_stec_glo(l4_clean: np.ndarray) -> np.ndarray:
    """Compute STEC for GLONASS with per-satellite frequencies."""
    if l4_clean.ndim == 1:
        l4_clean = l4_clean.reshape(-1, 1)
    n_sats = l4_clean.shape[1]
    stec = np.full_like(l4_clean, np.nan, dtype=float)
    for i in range(min(n_sats, len(GLO_FREQ_CHANNELS))):
        k = GLO_FREQ_CHANNELS[i]
        f1 = (1602 + k * 0.5625) * 1e6
        f2 = (1246 + k * 0.4375) * 1e6
        para = (f1 * f1 * f2 * f2) / ((f1 * f1 - f2 * f2) * 40.309e16)
        stec[:, i] = l4_clean[:, i] * para
    return stec


@dataclass
class ScintillationResult:
    roti: np.ndarray | None = None
    iaatr: np.ndarray | None = None
    aatr: np.ndarray | None = None
    aatr_iaatr: np.ndarray | None = None
    sigma_phi_f: np.ndarray | None = None
    s4c: np.ndarray | None = None
    s4c_s2: np.ndarray | None = None
    crot: np.ndarray | None = None
    crot_ipp_b: np.ndarray | None = None
    crot_ipp_l: np.ndarray | None = None
    ipp_b: np.ndarray | None = None
    ipp_l: np.ndarray | None = None
    gf_phase: np.ndarray | None = None
    satellite_ids: list[str] | None = None
    num_epochs: int = 0
    num_satellites: int = 0
    station_code: str = ''
    elevation_rad: np.ndarray | None = None
    azimuth_rad: np.ndarray | None = None


def _compute_elevation_from_sp3(
    obs_data,
    sp3_paths: list[str | Path],
) -> tuple[np.ndarray, np.ndarray] | None:
    """Compute elevation/azimuth from SP3 files matching M_ISSION Get_EA.m."""
    if not sp3_paths or obs_data.approx_xyz is None:
        return None
    if not obs_data.epoch_times:
        return None

    try:
        sp3_list = []
        for p in sp3_paths:
            path = Path(p)
            if path.exists():
                sp3_list.append(parse_sp3(path))
        if not sp3_list:
            return None

        target_seconds = epoch_times_to_seconds(obs_data.epoch_times)
        if len(target_seconds) == 0:
            return None

        # Only interpolate satellites present in RINEX OBS (typically ~10-15 GPS vs 121 total)
        sat_filter = set(obs_data.satellite_ids) if obs_data.satellite_ids else None
        sat_pos = interpolate_sp3_to_epochs(
            sp3_list, target_seconds, lagrange_order=11, satellite_filter=sat_filter,
        )
        if not sat_pos:
            return None

        elev, az = compute_elevation_azimuth(
            obs_data.approx_xyz,
            sat_pos,
            satellite_order=obs_data.satellite_ids,
        )
        return elev, az
    except Exception as exc:
        logger.warning("SP3 elevation computation failed: %s", exc)
        return None


def compute_scintillation_from_rinex(
    file_path: str | Path,
    config: ScintillationConfig | None = None,
    compute_metrics: list[str] | None = None,
    sp3_paths: list[str | Path] | None = None,
    gnss_system: str = 'GPS',
    clk_paths: list[str | Path] | None = None,
    atx_path: str | Path | None = None,
    bsx_path: str | Path | None = None,
    nav_paths: list[str | Path] | None = None,
) -> ScintillationResult:
    """Main entry: RINEX -> scintillation indices per M_ISSION pipeline.

    Pipeline strictly follows wenxian.pdf Fig.1 and corresponding MATLAB code.
    gnss_system selects which GNSS constellation to process ('GPS', 'GLO', 'GAL', 'BDS').
    """
    if config is None:
        config = ScintillationConfig()

    if compute_metrics is None:
        compute_metrics = ['ROTI', 'IAATR', 'AATR', 'SIGMA_PHI_F']

    obs_data = read_rinex_obs(file_path, gnss_system=gnss_system)
    if obs_data.phase_l1 is None or obs_data.phase_l2 is None:
        return ScintillationResult(
            station_code=obs_data.station_code,
            num_epochs=obs_data.num_epochs,
        )

    if obs_data.num_satellites == 0:
        return ScintillationResult(
            station_code=obs_data.station_code,
            num_epochs=obs_data.num_epochs,
        )

    phase_l1 = obs_data.phase_l1
    phase_l2 = obs_data.phase_l2

    # Compute L4 with system-specific frequencies
    l4, stec = _compute_l4_stec(phase_l1, phase_l2, gnss_system)
    l4_clean = l4.copy()
    l4_clean[l4_clean == 0] = np.nan

    # Compute elevation/azimuth from SP3 per Get_EA.m
    elev_az_result = _compute_elevation_from_sp3(obs_data, sp3_paths or [])
    elevation_rad = None
    azimuth_rad = None
    if elev_az_result is not None:
        elevation_rad, azimuth_rad = elev_az_result

    # Fallback: compute elevation/azimuth from NAV (broadcast ephemeris) if SP3 not available
    if (elevation_rad is None or azimuth_rad is None) and nav_paths:
        from isd.algorithms.nav_orbit import parse_rinex_nav, compute_elevation_azimuth_from_nav

        # Map GNSS system to NAV file suffix
        # RINEX 2: .26N (GPS), .26G (GLO), .26L (GAL), .26C (BDS)
        # RINEX 3: _GN.rnx (GPS), _RN.rnx (GLO), _EN.rnx (GAL), _CN.rnx (BDS), _MN.rnx (mixed)
        system_nav_suffix = {
            'GPS': ('.26N', '_GN', '_MN'),      # GPS NAV or mixed NAV
            'GLO': ('.26G', '_RN'),              # GLONASS NAV
            'GAL': ('.26L', '_EN'),              # Galileo NAV
            'BDS': ('.26C', '_CN'),              # BeiDou NAV
        }
        preferred_suffixes = system_nav_suffix.get(gnss_system, ('.26N', '_GN', '_MN'))

        nav_data = None
        nav_path_obj = None

        # First, try to find NAV file matching the GNSS system
        for nav_path in nav_paths:
            path = Path(nav_path)
            if not path.exists():
                continue
            # Check if this NAV file matches the system (RINEX 2 or RINEX 3 suffix)
            path_lower = path.name.lower()
            for suffix in preferred_suffixes:
                if path_lower.endswith(suffix.lower()):
                    try:
                        nav_data = parse_rinex_nav(path)
                        nav_path_obj = path
                        logger.info("Matched NAV file for %s: %s", gnss_system, path.name)
                        break
                    except Exception:
                        pass
            if nav_data:
                break

        # Fallback: use any available NAV file
        if nav_data is None:
            for nav_path in nav_paths:
                nav_path_obj = Path(nav_path)
                if nav_path_obj.exists():
                    try:
                        nav_data = parse_rinex_nav(nav_path_obj)
                        logger.info("Using fallback NAV file: %s", nav_path_obj.name)
                        break
                    except Exception as exc:
                        logger.warning("Failed to parse NAV %s: %s", nav_path_obj.name, exc)

        if nav_data:
            try:
                nav_elev_az = compute_elevation_azimuth_from_nav(nav_data, obs_data)
                if nav_elev_az is not None:
                    elevation_rad, azimuth_rad = nav_elev_az
            except Exception as exc:
                logger.warning("NAV elevation computation failed: %s", exc)

    result = ScintillationResult(
        station_code=obs_data.station_code,
        satellite_ids=obs_data.satellite_ids,
        num_epochs=obs_data.num_epochs,
        num_satellites=obs_data.num_satellites,
        gf_phase=l4_clean,
        elevation_rad=elevation_rad,
        azimuth_rad=azimuth_rad,
    )

    # Compute IPP coordinates from elevation/azimuth for all metrics
    if (
        elevation_rad is not None
        and azimuth_rad is not None
        and obs_data.approx_xyz is not None
        and len(obs_data.approx_xyz) >= 3
    ):
        result.ipp_b, result.ipp_l = _compute_ipp_coordinates(
            elevation_rad, azimuth_rad, obs_data.approx_xyz,
        )

    # STEC already computed inside _compute_l4_stec for GPS/GAL/BDS;
    # for GLO it was per-satellite
    f1, f2 = _get_system_freqs(gnss_system)
    if gnss_system == 'GLO':
        stec = _compute_stec_glo(l4_clean)
    else:
        stec = compute_stec(l4_clean, f1, f2)

    # dSTEC per Get_L_ROTI.m lines 162-164
    dstec = forward_diff_stec(stec)

    # ROT = dSTEC * 2 per Get_L_ROTI.m line 165
    rot = compute_rot(dstec)

    if 'ROTI' in compute_metrics:
        # ROTI per Get_L_ROTI.m lines 166-168 (Eq.7-8)
        roti = roti_from_rot(rot, total_epochs=config.total_epochs)
        roti = check_anomalies(roti, diff_threshold=config.roti_diff_threshold,
                               min_arc_length=10)
        # Absolute cap: ROTI > 5 TECU/min is physically unrealistic
        # (Pi et al. 1997: extreme scintillation ROTI < 5)
        roti = np.where(np.isfinite(roti) & (np.abs(roti) > 5.0), np.nan, roti)
        result.roti = roti

    if 'IAATR' in compute_metrics:
        # IAATR per Eq.(9): AATR = 2*dSTEC/M
        if elevation_rad is not None:
            iaatr = aatr_from_dstec(dstec, elevation_rad,
                                    earth_radius_km=config.earth_radius_km,
                                    iono_height_km=config.iono_height_km)
        else:
            # Without elevation, estimate AATR using a typical mapping function
            # value (M ~ 2.0 for mid-latitude 30-degree elevation).
            # This provides physically meaningful TECU/min units instead of
            # raw ROT which is in TECU/epoch.
            typical_m = 2.0
            iaatr = rot / typical_m
        # Apply anomaly cleaning to remove cycle slip artifacts
        # (same threshold as AATR per checkAnomaliesaatr.m)
        iaatr = check_anomalies(iaatr, diff_threshold=config.aatr_diff_threshold,
                                min_arc_length=10)
        # Absolute cap: IAATR > 5 TECU/min is physically unrealistic
        # (Sanz et al. 2014: extreme AATR < 2)
        iaatr = np.where(np.isfinite(iaatr) & (np.abs(iaatr) > 5.0), np.nan, iaatr)
        result.iaatr = iaatr

    if 'AATR' in compute_metrics:
        # AATR per Get_AATR.m GPS_AATR lines 208-211 (Eq.9)
        if elevation_rad is not None:
            iaatr = aatr_from_dstec(dstec, elevation_rad,
                                    earth_radius_km=config.earth_radius_km,
                                    iono_height_km=config.iono_height_km)
        else:
            # Without elevation, estimate AATR using a typical mapping function
            # value (M ~ 2.0) to maintain correct TECU/min units.
            typical_m = 2.0
            iaatr = rot / typical_m
        # checkAnomaliesaatr.m: threshold=5.2, min_arc=5
        # Applied for both elevation and non-elevation paths to remove
        # cycle slip residuals and other outliers before RMS aggregation.
        # Use min_arc=5 (vs MATLAB's 10) because elevation NaN gaps create
        # shorter arcs in our pipeline.
        iaatr = check_anomalies(iaatr, diff_threshold=config.aatr_diff_threshold,
                                min_arc_length=5)
        # Absolute cap per-epoch before RMS aggregation
        iaatr = np.where(np.isfinite(iaatr) & (np.abs(iaatr) > 5.0), np.nan, iaatr)
        result.aatr_iaatr = iaatr
        if 'IAATR' not in compute_metrics:
            result.iaatr = iaatr
        # RMS AATR per Get_AATR.m lines 213-218 (Eq.10)
        result.aatr = rms_aatr_hourly(iaatr, hourly_epochs=config.aatr_hourly_epochs)

    if 'SIGMA_PHI_F' in compute_metrics:
        # sigma_phi_f uses GF combination (L4) which cancels geometry/clocks
        # natively — no PPP correction needed. The 75s compute_ppp_correction
        # is only required for metrics that need precise receiver position.
        sigma = _compute_sigma_phi_f(
            phase_l1, phase_l2, f1, f2, config,
            elevation_rad=elevation_rad,
        )
        result.sigma_phi_f = sigma

    if 'S4C' in compute_metrics:
        # S4C requires SNR (S1/S2) data from RINEX OBS.
        # If SNR arrays are not available from the reader, result.s4c stays None
        # and the task worker will fall back to synthetic generation.
        snr_l1 = getattr(obs_data, 'snr_l1', None)
        snr_l2 = getattr(obs_data, 'snr_l2', None)
        if snr_l1 is not None and snr_l1.size > 0:
            # Apply elevation mask: zero out SNR for satellites below cutoff
            # (matches IonoMoni apply_elevation_mask_for_S4C)
            if elevation_rad is not None:
                cutoff_rad = np.deg2rad(config.cutoff_elevation_deg)
                mask = (elevation_rad > 0) & (elevation_rad < cutoff_rad)
                snr_l1 = snr_l1.copy()
                snr_l1[mask] = 0.0
                if snr_l2 is not None:
                    snr_l2 = snr_l2.copy()
                    snr_l2[mask] = 0.0

            result.s4c, result.s4c_s2 = compute_s4c(
                snr_l1, snr_l2,
                n_trend=config.s4c_n_trend,
                l_stat=config.s4c_l_stat,
            )

    if 'CROT' in compute_metrics or 'DIXSG' in compute_metrics:
        crot, ipp_b, ipp_l = _compute_crot_with_ipp(
            l4_clean, f1, f2, gnss_system,
            obs_data.approx_xyz,
            elevation_rad, azimuth_rad,
            config,
        )
        result.crot = crot
        result.crot_ipp_b = ipp_b
        result.crot_ipp_l = ipp_l

    return result


def _compute_ipp_coordinates(
    elevation_rad: np.ndarray,
    azimuth_rad: np.ndarray,
    approx_xyz: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute IPP lat/lon in radians from elevation/azimuth and station XYZ.

    Per Get_dif.m: IPP at 450 km ionospheric shell height.
    Returns (ipp_b, ipp_l) arrays in radians, same shape as elevation_rad.
    """
    sb, sl = _xyz_to_blh(float(approx_xyz[0]), float(approx_xyz[1]), float(approx_xyz[2]))
    rows, cols = elevation_rad.shape
    ipp_b = np.full((rows, cols), np.nan, dtype=float)
    ipp_l = np.full((rows, cols), np.nan, dtype=float)

    R_E = 6371000.0
    h_ion = 450000.0

    for col in range(cols):
        for row in range(rows):
            if elevation_rad[row, col] == 0:
                continue
            ippz = np.arcsin(
                R_E * np.sin(np.pi / 2.0 - elevation_rad[row, col]) / (R_E + h_ion)
            )
            t = np.pi / 2.0 - elevation_rad[row, col] - ippz
            lat = np.arcsin(
                np.sin(sb) * np.cos(t) + np.cos(sb) * np.sin(t) * np.cos(azimuth_rad[row, col])
            )
            lon = sl + np.arcsin(
                np.sin(t) * np.sin(azimuth_rad[row, col]) / np.cos(lat)
            )
            ipp_b[row, col] = lat
            ipp_l[row, col] = lon

    return ipp_b, ipp_l


def _compute_crot_with_ipp(
    l4_clean: np.ndarray,
    f1: float,
    f2: float,
    gnss_system: str,
    approx_xyz: np.ndarray | None,
    elevation_rad: np.ndarray | None,
    azimuth_rad: np.ndarray | None,
    config: ScintillationConfig,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
    """Compute cROT with IPP coordinates per Get_cROT.m (Eq.11).

    Per the MATLAB pipeline:
      STEC = L4 * 1e-3 * para * 1e6
      dSTEC = forward diff
      IPP coords via Get_dif (450km shell)
      cROT = |dSTEC / dif| * 2

    Returns (cROT, ipp_lat_rad, ipp_lon_rad).
    """
    # STEC with cROT scaling per Get_cROT.m
    # GPS (line 152): STEC = L4 * 1e-3 * para * 1e6  (= L4 * para * 1e3)
    # GLO (line 192): STEC = L4 * para * 1e3
    # BDS (line 224): STEC = L4 * para * 1e3
    # GAL (line 293): STEC = L4 * para * 1e3
    if gnss_system == 'GLO':
        stec = _compute_stec_glo(l4_clean) * 1e3
    else:
        stec = compute_stec_for_crot(l4_clean, f1, f2)

    # dSTEC
    dstec = forward_diff_stec(stec)

    # Compute IPP coordinates if elevation/azimuth available
    ipp_b = None
    ipp_l = None

    if (
        elevation_rad is not None
        and azimuth_rad is not None
        and approx_xyz is not None
        and len(approx_xyz) >= 3
    ):
        ipp_b, ipp_l = _compute_ipp_coordinates(elevation_rad, azimuth_rad, approx_xyz)

        # Compute IPP inter-epoch distances via haversine
        ipp_sphere_r = (EARTH_RADIUS_KM + IONO_HEIGHT_IPP_KM)
        dif = np.full_like(ipp_b, np.nan, dtype=float)
        rows, cols = ipp_b.shape
        for col in range(cols):
            for row in range(rows - 1):
                if (
                    np.isfinite(ipp_l[row, col])
                    and np.isfinite(ipp_l[row + 1, col])
                    and np.isfinite(ipp_b[row, col])
                    and np.isfinite(ipp_b[row + 1, col])
                    and ipp_l[row, col] != 0
                    and ipp_l[row + 1, col] != 0
                    and ipp_b[row, col] != 0
                    and ipp_b[row + 1, col] != 0
                ):
                    lon1 = ipp_l[row + 1, col]
                    lat1 = ipp_b[row + 1, col]
                    lon2 = ipp_l[row, col]
                    lat2 = ipp_b[row, col]
                    dlat = lat1 - lat2
                    dlon = lon1 - lon2
                    a = (np.sin(dlat / 2.0) ** 2) + np.cos(lat1) * np.cos(lat2) * (np.sin(dlon / 2.0) ** 2)
                    c = 2.0 * np.arcsin(np.sqrt(a))
                    dif[row, col] = ipp_sphere_r * c

        # cROT = |dSTEC / dif| * 2 per Get_cROT.m / Eq.(11)
        with np.errstate(invalid="ignore", divide="ignore"):
            crot = np.abs(dstec / dif) * 2.0
        return crot, ipp_b, ipp_l

    # Fallback without IPP: use simpler crot_compute
    crot = crot_compute(l4_clean, dt_minutes=config.sampling_interval_s / 60.0)
    return crot, None, None


def _compute_sigma_phi_f(
    phase_l1: np.ndarray,
    phase_l2: np.ndarray,
    f1: float,
    f2: float,
    config: ScintillationConfig,
    elevation_rad: np.ndarray | None = None,
) -> np.ndarray | None:
    """sigma_phi per MATLAB M_ISSION pipeline.

    Uses the Geometry-Free (GF) combination L4 = lambda1*L1 - lambda2*L2
    to cancel geometric range, satellite/receiver clock, and troposphere
    (all non-dispersive). This is REQUIRED because the Python PPP correction
    lacks receiver clock estimation (unlike MATLAB's gLAB full PPP filter).

    Pipeline matching MATLAB butterworthband.m + get_sigmaphi.m:
      1. GF combination L4 (cancels geometry/clocks/tropo — non-dispersive)
      2. Short arc removal (min_arc=10)
      3. 6th-order Butterworth bandpass [0.001, 0.015] Hz
         with internal 3rd-order polynomial detrend per butterworthband.m
         (this single detrend handles ambiguity constant + iono trend)
      4. Trailing 10-epoch population std per get_sigmaphi.m
      5. Convert L4 metres -> L1 radians
      6. Cap at 10 rad (physically impossible above this; PLL loses lock)

    Returns:
        (T, n_sat) sigma_phi in L1 RADIANS, or None if computation fails.
    """
    from isd.algorithms.preprocess import short_arc_removal

    wavelength1 = LIGHT_SPEED / f1
    wavelength2 = LIGHT_SPEED / f2

    if phase_l1.ndim == 1:
        phase_l1 = phase_l1.reshape(-1, 1)
    if phase_l2.ndim == 1:
        phase_l2 = phase_l2.reshape(-1, 1)

    # 1. GF combination: L4 = lambda1*L1 - lambda2*L2 (metres)
    l4 = wavelength1 * phase_l1.astype(float) - wavelength2 * phase_l2.astype(float)
    l4[l4 == 0] = np.nan

    if np.all(np.isnan(l4)):
        logger.warning("SIGMA_PHI_F: all NaN in GF combination")
        return None

    # 2. Short arc removal (min_arc=10 per PPPH preprocessing)
    n_epochs, n_sats = l4.shape
    cleaned = np.full_like(l4, np.nan, dtype=float)
    for col in range(n_sats):
        cleaned[:, col] = short_arc_removal(l4[:, col], min_arc=10)

    if np.all(np.isnan(cleaned)):
        logger.warning("SIGMA_PHI_F: all NaN after short arc removal")
        return None

    # 3. 6th-order Butterworth bandpass per butterworthband.m
    #    The internal 3rd-order polynomial detrend handles ambiguity + iono trend.
    #    No external detrend needed — double-detrending causes edge artifacts.
    fs = 1.0 / 30.0
    filtered = butterworth_filter(
        cleaned,
        order=6,
        lowcut=0.001,
        highcut=0.015,
        fs=fs,
        filter_type="band",
    )

    if filtered is None or filtered.size == 0 or np.all(np.isnan(filtered)):
        logger.warning("SIGMA_PHI_F: all NaN after filtering")
        return None

    # 4. Sliding window sigma_phi per get_sigmaphi.m
    sigma_l4 = sigma_phi_from_filtered(filtered, window=10)

    # 5. Convert L4 metres -> L1 radians
    #    I1 = L4_variation * f2^2 / (f1^2 - f2^2)
    #    sigma_phi_L1(rad) = sigma_L4(m) * f2^2/(f1^2 - f2^2) * 2*pi / lambda1
    f1_sq = f1 * f1
    f2_sq = f2 * f2
    conversion = (f2_sq / (f1_sq - f2_sq)) * (2.0 * np.pi / wavelength1)
    sigma_rad = sigma_l4 * conversion

    # 6. Cap at 10 rad — physically impossible for GPS L1 PLL to track above this
    sigma_rad = np.where(sigma_rad > 10.0, np.nan, sigma_rad)

    logger.info(
        "SIGMA_PHI_F: shape=%s, finite=%d, "
        "median_L4=%.4f m, median_L1=%.4f rad (conv=%.2f)",
        sigma_rad.shape,
        np.isfinite(sigma_rad).sum(),
        np.nanmedian(sigma_l4) if np.any(np.isfinite(sigma_l4)) else 0.0,
        np.nanmedian(sigma_rad) if np.any(np.isfinite(sigma_rad)) else 0.0,
        conversion,
    )

    return sigma_rad
