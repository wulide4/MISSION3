from __future__ import annotations

from typing import Any


RISK_RANK = {"高风险": 3, "high": 3, "中风险": 2, "medium": 2, "低风险": 1, "low": 1}


class StationTimelineService:
    """Build read-only station and regional disturbance timelines.

    The service consumes already available event/evidence dictionaries.  It
    never queries SQLite, runs algorithms, mutates events, or creates new
    disturbance facts.
    """

    def build_station_timeline(
        self,
        task_summary: dict[str, Any] | None,
        station_events: list[dict[str, Any]] | None,
        regional_events: list[dict[str, Any]] | None = None,
        evidence_packages: dict[str, Any] | None = None,
        ui_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        task = dict(task_summary or {})
        ui_context = ui_context or {}
        evidence_packages = evidence_packages or {}
        station_events = [dict(item) for item in (station_events or []) if isinstance(item, dict)]
        regional_events = [dict(item) for item in (regional_events or []) if isinstance(item, dict)]
        task_name = str(task.get("name") or task.get("task_name") or (ui_context.get("task") or {}).get("name") or "当前任务")
        limitations: list[str] = [
            "时间线基于已识别事件和 Evidence Package，不代表连续空间扰动边界。",
            "推荐顺序仅用于复核查看，不改变风险等级。",
        ]
        if not station_events and not regional_events:
            selected = ui_context.get("selected_object") or {}
            if selected:
                if str(selected.get("type") or selected.get("event_type") or "") == "regional_event":
                    regional_events = [dict(selected)]
                else:
                    station_events = [dict(selected)]
                limitations.append("当前只获取到选中事件，可说明该事件涉及站点，但无法列出全任务时间线。")
            else:
                return {
                    "task_name": task_name,
                    "summary": "当前未获取到任务事件列表，无法生成站点扰动时间线。",
                    "station_timelines": [],
                    "regional_windows": [],
                    "recommended_checks": [],
                    "limitations": ["当前未获取到任务事件列表，无法生成站点扰动时间线。"],
                    "references": [],
                }

        station_map: dict[str, dict[str, Any]] = {}
        regional_windows: list[dict[str, Any]] = []
        references: list[dict[str, str]] = []

        for event in station_events:
            station = self._station(event)
            if not station:
                limitations.append("部分站点事件缺少 station 字段，已跳过该事件。")
                continue
            window = self._event_window(event, "station_event", evidence_packages)
            station_map.setdefault(station, self._station_bucket(station))["time_windows"].append(window)
            for evidence_id in window.get("top_evidence_ids") or []:
                references.append({"type": "EV", "id": evidence_id, "title": "站点事件证据"})

        for event in regional_events:
            members = self._member_stations(event)
            if not members:
                limitations.append("部分区域事件缺少成员站点字段，无法展开到站点时间线。")
            regional = self._regional_window(event, evidence_packages)
            regional_windows.append(regional)
            for station in members:
                bucket = station_map.setdefault(station, self._station_bucket(station))
                window = self._event_window(event, "regional_event_member", evidence_packages)
                window["note"] = "该站点参与区域事件。"
                bucket["time_windows"].append(window)
            for evidence_id in regional.get("top_evidence_ids") or []:
                references.append({"type": "EV", "id": evidence_id, "title": "区域事件证据"})

        for bucket in station_map.values():
            bucket["time_windows"].sort(key=lambda item: str(item.get("start_time") or ""))
            bucket["event_count"] = len(bucket["time_windows"])
            bucket["risk_levels"] = list(dict.fromkeys(str(item.get("risk_level") or "未知") for item in bucket["time_windows"]))
            bucket["participates_regional"] = any(item.get("event_type") == "regional_event_member" for item in bucket["time_windows"])

        station_timelines = sorted(
            station_map.values(),
            key=lambda item: (
                -int(bool(item.get("participates_regional"))),
                -int(item.get("event_count") or 0),
                -max((RISK_RANK.get(str(risk), 0) for risk in item.get("risk_levels") or []), default=0),
                str(item.get("station") or ""),
            ),
        )
        regional_windows.sort(key=lambda item: str(item.get("start_time") or ""))

        summary = self._summary(task_name, station_timelines, regional_windows)
        return {
            "task_name": task_name,
            "summary": summary,
            "station_timelines": station_timelines,
            "regional_windows": regional_windows,
            "recommended_checks": self._recommended_checks(bool(regional_windows)),
            "limitations": list(dict.fromkeys(limitations)),
            "references": self._dedupe_refs(references),
        }

    def _summary(self, task_name: str, stations: list[dict[str, Any]], regional: list[dict[str, Any]]) -> str:
        if regional:
            first = regional[0]
            members = "、".join(first.get("member_stations") or []) or "多个成员站点"
            return (
                f"{task_name} 的扰动时间线中，区域事件优先关注 {first.get('start_time')}—{first.get('end_time')} "
                f"时段，成员站点包括 {members}。"
            )
        if stations:
            names = "、".join(str(item.get("station")) for item in stations[:3])
            return f"{task_name} 暂未形成区域事件，可优先查看 {names} 等站点级关注事件的时间窗。"
        return f"{task_name} 当前暂无可汇总的扰动时间线。"

    @staticmethod
    def _station_bucket(station: str) -> dict[str, Any]:
        return {
            "station": station,
            "event_count": 0,
            "risk_levels": [],
            "time_windows": [],
            "participates_regional": False,
        }

    def _event_window(self, event: dict[str, Any], event_type: str, packages: dict[str, Any]) -> dict[str, Any]:
        evidence = self._evidence_for_event(event, packages)
        return {
            "start_time": self._short_time(event.get("start_time") or event.get("start_at") or event.get("start")),
            "end_time": self._short_time(event.get("end_time") or event.get("end_at") or event.get("end")),
            "event_type": event_type,
            "risk_level": event.get("risk_level") or event.get("risk") or "未知",
            "confidence": self._confidence(event.get("confidence") or event.get("confidence_score")),
            "trigger_metrics": self._trigger_metrics(event, evidence),
            "top_evidence_ids": self._top_evidence_ids(evidence),
            "note": "站点级关注事件。" if event_type == "station_event" else "该站点参与区域事件。",
        }

    def _regional_window(self, event: dict[str, Any], packages: dict[str, Any]) -> dict[str, Any]:
        evidence = self._evidence_for_event(event, packages)
        return {
            "start_time": self._short_time(event.get("start_time") or event.get("start_at") or event.get("start")),
            "end_time": self._short_time(event.get("end_time") or event.get("end_at") or event.get("end")),
            "member_stations": self._member_stations(event),
            "risk_level": event.get("risk_level") or event.get("risk") or "未知",
            "confidence": self._confidence(event.get("confidence") or event.get("confidence_score")),
            "top_evidence_ids": self._top_evidence_ids(evidence),
        }

    @staticmethod
    def _station(event: dict[str, Any]) -> str:
        return str(event.get("station") or event.get("station_code") or event.get("station_id") or "").strip()

    @staticmethod
    def _member_stations(event: dict[str, Any]) -> list[str]:
        members = event.get("member_stations") or event.get("support_stations") or event.get("stations") or []
        if isinstance(members, str):
            members = [item.strip() for item in members.replace("/", ",").split(",") if item.strip()]
        if not isinstance(members, list):
            return []
        return [str(item) for item in members if str(item).strip()]

    @staticmethod
    def _evidence_for_event(event: dict[str, Any], packages: dict[str, Any]) -> list[dict[str, Any]]:
        evidence = event.get("evidence") or event.get("evidence_items") or []
        if not evidence:
            keys = [
                event.get("event_id"),
                event.get("id"),
                event.get("label"),
                StationTimelineService._time_range(event),
                "selected",
            ]
            for key in keys:
                if key is not None and str(key) in packages and isinstance(packages[str(key)], dict):
                    package = packages[str(key)]
                    evidence = package.get("evidence") or package.get("evidence_items") or []
                    break
            if not evidence and len(packages) == 1:
                package = next(iter(packages.values()))
                if isinstance(package, dict):
                    evidence = package.get("evidence") or package.get("evidence_items") or []
        return [dict(item) for item in evidence if isinstance(item, dict)]

    @staticmethod
    def _trigger_metrics(event: dict[str, Any], evidence: list[dict[str, Any]]) -> list[str]:
        metrics = event.get("trigger_metrics") or event.get("metrics") or []
        if isinstance(metrics, str):
            metrics = [item.strip() for item in metrics.replace("/", ",").split(",") if item.strip()]
        output = [StationTimelineService._metric_label(str(metric)) for metric in metrics if metric]
        output.extend(StationTimelineService._metric_label(str(item.get("metric"))) for item in evidence if item.get("metric"))
        return list(dict.fromkeys(output)) or ["证据字段不足"]

    @staticmethod
    def _top_evidence_ids(evidence: list[dict[str, Any]]) -> list[str]:
        def key(item: dict[str, Any]) -> tuple[float, float]:
            return StationTimelineService._float(item.get("exceedance_ratio") or item.get("exceedance")), StationTimelineService._float(item.get("weight"))

        return [
            str(item.get("evidence_id"))
            for item in sorted(evidence, key=key, reverse=True)[:3]
            if item.get("evidence_id")
        ]

    @staticmethod
    def _recommended_checks(has_regional: bool) -> list[dict[str, Any]]:
        checks = [
            {"label": "查看优先事件证据表", "action_id": "workspace.evidence.open_table", "permission_level": "L1"},
            {"label": "查看成员站点指标曲线", "action_id": "workspace.evidence.open_chart", "permission_level": "L1"},
            {"label": "查看 Evidence Package", "action_id": "workspace.evidence.open_package", "permission_level": "L1"},
        ]
        if has_regional:
            checks.append(
                {
                    "label": "切换 DIXSG 图层辅助查看",
                    "action_id": "workspace.layer.switch",
                    "permission_level": "L1",
                    "params": {"target_layer": "dixsg_grid"},
                }
            )
        return checks

    @staticmethod
    def _time_range(event: dict[str, Any]) -> str:
        start = StationTimelineService._short_time(event.get("start_time") or event.get("start_at") or event.get("start"))
        end = StationTimelineService._short_time(event.get("end_time") or event.get("end_at") or event.get("end"))
        if start or end:
            return f"{start}—{end}"
        return str(event.get("time_range") or event.get("label") or "")

    @staticmethod
    def _short_time(value: Any) -> str:
        text = str(value or "")
        if "T" in text:
            text = text.split("T", 1)[1]
        return text[:5] if len(text) >= 5 else text

    @staticmethod
    def _confidence(value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, str) and value.strip().endswith("%"):
            try:
                return float(value.strip()[:-1]) / 100.0
            except ValueError:
                return None
        try:
            raw = float(value)
        except (TypeError, ValueError):
            return None
        return raw / 100.0 if raw > 1 else raw

    @staticmethod
    def _float(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _metric_label(metric: str) -> str:
        return "S4C（SNR 波动代理）" if metric.upper() == "S4C" else metric.upper()

    @staticmethod
    def _dedupe_refs(refs: list[dict[str, str]]) -> list[dict[str, str]]:
        seen: set[tuple[str, str]] = set()
        output: list[dict[str, str]] = []
        for ref in refs:
            key = (str(ref.get("type") or ""), str(ref.get("id") or ""))
            if not key[1] or key in seen:
                continue
            seen.add(key)
            output.append(ref)
        return output
