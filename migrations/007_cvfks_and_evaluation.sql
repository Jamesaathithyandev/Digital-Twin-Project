-- Migration 007: CVFKS Candidate Pools, Compatibility Decision Traces, and Evaluation Runs
-- Feature owners: cvfks, evaluation (CDT-DOC-006 FR-14..15, FR-18, CDT-DOC-013 §5-7)

CREATE TABLE IF NOT EXISTS cvfks_candidate_pools (
    pool_id TEXT PRIMARY KEY,
    job_id TEXT REFERENCES investigation_jobs(job_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    variant TEXT NOT NULL,
    pool_hash TEXT NOT NULL,
    candidate_refs_json JSONB NOT NULL,
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cvfks_pools_job
    ON cvfks_candidate_pools (job_id, created_at);

CREATE TABLE IF NOT EXISTS cvfks_compatibility_decisions (
    decision_id TEXT PRIMARY KEY,
    seq BIGSERIAL NOT NULL,
    pool_id TEXT NOT NULL REFERENCES cvfks_candidate_pools(pool_id) ON DELETE CASCADE,
    job_id TEXT,
    case_id TEXT NOT NULL,
    case_version TEXT NOT NULL,
    outcome TEXT NOT NULL,
    failed_checks_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    reasons_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    score DOUBLE PRECISION,
    m_score DOUBLE PRECISION,
    f_score DOUBLE PRECISION,
    o_score DOUBLE PRECISION,
    e_score DOUBLE PRECISION,
    ordinary_relevance DOUBLE PRECISION,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cvfks_decisions_pool_seq
    ON cvfks_compatibility_decisions (pool_id, seq);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    run_id TEXT PRIMARY KEY,
    protocol_version TEXT NOT NULL,
    split_name TEXT NOT NULL,
    config_json JSONB NOT NULL,
    summary_json JSONB NOT NULL,
    created_at TEXT NOT NULL
);
