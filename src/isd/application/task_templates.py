"""Safe, user-facing task presets built on the existing TaskConfig contract."""
from __future__ import annotations

from datetime import date


QUICK_MONITORING_METRICS = ["ROTI", "AATR", "IAATR", "S4C"]


def build_quick_monitoring_config(project: dict, stations: list[dict]) -> dict:
    """Build the minimal monitoring preset from scanned project metadata."""
    station_ids = [str(station["station_code"]) for station in stations if station.get("station_code")]
    ranges = [
        (station.get("time_coverage") or {})
        for station in stations
        if (station.get("time_coverage") or {}).get("start")
        and (station.get("time_coverage") or {}).get("end")
    ]
    starts = [item["start"] for item in ranges]
    ends = [item["end"] for item in ranges]
    if starts and ends:
        start = max(starts)
        end = min(ends)
        if start > end:
            start, end = min(starts), max(ends)
    else:
        today = date.today().isoformat()
        start = end = today

    available_systems = {
        str(system)
        for station in stations
        for system in (station.get("systems") or [])
        if str(system) in {"GPS", "GLO", "GAL", "BDS"}
    }
    systems = ["GPS"] if "GPS" in available_systems else sorted(available_systems)[:1]
    return {
        "project_id": project["id"],
        "station_ids": station_ids,
        "date_range": {"start": start, "end": end},
        "systems": systems,
        "metrics": QUICK_MONITORING_METRICS,
        "chain_level": "FORMAL",
        "sampling_mode": "STANDARD_30S",
        "output_path": project.get("default_output_path") or "workspace/reports",
        "parameter_source": "quick_monitoring_v1",
        "threshold_source": "default",
    }
