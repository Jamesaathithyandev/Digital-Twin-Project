-- Migration 002: Versioned Channel Profiles, Telemetry Observations, and Twin State
-- Feature owners: telemetry, twins (CDT-DOC-008 §§2-4, CDT-DOC-006 FR-03..04)

CREATE TABLE IF NOT EXISTS channel_profiles (
    scope_key TEXT NOT NULL,           -- '__global__' or 'machine:<machine_id>'
    channel_key TEXT NOT NULL,
    version TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    is_machine_override BOOLEAN NOT NULL DEFAULT FALSE,
    machine_id TEXT,
    canonical_unit TEXT NOT NULL,
    accepted_unit_aliases_json JSONB NOT NULL,
    expected_reporting_interval_seconds DOUBLE PRECISION NOT NULL,
    plausibility_bounds_json JSONB,
    measurement_quantity TEXT NOT NULL,
    measurement_point TEXT,
    axis TEXT,
    aggregation_window_seconds DOUBLE PRECISION,
    PRIMARY KEY (scope_key, channel_key, version)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_channel_profiles_active_scope
    ON channel_profiles (scope_key, channel_key)
    WHERE is_active = TRUE;

CREATE TABLE IF NOT EXISTS telemetry_observations (
    seq BIGSERIAL NOT NULL,
    source_id TEXT NOT NULL,
    run_scope TEXT NOT NULL DEFAULT 'live',
    event_id TEXT NOT NULL,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    channel TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    unit TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL,
    observed_at_raw TEXT NOT NULL,
    received_at_raw TEXT NOT NULL,
    provenance TEXT NOT NULL,
    profile_version TEXT,
    PRIMARY KEY (source_id, run_scope, event_id)
);

CREATE INDEX IF NOT EXISTS idx_telemetry_obs_machine_scope_chan
    ON telemetry_observations (machine_id, run_scope, LOWER(channel), observed_at);

CREATE INDEX IF NOT EXISTS idx_telemetry_obs_seq
    ON telemetry_observations (seq);

CREATE TABLE IF NOT EXISTS twin_channel_snapshots (
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    run_scope TEXT NOT NULL DEFAULT 'live',
    channel TEXT NOT NULL,
    value DOUBLE PRECISION,
    unit TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL,
    provenance TEXT NOT NULL,
    event_id TEXT NOT NULL DEFAULT '',
    freshness TEXT NOT NULL DEFAULT 'fresh',
    PRIMARY KEY (machine_id, run_scope, channel)
);
