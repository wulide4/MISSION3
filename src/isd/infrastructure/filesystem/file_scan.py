from __future__ import annotations

import math
import re
from datetime import date, timedelta
from pathlib import Path

from isd.application.ids import make_id
from isd.domain.enums import (
    CoordinateSource,
    FileKind,
    GnssSystem,
    PppStatus,
    ValidationLevel,
    ValidationStatus,
)
from isd.domain.models import DateRange, ProjectFile, Station, ValidationIssue
from isd.infrastructure.filesystem.rinex_parser import RinexParser
from isd.infrastructure.filesystem.rinex_io import RinexReadError


def _ecef_to_lla(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert ECEF (X, Y, Z) in meters to geodetic (lat, lon, alt) in degrees/meters.

    Uses WGS-84 ellipsoid parameters.
    """
    a = 6378137.0  # WGS-84 semi-major axis
    f = 1.0 / 298.257223563  # WGS-84 flattening
    b = a * (1 - f)
    e2 = 1 - (b / a) ** 2

    lon = math.atan2(y, x)
    p = math.sqrt(x * x + y * y)
    # Iterative Bowring method
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(10):
        sin_lat = math.sin(lat)
        nu = a / math.sqrt(1 - e2 * sin_lat * sin_lat)
        lat = math.atan2(z + e2 * nu * sin_lat, p)
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    nu = a / math.sqrt(1 - e2 * sin_lat * sin_lat)
    alt = p / cos_lat - nu if abs(cos_lat) > 1e-10 else abs(z) - b

    return math.degrees(lat), math.degrees(lon), alt

_EXT_TO_KIND = {
    '.sp3': FileKind.SP3,
    '.clk': FileKind.CLK,
    '.atx': FileKind.ATX,
    '.nav': FileKind.NAV,
    '.csv': FileKind.SPACE_WEATHER,
    '.txt': FileKind.SPACE_WEATHER,
}

_COMPRESSION_SUFFIXES = {'.gz', '.z'}

# RINEX 2 short-extension mapping: .YYo → OBS, .YYn → NAV, .YYg → NAV (GLONASS), etc.
_RINEX2_SUFFIX_KIND = {
    'o': FileKind.OBS,
    'd': FileKind.OBS,  # Hatanaka-compressed OBS
    'n': FileKind.NAV,
    'g': FileKind.NAV,
    'l': FileKind.NAV,
    'h': FileKind.NAV,
    'q': FileKind.NAV,
    'p': FileKind.NAV,
    'c': FileKind.NAV,  # BDS broadcast ephemeris
}

# RINEX 3 .rnx file type codes (the two letters before .rnx)
_RINEX3_OBS_CODES = {'MO', 'GO', 'EO', 'CO', 'RO', 'SO', 'JO', 'IO'}
_RINEX3_NAV_CODES = {'MN', 'GN', 'EN', 'CN', 'RN', 'SN', 'JN', 'IN'}


def _detect_rinex3_rnx_kind(filename: str) -> FileKind | None:
    """Detect OBS vs NAV from RINEX3 long filename type code."""
    lower = filename.lower()
    m = re.search(r'_([mgecrsij][on])\.rnx(?:\.(?:gz|z))?$', lower)
    if not m:
        return None
    code = m.group(1).upper()
    if code in _RINEX3_OBS_CODES:
        return FileKind.OBS
    if code in _RINEX3_NAV_CODES:
        return FileKind.NAV
    return None


class FileScanner:
    def __init__(self) -> None:
        self.rinex_parser = RinexParser()

    def scan_project(
        self,
        project_id: str,
        root_paths: list[str],
    ) -> tuple[list[ProjectFile], list[Station], list[ValidationIssue]]:
        files: list[ProjectFile] = []
        stations_by_code: dict[str, Station] = {}
        issues: list[ValidationIssue] = []

        for root in [Path(path) for path in root_paths]:
            if not root.exists():
                issues.append(
                    ValidationIssue(
                        id=make_id('issue'),
                        level=ValidationLevel.WARNING,
                        code='SCAN_PATH_MISSING',
                        message=f'Path does not exist: {root}',
                        blocking=False,
                    )
                )
                continue

            candidates = [root] if root.is_file() else [path for path in root.rglob('*') if path.is_file()]
            for path in candidates:
                project_file = self._build_project_file(project_id, path)
                if not project_file:
                    continue

                files.append(project_file)
                if project_file.station_id:
                    self._upsert_station(project_id, project_file, stations_by_code)

        return files, list(stations_by_code.values()), issues

    def _upsert_station(
        self,
        project_id: str,
        project_file: ProjectFile,
        stations_by_code: dict[str, Station],
    ) -> None:
        assert project_file.station_id
        station_code = project_file.station_id
        metadata = project_file.metadata_json or {}
        approx_xyz = metadata.get('approxXYZ') if isinstance(metadata, dict) else None

        if station_code not in stations_by_code:
            latitude = None
            longitude = None
            height = None
            if isinstance(approx_xyz, (list, tuple)) and len(approx_xyz) >= 3:
                try:
                    ex, ey, ez = float(approx_xyz[0]), float(approx_xyz[1]), float(approx_xyz[2])
                    latitude, longitude, height = _ecef_to_lla(ex, ey, ez)
                except (TypeError, ValueError):
                    latitude = None
                    longitude = None
                    height = None

            stations_by_code[station_code] = Station(
                id=f"{project_id}:{station_code}",
                project_id=project_id,
                station_code=station_code,
                latitude=latitude,
                longitude=longitude,
                height=height,
                systems=project_file.systems or [],
                coordinate_source=CoordinateSource.RINEX_APPROX,
                receiver_model=str(metadata.get('receiverModel') or '') or None,
                receiver_manufacturer=str(metadata.get('receiverManufacturer') or '') or None,
                firmware_version=str(metadata.get('firmwareVersion') or '') or None,
                antenna_model=str(metadata.get('antennaModel') or '') or None,
                ppp_status=PppStatus.NOT_STARTED,
                time_coverage=(
                    DateRange(start=project_file.file_date, end=project_file.file_date)
                    if project_file.file_date
                    else None
                ),
            )
            return

        station = stations_by_code[station_code]
        current_systems = {sys.value for sys in station.systems}
        for sys in project_file.systems or []:
            if sys.value not in current_systems:
                station.systems.append(sys)
                current_systems.add(sys.value)

        if project_file.file_date:
            if station.time_coverage is None:
                station.time_coverage = DateRange(start=project_file.file_date, end=project_file.file_date)
            else:
                station.time_coverage.start = min(station.time_coverage.start, project_file.file_date)
                station.time_coverage.end = max(station.time_coverage.end, project_file.file_date)

        if not station.receiver_model:
            station.receiver_model = str(metadata.get('receiverModel') or '') or None
        if not station.receiver_manufacturer:
            station.receiver_manufacturer = str(metadata.get('receiverManufacturer') or '') or None
        if not station.firmware_version:
            station.firmware_version = str(metadata.get('firmwareVersion') or '') or None
        if not station.antenna_model:
            station.antenna_model = str(metadata.get('antennaModel') or '') or None

    def _build_project_file(self, project_id: str, path: Path) -> ProjectFile | None:
        lower_name = path.name.lower()
        detection_name = lower_name
        if path.suffix.lower() in _COMPRESSION_SUFFIXES:
            detection_name = Path(lower_name).with_suffix('').name
        suffix = Path(detection_name).suffix.lower()

        kind: FileKind | None = None
        m = re.search(r'\.(\d{2})([onglhqpcd])$', detection_name)
        if suffix in {'.rnx', '.obs', '.crx'} or (m and m.group(2) == 'o'):
            # For .rnx files, disambiguate OBS vs NAV using RINEX3 type code
            if suffix == '.rnx':
                rinex3_kind = _detect_rinex3_rnx_kind(path.name)
                if rinex3_kind is not None:
                    kind = rinex3_kind
                else:
                    kind = FileKind.OBS  # default .rnx to OBS
            elif suffix == '.crx':
                kind = FileKind.OBS
            else:
                kind = FileKind.OBS
        elif m and m.group(2) == 'd':
            kind = FileKind.OBS  # Hatanaka-compressed OBS
        elif m and m.group(2) in _RINEX2_SUFFIX_KIND:
            kind = _RINEX2_SUFFIX_KIND[m.group(2)]
        elif suffix in _EXT_TO_KIND:
            kind = _EXT_TO_KIND[suffix]
        elif 'space_weather' in lower_name:
            kind = FileKind.SPACE_WEATHER

        if not kind:
            return None

        station_id = None
        rinex_version = None
        sampling_interval = None
        systems = None
        metadata: dict[str, object] = {}
        issues: list[str] = []
        validation_status = ValidationStatus.VALID

        file_date = self._extract_date(path.name)
        file_hour = self._extract_hour(path.name) if kind == FileKind.OBS else None

        if kind == FileKind.OBS:
            try:
                header = self.rinex_parser.parse_header(path)
            except (OSError, RinexReadError) as exc:
                issues.append('OBS_HEADER_READ_FAILED')
                metadata = {'headerReadError': str(exc), 'hourIndex': file_hour}
                validation_status = ValidationStatus.INVALID
            else:
                station_id = header.station_code
                rinex_version = header.rinex_version
                sampling_interval = header.interval_sec
                systems, unsupported_systems = self._normalize_systems(header.systems)
                metadata = {
                    'receiverModel': header.receiver_model,
                    'receiverManufacturer': header.receiver_manufacturer,
                    'firmwareVersion': header.firmware_version,
                    'antennaModel': header.antenna_model,
                    'approxXYZ': header.approx_xyz,
                    'obsTypes': header.obs_types or {},
                    'unsupportedSystems': unsupported_systems,
                    'hourIndex': file_hour,
                }
                if not systems:
                    issues.append('OBS_SYSTEMS_MISSING')
                    validation_status = ValidationStatus.WARNING
                if unsupported_systems:
                    issues.append('OBS_UNSUPPORTED_SYSTEMS')
                    validation_status = ValidationStatus.WARNING

        return ProjectFile(
            id=make_id('file'),
            project_id=project_id,
            station_id=station_id,
            kind=kind,
            file_path=str(path.resolve()),
            file_name=path.name,
            rinex_version=rinex_version,
            sampling_interval_sec=sampling_interval,
            systems=systems,
            file_date=file_date,
            matched=False,
            validation_status=validation_status,
            issues=issues,
            metadata_json=metadata,
        )

    def _normalize_systems(
        self,
        systems: list[str] | None,
    ) -> tuple[list[GnssSystem] | None, list[str]]:
        if not systems:
            return None, []

        normalized: list[GnssSystem] = []
        unsupported: list[str] = []
        seen: set[str] = set()
        for raw in systems:
            value = str(raw).strip().upper()
            if not value:
                continue
            try:
                system = GnssSystem(value)
            except ValueError:
                if value not in seen:
                    unsupported.append(value)
                    seen.add(value)
                continue
            if system.value not in seen:
                normalized.append(system)
                seen.add(system.value)
        return (normalized or None), unsupported

    # Hour indicators a-x map to 0-23
    _HOUR_CHARS = {chr(c): c - ord('a') for c in range(ord('a'), ord('x') + 1)}

    def _extract_date(self, name: str) -> str | None:
        lower_name = name.lower()

        # GPS week format for SP3/CLK: sssswwwd.sp3, e.g. igr23614.sp3
        # wwwd = GPS week + day of week (0=Sun, 1=Mon, ..., 6=Sat)
        match = re.search(r'(\D)(\d{4})(\d)\.sp3$', lower_name)
        if match:
            gps_week = int(match.group(2))
            dow = int(match.group(3))
            return self._from_gps_week(gps_week, dow)

        match = re.search(r'(20\d{2})(\d{3})', lower_name)
        if match:
            year = int(match.group(1))
            doy = int(match.group(2))
            return self._from_year_doy(year, doy)

        # RINEX2 classic name: ssssdddf.yy{o|d|n|g|l|h|q|p|c}, e.g. yel20840.24o
        match = re.search(r'^[a-z0-9]{4}(\d{3})0\.(\d{2})[odnglhqpc](?:\.(?:gz|z))?$', lower_name)
        if match:
            doy = int(match.group(1))
            yy = int(match.group(2))
            year = 2000 + yy
            return self._from_year_doy(year, doy)

        # RINEX2 hourly name: ssssDDDh.YYx, e.g. nice100a.25o (h = a..x for hour 0..23)
        match = re.search(r'^[a-z0-9]{4}(\d{3})([a-x])\.(\d{2})[odnglhqpc](?:\.(?:gz|z))?$', lower_name)
        if match:
            doy = int(match.group(1))
            yy = int(match.group(3))
            year = 2000 + yy
            return self._from_year_doy(year, doy)

        match = re.search(r'(?<!\d)(\d{3})0\.(\d{2})[odnglhqpc]', lower_name)
        if match:
            doy = int(match.group(1))
            yy = int(match.group(2))
            year = 2000 + yy
            return self._from_year_doy(year, doy)

        # Non‑standard RINEX2 name without session flag: ssssDDD.YYx (7 chars before dot)
        # e.g. yzy2139.26o, yzy2139.26n, G142143E6.26P
        match = re.search(r'^[a-z0-9]{4}(\d{3})\.(\d{2})[onglhqpcd](?:\.(?:gz|z))?$', lower_name)
        if match:
            doy = int(match.group(1))
            yy = int(match.group(2))
            year = 2000 + yy
            return self._from_year_doy(year, doy)

        # Extended RINEX2 name with extra chars between station and DOY
        # e.g. G142143E6.26O -> station=G142, DOY=143, year=26
        # Match .YYx suffix first, then find last 3-digit group before the dot
        match = re.search(r'\.(\d{2})([onglhqpcd])(?:\.(?:gz|z))?$', lower_name)
        if match:
            yy = int(match.group(1))
            prefix = lower_name[:match.start()]
            digit_groups = re.findall(r'(\d{3})', prefix)
            if digit_groups:
                doy = int(digit_groups[-1])
                year = 2000 + yy
                return self._from_year_doy(year, doy)

        match = re.search(r'(?<!\d)(\d{2})(\d{3})(?!\d)', lower_name)
        if match:
            yy = int(match.group(1))
            doy = int(match.group(2))
            year = 2000 + yy
            return self._from_year_doy(year, doy)

        return None

    def _extract_hour(self, name: str) -> int | None:
        """Extract the hour index (0-23) from a RINEX2 hourly filename like ssssDDDh.YYo."""
        lower_name = name.lower()
        match = re.search(r'^[a-z0-9]{4}\d{3}([a-x])\.\d{2}[odn]', lower_name)
        if match:
            return self._HOUR_CHARS.get(match.group(1))
        return None

    def _from_year_doy(self, year: int, doy: int) -> str | None:
        if year < 2000 or year > 2099:
            return None
        if doy < 1 or doy > 366:
            return None
        dt = date(year, 1, 1) + timedelta(days=doy - 1)
        return dt.isoformat()

    # GPS epoch: 1980-01-06 (Sunday) is the start of GPS week 0.
    _GPS_EPOCH = date(1980, 1, 6)

    def _from_gps_week(self, gps_week: int, dow: int) -> str | None:
        """Convert GPS week + day-of-week (0=Sun..6=Sat) to ISO date."""
        if gps_week < 0 or dow < 0 or dow > 6:
            return None
        dt = self._GPS_EPOCH + timedelta(weeks=gps_week, days=dow)
        if dt.year < 2000 or dt.year > 2099:
            return None
        return dt.isoformat()

