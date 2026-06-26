from __future__ import annotations

from dataclasses import dataclass
from typing import Any


DEFAULT_AGENT_CONFIG = {
    "enabled": False,
    "provider": "DeepSeek",
    "baseUrl": "https://api.deepseek.com",
    "model": "deepseek-v4-flash",
    "apiKey": "",
    "timeoutSec": 10,
}


@dataclass(frozen=True)
class AgentConfig:
    enabled: bool = False
    provider: str = "DeepSeek"
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-flash"
    api_key: str = ""
    timeout_sec: int = 20

    def masked_key(self) -> str:
        if not self.api_key:
            return "未设置"
        if len(self.api_key) <= 8:
            return "已设置"
        return f"{self.api_key[:3]}***{self.api_key[-4:]}"


def agent_config_from_settings(settings: dict[str, Any] | None) -> AgentConfig:
    raw = dict(DEFAULT_AGENT_CONFIG)
    if isinstance(settings, dict):
        agent = settings.get("agent") or {}
        if isinstance(agent, dict):
            raw.update(agent)
    base_url = raw.get("base_url") if raw.get("base_url") else raw.get("baseUrl")
    api_key = raw.get("api_key") if raw.get("api_key") else raw.get("apiKey")
    timeout_sec = raw.get("timeout_sec") if raw.get("timeout_sec") is not None else raw.get("timeoutSec")
    return AgentConfig(
        enabled=bool(raw.get("enabled", False)),
        provider=str(raw.get("provider") or "DeepSeek"),
        base_url=str(base_url or DEFAULT_AGENT_CONFIG["baseUrl"]).rstrip("/"),
        model=str(raw.get("model") or DEFAULT_AGENT_CONFIG["model"]),
        api_key=str(api_key or ""),
        timeout_sec=_safe_timeout(timeout_sec),
    )


def agent_config_to_settings(config: AgentConfig) -> dict[str, Any]:
    return {
        "enabled": config.enabled,
        "provider": config.provider,
        "baseUrl": config.base_url.rstrip("/") or DEFAULT_AGENT_CONFIG["baseUrl"],
        "model": config.model or DEFAULT_AGENT_CONFIG["model"],
        "apiKey": config.api_key,
        "timeoutSec": config.timeout_sec,
    }


def _safe_timeout(value: Any) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return int(DEFAULT_AGENT_CONFIG["timeoutSec"])
    return max(5, min(number, 120))
