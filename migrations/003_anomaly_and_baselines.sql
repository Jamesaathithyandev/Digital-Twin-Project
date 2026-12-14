-- Migration 003: Versioned Baselines and Activation Audit History
-- Feature owner: anomaly_detection (CDT-DOC-008 §6, CDT-DOC-010 §5)

CREATE TABLE IF NOT EXISTS baselines (
    baseline_id TEXT NOT NULL,
    version TEXT NOT NULL,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    operating_regime TEXT NOT NULL,
    channel TEXT NOT NULL,
    profile_version TEXT NOT NULL,
    feature_name TEXT NOT NULL,
    median DOUBLE PRECISION NOT NULL,
    mad DOUBLE PRECISION NOT NULL,
    training_window_ids_json JSONB NOT NULL,
    training_episode_ids_json JSONB NOT NULL,
    window_count INTEGER NOT NULL,
    episode_count INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate',
    created_at TEXT NOT NULL,
    scale_floor DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    reviewer_user_id TEXT,
    reviewed_at TEXT,
    review_rationale TEXT,
    activated_at TEXT,
    activated_by TEXT,
    previous_version TEXT,
    PRIMARY KEY (baseline_id, version)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_baselines_single_active
    ON baselines (machine_id, LOWER(operating_regime), LOWER(channel), profile_version)
    WHERE status = 'active';

CREATE INDEX IF NOT EXISTS idx_baselines_machine_lookup
    ON baselines (machine_id, LOWER(operating_regime), LOWER(channel));

CREATE TABLE IF NOT EXISTS baseline_activation_history (
    id BIGSERIAL PRIMARY KEY,
    baseline_id TEXT NOT NULL,
    version TEXT NOT NULL,
    machine_id TEXT NOT NULL,
    operating_regime TEXT NOT NULL,
    channel TEXT NOT NULL,
    profile_version TEXT NOT NULL,
    activated_by TEXT NOT NULL,
    activated_at TEXT NOT NULL,
    previous_version TEXT,
    training_window_ids_json JSONB NOT NULL,
    training_episode_ids_json JSONB NOT NULL
);
