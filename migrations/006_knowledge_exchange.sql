-- Migration 006: Controlled Knowledge Exchange Previews, Immutable Shared Cases, and Withdrawals
-- Feature owners: knowledge_exchange, diagnosis (CDT-DOC-006 FR-11..13, NFR-01, NFR-03, CDT-DOC-013 §§2-4)

ALTER TABLE diagnosis_findings
    ADD COLUMN IF NOT EXISTS external_assessment_json JSONB;

CREATE TABLE IF NOT EXISTS shared_case_previews (
    preview_id TEXT PRIMARY KEY,
    source_case_id TEXT NOT NULL,
    source_case_version TEXT NOT NULL,
    owner_tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    preview_digest TEXT NOT NULL,
    sanitized_payload_json JSONB NOT NULL,
    excluded_fields_json JSONB NOT NULL,
    audience_scope TEXT NOT NULL,
    allowed_tenant_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shared_case_previews_owner
    ON shared_case_previews (owner_tenant_id, source_case_id, created_at);

CREATE TABLE IF NOT EXISTS shared_cases (
    case_id TEXT NOT NULL,
    version TEXT NOT NULL,
    source_case_id TEXT NOT NULL,
    source_case_version TEXT NOT NULL,
    owner_tenant_id TEXT NOT NULL REFERENCES organizations(organization_id) ON DELETE RESTRICT,
    source_alias TEXT NOT NULL,
    machine_category TEXT NOT NULL,
    component_inventory_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    sensor_capabilities_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    critical_features_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    operating_regime TEXT NOT NULL,
    source_provenance TEXT NOT NULL,
    fault_signature TEXT NOT NULL,
    confirmed_cause TEXT NOT NULL,
    action TEXT NOT NULL DEFAULT '',
    outcome_summary TEXT NOT NULL DEFAULT '',
    applicability_limits TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'published',
    audience_scope TEXT NOT NULL DEFAULT 'all_participants',
    allowed_tenant_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    preview_id TEXT NOT NULL,
    preview_digest TEXT NOT NULL,
    published_by TEXT NOT NULL,
    published_at TEXT NOT NULL,
    supersedes_version TEXT,
    withdrawn_by TEXT,
    withdrawn_at TEXT,
    withdrawal_reason TEXT,
    replay_family_id TEXT,
    PRIMARY KEY (case_id, version)
);

CREATE INDEX IF NOT EXISTS idx_shared_cases_status_owner
    ON shared_cases (status, owner_tenant_id, published_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_shared_cases_preview_digest
    ON shared_cases (owner_tenant_id, source_case_id, source_case_version, preview_digest);

CREATE TABLE IF NOT EXISTS exchange_state (
    state_key TEXT PRIMARY KEY,
    index_version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
