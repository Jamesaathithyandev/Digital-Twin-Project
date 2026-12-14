-- Migration 005: Capabilities, Structured Diagnosis Findings, Engineer Reviews, and Outcomes
-- Feature owners: identity, diagnosis, case_review (CDT-DOC-006 FR-07..10, FR-17, CDT-DOC-009 §4, CDT-DOC-012 §§2-4)

ALTER TABLE tenant_memberships
    ADD COLUMN IF NOT EXISTS capabilities_json JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE TABLE IF NOT EXISTS diagnosis_findings (
    diagnosis_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES investigation_jobs(job_id) ON DELETE CASCADE,
    result_id TEXT NOT NULL REFERENCES investigation_results(result_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    attempt_id TEXT NOT NULL REFERENCES investigation_attempts(attempt_id) ON DELETE RESTRICT,
    variant TEXT NOT NULL,
    status TEXT NOT NULL,
    leading_cause TEXT,
    uncertainty TEXT NOT NULL,
    uncertainty_reason TEXT NOT NULL DEFAULT '',
    hypotheses_json JSONB NOT NULL,
    recommendations_json JSONB NOT NULL,
    evidence_ledger_json JSONB NOT NULL,
    limitations_json JSONB NOT NULL,
    citation_audit_json JSONB NOT NULL,
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    model_is_substitute BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS engineer_reviews (
    review_id TEXT PRIMARY KEY,
    seq BIGSERIAL NOT NULL,
    job_id TEXT NOT NULL REFERENCES investigation_jobs(job_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    original_diagnosis_id TEXT NOT NULL REFERENCES diagnosis_findings(diagnosis_id) ON DELETE RESTRICT,
    original_leading_cause TEXT,
    decision TEXT NOT NULL,
    final_cause TEXT,
    rationale TEXT NOT NULL,
    supporting_evidence_ids_json JSONB NOT NULL,
    reviewer_user_id TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    promoted_local_case_id TEXT,
    promoted_local_case_version TEXT
);

CREATE INDEX IF NOT EXISTS idx_engineer_reviews_job_seq
    ON engineer_reviews (job_id, seq);

CREATE TABLE IF NOT EXISTS intervention_outcomes (
    outcome_id TEXT PRIMARY KEY,
    seq BIGSERIAL NOT NULL,
    job_id TEXT NOT NULL REFERENCES investigation_jobs(job_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    intervention_taken TEXT NOT NULL,
    observed_result TEXT NOT NULL,
    resolved_fault BOOLEAN,
    recorded_by_user_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_intervention_outcomes_job_seq
    ON intervention_outcomes (job_id, seq);
