from isd.application.task_templates import QUICK_MONITORING_METRICS, build_quick_monitoring_config


def test_quick_monitoring_prefers_common_date_and_gps() -> None:
    config = build_quick_monitoring_config(
        {"id": "project-1", "default_output_path": "workspace/output"},
        [
            {
                "station_code": "ALPH",
                "systems": ["GPS", "GLO"],
                "time_coverage": {"start": "2024-01-01", "end": "2024-01-03"},
            },
            {
                "station_code": "BETA",
                "systems": ["GPS"],
                "time_coverage": {"start": "2024-01-02", "end": "2024-01-04"},
            },
        ],
    )

    assert config["station_ids"] == ["ALPH", "BETA"]
    assert config["date_range"] == {"start": "2024-01-02", "end": "2024-01-03"}
    assert config["systems"] == ["GPS"]
    assert config["metrics"] == QUICK_MONITORING_METRICS
