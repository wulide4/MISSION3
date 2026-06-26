# -*- coding: utf-8 -*-
"""Concurrent GNSS download manager with mirror fallback and post-processing."""
from __future__ import annotations

import datetime as dt
import ftplib
import gzip
import json
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import BoundedSemaphore
from typing import Callable

from isd.infrastructure.download.data_sources import target_subdir
from isd.infrastructure.download.auth import EarthdataAuth, build_earthdata_requests_opener
from isd.infrastructure.download.gnss_catalog import FileInfo


@dataclass
class DownloadProgress:
    phase: str = "DOWNLOAD"  # DOWNLOAD | PROCESSING | DONE
    message: str = ""
    current: int = 0
    total: int = 0
    bytes_done: int = 0
    bytes_total: int = 0
    speed_bps: float = 0.0
    eta_sec: float | None = None
    source: str = ""  # which mirror/URL is being used


@dataclass
class ManagedDownloadResult:
    success: bool
    canonical_key: str
    kind: str
    file_path: str = ""
    raw_path: str = ""
    url: str = ""
    source_used: str = ""
    size: int = 0
    elapsed_sec: float = 0.0
    skipped: bool = False
    imported: bool = False
    error: str = ""
    attempts: list[dict] = field(default_factory=list)


class DownloadManager:
    DEFAULT_PARALLEL = 4
    DEFAULT_PER_HOST = 2
    DEFAULT_TIMEOUT = 30
    FTP_BLOCKSIZE = 262_144
    HTTP_BLOCKSIZE = 262_144

    def __init__(
        self,
        output_dir: str | Path,
        parallel: int = DEFAULT_PARALLEL,
        per_host: int = DEFAULT_PER_HOST,
        progress_callback: Callable[[DownloadProgress], None] | None = None,
        earthdata_auth: EarthdataAuth | None = None,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.parallel = max(1, parallel)
        self.per_host = max(1, per_host)
        self.progress_callback = progress_callback
        self._host_limits: dict[str, BoundedSemaphore] = {}
        self.earthdata_auth = earthdata_auth or EarthdataAuth()
        self._default_opener = urllib.request.build_opener()
        self._auth_opener = (
            build_earthdata_requests_opener(self.earthdata_auth)
            if self.earthdata_auth.is_configured
            else None
        )

    def download(self, files: list[FileInfo]) -> list[ManagedDownloadResult]:
        total = len(files)
        results: list[ManagedDownloadResult] = []
        completed = 0
        started = time.monotonic()

        with ThreadPoolExecutor(max_workers=self.parallel) as executor:
            future_map = {executor.submit(self._download_one, file_info): file_info for file_info in files}
            for future in as_completed(future_map):
                completed += 1
                result = future.result()
                results.append(result)
                bytes_done = sum(r.size for r in results if r.success)
                elapsed = max(0.001, time.monotonic() - started)
                speed = bytes_done / elapsed
                remaining = max(0, total - completed)
                eta = None
                if speed > 0 and completed:
                    eta = elapsed / completed * remaining
                self._emit(
                    DownloadProgress(
                        phase="DOWNLOAD",
                        message=self._progress_message(result),
                        current=completed,
                        total=total,
                        bytes_done=bytes_done,
                        bytes_total=sum(f.size for f in files),
                        speed_bps=speed,
                        eta_sec=eta,
                    )
                )

        ordered = sorted(results, key=lambda r: r.canonical_key)
        write_download_manifest(self.output_dir, ordered)
        return ordered

    def _download_one(self, file_info: FileInfo) -> ManagedDownloadResult:
        start = time.monotonic()
        mirrors = self._mirror_rows(file_info)
        attempts: list[dict] = []
        final_result: ManagedDownloadResult | None = None

        for mirror in mirrors:
            url = str(mirror.get("url") or "")
            source = str(mirror.get("source") or file_info.source)
            filename = str(mirror.get("filename") or file_info.filename)
            raw_path = self._raw_path(file_info.kind, filename)
            final_path = self._final_path(file_info.kind, raw_path)

            # Emit downloading phase with source info
            self._emit(DownloadProgress(
                phase="DOWNLOAD",
                message=f"下载 {filename}",
                current=0,
                total=1,
                source=source,
            ))

            if final_path.exists() and final_path.stat().st_size > 0:
                processed_path, process_error = FormatProcessor().process(final_path, file_info.kind)
                if processed_path and processed_path.exists() and processed_path.stat().st_size > 0:
                    return ManagedDownloadResult(
                        success=True,
                        canonical_key=file_info.canonical_key,
                        kind=file_info.kind,
                        file_path=str(processed_path),
                        raw_path=str(raw_path),
                        url=url,
                        source_used=source,
                        size=processed_path.stat().st_size,
                        elapsed_sec=time.monotonic() - start,
                        skipped=True,
                        imported=True,
                        attempts=attempts,
                    )
                if file_info.kind.upper() == "OBS":
                    final_result = ManagedDownloadResult(
                        success=False,
                        canonical_key=file_info.canonical_key,
                        kind=file_info.kind,
                        file_path=str(final_path),
                        raw_path=str(raw_path),
                        url=url,
                        source_used=source,
                        size=final_path.stat().st_size,
                        elapsed_sec=time.monotonic() - start,
                        skipped=True,
                        error=process_error or "Existing OBS file could not be processed",
                        attempts=attempts,
                    )
                    continue
                return ManagedDownloadResult(
                    success=True,
                    canonical_key=file_info.canonical_key,
                    kind=file_info.kind,
                    file_path=str(final_path),
                    raw_path=str(raw_path),
                    url=url,
                    source_used=source,
                    size=final_path.stat().st_size,
                    elapsed_sec=time.monotonic() - start,
                    skipped=True,
                    attempts=attempts,
                )

            ok, error = self._download_url(url, raw_path)
            attempt = {"url": url, "source": source, "success": ok, "error": error}
            attempts.append(attempt)
            if not ok:
                final_result = ManagedDownloadResult(
                    success=False,
                    canonical_key=file_info.canonical_key,
                    kind=file_info.kind,
                    url=url,
                    source_used=source,
                    elapsed_sec=time.monotonic() - start,
                    error=error,
                    attempts=attempts.copy(),
                )
                continue

            # Emit processing phase
            self._emit(DownloadProgress(
                phase="PROCESSING",
                message=f"处理 {filename}",
                current=0,
                total=1,
                source=source,
            ))

            processed_path, process_error = FormatProcessor().process(raw_path, file_info.kind)
            if processed_path and processed_path.exists() and processed_path.stat().st_size > 0:
                return ManagedDownloadResult(
                    success=True,
                    canonical_key=file_info.canonical_key,
                    kind=file_info.kind,
                    file_path=str(processed_path),
                    raw_path=str(raw_path),
                    url=url,
                    source_used=source,
                    size=processed_path.stat().st_size,
                    elapsed_sec=time.monotonic() - start,
                    attempts=attempts,
                )

            final_result = ManagedDownloadResult(
                success=False,
                canonical_key=file_info.canonical_key,
                kind=file_info.kind,
                raw_path=str(raw_path),
                url=url,
                source_used=source,
                elapsed_sec=time.monotonic() - start,
                error=process_error or "Downloaded file could not be processed",
                attempts=attempts.copy(),
            )

        if final_result:
            return final_result
        return ManagedDownloadResult(
            success=False,
            canonical_key=file_info.canonical_key,
            kind=file_info.kind,
            elapsed_sec=time.monotonic() - start,
            error="No mirror candidates available",
            attempts=attempts,
        )

    def _mirror_rows(self, file_info: FileInfo) -> list[dict]:
        rows = [row for row in file_info.mirrors if row.get("url")]
        if not rows and file_info.url:
            rows = [
                {
                    "url": file_info.url,
                    "source": file_info.source,
                    "filename": file_info.filename,
                    "priority": file_info.priority,
                    "size": file_info.size,
                }
            ]
        return sorted(
            rows,
            key=lambda row: (
                int(row.get("priority") or 999),
                0 if str(row.get("url", "")).startswith("http") else 1,
            ),
        )

    def _raw_path(self, kind: str, filename: str) -> Path:
        subdir = target_subdir(kind)
        base = self.output_dir
        raw_root = base if base.name.lower() == "raw" else base / "raw"
        path = raw_root / subdir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _final_path(self, kind: str, raw_path: Path) -> Path:
        suffixes = [s.lower() for s in raw_path.suffixes]
        path = raw_path
        if suffixes and suffixes[-1] in {".gz", ".zip", ".z"}:
            path = path.with_suffix("")
        return path

    def _download_url(self, url: str, dest: Path) -> tuple[bool, str]:
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "unknown"
        limit = self._host_limits.setdefault(host, BoundedSemaphore(self.per_host))
        with limit:
            if parsed.scheme in {"http", "https"}:
                return self._http_download(url, dest)
            if parsed.scheme == "ftp":
                return self._ftp_download(url, dest)
            return False, f"Unsupported protocol: {parsed.scheme}"

    def _http_download(self, url: str, dest: Path) -> tuple[bool, str]:
        part = dest.with_name(dest.name + ".part")
        try:
            existing = part.stat().st_size if part.exists() else 0
            headers = {"User-Agent": "ISD-GNSS-Downloader/1.0"}
            if existing > 0:
                headers["Range"] = f"bytes={existing}-"
            request = urllib.request.Request(url, headers=headers)
            opener = self._opener_for(url)
            with opener.open(request, timeout=self.DEFAULT_TIMEOUT) as response:
                status = int(getattr(response, "status", 200) or 200)
                content_range = str(response.headers.get("Content-Range") or "")
                expected = self._expected_http_size(response.headers, content_range, existing, status)
                mode = "ab" if existing > 0 and status == 206 else "wb"
                with part.open(mode) as handle:
                    shutil.copyfileobj(response, handle, self.HTTP_BLOCKSIZE)
            valid, reason = self._validate_downloaded_payload(part)
            if not valid:
                part.unlink(missing_ok=True)
                return False, reason
            if expected and part.stat().st_size != expected:
                part.unlink(missing_ok=True)
                return False, f"Size mismatch: expected {expected}, got {part.stat().st_size}"
            part.replace(dest)
            return dest.exists() and dest.stat().st_size > 0, ""
        except Exception as exc:
            if dest.exists() and dest.stat().st_size > 0:
                part.unlink(missing_ok=True)
                return True, ""
            if part.exists() and part.stat().st_size > 0:
                part.replace(dest)
                return True, ""
            part.unlink(missing_ok=True)
            return False, str(exc)

    def _expected_http_size(self, headers, content_range: str, existing: int, status: int) -> int:
        if status == 206 and "/" in content_range:
            try:
                return int(content_range.rsplit("/", 1)[-1])
            except ValueError:
                pass
        length = int(headers.get("Content-Length") or 0)
        if status == 206 and existing > 0 and length:
            return existing + length
        return length

    def _validate_downloaded_payload(self, path: Path) -> tuple[bool, str]:
        try:
            head = path.read_bytes()[:512].lstrip()
        except Exception as exc:
            return False, f"Could not read downloaded file: {exc}"
        if not head:
            return False, "Downloaded file is empty"
        lowered = head[:128].lower()
        if lowered.startswith(b"<!doctype html") or lowered.startswith(b"<html") or b"<title>earthdata login" in lowered:
            return False, "Downloaded HTML login/error page instead of data"
        return True, ""

    def _opener_for(self, url: str):
        if "cddis.nasa.gov" in url and self._auth_opener is not None:
            return self._auth_opener
        return self._default_opener

    def _ftp_download(self, url: str, dest: Path) -> tuple[bool, str]:
        part = dest.with_name(dest.name + ".part")
        parsed = urllib.parse.urlparse(url)
        path_parts = parsed.path.rsplit("/", 1)
        dirpath = path_parts[0] if len(path_parts) > 1 else "/"
        filename = path_parts[-1]
        try:
            with ftplib.FTP() as ftp:
                ftp.connect(parsed.hostname or "", parsed.port or 21, timeout=self.DEFAULT_TIMEOUT)
                ftp.login()
                ftp.cwd(dirpath)
                expected = 0
                try:
                    ftp.voidcmd("TYPE I")
                    expected = ftp.size(filename) or 0
                except Exception:
                    expected = 0
                with part.open("wb") as handle:
                    ftp.retrbinary(f"RETR {filename}", handle.write, blocksize=self.FTP_BLOCKSIZE)
            if expected and part.stat().st_size != expected:
                part.unlink(missing_ok=True)
                return False, f"Size mismatch: expected {expected}, got {part.stat().st_size}"
            part.replace(dest)
            return dest.exists() and dest.stat().st_size > 0, ""
        except Exception as exc:
            if dest.exists() and dest.stat().st_size > 0:
                part.unlink(missing_ok=True)
                return True, ""
            if part.exists() and part.stat().st_size > 0:
                part.replace(dest)
                return True, ""
            part.unlink(missing_ok=True)
            return False, str(exc)

    def _progress_message(self, result: ManagedDownloadResult) -> str:
        if result.success and result.skipped:
            return f"已存在: {Path(result.file_path).name}"
        if result.success:
            return f"完成: {Path(result.file_path).name}"
        return f"失败: {result.canonical_key} - {result.error}"

    def _emit(self, progress: DownloadProgress) -> None:
        if self.progress_callback:
            self.progress_callback(progress)


def write_download_manifest(output_dir: str | Path, results: list[ManagedDownloadResult]) -> Path:
    manifest_path = Path(output_dir) / "download_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "results": [asdict(result) for result in results],
    }
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


class FormatProcessor:
    """Normalize downloaded products into files the project scanner can consume."""

    def process(self, raw_path: Path, kind: str) -> tuple[Path | None, str]:
        try:
            path = self._decompress(raw_path)
        except Exception as exc:
            return None, f"Decompression failed: {exc}"

        if kind.upper() == "OBS" and self._is_hatanaka(path):
            converted, convert_error = self._convert_hatanaka(path)
            if converted and converted.exists() and converted.stat().st_size > 0:
                return converted, convert_error
            return None, convert_error or f"Hatanaka OBS conversion failed: {path.name}"
        return path, ""

    def _decompress(self, path: Path) -> Path:
        suffix = path.suffix.lower()
        size = path.stat().st_size if path.exists() else 0
        if suffix == ".gz":
            out = path.with_suffix("")
            try:
                with gzip.open(path, "rb") as src:
                    data = src.read()
                out.write_bytes(data)
            except gzip.BadGzipFile:
                if size > 0 and size < 1024:
                    return None, ValueError(f"File too small ({size}B) to be valid gzip")
                raise
            return out
        if suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                names = [name for name in archive.namelist() if not name.endswith("/")]
                if not names:
                    raise ValueError("empty zip archive")
                archive.extract(names[0], path.parent)
                return path.parent / names[0]
        if suffix == ".z":
            return self._decompress_unix_z(path)
        return path

    def _decompress_unix_z(self, path: Path) -> Path:
        out = path.with_suffix("")
        try:
            from unlzw3 import unlzw  # type: ignore

            out.write_bytes(unlzw(path.read_bytes()))
            return out
        except Exception:
            pass

        for cmd in (["uncompress", "-c", str(path)], ["7z", "x", "-so", str(path)]):
            try:
                completed = subprocess.run(cmd, check=True, capture_output=True)
                out.write_bytes(completed.stdout)
                return out
            except Exception:
                continue
        raise RuntimeError("Unix .Z support requires unlzw3, uncompress, or 7z")

    def _is_hatanaka(self, path: Path) -> bool:
        name = path.name.lower()
        suffix = path.suffix.lower()
        return suffix == ".crx" or bool(suffix and suffix[-1] == "d") or name.endswith("_mo.crx")

    def _convert_hatanaka(self, path: Path) -> tuple[Path | None, str]:
        external = self._convert_with_crx2rnx(path)
        if external:
            return external, ""
        python_result, python_error = self._convert_with_python_hatanaka(path)
        if python_result:
            return python_result, ""
        return None, python_error or "Hatanaka conversion requires crx2rnx/CRX2RNX or the Python 'hatanaka' package"

    def _convert_with_crx2rnx(self, path: Path) -> Path | None:
        exe = shutil.which("crx2rnx") or shutil.which("CRX2RNX")
        if not exe:
            return None
        before = set(path.parent.iterdir())
        try:
            subprocess.run([exe, str(path)], check=True, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return None
        except Exception:
            return None
        expected = self._hatanaka_output_path(path)
        if expected.exists():
            return expected
        after = set(path.parent.iterdir()) - before
        for candidate in after:
            if candidate.suffix.lower() in {".rnx", ".o"} or candidate.name.lower().endswith(".o"):
                return candidate
        return None

    def _convert_with_python_hatanaka(self, path: Path) -> tuple[Path | None, str]:
        try:
            import hatanaka  # type: ignore
        except Exception:
            return None, "hatanaka module not available"

        expected = self._hatanaka_output_path(path)
        try:
            if hasattr(hatanaka, "decompress_on_disk"):
                result = hatanaka.decompress_on_disk(str(path), delete=False)
                if result:
                    if isinstance(result, (list, tuple)):
                        first = Path(result[0])
                    else:
                        first = Path(result)
                    if first.exists():
                        return first, ""
                if expected.exists():
                    return expected, ""
            if hasattr(hatanaka, "decompress"):
                data = hatanaka.decompress(str(path))
                if isinstance(data, bytes):
                    expected.write_bytes(data)
                    return expected, ""
                if isinstance(data, str):
                    expected.write_text(data, encoding="utf-8", errors="ignore")
                    return expected, ""
        except Exception as exc:
            return None, str(exc)
        return expected if expected.exists() else None, "conversion produced no output"

    def _hatanaka_output_path(self, path: Path) -> Path:
        suffix = path.suffix
        if suffix.lower() == ".crx":
            return path.with_suffix(".rnx")
        if suffix and suffix[-1].lower() == "d":
            return path.with_suffix(suffix[:-1] + "o")
        return path.with_suffix(".rnx")
