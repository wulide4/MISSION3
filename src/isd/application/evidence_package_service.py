from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from statistics import mean
from typing import Any

import numpy as np

from isd.application import channels
from isd.application.command_bus import CommandBus


RISK_LABELS = {
    "NORMAL": "正常",
    "LOW": "低风险",
    "MEDIUM": "中风险",
    "HIGH": "高风险",
    "SEVERE": "严重风险",
}

METRIC_LABELS = {
    "S4C": "S4C（SNR 波动代理）",
    "SIGMA_PHI": "σφ（增强指标）",
    "SIGMA_PHI_F": "σφ（增强指标）",
}

SUPPORTED_PACKAGE_TYPES = {"task", "event"}
UNSUPPORTED_IMPACT_PATTERNS = ("定位误差 0", "定位误差：", "定位失败", "固定失败", "厘米", "cm", "m")


@dataclass
class EvidencePackageService:
    """Build deterministic, read-only evidence packages.

    The service only reads existing application channels. It does not query
    SQLite directly, does not mutate result files, and does not run algorithms.
    """

    bus: CommandBus

    def build_task_package(
        self,
        project_id: str,
        task_id: str | None = None,
        *,
        include_internal_refs: bool = False,
    ) -> dict[str, Any]:
        context = self._load_context(project_id, task_id)
        project = context["project"]
        task = context["task"]
        results = context["results"]
        station_events = context["station_events"]
        regional_events = context["regional_events"]
        stations = context["stations"]
        files = context["files"]

        station_count = len(stations)
        obs_file_count = self._count_obs_files(files)
        risk_levels = [
            self._event_risk(event) for event in [*station_events, *regional_events] if self._event_risk(event)
        ]
        highest_risk = self._highest_risk_label(risk_levels)
        confidences = [
            self._event_confidence(event) for event in [*station_events, *regional_events]
            if self._event_confidence(event) is not None
        ]
        available_layers = self._spatial_layer_summary(project_id, results, stations, files)

        package = {
            "schema_version": "1.0",
            "package_type": "task",
            "task": {
                "task_name": self._task_display_name(project, task),
                "analysis_status": self._status_label(task.get("status")),
                "station_count": station_count,
                "data_file_count": len(files),
                "obs_file_count": obs_file_count,
                "result_count": len(results),
                "time_range": self._task_time_range(task),
            },
            "data_overview": {
                "stations": station_count,
                "obs_files": obs_file_count,
                "systems": self._unique_systems(stations, task),
                "available_metrics": self._unique_metrics(results, task),
                "data_limitations": self._task_limitations(results),
            },
            "result_overview": {
                "station_event_count": len(station_events),
                "regional_event_count": len(regional_events),
                "highest_risk": highest_risk,
                "average_confidence": self._round_or_none(mean(confidences) if confidences else None, 3),
                "conclusion": self._task_conclusion(station_events, regional_events),
            },
            "station_event_summary": self._event_summary_rows(station_events, "station_event", limit=10),
            "regional_event_summary": self._event_summary_rows(regional_events, "regional_event", limit=10),
            "spatial_layer_availability": available_layers,
            "report_suggestions": self._report_suggestions(station_events, regional_events, results),
            "limitations": self._common_limitations(results, has_regional=bool(regional_events)),
            "provenance": self._provenance(include_internal_refs, project_id, task.get("id")),
        }
        return package

    def build_event_package(
        self,
        project_id: str,
        event_id: str,
        event_type: str,
        *,
        task_id: str | None = None,
        include_internal_refs: bool = False,
    ) -> dict[str, Any]:
        event_type = self._normalize_event_type(event_type)
        context = self._load_context(project_id, task_id)
        project = context["project"]
        task = context["task"]
        results = context["results"]
        stations = context["stations"]
        files = context["files"]
        regional_events = context["regional_events"]

        if event_type == "station_event":
            event, evidence = self._load_station_event(event_id)
            regional_support_note = self._station_regional_support(event, regional_events)
            member_events: list[dict[str, Any]] = []
        else:
            event = self._find_event(context["regional_events"], event_id)
            member_events = self._load_member_events(event)
            evidence = self._collect_member_evidence(member_events)
            regional_support_note = f"{len(event.get('station_ids') or [])} 个站点参与区域融合。"

        evidence_rows = self._evidence_rows(evidence, results, member_events, event)
        series_summary = self._metric_series_summary(
            project_id=project_id,
            event=event,
            evidence=evidence,
            results=results,
        )
        impact = self._observation_impact(event_type, event, series_summary, evidence_rows)
        spatial_context = {
            "available_layers": [
                layer["name"] for layer in self._spatial_layer_summary(project_id, results, stations, files)
                if layer.get("available")
            ],
            "selected_layer_notes": [],
            "regional_support_area": (
                "区域事件范围为多站支持范围，不代表精确扰动边界。"
                if event_type == "regional_event"
                else "站点事件为单站结果层面的关注事件，未形成独立区域范围。"
            ),
        }

        package = {
            "schema_version": "1.0",
            "package_type": "event",
            "task": {
                "task_name": self._task_display_name(project, task),
                "analysis_status": self._status_label(task.get("status")),
                "station_count": len(stations),
                "obs_file_count": self._count_obs_files(files),
                "result_count": len(results),
                "time_range": self._task_time_range(task),
            },
            "event": {
                "event_type": event_type,
                "risk_level": self._risk_label(self._event_risk(event)),
                "confidence": self._event_confidence(event),
                "start_time": self._short_time(event.get("start_at")),
                "end_time": self._short_time(event.get("end_at")),
                "stations": self._event_stations(event),
                "trigger_metrics": self._event_metrics(event, evidence),
            },
            "deterministic_conclusion": {
                "summary": self._event_conclusion(event_type, event),
                "regional_support": regional_support_note,
                "decision_source": "确定性规则与证据链",
            },
            "evidence": evidence_rows,
            "metric_series_summary": series_summary,
            "observation_impact": impact,
            "spatial_context": spatial_context,
            "limitations": self._event_limitations(results, event_type, evidence_rows),
            "provenance": self._provenance(
                include_internal_refs,
                project_id,
                task.get("id"),
                event_id=event_id,
                event_type=event_type,
            ),
        }
        return package

    def validate_evidence_package(self, package: dict[str, Any]) -> list[str]:
        issues: list[str] = []
        if not package.get("schema_version"):
            issues.append("缺少 schema_version。")
        if package.get("package_type") not in SUPPORTED_PACKAGE_TYPES:
            issues.append("package_type 必须为 task 或 event。")
        if not isinstance(package.get("task"), dict):
            issues.append("缺少 task 对象。")
        if not isinstance(package.get("provenance"), dict):
            issues.append("缺少 provenance 对象。")

        if package.get("package_type") == "event":
            event = package.get("event")
            if not isinstance(event, dict):
                issues.append("事件包缺少 event 对象。")
            else:
                if not event.get("risk_level"):
                    issues.append("事件包缺少 risk_level。")
                if event.get("event_type") not in {"station_event", "regional_event"}:
                    issues.append("event_type 必须为 station_event 或 regional_event。")

        evidence = package.get("evidence") or []
        if evidence and not isinstance(evidence, list):
            issues.append("evidence 必须为列表。")
            evidence = []
        evidence_ids = [item.get("evidence_id") for item in evidence if isinstance(item, dict)]
        if len(evidence_ids) != len(set(evidence_ids)):
            issues.append("evidence_id 必须在包内唯一。")
        for item in evidence:
            if not isinstance(item, dict):
                issues.append("evidence 中存在非对象条目。")
                continue
            for key in ("metric", "station", "source"):
                if key not in item:
                    issues.append(f"证据 {item.get('evidence_id', '未知')} 缺少 {key}。")
            for key in ("peak", "threshold", "exceedance_ratio"):
                value = item.get(key)
                if value is not None and not isinstance(value, (int, float)):
                    issues.append(f"证据 {item.get('evidence_id', '未知')} 的 {key} 类型不正确。")

        text = self._flatten_text(package)
        has_s4c = "S4C" in text
        limitations_text = "；".join(str(item) for item in package.get("limitations") or [])
        if has_s4c and "代理" not in limitations_text:
            issues.append("包内出现 S4C，但 limitations 未说明 S4C 为代理指标。")

        observation_text = self._flatten_text(package.get("observation_impact") or {})
        for pattern in UNSUPPORTED_IMPACT_PATTERNS:
            if pattern in observation_text:
                issues.append(f"observation_impact 含不支持的确定性定位/观测结论：{pattern}")
                break

        spatial_text = self._flatten_text(package.get("spatial_context") or {})
        if "精确扰动边界" in spatial_text and "不代表精确扰动边界" not in spatial_text:
            issues.append("spatial_context 不得宣称精确扰动边界。")
        return issues

    def _load_context(self, project_id: str, task_id: str | None) -> dict[str, Any]:
        project = self._data(channels.PROJECT_OPEN, {"projectId": project_id}) or {}
        stations = self._list(channels.PROJECT_GET_STATIONS, {"projectId": project_id})
        files = self._list(channels.PROJECT_GET_FILES, {"projectId": project_id})
        tasks = self._list(channels.TASK_LIST, {"projectId": project_id})
        task = self._select_task(tasks, task_id)
        selected_task_id = task.get("id")
        result_payload = {"projectId": project_id}
        event_payload = {"projectId": project_id}
        if selected_task_id:
            result_payload["taskId"] = selected_task_id
            event_payload["taskId"] = selected_task_id
        results = self._list(channels.RESULT_LIST, result_payload)
        station_events = self._list(channels.RISK_EVENT_LIST, event_payload)
        regional_events = self._list(channels.REGIONAL_EVENT_LIST, event_payload)
        return {
            "project": project,
            "stations": stations,
            "files": files,
            "tasks": tasks,
            "task": task,
            "results": results,
            "station_events": station_events,
            "regional_events": regional_events,
        }

    def _data(self, channel: str, payload: dict[str, Any]) -> Any:
        response = self.bus.dispatch(channel, payload)
        return response.data if response and response.success else None

    def _list(self, channel: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        data = self._data(channel, payload)
        return data if isinstance(data, list) else []

    @staticmethod
    def _select_task(tasks: list[dict[str, Any]], task_id: str | None) -> dict[str, Any]:
        if task_id:
            for task in tasks:
                if task.get("id") == task_id:
                    return task
        if not tasks:
            return {}
        return sorted(tasks, key=lambda item: item.get("finished_at") or item.get("created_at") or "")[-1]

    @staticmethod
    def _normalize_event_type(event_type: str) -> str:
        value = str(event_type or "").strip()
        if value in {"station", "station_event", "risk_event"}:
            return "station_event"
        if value in {"regional", "regional_event", "region"}:
            return "regional_event"
        raise ValueError("event_type must be station_event or regional_event")

    def _load_station_event(self, event_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        detail = self._data(channels.RISK_EVENT_GET, {"eventId": event_id}) or {}
        return detail.get("event") or {}, detail.get("evidence") or []

    def _load_member_events(self, regional_event: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for event_id in regional_event.get("member_event_ids") or []:
            event, evidence = self._load_station_event(event_id)
            if event:
                event["_evidence"] = evidence
                out.append(event)
        return out

    @staticmethod
    def _collect_member_evidence(member_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for event in member_events:
            for item in event.get("_evidence") or []:
                copy = dict(item)
                copy.setdefault("station_id", event.get("station_id"))
                rows.append(copy)
        return rows

    @staticmethod
    def _find_event(events: list[dict[str, Any]], event_id: str) -> dict[str, Any]:
        for event in events:
            if event.get("id") == event_id:
                return event
        raise ValueError(f"Event not found: {event_id}")

    def _evidence_rows(
        self,
        evidence: list[dict[str, Any]],
        results: list[dict[str, Any]],
        member_events: list[dict[str, Any]],
        event: dict[str, Any],
    ) -> list[dict[str, Any]]:
        result_by_id = {result.get("id"): result for result in results}
        station_by_event = {member.get("id"): member.get("station_id") for member in member_events}
        out: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        for raw in evidence:
            metric = self._metric_value(raw.get("metric"))
            result = result_by_id.get(raw.get("result_id")) or {}
            station = raw.get("station_id") or result.get("station_id") or station_by_event.get(raw.get("event_id"))
            station = station or event.get("station_id") or "区域"
            key = (metric, station, str(raw.get("result_id") or ""))
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "evidence_id": f"EV-{len(out) + 1:03d}",
                    "metric": metric,
                    "metric_label": self._metric_label(metric),
                    "station": station,
                    "peak": self._round_or_none(raw.get("peak_value")),
                    "threshold": self._round_or_none(raw.get("threshold")),
                    "exceedance_ratio": self._round_or_none(raw.get("exceedance_ratio")),
                    "weight": self._round_or_none(raw.get("weight")),
                    "source": "risk_evidence",
                    "s4c_proxy": metric == "S4C",
                }
            )
        return out

    def _metric_series_summary(
        self,
        *,
        project_id: str,
        event: dict[str, Any],
        evidence: list[dict[str, Any]],
        results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        result_by_id = {result.get("id"): result for result in results}
        out: list[dict[str, Any]] = []
        for raw in evidence[:8]:
            result = result_by_id.get(raw.get("result_id"))
            if not result:
                continue
            metric = self._metric_value(result.get("metric") or raw.get("metric"))
            station = result.get("station_id") or raw.get("station_id") or event.get("station_id")
            series = self._data(
                channels.RESULT_GET_SERIES,
                {"projectId": project_id, "resultId": result.get("id")},
            )
            stats = self._summarize_series(series, event, result)
            if stats is None:
                stats = self._stats_fallback(result)
                stats["degraded_note"] = "当前事件暂无可计算的事件窗口指标序列，已使用全日统计摘要。"
            out.append(
                {
                    "metric": metric,
                    "metric_label": self._metric_label(metric),
                    "station": station,
                    "window": "event",
                    **stats,
                }
            )
        return out

    def _summarize_series(
        self,
        series: dict[str, Any] | None,
        event: dict[str, Any],
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not series or "values" not in series:
            return None
        values = np.asarray(series.get("values"), dtype=float)
        if values.size == 0:
            return None
        if values.ndim == 1:
            values = values.reshape((-1, 1))
        event_mask = self._event_mask(series, event)
        if event_mask is None or not event_mask.any():
            event_values = values
            note = "当前结果时间索引无法可靠映射到事件窗口，已显示全日统计摘要。"
        else:
            event_values = values[event_mask]
            note = None
        finite = np.isfinite(event_values)
        finite_values = event_values[finite]
        total = int(event_values.size)
        valid = int(finite.sum())
        if valid == 0:
            return None
        effective_satellites = float(np.nanmean(np.sum(finite, axis=1))) if event_values.ndim == 2 else None
        summary = {
            "p95": self._round_or_none(float(np.nanpercentile(finite_values, 95))),
            "max": self._round_or_none(float(np.nanmax(finite_values))),
            "mean": self._round_or_none(float(np.nanmean(finite_values))),
            "result_missing_ratio": self._round_or_none(1.0 - valid / total if total else None, 4),
            "valid_samples": valid,
            "effective_metric_satellites": self._round_or_none(effective_satellites, 2),
        }
        threshold = self._threshold_for_metric(self._metric_value(result.get("metric")))
        if threshold is not None:
            summary["threshold"] = threshold
            summary["exceedance_ratio"] = self._round_or_none(summary["max"] / threshold if summary["max"] else None)
        if note:
            summary["degraded_note"] = note
        return summary

    @staticmethod
    def _event_mask(series: dict[str, Any], event: dict[str, Any]) -> np.ndarray | None:
        values = np.asarray(series.get("values"), dtype=float)
        length = values.shape[0] if values.ndim > 0 else 0
        if length <= 0:
            return None
        start_epoch = event.get("start_epoch")
        end_epoch = event.get("end_epoch")
        if isinstance(start_epoch, (int, float)) and isinstance(end_epoch, (int, float)):
            start = max(0, int(start_epoch))
            end = min(length - 1, int(end_epoch))
            if end >= start:
                mask = np.zeros(length, dtype=bool)
                mask[start : end + 1] = True
                return mask
        start_at = EvidencePackageService._parse_dt(event.get("start_at"))
        end_at = EvidencePackageService._parse_dt(event.get("end_at"))
        if start_at is None or end_at is None:
            return None
        time_axis = np.asarray(series.get("time") or [], dtype=float)
        if time_axis.shape[0] != length:
            return None
        start_day = datetime(start_at.year, start_at.month, start_at.day, tzinfo=timezone.utc)
        start_seconds = (start_at - start_day).total_seconds()
        end_seconds = (end_at - start_day).total_seconds()
        return (time_axis >= start_seconds) & (time_axis <= end_seconds)

    @staticmethod
    def _stats_fallback(result: dict[str, Any]) -> dict[str, Any]:
        stats = result.get("stats") or {}
        return {
            "p95": EvidencePackageService._round_or_none(stats.get("p95")),
            "max": EvidencePackageService._round_or_none(stats.get("max")),
            "mean": EvidencePackageService._round_or_none(stats.get("mean")),
            "result_missing_ratio": EvidencePackageService._round_or_none(stats.get("missing_ratio"), 4),
            "valid_samples": None,
            "effective_metric_satellites": None,
        }

    def _observation_impact(
        self,
        event_type: str,
        event: dict[str, Any],
        series_summary: list[dict[str, Any]],
        evidence_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        missing = [row.get("result_missing_ratio") for row in series_summary if row.get("result_missing_ratio") is not None]
        samples = [row.get("valid_samples") for row in series_summary if isinstance(row.get("valid_samples"), int)]
        satellites = [
            row.get("effective_metric_satellites")
            for row in series_summary
            if row.get("effective_metric_satellites") is not None
        ]
        strongest = self._strongest_trigger_text(evidence_rows)
        if event_type == "regional_event":
            stations = event.get("station_ids") or []
            return {
                "scope": "指标结果层面",
                "supporting_stations": stations,
                "result_missing_ratio": self._percent(mean(missing)) if missing else "—",
                "valid_samples": int(sum(samples)) if samples else None,
                "effective_metric_satellites": self._round_or_none(mean(satellites), 2) if satellites else None,
                "trigger_strength": strongest,
                "statement": (
                    "该结果反映指标结果层面的多站支持与扰动风险，不等同于定位误差。"
                    "建议对该区域和时段内的 CORS 站网观测质量进行复核。"
                ),
            }
        return {
            "scope": "指标结果层面",
            "result_missing_ratio": self._percent(mean(missing)) if missing else "—",
            "valid_samples": int(sum(samples)) if samples else None,
            "effective_metric_satellites": self._round_or_none(mean(satellites), 2) if satellites else None,
            "trigger_strength": strongest,
            "statement": (
                "该结果反映指标结果层面的观测支持与扰动风险，不等同于定位误差。"
                "建议对该时段内的高精度 GNSS 作业数据进行质量复核。"
            ),
        }

    @staticmethod
    def _strongest_trigger_text(evidence_rows: list[dict[str, Any]]) -> str:
        rows = [row for row in evidence_rows if row.get("exceedance_ratio") is not None]
        if not rows:
            return "暂无可量化超阈倍数"
        rows = sorted(rows, key=lambda item: item.get("exceedance_ratio") or 0, reverse=True)[:3]
        return "，".join(
            f"{row.get('metric_label') or row.get('metric')} 超阈 {row.get('exceedance_ratio')} 倍"
            for row in rows
        )

    def _spatial_layer_summary(
        self,
        project_id: str,
        results: list[dict[str, Any]],
        stations: list[dict[str, Any]],
        files: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        metrics = {self._metric_value(result.get("metric")) for result in results}
        return [
            {
                "layer_id": "station_distribution",
                "name": "测站分布",
                "available": bool(stations),
                "reason": None if stations else "当前任务暂无测站坐标。",
            },
            {
                "layer_id": "station_event_risk",
                "name": "站点事件风险",
                "available": True,
                "reason": None,
            },
            {
                "layer_id": "roti_station_stat",
                "name": "ROTI 测站统计",
                "available": "ROTI" in metrics,
                "reason": None if "ROTI" in metrics else "当前任务暂无 ROTI 结果。",
            },
            {
                "layer_id": "dixsg_grid",
                "name": "DIXSG 网格",
                "available": self._has_grid(project_id, results),
                "reason": None if self._has_grid(project_id, results) else "当前任务未保存 DIXSG 网格结果。",
            },
            {
                "layer_id": "ipp_points",
                "name": "IPP 覆盖点",
                "available": self._has_ipp(project_id, results),
                "reason": None if self._has_ipp(project_id, results) else "当前任务未保存 IPP 轨迹数据。",
            },
            {
                "layer_id": "observation_support",
                "name": "观测支持度",
                "available": bool(stations and self._count_obs_files(files)),
                "reason": None if stations and self._count_obs_files(files) else "缺少测站或 OBS 文件信息。",
            },
        ]

    def _has_grid(self, project_id: str, results: list[dict[str, Any]]) -> bool:
        for result in results:
            if self._metric_value(result.get("metric")) != "DIXSG":
                continue
            data = self._data(channels.RESULT_GET_GRID, {"projectId": project_id, "resultId": result.get("id")})
            if isinstance(data, dict) and data.get("grid") is not None:
                return True
        return False

    def _has_ipp(self, project_id: str, results: list[dict[str, Any]]) -> bool:
        checked = 0
        for result in results:
            if checked >= 8:
                return False
            checked += 1
            data = self._data(channels.RESULT_GET_SERIES, {"projectId": project_id, "resultId": result.get("id")})
            if isinstance(data, dict) and data.get("ipp_b") is not None and data.get("ipp_l") is not None:
                return True
        return False

    @staticmethod
    def _count_obs_files(files: list[dict[str, Any]]) -> int:
        return sum(1 for file in files if str(file.get("kind") or "").upper() == "OBS")

    @staticmethod
    def _metric_value(value: Any) -> str:
        if value is None:
            return ""
        return str(value).split(".")[-1]

    @staticmethod
    def _metric_label(metric: str) -> str:
        return METRIC_LABELS.get(metric, metric)

    @staticmethod
    def _risk_label(value: Any) -> str:
        raw = str(value or "").split(".")[-1]
        return RISK_LABELS.get(raw, raw or "未知")

    @staticmethod
    def _status_label(value: Any) -> str:
        raw = str(value or "").split(".")[-1]
        return {
            "DRAFT": "待配置",
            "PENDING": "等待中",
            "RUNNING": "运行中",
            "COMPLETED": "已完成",
            "FAILED": "异常",
            "CANCELED": "已取消",
        }.get(raw, raw or "未知")

    @staticmethod
    def _event_risk(event: dict[str, Any]) -> str | None:
        if "risk_level" in event:
            return event.get("risk_level")
        assessment = event.get("assessment") or {}
        return assessment.get("risk_level")

    @staticmethod
    def _event_confidence(event: dict[str, Any]) -> float | None:
        if event.get("confidence_score") is not None:
            return EvidencePackageService._round_or_none(event.get("confidence_score"), 3)
        assessment = event.get("assessment") or {}
        return EvidencePackageService._round_or_none(assessment.get("confidence_score"), 3)

    @staticmethod
    def _event_stations(event: dict[str, Any]) -> list[str]:
        if event.get("station_ids"):
            return [str(item) for item in event.get("station_ids") or []]
        station = event.get("station_id")
        return [str(station)] if station else []

    @staticmethod
    def _event_metrics(event: dict[str, Any], evidence: list[dict[str, Any]]) -> list[str]:
        metrics = [EvidencePackageService._metric_value(item) for item in event.get("triggered_metrics") or []]
        metrics.extend(EvidencePackageService._metric_value(item.get("metric")) for item in evidence)
        return list(dict.fromkeys(metric for metric in metrics if metric))

    @staticmethod
    def _highest_risk_label(risk_levels: list[str]) -> str:
        order = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}
        if not risk_levels:
            return "无"
        highest = max(risk_levels, key=lambda risk: order.get(str(risk), -1))
        return EvidencePackageService._risk_label(highest)

    @staticmethod
    def _short_time(value: str | None) -> str | None:
        dt = EvidencePackageService._parse_dt(value)
        return dt.strftime("%H:%M") if dt else None

    @staticmethod
    def _parse_dt(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _round_or_none(value: Any, digits: int = 4) -> float | None:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        if not isfinite(numeric):
            return None
        return round(numeric, digits)

    @staticmethod
    def _percent(value: float | None) -> str:
        if value is None:
            return "—"
        return f"{value:.0%}"

    @staticmethod
    def _threshold_for_metric(metric: str) -> float | None:
        return {"S4C": 0.25, "ROTI": 0.5, "IAATR": 0.2, "SIGMA_PHI_F": 0.5}.get(metric)

    @staticmethod
    def _task_display_name(project: dict[str, Any], task: dict[str, Any]) -> str:
        project_name = project.get("name") or "当前任务"
        task_name = task.get("name") or ""
        return task_name if task_name else project_name

    @staticmethod
    def _task_time_range(task: dict[str, Any]) -> str | None:
        config = task.get("config") or {}
        date_range = config.get("date_range") or {}
        start = date_range.get("start")
        end = date_range.get("end")
        if start and end and start != end:
            return f"{start}—{end}"
        return start or end

    @staticmethod
    def _unique_systems(stations: list[dict[str, Any]], task: dict[str, Any]) -> list[str]:
        config_systems = (task.get("config") or {}).get("systems") or []
        if config_systems:
            return list(dict.fromkeys(str(item) for item in config_systems))
        systems: list[str] = []
        for station in stations:
            systems.extend(str(item) for item in station.get("systems") or [])
        return list(dict.fromkeys(systems))

    @staticmethod
    def _unique_metrics(results: list[dict[str, Any]], task: dict[str, Any]) -> list[str]:
        metrics = [EvidencePackageService._metric_value(result.get("metric")) for result in results]
        if not metrics:
            metrics = [
                EvidencePackageService._metric_value(item)
                for item in (task.get("config") or {}).get("metrics") or []
            ]
        return list(dict.fromkeys(metric for metric in metrics if metric))

    @staticmethod
    def _task_limitations(results: list[dict[str, Any]]) -> list[str]:
        limitations = [
            "结果缺失率基于指标结果序列统计，不等同于原始观测缺失率。",
            "当前版本未接入定位解算结果，暂不量化定位误差。",
        ]
        if any(EvidencePackageService._metric_value(result.get("metric")) == "S4C" for result in results):
            limitations.append("S4C 为 SNR 波动代理指标，不等同于专业闪烁接收机输出的标准 S4。")
        return limitations

    @staticmethod
    def _common_limitations(results: list[dict[str, Any]], *, has_regional: bool) -> list[str]:
        limitations = EvidencePackageService._task_limitations(results)
        if has_regional:
            limitations.append("区域事件范围为多站支持范围，不代表精确扰动边界。")
        return limitations

    @staticmethod
    def _event_limitations(
        results: list[dict[str, Any]],
        event_type: str,
        evidence_rows: list[dict[str, Any]],
    ) -> list[str]:
        limitations = EvidencePackageService._common_limitations(results, has_regional=event_type == "regional_event")
        if any(row.get("metric") == "S4C" for row in evidence_rows):
            text = "S4C 为 SNR 波动代理指标，不等同于专业闪烁接收机输出的标准 S4。"
            if text not in limitations:
                limitations.append(text)
        return limitations

    @staticmethod
    def _task_conclusion(station_events: list[dict[str, Any]], regional_events: list[dict[str, Any]]) -> str:
        if regional_events:
            return f"发现 {len(regional_events)} 个区域级扰动事件，建议结合证据链与空间图层复核。"
        if station_events:
            return f"未形成区域级扰动，发现 {len(station_events)} 个站点级关注事件。"
        return "当前任务暂未识别到满足条件的扰动事件。"

    def _event_conclusion(self, event_type: str, event: dict[str, Any]) -> str:
        start = self._short_time(event.get("start_at")) or "未知时间"
        end = self._short_time(event.get("end_at")) or "未知时间"
        risk = self._risk_label(self._event_risk(event))
        if event_type == "regional_event":
            stations = "、".join(self._event_stations(event)) or "多个测站"
            return f"{stations} 在 {start}—{end} 检出{risk}区域电离层扰动关注事件。"
        station = event.get("station_id") or "该测站"
        return f"{station} 在 {start}—{end} 检出{risk}电离层扰动关注事件。"

    def _station_regional_support(self, event: dict[str, Any], regional_events: list[dict[str, Any]]) -> str:
        event_id = event.get("id")
        for regional in regional_events:
            if event_id in (regional.get("member_event_ids") or []):
                return "该站点事件已作为区域事件成员证据之一。"
        return "该站点事件尚未形成多站一致的区域扰动。"

    def _event_summary_rows(
        self, events: list[dict[str, Any]], event_type: str, *, limit: int
    ) -> list[dict[str, Any]]:
        rows = []
        for event in events[:limit]:
            rows.append(
                {
                    "event_type": event_type,
                    "risk_level": self._risk_label(self._event_risk(event)),
                    "confidence": self._event_confidence(event),
                    "start_time": self._short_time(event.get("start_at")),
                    "end_time": self._short_time(event.get("end_at")),
                    "stations": self._event_stations(event),
                    "trigger_metrics": self._event_metrics(event, []),
                }
            )
        return rows

    @staticmethod
    def _report_suggestions(
        station_events: list[dict[str, Any]],
        regional_events: list[dict[str, Any]],
        results: list[dict[str, Any]],
    ) -> list[str]:
        suggestions = ["报告应包含分析概况、数据质量摘要、风险事件摘要和关键证据摘要。"]
        if station_events:
            suggestions.append("站点级关注事件可用于展示事件详情、证据表、指标曲线与观测影响摘要。")
        if regional_events:
            suggestions.append("区域事件建议补充成员站点证据、空间图层说明和区域 CORS 站网复核建议。")
        if any(EvidencePackageService._metric_value(result.get("metric")) == "S4C" for result in results):
            suggestions.append("报告中需明确 S4C 为 SNR 波动代理指标。")
        return suggestions

    @staticmethod
    def _provenance(
        include_internal_refs: bool,
        project_id: str,
        task_id: str | None,
        *,
        event_id: str | None = None,
        event_type: str | None = None,
    ) -> dict[str, Any]:
        provenance: dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "rule_version": "rules-v1",
            "source": "ISD deterministic analysis",
        }
        if include_internal_refs:
            provenance["internal_refs"] = {
                "project_id": project_id,
                "task_id": task_id,
                "event_id": event_id,
                "event_type": event_type,
            }
        return provenance

    @staticmethod
    def _flatten_text(value: Any) -> str:
        if isinstance(value, dict):
            return " ".join(EvidencePackageService._flatten_text(v) for v in value.values())
        if isinstance(value, list):
            return " ".join(EvidencePackageService._flatten_text(v) for v in value)
        return str(value)
