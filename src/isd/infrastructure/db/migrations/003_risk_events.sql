CREATE TABLE IF NOT EXISTS risk_events (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    sub_task_id TEXT,
    station_id TEXT,
    system TEXT,
    start_epoch INTEGER NOT NULL,
    end_epoch INTEGER NOT NULL,
    start_at TEXT,
    end_at TEXT,
    risk_level TEXT NOT NULL,
    score REAL NOT NULL,
    confidence_score REAL NOT NULL,
    evidence_count INTEGER NOT NULL,
    method_version TEXT NOT NULL,
    triggered_metrics_json TEXT NOT NULL,
    summary TEXT NOT NULL,
    quality_notes_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id),
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS risk_evidence (
    id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    result_id TEXT NOT NULL,
    metric TEXT NOT NULL,
    station_id TEXT,
    threshold REAL NOT NULL,
    peak_value REAL,
    exceedance_ratio REAL,
    weight REAL NOT NULL,
    triggered INTEGER NOT NULL,
    detail_json TEXT NOT NULL,
    FOREIGN KEY (event_id) REFERENCES risk_events(id) ON DELETE CASCADE,
    FOREIGN KEY (result_id) REFERENCES results(id)
);

CREATE INDEX IF NOT EXISTS idx_risk_events_project_start
    ON risk_events(project_id, start_at);
CREATE INDEX IF NOT EXISTS idx_risk_events_task
    ON risk_events(task_id);
CREATE INDEX IF NOT EXISTS idx_risk_evidence_event
    ON risk_evidence(event_id);
