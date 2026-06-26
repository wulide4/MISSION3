from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from isd.domain.models import DisturbanceProcess
from isd.infrastructure.repositories.base import from_json, to_json


@dataclass
class DisturbanceProcessRepository:
    conn: Any

    def replace_for_task(self, task_id: str, processes: list[DisturbanceProcess]) -> None:
        self.conn.execute(
            "DELETE FROM disturbance_process_members WHERE process_id IN "
            "(SELECT id FROM disturbance_processes WHERE task_id=?)",
            (task_id,),
        )
        self.conn.execute("DELETE FROM disturbance_processes WHERE task_id=?", (task_id,))
        for process in processes:
            self.conn.execute(
                """
                INSERT INTO disturbance_processes(
                    id,project_id,task_id,start_at,end_at,peak_at,risk_level,score,confidence_score,
                    station_ids_json,primary_regional_event_id,phase_summary,centroid_latitude,centroid_longitude,
                    method_version,summary,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    process.id,
                    process.project_id,
                    process.task_id,
                    process.start_at,
                    process.end_at,
                    process.peak_at,
                    process.risk_level.value,
                    process.score,
                    process.confidence_score,
                    to_json(process.station_ids),
                    process.primary_regional_event_id,
                    process.phase_summary,
                    process.centroid_latitude,
                    process.centroid_longitude,
                    process.method_version,
                    process.summary,
                    process.created_at,
                ),
            )
            for regional_id in process.member_regional_event_ids:
                self.conn.execute(
                    "INSERT INTO disturbance_process_members(process_id,regional_event_id) VALUES(?,?)",
                    (process.id, regional_id),
                )
        self.conn.commit()

    def list_by_project(self, project_id: str, task_id: str | None = None) -> list[DisturbanceProcess]:
        if task_id:
            rows = self.conn.execute(
                "SELECT * FROM disturbance_processes WHERE project_id=? AND task_id=? ORDER BY start_at",
                (project_id, task_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM disturbance_processes WHERE project_id=? ORDER BY start_at",
                (project_id,),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def clear_for_task(self, task_id: str) -> None:
        self.replace_for_task(task_id, [])

    def _from_row(self, row: Any) -> DisturbanceProcess:
        member_rows = self.conn.execute(
            "SELECT regional_event_id FROM disturbance_process_members WHERE process_id=?",
            (row["id"],),
        ).fetchall()
        return DisturbanceProcess(
            id=row["id"],
            project_id=row["project_id"],
            task_id=row["task_id"],
            start_at=row["start_at"],
            end_at=row["end_at"],
            peak_at=row["peak_at"],
            risk_level=row["risk_level"],
            score=row["score"],
            confidence_score=row["confidence_score"],
            station_ids=from_json(row["station_ids_json"], []),
            member_regional_event_ids=[member["regional_event_id"] for member in member_rows],
            primary_regional_event_id=row["primary_regional_event_id"],
            phase_summary=row["phase_summary"],
            centroid_latitude=row["centroid_latitude"],
            centroid_longitude=row["centroid_longitude"],
            method_version=row["method_version"],
            summary=row["summary"],
            created_at=row["created_at"],
        )
