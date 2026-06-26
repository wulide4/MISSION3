from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from PySide6.QtQuickWidgets import QQuickWidget


def qml_error_text(view: QQuickWidget) -> str:
    return "; ".join(error.toString() for error in view.errors()) or "unknown QML error"


def qml_file_url(path: Path) -> str:
    return str(path.resolve())


def record_qml_fallback(surface: str, error: BaseException | str, *, qml_file: Path | None = None) -> None:
    log_dir = Path("workspace") / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        lines = [
            f"time={datetime.now(timezone.utc).isoformat()}",
            f"surface={surface}",
            f"qml_file={qml_file.resolve() if qml_file else '-'}",
            f"error={error}",
            "",
        ]
        with (log_dir / "qml_fallback.log").open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines))
    except OSError:
        return


def validate_qml_files(paths: Iterable[Path]) -> list[str]:
    missing = []
    for path in paths:
        if not path.exists():
            missing.append(str(path))
    return missing
