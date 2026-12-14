-- Migration 009: Manual & SOP applicability scopes, source filename, and revision lineage
-- Feature owner: knowledge (scoped document revisions and human-authored SOP uploads)

ALTER TABLE document_revisions
    ADD COLUMN IF NOT EXISTS applicable_factory_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS applicable_machine_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS source_filename TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS supersedes_revision_id TEXT;
