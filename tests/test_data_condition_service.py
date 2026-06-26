from isd.application.data_condition_service import DataConditionService
from isd.domain.enums import AnalysisGrade, FileKind, GnssSystem, ValidationStatus
from isd.domain.models import ProjectFile, Station


def _obs(name: str = "abcd0010.24o", interval: int = 30, metadata: dict | None = None) -> ProjectFile:
    return ProjectFile(
        id=f"file-{name}",
        project_id="project-1",
        station_id="ABCD",
        kind=FileKind.OBS,
        file_path=name,
        file_name=name,
        sampling_interval_sec=interval,
        systems=[GnssSystem.GPS],
        file_date="2024-01-01",
        validation_status=ValidationStatus.VALID,
        metadata_json=metadata or {},
    )


def _file(kind: FileKind, name: str) -> ProjectFile:
    return ProjectFile(
        id=f"file-{name}",
        project_id="project-1",
        kind=kind,
        file_path=name,
        file_name=name,
        file_date="2024-01-01",
        validation_status=ValidationStatus.VALID,
    )


def _station(code: str = "ABCD") -> Station:
    return Station(
        id=f"project-1:{code}",
        project_id="project-1",
        station_code=code,
        systems=[GnssSystem.GPS],
    )


def test_analysis_condition_unavailable_without_obs() -> None:
    summary = DataConditionService(None, None).evaluate("project-1", [], [])

    assert summary.grade == AnalysisGrade.UNAVAILABLE
    assert not summary.can_run
    assert "尚不具备" in summary.summary


def test_analysis_condition_standard_with_obs_and_nav() -> None:
    summary = DataConditionService(None, None).evaluate(
        "project-1",
        [_station("ABCD"), _station("EFGH")],
        [_obs(metadata={"obsTypes": {"GPS": ["C1C", "L1C", "S1C"]}}), _file(FileKind.NAV, "abcd0010.24n")],
    )

    assert summary.grade == AnalysisGrade.STANDARD
    assert summary.can_run
    assert "ROTI" in [m.value for m in summary.available_metrics]
    assert "DIXSG" in [m.value for m in summary.available_metrics]
    assert "S4C" in [m.value for m in summary.available_metrics]


def test_analysis_condition_enhanced_requires_fast_sampling_and_precise_products() -> None:
    summary = DataConditionService(None, None).evaluate(
        "project-1",
        [_station("ABCD")],
        [
            _obs(interval=1),
            _file(FileKind.SP3, "igs.sp3"),
            _file(FileKind.CLK, "igs.clk"),
            _file(FileKind.ATX, "igs.atx"),
        ],
    )

    assert summary.grade == AnalysisGrade.ENHANCED
    assert summary.sampling_interval_sec == 1
