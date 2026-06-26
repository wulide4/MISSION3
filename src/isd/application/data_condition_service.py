from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from isd.domain.enums import AnalysisGrade, FileKind, GnssSystem, MetricKey, ValidationStatus
from isd.domain.models import AnalysisConditionSummary, ApiResponse, ErrorBody, MetricAvailability, ProjectFile, Station
from isd.infrastructure.repositories.project_file_repository import ProjectFileRepository
from isd.infrastructure.repositories.station_repository import StationRepository


_GRADE_LABELS = {
    AnalysisGrade.ENHANCED: "增强分析",
    AnalysisGrade.STANDARD: "标准扰动分析",
    AnalysisGrade.DEGRADED: "降级分析",
    AnalysisGrade.UNAVAILABLE: "不可分析",
}

_TEC_METRICS = [MetricKey.ROTI, MetricKey.AATR, MetricKey.IAATR]
_SIGNAL_METRICS = [MetricKey.S4C, MetricKey.SIGMA_PHI_F]
_SPATIAL_METRICS = [MetricKey.DIXSG]


@dataclass
class DataConditionService:
    """Evaluate what kind of analysis a scanned project can support.

    This is intentionally conservative: it describes observable project data
    conditions and avoids promising standard scintillation-receiver capability
    when only ordinary RINEX files are present.
    """

    station_repo: StationRepository
    file_repo: ProjectFileRepository

    def evaluate_project(self, payload: dict) -> ApiResponse[dict]:
        project_id = str(payload.get("projectId") or "").strip()
        if not project_id:
            return ApiResponse(success=False, error=ErrorBody(code="PROJECT_ID_REQUIRED", message="projectId is required"))
        stations = self.station_repo.list_by_project(project_id)
        files = self.file_repo.list_by_project(project_id)
        summary = self.evaluate(project_id, stations, files)
        return ApiResponse(success=True, data=summary.model_dump(mode="json"))

    def evaluate(self, project_id: str, stations: list[Station], files: list[ProjectFile]) -> AnalysisConditionSummary:
        obs_files = [f for f in files if f.kind == FileKind.OBS]
        valid_obs_files = [f for f in obs_files if f.validation_status != ValidationStatus.INVALID]
        nav_files = [f for f in files if f.kind == FileKind.NAV]
        sp3_files = [f for f in files if f.kind == FileKind.SP3]
        clk_files = [f for f in files if f.kind == FileKind.CLK]
        atx_files = [f for f in files if f.kind == FileKind.ATX]
        invalid_file_count = sum(1 for f in files if f.validation_status == ValidationStatus.INVALID)
        sampling_interval = self._dominant_sampling_interval(valid_obs_files)
        systems = self._collect_systems(stations, valid_obs_files)
        has_station = bool(stations)
        has_obs = bool(valid_obs_files)
        has_nav_or_precise = bool(nav_files or sp3_files)
        has_full_precise = bool(sp3_files and clk_files and atx_files)
        has_snr = self._has_snr_observation(valid_obs_files)
        has_multi_station = len(stations) >= 2

        available_metrics: list[MetricKey] = []
        unavailable_metrics: list[MetricAvailability] = []
        strengths: list[str] = []
        limitations: list[str] = []
        recommendations: list[str] = []

        if has_obs and has_station:
            available_metrics.extend(_TEC_METRICS)
            strengths.append(f"已识别 {len(stations)} 个站点和 {len(valid_obs_files)} 个有效 OBS 文件，可进行 TEC 扰动类指标分析。")
        else:
            unavailable_metrics.extend(
                MetricAvailability(metric=m, available=False, reason="缺少有效 OBS 文件或未识别到站点") for m in _TEC_METRICS
            )

        if has_obs and has_station and has_multi_station:
            available_metrics.extend(_SPATIAL_METRICS)
            strengths.append("具备多站数据，可进行空间一致性辅助研判。")
        else:
            unavailable_metrics.extend(
                MetricAvailability(metric=m, available=False, reason="空间一致性分析至少需要 2 个有效站点") for m in _SPATIAL_METRICS
            )

        if has_obs and has_station:
            available_metrics.append(MetricKey.SIGMA_PHI_F)
            if has_full_precise:
                strengths.append("具备 SP3、CLK 和 ATX，可支持更完整的相位扰动代理指标处理链。")
            else:
                limitations.append("SP3/CLK/ATX 不完整，相位扰动代理指标将以简化或降级方式解释。")
        else:
            unavailable_metrics.append(
                MetricAvailability(metric=MetricKey.SIGMA_PHI_F, available=False, reason="缺少有效 OBS 文件或站点信息")
            )

        if has_snr:
            available_metrics.append(MetricKey.S4C)
            strengths.append("OBS 头文件包含 SNR 观测类型，可计算 S4C 幅度起伏代理指标。")
        else:
            unavailable_metrics.append(
                MetricAvailability(metric=MetricKey.S4C, available=False, reason="未在扫描元数据中发现 SNR 观测类型")
            )
            limitations.append("未确认 SNR 观测类型，标准幅度闪烁能力不能直接宣称。")

        if not files:
            grade = AnalysisGrade.UNAVAILABLE
            recommendations.append("请先导入或下载 RINEX OBS 与必要星历文件，并在项目与数据页重新扫描。")
        elif not has_obs:
            grade = AnalysisGrade.UNAVAILABLE
            recommendations.append("未发现有效 OBS 文件，请检查观测文件格式或重新下载观测数据。")
        elif not has_station:
            grade = AnalysisGrade.UNAVAILABLE
            recommendations.append("已有 OBS 文件但未识别到站点，请重新扫描或检查 RINEX 头文件。")
        elif invalid_file_count > 0 or not has_nav_or_precise:
            grade = AnalysisGrade.DEGRADED
            recommendations.append("建议补齐 NAV 或 SP3/CLK/ATX，并处理无效文件后再进行正式研判。")
        elif has_full_precise and sampling_interval is not None and sampling_interval <= 5:
            grade = AnalysisGrade.ENHANCED
            recommendations.append("可优先使用增强分析方案，并在报告中注明高时间分辨率数据条件。")
        else:
            grade = AnalysisGrade.STANDARD
            recommendations.append("可直接使用快速监测或标准扰动分析；涉及闪烁时建议使用“代理指标”表述。")

        if sampling_interval is not None:
            strengths.append(f"主采样间隔约为 {sampling_interval} s。")
            if sampling_interval >= 30:
                limitations.append("当前采样率更适合 TEC 扰动监测，不宜表述为标准闪烁接收机级监测。")
        else:
            limitations.append("未能从 OBS 头文件稳定识别采样间隔。")

        if not systems:
            limitations.append("未能识别可用 GNSS 系统。")
        if invalid_file_count:
            limitations.append(f"存在 {invalid_file_count} 个无效或头文件读取失败的文件。")

        available_metrics = self._dedupe_metrics(available_metrics)
        unavailable_metrics = self._dedupe_unavailable(unavailable_metrics, available_metrics)
        can_run = grade != AnalysisGrade.UNAVAILABLE
        summary = self._build_summary(grade, len(stations), len(valid_obs_files), systems, sampling_interval)

        return AnalysisConditionSummary(
            project_id=project_id,
            grade=grade,
            grade_label=_GRADE_LABELS[grade],
            can_run=can_run,
            station_count=len(stations),
            file_count=len(files),
            obs_file_count=len(obs_files),
            nav_file_count=len(nav_files),
            precise_product_count=len(sp3_files) + len(clk_files),
            atx_file_count=len(atx_files),
            valid_obs_file_count=len(valid_obs_files),
            invalid_file_count=invalid_file_count,
            sampling_interval_sec=sampling_interval,
            systems=systems,
            available_metrics=available_metrics,
            unavailable_metrics=unavailable_metrics,
            strengths=strengths,
            limitations=limitations,
            recommendations=recommendations,
            summary=summary,
        )

    def _dominant_sampling_interval(self, files: Iterable[ProjectFile]) -> int | None:
        values = [int(f.sampling_interval_sec) for f in files if f.sampling_interval_sec]
        if not values:
            return None
        return Counter(values).most_common(1)[0][0]

    def _collect_systems(self, stations: list[Station], files: list[ProjectFile]) -> list[GnssSystem]:
        seen: dict[str, GnssSystem] = {}
        for item in [*stations, *files]:
            for raw in getattr(item, "systems", None) or []:
                try:
                    system = raw if isinstance(raw, GnssSystem) else GnssSystem(str(raw))
                except ValueError:
                    continue
                seen[system.value] = system
        return [seen[key] for key in sorted(seen.keys())]

    def _has_snr_observation(self, files: Iterable[ProjectFile]) -> bool:
        for file in files:
            metadata = file.metadata_json or {}
            obs_types = metadata.get("obsTypes") if isinstance(metadata, dict) else None
            if isinstance(obs_types, dict):
                for values in obs_types.values():
                    if any(str(value).upper().startswith("S") for value in values or []):
                        return True
        return False

    def _dedupe_metrics(self, metrics: Iterable[MetricKey]) -> list[MetricKey]:
        seen: dict[str, MetricKey] = {}
        for metric in metrics:
            seen[metric.value] = metric
        return [seen[key] for key in sorted(seen.keys())]

    def _dedupe_unavailable(
        self,
        metrics: Iterable[MetricAvailability],
        available_metrics: Iterable[MetricKey],
    ) -> list[MetricAvailability]:
        available = {m.value for m in available_metrics}
        seen: dict[str, MetricAvailability] = {}
        for item in metrics:
            if item.metric.value not in available:
                seen[item.metric.value] = item
        return [seen[key] for key in sorted(seen.keys())]

    def _build_summary(
        self,
        grade: AnalysisGrade,
        station_count: int,
        valid_obs_count: int,
        systems: list[GnssSystem],
        sampling_interval: int | None,
    ) -> str:
        if grade == AnalysisGrade.UNAVAILABLE:
            return "当前项目尚不具备可启动分析的数据条件。"
        system_text = "/".join(system.value for system in systems) or "未知系统"
        interval_text = f"，主采样间隔 {sampling_interval} s" if sampling_interval else ""
        return f"{_GRADE_LABELS[grade]}：{station_count} 个站点、{valid_obs_count} 个有效 OBS 文件，支持 {system_text}{interval_text}。"

