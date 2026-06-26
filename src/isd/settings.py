from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


_BASE_DIR = Path(__file__).resolve().parent.parent.parent  # ISD 根目录


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ISD_", env_file=".env", extra="ignore")

    app_name: str = "Ionospheric Scintillation Detection"
    workspace_path: Path = _BASE_DIR / "workspace"
    database_path: Path = _BASE_DIR / "workspace" / "isd.sqlite3"
    log_dir: Path = _BASE_DIR / "workspace" / "logs"


settings = AppSettings()
