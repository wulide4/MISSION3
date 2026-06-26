from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from isd.domain.task_brief import TaskBrief


PRIORITY_NOTE = "该分数仅用于推荐查看顺序，不改变风险等级、可信度、阈值或事件结论。"
DEFAULT_SAFE_REFS = ("SAFE-006", "SAFE-007", "SAFE-008", "SAFE-009")


class TaskBriefService:
    """Build deterministic task-level brief from already available results.

    This service is read-only. It consumes dict/list payloads passed by UI or
    Copilot orchestration code and never queries SQLite, runs algorithms, or
    mutates task/event/evidence objects.
    """

    def build_task_brief(
        self,
        task_summary: dict[str, Any] | None,
        station_events: list[dict[str, Any]] | None,
        regional_events: list[dict[str, Any]] | None,
        evidence_packages: dict[str, Any] | None = None,
        ui_context: dict[str, Any] | None = None,
        knowledge_base: Any | None = None,
    ) -> TaskBrief:
        del knowledge_base  # reserved for later read-only enrichment
        task = dict(task_summary or {})
        station_events = [dict(item) for item in (station_events or []) if isinstance(item, dict)]
        regional_events = [dict(item) for item in (regional_events or []) if isinstance(item, dict)]
        evidence_packages = evidence_packages or {}
        ui_context = ui_context or {}

        task_name = str(task.get("name") or task.get("task_name") or (ui_context.get("task") or {}).get("name") or "当前任务")
        task_status = str(task.get("status") or task.get("task_status") or (ui_context.get("task") or {}).get("status") or "状态未知")
        station_count = self._int_or_none(task.get("station_count") or task.get("stations"))
        obs_file_count = self._int_or_none(task.get("obs_file_count") or task.get("obs_count") or task.get("file_count"))
        result_count = self._int_or_none(task.get("result_count") or task.get("results"))
        highest_risk = str(task.get("highest_risk") or self._highest_risk([*station_events, *regional_events]) or "")
        limitations: list[str] = []

        priority_events = [
            self._priority_event(event, "regional_event", evidence_packages, limitations)
            for event in regional_events
        ] + [
            self._priority_event(event, "station_event", evidence_packages, limitations)
            for event in station_events
        ]
        priority_events.sort(key=lambda item: (-float(item.get("priority_score") or 0), item.get("time_range") or ""))
        priority_events = priority_events[:5]

        key_findings = self._key_findings(
            station_events=station_events,
            regional_events=regional_events,
            highest_risk=highest_risk or None,
            priority_events=priority_events,
        )
        recommended_checks = self._recommended_checks(priority_events)
        references = self._references(priority_events, include_layers=bool(regional_events))

        if regional_events:
            overall = (
                f"当前任务识别到 {len(station_events)} 个站点级关注事件和 {len(regional_events)} 个区域事件。"
                "区域事件具有多站支持，更适合作为优先复核对象之一。"
                f"{PRIORITY_NOTE}"
            )
        elif station_events:
            overall = (
                f"当前任务识别到 {len(station_events)} 个站点级关注事件，暂未形成区域事件。"
                "建议优先查看证据强度较高或可信度较高的站点事件证据表和指标曲线。"
                f"{PRIORITY_NOTE}"
            )
        else:
            overall = f"当前任务暂无可汇总的风险事件。{PRIORITY_NOTE}"

        return TaskBrief(
            task_name=task_name,
            task_status=task_status,
            station_count=station_count,
            obs_file_count=obs_file_count,
            result_count=result_count,
            station_event_count=len(station_events),
            regional_event_count=len(regional_events),
            highest_risk=highest_risk or None,
            overall_summary=overall,
            key_findings=key_findings,
            priority_events=priority_events,
            data_limitations=list(dict.fromkeys(limitations)),
            recommended_checks=recommended_checks,
            references=references,
            generated_at=self._now(),
        )

    def build_priority_event(
        self,
        event: dict[str, Any],
        event_type: str | None = None,
        evidence_packages: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        limitations: list[str] = []
        return self._priority_event(dict(event or {}), event_type or str(event.get("event_type") or event.get("type") or ""), evidence_packages or {}, limitations)

    def _priority_event(
        self,
        event: dict[str, Any],
        event_type: str,
        evidence_packages: dict[str, Any],
        limitations: list[str],
    ) -> dict[str, Any]:
        package = self._package_for_event(event, evidence_packages)
        evidence = self._evidence_for_event(event, package)
        risk = str(event.get("risk_level") or event.get("risk") or (package.get("event") or {}).get("risk_level") or "未知")
        confidence = self._confidence(event.get("confidence") or event.get("confidence_score") or (package.get("event") or {}).get("confidence"))
        top_evidence = self._top_evidence(evidence)
        member_stations = self._member_stations(event)
        trigger_metrics = self._trigger_metrics(event, evidence)
        score, score_parts, score_limitations = self._priority_score(
            risk_level=risk,
            confidence=confidence,
            evidence=top_evidence,
            event_type=event_type,
            member_count=len(member_stations),
            package=package,
        )
        limitations.extend(score_limitations)
        if not evidence:
            limitations.append("部分事件缺少可追溯证据字段，优先级仅基于事件摘要字段降级计算。")

        return {
            "event_type": event_type or str(event.get("event_type") or event.get("type") or "unknown"),
            "time_range": self._time_range(event),
            "station": event.get("station") or event.get("station_code") or event.get("station_id"),
            "member_stations": member_stations,
            "risk_level": risk,
            "confidence": confidence,
            "trigger_metrics": trigger_metrics,
            "top_evidence_ids": [str(item.get("evidence_id")) for item in top_evidence if item.get("evidence_id")],
            "priority_reason": self._priority_reason(event_type, risk, confidence, top_evidence, member_stations),
            "priority_score": round(score, 2),
            "score_parts": score_parts,
            "note": PRIORITY_NOTE,
        }

    @staticmethod
    def _priority_score(
        *,
        risk_level: str,
        confidence: float | None,
        evidence: list[dict[str, Any]],
        event_type: str,
        member_count: int,
        package: dict[str, Any],
    ) -> tuple[float, dict[str, float], list[str]]:
        limitations: list[str] = []
        risk_map = {"高风险": 40.0, "high": 40.0, "中风险": 25.0, "medium": 25.0, "低风险": 10.0, "low": 10.0}
        risk_weight = risk_map.get(str(risk_level).lower(), risk_map.get(str(risk_level), 0.0))
        confidence_weight = (confidence or 0.0) * 20.0
        evidence_ratios = [TaskBriefService._float_or_none(item.get("exceedance_ratio") or item.get("exceedance")) for item in evidence]
        evidence_ratios = [value for value in evidence_ratios if value is not None]
        evidence_strength_weight = min(25.0, sum(min(value * 2.0, 12.5) for value in evidence_ratios[:3]))
        regional_support_weight = 0.0
        if event_type == "regional_event":
            if member_count >= 3:
                regional_support_weight = 15.0
            elif member_count >= 2:
                regional_support_weight = 10.0
        data_support_weight = 0.0
        impact = package.get("observation_impact") or {}
        missing_ratio = TaskBriefService._float_or_none(
            impact.get("result_missing_ratio") or impact.get("event_result_missing_ratio")
        )
        valid_samples = TaskBriefService._float_or_none(impact.get("valid_samples") or impact.get("total_valid_samples"))
        if missing_ratio is None and valid_samples is None:
            limitations.append("数据支持字段不足，未额外增加数据支持权重。")
        else:
            if missing_ratio is not None and missing_ratio > 0.35:
                data_support_weight = -5.0
            elif valid_samples is not None and valid_samples > 0:
                data_support_weight = 5.0
        parts = {
            "risk_weight": risk_weight,
            "confidence_weight": round(confidence_weight, 2),
            "evidence_strength_weight": round(evidence_strength_weight, 2),
            "regional_support_weight": regional_support_weight,
            "data_support_weight": data_support_weight,
        }
        return sum(parts.values()), parts, limitations

    @staticmethod
    def _key_findings(
        *,
        station_events: list[dict[str, Any]],
        regional_events: list[dict[str, Any]],
        highest_risk: str | None,
        priority_events: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        metrics: list[str] = []
        stations: list[str] = []
        for item in priority_events:
            metrics.extend(str(metric) for metric in item.get("trigger_metrics") or [])
            if item.get("station"):
                stations.append(str(item["station"]))
            stations.extend(str(station) for station in item.get("member_stations") or [])
        return [
            {"label": "站点事件", "value": len(station_events)},
            {"label": "区域事件", "value": len(regional_events)},
            {"label": "最高风险", "value": highest_risk or "未知"},
            {"label": "主要触发指标", "value": " / ".join(list(dict.fromkeys(metrics))[:5]) or "暂无可汇总指标"},
            {"label": "关键站点", "value": " / ".join(list(dict.fromkeys(stations))[:5]) or "暂无可汇总站点"},
        ]

    @staticmethod
    def _recommended_checks(priority_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        checks = [
            {"label": "查看优先事件证据表", "action_id": "workspace.evidence.open_table", "permission_level": "L1"},
            {"label": "查看关键指标曲线", "action_id": "workspace.evidence.open_chart", "permission_level": "L1"},
            {"label": "查看 Evidence Package", "action_id": "workspace.evidence.open_package", "permission_level": "L1"},
        ]
        if any(item.get("event_type") == "regional_event" for item in priority_events):
            checks.append(
                {
                    "label": "切换 DIXSG 网格图层辅助查看",
                    "action_id": "workspace.layer.switch",
                    "permission_level": "L1",
                    "params": {"target_layer": "dixsg_grid"},
                }
            )
        return checks

    @staticmethod
    def _references(priority_events: list[dict[str, Any]], *, include_layers: bool) -> list[dict[str, str]]:
        refs = [{"type": "SAFE", "id": item, "title": "安全限制"} for item in DEFAULT_SAFE_REFS]
        if include_layers:
            refs.append({"type": "KB", "id": "KB-LAYER-005", "title": "DIXSG 网格"})
        for event in priority_events:
            for evidence_id in event.get("top_evidence_ids") or []:
                refs.append({"type": "EV", "id": str(evidence_id), "title": "优先事件证据"})
        return TaskBriefService._dedupe_refs(refs)

    @staticmethod
    def _priority_reason(
        event_type: str,
        risk: str,
        confidence: float | None,
        evidence: list[dict[str, Any]],
        member_stations: list[str],
    ) -> str:
        parts = [f"风险等级为{risk}"]
        if confidence is not None:
            parts.append(f"可信度约 {confidence:.0%}")
        if evidence:
            strongest = evidence[0]
            metric = TaskBriefService._metric_label(str(strongest.get("metric") or "指标"))
            ratio = strongest.get("exceedance_ratio") or strongest.get("exceedance")
            parts.append(f"{metric} 证据强度较突出" + (f"，超阈 {ratio} 倍" if ratio is not None else ""))
        if event_type == "regional_event" and member_stations:
            parts.append(f"具有 {len(member_stations)} 个成员站点支持")
        return "；".join(parts) + "。"

    @staticmethod
    def _package_for_event(event: dict[str, Any], packages: dict[str, Any]) -> dict[str, Any]:
        if not packages:
            return {}
        candidates = [
            event.get("id"),
            event.get("event_id"),
            event.get("label"),
            TaskBriefService._time_range(event),
        ]
        for key in candidates:
            if key is not None and str(key) in packages and isinstance(packages[str(key)], dict):
                return packages[str(key)]
            if key in packages and isinstance(packages[key], dict):
                return packages[key]
        if len(packages) == 1:
            only = next(iter(packages.values()))
            return only if isinstance(only, dict) else {}
        return {}

    @staticmethod
    def _evidence_for_event(event: dict[str, Any], package: dict[str, Any]) -> list[dict[str, Any]]:
        evidence = package.get("evidence") or package.get("evidence_items") or event.get("evidence") or event.get("evidence_items") or []
        return [dict(item) for item in evidence if isinstance(item, dict)]

    @staticmethod
    def _top_evidence(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
        def key(item: dict[str, Any]) -> tuple[float, float]:
            ratio = TaskBriefService._float_or_none(item.get("exceedance_ratio") or item.get("exceedance")) or 0.0
            weight = TaskBriefService._float_or_none(item.get("weight")) or 0.0
            return ratio, weight

        return sorted(evidence, key=key, reverse=True)[:3]

    @staticmethod
    def _trigger_metrics(event: dict[str, Any], evidence: list[dict[str, Any]]) -> list[str]:
        metrics = event.get("trigger_metrics") or event.get("metrics") or []
        if isinstance(metrics, str):
            metrics = [item.strip() for item in metrics.replace("/", ",").split(",") if item.strip()]
        output = [TaskBriefService._metric_label(str(metric)) for metric in metrics if metric]
        output.extend(TaskBriefService._metric_label(str(item.get("metric"))) for item in evidence if item.get("metric"))
        return list(dict.fromkeys(output))

    @staticmethod
    def _member_stations(event: dict[str, Any]) -> list[str]:
        members = event.get("member_stations") or event.get("support_stations") or event.get("stations") or []
        if isinstance(members, str):
            members = [item.strip() for item in members.replace("/", ",").split(",") if item.strip()]
        if not isinstance(members, list):
            return []
        return [str(item) for item in members if item]

    @staticmethod
    def _time_range(event: dict[str, Any]) -> str:
        start = event.get("start_time") or event.get("start_at") or event.get("start")
        end = event.get("end_time") or event.get("end_at") or event.get("end")
        if start and end:
            return f"{TaskBriefService._short_time(start)}—{TaskBriefService._short_time(end)}"
        return str(event.get("time_range") or event.get("label") or "时间未知")

    @staticmethod
    def _short_time(value: Any) -> str:
        text = str(value or "")
        if "T" in text:
            text = text.split("T", 1)[1]
        return text[:5] if len(text) >= 5 else text

    @staticmethod
    def _highest_risk(events: list[dict[str, Any]]) -> str | None:
        rank = {"高风险": 3, "中风险": 2, "低风险": 1}
        values = [str(event.get("risk_level") or event.get("risk") or "") for event in events]
        values = [value for value in values if value]
        if not values:
            return None
        return max(values, key=lambda value: rank.get(value, 0))

    @staticmethod
    def _confidence(value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.endswith("%"):
                raw = TaskBriefService._float_or_none(stripped[:-1])
                return None if raw is None else raw / 100.0
        raw = TaskBriefService._float_or_none(value)
        if raw is None:
            return None
        return raw / 100.0 if raw > 1 else raw

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _int_or_none(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _metric_label(metric: str) -> str:
        return "S4C（SNR 波动代理）" if metric.upper() == "S4C" else metric.upper()

    @staticmethod
    def _dedupe_refs(refs: list[dict[str, str]]) -> list[dict[str, str]]:
        seen: set[tuple[str, str]] = set()
        output: list[dict[str, str]] = []
        for ref in refs:
            key = (ref.get("type") or "", ref.get("id") or "")
            if key in seen or not key[1]:
                continue
            seen.add(key)
            output.append(ref)
        return output

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()
