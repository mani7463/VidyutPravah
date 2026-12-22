-- Migration 002: PS03 Kurnool synthetic dataset tables + isolated Scenario F-12 fixtures

CREATE TABLE IF NOT EXISTS substations (
    substation_id     TEXT PRIMARY KEY,
    substation_name   TEXT NOT NULL,
    district          TEXT NOT NULL,
    supply_level      TEXT NOT NULL,
    feeder_count      INTEGER NOT NULL,
    transformer_count INTEGER NOT NULL,
    sample_consumers  INTEGER NOT NULL,
    data_status       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feeders (
    feeder_no           TEXT PRIMARY KEY,
    substation_no       TEXT NOT NULL,
    rated_capacity_kva  REAL NOT NULL,
    operating_limit_pct REAL NOT NULL,
    network_status      TEXT NOT NULL,
    note                TEXT
);

CREATE TABLE IF NOT EXISTS transformers (
    transformer_id     TEXT PRIMARY KEY,
    substation_id      TEXT NOT NULL,
    feeder_id          TEXT NOT NULL,
    rated_capacity_kva REAL NOT NULL,
    installation_year  INTEGER NOT NULL,
    asset_condition    TEXT NOT NULL,
    network_status     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consumers (
    customer_id        TEXT PRIMARY KEY,
    customer_name      TEXT NOT NULL,
    meter_no           TEXT NOT NULL,
    phone_number       TEXT NOT NULL,
    area               TEXT NOT NULL,
    substation_no      TEXT NOT NULL,
    transformer_no     TEXT NOT NULL,
    feeder_no          TEXT NOT NULL,
    consumer_category  TEXT NOT NULL,
    tariff_category    TEXT NOT NULL,
    connection_phase   TEXT NOT NULL,
    sanctioned_load_kw REAL NOT NULL,
    data_status        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_consumers_area ON consumers(area);
CREATE INDEX IF NOT EXISTS idx_consumers_feeder ON consumers(feeder_no);
CREATE INDEX IF NOT EXISTS idx_consumers_tx ON consumers(transformer_no);
CREATE INDEX IF NOT EXISTS idx_consumers_meter ON consumers(meter_no);

CREATE TABLE IF NOT EXISTS feeder_load_hourly (
    timestamp_ist        TEXT NOT NULL,
    date                 TEXT NOT NULL,
    hour_ist             INTEGER NOT NULL,
    day_of_week_0mon     INTEGER NOT NULL,
    feeder_id            TEXT NOT NULL,
    substation_id        TEXT NOT NULL,
    load_kw              REAL NOT NULL,
    load_kva             REAL NOT NULL,
    assumed_power_factor REAL NOT NULL,
    rated_capacity_kva   REAL NOT NULL,
    utilisation_pct      REAL NOT NULL,
    temperature_c        REAL NOT NULL,
    rainfall_mm          REAL NOT NULL,
    holiday_event        TEXT,
    data_status          TEXT NOT NULL,
    PRIMARY KEY (feeder_id, timestamp_ist)
);

CREATE INDEX IF NOT EXISTS idx_flh_feeder_date ON feeder_load_hourly(feeder_id, date);

CREATE TABLE IF NOT EXISTS dt_telemetry_daily (
    date                 TEXT NOT NULL,
    transformer_id       TEXT NOT NULL,
    feeder_id            TEXT NOT NULL,
    rated_capacity_kva   REAL NOT NULL,
    assumed_power_factor REAL NOT NULL,
    energy_kwh           REAL NOT NULL,
    peak_kw              REAL NOT NULL,
    peak_kva             REAL NOT NULL,
    peak_utilisation_pct REAL NOT NULL,
    peak_hour_ist        INTEGER NOT NULL,
    temperature_c        REAL NOT NULL,
    risk_label           TEXT NOT NULL,
    data_status          TEXT NOT NULL,
    PRIMARY KEY (transformer_id, date)
);

CREATE INDEX IF NOT EXISTS idx_dt_tx_date ON dt_telemetry_daily(transformer_id, date);
CREATE INDEX IF NOT EXISTS idx_dt_feeder ON dt_telemetry_daily(feeder_id);

CREATE TABLE IF NOT EXISTS consumer_daily_usage (
    reading_date             TEXT NOT NULL,
    meter_no                 TEXT NOT NULL,
    customer_id              TEXT NOT NULL,
    area                     TEXT NOT NULL,
    transformer_no           TEXT NOT NULL,
    feeder_no                TEXT NOT NULL,
    daily_energy_kwh         REAL NOT NULL,
    estimated_peak_demand_kw REAL NOT NULL,
    reading_type             TEXT NOT NULL,
    PRIMARY KEY (meter_no, reading_date)
);

CREATE INDEX IF NOT EXISTS idx_cdu_customer ON consumer_daily_usage(customer_id, reading_date);

CREATE TABLE IF NOT EXISTS weather_daily (
    date               TEXT NOT NULL,
    area               TEXT NOT NULL,
    temperature_c      REAL NOT NULL,
    rainfall_mm        REAL NOT NULL,
    wind_speed_kmph    REAL NOT NULL,
    lightning_reported TEXT NOT NULL,
    weather_source     TEXT NOT NULL,
    PRIMARY KEY (area, date)
);

CREATE TABLE IF NOT EXISTS load_alerts (
    alert_id        TEXT PRIMARY KEY,
    observed_at_ist TEXT NOT NULL,
    transformer_id  TEXT NOT NULL,
    feeder_id       TEXT NOT NULL,
    utilisation_pct REAL NOT NULL,
    risk_label      TEXT NOT NULL,
    interpretation  TEXT NOT NULL,
    data_status     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kurnool_complaints (
    complaint_id             TEXT PRIMARY KEY,
    complaint_date           TEXT NOT NULL,
    customer_id              TEXT NOT NULL,
    meter_no                 TEXT NOT NULL,
    area                     TEXT NOT NULL,
    transformer_no           TEXT NOT NULL,
    feeder_no                TEXT NOT NULL,
    complaint_category       TEXT NOT NULL,
    language                 TEXT NOT NULL,
    complaint_text           TEXT NOT NULL,
    landmark                 TEXT,
    severity_reported        TEXT NOT NULL,
    status                   TEXT NOT NULL,
    linked_event_id          TEXT,
    data_status              TEXT NOT NULL,
    consumer_mapping_matches INTEGER,
    event_mapping_status     TEXT,
    text_script              TEXT,
    cluster_status           TEXT,
    verification_rule        TEXT
);

CREATE INDEX IF NOT EXISTS idx_kc_feeder ON kurnool_complaints(feeder_no);
CREATE INDEX IF NOT EXISTS idx_kc_tx ON kurnool_complaints(transformer_no);
CREATE INDEX IF NOT EXISTS idx_kc_area ON kurnool_complaints(area);

CREATE TABLE IF NOT EXISTS outage_events (
    event_id           TEXT PRIMARY KEY,
    event_date         TEXT NOT NULL,
    area               TEXT NOT NULL,
    substation_no      TEXT NOT NULL,
    transformer_no     TEXT NOT NULL,
    feeder_no          TEXT NOT NULL,
    event_type         TEXT NOT NULL,
    weather_condition  TEXT,
    consumers_affected INTEGER NOT NULL,
    duration_minutes   REAL,
    root_cause_status  TEXT NOT NULL,
    restoration_status TEXT NOT NULL,
    data_status        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_oe_tx ON outage_events(transformer_no);
CREATE INDEX IF NOT EXISTS idx_oe_feeder ON outage_events(feeder_no);

CREATE TABLE IF NOT EXISTS maintenance_records (
    maintenance_id           TEXT PRIMARY KEY,
    scheduled_or_actual_date TEXT NOT NULL,
    substation_no            TEXT NOT NULL,
    transformer_no           TEXT NOT NULL,
    feeder_no                TEXT NOT NULL,
    maintenance_type         TEXT NOT NULL,
    maintenance_status       TEXT NOT NULL,
    findings                 TEXT,
    data_status              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS staff_members (
    staff_id               TEXT PRIMARY KEY,
    staff_name             TEXT NOT NULL,
    staff_role             TEXT NOT NULL,
    phone_number           TEXT NOT NULL,
    home_substation_id     TEXT NOT NULL,
    primary_feeder_id      TEXT NOT NULL,
    employment_status      TEXT NOT NULL,
    default_shift          TEXT NOT NULL,
    qualification_level    INTEGER NOT NULL,
    qualification_category TEXT NOT NULL,
    experience_years_band  TEXT,
    scope                  TEXT,
    line_transformer_skill TEXT,
    voltage_auth_status    TEXT,
    safety_training_status TEXT,
    restriction            TEXT,
    availability_status    TEXT,
    shift_start_ist        TEXT,
    shift_end_ist          TEXT,
    roster_date            TEXT,
    replacement_staff_id   TEXT,
    coverage_type          TEXT,
    assigned_area          TEXT,
    assigned_tx_ids        TEXT,
    mapped_area_labels     TEXT,
    data_status            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS field_inspections (
    inspection_id          TEXT PRIMARY KEY,
    event_id               TEXT,
    transformer_id         TEXT NOT NULL,
    feeder_id              TEXT NOT NULL,
    area                   TEXT NOT NULL,
    staff_id               TEXT NOT NULL,
    staff_level            INTEGER NOT NULL,
    inspected_at_ist       TEXT,
    reported_at_ist        TEXT,
    inspection_status      TEXT NOT NULL,
    field_note             TEXT,
    supervisor_status      TEXT,
    evidence_id            TEXT,
    data_status            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence_records (
    evidence_id           TEXT PRIMARY KEY,
    source_table          TEXT NOT NULL,
    source_record_id      TEXT NOT NULL,
    related_event_or_case TEXT,
    asset_id              TEXT NOT NULL,
    recorded_at_ist       TEXT,
    last_verified_at_ist  TEXT,
    verification_status   TEXT NOT NULL,
    evidence_summary      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_rules (
    rule_id             TEXT PRIMARY KEY,
    rule_group          TEXT NOT NULL,
    topic               TEXT NOT NULL,
    rule_text           TEXT NOT NULL,
    minimum_level       INTEGER,
    safety_gate         TEXT,
    source_reference    TEXT,
    approval_required   INTEGER NOT NULL DEFAULT 1,
    verification_status TEXT NOT NULL
);

-- Isolated PS03 Critical Thinking Twist fixture tables (excluded from baseline & ML training)
CREATE TABLE IF NOT EXISTS scenario_f12_meta (
    scenario_id         TEXT PRIMARY KEY,
    feeder_id           TEXT NOT NULL,
    consumer_population INTEGER NOT NULL,
    transformer_count   INTEGER NOT NULL,
    usual_peak_pct      REAL NOT NULL,
    forecast_peak_pct   REAL NOT NULL,
    forecast_at_ist     TEXT NOT NULL,
    risk_label          TEXT NOT NULL,
    status              TEXT NOT NULL,
    data_status         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scenario_f12_assets (
    scenario_id               TEXT NOT NULL,
    transformer_id            TEXT NOT NULL,
    feeder_id                 TEXT NOT NULL,
    area                      TEXT NOT NULL,
    served_consumers          INTEGER NOT NULL,
    repeated_high_load_alerts INTEGER NOT NULL,
    data_status               TEXT NOT NULL,
    PRIMARY KEY (scenario_id, transformer_id)
);

CREATE TABLE IF NOT EXISTS scenario_f12_complaints (
    complaint_id             TEXT PRIMARY KEY,
    scenario_id              TEXT NOT NULL,
    masked_service_id        TEXT NOT NULL,
    village                  TEXT NOT NULL,
    transformer_id           TEXT NOT NULL,
    feeder_id                TEXT NOT NULL,
    reported_at_ist          TEXT NOT NULL,
    landmark                 TEXT NOT NULL,
    language                 TEXT NOT NULL,
    complaint_text           TEXT NOT NULL,
    category                 TEXT NOT NULL,
    verification_status      TEXT NOT NULL,
    expected_candidate_group TEXT NOT NULL,
    data_status              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scenario_f12_evidence (
    evidence_id         TEXT PRIMARY KEY,
    scenario_id         TEXT NOT NULL,
    source_type         TEXT NOT NULL,
    asset_id            TEXT NOT NULL,
    recorded_at_ist     TEXT NOT NULL,
    evidence_summary    TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    expected_handling   TEXT NOT NULL
);
