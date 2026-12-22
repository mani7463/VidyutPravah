-- Migration 001: Initial schema for electricity-agents
-- SQLite-compatible DDL; easily adaptable to PostgreSQL.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assets (
    asset_id                 TEXT PRIMARY KEY,
    name                     TEXT NOT NULL,
    asset_type               TEXT NOT NULL,
    zone                     TEXT NOT NULL,
    parent_asset_id          TEXT,
    rated_capacity_kva       REAL NOT NULL,
    voltage_kv               REAL NOT NULL,
    age_years                REAL NOT NULL,
    customer_count           INTEGER NOT NULL DEFAULT 0,
    critical_loads_json      TEXT NOT NULL DEFAULT '[]',
    maintenance_overdue_days INTEGER NOT NULL DEFAULT 0,
    status                   TEXT NOT NULL DEFAULT 'online',
    latitude                 REAL NOT NULL,
    longitude                REAL NOT NULL,
    FOREIGN KEY (parent_asset_id) REFERENCES assets(asset_id)
);

CREATE INDEX IF NOT EXISTS idx_assets_zone ON assets(zone);
CREATE INDEX IF NOT EXISTS idx_assets_parent ON assets(parent_asset_id);

CREATE TABLE IF NOT EXISTS telemetry_readings (
    reading_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id            TEXT NOT NULL,
    timestamp           TEXT NOT NULL,
    load_kw             REAL NOT NULL,
    voltage_pu          REAL NOT NULL,
    current_amps        REAL NOT NULL,
    power_factor        REAL NOT NULL,
    temperature_c       REAL NOT NULL,
    ambient_temp_c      REAL NOT NULL DEFAULT 28.0,
    humidity_pct        REAL NOT NULL DEFAULT 55.0,
    frequency_hz        REAL NOT NULL DEFAULT 50.0,
    phase_imbalance_pct REAL NOT NULL DEFAULT 1.5,
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id),
    UNIQUE (asset_id, timestamp)
);

CREATE INDEX IF NOT EXISTS idx_telemetry_asset_ts ON telemetry_readings(asset_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS complaints (
    complaint_id          TEXT PRIMARY KEY,
    asset_id              TEXT,
    zone                  TEXT NOT NULL,
    customer_id           TEXT NOT NULL,
    category              TEXT NOT NULL,
    description           TEXT NOT NULL,
    reported_at           TEXT NOT NULL,
    priority              TEXT NOT NULL DEFAULT 'medium',
    status                TEXT NOT NULL DEFAULT 'open',
    has_critical_facility INTEGER NOT NULL DEFAULT 0,
    latitude              REAL,
    longitude             REAL,
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id)
);

CREATE INDEX IF NOT EXISTS idx_complaints_status ON complaints(status);
CREATE INDEX IF NOT EXISTS idx_complaints_asset ON complaints(asset_id);

CREATE TABLE IF NOT EXISTS outages (
    outage_id                  TEXT PRIMARY KEY,
    asset_id                   TEXT NOT NULL,
    zone                       TEXT NOT NULL,
    affected_customers         INTEGER NOT NULL DEFAULT 0,
    severity                   TEXT NOT NULL,
    status                     TEXT NOT NULL,
    cause                      TEXT NOT NULL DEFAULT 'Under investigation',
    started_at                 TEXT NOT NULL,
    estimated_restoration_at   TEXT,
    restored_at                TEXT,
    assigned_crew_id           TEXT,
    related_complaint_ids_json TEXT NOT NULL DEFAULT '[]',
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id)
);

CREATE INDEX IF NOT EXISTS idx_outages_status ON outages(status);
CREATE INDEX IF NOT EXISTS idx_outages_asset ON outages(asset_id);

CREATE TABLE IF NOT EXISTS crews (
    crew_id             TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    zone                TEXT NOT NULL,
    certifications_json TEXT NOT NULL DEFAULT '[]',
    status              TEXT NOT NULL DEFAULT 'available',
    max_concurrent_jobs INTEGER NOT NULL DEFAULT 2,
    active_job_count    INTEGER NOT NULL DEFAULT 0,
    shift_ends_at       TEXT,
    latitude            REAL NOT NULL,
    longitude           REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_crews_status ON crews(status);

CREATE TABLE IF NOT EXISTS work_orders (
    work_order_id                TEXT PRIMARY KEY,
    asset_id                     TEXT NOT NULL,
    outage_id                    TEXT,
    crew_id                      TEXT,
    action_type                  TEXT NOT NULL,
    title                        TEXT NOT NULL,
    description                  TEXT NOT NULL,
    severity                     TEXT NOT NULL,
    status                       TEXT NOT NULL,
    required_certifications_json TEXT NOT NULL DEFAULT '[]',
    scheduled_start              TEXT,
    estimated_duration_hours     REAL NOT NULL DEFAULT 2.0,
    requires_deenergization      INTEGER NOT NULL DEFAULT 0,
    created_at                   TEXT NOT NULL,
    run_id                       TEXT,
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id),
    FOREIGN KEY (crew_id) REFERENCES crews(crew_id)
);

CREATE INDEX IF NOT EXISTS idx_work_orders_status ON work_orders(status);
CREATE INDEX IF NOT EXISTS idx_work_orders_asset ON work_orders(asset_id);
CREATE INDEX IF NOT EXISTS idx_work_orders_crew ON work_orders(crew_id);

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id                TEXT PRIMARY KEY,
    mode                  TEXT NOT NULL,
    status                TEXT NOT NULL,
    overall_severity      TEXT NOT NULL,
    executive_summary     TEXT NOT NULL,
    requested_by          TEXT NOT NULL,
    request_json          TEXT NOT NULL,
    response_json         TEXT NOT NULL,
    pending_approvals_cnt INTEGER NOT NULL DEFAULT 0,
    conflicts_cnt         INTEGER NOT NULL DEFAULT 0,
    started_at            TEXT NOT NULL,
    completed_at          TEXT
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_started ON agent_runs(started_at DESC);

CREATE TABLE IF NOT EXISTS approval_requests (
    approval_id     TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL,
    action_id       TEXT NOT NULL,
    action_type     TEXT NOT NULL,
    title           TEXT NOT NULL,
    reason          TEXT NOT NULL,
    policy_rule     TEXT NOT NULL,
    severity        TEXT NOT NULL,
    risk_score      REAL NOT NULL,
    target_asset_id TEXT,
    target_crew_id  TEXT,
    payload_json    TEXT NOT NULL DEFAULT '{}',
    status          TEXT NOT NULL DEFAULT 'pending',
    requested_at    TEXT NOT NULL,
    decided_at      TEXT,
    decided_by      TEXT,
    decision_notes  TEXT,
    FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_approvals_status ON approval_requests(status);
CREATE INDEX IF NOT EXISTS idx_approvals_run ON approval_requests(run_id);

CREATE TABLE IF NOT EXISTS forecast_history (
    forecast_id          TEXT PRIMARY KEY,
    asset_id             TEXT NOT NULL,
    model_version        TEXT NOT NULL,
    horizon_hours        INTEGER NOT NULL,
    peak_load_kw         REAL NOT NULL,
    peak_utilization_pct REAL NOT NULL,
    peak_timestamp       TEXT NOT NULL,
    response_json        TEXT NOT NULL,
    created_at           TEXT NOT NULL,
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id)
);

CREATE INDEX IF NOT EXISTS idx_forecast_history_asset ON forecast_history(asset_id, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type   TEXT NOT NULL,
    entity_type  TEXT NOT NULL,
    entity_id    TEXT,
    actor        TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);
