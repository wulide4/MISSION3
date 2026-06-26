from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from typing import Any


SCHEMA_VERSION = "1.0"

_BLOCKED_KEYS = {
    "id",
    "task_id",
    "taskId",
    "result_id",
    "resultId",
    "project_id",
    "projectId",
    "database_id",
    "database_pk",
    "db_id",
    "db_path",
    "database_path",
    "file_path",
    "data_path",
    "path",
    "api_key",
}


class CopilotTaskContextService:
    """Build read-only full-task event context for Copilot.

    The service normalizes event dictionaries already loaded by the task
    center/workspace.  It does not query SQLite, call algorithms, run fusion, or
    mutate any task/event/result state.
    """

    def build_task_event_context(
        self,
        workspace: Any = None,
        task_summary: Mapping[str, Any] | None = None,
        selected_event: Mapping[str, Any] | None = None,
        ui_context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        ui_context = ui_context or {}
        task = self._task_summary(workspace=workspace, task_summary=task_summary, ui_context=ui_context)
        station_events = self._events_from_sources(
            workspace=workspace,
            ui_context=ui_context,
            keys=("_station_events", "station_events", "risk_events", "_risk_events", "_events", "events"),
            event_type="station_event",
        )
        regional_events = self._events_from_sources(
            workspace=workspace,
            ui_context=ui_context,
            keys=("_regional_events", "regional_events", "regional_risk_events", "_regional_risk_events"),
            event_type="regional_event",
        )

        limitations: list[str] = []
        event_source = "workspace_state" if station_events or regional_events else "unavailable"
        selected = self._selected_event(selected_event or ui_context.get("selected_object"))

        if not station_events and not regional_events and selected:
            if self._is_regional_event(selected):
                regional_events = [self._normalize_event(selected, "regional_event")]
            else:
                station_events = [self._normalize_event(selected, "station_event")]
            event_source = "selected_event_only"
            limitations.append("当前只获得选中事件，无法生成全任务事件时间线。")
        elif not station_events and not regional_events:
            limitations.append("当前未获得全任务事件列表，无法回答全任务事件时间线。")

        if event_source == "workspace_state":
            limitations.append("事件上下文来自工作区已加载的只读事件列表，不重新计算或改写事件结论。")

        return {
            "schema_version": SCHEMA_VERSION,
            "task_name": task.get("name"),
            "task_status": task.get("status"),
            "station_count": task.get("station_count"),
            "obs_file_count": task.get("obs_file_count"),
            "result_count": task.get("result_count"),
            "station_events": station_events,
            "regional_events": regional_events,
            "selected_event": selected,
            "event_source": event_source,
            "limitations": list(dict.fromkeys(limitations)),
            "generated_at": self._now(),
        }

    def _task_summary(
        self,
        *,
        workspace: Any,
        task_summary: Mapping[str, Any] | None,
        ui_context: Mapping[str, Any],
    ) -> dict[str, Any]:
        task = dict(task_summary or ui_context.get("task") or {})
        project = self._as_mapping(self._safe_getattr(workspace, "project", None))
        name = (
            task.get("name")
            or task.get("task_name")
            or project.get("name")
            or self._safe_text(self._safe_getattr(workspace, "project_title", None))
            or "当前任务"
        )
        status = task.get("status") or task.get("task_status") or self._safe_text(self._safe_getattr(workspace, "project_meta", None))
        return {
            "name": name,
            "status": status,
            "station_count": self._first_int(
                task.get("station_count"),
                self._len(self._safe_getattr(workspace, "_stations", None)),
            ),
            "obs_file_count": self._first_int(
                task.get("obs_file_count"),
                task.get("file_count"),
                self._count_obs_files(self._safe_getattr(workspace, "_files", None)),
            ),
            "result_count": self._first_int(
                task.get("result_count"),
                self._len(self._safe_getattr(workspace, "_results", None)),
            ),
        }

    def _events_from_sources(
        self,
        *,
        workspace: Any,
        ui_context: Mapping[str, Any],
        keys: tuple[str, ...],
        event_type: str,
    ) -> list[dict[str, Any]]:
        for key in keys:
            source = self._safe_getattr(workspace, key, None)
            events = self._coerce_event_list(source)
            if events:
                return [self._normalize_event(event, event_type) for event in events]
        task = ui_context.get("task") if isinstance(ui_context.get("task"), Mapping) else {}
        for source in (ui_context, task):
            for key in keys:
                events = self._coerce_event_list(source.get(key) if isinstance(source, Mapping) else None)
                if events:
                    return [self._normalize_event(event, event_type) for event in events]
        return []

    def _normalize_event(self, raw_event: Mapping[str, Any], default_type: str) -> dict[str, Any]:
        event = self._as_mapping(raw_event)
        event_type = str(event.get("event_type") or event.get("type") or default_type)
        evidence = self._normalize_evidence(event.get("evidence") or event.get("evidence_items") or [])
        trigger_metrics = self._trigger_metrics(event, evidence)
        normalized: dict[str, Any] = {
            "event_type": event_type,
            "label": event.get("label") or event.get("summary") or event.get("name") or self._time_range(event),
            "station": event.get("station") or event.get("station_code") or event.get("station_id"),
            "member_stations": self._member_stations(event),
            "start_time": event.get("start_time") or event.get("start_at") or event.get("start"),
            "end_time": event.get("end_time") or event.get("end_at") or event.get("end"),
            "risk_level": event.get("risk_level") or event.get("risk"),
            "confidence": event.get("confidence") or event.get("confidence_score"),
            "trigger_metrics": trigger_metrics,
            "top_evidence_ids": self._top_evidence_ids(evidence),
        }
        if evidence:
            normalized["evidence"] = evidence
        return {key: value for key, value in normalized.items() if value not in (None, "", []) and key not in _BLOCKED_KEYS}

    def _normalize_evidence(self, evidence: Any) -> list[dict[str, Any]]:
        items = self._coerce_event_list(evidence)
        output: list[dict[str, Any]] = []
        for item in items:
            data = self._as_mapping(item)
            row = {
                "evidence_id": data.get("evidence_id") or data.get("id"),
                "metric": data.get("metric"),
                "station": data.get("station") or data.get("station_code"),
                "peak": data.get("peak") or data.get("peak_value"),
                "threshold": data.get("threshold"),
                "exceedance_ratio": data.get("exceedance_ratio") or data.get("exceedance"),
                "weight": data.get("weight"),
            }
            output.append({key: value for key, value in row.items() if value not in (None, "", []) and key not in _BLOCKED_KEYS})
        return output

    @staticmethod
    def _trigger_metrics(event: Mapping[str, Any], evidence: list[dict[str, Any]]) -> list[str]:
        metrics = event.get("trigger_metrics") or event.get("metrics") or []
        if isinstance(metrics, str):
            metrics = [item.strip() for item in metrics.replace("/", ",").split(",") if item.strip()]
        output = [str(metric).upper() for metric in metrics if str(metric).strip()]
        output.extend(str(item.get("metric")).upper() for item in evidence if item.get("metric"))
        return list(dict.fromkeys(output))

    @staticmethod
    def _top_evidence_ids(evidence: list[dict[str, Any]]) -> list[str]:
        def key(item: dict[str, Any]) -> tuple[float, float]:
            return CopilotTaskContextService._float(item.get("exceedance_ratio")), CopilotTaskContextService._float(item.get("weight"))

        return [
            str(item.get("evidence_id"))
            for item in sorted(evidence, key=key, reverse=True)[:3]
            if item.get("evidence_id")
        ]

    @staticmethod
    def _member_stations(event: Mapping[str, Any]) -> list[str]:
        members = event.get("member_stations") or event.get("support_stations") or event.get("supporting_stations") or event.get("stations") or []
        if isinstance(members, str):
            members = [item.strip() for item in members.replace("/", ",").split(",") if item.strip()]
        if not isinstance(members, Sequence) or isinstance(members, (str, bytes)):
            return []
        return list(dict.fromkeys(str(item).strip() for item in members if str(item).strip()))

    @staticmethod
    def _is_regional_event(event: Mapping[str, Any]) -> bool:
        event_type = str(event.get("event_type") or event.get("type") or "")
        return event_type == "regional_event" or bool(CopilotTaskContextService._member_stations(event))

    @staticmethod
    def _selected_event(event: Any) -> dict[str, Any] | None:
        data = CopilotTaskContextService._as_mapping(event)
        if not data:
            return None
        default_type = "regional_event" if CopilotTaskContextService._is_regional_event(data) else "station_event"
        return CopilotTaskContextService()._normalize_event(data, default_type)

    @staticmethod
    def _coerce_event_list(value: Any) -> list[Mapping[str, Any]]:
        if value is None:
            return []
        if isinstance(value, Mapping):
            return [value]
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            return [CopilotTaskContextService._as_mapping(item) for item in value if CopilotTaskContextService._as_mapping(item)]
        return []

    @staticmethod
    def _as_mapping(value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, Mapping):
            return dict(value)
        if is_dataclass(value):
            return asdict(value)
        if hasattr(value, "model_dump"):
            try:
                dumped = value.model_dump(mode="json")
                return dict(dumped) if isinstance(dumped, Mapping) else {}
            except Exception:
                return {}
        if hasattr(value, "__dict__"):
            return {key: val for key, val in vars(value).items() if not key.startswith("_")}
        return {}

    @staticmethod
    def _time_range(event: Mapping[str, Any]) -> str:
        start = event.get("start_time") or event.get("start_at") or event.get("start") or ""
        end = event.get("end_time") or event.get("end_at") or event.get("end") or ""
        return f"{start}—{end}" if start or end else ""

    @staticmethod
    def _safe_getattr(obj: Any, name: str, default: Any = None) -> Any:
        try:
            return getattr(obj, name, default)
        except Exception:
            return default

    @staticmethod
    def _safe_text(widget: Any) -> str | None:
        if widget is None or not hasattr(widget, "text"):
            return None
        try:
            return str(widget.text())
        except Exception:
            return None

    @staticmethod
    def _count_obs_files(files: Any) -> int | None:
        items = CopilotTaskContextService._coerce_event_list(files)
        if not items:
            return CopilotTaskContextService._len(files)
        count = 0
        for item in items:
            text = " ".join(str(item.get(key) or "") for key in ("file_type", "type", "name", "filename", "path")).upper()
            if "OBS" in text or text.endswith(".O") or ".OBS" in text:
                count += 1
        return count if count else len(items)

    @staticmethod
    def _len(value: Any) -> int | None:
        try:
            return len(value) if value is not None else None
        except Exception:
            return None

    @staticmethod
    def _first_int(*values: Any) -> int | None:
        for value in values:
            if value is None:
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _float(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()
