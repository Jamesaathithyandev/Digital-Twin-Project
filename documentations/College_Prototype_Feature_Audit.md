# College prototype feature audit

14 December 2026. This review covers the running local demo, the 18 functional requirements in CDT-DOC-006, and the archived evaluation. It distinguishes behavior exercised in the browser, behavior exercised by backend or component tests, and gaps in the product workflow.

## Feature coverage

| Requirement | Evidence and current behavior | What remains |
| --- | --- | --- |
| FR-01 · Access | Session, ownership and role tests pass. The browser supports demo accounts and scoped factory selection. | The classroom endpoint authorizes against a fixed demo lathe. Carry the caller and actual selected machine into the complete workflow. |
| FR-02 · Machine and source registration | Backend registration, machine ownership, source binding and credential tests pass. The equipment registry supports authorized reads. | The demo uses seeded accounts, assets and sources. Document the administration path separately from dashboard controls. |
| FR-03 · Ingestion | Credentialed HTTP ingestion and unit, value, timestamp and configured-bound tests pass. | The physical bench still needs a real trial. |
| FR-04 · Twin and history | Floor switching, machine preview and explicit detail navigation worked in the browser. Tests cover history, freshness, late messages and duplicates. | Dashboard readings are fetched on selection or refresh. Some floor assets are illustrative. The designed floors use cutaway art with selectable pins and pan/zoom. |
| FR-05 · Replay | All seven scenarios ran through the analysis endpoint. Dropout produced 87 samples and 50% temperature coverage in the final window. Other runs produced 96 samples. | The UI plays exported traces. Analysis regenerates a fresh run for the fixed demo lathe. Connect both to the selected supported asset and a common run identity. |
| FR-06 · Detection and incidents | Fixed temperature rule, reviewed robust baseline, coverage, scoring and incident streaks have backend coverage. The workbench shows the individual window checks. | Carry the triggering evidence into a durable case. The demo has no continuous browser-to-investigation monitoring workflow. |
| FR-07–08 · Diagnosis, RAG and explanation | All seven runs completed two real local model calls with resolvable evidence keys. Browser tabs showed five roles and saved investigation citations. The retrieval service filters approved revisions by tenant and ranks passages by words and tags. | Upload, exact factory/machine applicability and retrieval from a shared persistent manual library are missing from the classroom flow. The UI cannot import an SOP. Workbench output is temporary. A valid citation key alone does not establish that a conclusion is correct. |
| FR-09–10 · Human review and local learning | Tests exercise engineer decisions, outcomes, validated cases and versioned baseline approval/activation. Saved investigations are available in the UI. | A newly generated classroom result cannot enter this workflow through its own investigation ID. |
| FR-11–12 · Publication | The frontend integration test exercised promotion, preview, publication, role enforcement and withdrawal on an isolated seeded server. Backend tests exercise versioning, audience and current access. | Demonstrate the same sequence starting from an actual new replay and retain it across restarts. |
| FR-13–14 · Shared knowledge compatibility | Backend and evaluation tests cover D1/D2 common-pool selection, mandatory compatibility checks, withholding and local fallback. Saved case explanations can display these decisions. | The classroom workbench uses local passages. Its research panel displays archived results. |
| FR-15 · Evaluation | The frozen substitute-model protocol ran on 60 fault and 18 healthy held-out episodes. C stayed at 47/60, D2 at 51/60, and the thermal detector reproduced F1 0.9744. | D1 was 44/60 in the first rerun. Three fresh processes with the same Python hash seed produced 46, 46 and 43 out of 60. The archived UI displays 45/60. Investigate episode-level differences before making a reproducibility claim. The local Qwen demonstration needs its own evaluation for any accuracy claim. |
| FR-16 · Hardware | Gateway and HTTP contract tests pass. | Energized motor, sensor calibration and physical end-to-end behavior remain unverified. |
| FR-17 · Audit | Review, baseline, citation and publication records contain history. | Complete coverage of denied requests and research-critical changes against the requirement was not established by this audit. |
| FR-18 · Failure and retries | Job retry, idempotency, atomicity and model-unavailability tests pass. The workbench retains measurements on model failure while the page is open. | Verify recovery of the same durable replay investigation after interruption in the new browser workflow. |

## Checks performed

- Full Python discovery used an isolated, newly created test database on the existing PostgreSQL 18.6 instance in WSL Ubuntu. All 377 tests passed, including restart, transactions, concurrent claims and end-to-end acceptance. The temporary database was removed afterward. The ordinary college launcher still uses in-memory demo storage.
- All 41 Vitest tests across 12 files passed with a fresh seeded test API on port 18084. The production Vite build succeeded.
- Browser walkthrough on the running college app exercised factory switching, equipment preview, explicit details, saved investigation, citation inspector, sharing, demo guide and all five tabs of a fresh overheating analysis. Publication and withdrawal were exercised by integration tests on the isolated API.
- Real inference returned possible overheating for the overheating and heavy-load scenarios, uncertainty for rotor imbalance and sensor dropout, unresolved elevated vibration for bearing wear, a possible motor stall for stall and no indicated fault for normal. This is a seven-scenario smoke test. The dropout recommendation identified sensor reporting times.
- A temporary copy of the evaluation runner reproduced the C and D2 counts and found the D1 discrepancy above. The archive was preserved. The loopback benchmark had 60 samples, p95 32.674 ms. It measures API receipt to twin read on this computer.
- The release checklist lists cloud hosting and extra maintenance reports as deferred. Academic review and physical rig acceptance remain separate from software test results.

## Code paths to start from

- `backend/src/digital_twin/features/simulation/role_demo.py` constructs a new seeded application per analysis. `backend/src/digital_twin/classroom_server.py` handles the fixed-machine request.
- `backend/src/digital_twin/features/knowledge/service.py` owns revisions, passages, retrieval and citations. Registration and approval through `app/wiring.py` currently use an inspection permission. The service allows passages to be appended to an approved revision. Resolve both points before exposing authoring.
- `backend/src/digital_twin/features/investigations/`, `diagnosis/`, `case_review/` and `knowledge_exchange/` contain the existing durable domain workflows. `web/src/features/simulation_demo/SimulationDemo.jsx` currently links to a saved example.
- `evaluation/runners/runner.py` and `features/knowledge_exchange/service.py` are starting points for comparing candidate IDs, scores and tie ordering on divergent episodes. The cause of the D1 discrepancy is unconfirmed.
