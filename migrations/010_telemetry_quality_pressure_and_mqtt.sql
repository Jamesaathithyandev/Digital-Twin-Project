-- Migration 010: Telemetry Quality Flags, Quality Issue Audit, and Pressure Channel Support
-- Preserves existing observations (default quality='valid') and adds durable quality issue recording.

ALTER TABLE telemetry_observations
    ADD COLUMN IF NOT EXISTS quality TEXT NOT NULL DEFAULT 'valid';

ALTER TABLE twin_channel_snapshots
    ADD COLUMN IF NOT EXISTS quality TEXT NOT NULL DEFAULT 'valid';

CREATE TABLE IF NOT EXISTS telemetry_quality_issues (
    issue_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    channel TEXT NOT NULL,
    quality TEXT NOT NULL,
    raw_value DOUBLE PRECISION,
    unit TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    run_scope TEXT NOT NULL DEFAULT 'live'
);

CREATE INDEX IF NOT EXISTS idx_quality_issues_machine_time
    ON telemetry_quality_issues (machine_id, recorded_at DESC);
