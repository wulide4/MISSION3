"""Shared, read-only access to plain and compressed RINEX files."""
from __future__ import annotations

from pathlib import Path


class RinexReadError(RuntimeError):
    """Raised when a RINEX source cannot be decoded into readable text."""


def read_rinex_text(file_path: str | Path) -> str:
    """Return RINEX text from a plain, gzip, Unix-compress, or Hatanaka source.

    ``hatanaka`` detects the compression format from file contents and supports
    conventional compression layers together with CRX/compact RINEX. Keeping
    this operation in memory avoids writing conversion artefacts beside source
    observations or into the application source tree.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"RINEX file not found: {path}")

    try:
        import hatanaka
    except ImportError as exc:  # pragma: no cover - guarded by project dependency
        raise RinexReadError("RINEX decompression requires the 'hatanaka' package") from exc

    try:
        return hatanaka.decompress(path).decode("utf-8", errors="ignore")
    except Exception as exc:  # noqa: BLE001 - dependency errors need domain context
        raise RinexReadError(f"Unable to decode RINEX source {path.name}: {exc}") from exc


def read_rinex_lines(file_path: str | Path) -> list[str]:
    """Return decoded RINEX text as lines while preserving line terminators."""
    return read_rinex_text(file_path).splitlines(keepends=True)
