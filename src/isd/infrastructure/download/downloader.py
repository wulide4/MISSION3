# -*- coding: utf-8 -*-
"""
GNSS data downloader module.
Downloads RINEX observation, SP3, CLK, ATX and NAV data from IGS data centers.
"""
from __future__ import annotations

import datetime
import ftplib
import gzip
import shutil
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from threading import Lock
from typing import Callable


@dataclass
class DownloadTask:
    """A single file download task."""
    url: str
    local_path: str
    source_name: str


@dataclass
class DownloadResult:
    """Result of a download operation."""
    success: bool
    file_path: str = ""
    error: str = ""
    source_used: str = ""


class GnssDownloader:
    """
    Downloads GNSS data from IGS data centers.

    Supports:
    - RINEX observation files (OBS)
    - SP3 precise ephemeris
    - CLK precise clock
    - ATX antenna calibration
    - NAV broadcast ephemeris
    """

    DEFAULT_TIMEOUT = 30
    MAX_RETRIES = 2

    def __init__(
        self,
        output_dir: str | Path,
        progress_callback: Callable[[str, int, int], None] | None = None,
    ):
        """
        Args:
            output_dir: Base directory to save downloaded files
            progress_callback: Optional callback(message, current, total)
        """
        self.output_dir = Path(output_dir)
        self.progress_callback = progress_callback
        self._ftp_lock = Lock()  # Serialize FTP connections to avoid server limits

    def download(
        self,
        sites: list[str],
        start_date: datetime.date,
        end_date: datetime.date,
        data_types: list[str],
        parallel: int = 3,
    ) -> list[DownloadResult]:
        """
        Download GNSS data for specified sites and date range.

        Args:
            sites: List of 4-character station codes (e.g., ['WUHN', 'BJFS'])
            start_date: Start date (inclusive)
            end_date: End date (inclusive)
            data_types: List of data types to download (OBS, SP3, CLK, ATX, NAV)
            parallel: Number of concurrent downloads (keep low to avoid FTP server limits)

        Returns:
            List of download results
        """
        tasks = self._build_tasks(sites, start_date, end_date, data_types)

        # Filter out URLs that we know won't work (wget-style)
        valid_tasks = [t for t in tasks if t.url and not t.url.startswith("--")]
        skipped = len(tasks) - len(valid_tasks)

        results = self._execute_tasks_sequential(valid_tasks, parallel)

        # Add skipped results
        for i in range(skipped):
            results.insert(0, DownloadResult(success=False, error="wget-style URL skipped"))

        return results

    def _execute_tasks_sequential(
        self,
        tasks: list[DownloadTask],
        parallel: int,
    ) -> list[DownloadResult]:
        """Execute download tasks sequentially (more stable for FTP)."""
        results: list[DownloadResult] = []
        total = len(tasks)

        for i, task in enumerate(tasks, 1):
            result = self._download_with_retry(task)
            results.append(result)

            if self.progress_callback:
                status = result.error if not result.success else f"Downloaded: {result.file_path}"
                self.progress_callback(status, i, total)

        return results

    def _download_with_retry(self, task: DownloadTask, max_retries: int = MAX_RETRIES) -> DownloadResult:
        """Download a single file with retry logic."""
        for attempt in range(max_retries):
            result = self._download_single(task)
            if result.success:
                return result
            # If failed, wait a bit before retry
            import time
            time.sleep(0.5 * (attempt + 1))

        return DownloadResult(success=False, error=result.error if result.error else "Download failed after retries", source_used=task.source_name)

    def _build_tasks(
        self,
        sites: list[str],
        start_date: datetime.date,
        end_date: datetime.date,
        data_types: list[str],
    ) -> list[DownloadTask]:
        """Build download tasks for the given parameters."""
        from isd.infrastructure.download.data_sources import FILE_KIND_SOURCES, FTP_SOURCES

        tasks: list[DownloadTask] = []
        current = start_date

        while current <= end_date:
            for data_type in data_types:
                source_keys = FILE_KIND_SOURCES.get(data_type, [])
                for source_key in source_keys:
                    source_info = FTP_SOURCES.get(source_key)
                    if not source_info:
                        continue
                    for base_url in source_info.urls:
                        url = self._build_url(base_url, current, sites, source_key)
                        if not url:
                            continue

                        # Extract filename from URL
                        filename = url.rsplit("/", 1)[-1] if "/" in url else url
                        local_path = self._get_local_path(current, data_type, source_key, filename)
                        tasks.append(DownloadTask(url=url, local_path=str(local_path), source_name=source_key))

            current += datetime.timedelta(days=1)

        return tasks

    def _build_url(
        self,
        base_url: str,
        date: datetime.date,
        sites: list[str],
        source_key: str,
    ) -> str | None:
        """Build complete FTP/HTTP URL with substituted wildcards."""
        from isd.infrastructure.download.gnss_time import replace_time_wildcard

        url = replace_time_wildcard(base_url, datetime.datetime.combine(date, datetime.time()))

        if not sites:
            return url

        site = sites[0].upper()
        site_lower = sites[0].lower()
        site_short = sites[0][:4].lower()

        # MGEX RINEX 3 names need the full station code, e.g. WUHN00CHN.
        if "<SITE_LONG>" in url:
            full_code = self._get_full_station_code(sites[0])
            if full_code:
                url = url.replace("<SITE_LONG>", full_code)
            elif "_R_" in url:
                return None
            else:
                url = url.replace("<SITE_LONG>", site)

        # Replace <SITE> with lowercase 4-char code
        url = url.replace("<SITE>", site_lower)
        url = url.replace("<SITE_SHORT>", site_short)

        return url

    def _get_full_station_code(self, site: str) -> str | None:
        """Get full station code with suffix for MGEX format."""
        full_codes = {
            "WUHN": "WUHN00CHN",
            "BJFS": None,
            "CHAN": None,
            "KUNM": None,
            "USUD": "USUD00JPN",
            "TIDB": None,
            "CHBJ": None,
            "SHAO": "SHAO00CHN",
            "LHAZ": "LHAZ00CHN",
        }
        return full_codes.get(site.upper())

    def _get_local_path(
        self,
        date: datetime.date,
        data_type: str,
        source_key: str,
        filename: str = "",
    ) -> Path:
        """Determine local file path for downloaded data."""
        subdir_map = {
            "OBS": "obs",
            "SP3": "sp3",
            "CLK": "clk",
            "ATX": "atx",
            "NAV": "nav",
        }
        subdir = subdir_map.get(data_type, "other")
        path = self.output_dir / subdir
        path.mkdir(parents=True, exist_ok=True)
        if filename:
            return path / filename
        return path

    def _download_single(self, task: DownloadTask) -> DownloadResult:
        """Download a single file."""
        try:
            local_path = Path(task.local_path)
            if local_path.exists() and local_path.stat().st_size > 0:
                return DownloadResult(success=True, file_path=str(local_path), source_used=task.source_name)

            if task.url.startswith("ftp://"):
                result = self._ftp_download(task.url, local_path)
            elif task.url.startswith("ftps://"):
                result = False  # FTPS not supported, skip
            elif task.url.startswith("http://") or task.url.startswith("https://"):
                result = self._http_download(task.url, local_path)
            else:
                return DownloadResult(success=False, error=f"Unknown protocol: {task.url}", source_used=task.source_name)

            if result and local_path.exists() and local_path.stat().st_size > 0:
                extracted = self._maybe_extract(local_path)
                if extracted:
                    return DownloadResult(success=True, file_path=str(extracted), source_used=task.source_name)
                return DownloadResult(success=True, file_path=str(local_path), source_used=task.source_name)

            return DownloadResult(success=False, error="Download failed", source_used=task.source_name)

        except Exception as e:
            return DownloadResult(success=False, error=str(e), source_used=task.source_name)

    def _parse_url(self, url: str) -> tuple[str, int, str, str]:
        """Parse FTP/HTTP URL into components."""
        parsed = urllib.parse.urlparse(url)
        port = parsed.port or (21 if parsed.scheme == "ftp" else 80)
        path_parts = parsed.path.rsplit("/", 1)
        dirpath = "/".join(path_parts[:-1]) if len(path_parts) > 1 else "/"
        filename = path_parts[-1] if len(path_parts) > 1 else ""
        return parsed.hostname or "", port, dirpath, filename

    def _ftp_download(self, url: str, local_path: Path) -> bool:
        """Download via FTP with thread safety."""
        with self._ftp_lock:  # Serialize FTP operations
            try:
                host, port, dirpath, filename = self._parse_url(url)
                ftp = ftplib.FTP()
                ftp.connect(host, port or 21, timeout=self.DEFAULT_TIMEOUT)
                ftp.login()
                if dirpath:
                    ftp.cwd(dirpath)
                local_path.parent.mkdir(parents=True, exist_ok=True)
                with open(local_path, "wb") as f:
                    ftp.retrbinary(f"RETR {filename}", f.write)
                ftp.quit()
                return local_path.exists() and local_path.stat().st_size > 0
            except Exception as e:
                return False

    def _http_download(self, url: str, local_path: Path) -> bool:
        """Download via HTTP/HTTPS."""
        try:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(url, local_path)
            return local_path.exists() and local_path.stat().st_size > 0
        except Exception:
            return False

    def _maybe_extract(self, path: Path) -> Path | None:
        """Auto-extract .gz, .zip files if present."""
        if path.suffix == ".gz":
            try:
                out_path = path.with_suffix("")
                with gzip.open(path, "rb") as f_in:
                    with open(out_path, "wb") as f_out:
                        shutil.copyfileobj(f_in, f_out)
                path.unlink()
                return out_path
            except Exception:
                return None

        elif path.suffix == ".zip":
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    zf.extractall(path.parent)
                out_path = path.with_suffix("")
                path.unlink()
                return out_path
            except Exception:
                return None

        return None


def download_sample_data(output_dir: str | Path) -> list[DownloadResult]:
    """
    Download sample data for WUHN station (2024-01-01 to 2024-01-03).
    """
    downloader = GnssDownloader(output_dir)
    return downloader.download(
        sites=["WUHN"],
        start_date=datetime.date(2024, 1, 1),
        end_date=datetime.date(2024, 1, 3),
        data_types=["OBS", "SP3", "CLK"],
        parallel=2,
    )
