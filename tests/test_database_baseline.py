from pathlib import Path

from isd.infrastructure.db.sqlite import Database


def test_database_initializes_all_baseline_tables(tmp_path: Path) -> None:
    database = Database(tmp_path / "isd.sqlite3")
    migrations = Path(__file__).parents[1] / "src" / "isd" / "infrastructure" / "db" / "migrations"

    database.init(migrations)

    with database.connect() as conn:
        table_names = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        result_columns = {row["name"] for row in conn.execute("PRAGMA table_info(results)")}

    assert {
        "projects",
        "tasks",
        "results",
        "settings",
        "validation_issues",
        "risk_events",
        "risk_evidence",
        "regional_risk_events",
        "regional_risk_event_members",
    } <= table_names
    assert "satellite_ids_json" in result_columns
