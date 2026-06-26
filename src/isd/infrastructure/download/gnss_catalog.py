# -*- coding: utf-8 -*-
"""GNSS download catalog with mirror candidates and canonical de-duplication."""
from __future__ import annotations

import datetime
import ftplib
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable

from isd.infrastructure.download.auth import EarthdataAuth, build_earthdata_requests_opener
from isd.infrastructure.download.data_sources import DownloadCandidate, build_candidates


@dataclass
class FileInfo:
    """Information about a de-duplicated downloadable data item."""

    filename: str
    size: int
    date: datetime.date | None
    path: str
    source: str
    kind: str = ""
    station: str | None = None
    canonical_key: str = ""
    url: str = ""
    mirrors: list[dict] = field(default_factory=list)
    priority: int = 0


@dataclass
class StationInfo:
    """Information about a station's available files."""

    station: str
    files: list[FileInfo]


class GnssCatalog:
    """
    Builds and probes public mirror candidates, then returns one best row per
    canonical data key: station/day OBS, day-level SP3/CLK/NAV, and global ATX.
    """

    FTP_HOST = "igs.gnsswhu.cn"
    FTP_TIMEOUT = 8
    HTTP_TIMEOUT = 8

    def __init__(
        self,
        progress_callback: Callable[[str], None] | None = None,
        earthdata_auth: EarthdataAuth | None = None,
    ):
        self.progress_callback = progress_callback
        self._probe_cache: dict[str, tuple[bool, int]] = {}
        self.earthdata_auth = earthdata_auth or EarthdataAuth()
        self._default_opener = urllib.request.build_opener()
        self._auth_opener = (
            build_earthdata_requests_opener(self.earthdata_auth)
            if self.earthdata_auth.is_configured
            else None
        )

    def _log(self, msg: str) -> None:
        if self.progress_callback:
            self.progress_callback(msg)

    def list_stations(
        self,
        sites: list[str],
        start_date: datetime.date,
        end_date: datetime.date,
        data_types: list[str],
    ) -> dict[str, StationInfo]:
        results: dict[str, StationInfo] = {}
        candidates = build_candidates(
            sites,
            start_date,
            end_date,
            data_types,
            include_auth_sources=self.earthdata_auth.is_configured,
        )
        grouped: dict[str, list[DownloadCandidate]] = {}
        for candidate in candidates:
            grouped.setdefault(candidate.canonical_key, []).append(candidate)

        self._log(f"查询候选源: {len(grouped)} 组数据，{len(candidates)} 个镜像候选")
        files = self._select_available_files(grouped)

        for file_info in files:
            station_key = file_info.station or "GLOBAL"
            if station_key not in results:
                results[station_key] = StationInfo(station=station_key, files=[])
            results[station_key].files.append(file_info)

        self._log(f"去重完成: {len(files)} 个可下载数据项")
        return results

    def _select_available_files(self, grouped: dict[str, list[DownloadCandidate]]) -> list[FileInfo]:
        out: list[FileInfo] = []
        futures = {}
        with ThreadPoolExecutor(max_workers=8) as executor:
            for key, mirrors in grouped.items():
                ordered = sorted(mirrors, key=lambda c: (c.priority, c.filename))
                futures[executor.submit(self._probe_group, key, ordered)] = key

            completed = 0
            total = len(futures)
            for future in as_completed(futures):
                completed += 1
                result = future.result()
                if result:
                    out.append(result)
                self._log(f"查询候选源: {completed}/{total}")
        return sorted(out, key=lambda f: (f.kind, f.station or "", f.date or datetime.date.min))

    def _probe_group(self, key: str, mirrors: list[DownloadCandidate]) -> FileInfo | None:
        mirror_rows: list[dict] = []
        best: tuple[DownloadCandidate, int] | None = None
        if mirrors and mirrors[0].kind == "ATX":
            # ATX files are global and large; slow HEAD probes should not hide
            # the product from the UI. Download still validates the transfer.
            for candidate in mirrors:
                mirror_rows.append(
                    {
                        "url": candidate.url,
                        "source": candidate.source,
                        "priority": candidate.priority,
                        "size": candidate.size,
                        "available": True,
                        "filename": candidate.filename,
                    }
                )
            candidate = sorted(mirrors, key=lambda c: (c.priority, c.filename))[0]
            return FileInfo(
                filename=candidate.filename,
                size=candidate.size,
                date=candidate.date,
                path=urllib.parse.urlparse(candidate.url).path,
                source=candidate.source,
                kind=candidate.kind,
                station=candidate.station,
                canonical_key=key,
                url=candidate.url,
                mirrors=mirror_rows,
                priority=candidate.priority,
            )
        for candidate in mirrors:
            ok, size = self._probe(candidate.url)
            mirror_rows.append(
                {
                    "url": candidate.url,
                    "source": candidate.source,
                    "priority": candidate.priority,
                    "size": size,
                    "available": ok,
                    "filename": candidate.filename,
                }
            )
            if ok and best is None:
                best = (candidate, size)

        if not best:
            return None

        candidate, size = best
        parsed = urllib.parse.urlparse(candidate.url)
        return FileInfo(
            filename=candidate.filename,
            size=size,
            date=candidate.date,
            path=parsed.path,
            source=candidate.source,
            kind=candidate.kind,
            station=candidate.station,
            canonical_key=key,
            url=candidate.url,
            mirrors=mirror_rows,
            priority=candidate.priority,
        )

    def _probe(self, url: str) -> tuple[bool, int]:
        if url in self._probe_cache:
            return self._probe_cache[url]
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme in {"http", "https"}:
            result = self._probe_http(url)
        elif parsed.scheme == "ftp":
            result = self._probe_ftp(url)
        else:
            result = (False, 0)
        self._probe_cache[url] = result
        return result

    def _probe_http(self, url: str) -> tuple[bool, int]:
        try:
            request = urllib.request.Request(
                url,
                method="HEAD",
                headers={"User-Agent": "ISD-GNSS-Downloader/1.0"},
            )
            opener = self._opener_for(url)
            with opener.open(request, timeout=self.HTTP_TIMEOUT) as response:
                status = getattr(response, "status", 200)
                content_type = str(response.headers.get("Content-Type") or "").lower()
                if "cddis.nasa.gov" in url and "text/html" in content_type:
                    return False, 0
                size = int(response.headers.get("Content-Length") or 0)
                return 200 <= status < 400, size
        except Exception:
            return self._probe_http_range(url)

    def _probe_http_range(self, url: str) -> tuple[bool, int]:
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "ISD-GNSS-Downloader/1.0", "Range": "bytes=0-0"},
            )
            opener = self._opener_for(url)
            with opener.open(request, timeout=self.HTTP_TIMEOUT) as response:
                status = getattr(response, "status", 200)
                content_range = response.headers.get("Content-Range") or ""
                size = 0
                if "/" in content_range:
                    try:
                        size = int(content_range.rsplit("/", 1)[-1])
                    except ValueError:
                        size = int(response.headers.get("Content-Length") or 0)
                return 200 <= status < 400, size
        except Exception:
            return False, 0

    def _opener_for(self, url: str):
        if "cddis.nasa.gov" in url and self._auth_opener is not None:
            return self._auth_opener
        return self._default_opener

    def _probe_ftp(self, url: str) -> tuple[bool, int]:
        parsed = urllib.parse.urlparse(url)
        path_parts = parsed.path.rsplit("/", 1)
        dirpath = path_parts[0] if len(path_parts) > 1 else "/"
        filename = path_parts[-1]
        try:
            with ftplib.FTP() as ftp:
                ftp.connect(parsed.hostname or "", parsed.port or 21, timeout=self.FTP_TIMEOUT)
                ftp.login()
                ftp.cwd(dirpath)
                try:
                    ftp.voidcmd("TYPE I")
                    size = ftp.size(filename) or 0
                    return True, size
                except Exception:
                    matches = ftp.nlst(filename)
                    return bool(matches), 0
        except Exception:
            return False, 0

    def _doy_to_gpswd(self, year: int, doy: int) -> tuple[int, int]:
        jan6_1980 = datetime.datetime(1980, 1, 6)
        date = datetime.datetime(year, 1, 1) + datetime.timedelta(days=doy - 1)
        delta = date - jan6_1980
        return delta.days // 7, delta.days % 7
