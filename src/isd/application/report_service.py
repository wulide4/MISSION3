from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from isd.application.risk_flags import derive_result_risk_flags
from isd.domain.enums import MetricKey
from isd.infrastructure.filesystem.result_store import ResultStore
from isd.infrastructure.repositories.result_repository import ResultRepository
from isd.infrastructure.repositories.regional_risk_event_repository import RegionalRiskEventRepository
from isd.infrastructure.repositories.station_repository import StationRepository
from isd.infrastructure.repositories.template_repository import TemplateRepository

# ---------- Chinese labels for enums ----------

METRIC_NAMES = {
    "ROTI": "ROTI (电离层变化率总电子含量)",
    "AATR": "AATR (绝对电离层变化率)",
    "IAATR": "IAATR (瞬时绝对电离层变化率)",
    "DIXSG": "DIXSG (空间梯度扰动指数)",
    "SIGMA_PHI_F": "σφf (振幅闪烁指数)",
}

METRIC_UNITS = {
    "ROTI": "TECU/min",
    "AATR": "TECU/min",
    "IAATR": "TECU/min",
    "DIXSG": "无量纲",
    "SIGMA_PHI_F": "rad",
    "S4C": "无量纲",
}

METRIC_THRESHOLDS = {
    "ROTI": (0.5, "Pi et al. (1997)"),
    "AATR": (0.2, "Sanz et al. (2014)"),
    "IAATR": (0.2, "Sanz et al. (2014)"),
    "DIXSG": (0.5, "Jakowski et al. (2012)"),
    "SIGMA_PHI_F": (0.5, "Zhao et al. (2022b) — 30s sigma_phi_f"),
    "S4C": (0.25, "Van Dierendonck et al. (1993); Zhang et al. (2026)"),
}

# ---------- 加权投票事件检测常量 ----------
# 指标权重 (sum=1.00, 仅使用 30 秒级历元指标，确保事件定位精度)
# 排序约束：SIGMA_PHI_F > S4C > ROTI > IAATR
METRIC_WEIGHTS = {
    "SIGMA_PHI_F": 0.40,  # 相位闪烁 - 最直接、最重要
    "S4C": 0.30,          # 振幅闪烁 - 经典指标
    "ROTI": 0.20,         # 中尺度扰动强指示器
    "IAATR": 0.10,        # 瞬时 TEC 变化率（高度角已校正）
}

# 报告图片展示顺序（不变顺序，保证 HTML/PDF 每次渲染一致）
METRIC_DISPLAY_ORDER = {m: i for i, m in enumerate(
    ["SIGMA_PHI_F", "S4C", "IAATR", "AATR", "ROTI", "DIXSG"])}

# 事件分级阈值（基于得分）
EVENT_SCORE_MODERATE = 0.50   # ≥0.5 中等闪烁事件
EVENT_SCORE_STRONG = 0.75     # ≥0.75 强闪烁事件
MIN_TRIGGER_METRICS = 2       # 至少触发的指标数

# 时间窗口参数
EVENT_WINDOW_MIN = 5.0        # 5 分钟事件窗口（窗口判定 / 合并间隔）
MIN_EVENT_DURATION_MIN = 2.0  # 单指标潜在事件最短持续时间

SEVERITY_NAMES = {
    "STRONG": "强",
    "MODERATE": "中等",
    "WEAK": "弱",
    "NONE": "正常",
}

# ---------- 报告图表生成相关常量 ----------
# 各指标元信息（用于图表渲染）
METRIC_INFO = {
    "ROTI": {"unit": "TECU/min", "label": "ROTI (TECU/min)", "threshold": 0.5},
    "AATR": {"unit": "TECU/min", "label": "AATR (TECU/min)", "threshold": 0.2},
    "IAATR": {"unit": "TECU/min", "label": "IAATR (TECU/min)", "threshold": 0.2},
    "DIXSG": {"unit": "index", "label": "DIXSG", "threshold": 0.5},
    "SIGMA_PHI_F": {"unit": "rad", "label": "σϕf (rad)", "threshold": 0.5},
    "S4C": {"unit": "", "label": "S4C", "threshold": 0.25},
    "REGIONAL_ROTI": {"unit": "TECU/min", "label": "Regional ROTI (TECU/min)", "threshold": 0.5},
}

# 使用区域地图展示的指标（其余使用时序图）
MAP_METRICS = {"ROTI", "DIXSG"}

CHAIN_NAMES = {
    "FORMAL": "正式链",
    "DEGRADED": "降级链",
    "EXPERIMENTAL": "实验链",
    "SYNTHETIC": "合成数据",
}

SAMPLING_NAMES = {
    "STANDARD_30S": "30秒标准采样",
}

RISK_NAMES = {
    "FORMAL_PIPELINE": "正式处理流程",
    "NON_FORMAL_CHAIN_LEVEL": "非正式处理链",
    "EXPERIMENTAL_CHAIN_LEVEL": "实验处理链",
    "DEGRADED_CHAIN_LEVEL": "降级处理链",
    "NON_STANDARD_SAMPLING_MODE": "非标准采样",
    "NON_GPS_SIGMAPHI_EXPERIMENT": "非GPS σφf (实验)",
    "NAV_FALLBACK_ENABLED": "导航星历回退已启用",
    "NO_RESULT_SELECTED": "未选择结果",
}

RISK_DESCRIPTIONS = {
    "FORMAL_PIPELINE": "所有结果均使用正式处理链和标准采样参数，数据质量可靠。",
    "NON_FORMAL_CHAIN_LEVEL": "部分结果未使用正式处理链，可能影响结果的可靠性和精度。",
    "EXPERIMENTAL_CHAIN_LEVEL": "使用了实验处理链，算法或数据源未经充分验证，结果仅供参考。",
    "DEGRADED_CHAIN_LEVEL": "使用了降级处理链，通常因缺少精密星历等产品而回退到精度较低的方案。",
    "NON_STANDARD_SAMPLING_MODE": "使用了非标准采样模式（非30秒），可能影响指标的可比性。",
    "NON_GPS_SIGMAPHI_EXPERIMENT": "对非GPS卫星系统计算了σφf，目前仅GPS的σφf算法经过充分验证。",
    "NAV_FALLBACK_ENABLED": "因缺少精密星历(SP3)而回退使用导航星历(NAV)，卫星位置精度降低。",
    "NO_RESULT_SELECTED": "未选择任何计算结果，无法进行质量评估。",
}

SYSTEM_NAMES = {
    "GPS": "GPS",
    "GLO": "GLONASS",
    "GAL": "Galileo",
    "BDS": "BeiDou",
}


@dataclass
class ReportService:
    result_repo: ResultRepository
    template_repo: TemplateRepository
    result_store: ResultStore | None = None
    station_repo: StationRepository | None = None
    regional_event_repo: RegionalRiskEventRepository | None = None

    def list_templates(self) -> list[dict]:
        rows = self.template_repo.list_all()
        if not rows:
            return [self._default_template()]
        return [row.model_dump(mode="json") for row in rows]

    def preview_report(
        self,
        template_id: str,
        result_ids: list[str],
        options: dict,
        project_id: str | None = None,
    ) -> dict:
        template = self._resolve_template(template_id)
        results = self._resolve_results(project_id, result_ids, options)
        summary = self._build_summary(results)
        regional_summary = self._build_regional_risk_summary(project_id, results)

        preview = {
            "templateId": template["id"],
            "templateName": template["name"],
            "resultIds": [row["id"] for row in results],
            "projectId": project_id,
            "options": options,
            "summary": summary,
            "regionalRiskSummary": regional_summary,
            "taskInfo": self._build_task_info(results),
            "resultCards": self._build_result_cards(results),
            "rawResults": results,  # 原始 results（含 data_path/satellite_ids），供报告嵌入图片使用
            "note": "Preview based on repository results.",
        }
        if options.get("includeParameterSnapshot", True):
            preview["parameterSnapshot"] = self._build_parameter_snapshot(results)

        # 添加闪烁事件分析
        if options.get("includeScintillationEvents", True):
            preview["scintillationEvents"] = self._analyze_scintillation_events(results)
            preview["scintillationEventsPerSat"] = self._analyze_scintillation_events_per_sat(results)

        return preview

    def export_report(
        self,
        template_id: str,
        result_ids: list[str],
        options: dict,
        output_path: str,
        project_id: str | None = None,
    ) -> dict:
        preview = self.preview_report(template_id, result_ids, options, project_id=project_id)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        ext = out.suffix.lower()
        if ext == ".pdf":
            try:
                self._export_pdf(preview, out)
                return {"outputPath": str(out), "status": "SUCCESS", "format": "PDF", "fallbackUsed": False}
            except Exception as exc:
                fallback = out.with_suffix(".html")
                self._export_html(preview, fallback)
                return {
                    "outputPath": str(fallback),
                    "status": "SUCCESS",
                    "format": "HTML",
                    "fallbackUsed": True,
                    "warning": f"PDF export failed, fallback to HTML: {exc}",
                }
        elif ext == ".txt":
            self._export_text(preview, out)
            return {"outputPath": str(out), "status": "SUCCESS", "format": "TEXT", "fallbackUsed": False}

        self._export_html(preview, out)
        return {"outputPath": str(out), "status": "SUCCESS", "format": "HTML", "fallbackUsed": False}

    def _resolve_template(self, template_id: str) -> dict:
        row = self.template_repo.get(template_id)
        if row:
            return row.model_dump(mode="json")
        return self._default_template()

    def _default_template(self) -> dict:
        return {
            "id": "default_template",
            "name": "Default Report Template",
            "description": "Built-in fallback template",
            "scope": "REPORT",
            "is_default": True,
            "payload": {"sections": ["overview", "metrics", "risk_flags", "result_cards"]},
            "created_at": "",
            "updated_at": "",
        }

    def _resolve_results(self, project_id: str | None, result_ids: list[str], options: dict) -> list[dict]:
        rows: list[dict] = []
        if project_id:
            rows = [row.model_dump(mode="json") for row in self.result_repo.list_results(project_id)]

        if result_ids:
            wanted = set(result_ids)
            rows = [row for row in rows if row["id"] in wanted]

        include_non_gps_sigma = bool(options.get("includeNonGpsSigmaPhiF", False))
        if not include_non_gps_sigma:
            rows = [
                row for row in rows
                if not (
                    row.get("metric") == MetricKey.SIGMA_PHI_F.value
                    and row.get("system")
                    and row.get("system") != "GPS"
                )
            ]

        return rows[:100]

    def _build_summary(self, rows: list[dict]) -> dict:
        if not rows:
            return {
                "resultCount": 0,
                "metricsBreakdown": {},
                "stations": [],
                "chainLevels": [],
                "samplingModes": [],
                "providerSources": [],
                "riskFlags": ["NO_RESULT_SELECTED"],
            }

        metrics = Counter(row.get("metric", "UNKNOWN") for row in rows)
        stations = sorted({row.get("station_id") for row in rows if row.get("station_id")})
        chain_levels = sorted({row.get("chain_level") for row in rows if row.get("chain_level")})
        sampling_modes = sorted({row.get("sampling_mode") for row in rows if row.get("sampling_mode")})
        provider_sources = sorted(
            {self._extract_provider_summary(row.get("parameter_source_summary")) for row in rows if row.get("parameter_source_summary")}
        )

        risk_flags: list[str] = []
        for row in rows:
            for flag in derive_result_risk_flags(row):
                if flag not in risk_flags:
                    risk_flags.append(flag)
        if len(risk_flags) > 1 and "FORMAL_PIPELINE" in risk_flags:
            risk_flags.remove("FORMAL_PIPELINE")

        return {
            "resultCount": len(rows),
            "metricsBreakdown": dict(metrics),
            "stations": stations,
            "chainLevels": chain_levels,
            "samplingModes": sampling_modes,
            "providerSources": provider_sources,
            "riskFlags": risk_flags,
        }

    def _build_regional_risk_summary(self, project_id: str | None, rows: list[dict]) -> dict:
        """Build an application-level regional disturbance summary for reports."""
        empty = {
            "available": self.regional_event_repo is not None,
            "eventCount": 0,
            "highestRiskLevel": "NORMAL",
            "affectedStationCount": 0,
            "affectedStations": [],
            "averageConfidence": None,
            "startAt": None,
            "endAt": None,
            "events": [],
        }
        if not project_id or self.regional_event_repo is None:
            return empty

        task_ids = {str(row.get("task_id")) for row in rows if row.get("task_id")}
        events = self.regional_event_repo.list_by_project(project_id)
        if task_ids:
            events = [event for event in events if event.task_id in task_ids]
        if not events:
            return empty

        risk_order = {"NORMAL": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "SEVERE": 4}
        event_rows = [event.model_dump(mode="json") for event in events]
        highest = max(
            (str(event.get("risk_level") or "NORMAL") for event in event_rows),
            key=lambda level: risk_order.get(level, 0),
            default="NORMAL",
        )
        stations = sorted(
            {
                station
                for event in event_rows
                for station in (event.get("station_ids") or [])
                if station
            }
        )
        confidence_values = [float(event.get("confidence_score") or 0.0) for event in event_rows]
        ordered_events = sorted(
            event_rows,
            key=lambda event: (
                risk_order.get(str(event.get("risk_level") or "NORMAL"), 0),
                event.get("start_at") or "",
            ),
            reverse=True,
        )
        return {
            "available": True,
            "eventCount": len(event_rows),
            "highestRiskLevel": highest,
            "affectedStationCount": len(stations),
            "affectedStations": stations,
            "averageConfidence": round(sum(confidence_values) / len(confidence_values), 4)
            if confidence_values
            else None,
            "startAt": min(event.get("start_at") or "" for event in event_rows),
            "endAt": max(event.get("end_at") or "" for event in event_rows),
            "events": [
                {
                    "id": event.get("id"),
                    "riskLevel": event.get("risk_level"),
                    "score": event.get("score"),
                    "confidenceScore": event.get("confidence_score"),
                    "startAt": event.get("start_at"),
                    "endAt": event.get("end_at"),
                    "stationIds": event.get("station_ids") or [],
                    "summary": event.get("summary"),
                }
                for event in ordered_events
            ],
        }

    @staticmethod
    def _regional_risk_sentence(regional: dict) -> str:
        if not regional.get("available"):
            return "区域事件服务未接入，本报告仅展示指标结果。"
        if not regional.get("eventCount"):
            return "未发现满足多站时空一致条件的区域级扰动事件。"
        stations = "、".join(regional.get("affectedStations") or []) or "-"
        confidence = regional.get("averageConfidence")
        confidence_text = f"{confidence:.0%}" if confidence is not None else "-"
        return (
            f"发现 {regional['eventCount']} 个区域级扰动事件，最高风险等级 "
            f"{regional.get('highestRiskLevel', 'NORMAL')}；影响 {regional.get('affectedStationCount', 0)} 个站点"
            f"（{stations}），平均可信度 {confidence_text}。"
        )

    @staticmethod
    def _regional_event_rows_html(regional: dict, *, limit: int = 8) -> str:
        events = regional.get("events") or []
        if not events:
            return ""
        rows = ""
        for event in events[:limit]:
            stations = "、".join(event.get("stationIds") or []) or "-"
            rows += (
                "<tr>"
                f"<td>{event.get('riskLevel') or '-'}</td>"
                f"<td>{event.get('startAt') or '-'} 至 {event.get('endAt') or '-'}</td>"
                f"<td>{stations}</td>"
                f"<td>{float(event.get('score') or 0):.2f}</td>"
                f"<td>{float(event.get('confidenceScore') or 0):.0%}</td>"
                "</tr>\n"
            )
        return rows
    def _build_task_info(self, rows: list[dict]) -> dict:
        task_ids = sorted({row.get("task_id") for row in rows if row.get("task_id")})
        project_ids = sorted({row.get("project_id") for row in rows if row.get("project_id")})
        return {"projectIds": project_ids, "taskIds": task_ids, "taskCount": len(task_ids)}

    def _build_parameter_snapshot(self, rows: list[dict]) -> dict:
        chain_levels = sorted({row.get("chain_level") for row in rows if row.get("chain_level")})
        sampling_modes = sorted({row.get("sampling_mode") for row in rows if row.get("sampling_mode")})
        threshold_sources = sorted({row.get("threshold_source") for row in rows if row.get("threshold_source")})
        parameter_sources = sorted({row.get("parameter_source_summary") for row in rows if row.get("parameter_source_summary")})
        coordinate_sources = sorted({row.get("coordinate_source") for row in rows if row.get("coordinate_source")})
        provider_sources = sorted(
            {self._extract_provider_summary(row.get("parameter_source_summary")) for row in rows if row.get("parameter_source_summary")}
        )
        return {
            "chainLevels": chain_levels,
            "samplingModes": sampling_modes,
            "thresholdSources": threshold_sources,
            "parameterSources": parameter_sources,
            "coordinateSources": coordinate_sources,
            "providerSources": provider_sources,
        }

    def _build_result_cards(self, rows: list[dict]) -> list[dict]:
        cards: list[dict] = []
        for row in rows:
            stats = row.get("stats") or {}
            cards.append({
                "id": row.get("id"),
                "metric": row.get("metric"),
                "station": row.get("station_id"),
                "system": row.get("system"),
                "chainLevel": row.get("chain_level"),
                "samplingMode": row.get("sampling_mode"),
                "coordinateSource": row.get("coordinate_source"),
                "providerSummary": self._extract_provider_summary(row.get("parameter_source_summary")),
                "riskFlags": derive_result_risk_flags(row),
                "stats": {
                    "min": stats.get("min"),
                    "max": stats.get("max"),
                    "mean": stats.get("mean"),
                    "p95": stats.get("p95"),
                    "eventCount": stats.get("event_count"),
                },
            })
        return cards

    def _extract_provider_summary(self, parameter_source_summary: str | None) -> str:
        text = str(parameter_source_summary or "").strip()
        if not text:
            return "-"
        marker = "providers="
        idx = text.find(marker)
        if idx < 0:
            return "-"
        return text[idx + len(marker):].strip()

    @staticmethod
    def _build_risk_detail_rows(cards: list[dict]) -> list[dict]:
        """Build per-station risk detail rows from result cards.

        Each row contains: station, metric, chainLevel, samplingMode, riskFlags.
        Rows are grouped by station and sorted by metric within each station.
        """
        seen: set[tuple] = set()
        rows: list[dict] = []
        for card in cards:
            station = card.get("station") or "未知"
            metric = card.get("metric") or "-"
            chain = card.get("chainLevel") or "-"
            sampling = card.get("samplingMode") or "-"
            flags = card.get("riskFlags") or []
            key = (station, metric, chain, sampling)
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "station": station,
                "metric": METRIC_NAMES.get(metric, metric),
                "chainLevel": CHAIN_NAMES.get(chain, chain),
                "chainLevelRaw": chain,
                "samplingMode": SAMPLING_NAMES.get(sampling, sampling),
                "samplingModeRaw": sampling,
                "riskFlags": flags,
            })
        return rows

    def _detect_potential_event_epochs(
        self,
        data_path: str,
        metric: str,
        sampling_interval_s: float,
    ) -> tuple[np.ndarray | None, float | None]:
        """检测单个指标的潜在事件历元掩码（加权投票算法 Step 1）。

        对一个 metric 在一个 station+system 下的时序数据，逐历元判定是否处于
        "连续超阈值且持续 ≥ MIN_EVENT_DURATION_MIN 分钟" 的潜在事件中。

        返回：
            (mask, peak_value)
            mask: 长度统一为 24*3600/sampling_interval_s 的布尔数组，True 表示该历元属于潜在事件。
                  失败或无数据时返回 None。
            peak_value: 该指标在所有潜在事件期间的最大值，无则 None。

        处理不同维度的数据：
        - 多卫星指标 (SIGMA_PHI_F/S4C/ROTI/IAATR): values.ndim>=2 (epochs, sats)
          对每颗卫星独立扫描潜在事件，按历元 OR 合并
        - 一维序列：直接扫描连续超阈值段
        """
        try:
            p = Path(data_path)
            if not p.is_absolute() and not p.exists():
                for candidate in [Path("src/workspace") / data_path, Path("workspace") / data_path]:
                    if candidate.exists():
                        p = candidate
                        break
            if not p.exists():
                parquet_p = p.with_suffix(".parquet")
                if parquet_p.exists():
                    p = parquet_p
                else:
                    return None, None

            store = self.result_store or ResultStore()
            data = store.load(str(p))
            if "values" not in data:
                return None, None

            values = np.asarray(data["values"], dtype=float)
            threshold_info = METRIC_THRESHOLDS.get(metric)
            if not threshold_info:
                return None, None
            threshold = threshold_info[0]

            total_epochs = max(1, int(24 * 3600 / sampling_interval_s))
            min_epochs = max(1, int(MIN_EVENT_DURATION_MIN * 60 / sampling_interval_s))

            # ---- 一维序列：直接扫描连续超阈值段 ----
            # 注意：小时级指标 (AATR/DIXSG) 不再参与事件检测，仅保留通用 1D 处理路径
            if values.ndim == 1:
                ts_mask = self._mask_consecutive_above(values, threshold, min_epochs)
                if ts_mask.shape[0] != total_epochs:
                    aligned = np.zeros(total_epochs, dtype=bool)
                    n = min(ts_mask.shape[0], total_epochs)
                    aligned[:n] = ts_mask[:n]
                    ts_mask = aligned
                peak = float(np.nanmax(values[np.isfinite(values) & (values > threshold)])) \
                    if np.any(np.isfinite(values) & (values > threshold)) else None
                return ts_mask, peak

            # ---- 多卫星二维数据 (epochs, sats) ----
            if values.ndim >= 2:
                if values.ndim > 2:
                    values = values.reshape(values.shape[0], -1)

                n_epochs, n_sats = values.shape
                sat_mask_union = np.zeros(n_epochs, dtype=bool)
                peaks: list[float] = []
                for sat_idx in range(n_sats):
                    col = values[:, sat_idx]
                    if np.isfinite(col).sum() < min_epochs:
                        continue
                    sat_mask = self._mask_consecutive_above(col, threshold, min_epochs)
                    sat_mask_union |= sat_mask
                    if sat_mask.any():
                        valid_vals = col[sat_mask & np.isfinite(col)]
                        if valid_vals.size > 0:
                            peaks.append(float(np.max(valid_vals)))

                # 对齐到统一时间轴
                if sat_mask_union.shape[0] != total_epochs:
                    aligned = np.zeros(total_epochs, dtype=bool)
                    n = min(sat_mask_union.shape[0], total_epochs)
                    aligned[:n] = sat_mask_union[:n]
                    sat_mask_union = aligned

                peak = max(peaks) if peaks else None
                return sat_mask_union, peak

            return None, None

        except Exception as exc:  # noqa: BLE001
            import traceback
            print(f"Warning: _detect_potential_event_epochs failed ({metric}): {exc}")
            traceback.print_exc()
            return None, None

    @staticmethod
    def _mask_consecutive_above(
        series: np.ndarray,
        threshold: float,
        min_epochs: int,
    ) -> np.ndarray:
        """返回长度等于 series 的布尔掩码，标记"连续超阈值且段长 ≥ min_epochs"的位置。"""
        n = len(series)
        mask = np.zeros(n, dtype=bool)
        above = np.isfinite(series) & (series > threshold)
        if not above.any():
            return mask

        i = 0
        while i < n:
            if not above[i]:
                i += 1
                continue
            start = i
            while i < n and above[i]:
                i += 1
            if (i - start) >= min_epochs:
                mask[start:i] = True
        return mask

    def _aggregate_weighted_events(
        self,
        metric_masks: dict[str, np.ndarray],
        metric_peaks: dict[str, float | None],
        sampling_interval_s: float,
    ) -> list[dict]:
        """对一组指标掩码做加权投票 + 5分钟滑动窗口聚合，得到综合闪烁事件列表。

        算法流程：
          1) 5 分钟滑动窗口（步长 1 历元）扫描整个时间轴
          2) 每个窗口内统计"触发"的指标集合（窗口内 mask 任意位置为 True 即视为触发）
          3) 窗口判定条件：触发指标数 ≥ MIN_TRIGGER_METRICS (=2)
          4) 计算窗口得分 = Σ(触发指标权重)
          5) 连续的"事件窗口"合并为一个事件段
          6) 间隔 < 5分钟（即 EVENT_WINDOW_MIN）的相邻事件再合并
          7) 事件等级：得分 ≥ 0.75 强；≥ 0.5 中等；SIGMA_PHI_F+S4C 同时触发强制为强
        """
        if not metric_masks:
            return []

        # 取第一个有效掩码确定时间轴长度
        n_epochs = max(mask.shape[0] for mask in metric_masks.values())
        window_size = max(1, int(round(EVENT_WINDOW_MIN * 60 / sampling_interval_s)))

        # 为每个历元位置预先计算该窗口起始的触发指标集合
        # window_triggered[i] = set of metrics triggered in window [i, i+window_size)
        metric_list = list(metric_masks.keys())
        window_triggered: list[set[str]] = []
        window_scores: list[float] = []
        # 标记窗口是否构成事件
        is_event_window = np.zeros(n_epochs, dtype=bool)

        for i in range(n_epochs - window_size + 1):
            triggered = set()
            for m in metric_list:
                if metric_masks[m][i:i + window_size].any():
                    triggered.add(m)
            score = sum(METRIC_WEIGHTS.get(m, 0.0) for m in triggered)
            window_triggered.append(triggered)
            window_scores.append(score)
            if len(triggered) >= MIN_TRIGGER_METRICS:
                is_event_window[i] = True

        # 找出连续的事件窗口段
        raw_segments: list[tuple[int, int]] = []  # (start_idx, end_idx) inclusive
        i = 0
        while i < len(is_event_window):
            if not is_event_window[i]:
                i += 1
                continue
            seg_start = i
            while i < len(is_event_window) and is_event_window[i]:
                i += 1
            raw_segments.append((seg_start, i - 1))

        if not raw_segments:
            return []

        # 合并相邻间隔 < window_size 历元的事件段
        merged_segments: list[tuple[int, int]] = []
        cur_start, cur_end = raw_segments[0]
        for seg_start, seg_end in raw_segments[1:]:
            if seg_start - cur_end <= window_size:
                cur_end = seg_end
            else:
                merged_segments.append((cur_start, cur_end))
                cur_start, cur_end = seg_start, seg_end
        merged_segments.append((cur_start, cur_end))

        # 为每个合并后的事件段生成事件记录
        events: list[dict] = []
        for seg_start, seg_end in merged_segments:
            # 事件实际历元范围：从段首窗口起点 到 段末窗口末尾
            event_start_epoch = seg_start
            event_end_epoch = min(seg_end + window_size - 1, n_epochs - 1)

            # 事件期间出现过的所有触发指标
            all_triggered: set[str] = set()
            max_score = 0.0
            for w_idx in range(seg_start, seg_end + 1):
                all_triggered.update(window_triggered[w_idx])
                if window_scores[w_idx] > max_score:
                    max_score = window_scores[w_idx]

            # SIGMA_PHI_F + S4C 同时触发判定（事件期间任一时刻同时为 True）
            sigma_mask = metric_masks.get("SIGMA_PHI_F")
            s4c_mask = metric_masks.get("S4C")
            co_triggered = False
            if sigma_mask is not None and s4c_mask is not None:
                seg_sigma = sigma_mask[event_start_epoch:event_end_epoch + 1]
                seg_s4c = s4c_mask[event_start_epoch:event_end_epoch + 1]
                co_triggered = bool(np.any(seg_sigma & seg_s4c))

            # 等级判定
            if co_triggered or max_score >= EVENT_SCORE_STRONG:
                severity = "STRONG"
            elif max_score >= EVENT_SCORE_MODERATE:
                severity = "MODERATE"
            else:
                # 触发了 ≥2 指标但得分 < 0.5（例如 ROTI+IAATR=0.30）→ 视为弱事件，仍记录
                severity = "WEAK"

            triggered_list = sorted(all_triggered, key=lambda x: -METRIC_WEIGHTS.get(x, 0))
            triggered_weights = {m: METRIC_WEIGHTS.get(m, 0.0) for m in triggered_list}
            triggered_peaks = {m: metric_peaks.get(m) for m in triggered_list if metric_peaks.get(m) is not None}

            duration_min = (event_end_epoch - event_start_epoch + 1) * sampling_interval_s / 60.0

            events.append({
                "start_epoch": int(event_start_epoch),
                "end_epoch": int(event_end_epoch),
                "start_time": self._format_epoch(event_start_epoch),
                "end_time": self._format_epoch(event_end_epoch),
                "duration_minutes": round(duration_min, 2),
                "score": round(float(max_score), 4),
                "severity": severity,
                "triggered_metrics": triggered_list,
                "triggered_weights": triggered_weights,
                "triggered_peaks": triggered_peaks,
                "sigma_s4c_co_triggered": co_triggered,
                "trigger_count": len(triggered_list),
            })

        return events

    def _format_epoch(self, epoch) -> str:
        """Format epoch for display. Handles epoch indices, timestamps, and datetime objects."""
        try:
            if isinstance(epoch, (int, float)):
                # Epochs stored by save_series are integer indices (0, 1, 2, …).
                # Show as-is if the value is small (clearly an index), otherwise
                # try interpreting as a Unix timestamp.
                if abs(epoch) < 100000:
                    return f"Epoch {int(epoch)}"
                dt = datetime.fromtimestamp(float(epoch))
                return dt.strftime("%Y-%m-%d %H:%M:%S")
            elif isinstance(epoch, str):
                return epoch
            elif hasattr(epoch, 'strftime'):
                return epoch.strftime("%Y-%m-%d %H:%M:%S")
            else:
                return str(epoch)
        except Exception:
            return str(epoch)

    # Minimum physical duration (in minutes) to qualify as a scintillation event
    _MIN_EVENT_DURATION_MIN = 2.0

    @staticmethod
    def _sampling_interval_s(sampling_mode: str | None) -> float:
        """Derive sampling interval in seconds from the sampling_mode enum value."""
        return 30.0  # STANDARD_30S

    def _detect_potential_event_epochs_per_sat(
        self,
        data_path: str,
        metric: str,
        sampling_interval_s: float,
    ) -> tuple[dict[int, np.ndarray], dict[int, float | None], int]:
        """与 _detect_potential_event_epochs 类似，但保留每颗卫星的独立掩码。

        Returns:
            ({sat_idx: mask}, {sat_idx: peak}, total_epochs)
            一维序列时把它视作一颗"虚拟卫星" sat_idx=-1。
            读取失败时返回空字典 + total_epochs。
        """
        total_epochs = max(1, int(24 * 3600 / sampling_interval_s))
        try:
            p = Path(data_path)
            if not p.is_absolute() and not p.exists():
                for candidate in [Path("src/workspace") / data_path, Path("workspace") / data_path]:
                    if candidate.exists():
                        p = candidate
                        break
            if not p.exists():
                parquet_p = p.with_suffix(".parquet")
                if parquet_p.exists():
                    p = parquet_p
                else:
                    return {}, {}, total_epochs

            store = self.result_store or ResultStore()
            data = store.load(str(p))
            if "values" not in data:
                return {}, {}, total_epochs

            values = np.asarray(data["values"], dtype=float)
            threshold_info = METRIC_THRESHOLDS.get(metric)
            if not threshold_info:
                return {}, {}, total_epochs
            threshold = threshold_info[0]
            min_epochs = max(1, int(MIN_EVENT_DURATION_MIN * 60 / sampling_interval_s))

            masks_per_sat: dict[int, np.ndarray] = {}
            peaks_per_sat: dict[int, float | None] = {}

            def _align(mask: np.ndarray) -> np.ndarray:
                if mask.shape[0] == total_epochs:
                    return mask
                aligned = np.zeros(total_epochs, dtype=bool)
                n = min(mask.shape[0], total_epochs)
                aligned[:n] = mask[:n]
                return aligned

            if values.ndim == 1:
                ts_mask = _align(self._mask_consecutive_above(values, threshold, min_epochs))
                if ts_mask.any():
                    valid = np.isfinite(values) & (values > threshold)
                    peak = float(np.nanmax(values[valid])) if valid.any() else None
                    masks_per_sat[-1] = ts_mask
                    peaks_per_sat[-1] = peak
                return masks_per_sat, peaks_per_sat, total_epochs

            if values.ndim >= 2:
                if values.ndim > 2:
                    values = values.reshape(values.shape[0], -1)
                _, n_sats = values.shape
                for sat_idx in range(n_sats):
                    col = values[:, sat_idx]
                    if np.isfinite(col).sum() < min_epochs:
                        continue
                    sat_mask = _align(self._mask_consecutive_above(col, threshold, min_epochs))
                    if not sat_mask.any():
                        continue
                    valid_vals = col[sat_mask[:col.shape[0]] & np.isfinite(col)]
                    peak = float(np.max(valid_vals)) if valid_vals.size > 0 else None
                    masks_per_sat[sat_idx] = sat_mask
                    peaks_per_sat[sat_idx] = peak

            return masks_per_sat, peaks_per_sat, total_epochs

        except Exception as exc:  # noqa: BLE001
            print(f"Warning: _detect_potential_event_epochs_per_sat failed ({metric}): {exc}")
            return {}, {}, total_epochs

    def _analyze_scintillation_events_per_sat(self, results: list[dict]) -> dict:
        """按 (测站, 系统, 卫星) 三层聚合的事件分析（仅供 TXT 报告使用）。

        与 _analyze_scintillation_events 不同：
        - 分组键是 (station, system, satellite_prn)；
        - 一颗卫星的事件只用"该卫星自己各指标"的潜在掩码做加权投票；
        - 返回所有事件（不截断 5 个）。

        卫星标签来源：每条 result 的 ``satellite_ids``（与 values 第二维一一对应）。
        若指标只有 1D 序列（罕见），则把它归入虚拟卫星 ``"ALL"`` 一并参与该
        (station, system) 下所有逐卫星组的判定。
        """
        empty = {
            "total_events": 0,
            "strong_count": 0,
            "moderate_count": 0,
            "weak_count": 0,
            "all_events": [],
            "events_by_group": {},  # {(station, system_name, sat): [events]}
            "detail_rows": [],
        }
        if not results:
            return empty

        # ---- 第一层分组：(station, system) ----
        groups: dict[tuple[str, str], list[dict]] = {}
        for row in results:
            metric = row.get("metric")
            if metric not in METRIC_WEIGHTS:
                continue
            station = row.get("station_id") or "Unknown"
            system = row.get("system") or "GPS"
            groups.setdefault((station, system), []).append(row)

        if not groups:
            return empty

        sys_names = {"GPS": "GPS", "GLO": "GLONASS", "GAL": "Galileo", "BDS": "BeiDou"}
        _SYS_PREFIX = {"GPS": "G", "GLO": "R", "GAL": "E", "BDS": "C"}

        all_events: list[dict] = []
        events_by_group: dict[tuple[str, str, str], list[dict]] = {}
        severity_summary = {"STRONG": 0, "MODERATE": 0, "WEAK": 0}

        for (station, system), rows in groups.items():
            sampling_mode = rows[0].get("sampling_mode")
            interval_s = self._sampling_interval_s(sampling_mode)

            # 该 (station, system) 下：每颗卫星的 {metric: mask} 与 {metric: peak}
            sat_metric_masks: dict[str, dict[str, np.ndarray]] = {}
            sat_metric_peaks: dict[str, dict[str, float | None]] = {}
            # 1D 指标合并到一个虚拟"全卫星"指标桶
            shared_masks: dict[str, np.ndarray] = {}
            shared_peaks: dict[str, float | None] = {}

            # 按 metric 分组（同一指标可能有多日）
            by_metric: dict[str, list[dict]] = {}
            for row in rows:
                m = row.get("metric")
                if m:
                    by_metric.setdefault(m, []).append(row)

            for metric, metric_rows in by_metric.items():
                # 每颗卫星先做该 metric 的多日 OR 合并
                per_sat_union: dict[str, np.ndarray] = {}
                per_sat_peak: dict[str, float | None] = {}
                shared_union: np.ndarray | None = None
                shared_peak: float | None = None

                metric_rows_sorted = sorted(
                    metric_rows, key=lambda r: r.get("sub_task_id") or ""
                )
                for row in metric_rows_sorted:
                    data_path = row.get("data_path")
                    if not data_path:
                        continue
                    masks, peaks, _ = self._detect_potential_event_epochs_per_sat(
                        data_path, metric, sampling_interval_s=interval_s,
                    )
                    if not masks:
                        continue

                    sat_ids = row.get("satellite_ids") or []
                    sys_prefix = _SYS_PREFIX.get(system, "G")

                    for sat_idx, mask in masks.items():
                        if sat_idx == -1:
                            # 一维指标：归入"全卫星共享"
                            if shared_union is None:
                                shared_union = mask.copy()
                            else:
                                n = max(shared_union.shape[0], mask.shape[0])
                                if shared_union.shape[0] != n:
                                    new_m = np.zeros(n, dtype=bool)
                                    new_m[:shared_union.shape[0]] |= shared_union
                                    shared_union = new_m
                                if mask.shape[0] != n:
                                    pad = np.zeros(n, dtype=bool)
                                    pad[:mask.shape[0]] = mask
                                    mask = pad
                                shared_union |= mask
                            pk = peaks.get(sat_idx)
                            if pk is not None:
                                shared_peak = pk if shared_peak is None else max(shared_peak, pk)
                            continue

                        # 二维指标：用真实 PRN 标签，缺则回退到 G01/C02 这类
                        if sat_idx < len(sat_ids) and sat_ids[sat_idx]:
                            sat_label = str(sat_ids[sat_idx])
                        else:
                            sat_label = f"{sys_prefix}{sat_idx + 1:02d}"

                        prev = per_sat_union.get(sat_label)
                        if prev is None:
                            per_sat_union[sat_label] = mask.copy()
                        else:
                            n = max(prev.shape[0], mask.shape[0])
                            if prev.shape[0] != n:
                                new_m = np.zeros(n, dtype=bool)
                                new_m[:prev.shape[0]] |= prev
                                prev = new_m
                            if mask.shape[0] != n:
                                pad = np.zeros(n, dtype=bool)
                                pad[:mask.shape[0]] = mask
                                mask = pad
                            per_sat_union[sat_label] = prev | mask
                        pk = peaks.get(sat_idx)
                        if pk is not None:
                            cur = per_sat_peak.get(sat_label)
                            per_sat_peak[sat_label] = pk if cur is None else max(cur, pk)

                for sat_label, mask in per_sat_union.items():
                    sat_metric_masks.setdefault(sat_label, {})[metric] = mask
                    sat_metric_peaks.setdefault(sat_label, {})[metric] = per_sat_peak.get(sat_label)
                if shared_union is not None:
                    shared_masks[metric] = shared_union
                    shared_peaks[metric] = shared_peak

            # 为该 (station, system) 下的每颗卫星做加权投票
            system_name = sys_names.get(system, system)
            sat_labels = sorted(sat_metric_masks.keys())
            for sat_label in sat_labels:
                metric_masks = dict(sat_metric_masks[sat_label])
                metric_peaks = dict(sat_metric_peaks[sat_label])
                # 把 1D 共享指标合并进来（如果有）
                for m, mk in shared_masks.items():
                    metric_masks.setdefault(m, mk)
                    metric_peaks.setdefault(m, shared_peaks.get(m))

                events = self._aggregate_weighted_events(
                    metric_masks, metric_peaks, interval_s,
                )
                if not events:
                    continue

                key = (station, system_name, sat_label)
                for ev in events:
                    ev = dict(ev)
                    ev["station"] = station
                    ev["system"] = system_name
                    ev["system_code"] = system
                    ev["satellite"] = sat_label
                    all_events.append(ev)
                    events_by_group.setdefault(key, []).append(ev)
                    severity_summary[ev["severity"]] = severity_summary.get(ev["severity"], 0) + 1

        # 按 (station, system, sat) 做 detail 统计
        detail_rows: list[dict] = []
        for (station, system_name, sat_label), evs in sorted(events_by_group.items()):
            detail_rows.append({
                "station": station,
                "system": system_name,
                "satellite": sat_label,
                "event_count": len(evs),
                "strong_count": sum(1 for e in evs if e["severity"] == "STRONG"),
                "moderate_count": sum(1 for e in evs if e["severity"] == "MODERATE"),
                "weak_count": sum(1 for e in evs if e["severity"] == "WEAK"),
                "max_score": max((e["score"] for e in evs), default=0.0),
                "total_duration": round(sum(e["duration_minutes"] for e in evs), 1),
            })

        return {
            "total_events": len(all_events),
            "strong_count": severity_summary["STRONG"],
            "moderate_count": severity_summary["MODERATE"],
            "weak_count": severity_summary["WEAK"],
            "all_events": all_events,
            "events_by_group": events_by_group,
            "detail_rows": detail_rows,
        }

    def _analyze_scintillation_events(self, results: list[dict]) -> dict:
        """六指标加权投票 + 5分钟时间窗口聚合的综合闪烁事件检测。

        流程：
          1. 按 (station_id, system) 分组所有 results
          2. 每个分组下，对每个可用 metric 独立计算潜在事件历元掩码
          3. 对该分组的所有掩码做加权投票 + 窗口聚合，得到该测站的综合事件
          4. 汇总所有测站的事件，按等级和指标统计

        允许指标缺失：只统计该分组实际产出的指标。

        返回字典字段：
            total_events / strong_count / moderate_count / weak_count
            all_events: 全部事件列表（已附加 station/system）
            events_by_station: {station: [events...]}
            metric_trigger_stats: {metric: 触发该指标的事件数}
            available_metrics: 全局参与判定的指标
            missing_metrics: 六个权重指标中未在结果中出现的
            method_meta: 算法元信息（权重、阈值、窗口长度等）
            severity_summary: 等级 -> 计数
        """
        empty = {
            "total_events": 0,
            "strong_count": 0,
            "moderate_count": 0,
            "weak_count": 0,
            "all_events": [],
            "events_by_station": {},
            "metric_trigger_stats": {},
            "available_metrics": [],
            "missing_metrics": sorted(set(METRIC_WEIGHTS.keys())),
            "severity_summary": {"STRONG": 0, "MODERATE": 0, "WEAK": 0},
            "method_meta": self._method_meta(),
            "detail_rows": [],
        }
        if not results:
            return empty

        # ---- 分组 ----
        groups: dict[tuple[str, str], list[dict]] = {}
        for row in results:
            metric = row.get("metric")
            if metric not in METRIC_WEIGHTS:
                continue
            station = row.get("station_id") or "Unknown"
            system = row.get("system") or "GPS"
            groups.setdefault((station, system), []).append(row)

        if not groups:
            return empty

        all_events: list[dict] = []
        events_by_station: dict[str, list[dict]] = {}
        metric_trigger_stats: dict[str, int] = {}
        available_metrics_global: set[str] = set()
        severity_summary = {"STRONG": 0, "MODERATE": 0, "WEAK": 0}

        sys_names = {"GPS": "GPS", "GLO": "GLONASS", "GAL": "Galileo", "BDS": "BeiDou"}

        for (station, system), rows in groups.items():
            # 用任意一条记录推导采样间隔（同一站系采样模式一致）
            sampling_mode = rows[0].get("sampling_mode")
            interval_s = self._sampling_interval_s(sampling_mode)

            # 收集该站系下每个 metric 的潜在事件掩码（合并多日数据，按时间顺序拼接）
            metric_masks: dict[str, np.ndarray] = {}
            metric_peaks: dict[str, float | None] = {}

            # 按 metric 分组并合并所有日期
            by_metric: dict[str, list[dict]] = {}
            for row in rows:
                m = row.get("metric")
                if m:
                    by_metric.setdefault(m, []).append(row)

            for metric, metric_rows in by_metric.items():
                # 一个站系下同一指标可能有多天数据 → 按日期排序后掩码 OR 合并
                mask_union: np.ndarray | None = None
                peak_union: float | None = None
                metric_rows_sorted = sorted(metric_rows, key=lambda r: r.get("sub_task_id") or "")
                for row in metric_rows_sorted:
                    data_path = row.get("data_path")
                    if not data_path:
                        continue
                    mask, peak = self._detect_potential_event_epochs(
                        data_path, metric, sampling_interval_s=interval_s
                    )
                    if mask is None:
                        continue
                    if mask_union is None:
                        mask_union = mask
                    else:
                        # 长度对齐后 OR 合并
                        if mask_union.shape[0] != mask.shape[0]:
                            new_mask = np.zeros(max(mask_union.shape[0], mask.shape[0]), dtype=bool)
                            new_mask[:mask_union.shape[0]] |= mask_union
                            new_mask[:mask.shape[0]] |= mask
                            mask_union = new_mask
                        else:
                            mask_union = mask_union | mask
                    if peak is not None:
                        peak_union = peak if peak_union is None else max(peak_union, peak)

                if mask_union is not None:
                    metric_masks[metric] = mask_union
                    metric_peaks[metric] = peak_union
                    available_metrics_global.add(metric)

            if not metric_masks:
                continue

            # ---- 聚合 ----
            events = self._aggregate_weighted_events(metric_masks, metric_peaks, interval_s)

            # 附加站点/系统标签
            system_name = sys_names.get(system, system)
            for ev in events:
                ev["station"] = station
                ev["system"] = system_name
                ev["system_code"] = system
                all_events.append(ev)
                events_by_station.setdefault(station, []).append(ev)
                severity_summary[ev["severity"]] = severity_summary.get(ev["severity"], 0) + 1
                for m in ev["triggered_metrics"]:
                    metric_trigger_stats[m] = metric_trigger_stats.get(m, 0) + 1

        missing_metrics = sorted(set(METRIC_WEIGHTS.keys()) - available_metrics_global)

        # 按站点统计明细
        detail_rows: list[dict] = []
        for station, events in sorted(events_by_station.items()):
            row = {
                "station": station,
                "event_count": len(events),
                "strong_count": sum(1 for e in events if e["severity"] == "STRONG"),
                "moderate_count": sum(1 for e in events if e["severity"] == "MODERATE"),
                "weak_count": sum(1 for e in events if e["severity"] == "WEAK"),
                "max_score": max((e["score"] for e in events), default=0.0),
                "total_duration": round(sum(e["duration_minutes"] for e in events), 1),
            }
            detail_rows.append(row)

        return {
            "total_events": len(all_events),
            "strong_count": severity_summary["STRONG"],
            "moderate_count": severity_summary["MODERATE"],
            "weak_count": severity_summary["WEAK"],
            "all_events": all_events,
            "events_by_station": events_by_station,
            "metric_trigger_stats": metric_trigger_stats,
            "available_metrics": sorted(available_metrics_global),
            "missing_metrics": missing_metrics,
            "severity_summary": severity_summary,
            "method_meta": self._method_meta(),
            "detail_rows": detail_rows,
        }

    @staticmethod
    def _method_meta() -> dict:
        """事件检测算法元数据，供报告展示。"""
        return {
            "weights": dict(METRIC_WEIGHTS),
            "thresholds": {m: t[0] for m, t in METRIC_THRESHOLDS.items()},
            "min_trigger_metrics": MIN_TRIGGER_METRICS,
            "score_moderate": EVENT_SCORE_MODERATE,
            "score_strong": EVENT_SCORE_STRONG,
            "event_window_min": EVENT_WINDOW_MIN,
            "min_event_duration_min": MIN_EVENT_DURATION_MIN,
            "method_name": "WEIGHTED_VOTE_V2",
        }

    # ------------------------------------------------------------------
    # 报告图表生成（时序图 / 区域地图）
    # ------------------------------------------------------------------

    @staticmethod
    def _ecef_to_lla(x: float, y: float, z: float) -> tuple[float, float]:
        """ECEF X,Y,Z (m) → 大地纬经度 (deg)。WGS-84 迭代法。"""
        import math
        a = 6378137.0
        f = 1.0 / 298.257223563
        b = a * (1 - f)
        e2 = 1 - (b / a) ** 2
        lon = math.atan2(y, x)
        p = math.sqrt(x * x + y * y)
        lat = math.atan2(z, p * (1 - e2))
        for _ in range(10):
            nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
            lat = math.atan2(z + e2 * nu * math.sin(lat), p)
        return math.degrees(lat), math.degrees(lon)

    def _collect_station_coords(self, results: list[dict]) -> list[dict]:
        """从 station_repo 收集 results 涉及到的所有测站经纬度。

        若坐标看起来是 ECEF (|lat|>180 或 |lon|>180)，自动转大地坐标。
        返回 [{"station_code", "latitude", "longitude"}, ...]，无 station_repo
        或无可用坐标时返回空列表。
        """
        if self.station_repo is None:
            return []
        project_ids = {row.get("project_id") for row in results if row.get("project_id")}
        out: list[dict] = []
        seen: set[str] = set()
        for pid in project_ids:
            if not pid:
                continue
            try:
                stations = self.station_repo.list_by_project(pid)
            except Exception:
                continue
            for sta in stations:
                code = (sta.station_code or "").strip()
                if not code or code in seen:
                    continue
                lat = sta.latitude
                lon = sta.longitude
                if lat is None or lon is None:
                    continue
                lat = float(lat)
                lon = float(lon)
                # ECEF → LLA fallback (mirrors visualization_page._ensure_geographic)
                if abs(lat) > 180 or abs(lon) > 180:
                    h = float(sta.height or 0.0)
                    try:
                        lat, lon = self._ecef_to_lla(lat, lon, h)
                    except Exception:
                        continue
                seen.add(code)
                out.append({
                    "station_code": code,
                    "latitude": lat,
                    "longitude": lon,
                })
        return out

    @staticmethod
    def _station_bounds_for(
        all_stations: list[dict],
        target_codes: set[str] | None = None,
        lat_pad: float = 8.0,
        lon_pad: float = 12.0,
    ) -> tuple[float, float, float, float] | None:
        """取所有测站（或指定 station_code 集合）的经纬度边界，附加 pad。

        与 visualization_page._build_ipp_grid 中的缩放策略保持一致：
            lat_pad=8°, lon_pad=12°（再夹到 ±90 / ±180）。
        无可用坐标时返回 None。
        """
        if not all_stations:
            return None
        if target_codes:
            picks = [s for s in all_stations
                     if (s.get("station_code") or "").upper() in target_codes]
        else:
            picks = list(all_stations)
        if not picks:
            picks = list(all_stations)  # fallback：用全部测站
        lats = [s["latitude"] for s in picks if s.get("latitude") is not None]
        lons = [s["longitude"] for s in picks if s.get("longitude") is not None]
        if not lats or not lons:
            return None
        lat_lo = max(-90.0, min(lats) - lat_pad)
        lat_hi = min(90.0, max(lats) + lat_pad)
        lon_lo = max(-180.0, min(lons) - lon_pad)
        lon_hi = min(180.0, max(lons) + lon_pad)
        return lat_lo, lat_hi, lon_lo, lon_hi

    def _generate_series_image(
        self,
        result_row: dict,
        output_dir: Path,
    ) -> str | None:
        """为单条 result 生成学术风格时序图 PNG，返回文件路径。"""
        from matplotlib.figure import Figure

        data_path = result_row.get("data_path")
        if not data_path:
            return None

        try:
            store = self.result_store or ResultStore()
            p = Path(data_path)
            if not p.exists():
                parquet_p = p.with_suffix(".parquet")
                if parquet_p.exists():
                    p = parquet_p
                else:
                    return None
            data = store.load(str(p))
            if "values" not in data:
                return None

            values = np.asarray(data["values"], dtype=float)
            time_axis = np.asarray(data.get("time", np.arange(values.shape[0])), dtype=float)
            if time_axis.shape[0] != values.shape[0]:
                time_axis = np.arange(values.shape[0], dtype=float)

            metric = result_row.get("metric", "")
            station = result_row.get("station_id", "-")
            system = result_row.get("system", "-")
            sat_ids = result_row.get("satellite_ids") or []
            info = METRIC_INFO.get(metric, {})
            y_label = info.get("label", "Value")
            threshold = info.get("threshold")

            fig = Figure(figsize=(10, 4.5), dpi=200, facecolor="white")
            ax = fig.add_subplot(1, 1, 1)
            ax.set_facecolor("white")

            # 学术配色
            colors = ["#0072B2", "#D55E00", "#009E73", "#CC79A7",
                      "#56B4E9", "#E69F00", "#F0E442", "#000000"]

            if values.ndim == 1:
                ax.plot(time_axis, values, color=colors[0], linewidth=0.8, label=metric)
            elif values.ndim >= 2:
                n_cols = min(values.shape[1], 8)
                _SYS_PREFIX = {"GPS": "G", "GLO": "R", "GAL": "E", "BDS": "C"}
                sys_prefix = _SYS_PREFIX.get(system, "G")
                for col in range(n_cols):
                    col_data = values[:, col]
                    if np.isfinite(col_data).sum() < 2:
                        continue
                    label = (sat_ids[col] if col < len(sat_ids) and sat_ids[col]
                             else f"{sys_prefix}{col + 1:02d}")
                    ax.plot(time_axis, col_data, color=colors[col % len(colors)],
                            linewidth=0.6, label=label)
                # 均值虚线
                finite = np.isfinite(values)
                counts = finite.sum(axis=1)
                sums = np.where(finite, values, 0.0).sum(axis=1)
                mean_val = np.full(values.shape[0], np.nan, dtype=float)
                np.divide(sums, counts, out=mean_val, where=counts > 0)
                ax.plot(time_axis, mean_val, color="#404040",
                        linewidth=0.5, linestyle="--", label="Mean")

            if threshold is not None:
                ax.axhline(y=threshold, color="#D55E00", linestyle=":",
                           linewidth=1.0, label=f"Threshold ({threshold})")

            ax.set_title(f"{metric} - {station} ({system})",
                         fontsize=11, fontweight="bold", fontfamily="serif")
            ax.set_xlabel("Epoch", fontsize=9, fontfamily="serif")
            ax.set_ylabel(y_label, fontsize=9, fontfamily="serif")
            ax.tick_params(labelsize=8, colors="#333333")
            ax.grid(True, color="#e0e0e0", linewidth=0.3, alpha=0.8)
            for spine in ax.spines.values():
                spine.set_color("#333333")
                spine.set_linewidth(0.5)
            ax.legend(loc="upper right", fontsize=7, framealpha=0.9,
                      edgecolor="#cccccc", fancybox=False)
            fig.tight_layout()

            output_dir.mkdir(parents=True, exist_ok=True)
            out_path = output_dir / f"{metric}_{station}_{system}_series.png"
            fig.savefig(str(out_path), format="png", facecolor="white")
            return str(out_path)
        except Exception as exc:  # noqa: BLE001
            print(f"[report] _generate_series_image failed for "
                  f"{result_row.get('metric')}@{result_row.get('station_id')}: {exc}")
            return None

    def _generate_map_image(
        self,
        result_row: dict,
        output_dir: Path,
        all_stations: list[dict] | None = None,
    ) -> str | None:
        """为 ROTI/DIXSG 生成24小时区域地图 PNG，返回文件路径。

        ``all_stations`` 是当前任务涉及的测站经纬度列表，用于把 ROTI 区域地图
        的显示范围裁剪到测站附近（与可视化页面行为一致），避免渲染整个全球。
        """
        data_path = result_row.get("data_path")
        if not data_path:
            return None

        metric = result_row.get("metric", "")
        station = result_row.get("station_id", "-")
        system = result_row.get("system", "-")
        info = METRIC_INFO.get(metric, {})
        unit = info.get("unit", "")

        try:
            from isd.ui.widgets.map_widget import render_composite_24h
        except Exception as exc:
            print(f"[report] render_composite_24h import failed: {exc}")
            return None

        try:
            store = self.result_store or ResultStore()
            p = Path(data_path)
            if not p.exists():
                parquet_p = p.with_suffix(".parquet")
                if parquet_p.exists():
                    p = parquet_p
                else:
                    return None
            data = store.load(str(p))

            output_dir.mkdir(parents=True, exist_ok=True)
            out_path = output_dir / f"{metric}_{station}_{system}_map.png"

            # ---- DIXSG: 3D grid 已经准备好 ----
            if metric == "DIXSG":
                if "grid" not in data:
                    return None
                grid = np.asarray(data["grid"], dtype=float)
                if grid.ndim != 3 or grid.shape[0] != 24:
                    return None

                lat_range = data.get("lat_range")
                lon_range = data.get("lon_range")
                if lat_range is not None and lon_range is not None:
                    lat_range_v = np.asarray(lat_range).flatten()
                    lon_range_v = np.asarray(lon_range).flatten()
                    lat_lo, lat_hi = float(lat_range_v[0]), float(lat_range_v[1])
                    lon_lo, lon_hi = float(lon_range_v[0]), float(lon_range_v[1])
                else:
                    lat_lo, lat_hi = -60.0, 80.0
                    lon_lo, lon_hi = -180.0, 180.0

                nlat = grid.shape[1]
                nlon = grid.shape[2]
                lat_edges = np.linspace(lat_lo, lat_hi, nlat + 1)
                lon_edges = np.linspace(lon_lo, lon_hi, nlon + 1)

                finite = grid[np.isfinite(grid)]
                vmax = max(float(np.nanpercentile(finite, 98)) if finite.size > 0 else 1.0, 0.01)

                frame_info = {
                    "lat_edges": lat_edges,
                    "lon_edges": lon_edges,
                    "lat_lo": lat_lo, "lat_hi": lat_hi,
                    "lon_lo": lon_lo, "lon_hi": lon_hi,
                    "stations": [],
                    "metric": f"{metric} - {station}",
                    "unit": unit,
                    "vmin": 0.0,
                    "vmax": vmax,
                }
                render_composite_24h(frame_info, grid, str(out_path), fmt="png")
                return str(out_path)

            # ---- ROTI: 从 values + ipp_b + ipp_l 构建 grid_3d ----
            if metric == "ROTI":
                if "values" not in data or "ipp_b" not in data or "ipp_l" not in data:
                    return None
                r_values = np.asarray(data["values"], dtype=float)
                ipp_b = np.asarray(data["ipp_b"], dtype=float)
                ipp_l = np.asarray(data["ipp_l"], dtype=float)
                if r_values.shape != ipp_b.shape or r_values.shape != ipp_l.shape:
                    return None
                if r_values.ndim != 2:
                    return None

                all_lat = ipp_b[np.isfinite(ipp_b)].ravel()
                all_lon = ipp_l[np.isfinite(ipp_l)].ravel()
                if all_lat.size == 0 or all_lon.size == 0:
                    return None

                grid_res = 1.0
                # 优先使用任务中所有测站的经纬度边界把 ROTI 区域图缩放到测站附近
                # （与 ROTI / 其他指标在可视化页面的行为一致：lat ±8°, lon ±12°）。
                # 没有测站坐标时回退到 IPP 数据自身范围。
                bounds = self._station_bounds_for(
                    all_stations or [],
                    lat_pad=8.0,
                    lon_pad=12.0,
                )
                if bounds is not None:
                    lat_lo, lat_hi, lon_lo, lon_hi = bounds
                else:
                    lat_lo = max(-90.0, float(np.min(all_lat)) - 5.0)
                    lat_hi = min(90.0, float(np.max(all_lat)) + 5.0)
                    lon_lo = max(-180.0, float(np.min(all_lon)) - 8.0)
                    lon_hi = min(180.0, float(np.max(all_lon)) + 8.0)

                lat_min = float(lat_lo)
                lon_min = float(lon_lo)
                lat_edges = np.arange(lat_lo, lat_hi + grid_res * 0.5, grid_res)
                lon_edges = np.arange(lon_lo, lon_hi + grid_res * 0.5, grid_res)
                n_hours = 24
                nlat = len(lat_edges) - 1
                nlon = len(lon_edges) - 1
                grid_3d = np.full((n_hours, nlat, nlon), np.nan, dtype=float)

                n_epochs = r_values.shape[0]
                ep_per_hour = max(1, n_epochs // n_hours)
                for h_idx in range(n_hours):
                    s_idx = h_idx * ep_per_hour
                    e_idx = min(s_idx + ep_per_hour, n_epochs)
                    if s_idx >= n_epochs:
                        continue
                    seg_lats = ipp_b[s_idx:e_idx]
                    seg_lons = ipp_l[s_idx:e_idx]
                    seg_vals = r_values[s_idx:e_idx]
                    valid = (np.isfinite(seg_lats) & np.isfinite(seg_lons)
                             & np.isfinite(seg_vals))
                    lat_v = seg_lats[valid].ravel()
                    lon_v = seg_lons[valid].ravel()
                    val_v = seg_vals[valid].ravel()
                    if lat_v.size == 0:
                        continue
                    # 与 visualization_page._grid_binning 保持一致的 ceil-1 索引公式
                    lat_idx = np.ceil((lat_v - lat_min) / grid_res).astype(int) - 1
                    lon_idx = np.ceil((lon_v - lon_min) / grid_res).astype(int) - 1
                    in_bounds = (lat_idx >= 0) & (lat_idx < nlat) & (lon_idx >= 0) & (lon_idx < nlon)
                    lat_idx = lat_idx[in_bounds]
                    lon_idx = lon_idx[in_bounds]
                    val_v = val_v[in_bounds]
                    if lat_idx.size == 0:
                        continue
                    # 与 _grid_binning 相同的先占再平滑策略
                    empty_mask = np.isnan(grid_3d[h_idx, lat_idx, lon_idx])
                    grid_3d[h_idx, lat_idx[empty_mask], lon_idx[empty_mask]] = val_v[empty_mask]
                    filled_mask = ~empty_mask
                    if filled_mask.any():
                        grid_3d[h_idx, lat_idx[filled_mask], lon_idx[filled_mask]] = (
                            grid_3d[h_idx, lat_idx[filled_mask], lon_idx[filled_mask]]
                            + val_v[filled_mask]
                        ) / 2.0

                # 与可视化页面一致：用 P98 而非 nanmax 做 vmax，
                # 避免少数离群格点把整个色标撑宽，导致正常值显得像 0。
                finite = grid_3d[np.isfinite(grid_3d)]
                vmax = float(np.nanpercentile(finite, 98)) if finite.size > 0 else 1.0
                vmax = max(vmax, 0.01)

                frame_info = {
                    "lat_edges": lat_edges,
                    "lon_edges": lon_edges,
                    "lat_lo": lat_lo, "lat_hi": lat_hi,
                    "lon_lo": lon_lo, "lon_hi": lon_hi,
                    "stations": [],
                    "metric": f"{metric} - {station}",
                    "unit": unit,
                    "vmin": 0.0,
                    "vmax": vmax,
                }
                render_composite_24h(frame_info, grid_3d, str(out_path), fmt="png")
                return str(out_path)

            return None
        except Exception as exc:  # noqa: BLE001
            print(f"[report] _generate_map_image failed for {metric}@{station}: {exc}")
            return None

    def _generate_report_images(
        self,
        results: list[dict],
        work_dir: Path,
    ) -> dict[tuple[str, str], str]:
        """为报告生成可视化图片（时序图 + 区域地图）。

        每个测站每个指标只生成一张图（按 (station_id, metric) 去重）。
        规则：ROTI/DIXSG → 区域地图；其余 → 时序图。

        Returns:
            {(station_id, metric): image_path}
        """
        image_map: dict[tuple[str, str], str] = {}
        seen: set[tuple[str, str]] = set()

        # 收集本次任务/项目涉及的测站经纬度，用于把 ROTI 区域图的显示范围
        # 缩放到测站附近（与 DIXSG / 可视化页面表现一致）。
        all_stations = self._collect_station_coords(results)

        for row in results:
            station = row.get("station_id") or "-"
            metric = row.get("metric") or ""
            if not metric:
                continue
            key = (station, metric)
            if key in seen:
                continue
            seen.add(key)

            if metric in MAP_METRICS:
                img_path = self._generate_map_image(row, work_dir, all_stations=all_stations)
            else:
                img_path = self._generate_series_image(row, work_dir)
            if img_path:
                image_map[key] = img_path

        return image_map

    # ------------------------------------------------------------------
    # HTML report generation
    # ------------------------------------------------------------------

    def _export_html(self, preview: dict, out: Path) -> None:
        html = self._build_html(preview)
        out.write_text(html, encoding="utf-8")

    def _export_pdf(self, preview: dict, out: Path) -> None:
        """Export report as PDF using reportlab (primary) or weasyprint (fallback)."""
        try:
            # Try reportlab first (better Windows compatibility)
            import reportlab  # noqa: F401
            self._export_pdf_reportlab(preview, out)
        except ImportError:
            # Fallback: try using weasyprint if reportlab is not available
            try:
                from weasyprint import HTML
                html_content = self._build_html(preview)
                HTML(string=html_content).write_pdf(out)
            except ImportError:
                raise ImportError(
                    "PDF export requires 'reportlab' or 'weasyprint' library. "
                    "Install with: pip install reportlab  OR  pip install weasyprint"
                )

    def _export_pdf_reportlab(self, preview: dict, out: Path) -> None:
        """PDF export using reportlab with Chinese font support."""
        import shutil
        import tempfile
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib import colors
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.enums import TA_CENTER
        import os

        # Register Chinese font (try multiple common fonts)
        chinese_font = None
        font_paths = [
            "C:/Windows/Fonts/msyh.ttc",  # Microsoft YaHei
            "C:/Windows/Fonts/simsun.ttc",  # SimSun
            "C:/Windows/Fonts/simhei.ttf",  # SimHei
        ]

        for font_path in font_paths:
            if os.path.exists(font_path):
                try:
                    pdfmetrics.registerFont(TTFont('ChineseFont', font_path))
                    chinese_font = 'ChineseFont'
                    break
                except Exception:
                    continue

        # Fallback to Helvetica if no Chinese font found
        if not chinese_font:
            chinese_font = 'Helvetica'

        # Create custom styles with Chinese font
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(
            name='ChineseTitle',
            parent=styles['Title'],
            fontName=chinese_font,
            fontSize=24,
            alignment=TA_CENTER,
            spaceAfter=12,
        ))
        styles.add(ParagraphStyle(
            name='ChineseHeading',
            parent=styles['Heading2'],
            fontName=chinese_font,
            fontSize=16,
            spaceAfter=10,
        ))
        styles.add(ParagraphStyle(
            name='ChineseNormal',
            parent=styles['Normal'],
            fontName=chinese_font,
            fontSize=10,
        ))
        styles.add(ParagraphStyle(
            name='ChineseSubHeading',
            parent=styles['Heading3'],
            fontName=chinese_font,
            fontSize=12,
            spaceAfter=6,
        ))
        cell_style = ParagraphStyle(
            name='CellText',
            parent=styles['Normal'],
            fontName=chinese_font,
            fontSize=8,
            leading=10,
        )
        cell_style_header = ParagraphStyle(
            name='CellHeader',
            parent=styles['Normal'],
            fontName=chinese_font,
            fontSize=8,
            leading=10,
            textColor=colors.whitesmoke,
        )
        cell_style_label = ParagraphStyle(
            name='CellLabel',
            parent=styles['Normal'],
            fontName=chinese_font,
            fontSize=8,
            leading=10,
        )

        def _p(text: str, style: ParagraphStyle = cell_style) -> Paragraph:
            return Paragraph(str(text), style)

        def _ph(text: str) -> Paragraph:
            return Paragraph(str(text), cell_style_header)

        doc = SimpleDocTemplate(str(out), pagesize=A4, topMargin=0.75*inch, bottomMargin=0.75*inch)
        story = []

        summary = preview["summary"]
        options = preview.get("options", {})
        cards = preview.get("resultCards", [])
        title = options.get("title") or "电离层闪烁指数监测报告"
        now_str = datetime.now().strftime("%Y年%m月%d日 %H:%M")

        # Title
        story.append(Paragraph(title, styles['ChineseTitle']))
        story.append(Paragraph(f"报告生成时间: {now_str}", styles['ChineseNormal']))
        story.append(Spacer(1, 0.3*inch))

        # ---- 1. 概述 ----
        story.append(Paragraph("1. 概述", styles['ChineseHeading']))
        overview_data = [
            [_p("结果总数", cell_style_label), _p(f"{summary['resultCount']} 条")],
            [_p("涉及站点", cell_style_label), _p("、".join(summary["stations"]) if summary["stations"] else "无")],
            [_p("处理链级别", cell_style_label), _p("、".join(CHAIN_NAMES.get(c, c) for c in summary["chainLevels"]) if summary["chainLevels"] else "-")],
            [_p("采样模式", cell_style_label), _p("、".join(SAMPLING_NAMES.get(s, s) for s in summary["samplingModes"]) if summary["samplingModes"] else "-")],
        ]
        t = Table(overview_data, colWidths=[2*inch, 4.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('FONTNAME', (0, 0), (-1, -1), chinese_font),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.3*inch))

        # ---- 2. 指标统计 ----
        story.append(Paragraph("2. 指标统计", styles['ChineseHeading']))
        metrics_data = [[_ph("指标名称"), _ph("结果数量"), _ph("单位"), _ph("告警阈值")]]
        for metric_key, count in sorted(summary["metricsBreakdown"].items()):
            name = METRIC_NAMES.get(metric_key, metric_key)
            unit = METRIC_UNITS.get(metric_key, "-")
            threshold_info = METRIC_THRESHOLDS.get(metric_key)
            threshold_text = f'{threshold_info[0]} {unit} ({threshold_info[1]})' if threshold_info else "-"
            metrics_data.append([_p(name), _p(str(count)), _p(unit), _p(threshold_text)])

        t = Table(metrics_data, colWidths=[2.2*inch, 1.0*inch, 1.0*inch, 2.3*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2980b9')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, 0), (-1, -1), chinese_font),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.3*inch))

        # ---- 3. 各站详细数据 ----
        # 准备每个测站每个指标的可视化图片（使用临时目录，PDF 嵌入后自动清理）
        raw_results = preview.get("rawResults") or []
        img_dir = Path(tempfile.mkdtemp(prefix="isd_report_pdf_", dir=str(out.parent)))
        image_map = self._generate_report_images(raw_results, img_dir) if raw_results else {}

        stations_map: dict[str, list[dict]] = {}
        for card in cards:
            sid = card.get("station") or "未知"
            stations_map.setdefault(sid, []).append(card)

        for sid in sorted(stations_map.keys()):
            station_cards = stations_map[sid]
            story.append(Paragraph(f"测站: {sid}", styles['ChineseSubHeading']))
            detail_data = [[_ph("指标"), _ph("卫星系统"), _ph("最小值"), _ph("最大值"), _ph("均值"), _ph("P95"), _ph("阈值"), _ph("事件数"), _ph("评估")]]
            for card in station_cards:
                metric = card.get("metric", "-")
                metric_name = METRIC_NAMES.get(metric, metric)
                unit = METRIC_UNITS.get(metric, "")
                sys_name = SYSTEM_NAMES.get(card.get("system"), card.get("system") or "-")
                stats = card.get("stats", {})

                min_v = stats.get("min")
                max_v = stats.get("max")
                mean_v = stats.get("mean")
                p95_v = stats.get("p95")
                ev = stats.get("eventCount")
                min_text = f"{min_v:.4f}" if min_v is not None else "-"
                max_text = f"{max_v:.4f}" if max_v is not None else "-"
                mean_text = f"{mean_v:.4f}" if mean_v is not None else "-"
                p95_text = f"{p95_v:.4f}" if p95_v is not None else "-"
                ev_text = str(ev) if ev is not None else "-"

                threshold_info = METRIC_THRESHOLDS.get(metric)
                threshold_text = f'{threshold_info[0]} {unit}' if threshold_info else "-"
                threshold_val = threshold_info[0] if threshold_info else None

                assessment = "-"
                if mean_v is not None and threshold_val is not None:
                    if mean_v > threshold_val:
                        assessment = "超出阈值"
                    elif max_v is not None and max_v > threshold_val:
                        assessment = "部分超出"
                    else:
                        assessment = "正常"

                detail_data.append([_p(metric_name), _p(sys_name), _p(min_text), _p(max_text), _p(mean_text), _p(p95_text), _p(threshold_text), _p(ev_text), _p(assessment)])

            t = Table(detail_data, colWidths=[1.2*inch, 0.7*inch, 0.65*inch, 0.65*inch, 0.65*inch, 0.65*inch, 0.65*inch, 0.55*inch, 0.7*inch])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#34495e')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                ('FONTSIZE', (0, 0), (-1, -1), 7),
                ('LEFTPADDING', (0, 0), (-1, -1), 3),
                ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ]))
            story.append(t)
            story.append(Spacer(1, 0.15*inch))

            # 嵌入该测站每个指标的可视化图（按固定指标顺序排列，每次一致）
            from reportlab.platypus import Image as RLImage
            ordered_cards = sorted(
                station_cards,
                key=lambda c: METRIC_DISPLAY_ORDER.get(c.get("metric", ""), 99),
            )
            for card in ordered_cards:
                metric = card.get("metric") or ""
                img_path = image_map.get((sid, metric))
                if not img_path or not Path(img_path).exists():
                    continue
                metric_name = METRIC_NAMES.get(metric, metric)
                chart_kind = "区域地图" if metric in MAP_METRICS else "时序图"
                story.append(Paragraph(
                    f"图: {metric_name} - {sid} {chart_kind}",
                    styles['ChineseNormal'],
                ))
                try:
                    if metric in MAP_METRICS:
                        # 地图原始比例 16:22 → 缩放至 4.6 x 6.3 英寸
                        img = RLImage(img_path, width=4.6*inch, height=6.3*inch)
                    else:
                        # 时序图比例 10:4.5 → 缩放至 6.5 x 2.92 英寸
                        img = RLImage(img_path, width=6.5*inch, height=2.92*inch)
                    img.hAlign = 'CENTER'
                    story.append(img)
                    story.append(Spacer(1, 0.18*inch))
                except Exception as exc:  # noqa: BLE001
                    print(f"[report] embed image failed for {metric}@{sid}: {exc}")
            story.append(Spacer(1, 0.1*inch))

        # ---- 4. 电离层闪烁事件分析（六指标加权投票 + 时间窗口聚合） ----
        story.append(Paragraph("4. 电离层闪烁事件分析", styles['ChineseHeading']))
        scint_events = preview.get("scintillationEvents")
        configured_metrics = set(summary.get("metricsBreakdown", {}).keys())
        scint_metric_overlap = configured_metrics & set(METRIC_WEIGHTS.keys())

        # 算法说明
        method_desc = (
            "采用<b>六指标加权投票 + 5分钟时间窗口聚合</b>综合判定闪烁事件。"
            "每个指标先独立检测连续超阈值≥2分钟的潜在事件历元；"
            "再以5分钟滑动窗口聚合：窗口内同时触发≥2个指标视为一次闪烁事件，"
            "相邻间隔≤5分钟的事件自动合并。"
            "事件得分 = Σ(触发指标 × 权重)，<b>≥0.5 为中等事件</b>，<b>≥0.75 为强事件</b>；"
            "SIGMA_PHI_F + S4C 同时触发直接判定为强事件。"
        )
        story.append(Paragraph(method_desc, styles['ChineseNormal']))
        story.append(Spacer(1, 0.12*inch))

        # 指标权重与阈值表
        story.append(Paragraph("指标权重与阈值", styles['ChineseSubHeading']))
        weight_data = [[_ph("指标"), _ph("权重"), _ph("阈值"), _ph("单位"), _ph("说明")]]
        weight_desc = {
            "SIGMA_PHI_F": "相位闪烁 - 最直接最重要",
            "S4C": "振幅闪烁 - 经典指标",
            "ROTI": "中尺度扰动强指示器",
            "AATR": "高度角校正后TEC率",
            "IAATR": "瞬时AATR",
            "DIXSG": "区域扰动，空间属性强",
        }
        for m in ["SIGMA_PHI_F", "S4C", "ROTI", "AATR", "IAATR", "DIXSG"]:
            w = METRIC_WEIGHTS.get(m, 0)
            thr = METRIC_THRESHOLDS.get(m, (None,))[0]
            unit = METRIC_UNITS.get(m, "-")
            weight_data.append([
                _p(m), _p(f"{w:.2f}"),
                _p(f"{thr}" if thr is not None else "-"),
                _p(unit), _p(weight_desc.get(m, "-")),
            ])
        t = Table(weight_data, colWidths=[1.1*inch, 0.7*inch, 0.8*inch, 0.9*inch, 2.7*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2980b9')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, 0), (-1, -1), chinese_font),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.15*inch))

        if scint_events:
            total_events = scint_events.get('total_events', 0)
            strong_n = scint_events.get('strong_count', 0)
            moderate_n = scint_events.get('moderate_count', 0)
            weak_n = scint_events.get('weak_count', 0)
            available = scint_events.get('available_metrics', [])
            missing = scint_events.get('missing_metrics', [])

            # 总览表
            story.append(Paragraph("综合判定结果", styles['ChineseSubHeading']))
            avail_text = "、".join(available) if available else "无"
            miss_text = "、".join(missing) if missing else "无"
            overview_data = [
                [_p("事件总数", cell_style_label), _p(f"{total_events}")],
                [_p("强闪烁事件", cell_style_label), _p(f"{strong_n}")],
                [_p("中等闪烁事件", cell_style_label), _p(f"{moderate_n}")],
                [_p("弱闪烁事件 (≥2指标触发但得分<0.5)", cell_style_label), _p(f"{weak_n}")],
                [_p("参与判定的指标", cell_style_label), _p(avail_text)],
                [_p("缺失指标", cell_style_label), _p(miss_text)],
            ]
            t = Table(overview_data, colWidths=[2.5*inch, 4.0*inch])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ]))
            story.append(t)
            story.append(Spacer(1, 0.15*inch))

            # 指标触发频次统计
            trigger_stats = scint_events.get('metric_trigger_stats', {})
            if trigger_stats:
                story.append(Paragraph("各指标参与触发事件的频次", styles['ChineseSubHeading']))
                trig_data = [[_ph("指标"), _ph("权重"), _ph("触发事件数"), _ph("占比")]]
                for m in sorted(trigger_stats.keys(), key=lambda x: -trigger_stats[x]):
                    count = trigger_stats[m]
                    pct = (count / total_events * 100.0) if total_events else 0.0
                    trig_data.append([
                        _p(m), _p(f"{METRIC_WEIGHTS.get(m, 0):.2f}"),
                        _p(str(count)), _p(f"{pct:.1f}%"),
                    ])
                t = Table(trig_data, colWidths=[1.6*inch, 1.0*inch, 1.5*inch, 1.0*inch])
                t.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#34495e')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                    ('FONTSIZE', (0, 0), (-1, -1), 8),
                    ('LEFTPADDING', (0, 0), (-1, -1), 4),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 4),
                ]))
                story.append(t)
                story.append(Spacer(1, 0.15*inch))

            if total_events > 0:
                # 按站点统计
                detail_rows = scint_events.get('detail_rows', [])
                if detail_rows:
                    story.append(Paragraph("按站点统计", styles['ChineseSubHeading']))
                    stat_data = [[_ph("站点"), _ph("事件总数"), _ph("强"), _ph("中等"), _ph("弱"), _ph("最高得分"), _ph("总持续(分钟)")]]
                    for row in detail_rows:
                        stat_data.append([
                            _p(row['station']),
                            _p(str(row['event_count'])),
                            _p(str(row['strong_count'])),
                            _p(str(row['moderate_count'])),
                            _p(str(row['weak_count'])),
                            _p(f"{row['max_score']:.2f}"),
                            _p(f"{row['total_duration']:.1f}"),
                        ])
                    t = Table(stat_data, colWidths=[1.0*inch, 1.0*inch, 0.6*inch, 0.8*inch, 0.6*inch, 1.0*inch, 1.3*inch])
                    t.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2980b9')),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                        ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                        ('FONTSIZE', (0, 0), (-1, -1), 8),
                        ('LEFTPADDING', (0, 0), (-1, -1), 4),
                        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
                    ]))
                    story.append(t)
                    story.append(Spacer(1, 0.15*inch))

                # 按测站/导航系统/卫星统计（与 TXT 报告一致）
                per_sat = preview.get('scintillationEventsPerSat') or {}
                per_sat_detail = per_sat.get('detail_rows', [])
                per_sat_groups = per_sat.get('events_by_group', {})
                if per_sat_detail:
                    story.append(Paragraph("按测站/导航系统/卫星统计", styles['ChineseSubHeading']))
                    sat_stat_data = [[_ph("站点"), _ph("系统"), _ph("卫星"), _ph("事件数"),
                                      _ph("强"), _ph("中等"), _ph("弱"), _ph("最高得分"), _ph("总持续(分钟)")]]
                    for row in per_sat_detail:
                        sat_stat_data.append([
                            _p(row['station']),
                            _p(row['system']),
                            _p(row['satellite']),
                            _p(str(row['event_count'])),
                            _p(str(row['strong_count'])),
                            _p(str(row['moderate_count'])),
                            _p(str(row['weak_count'])),
                            _p(f"{row['max_score']:.2f}"),
                            _p(f"{row['total_duration']:.1f}"),
                        ])
                    t = Table(sat_stat_data, colWidths=[0.7*inch, 0.7*inch, 0.6*inch, 0.6*inch, 0.4*inch, 0.6*inch, 0.4*inch, 0.7*inch, 0.9*inch])
                    t.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2980b9')),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                        ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                        ('FONTSIZE', (0, 0), (-1, -1), 7),
                        ('LEFTPADDING', (0, 0), (-1, -1), 3),
                        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
                    ]))
                    story.append(t)
                    story.append(Spacer(1, 0.15*inch))

                # 综合事件详情（按测站/导航系统/卫星分组，展示全部事件，与 TXT 报告一致）
                total_per_sat_events = per_sat.get('total_events', 0)
                if per_sat_groups:
                    story.append(Paragraph(
                        f"综合事件详情（按测站/导航系统/卫星分组，展示全部 {total_per_sat_events} 个事件）",
                        styles['ChineseSubHeading'],
                    ))
                    event_data = [[_ph("站点"), _ph("系统"), _ph("卫星"),
                                   _ph("开始时间"), _ph("结束时间"),
                                   _ph("持续(分钟)"), _ph("等级"), _ph("得分"), _ph("触发指标")]]

                    # 等级样式
                    severity_styles = {
                        "STRONG": ParagraphStyle(
                            name='SevStrong', parent=cell_style, textColor=colors.HexColor('#c0392b'),
                            fontName=chinese_font,
                        ),
                        "MODERATE": ParagraphStyle(
                            name='SevModerate', parent=cell_style, textColor=colors.HexColor('#e67e22'),
                            fontName=chinese_font,
                        ),
                        "WEAK": ParagraphStyle(
                            name='SevWeak', parent=cell_style, textColor=colors.HexColor('#2980b9'),
                            fontName=chinese_font,
                        ),
                    }

                    for key in sorted(per_sat_groups.keys()):
                        station, system_name, sat_label = key
                        grp_events = sorted(
                            per_sat_groups[key],
                            key=lambda e: (-e['score'], e.get('start_epoch', 0)),
                        )
                        for ev in grp_events:
                            sev = ev.get('severity', 'WEAK')
                            sev_label = SEVERITY_NAMES.get(sev, sev)
                            if ev.get('sigma_s4c_co_triggered'):
                                sev_label += "(σφ+S4C)"
                            triggered = "、".join(ev.get('triggered_metrics', []))
                            event_data.append([
                                _p(station),
                                _p(system_name),
                                _p(sat_label),
                                _p(ev.get('start_time', '-')),
                                _p(ev.get('end_time', '-')),
                                _p(f"{ev.get('duration_minutes', 0):.1f}"),
                                _p(sev_label, severity_styles.get(sev, cell_style)),
                                _p(f"{ev.get('score', 0):.2f}"),
                                _p(triggered),
                            ])

                    t = Table(event_data, colWidths=[0.6*inch, 0.6*inch, 0.55*inch, 0.8*inch, 0.8*inch, 0.65*inch, 0.6*inch, 0.5*inch, 1.3*inch])
                    t.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#34495e')),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                        ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                        ('FONTSIZE', (0, 0), (-1, -1), 7),
                        ('LEFTPADDING', (0, 0), (-1, -1), 3),
                        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
                    ]))
                    story.append(t)
                    story.append(Spacer(1, 0.1*inch))
            elif scint_metric_overlap:
                story.append(Paragraph("未检测到符合综合判定条件的闪烁事件。", styles['ChineseNormal']))
            else:
                story.append(Paragraph(
                    "本次任务未计算闪烁判定相关指标（需要至少计算 SIGMA_PHI_F / S4C / ROTI / AATR / IAATR / DIXSG 中的两项）。",
                    styles['ChineseNormal']
                ))
        else:
            story.append(Paragraph("无可用闪烁事件数据。", styles['ChineseNormal']))
        story.append(Spacer(1, 0.3*inch))

        # ---- 5. 参数配置 ----
        params = preview.get("parameterSnapshot")
        if params and options.get("includeParameterSnapshot"):
            story.append(Paragraph("5. 参数配置", styles['ChineseHeading']))
            param_data = []
            for key, label in [
                ("chainLevels", "处理链级别"),
                ("samplingModes", "采样模式"),
                ("thresholdSources", "阈值来源"),
                ("coordinateSources", "坐标来源"),
            ]:
                vals = params.get(key, [])
                param_data.append([_p(label, cell_style_label), _p("、".join(vals) if vals else "-")])

            t = Table(param_data, colWidths=[2*inch, 4.5*inch])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('FONTNAME', (0, 0), (-1, -1), chinese_font),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ]))
            story.append(t)
            story.append(Spacer(1, 0.3*inch))

        # Footer
        story.append(Spacer(1, 0.5*inch))
        footer_text = "本报告由电离层闪烁指数监测系统(ISD)自动生成<br/>数据仅供参考，最终解释权归用户所有"
        story.append(Paragraph(footer_text, styles['ChineseNormal']))

        doc.build(story)

        # PDF 生成后清理临时图片目录（PDF 已嵌入图片，不再需要原始 PNG）
        try:
            if img_dir.exists():
                shutil.rmtree(img_dir, ignore_errors=True)
        except Exception:
            pass

    def _export_text(self, preview: dict, out: Path) -> None:
        """Export report as plain text."""
        summary = preview["summary"]
        options = preview.get("options", {})
        cards = preview.get("resultCards", [])
        title = options.get("title") or "电离层闪烁指数监测报告"
        now_str = datetime.now().strftime("%Y年%m月%d日 %H:%M")

        lines = []
        lines.append("=" * 60)
        lines.append(title.center(60))
        lines.append(f"报告生成时间: {now_str}".center(60))
        lines.append("=" * 60)
        lines.append("")

        # ---- 1. 概述 ----
        lines.append("1. 概述")
        lines.append("-" * 60)
        lines.append(f"结果总数: {summary['resultCount']} 条")
        lines.append(f"涉及站点: {'、'.join(summary['stations']) if summary['stations'] else '无'}")
        lines.append(f"处理链级别: {'、'.join(CHAIN_NAMES.get(c, c) for c in summary['chainLevels']) if summary['chainLevels'] else '-'}")
        lines.append(f"采样模式: {'、'.join(SAMPLING_NAMES.get(s, s) for s in summary['samplingModes']) if summary['samplingModes'] else '-'}")
        regional = preview.get("regionalRiskSummary") or {}
        lines.append(f"区域风险结论: {self._regional_risk_sentence(regional)}")
        if regional.get("eventCount"):
            lines.append(
                f"区域扰动时段: {regional.get('startAt') or '-'} 至 {regional.get('endAt') or '-'}"
            )
            lines.append("区域事件摘要:")
            for event in (regional.get("events") or [])[:8]:
                stations = "、".join(event.get("stationIds") or []) or "-"
                lines.append(
                    f"  - {event.get('riskLevel') or '-'} | {event.get('startAt') or '-'} 至 "
                    f"{event.get('endAt') or '-'} | 站点: {stations} | "
                    f"得分 {float(event.get('score') or 0):.2f} | "
                    f"可信度 {float(event.get('confidenceScore') or 0):.0%}"
                )
        lines.append("")

        # ---- 2. 指标统计 ----
        lines.append("2. 指标统计")
        lines.append("-" * 60)
        lines.append(f"{'指标名称':<30} {'结果数量':<10} {'单位':<12} {'告警阈值':<30}")
        lines.append("-" * 85)
        for metric_key, count in sorted(summary["metricsBreakdown"].items()):
            name = METRIC_NAMES.get(metric_key, metric_key)
            unit = METRIC_UNITS.get(metric_key, "-")
            threshold_info = METRIC_THRESHOLDS.get(metric_key)
            threshold_text = f'{threshold_info[0]} {unit} ({threshold_info[1]})' if threshold_info else "-"
            lines.append(f"{name:<30} {count:<10} {unit:<12} {threshold_text:<30}")
        lines.append("")

        # ---- 3. 各站详细数据 ----
        stations_map: dict[str, list[dict]] = {}
        for card in cards:
            sid = card.get("station") or "未知"
            stations_map.setdefault(sid, []).append(card)

        for sid in sorted(stations_map.keys()):
            station_cards = stations_map[sid]
            lines.append(f"测站: {sid}")
            lines.append("-" * 85)
            lines.append(
                f"{'指标':<24} {'卫星系统':<10} {'最小值':<10} {'最大值':<10} "
                f"{'均值':<10} {'P95':<10} {'阈值':<12} {'事件数':<8} {'评估':<8}"
            )
            lines.append("-" * 85)
            for card in station_cards:
                metric = card.get("metric", "-")
                metric_name = METRIC_NAMES.get(metric, metric)
                unit = METRIC_UNITS.get(metric, "")
                sys_name = SYSTEM_NAMES.get(card.get("system"), card.get("system") or "-")
                stats = card.get("stats", {})

                min_v = stats.get("min")
                max_v = stats.get("max")
                mean_v = stats.get("mean")
                p95_v = stats.get("p95")
                ev = stats.get("eventCount")
                min_text = f"{min_v:.4f}" if min_v is not None else "-"
                max_text = f"{max_v:.4f}" if max_v is not None else "-"
                mean_text = f"{mean_v:.4f}" if mean_v is not None else "-"
                p95_text = f"{p95_v:.4f}" if p95_v is not None else "-"
                ev_text = str(ev) if ev is not None else "-"

                threshold_info = METRIC_THRESHOLDS.get(metric)
                threshold_text = f'{threshold_info[0]} {unit}' if threshold_info else "-"
                threshold_val = threshold_info[0] if threshold_info else None

                assessment = "-"
                if mean_v is not None and threshold_val is not None:
                    if mean_v > threshold_val:
                        assessment = "超出阈值"
                    elif max_v is not None and max_v > threshold_val:
                        assessment = "部分超出"
                    else:
                        assessment = "正常"

                lines.append(
                    f"{metric_name:<24} {sys_name:<10} {min_text:<10} {max_text:<10} "
                    f"{mean_text:<10} {p95_text:<10} {threshold_text:<12} {ev_text:<8} {assessment:<8}"
                )
            lines.append("")

        # ---- 4. 电离层闪烁事件分析 (always present) ----
        lines.append("4. 电离层闪烁事件分析")
        lines.append("-" * 60)
        scint_events = preview.get("scintillationEvents")
        scint_method = scint_events.get('method_meta', {}) if scint_events else {}
        has_method = scint_method.get('method_name') == 'WEIGHTED_VOTE_V2'

        if scint_events and scint_events.get('total_events', 0) > 0:
            lines.append("基于六指标加权投票+5分钟时间窗口聚合的综合检测方法。")
            lines.append("每个指标先独立检测连续超阈值≥2分钟的潜在事件，再以5分钟滑动")
            lines.append("窗口聚合：窗口内≥2个指标触发即判定为闪烁事件。")
            lines.append("事件得分=Σ(触发×权重)，≥0.5为中等，≥0.75为强；")
            lines.append("SIGMA_PHI_F+S4C同时触发直接判为强事件。")
            lines.append("")

            total_events = scint_events.get('total_events', 0)
            moderate_count = scint_events.get('moderate_count', 0)
            strong_count = scint_events.get('strong_count', 0)
            available_metrics = scint_events.get('available_metrics', [])
            missing_metrics = scint_events.get('missing_metrics', [])

            lines.append(f"检测到闪烁事件总数: {total_events} (中等: {moderate_count}, 强: {strong_count})")
            lines.append(f"参与判定指标: {'、'.join(available_metrics) if available_metrics else '-'}")
            if missing_metrics:
                lines.append(f"缺失指标: {'、'.join(missing_metrics)}")
            lines.append("")

            # 指标权重与阈值
            lines.append("指标权重与阈值:")
            lines.append(f"  {'指标':<16} {'权重':<8} {'阈值':<12}")
            lines.append("  " + "-" * 36)
            for mk in ['SIGMA_PHI_F', 'S4C', 'ROTI', 'AATR', 'IAATR', 'DIXSG']:
                w = METRIC_WEIGHTS.get(mk, 0)
                t_info = METRIC_THRESHOLDS.get(mk)
                t_str = f"{t_info[0]} {METRIC_UNITS.get(mk, '')}" if t_info else "-"
                lines.append(f"  {METRIC_NAMES.get(mk, mk):<16} {w:<8.2f} {t_str:<12}")
            lines.append("")

            # 各指标触发统计
            trigger_stats = scint_events.get('metric_trigger_stats', {})
            if trigger_stats:
                lines.append("各指标参与触发的事件数:")
                for mk, cnt in sorted(trigger_stats.items()):
                    lines.append(f"  {METRIC_NAMES.get(mk, mk)}: {cnt}")
                lines.append("")

            # ---- TXT 报告专用：按 (测站, 导航系统, 卫星) 三层粒度聚合 ----
            raw_results = preview.get("rawResults") or []
            per_sat = self._analyze_scintillation_events_per_sat(raw_results)
            per_sat_detail = per_sat.get('detail_rows', [])
            per_sat_groups = per_sat.get('events_by_group', {})

            # 按测站+系统+卫星统计
            if per_sat_detail:
                lines.append("按测站/导航系统/卫星统计:")
                lines.append(
                    f"  {'站点':<8} {'系统':<10} {'卫星':<8} {'事件数':<8} "
                    f"{'强':<4} {'中等':<6} {'弱':<4} {'最高得分':<10} {'总持续(分钟)':<14}"
                )
                lines.append("  " + "-" * 80)
                for row in per_sat_detail:
                    lines.append(
                        f"  {row['station']:<8} {row['system']:<10} "
                        f"{row['satellite']:<8} {row['event_count']:<8} "
                        f"{row['strong_count']:<4} {row['moderate_count']:<6} "
                        f"{row['weak_count']:<4} {row['max_score']:<10.2f} "
                        f"{row['total_duration']:<14.1f}"
                    )
                lines.append("")

            # 综合事件详情：TXT 中按 (站点+系统+卫星) 分组并展示全部事件
            if per_sat_groups:
                total_per_sat_events = per_sat.get('total_events', 0)
                lines.append(
                    f"综合事件详情（按测站/导航系统/卫星分组，展示全部 {total_per_sat_events} 个事件）:"
                )
                lines.append(
                    f"  {'站点':<8} {'系统':<10} {'卫星':<8} "
                    f"{'开始':<14} {'结束':<14} "
                    f"{'持续(分钟)':<10} {'等级':<6} {'得分':<6} {'触发指标'}"
                )
                lines.append("  " + "-" * 110)
                for key in sorted(per_sat_groups.keys()):
                    station, system_name, sat_label = key
                    grp_events = sorted(
                        per_sat_groups[key],
                        key=lambda e: (-e['score'], e.get('start_epoch', 0)),
                    )
                    for ev in grp_events:
                        sev = ev.get('severity', '-')
                        sev_label = {'MODERATE': '中等', 'STRONG': '强', 'WEAK': '弱'}.get(sev, sev)
                        if ev.get('sigma_s4c_co_triggered'):
                            sev_label += "(σφ+S4C)"
                        triggered = '、'.join(ev.get('triggered_metrics', []))
                        lines.append(
                            f"  {station:<8} {system_name:<10} {sat_label:<8} "
                            f"{ev.get('start_time', '-'):<14} {ev.get('end_time', '-'):<14} "
                            f"{ev.get('duration_minutes', 0):<10.1f} {sev_label:<6} "
                            f"{ev.get('score', 0):<6.2f} {triggered}"
                        )
                lines.append("")
        elif has_method:
            lines.append("未检测到符合综合判定条件的闪烁事件。")
        else:
            lines.append("本次任务未计算闪烁判定相关指标（需至少计算 SIGMA_PHI_F/S4C/ROTI/AATR/IAATR/DIXSG 中的两项）。")
        lines.append("")

        # ---- 5. 参数配置 ----
        params = preview.get("parameterSnapshot")
        if params and options.get("includeParameterSnapshot"):
            lines.append("5. 参数配置")
            lines.append("-" * 60)
            for key, label in [
                ("chainLevels", "处理链级别"),
                ("samplingModes", "采样模式"),
                ("thresholdSources", "阈值来源"),
                ("coordinateSources", "坐标来源"),
            ]:
                vals = params.get(key, [])
                lines.append(f"{label}: {'、'.join(vals) if vals else '-'}")
            lines.append("")

        # Footer
        lines.append("=" * 60)
        lines.append("本报告由电离层闪烁指数监测系统(ISD)自动生成")
        lines.append("数据仅供参考，最终解释权归用户所有")
        lines.append("=" * 60)

        out.write_text("\n".join(lines), encoding="utf-8")

    def _build_html(self, preview: dict) -> str:
        summary = preview["summary"]
        options = preview.get("options", {})
        cards = preview.get("resultCards", [])
        title = options.get("title") or "电离层闪烁指数监测报告"
        now_str = datetime.now().strftime("%Y年%m月%d日 %H:%M")

        # --- Overview section ---
        overview_rows = []
        overview_rows.append(("结果总数", f"{summary['resultCount']} 条"))
        overview_rows.append(("涉及站点", "、".join(summary["stations"]) if summary["stations"] else "无"))
        overview_rows.append(("处理链级别", "、".join(CHAIN_NAMES.get(c, c) for c in summary["chainLevels"]) if summary["chainLevels"] else "-"))
        overview_rows.append(("采样模式", "、".join(SAMPLING_NAMES.get(s, s) for s in summary["samplingModes"]) if summary["samplingModes"] else "-"))
        regional = preview.get("regionalRiskSummary") or {}
        overview_rows.append(("区域风险结论", self._regional_risk_sentence(regional)))
        if regional.get("eventCount"):
            overview_rows.append(("区域扰动时段", f"{regional.get('startAt') or '-'} 至 {regional.get('endAt') or '-'}"))

        overview_html = ""
        for label, value in overview_rows:
            overview_html += f'<tr><td class="label">{label}</td><td>{value}</td></tr>\n'

        regional_event_html = ""
        regional_rows = self._regional_event_rows_html(regional)
        if regional_rows:
            regional_event_html = f'''
            <h3>区域事件摘要</h3>
            <table>
            <tr><th>等级</th><th>时间范围</th><th>影响站点</th><th>得分</th><th>可信度</th></tr>
            {regional_rows}
            </table>
            '''
        # --- Metrics breakdown section ---
        metrics_html = ""
        for metric_key, count in sorted(summary["metricsBreakdown"].items()):
            name = METRIC_NAMES.get(metric_key, metric_key)
            unit = METRIC_UNITS.get(metric_key, "-")
            threshold_info = METRIC_THRESHOLDS.get(metric_key)
            threshold_text = f'{threshold_info[0]} {unit} ({threshold_info[1]})' if threshold_info else "-"
            metrics_html += f'<tr><td>{name}</td><td>{count}</td><td>{unit}</td><td>{threshold_text}</td></tr>\n'

        # --- Per-station detailed cards ---
        # 生成每个测站每个指标的可视化图（使用临时目录，base64 嵌入后自动清理）
        import base64 as _b64
        import shutil as _shutil
        import tempfile as _tempfile
        raw_results = preview.get("rawResults") or []
        html_img_dir = Path(_tempfile.mkdtemp(prefix="isd_report_html_"))
        image_map = self._generate_report_images(raw_results, html_img_dir) if raw_results else {}

        def _img_to_data_uri(p: str) -> str | None:
            try:
                with open(p, "rb") as f:
                    enc = _b64.b64encode(f.read()).decode("ascii")
                return f"data:image/png;base64,{enc}"
            except Exception:
                return None

        stations_map: dict[str, list[dict]] = {}
        for card in cards:
            sid = card.get("station") or "未知"
            stations_map.setdefault(sid, []).append(card)

        detail_html = ""
        for sid in sorted(stations_map.keys()):
            station_cards = stations_map[sid]
            detail_html += f'<h3>测站: {sid}</h3>\n<table>\n'
            detail_html += '<tr><th>指标</th><th>卫星系统</th><th>最小值</th><th>最大值</th><th>均值</th><th>P95</th><th>阈值</th><th>事件数</th><th>评估</th></tr>\n'
            for card in station_cards:
                metric = card.get("metric", "-")
                metric_name = METRIC_NAMES.get(metric, metric)
                unit = METRIC_UNITS.get(metric, "")
                sys_name = SYSTEM_NAMES.get(card.get("system"), card.get("system") or "-")
                stats = card.get("stats", {})

                min_v = stats.get("min")
                max_v = stats.get("max")
                mean_v = stats.get("mean")
                p95_v = stats.get("p95")
                ev = stats.get("eventCount")
                min_text = f"{min_v:.4f}" if min_v is not None else "-"
                max_text = f"{max_v:.4f}" if max_v is not None else "-"
                mean_text = f"{mean_v:.4f}" if mean_v is not None else "-"
                p95_text = f"{p95_v:.4f}" if p95_v is not None else "-"
                ev_text = str(ev) if ev is not None else "-"

                threshold_info = METRIC_THRESHOLDS.get(metric)
                threshold_text = f'{threshold_info[0]} {unit}' if threshold_info else "-"
                threshold_val = threshold_info[0] if threshold_info else None

                # Determine assessment — use mean as primary criterion
                assessment = "-"
                assessment_class = ""
                if mean_v is not None and threshold_val is not None:
                    if mean_v > threshold_val:
                        assessment = "超出阈值"
                        assessment_class = ' class="warn"'
                    elif max_v is not None and max_v > threshold_val:
                        assessment = "部分超出"
                        assessment_class = ' class="warn"'
                    else:
                        assessment = "正常"
                        assessment_class = ' class="ok"'

                detail_html += (
                    f'<tr><td>{metric_name}</td><td>{sys_name}</td>'
                    f'<td>{min_text}</td><td>{max_text}</td><td>{mean_text}</td>'
                    f'<td>{p95_text}</td><td>{threshold_text}</td><td>{ev_text}</td>'
                    f'<td{assessment_class}>{assessment}</td></tr>\n'
                )
            detail_html += '</table>\n'

            # 嵌入该测站每个指标的可视化图（按固定指标顺序排列，每次一致）
            ordered_cards = sorted(
                station_cards,
                key=lambda c: METRIC_DISPLAY_ORDER.get(c.get("metric", ""), 99),
            )
            for card in ordered_cards:
                metric = card.get("metric") or ""
                img_path = image_map.get((sid, metric))
                if not img_path or not Path(img_path).exists():
                    continue
                data_uri = _img_to_data_uri(img_path)
                if not data_uri:
                    continue
                metric_name = METRIC_NAMES.get(metric, metric)
                chart_kind = "区域地图" if metric in MAP_METRICS else "时序图"
                chart_cls = "chart-map" if metric in MAP_METRICS else "chart-series"
                detail_html += (
                    f'<div class="{chart_cls}">'
                    f'<p class="chart-caption">图: {metric_name} - {sid} {chart_kind}</p>'
                    f'<img src="{data_uri}" alt="{metric} - {sid}">'
                    f'</div>\n'
                )

        # --- Parameter snapshot section ---
        param_html = ""
        params = preview.get("parameterSnapshot")
        if params and options.get("includeParameterSnapshot"):
            param_rows = []
            for key, label in [
                ("chainLevels", "处理链级别"),
                ("samplingModes", "采样模式"),
                ("thresholdSources", "阈值来源"),
                ("coordinateSources", "坐标来源"),
            ]:
                vals = params.get(key, [])
                param_rows.append((label, "、".join(vals) if vals else "-"))
            for label, value in param_rows:
                param_html += f'<tr><td class="label">{label}</td><td>{value}</td></tr>\n'

        # --- Scintillation events section (六指标加权投票) ---
        scint_html = ""
        scint_events = preview.get("scintillationEvents")

        if scint_events and scint_events.get('total_events', 0) > 0:
            total_events = scint_events.get('total_events', 0)
            moderate_count = scint_events.get('moderate_count', 0)
            strong_count = scint_events.get('strong_count', 0)
            weak_count = scint_events.get('weak_count', 0)
            available_metrics = scint_events.get('available_metrics', [])
            missing_metrics = scint_events.get('missing_metrics', [])
            trigger_stats = scint_events.get('metric_trigger_stats', {})
            detail_rows = scint_events.get('detail_rows', [])

            scint_html += (
                '<p>采用<strong>六指标加权投票 + 5分钟时间窗口聚合</strong>综合判定闪烁事件。'
                '每个指标先独立检测连续超阈值≥2分钟的潜在事件历元，'
                '再以5分钟滑动窗口聚合：窗口内同时触发≥2个指标视为一次闪烁事件，'
                '相邻间隔≤5分钟的事件自动合并。'
                '事件得分 = Σ(触发指标 × 权重)，<strong>≥0.5为中等事件</strong>，'
                '<strong>≥0.75为强事件</strong>；SIGMA_PHI_F + S4C 同时触发直接判定为强事件。</p>\n'
            )

            # 综合判定总览
            avail_text = "、".join(available_metrics) if available_metrics else "无"
            miss_text = "、".join(missing_metrics) if missing_metrics else "无"
            scint_html += '<h3>综合判定结果</h3>\n<table>\n'
            scint_html += f'<tr><td class="label">事件总数</td><td>{total_events}</td></tr>\n'
            scint_html += f'<tr><td class="label">强闪烁事件</td><td class="warn">{strong_count}</td></tr>\n'
            scint_html += f'<tr><td class="label">中等闪烁事件</td><td>{moderate_count}</td></tr>\n'
            scint_html += f'<tr><td class="label">弱闪烁事件 (≥2指标触发但得分&lt;0.5)</td><td>{weak_count}</td></tr>\n'
            scint_html += f'<tr><td class="label">参与判定的指标</td><td>{avail_text}</td></tr>\n'
            scint_html += f'<tr><td class="label">缺失指标</td><td>{miss_text}</td></tr>\n'
            scint_html += '</table>\n'

            # 指标权重与阈值表
            scint_html += '<h3>指标权重与阈值</h3>\n<table>\n'
            scint_html += '<tr><th>指标</th><th>权重</th><th>阈值</th><th>单位</th></tr>\n'
            for mk in ['SIGMA_PHI_F', 'S4C', 'ROTI', 'AATR', 'IAATR', 'DIXSG']:
                w = METRIC_WEIGHTS.get(mk, 0)
                t_info = METRIC_THRESHOLDS.get(mk)
                unit = METRIC_UNITS.get(mk, "-")
                t_str = f"{t_info[0]}" if t_info else "-"
                scint_html += f'<tr><td>{mk}</td><td>{w:.2f}</td><td>{t_str}</td><td>{unit}</td></tr>\n'
            scint_html += '</table>\n'

            # 各指标触发频次
            if trigger_stats:
                scint_html += '<h3>各指标参与触发事件的频次</h3>\n<table>\n'
                scint_html += '<tr><th>指标</th><th>权重</th><th>触发事件数</th><th>占比</th></tr>\n'
                for mk in sorted(trigger_stats.keys(), key=lambda x: -trigger_stats[x]):
                    count = trigger_stats[mk]
                    pct = (count / total_events * 100.0) if total_events else 0.0
                    scint_html += (
                        f'<tr><td>{mk}</td><td>{METRIC_WEIGHTS.get(mk, 0):.2f}</td>'
                        f'<td>{count}</td><td>{pct:.1f}%</td></tr>\n'
                    )
                scint_html += '</table>\n'

            # 按站点统计
            if detail_rows:
                scint_html += '<h3>按站点统计</h3>\n<table>\n'
                scint_html += (
                    '<tr><th>站点</th><th>事件总数</th><th>强</th><th>中等</th>'
                    '<th>弱</th><th>最高得分</th><th>总持续(分钟)</th></tr>\n'
                )
                for row in detail_rows:
                    scint_html += (
                        f'<tr><td>{row["station"]}</td>'
                        f'<td>{row["event_count"]}</td>'
                        f'<td class="warn">{row["strong_count"]}</td>'
                        f'<td>{row["moderate_count"]}</td>'
                        f'<td>{row["weak_count"]}</td>'
                        f'<td>{row["max_score"]:.2f}</td>'
                        f'<td>{row["total_duration"]:.1f}</td></tr>\n'
                    )
                scint_html += '</table>\n'

            # 按测站/导航系统/卫星统计（与 TXT 报告一致）
            per_sat = preview.get('scintillationEventsPerSat') or {}
            per_sat_detail = per_sat.get('detail_rows', [])
            per_sat_groups = per_sat.get('events_by_group', {})
            if per_sat_detail:
                scint_html += '<h3>按测站/导航系统/卫星统计</h3>\n<table>\n'
                scint_html += (
                    '<tr><th>站点</th><th>系统</th><th>卫星</th><th>事件数</th>'
                    '<th>强</th><th>中等</th><th>弱</th><th>最高得分</th><th>总持续(分钟)</th></tr>\n'
                )
                for row in per_sat_detail:
                    scint_html += (
                        f'<tr><td>{row["station"]}</td>'
                        f'<td>{row["system"]}</td>'
                        f'<td>{row["satellite"]}</td>'
                        f'<td>{row["event_count"]}</td>'
                        f'<td class="warn">{row["strong_count"]}</td>'
                        f'<td>{row["moderate_count"]}</td>'
                        f'<td>{row["weak_count"]}</td>'
                        f'<td>{row["max_score"]:.2f}</td>'
                        f'<td>{row["total_duration"]:.1f}</td></tr>\n'
                    )
                scint_html += '</table>\n'

            # 综合事件详情（按测站/导航系统/卫星分组，展示全部事件，与 TXT 报告一致）
            total_per_sat_events = per_sat.get('total_events', 0)
            if per_sat_groups:
                scint_html += (
                    f'<h3>综合事件详情（按测站/导航系统/卫星分组，展示全部 {total_per_sat_events} 个事件）</h3>\n'
                    '<table>\n'
                )
                scint_html += (
                    '<tr><th>站点</th><th>系统</th><th>卫星</th>'
                    '<th>开始时间</th><th>结束时间</th>'
                    '<th>持续(分钟)</th><th>等级</th><th>得分</th><th>触发指标</th></tr>\n'
                )
                for key in sorted(per_sat_groups.keys()):
                    station, system_name, sat_label = key
                    grp_events = sorted(
                        per_sat_groups[key],
                        key=lambda e: (-e['score'], e.get('start_epoch', 0)),
                    )
                    for ev in grp_events:
                        sev = ev.get('severity', 'WEAK')
                        sev_label = SEVERITY_NAMES.get(sev, sev)
                        if ev.get('sigma_s4c_co_triggered'):
                            sev_label += " (σφ+S4C)"
                        if sev == 'STRONG':
                            sev_cls = ' class="warn"'
                        elif sev == 'MODERATE':
                            sev_cls = ' style="color:#e67e22;font-weight:bold;"'
                        else:
                            sev_cls = ' style="color:#2980b9;font-weight:bold;"'
                        triggered = "、".join(ev.get('triggered_metrics', []))
                        scint_html += (
                            f'<tr><td>{station}</td>'
                            f'<td>{system_name}</td>'
                            f'<td>{sat_label}</td>'
                            f'<td>{ev.get("start_time", "-")}</td>'
                            f'<td>{ev.get("end_time", "-")}</td>'
                            f'<td>{ev.get("duration_minutes", 0):.1f}</td>'
                            f'<td{sev_cls}>{sev_label}</td>'
                            f'<td>{ev.get("score", 0):.2f}</td>'
                            f'<td>{triggered}</td></tr>\n'
                        )
                scint_html += '</table>\n'

        # --- Compose full HTML ---
        param_section = ""
        if param_html:
            param_section = f'''
            <h2>5. 参数配置</h2>
            <table>{param_html}</table>
            '''

        # Section 4 always appears; content depends on whether σφf was computed
        configured_metrics = set(summary.get("metricsBreakdown", {}).keys())
        if scint_html:
            scint_section = f'''
            <h2>4. 电离层闪烁事件分析</h2>
            {scint_html}
            '''
        elif "SIGMA_PHI_F" in configured_metrics:
            scint_section = '''
            <h2>4. 电离层闪烁事件分析</h2>
            <p>未发现电离层闪烁事件</p>
            '''
        else:
            scint_section = '''
            <h2>4. 电离层闪烁事件分析</h2>
            <p>本次任务没有计算σφf</p>
            '''

        html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  body {{
    font-family: "Microsoft YaHei", "SimHei", "Helvetica Neue", Arial, sans-serif;
    max-width: 900px;
    margin: 40px auto;
    padding: 0 20px;
    color: #333;
    line-height: 1.6;
  }}
  h1 {{
    text-align: center;
    color: #1a5276;
    border-bottom: 3px solid #2980b9;
    padding-bottom: 12px;
    margin-bottom: 8px;
  }}
  .subtitle {{
    text-align: center;
    color: #666;
    font-size: 14px;
    margin-bottom: 30px;
  }}
  h2 {{
    color: #2c3e50;
    border-left: 4px solid #2980b9;
    padding-left: 10px;
    margin-top: 30px;
  }}
  h3 {{
    color: #34495e;
    margin-top: 20px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 10px 0 20px 0;
    font-size: 14px;
  }}
  th, td {{
    border: 1px solid #bdc3c7;
    padding: 8px 12px;
    text-align: left;
  }}
  th {{
    background-color: #2980b9;
    color: white;
    font-weight: bold;
  }}
  tr:nth-child(even) {{ background-color: #f2f8fc; }}
  td.label {{
    font-weight: bold;
    width: 160px;
    background-color: #ecf0f1;
  }}
  .ok {{ color: #27ae60; font-weight: bold; }}
  .warn {{ color: #e74c3c; font-weight: bold; }}
  .chart-series, .chart-map {{
    margin: 16px 0 24px 0;
    text-align: center;
  }}
  .chart-series img {{
    max-width: 100%;
    height: auto;
    border: 1px solid #bdc3c7;
  }}
  .chart-map img {{
    max-width: 70%;
    height: auto;
    border: 1px solid #bdc3c7;
  }}
  .chart-caption {{
    font-size: 12px;
    color: #555;
    margin: 4px 0;
    font-style: italic;
  }}
  .footer {{
    margin-top: 40px;
    padding-top: 12px;
    border-top: 1px solid #bdc3c7;
    font-size: 12px;
    color: #999;
    text-align: center;
  }}
  ul {{ padding-left: 20px; }}
  li {{ margin: 4px 0; }}
  @media print {{
    body {{ margin: 0; padding: 20px; }}
    h2 {{ page-break-before: auto; }}
  }}
</style>
</head>
<body>

<h1>{title}</h1>
<div class="subtitle">报告生成时间: {now_str}</div>

<h2>1. 概述</h2>
<table>
{overview_html}
</table>

{regional_event_html}
<h2>2. 指标统计</h2>
<table>
<tr><th>指标名称</th><th>结果数量</th><th>单位</th><th>告警阈值</th></tr>
{metrics_html}
</table>

<h2>3. 各站详细数据</h2>
{detail_html}
{scint_section}
{param_section}

<div class="footer">
  本报告由电离层闪烁指数监测系统(ISD)自动生成<br>
  数据仅供参考，最终解释权归用户所有
</div>

</body>
</html>'''

        # HTML 生成后清理临时图片目录（图片已 base64 内嵌，原始 PNG 不再需要）
        try:
            if html_img_dir.exists():
                _shutil.rmtree(html_img_dir, ignore_errors=True)
        except Exception:
            pass

        return html








