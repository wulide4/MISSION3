CREATE TABLE IF NOT EXISTS disturbance_processes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    peak_at TEXT,
    risk_level TEXT NOT NULL,
    score REAL NOT NULL,
    confidence_score REAL NOT NULL,
    station_ids_json TEXT NOT NULL,
    primary_regional_event_id TEXT,
    phase_summary TEXT,
    centroid_latitude REAL,
    centroid_longitude REAL,
    method_version TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id),
    FOREIGN KEY (task_id) REFERENCES tasks(id),
    FOREIGN KEY (primary_regional_event_id) REFERENCES regional_risk_events(id)
);

CREATE TABLE IF NOT EXISTS disturbance_process_members (
    process_id TEXT NOT NULL,
    regional_event_id TEXT NOT NULL,
    PRIMARY KEY (process_id, regional_event_id),
    FOREIGN KEY (process_id) REFERENCES disturbance_processes(id) ON DELETE CASCADE,
    FOREIGN KEY (regional_event_id) REFERENCES regional_risk_events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_disturbance_processes_project_start
    ON disturbance_processes(project_id, start_at);
CREATE INDEX IF NOT EXISTS idx_disturbance_processes_task
    ON disturbance_processes(task_id);
