from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QIcon, QPixmap


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def asset_path(name: str) -> Path:
    """Resolve a branding asset from cwd first, then from the project root."""
    candidates = [
        Path.cwd() / "assets" / name,
        _project_root() / "assets" / name,
        Path.cwd() / name,
        _project_root() / name,
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[1]


def logo_pixmap(icon: bool = True) -> QPixmap:
    name = "logo_icon.png" if icon else "logo_mark.png"
    return QPixmap(str(asset_path(name)))


def app_icon() -> QIcon:
    pixmap = logo_pixmap(icon=True)
    if pixmap.isNull():
        return QIcon()
    return QIcon(pixmap)
