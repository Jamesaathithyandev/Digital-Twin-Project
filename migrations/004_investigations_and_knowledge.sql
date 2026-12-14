-- Migration 004: Investigation Jobs, Attempts, Results, and Local Knowledge Retrieval
-- Feature owners: investigations, knowledge (CDT-DOC-009 §§3-6, CDT-DOC-011 §§2-6)

CREATE TABLE IF NOT EXISTS investigation_jobs (
    job_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL,
    evidence_snapshot_json JSONB NOT NULL,
    idempotency_key TEXT,
    idempotency_requests_json JSONB,
    variant TEXT NOT NULL DEFAULT 'C',
    created_by_user_id TEXT,
    current_attempt_id TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    usable_result_id TEXT,
    last_error TEXT,
    updated_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_investigation_jobs_tenant_idemp
    ON investigation_jobs (tenant_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_investigation_jobs_claimable
    ON investigation_jobs (status, created_at, job_id);

CREATE TABLE IF NOT EXISTS investigation_attempts (
    attempt_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES investigation_jobs(job_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    worker_id TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    lease_expires_at TEXT NOT NULL,
    completed_at TEXT,
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    retrieval_config_version TEXT NOT NULL,
    failure_reason TEXT,
    error_code TEXT,
    UNIQUE (job_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS investigation_results (
    result_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES investigation_jobs(job_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL,
    machine_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL REFERENCES investigation_attempts(attempt_id) ON DELETE RESTRICT,
    variant TEXT NOT NULL,
    suspected_cause TEXT NOT NULL,
    summary TEXT NOT NULL,
    uncertainty TEXT NOT NULL,
    uncertainty_reason TEXT NOT NULL DEFAULT '',
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    retrieval_config_version TEXT NOT NULL,
    evidence_refs_used_json JSONB NOT NULL,
    limitations_json JSONB NOT NULL,
    created_at TEXT NOT NULL,
    model_is_substitute BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS document_revisions (
    revision_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'manual',
    revision TEXT NOT NULL DEFAULT '1.0',
    equipment_tags_json JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    approved_by TEXT,
    approved_at TEXT,
    retired_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_revisions_tenant_status
    ON document_revisions (tenant_id, status);

CREATE TABLE IF NOT EXISTS document_passages (
    passage_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    revision_id TEXT NOT NULL REFERENCES document_revisions(revision_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL,
    heading TEXT NOT NULL,
    section_locator TEXT NOT NULL,
    text TEXT NOT NULL,
    component_tags_json JSONB NOT NULL,
    channel_tags_json JSONB NOT NULL,
    content_hash TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_document_passages_tenant_rev
    ON document_passages (tenant_id, revision_id);

CREATE TABLE IF NOT EXISTS local_cases (
    case_id TEXT NOT NULL,
    version TEXT NOT NULL,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
    source_incident_id TEXT NOT NULL,
    source_provenance TEXT NOT NULL DEFAULT 'simulated',
    operating_regime TEXT NOT NULL DEFAULT 'nominal',
    machine_category TEXT NOT NULL DEFAULT 'induction_motor',
    component_inventory_json JSONB NOT NULL,
    sensor_capabilities_json JSONB NOT NULL,
    observed_features_json JSONB NOT NULL,
    fault_signature TEXT NOT NULL DEFAULT '',
    confirmed_cause TEXT,
    intervention TEXT NOT NULL DEFAULT '',
    observed_outcome TEXT NOT NULL DEFAULT '',
    evidence_refs_json JSONB NOT NULL,
    applicability_limits TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    validated_by TEXT,
    validated_at TEXT,
    retired_at TEXT,
    replay_family_id TEXT,
    PRIMARY KEY (case_id, version)
);

CREATE INDEX IF NOT EXISTS idx_local_cases_tenant_status
    ON local_cases (tenant_id, status);

CREATE TABLE IF NOT EXISTS knowledge_index_revisions (
    index_revision_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    revision_ids_json JSONB NOT NULL,
    case_keys_json JSONB NOT NULL,
    ranking_config TEXT NOT NULL DEFAULT 'lexical_metadata_v1',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_index_active_tenant
    ON knowledge_index_revisions (tenant_id)
    WHERE is_active = TRUE;
