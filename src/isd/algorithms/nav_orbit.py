"""Broadcast ephemeris (RINEX NAV) parsing and satellite position computation.

Reads RINEX 2.11 and 3.0x GPS/BDS/GAL/GLO/QZSS NAV files and computes
satellite ECEF positions. GPS/GAL/BDS/QZSS use Keplerian orbital elements.
GLONASS uses ECEF state vectors with RK4 numerical integration.
Used as degraded fallback when SP3 precise orbits are unavailable.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

# RINEX 3 satellite ID pattern: system letter + 1-2 digit number, e.g. "G05", "C12"
_RINEX3_SAT_RE = re.compile(r'^([GRECJS])(\d{1,2})$')

# WGS-84 constants
_GM = 3.986005e14        # gravitational constant (m^3/s^2)
_OMEGA_E = 7.2921151467e-5  # Earth rotation rate (rad/s)
_F_REL = -4.442807633e-10  # relativistic correction coefficient (-2*sqrt(GM)/c^2)

# PZ-90 constants (GLONASS gravity model, practically same as WGS-84)
_GM_PZ90 = 3.9860044e14
_AE_PZ90 = 6378136.0     # semi-major axis (m)
_J2_PZ90 = 1.08262575e-3  # second zonal harmonic

# System letter to PRN offset for disambiguation in mixed NAV files
_SYSTEM_OFFSET = {
    'G': 0,      # GPS:    1-63
    'R': 100,    # GLO:  101-163
    'E': 200,    # GAL:  201-263
    'C': 300,    # BDS:  301-363
    'J': 400,    # QZSS: 401-463
    'S': 500,    # SBAS: 501-563
    'I': 600,    # IRNSS: 601-663
}


def _prn_with_system(system_letter: str, prn: int) -> int:
    """Encode system letter into PRN key to avoid cross-system collisions."""
    offset = _SYSTEM_OFFSET.get(system_letter.upper(), 0)
    return offset + prn


def _sat_id_to_prn(sat_id: str) -> int | None:
    """Convert RINEX satellite ID (e.g. 'G15') to system-encoded PRN key."""
    if len(sat_id) < 2:
        return None
    system_letter = sat_id[0].upper()
    try:
        prn = int(sat_id[1:])
    except ValueError:
        return None
    return _prn_with_system(system_letter, prn)


@dataclass
class BroadcastEphemeris:
    satellite_prn: int            # System-encoded PRN key (use _prn_with_system)
    system_letter: str            # GNSS system: G, R, E, C, J, S, I
    raw_prn: int                  # Original PRN number within system (1-63)
    toc: datetime                 # time of clock
    af0: float                    # clock bias (s)
    af1: float                    # clock drift (s/s)
    af2: float                    # clock drift rate (s/s^2)
    toe: float                    # time of ephemeris (s of GPS week)
    gps_week: int | None          # GPS week number (None if not extracted)
    sqrt_a: float                 # square root of semi-major axis (m^0.5)
    ecc: float                    # eccentricity
    m0: float                     # mean anomaly at toe (rad)
    delta_n: float                # mean motion correction (rad/s)
    omega: float                  # argument of perigee (rad)
    cus: float                    # sin correction to argument of latitude (rad)
    cuc: float                    # cos correction to argument of latitude (rad)
    cis: float                    # sin correction to inclination (rad)
    cic: float                    # cos correction to inclination (rad)
    crs: float                    # sin correction to radius (m)
    crc: float                    # cos correction to radius (m)
    i0: float                     # inclination at toe (rad)
    i_dot: float                  # rate of inclination (rad/s)
    omega0: float                 # longitude of ascending node at toe (rad)
    omega_dot: float              # rate of right ascension (rad/s)


@dataclass
class GlonassEphemeris:
    satellite_prn: int            # System-encoded PRN key
    system_letter: str            # 'R'
    raw_prn: int                  # Original PRN number (1-24)
    toc: datetime                 # reference epoch
    tb: float                     # time index within current day (s)
    freq_num: int                 # frequency channel number
    x: float                      # ECEF X at tb (m)
    y: float                      # ECEF Y at tb (m)
    z: float                      # ECEF Z at tb (m)
    vx: float                     # ECEF velocity X (m/s)
    vy: float                     # ECEF velocity Y (m/s)
    vz: float                     # ECEF velocity Z (m/s)
    ax: float                     # ECEF acceleration X (m/s^2)
    ay: float                     # ECEF acceleration Y (m/s^2)
    az: float                     # ECEF acceleration Z (m/s^2)
    tau_n: float                  # satellite clock bias (s)
    gamma_n: float                # satellite clock relative frequency bias


@dataclass
class NavData:
    ephemerides: dict[int, list[BroadcastEphemeris]]  # PRN -> sorted list
    glo_ephemerides: dict[int, list[GlonassEphemeris]]  # PRN -> sorted list

    def __init__(self, ephemerides=None, glo_ephemerides=None):
        self.ephemerides = ephemerides or {}
        self.glo_ephemerides = glo_ephemerides or {}

    def get_nearest(self, prn: int, target: datetime) -> BroadcastEphemeris | None:
        entries = self.ephemerides.get(prn)
        if not entries:
            return None
        best = None
        best_dt = float('inf')
        for eph in entries:
            dt = abs((target - eph.toc).total_seconds())
            if dt < best_dt:
                best_dt = dt
                best = eph
        # Broadcast ephemeris valid for ~2 hours; reject if >4h off
        if best is not None and best_dt > 4 * 3600:
            return None
        return best

    def get_nearest_glo(self, prn: int, target: datetime) -> GlonassEphemeris | None:
        entries = self.glo_ephemerides.get(prn)
        if not entries:
            return None
        best = None
        best_dt = float('inf')
        for eph in entries:
            dt = abs((target - eph.toc).total_seconds())
            if dt < best_dt:
                best_dt = dt
                best = eph
        if best is not None and best_dt > 4 * 3600:
            return None
        return best


def parse_rinex_nav(file_path: str | Path) -> NavData:
    """Parse RINEX 2.11 or 3.0x GPS/BDS/GAL/GLO/QZSS NAV broadcast ephemeris file."""
    path = Path(file_path)
    lines = path.read_text(encoding='utf-8', errors='ignore').splitlines()

    ephemerides: dict[int, list[BroadcastEphemeris]] = {}
    glo_ephemerides: dict[int, list[GlonassEphemeris]] = {}
    idx = 0
    n_lines = len(lines)
    rinex_version = 2
    header_system = 'G'  # default GPS

    # Parse header to determine RINEX version and system
    while idx < n_lines:
        line = lines[idx]
        if 'END OF HEADER' in line:
            idx += 1
            break
        if 'RINEX VERSION / TYPE' in line:
            try:
                rinex_version = int(float(line[:20].strip()))
            except (ValueError, IndexError):
                pass
            # RINEX 2 NAV header line: "     2.11           N: GPS NAV DATA     G:GPS"
            # or "     2.11           C:BDS NAV DATA      C:BDS"
            # The system letter is in the "SYS:SYS" field before the label
            # In RINEX 2, the file type is at col 40: "G:GPS NAV DATA" or "C:BDS NAV DATA"
            # In RINEX 3, the system is on each data line (G05, C12, etc.)
            if rinex_version < 3:
                # Look for system indicator in header: "C:BDS", "E:Galileo", "R:GLONASS", etc.
                lower_line = line.lower()
                for sys_indicator, sys_letter in [
                    ('c:bds', 'C'), ('c:beidou', 'C'),
                    ('e:galileo', 'E'), ('e:gal', 'E'),
                    ('r:glo', 'R'), ('r:glonass', 'R'),
                    ('j:qzss', 'J'), ('j:qzs', 'J'),
                    ('s:sbas', 'S'), ('i:irnss', 'I'),
                    ('g:gps', 'G'),
                ]:
                    if sys_indicator in lower_line:
                        header_system = sys_letter
                        break
        idx += 1

    # Parse ephemeris blocks
    while idx < n_lines:
        # Detect system letter from first column of current line
        first_char = lines[idx].lstrip()[:1] if idx < n_lines else ''
        is_glo = first_char == 'R'
        is_sbas = first_char == 'S'
        # RINEX 2: system comes from header, not from data line prefix.
        # GLONASS RINEX 2 blocks start with PRN number, not 'R'.
        if rinex_version < 3 and header_system == 'R':
            is_glo = True
        if rinex_version < 3 and header_system == 'S':
            is_sbas = True
        if is_glo:
            # GLONASS: 4-line ephemeris with ECEF state vector
            if idx + 3 < n_lines:
                try:
                    glo = _parse_glo_block(lines[idx:idx + 4], rinex_version)
                    if glo is not None:
                        glo_ephemerides.setdefault(glo.satellite_prn, []).append(glo)
                except (ValueError, IndexError):
                    pass
            idx += 4
            continue
        if first_char == 'S':
            # SBAS: 4-line ephemeris (not supported, skip)
            idx += 4
            continue
        # GPS/GAL/BDS/QZSS: 8-line Keplerian blocks
        if idx + 7 < n_lines:
            try:
                eph = _parse_block(lines[idx:idx + 8], rinex_version, header_system)
                if eph is not None:
                    ephemerides.setdefault(eph.satellite_prn, []).append(eph)
            except (ValueError, IndexError):
                pass
        idx += 8

    # Sort each PRN's list by toc
    for prn in ephemerides:
        ephemerides[prn].sort(key=lambda e: e.toc)
    for prn in glo_ephemerides:
        glo_ephemerides[prn].sort(key=lambda e: e.toc)

    logger.info("Parsed %d PRNs + %d GLO PRNs from NAV file %s (v%d)",
                len(ephemerides), len(glo_ephemerides), path.name, rinex_version)
    return NavData(ephemerides=ephemerides, glo_ephemerides=glo_ephemerides)


def _parse_block(lines: list[str], rinex_version: int = 2, header_system: str = 'G') -> BroadcastEphemeris | None:
    """Parse one 8-line GPS/BDS/GAL/QZSS broadcast ephemeris block."""
    # Line 1: SV  year month day hour min sec  af0  af1  af2
    parts = lines[0].split()
    if len(parts) < 2:
        return None

    # Extract PRN number and system letter
    first_token = parts[0]
    system_letter = header_system  # default from header (RINEX 2)
    if rinex_version >= 3:
        # RINEX 3: "G05", "C12", "E01", "R07", "J01"
        m = _RINEX3_SAT_RE.match(first_token)
        if m:
            system_letter = m.group(1).upper()
            raw_prn = int(m.group(2))
        else:
            # Fallback: try plain integer
            try:
                raw_prn = int(first_token)
            except ValueError:
                return None
    else:
        # RINEX 2: plain integer PRN; system from header
        raw_prn = int(first_token)

    prn = _prn_with_system(system_letter, raw_prn)

    # Parse epoch fields. RINEX 2 files from some receivers (e.g. SouthGnss) use
    # non-standard column spacing with 2-digit years, so fixed-column parsing is
    # unreliable. Use split() tokens for epoch and fall back to columns.
    if rinex_version >= 3:
        year_raw = int(lines[0][3:8])
        month = int(lines[0][8:11])
        day = int(lines[0][11:14])
        hour = int(lines[0][14:17])
        minute = int(lines[0][17:20])
        sec = float(lines[0][20:23])
        col0 = 23
    elif len(parts) >= 7:
        # Token-based epoch parse (robust for 2-digit year / non-standard spacing)
        year_raw = int(parts[1])
        month = int(parts[2])
        day = int(parts[3])
        hour = int(parts[4])
        minute = int(parts[5])
        # parts[6] may contain sec crammed with clock fields: '0.0-2.332E-04...'
        sec_token = parts[6]
        m = re.match(r'^(-?\d+\.?\d*)', sec_token)
        sec = float(m.group(1)) if m else 0.0
        col0 = 22
    else:
        year_raw = int(lines[0][2:6])
        month = int(lines[0][6:8])
        day = int(lines[0][8:10])
        hour = int(lines[0][10:12])
        minute = int(lines[0][12:14])
        sec = float(lines[0][14:17])
        col0 = 22
    year = year_raw + 2000 if year_raw < 100 else year_raw
    toc = datetime(year, month, day, hour, minute, int(sec))

    # RINEX 3 SV field is 3 chars (e.g. "G05") vs RINEX 2's 2-char PRN,
    # so the epoch and clock fields shift by 1 column on line 0.
    col0 = 23 if rinex_version >= 3 else 22
    af0 = float(lines[0][col0:col0 + 19])
    af1 = float(lines[0][col0 + 19:col0 + 38])
    af2 = float(lines[0][col0 + 38:col0 + 57])

    # Subsequent lines: RINEX 3 fields start at col 4, RINEX 2 at col 3
    c = 4 if rinex_version >= 3 else 3

    # Line 2: IODE  Crs  Delta_n  M0
    # Skip IODE (first field)
    crs = float(lines[1][c + 19:c + 38])
    delta_n = float(lines[1][c + 38:c + 57])
    m0 = float(lines[1][c + 57:c + 76])

    # Line 3: Cuc  e (eccentricity)  Cus  sqrt(A)
    cuc = float(lines[2][c:c + 19])
    ecc = float(lines[2][c + 19:c + 38])
    cus = float(lines[2][c + 38:c + 57])
    sqrt_a = float(lines[2][c + 57:c + 76])

    # Line 4: Toe  Cic  omega0 (OMEGA0)  Cis
    toe = float(lines[3][c:c + 19])
    cic = float(lines[3][c + 19:c + 38])
    omega0 = float(lines[3][c + 38:c + 57])
    cis = float(lines[3][c + 57:c + 76])

    # Line 5: i0  Crc  omega (argument of perigee)  Omega_dot
    i0 = float(lines[4][c:c + 19])
    crc = float(lines[4][c + 19:c + 38])
    omega = float(lines[4][c + 38:c + 57])
    omega_dot = float(lines[4][c + 57:c + 76])

    # Line 6: IDOT  L2 code  GPS week  L2 P data flag
    # Use same column offset as other lines
    i_dot = float(lines[5][c:c + 19])
    gps_week = None
    try:
        gps_week = int(float(lines[5][c + 38:c + 57]))
    except (ValueError, IndexError):
        pass

    return BroadcastEphemeris(
        satellite_prn=prn,
        system_letter=system_letter,
        raw_prn=raw_prn,
        toc=toc,
        af0=af0, af1=af1, af2=af2,
        toe=toe,
        gps_week=gps_week,
        sqrt_a=sqrt_a,
        ecc=ecc,
        m0=m0,
        delta_n=delta_n,
        omega=omega,
        cus=cus, cuc=cuc,
        cis=cis, cic=cic,
        crs=crs, crc=crc,
        i0=i0,
        i_dot=i_dot,
        omega0=omega0,
        omega_dot=omega_dot,
    )


def _parse_glo_block(lines: list[str], rinex_version: int = 2) -> GlonassEphemeris | None:
    """Parse one 4-line GLONASS ephemeris block.

    Format:
      Line 1: SV year mon day hr min sec -tauN gammaN tk
      Line 2: X  X_dot  X_accel  Bn
      Line 3: Y  Y_dot  Y_accel  freq_num
      Line 4: Z  Z_dot  Z_accel  age
    """
    parts = lines[0].split()
    if len(parts) < 2:
        return None

    first_token = parts[0]
    if rinex_version >= 3:
        m = _RINEX3_SAT_RE.match(first_token)
        if m:
            system_letter = m.group(1).upper()
            raw_prn = int(m.group(2))
        else:
            try:
                raw_prn = int(first_token)
                system_letter = 'R'
            except ValueError:
                return None
    else:
        raw_prn = int(first_token)
        system_letter = 'R'

    prn = _prn_with_system(system_letter, raw_prn)

    # Parse epoch from line 1
    c = 4 if rinex_version >= 3 else 3
    col0 = 23 if rinex_version >= 3 else 22

    if rinex_version >= 3:
        year_raw = int(lines[0][3:8])
        month = int(lines[0][8:11])
        day = int(lines[0][11:14])
        hour = int(lines[0][14:17])
        minute = int(lines[0][17:20])
        sec = float(lines[0][20:23])
    elif len(parts) >= 7:
        year_raw = int(parts[1])
        month = int(parts[2])
        day = int(parts[3])
        hour = int(parts[4])
        minute = int(parts[5])
        sec_token = parts[6]
        m2 = re.match(r'^(-?\d+\.?\d*)', sec_token)
        sec = float(m2.group(1)) if m2 else 0.0
    else:
        year_raw = int(lines[0][2:6])
        month = int(lines[0][6:8])
        day = int(lines[0][8:10])
        hour = int(lines[0][10:12])
        minute = int(lines[0][12:14])
        sec = float(lines[0][14:17])

    year = year_raw + 2000 if year_raw < 100 else year_raw
    toc = datetime(year, month, day, hour, minute, int(sec))

    # Clock fields: -tauN, gammaN, tk (on line 1 after epoch)
    tau_n = float(lines[0][col0:col0 + 19])
    gamma_n = float(lines[0][col0 + 19:col0 + 38])
    tb = float(lines[0][col0 + 38:col0 + 57])

    # Line 2: X, Vx, Ax, Bn  (RINEX stores in km, km/s, km/s^2)
    x = float(lines[1][c:c + 19]) * 1000.0
    vx = float(lines[1][c + 19:c + 38]) * 1000.0
    ax = float(lines[1][c + 38:c + 57]) * 1000.0

    # Line 3: Y, Vy, Ay, freq_num  (km, km/s, km/s^2)
    y = float(lines[2][c:c + 19]) * 1000.0
    vy = float(lines[2][c + 19:c + 38]) * 1000.0
    ay = float(lines[2][c + 38:c + 57]) * 1000.0
    freq_num = int(float(lines[2][c + 57:c + 76]))

    # Line 4: Z, Vz, Az, age  (km, km/s, km/s^2)
    z = float(lines[3][c:c + 19]) * 1000.0
    vz = float(lines[3][c + 19:c + 38]) * 1000.0
    az_val = float(lines[3][c + 38:c + 57]) * 1000.0

    return GlonassEphemeris(
        satellite_prn=prn,
        system_letter=system_letter,
        raw_prn=raw_prn,
        toc=toc,
        tb=tb,
        freq_num=freq_num,
        x=x, y=y, z=z,
        vx=vx, vy=vy, vz=vz,
        ax=ax, ay=ay, az=az_val,
        tau_n=tau_n,
        gamma_n=gamma_n,
    )


def _glo_acceleration(x: float, y: float, z: float,
                       vx: float, vy: float, vz: float) -> tuple[float, float, float]:
    """Compute ECEF acceleration for GLONASS using PZ-90 gravity model."""
    r2 = x * x + y * y + z * z
    r = np.sqrt(r2)
    if r < 1e3:
        return 0.0, 0.0, 0.0

    r3 = r * r2
    ae2 = _AE_PZ90 * _AE_PZ90
    z2 = z * z

    # Central term
    gmr3 = -_GM_PZ90 / r3
    ax = gmr3 * x
    ay = gmr3 * y
    az = gmr3 * z

    # J2 correction
    j2_factor = -1.5 * _J2_PZ90 * _GM_PZ90 * ae2 / (r2 * r3)
    j2_z = 5.0 * z2 / r2
    ax += j2_factor * x * (1.0 - j2_z)
    ay += j2_factor * y * (1.0 - j2_z)
    az += j2_factor * z * (3.0 - j2_z)

    # Earth rotation (Coriolis + centrifugal in ECEF)
    we = _OMEGA_E
    ax += we * we * x + 2.0 * we * vy
    ay += we * we * y - 2.0 * we * vx
    # az has no rotation contribution (z-axis)

    return ax, ay, az


def compute_glonass_position(
    eph: GlonassEphemeris,
    tx_time: datetime,
) -> np.ndarray | None:
    """Compute GLONASS ECEF position by RK4 integration from reference epoch.

    Integrates the state vector (position + velocity) using PZ-90 gravity
    including J2 and Earth rotation corrections.
    """
    dt = (tx_time - eph.toc).total_seconds()
    if abs(dt) > 4 * 3600:
        return None

    # Initial state from broadcast
    x, y, z = eph.x, eph.y, eph.z
    vx, vy, vz = eph.vx, eph.vy, eph.vz

    # Use fixed step RK4; step size 60s is accurate enough for elevation/azimuth
    step = 60.0
    n_steps = int(abs(dt) / step)
    remainder = dt - n_steps * step * (1.0 if dt >= 0 else -1.0)

    sign = 1.0 if dt >= 0 else -1.0
    h = sign * step

    for _ in range(n_steps):
        x, y, z, vx, vy, vz = _rk4_step(x, y, z, vx, vy, vz, h)

    if abs(remainder) > 1e-6:
        x, y, z, vx, vy, vz = _rk4_step(x, y, z, vx, vy, vz, sign * remainder)

    return np.array([x, y, z])


def _rk4_step(x: float, y: float, z: float,
              vx: float, vy: float, vz: float,
              h: float) -> tuple[float, float, float, float, float, float]:
    """One RK4 integration step for GLONASS orbit in ECEF frame."""
    # k1
    ax1, ay1, az1 = _glo_acceleration(x, y, z, vx, vy, vz)
    k1x, k1y, k1z = vx, vy, vz
    k1vx, k1vy, k1vz = ax1, ay1, az1

    # k2
    hx2 = x + 0.5 * h * k1x
    hy2 = y + 0.5 * h * k1y
    hz2 = z + 0.5 * h * k1z
    hvx2 = vx + 0.5 * h * k1vx
    hvy2 = vy + 0.5 * h * k1vy
    hvz2 = vz + 0.5 * h * k1vz
    ax2, ay2, az2 = _glo_acceleration(hx2, hy2, hz2, hvx2, hvy2, hvz2)
    k2x, k2y, k2z = hvx2, hvy2, hvz2
    k2vx, k2vy, k2vz = ax2, ay2, az2

    # k3
    hx3 = x + 0.5 * h * k2x
    hy3 = y + 0.5 * h * k2y
    hz3 = z + 0.5 * h * k2z
    hvx3 = vx + 0.5 * h * k2vx
    hvy3 = vy + 0.5 * h * k2vy
    hvz3 = vz + 0.5 * h * k2vz
    ax3, ay3, az3 = _glo_acceleration(hx3, hy3, hz3, hvx3, hvy3, hvz3)
    k3x, k3y, k3z = hvx3, hvy3, hvz3
    k3vx, k3vy, k3vz = ax3, ay3, az3

    # k4
    hx4 = x + h * k3x
    hy4 = y + h * k3y
    hz4 = z + h * k3z
    hvx4 = vx + h * k3vx
    hvy4 = vy + h * k3vy
    hvz4 = vz + h * k3vz
    ax4, ay4, az4 = _glo_acceleration(hx4, hy4, hz4, hvx4, hvy4, hvz4)
    k4x, k4y, k4z = hvx4, hvy4, hvz4
    k4vx, k4vy, k4vz = ax4, ay4, az4

    # Combine
    x += h / 6.0 * (k1x + 2 * k2x + 2 * k3x + k4x)
    y += h / 6.0 * (k1y + 2 * k2y + 2 * k3y + k4y)
    z += h / 6.0 * (k1z + 2 * k2z + 2 * k3z + k4z)
    vx += h / 6.0 * (k1vx + 2 * k2vx + 2 * k3vx + k4vx)
    vy += h / 6.0 * (k1vy + 2 * k2vy + 2 * k3vy + k4vy)
    vz += h / 6.0 * (k1vz + 2 * k2vz + 2 * k3vz + k4vz)

    return x, y, z, vx, vy, vz


def compute_satellite_position(
    eph: BroadcastEphemeris,
    tx_time: datetime,
) -> np.ndarray | None:
    """Compute ECEF satellite position from broadcast ephemeris at given time.

    Standard GPS broadcast ephemeris algorithm (IS-GPS-200).
    Returns (x, y, z) in metres or None if computation fails.
    """
    a = eph.sqrt_a ** 2
    if eph.sqrt_a < 1000.0 or eph.sqrt_a > 10000.0:
        # Reject physically impossible sqrt_a (valid range covers MEO ~5280 to GEO ~6493)
        return None

    n0 = np.sqrt(_GM / a ** 3)
    tk = _time_since_toe(tx_time, eph)

    if abs(tk) > 7200:
        return None

    n = n0 + eph.delta_n
    mk = eph.m0 + n * tk

    # Solve Kepler's equation: Ek = Mk + e*sin(Ek)  (Newton-Raphson)
    ek = mk
    for _ in range(20):
        d_ek = (mk - ek + eph.ecc * np.sin(ek)) / (1 - eph.ecc * np.cos(ek))
        ek += d_ek
        if abs(d_ek) < 1e-15:
            break

    sin_ek = np.sin(ek)
    cos_ek = np.cos(ek)

    # True anomaly
    sin_vk = np.sqrt(1 - eph.ecc ** 2) * sin_ek / (1 - eph.ecc * cos_ek)
    cos_vk = (cos_ek - eph.ecc) / (1 - eph.ecc * cos_ek)
    vk = np.arctan2(sin_vk, cos_vk)

    # Argument of latitude
    phi_k = vk + eph.omega

    # Second harmonic corrections
    sin2phi = np.sin(2 * phi_k)
    cos2phi = np.cos(2 * phi_k)

    delta_uk = eph.cus * sin2phi + eph.cuc * cos2phi
    delta_rk = eph.crs * sin2phi + eph.crc * cos2phi
    delta_ik = eph.cis * sin2phi + eph.cic * cos2phi

    uk = phi_k + delta_uk
    rk = a * (1 - eph.ecc * cos_ek) + delta_rk
    ik = eph.i0 + delta_ik + eph.i_dot * tk

    # Positions in orbital plane
    xk_orb = rk * np.cos(uk)
    yk_orb = rk * np.sin(uk)

    # Corrected longitude of ascending node
    omega_k = eph.omega0 + (eph.omega_dot - _OMEGA_E) * tk - _OMEGA_E * eph.toe

    cos_ok = np.cos(omega_k)
    sin_ok = np.sin(omega_k)
    cos_ik = np.cos(ik)
    sin_ik = np.sin(ik)

    x = xk_orb * cos_ok - yk_orb * cos_ik * sin_ok
    y = xk_orb * sin_ok + yk_orb * cos_ik * cos_ok
    z = yk_orb * sin_ik

    return np.array([x, y, z])


def _time_since_toe(tx_time: datetime, eph: BroadcastEphemeris) -> float:
    """Compute time since time of ephemeris (toe) in seconds."""
    # Reconstruct toe as a datetime using week number + toe seconds
    if eph.gps_week is not None:
        # BDS uses BDT epoch (2006-01-01), others use GPS epoch (1980-01-06)
        if eph.system_letter == 'C':
            epoch = datetime(2006, 1, 1)
        else:
            epoch = datetime(1980, 1, 6)
        toe_dt = epoch + timedelta(weeks=eph.gps_week, seconds=eph.toe)
        dt = (tx_time - toe_dt).total_seconds()
    else:
        # Fallback: approximate using toc
        dt = (tx_time - eph.toc).total_seconds()
    # Handle week crossover
    if dt > 302400:
        dt -= 604800
    elif dt < -302400:
        dt += 604800
    return dt


def compute_nav_positions_at_epochs(
    nav_data: NavData,
    target_epochs: list[tuple[int, int, int, int, int, float]],
    satellite_ids: list[str],
) -> dict[str, np.ndarray]:
    """Compute satellite ECEF positions from NAV at target epochs.

    Args:
        nav_data: Parsed broadcast ephemeris data.
        target_epochs: List of (year, month, day, hour, min, sec) tuples.
        satellite_ids: RINEX satellite IDs like 'G01', 'G15', 'R07', etc.

    Returns:
        Dict mapping satellite ID -> np.ndarray of shape (N, 3) in metres.
    """
    n_epochs = len(target_epochs)
    result: dict[str, np.ndarray] = {}

    for sat_id in satellite_ids:
        prn = _sat_id_to_prn(sat_id)
        if prn is None:
            continue

        positions = np.full((n_epochs, 3), np.nan, dtype=float)

        # Determine if GLONASS
        system_letter = sat_id[0].upper() if sat_id else 'G'
        is_glo = system_letter == 'R'

        if is_glo:
            entries = nav_data.glo_ephemerides.get(prn)
            if not entries:
                continue
            for i, (yr, mo, dy, hh, mm, ss) in enumerate(target_epochs):
                try:
                    epoch_dt = datetime(yr, mo, dy, hh, mm, int(ss))
                except ValueError:
                    continue
                eph = nav_data.get_nearest_glo(prn, epoch_dt)
                if eph is None:
                    continue
                pos = compute_glonass_position(eph, epoch_dt)
                if pos is not None:
                    positions[i] = pos
        else:
            entries = nav_data.ephemerides.get(prn)
            if not entries:
                continue
            for i, (yr, mo, dy, hh, mm, ss) in enumerate(target_epochs):
                try:
                    epoch_dt = datetime(yr, mo, dy, hh, mm, int(ss))
                except ValueError:
                    continue
                eph = nav_data.get_nearest(prn, epoch_dt)
                if eph is None:
                    continue
                pos = compute_satellite_position(eph, epoch_dt)
                if pos is not None:
                    positions[i] = pos

        result[sat_id] = positions

    return result


def compute_elevation_azimuth_from_nav(
    nav_data: NavData,
    obs_data,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Compute elevation/azimuth from broadcast ephemeris (NAV fallback).

    Same interface as _compute_elevation_from_sp3 for drop-in replacement.
    Returns (elevation_rad, azimuth_rad) or None.
    """
    from isd.algorithms.sp3_orbit import compute_elevation_azimuth

    if obs_data.approx_xyz is None or not obs_data.epoch_times:
        return None

    # Compute NAV-based ECEF positions (in metres, not km)
    sat_positions_m = compute_nav_positions_at_epochs(
        nav_data,
        obs_data.epoch_times,
        obs_data.satellite_ids,
    )
    if not sat_positions_m:
        return None

    # Convert to km for compatibility with compute_elevation_azimuth
    sat_positions_km = {
        sid: pos / 1000.0 for sid, pos in sat_positions_m.items()
    }

    elev, az = compute_elevation_azimuth(
        obs_data.approx_xyz,
        sat_positions_km,
        satellite_order=obs_data.satellite_ids,
    )
    return elev, az
