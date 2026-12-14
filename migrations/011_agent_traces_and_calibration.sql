-- Migration 011: Coordinated Multi-Agent Trace and Bounded Handoff Stop Reason
-- Feature owners: diagnosis, investigations (CDT Stage 06/07 Multi-Agent Explainability)

ALTER TABLE diagnosis_findings
    ADD COLUMN IF NOT EXISTS agent_trace_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS stop_reason TEXT NOT NULL DEFAULT '';
