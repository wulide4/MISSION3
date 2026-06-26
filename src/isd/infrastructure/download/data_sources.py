# -*- coding: utf-8 -*-
"""Download source templates for public GNSS mirrors."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from isd.infrastructure.download.gnss_time import doy2gpswd, replace_time_wildcard


@dataclass(frozen=True)
class DataSource:
    """Backward-compatible source definition used by the legacy downloader."""

    urls: list[str]
    description: str = ""
    requires_auth: bool = False
    auth_password: str = ""


@dataclass(frozen=True)
class SourceTemplate:
    kind: str
    source: str
    url_template: str
    priority: int
    description: str
    requires_station: bool = False
    needs_full_station: bool = False
    multi_gnss: bool = True
    product_level: str = "final"
    requires_auth: bool = False


@dataclass(frozen=True)
class DownloadCandidate:
    kind: str
    source: str
    url: str
    filename: str
    date: dt.date | None
    station: str | None
    canonical_key: str
    priority: int
    description: str = ""
    multi_gnss: bool = True
    product_level: str = "final"
    size: int = 0


STATION_FULL_CODES: dict[str, str] = {
    "WUHN": "WUHN00CHN",
    "WUH2": "WUH200CHN",
    "JFNG": "JFNG00CHN",
    "URUM": "URUM00CHN",
    "BJFS": "BJFS00CHN",
    "CHAN": "CHAN00CHN",
    "KUNM": "KUNM00CHN",
    "USUD": "USUD00JPN",
    "MIZU": "MIZU00JPN",
    "SHAO": "SHAO00CHN",
    "LHAZ": "LHAZ00CHN",
    "XIAN": "XIAN00CHN",
    "QION": "QION00CHN",
    "HLAR": "HLAR00CHN",
    "HRBN": "HRBN00CHN",
    "TIDB": "TIDB00AUS",
    "MOBS": "MOBS00AUS",
    "AMC2": "AMC200USA",
    "PIE3": "PIE100USA",
    "KOKB": "KOKB00USA",
    "ALGO": "ALGO00CAN",
    "CHUR": "CHUR00CAN",
    "BRUX": "BRUX00BEL",
    "GRAS": "GRAS00FRA",
    "ONSA": "ONSA00SWE",
    "MATE": "MATE00ITA",
}


SOURCE_TEMPLATES: list[SourceTemplate] = [
    # OBS: HTTP mirrors first, FTP WHU kept as a reliable fallback for China access.
    SourceTemplate(
        "OBS",
        "CDDIS_obs_crx",
        "https://cddis.nasa.gov/archive/gnss/data/daily/<YEAR>/<DOY>/<YY>d/"
        "<SITE_LONG>_R_<YEAR><DOY>0000_01D_30S_MO.crx.gz",
        2,
        "CDDIS IGS/MGEX observation CRX",
        requires_station=True,
        needs_full_station=True,
        requires_auth=True,
    ),
    SourceTemplate(
        "OBS",
        "CDDIS_obs_d",
        "https://cddis.nasa.gov/archive/gnss/data/daily/<YEAR>/<DOY>/<YY>d/"
        "<SITE><DOY>0.<YY>d.gz",
        4,
        "CDDIS IGS observation RINEX2 Hatanaka",
        requires_station=True,
        multi_gnss=False,
        requires_auth=True,
    ),
    SourceTemplate(
        "OBS",
        "BKG_IGS_obs_crx",
        "https://igs.bkg.bund.de/root_ftp/IGS/obs/<YEAR>/<DOY>/"
        "<SITE_LONG>_R_<YEAR><DOY>0000_01D_30S_MO.crx.gz",
        10,
        "BKG IGS/MGEX observation CRX",
        requires_station=True,
        needs_full_station=True,
    ),
    SourceTemplate(
        "OBS",
        "BKG_IGS_obs_d",
        "https://igs.bkg.bund.de/root_ftp/IGS/obs/<YEAR>/<DOY>/<SITE><DOY>0.<YY>d.gz",
        15,
        "BKG IGS observation RINEX2 Hatanaka",
        requires_station=True,
        multi_gnss=False,
    ),
    # RNX format - no CRX→RNX conversion needed, prioritize these
    SourceTemplate(
        "OBS",
        "IGN_IGS_obs_rnx",
        "https://igs.ign.fr/pub/igs/data/<YEAR>/<DOY>/<YY>d/"
        "<SITE_LONG>_R_<YEAR><DOY>0000_01D_30S_MO.rnx.gz",
        5,  # High priority - direct RINEX, no conversion
        "IGN IGS/MGEX observation RINEX (no conversion)",
        requires_station=True,
        needs_full_station=True,
    ),
    SourceTemplate(
        "OBS",
        "WHU_MGEX_obs_rnx",
        "ftp://igs.gnsswhu.cn/pub/gps/data/daily/<YEAR>/<DOY>/<YY>d/"
        "<SITE>00SIT_R_<YEAR><DOY>0000_01D_30S_MO.rnx.gz",
        8,  # Direct RNX, no conversion
        "WHU MGEX observation RNX",
        requires_station=True,
    ),
    SourceTemplate(
        "OBS",
        "WHU_MGEX_obs_crx",
        "ftp://igs.gnsswhu.cn/pub/gps/data/daily/<YEAR>/<DOY>/<YY>d/"
        "<SITE_LONG>_R_<YEAR><DOY>0000_01D_30S_MO.crx.gz",
        30,
        "WHU MGEX observation CRX",
        requires_station=True,
        needs_full_station=True,
    ),
    SourceTemplate(
        "OBS",
        "WHU_MGEX_obs_rnx",
        "ftp://igs.gnsswhu.cn/pub/gps/data/daily/<YEAR>/<DOY>/<YY>d/"
        "<SITE>00SIT_R_<YEAR><DOY>0000_01D_30S_MO.rnx.gz",
        8,  # Already high priority above
        "WHU MGEX observation RNX",
        requires_station=True,
    ),
    SourceTemplate(
        "OBS",
        "WHU_IGS_obs_o",
        "ftp://igs.gnsswhu.cn/pub/gps/data/daily/<YEAR>/<DOY>/<YY>o/<SITE><DOY>0.<YY>o.gz",
        60,
        "WHU GPS observation RINEX2",
        requires_station=True,
        multi_gnss=False,
    ),
    # Precise products.
    SourceTemplate(
        "SP3",
        "CDDIS_IGS_sp3",
        "https://cddis.nasa.gov/archive/gnss/products/<GPSW>/"
        "IGS0OPSFIN_<YEAR><DOY>0000_01D_15M_ORB.SP3.gz",
        2,
        "CDDIS IGS final orbit",
        multi_gnss=False,
        requires_auth=True,
    ),
    SourceTemplate(
        "SP3",
        "CDDIS_MGEX_sp3",
        "https://cddis.nasa.gov/archive/gnss/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_05M_ORB.SP3.gz",
        4,
        "CDDIS MGEX WHU final orbit",
        requires_auth=True,
    ),
    SourceTemplate(
        "SP3",
        "BKG_IGS_sp3",
        "https://igs.bkg.bund.de/root_ftp/IGS/products/<GPSW>/"
        "IGS0OPSFIN_<YEAR><DOY>0000_01D_15M_ORB.SP3.gz",
        12,
        "BKG IGS final orbit",
        multi_gnss=False,
    ),
    SourceTemplate(
        "SP3",
        "WHU_MGEX_sp3",
        "ftp://igs.gnsswhu.cn/pub/gnss/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_05M_ORB.SP3.gz",
        18,
        "WHU MGEX final orbit",
    ),
    SourceTemplate(
        "SP3",
        "IGN_MGEX_sp3",
        "https://igs.ign.fr/pub/igs/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_05M_ORB.SP3.gz",
        20,
        "IGN MGEX WHU final orbit",
    ),
    SourceTemplate(
        "SP3",
        "ENSG_MGEX_sp3",
        "https://igs.ensg.ign.fr/pub/igs/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_05M_ORB.SP3.gz",
        25,
        "ENSG MGEX WHU final orbit",
    ),
    SourceTemplate(
        "SP3",
        "WHU_IGS_sp3",
        "ftp://igs.gnsswhu.cn/pub/gps/products/<GPSW>/"
        "IGS0OPSFIN_<YEAR><DOY>0000_01D_15M_ORB.SP3.gz",
        50,
        "WHU IGS final orbit",
        multi_gnss=False,
    ),
    SourceTemplate(
        "CLK",
        "CDDIS_IGS_clk",
        "https://cddis.nasa.gov/archive/gnss/products/<GPSW>/"
        "IGS0OPSFIN_<YEAR><DOY>0000_01D_05M_CLK.CLK.gz",
        2,
        "CDDIS IGS final clock",
        multi_gnss=False,
        requires_auth=True,
    ),
    SourceTemplate(
        "CLK",
        "CDDIS_MGEX_clk",
        "https://cddis.nasa.gov/archive/gnss/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_30S_CLK.CLK.gz",
        4,
        "CDDIS MGEX WHU final clock",
        requires_auth=True,
    ),
    SourceTemplate(
        "CLK",
        "BKG_IGS_clk",
        "https://igs.bkg.bund.de/root_ftp/IGS/products/<GPSW>/"
        "IGS0OPSFIN_<YEAR><DOY>0000_01D_05M_CLK.CLK.gz",
        12,
        "BKG IGS final clock",
        multi_gnss=False,
    ),
    SourceTemplate(
        "CLK",
        "WHU_MGEX_clk",
        "ftp://igs.gnsswhu.cn/pub/gnss/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_30S_CLK.CLK.gz",
        18,
        "WHU MGEX final clock",
    ),
    SourceTemplate(
        "CLK",
        "IGN_MGEX_clk",
        "https://igs.ign.fr/pub/igs/products/mgex/<GPSW>/"
        "WUM0MGXFIN_<YEAR><DOY>0000_01D_30S_CLK.CLK.gz",
        20,
        "IGN MGEX WHU final clock",
    ),
    SourceTemplate(
        "CLK",
        "WHU_IGS_clk",
        "ftp://igs.gnsswhu.cn/pub/gps/products/<GPSW>/"
        "IGS0OPSFIN_<YEAR><DOY>0000_01D_05M_CLK.CLK.gz",
        50,
        "WHU IGS final clock",
        multi_gnss=False,
    ),
    # Broadcast navigation and antenna products.
    SourceTemplate(
        "NAV",
        "CDDIS_brdc",
        "https://cddis.nasa.gov/archive/gnss/data/daily/<YEAR>/<DOY>/<YY>p/"
        "BRDC00IGS_R_<YEAR><DOY>0000_01D_MN.rnx.gz",
        2,
        "CDDIS broadcast navigation",
        requires_auth=True,
    ),
    SourceTemplate(
        "NAV",
        "BKG_brdc",
        "https://igs.bkg.bund.de/root_ftp/IGS/BRDC/<YEAR>/<DOY>/"
        "BRDC00IGS_R_<YEAR><DOY>0000_01D_MN.rnx.gz",
        10,
        "BKG broadcast navigation",
    ),
    SourceTemplate(
        "NAV",
        "WHU_brdc",
        "ftp://igs.gnsswhu.cn/pub/gps/data/daily/<YEAR>/<DOY>/<YY>p/"
        "BRDC00IGS_R_<YEAR><DOY>0000_01D_MN.rnx.gz",
        30,
        "WHU broadcast navigation",
    ),
    SourceTemplate(
        "ATX",
        "BKG_IGS20_atx",
        "https://igs.bkg.bund.de/root_ftp/IGS/station/general/igs20.atx",
        8,
        "IGS20 antenna calibration from BKG",
    ),
    SourceTemplate(
        "ATX",
        "IGS_IGS20_atx_https",
        "https://files.igs.org/pub/station/general/igs20.atx",
        10,
        "IGS20 antenna calibration",
    ),
    SourceTemplate(
        "ATX",
        "IGS20_atx_http",
        "http://files.igs.org/pub/station/general/igs20.atx",
        20,
        "IGS20 antenna calibration",
    ),
]


FTP_SOURCES: dict[str, DataSource] = {
    template.source: DataSource([template.url_template], template.description)
    for template in SOURCE_TEMPLATES
}

FILE_KIND_SOURCES: dict[str, list[str]] = {
    "OBS": [t.source for t in SOURCE_TEMPLATES if t.kind == "OBS"],
    "SP3": [t.source for t in SOURCE_TEMPLATES if t.kind == "SP3"],
    "CLK": [t.source for t in SOURCE_TEMPLATES if t.kind == "CLK"],
    "ATX": [t.source for t in SOURCE_TEMPLATES if t.kind == "ATX"],
    "NAV": [t.source for t in SOURCE_TEMPLATES if t.kind == "NAV"],
}


def canonical_key(kind: str, date: dt.date | None, station: str | None = None) -> str:
    normalized_kind = kind.upper()
    if normalized_kind == "OBS":
        return f"OBS:{station.upper()}:{date.isoformat() if date else 'unknown'}"
    if normalized_kind == "ATX":
        return "ATX:GLOBAL:IGS20"
    return f"{normalized_kind}:{date.isoformat() if date else 'unknown'}"


def build_candidates(
    sites: list[str],
    start_date: dt.date,
    end_date: dt.date,
    data_types: list[str],
    include_auth_sources: bool = False,
) -> list[DownloadCandidate]:
    """Build mirror candidates without probing network availability."""

    requested = {kind.upper() for kind in data_types}
    candidates: list[DownloadCandidate] = []
    atx_added = False
    current = start_date

    while current <= end_date:
        for template in SOURCE_TEMPLATES:
            if template.kind not in requested:
                continue
            if template.requires_auth and not include_auth_sources:
                continue
            if template.kind == "ATX":
                if atx_added:
                    continue
                atx_added = True
                candidates.append(_candidate_from_template(template, current, None))
                continue
            if template.requires_station:
                for site in sites:
                    candidate = _candidate_from_template(template, current, site)
                    if candidate:
                        candidates.append(candidate)
            else:
                candidates.append(_candidate_from_template(template, current, None))
        current += dt.timedelta(days=1)

    return sorted(candidates, key=lambda c: (c.canonical_key, c.priority, c.filename))


def target_subdir(kind: str) -> str:
    return {
        "OBS": "obs",
        "SP3": "sp3",
        "CLK": "clk",
        "ATX": "atx",
        "NAV": "nav",
    }.get(kind.upper(), "other")


def _candidate_from_template(
    template: SourceTemplate,
    date: dt.date,
    site: str | None,
) -> DownloadCandidate | None:
    url = replace_time_wildcard(template.url_template, dt.datetime.combine(date, dt.time()))
    station = site.upper() if site else None
    if template.requires_station:
        if not station:
            return None
        full_code = STATION_FULL_CODES.get(station)
        if template.needs_full_station and not full_code:
            return None
        url = url.replace("<SITE_LONG>", full_code or station)
        url = url.replace("<SITE>", station.lower())
    gps_week, gps_day = doy2gpswd(date.year, date.timetuple().tm_yday)
    url = url.replace("<GPSW>", str(gps_week)).replace("<GPSWD>", f"{gps_week}{gps_day}")
    filename = Path(url.split("?", 1)[0]).name
    return DownloadCandidate(
        kind=template.kind,
        source=template.source,
        url=url,
        filename=filename,
        date=None if template.kind == "ATX" else date,
        station=station,
        canonical_key=canonical_key(template.kind, None if template.kind == "ATX" else date, station),
        priority=template.priority,
        description=template.description,
        multi_gnss=template.multi_gnss,
        product_level=template.product_level,
        size=56_564_581 if template.kind == "ATX" and filename.lower() == "igs20.atx" else 0,
    )
