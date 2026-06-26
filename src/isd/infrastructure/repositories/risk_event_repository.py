from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from isd.domain.models import EvidenceItem, RiskAssessment, RiskEvent
from isd.infrastructure.repositories.base import from_json, to_json


@dataclass
class RiskEventRepository:
    conn: Any

    def replace_for_task(
        self,
        task_id: str,
        events: list[RiskEvent],
        evidence_items: list[EvidenceItem],
    ) -> None:
        self.conn.execute(
            "DELETE FROM risk_evidence WHERE event_id IN (SELECT id FROM risk_events WHERE task_id=?)",
            (task_id,),
        )
        self.conn.execute("DELETE FROM risk_events WHERE task_id=?", (task_id,))
        for event in events:
            self.conn.execute(
                """
                INSERT INTO risk_events(
                    id,project_id,task_id,sub_task_id,station_id,system,start_epoch,end_epoch,start_at,end_at,
                    risk_level,score,confidence_score,evidence_count,method_version,triggered_metrics_json,
                    summary,quality_notes_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event.id,
                    event.project_id,
                    event.task_id,
                    event.sub_task_id,
                    event.station_id,
                    event.system.value if event.system else None,
                    event.start_epoch,
                    event.end_epoch,
                    event.start_at,
                    event.end_at,
                    event.assessment.risk_level.value,
                    event.assessment.score,
                    event.assessment.confidence_score,
                    event.assessment.evidence_count,
                    event.assessment.method_version,
                    to_json([metric.value for metric in event.triggered_metrics]),
                    event.summary,
                    to_json(event.quality_notes),
                    event.created_at,
                ),
            )
        for evidence in evidence_items:
            self.conn.execute(
                """
                INSERT INTO risk_evidence(
                    id,event_id,result_id,metric,station_id,threshold,peak_value,exceedance_ratio,
                    weight,triggered,detail_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    evidence.id,
                    evidence.event_id,
                    evidence.result_id,
                    evidence.metric.value,
                    evidence.station_id,
                    evidence.threshold,
                    evidence.peak_value,
                    evidence.exceedance_ratio,
                    evidence.weight,
                    1 if evidence.triggered else 0,
                    to_json(evidence.detail),
                ),
            )
        self.conn.commit()

    def list_by_project(self, project_id: str, task_id: str | None = None) -> list[RiskEvent]:
        if task_id:
            rows = self.conn.execute(
                "SELECT * FROM risk_events WHERE project_id=? AND task_id=? ORDER BY start_at, station_id",
                (project_id, task_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM risk_events WHERE project_id=? ORDER BY start_at, station_id",
                (project_id,),
            ).fetchall()
        return [self._event_from_row(row) for row in rows]

    def get(self, event_id: str) -> RiskEvent | None:
        row = self.conn.execute("SELECT * FROM risk_events WHERE id=?", (event_id,)).fetchone()
        return self._event_from_row(row) if row else None

    def list_evidence(self, event_id: str) -> list[EvidenceItem]:
        rows = self.conn.execute(
            "SELECT * FROM risk_evidence WHERE event_id=? ORDER BY weight DESC, metric", (event_id,)
        ).fetchall()
        return [
            EvidenceItem(
                id=row["id"],
                event_id=row["event_id"],
                result_id=row["result_id"],
                metric=row["metric"],
                station_id=row["station_id"],
                threshold=row["threshold"],
                peak_value=row["peak_value"],
                exceedance_ratio=row["exceedance_ratio"],
                weight=row["weight"],
                triggered=bool(row["triggered"]),
                detail=from_json(row["detail_json"], {}),
            )
            for row in rows
        ]

    @staticmethod
    def _event_from_row(row: Any) -> RiskEvent:
        return RiskEvent(
            id=row["id"],
            project_id=row["project_id"],
            task_id=row["task_id"],
            sub_task_id=row["sub_task_id"],
            station_id=row["station_id"],
            system=row["system"],
            start_epoch=row["start_epoch"],
            end_epoch=row["end_epoch"],
            start_at=row["start_at"],
            end_at=row["end_at"],
            assessment=RiskAssessment(
                risk_level=row["risk_level"],
                score=row["score"],
                confidence_score=row["confidence_score"],
                evidence_count=row["evidence_count"],
                method_version=row["method_version"],
            ),
            triggered_metrics=from_json(row["triggered_metrics_json"], []),
            summary=row["summary"],
            quality_notes=from_json(row["quality_notes_json"], []),
            created_at=row["created_at"],
        )
