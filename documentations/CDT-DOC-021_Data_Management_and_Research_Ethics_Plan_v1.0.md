# Data Management and Research Ethics Plan

**CDT-DOC-021 · v1.0 · 24 November 2026**  
**Owner** — AI and Research Engineering with Software Engineering  
**Status** — Proposed data-handling baseline. Retention and institutional review requirements await confirmation.  
**Inputs** — CDT-DOC-006, 007, 011, 013 and 015–016

## 1. Data inventory

| Data class | Capture and authority | Storage, access and release |
|---|---|---|
| Simulated and replayed telemetry | Seeded scenario, source type, profile and event identifiers. | Tenant or isolated evaluation scope. Share only approved summaries. |
| Physical telemetry | Rig, profile, calibration, channel and approved trial conditions. | Physical tenant and authorized evaluator. Keep separate from simulator benchmarks. |
| Manual or service document | Source, title, revision, origin, asset scope and permission to use. | Approved local collection. Check permission before indexing, sending to a model or distributing excerpts. |
| Investigation and local case | Original hypothesis, authorized reviewer, rationale, action and outcome. | Private tenant record. Apply permissions to citation links and export. |
| Shared case version | Reviewed minimized payload, provenance alias, audience, status and approval. | Exchange grantees only. Current lifecycle and authorization govern access. |
| Reference labels and adjudication | Episode family, injected cause, onset, applicability or claim-support ratings. | Evaluator-only storage outside application retrieval, prompts and corpus. |
| Configuration and execution evidence | Software, source manifests, model settings, snapshots, metrics and failures. | Controlled project archive. Prepare a sanitized reproducibility package if sharing is approved. |
| Source credentials and model secrets | Provisioned to authorized services. | Protected configuration. Exclude from repository, logs, artifacts and screenshots. |

Prefer synthetic and approved material. If using a public dataset, record its source and usage conditions before incorporating it. If using industrial data or identifiable participant information becomes necessary, confirm permission and applicable institutional procedures before collection or external processing.

## 2. Lineage and split controls

Store stable identifiers for tenant, asset, source event, episode, replay family, observation window, baseline, investigation, evidence revision and evaluation run. Annotate simulated, physical and replay provenance. Map each held-out episode to a family before corpus construction. Separate source cases from recipient targets and prevent later target outcomes and filenames revealing the cause from reaching retrieval or model inputs.

At freeze, record the approved source and document manifest, local indexes, exchange versions, selected feature profiles, model configuration and reference label location. A change after freeze receives a deviation record with scope and affected outcomes. Preserve enough authorized inputs and settings for independent recalculation of the results.

## 3. Protection, access and lifecycle

Apply minimum permissions to records, indexes, caches, exports and backups. Reconfirm status and audience before shared material reaches a model or a reader. Keep the exact approved summary and its consent or authorization evidence where applicable. Review model-processing boundaries before external submission. Test removal of an obsolete exchange version from current use while handling historical references under current permissions.

Set retention periods and deletion authority with the team and guide. Distinguish withdrawal from deletion, and include derived indexes and backup handling in the retention decision. Restrict temporary review exports to their purpose. On suspected disclosure, pause the affected path, preserve scoped incident evidence, notify the responsible project authority and verify the correction before resuming.

| Item | Record |
|---|---|
| Dataset or corpus inventory | [ID, origin, permitted use, revision, location, owner] |
| Freeze record | [Manifest IDs, date, approver and exclusions] |
| Retention decision | [Data class, period, deletion or review authority, backup treatment] |
| Release review | [Recipient, exact artifacts, approvals, removed fields and date] |

## 4. Research integrity

Treat engineer and reviewer judgements as attributable records. Preserve disagreements and adjudication. Report unresolved diagnoses, technical failures, exclusions, missed useful cases and unhelpful transfers. Use measured physical evidence only within its observed operating conditions. Anonymize illustrative examples before including them in public presentations or a manuscript. Record funding or resource acknowledgements and disclose material limitations in the academic outputs.

**Revision** — Initial data and ethics plan.  
**Approval** — Team and guide review pending.
