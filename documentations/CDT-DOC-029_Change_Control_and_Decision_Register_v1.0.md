# Change Control and Decision Register

**CDT-DOC-029 · v1.0 · 24 November 2026**  
**Owner** — Project team  
**Status** — Working governance baseline for team and guide review  
**Inputs** — Project Charter §19 and CDT-DOC-003, 004, 016–019

## 1. Change workflow

1. Record the proposed change, reason, requester, affected documents or build, and urgency.
2. Assess effects on charter scope, workload, cost, milestones, requirements, safety, data access and research comparability. Identify the evidence supporting the change.
3. Have the team review significant changes. Obtain guide approval for academic scope changes. Capture minor architecture choices in a decision record with their trade-offs.
4. Apply accepted changes to the controlling documents, work packages, fixtures, configuration and acceptance evidence. Update versions and inform the affected workstreams.
5. Verify implementation and close the record with the reviewer, date and evidence. Preserve rejected or deferred requests with rationale.

Before the held-out freeze, label each research decision with its evidence and version. After freeze, an affected run requires a deviation record describing when the issue was found, whether outcomes had been inspected, and which comparisons can still be interpreted. Correct leakage, invalid eligibility or broken parity before using the affected evidence. Retain initial outputs under authorized access and identify the analysis revision.

## 2. Decisions to confirm

| ID | Decision | Current basis | Resolve by |
|---|---|---|---|
| DEC-01 | Workstream assignments and calendar start | Charter roles and relative WBS weeks | Project kickoff |
| DEC-02 | API and worker runtime, database and deployment | React, Python and PostgreSQL proposed in CDT-DOC-007. Hosting choice depends on pilot constraints. | Before implementation contracts and before hosted commitment |
| DEC-03 | Roles, publication authority, permitted fields and retention | SRS and exchange protocol propose capability-based review and versioned access. | Before activating exchange |
| DEC-04 | Device, sensor models, references, guarding and parts budget | CDT-DOC-014 defines functions, approved trials and measurement limits. | Procurement and physical readiness gates |
| DEC-05 | Detector, baseline, profile and retrieval settings | Proposed detector and lexical search pilots in CDT-DOC-010–011. | Evaluation freeze |
| DEC-06 | CVFKS score, thresholds, evidence rubric and candidate limits | CDT-DOC-013 proposes a weighted score with mandatory gates. | Evaluation freeze |
| DEC-07 | Evaluation counts, retry and analysis rules | CDT-DOC-016 supplies pilot allocations and reporting defaults. | Before held-out runs |
| DEC-08 | Academic formatting, manuscript venue and contributor record | Drafts are ready for evidence and institutional requirements. | Before submission or public release |

## 3. Working records

| Change ID and date | Proposed change and rationale | Scope, cost, schedule or research impact | Authority and disposition | Updated items and verification |
|---|---|---|---|---|
| DEC-02 / 2026-12-13 | Selected Python `3.11.9` stdlib HTTP/WSGI + PostgreSQL `18.6` (`psycopg 3.3.10`) + React `18.3` / Vite `6.4.6`. | Satisfies modular monolith deployment with zero ORM lock-in and full ACID transactions. | Implemented | `migrations/001`–`007`, `test_postgres_persistence.py` (4/4). |
| DEC-03 / 2026-12-13 | Enforced capability-based RBAC (`engineer`, `publisher`, `inspect_machine`), SHA-256 preview digest binding, and warm-cache revalidation. | Prevents non-engineers/non-publishers from altering findings or publishing unreviewed previews. | Implemented | `test_diagnosis_and_review.py`, `test_knowledge_exchange.py`. |
| DEC-04 / 2026-12-13 | Completed `POST /v1/telemetry` + `hardware/motor_gateway/` adapter; logged physical rig (`HW-01`, `HW-08`) blocked pending physical equipment. | Preserves simulation/evaluation independence while keeping physical vs simulated provenance distinct. | Software verified / Hardware blocked | `test_physical_gateway.py` (2/2), `hardware/motor_gateway/README.md`. |
| DEC-05..07 / 2026-12-13 | Froze `pilot_protocol_v1.json` (`alert_threshold=5.0`, `scale_floor=0.5`, CVFKS `0.25/0.25/0.25/0.25`, `threshold=0.70`, `model_is_substitute=True`). | Enables reproducible `18+6` pilot and `60+18` held-out paired comparison with blind `evaluation/labels/`. | Frozen & Executed | `evaluation/runners/run_all.py`, `held_out_results.json`. |
| DEC-08 / 2026-12-13 | Deferred `DEL-012` (3D UI), `DEL-013` (Extra reporting), and `DEL-014` (Cloud deploy) beyond core acceptance release. | Keeps focus on verified core workflows per Stage 12 priority rules. | Deferred | `CDT-DOC-030` checklist, `STATUS.md`. |

For an architecture decision, record the problem, constraints, alternatives considered, chosen option, consequences, date, owner and superseded decision. For a research deviation, include the freeze revision, affected episode IDs, comparable cohort remaining, remedial action and implications for the report.

**Revision** — Initial change and decision register.  
**Approval** — Team and guide review pending.
