CREATE TABLE IF NOT EXISTS regional_risk_events (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    score REAL NOT NULL,
    confidence_score REAL NOT NULL,
    station_ids_json TEXT NOT NULL,
    centroid_latitude REAL,
    centroid_longitude REAL,
    method_version TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id),
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS regional_risk_event_members (
    regional_event_id TEXT NOT NULL,
    risk_event_id TEXT NOT NULL,
    PRIMARY KEY (regional_event_id, risk_event_id),
    FOREIGN KEY (regional_event_id) REFERENCES regional_risk_events(id) ON DELETE CASCADE,
    FOREIGN KEY (risk_event_id) REFERENCES risk_events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_regional_risk_events_project_start
    ON regional_risk_events(project_id, start_at);
CREATE INDEX IF NOT EXISTS idx_regional_risk_events_task
    ON regional_risk_events(task_id);
