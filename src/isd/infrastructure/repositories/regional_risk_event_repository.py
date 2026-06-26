from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from isd.domain.models import RegionalRiskEvent
from isd.infrastructure.repositories.base import from_json, to_json


@dataclass
class RegionalRiskEventRepository:
    conn: Any

    def replace_for_task(self, task_id: str, events: list[RegionalRiskEvent]) -> None:
        self.conn.execute(
            "DELETE FROM regional_risk_event_members WHERE regional_event_id IN "
            "(SELECT id FROM regional_risk_events WHERE task_id=?)",
            (task_id,),
        )
        self.conn.execute("DELETE FROM regional_risk_events WHERE task_id=?", (task_id,))
        for event in events:
            self.conn.execute(
                """
                INSERT INTO regional_risk_events(
                    id,project_id,task_id,start_at,end_at,risk_level,score,confidence_score,
                    station_ids_json,centroid_latitude,centroid_longitude,method_version,summary,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event.id,
                    event.project_id,
                    event.task_id,
                    event.start_at,
                    event.end_at,
                    event.risk_level.value,
                    event.score,
                    event.confidence_score,
                    to_json(event.station_ids),
                    event.centroid_latitude,
                    event.centroid_longitude,
                    event.method_version,
                    event.summary,
                    event.created_at,
                ),
            )
            for member_id in event.member_event_ids:
                self.conn.execute(
                    "INSERT INTO regional_risk_event_members(regional_event_id,risk_event_id) VALUES(?,?)",
                    (event.id, member_id),
                )
        self.conn.commit()

    def list_by_project(
        self, project_id: str, task_id: str | None = None
    ) -> list[RegionalRiskEvent]:
        if task_id:
            rows = self.conn.execute(
                "SELECT * FROM regional_risk_events WHERE project_id=? AND task_id=? ORDER BY start_at",
                (project_id, task_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM regional_risk_events WHERE project_id=? ORDER BY start_at",
                (project_id,),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def clear_for_task(self, task_id: str) -> None:
        self.replace_for_task(task_id, [])

    def _from_row(self, row: Any) -> RegionalRiskEvent:
        member_rows = self.conn.execute(
            "SELECT risk_event_id FROM regional_risk_event_members WHERE regional_event_id=?",
            (row["id"],),
        ).fetchall()
        return RegionalRiskEvent(
            id=row["id"],
            project_id=row["project_id"],
            task_id=row["task_id"],
            start_at=row["start_at"],
            end_at=row["end_at"],
            risk_level=row["risk_level"],
            score=row["score"],
            confidence_score=row["confidence_score"],
            station_ids=from_json(row["station_ids_json"], []),
            member_event_ids=[member["risk_event_id"] for member in member_rows],
            centroid_latitude=row["centroid_latitude"],
            centroid_longitude=row["centroid_longitude"],
            method_version=row["method_version"],
            summary=row["summary"],
            created_at=row["created_at"],
        )
