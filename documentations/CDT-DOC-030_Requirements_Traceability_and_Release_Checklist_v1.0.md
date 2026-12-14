# Requirements Traceability and Release Checklist

**CDT-DOC-030 · v1.0 · 24 November 2026**  
**Owner** — Project team  
**Status** — Release checklist populated against Stage 01–12 verified build evidence (`2026-12-13`).  
**Inputs** — Project Charter §§12–13, CDT-DOC-003, 005–006, 016–020 and 025–026

Use this checklist to connect charter commitments to software requirements, development packages and evidence reviewed at handover. Record a build, test or archive reference and an actual disposition for each row. A draft document supplies a plan. Observed behavior and approved records supply completion evidence.

| Charter deliverable | Requirement or planning coverage | Release evidence |
|---|---|---|
| DEL-001 · Documentation repository | PRD-15, WBS 1.1–1.2, 8.1 | Indexed, versioned documents and a record of controlling revisions. |
| DEL-002 · Multi-tenant web app | PRD-01–03, FR-01–04, WBS 2.1–2.4 | VT-01–03 and successful registered tenant workflow. |
| DEL-003 · Six-scenario simulator | PRD-04, FR-05, WBS 3.1–3.4 | VT-03–04, seeded manifest and label isolation check. |
| DEL-004 · Twin engine | PRD-02–05, FR-02–06, WBS 2.2–2.4 | Live and replay states with freshness, ordering, provenance and traceable anomalies. |
| DEL-005 · ML anomaly engine | PRD-05, FR-06, NFR-06, WBS 4.1 | Frozen baseline, score outputs and detector metrics. |
| DEL-006 · Multi-agent AI engine | PRD-06, FR-07, WBS 4.3 | VT-05 and evidence-backed diagnosis with failure behavior. |
| DEL-007 · Retrieval engine | PRD-06–07, FR-07–08, WBS 4.2 | Corpus revision, tenant checks and verified retrieved evidence. |
| DEL-008 · Explanation framework | PRD-07, FR-08, NFR-08, WBS 4.4 | Visibility of observations and policy decisions, trace and semantic support review. |
| DEL-009 · Human validation | PRD-08–09, FR-09–10, WBS 2.6 and 4.5 | VT-06 and auditable review, local memory and baseline history. |
| DEL-010 · Federated exchange | PRD-10–12, FR-11–14, WBS 5.1–5.4 | VT-07–09, audience enforcement, withdrawal and common-pool comparison. |
| DEL-011 · Physical prototype | PRD-13, FR-16, WBS 6.1–6.4 | Approved rig and HW-01–08 results, timing and physical provenance. |
| DEL-012 · Interactive 3D | PRD §8, SRS §9, WBS 8.4 | Demonstrate agreed interactions and accessible status, or record deferral. |
| DEL-013 · Maintenance reporting | PRD §8, SRS §9, WBS 8.4 | Approved report sample with evidence and review status, or record deferral. |
| DEL-014 · Cloud deployment | PRD §8, SRS §9, WBS 8.4 | Deployed endpoint checks and recovery record, or record deferral. |
| DEL-015 · Testing and evaluation report | PRD-14–15, FR-15, WBS 7.4–7.5 and 8.2 | Completed CDT-DOC-026 with reconciled paired results, verified targets and limitations. |
| DEL-016 · Final academic report | PRD-15, WBS 8.2 | Completed, reviewed report and approved submission format. |
| DEL-017 · Research manuscript | PRD-15, WBS 8.2 | Reviewed manuscript draft with evidence-backed results and contributor details. |
| DEL-018 · Final demonstration | PRD-15, WBS 8.1 and 8.3 | Rehearsed walkthrough, final demo evidence and handover record. |

## Release review

1. Verify all required workflows and the applicable test evidence in CDT-DOC-020.
2. Examine safety and tenant isolation evidence before demonstrating the corresponding workflows.
3. Check performance and research claims against frozen scoring rules, eligible cohorts and current build evidence. Record missed targets and their consequences.
4. Have a teammate reproduce a representative run from the archive. Verify setup, evidence access and model or hardware assumptions.
5. Record every deferred Should Have item and the impact of unresolved defects. Obtain team and guide review under the charter.

| Release item | Status | Verified evidence | Reviewer and date | Open impact |
|---|---|---|---|---|
| `DEL-001` Documentation & `DEL-015..018` Core Docs | **PASS** (Reports/Runbooks updated) | `CDT-DOC-023`, `024`, `025`, `026`, `027`, `029`, `030`, `STATUS.md`, `README.md` | Agent execution verification (`2026-12-13`) | `CDT-DOC-028` manuscript & institutional PDF export await team submission review. |
| `DEL-002..004` App, 6-Fault Simulator & Twin Engine | **PASS** | `370` Python tests (`test_twin_pipeline.py`, `test_scenario_*`, etc.) + `35` Vitest tests (`MachineRegistry`, `TwinMonitor`) | Verified (`2026-12-13`) | Live Chrome manual DevTools walkthrough awaits `chrome://inspect/#remote-debugging` host setup. |
| `DEL-005` ML Anomaly Engine (`NFR-06`) | **PASS** | `tests/test_baseline_*`, `test_live_temperature_scoring.py`, held-out `F1 = 0.9744` (`evaluation/results/held_out_results.json`) | Verified (`2026-12-13`) | Threshold & scale floor fixed in `pilot_protocol_v1.json`. |
| `DEL-006..009` System C, Retrieval, Explanation & Review (`NFR-08`) | **PASS** (Substitute model) | `test_investigation_worker.py`, `test_local_knowledge_retrieval.py`, `test_diagnosis_and_review.py`, `InvestigationReview.integration.test.jsx`, `NFR-08 = 100%` | Verified (`2026-12-13`) | Evaluated using `DeterministicSystemCReasoner` (`model_is_substitute=True`); live LLM provider not run. |
| `DEL-010` Federated Exchange & CVFKS (`NFR-09`) | **PASS** | `test_knowledge_exchange.py`, `test_cvfks_d2.py`, `KnowledgeSharing.integration.test.jsx`, `test_end_to_end_acceptance.py` | Verified (`2026-12-13`) | Held-out paired contrast: `D2 = 85.0%` (`0` harm) vs `C = 78.33%`, `D1 = 75.0%` (`6` harm). |
| `DEL-011` Physical Prototype (`HW-01..08`) | **BLOCKED (Hardware)** / **PASS (Software Contract)** | `hardware/motor_gateway/`, `POST /v1/telemetry`, `tests/test_physical_gateway.py` (`HW-02..07`) | Verified (`2026-12-13`) | Physical motor/sensor procurement, E-stop (`HW-01`), & energized calibration (`HW-08`) blocked pending hardware rig. |
| PostgreSQL 18.6 Persistence & Clean Setup (`NFR-04`) | **PASS** | `migrations/001`–`007`, `test_postgres_persistence.py` (4/4), `test_end_to_end_acceptance.py` (clean schema reset + restart) | Verified (`2026-12-13`) | Requires WSL2 Ubuntu / local PostgreSQL `18.6` running on `127.0.0.1:5432`. |
| `NFR-05` Telemetry Receipt-to-Twin Latency | **PASS** | Loopback HTTP benchmark `evaluation/results/nfr05_latency_results.json` (`n=60`, `p95 = 42.05 ms <= 3.0s`) | Verified (`2026-12-13`) | Measured locally over loopback WSGI HTTP. |
| `DEL-012..014` 3D Twin, Extra Reports & Cloud Hosting | **DEFERRED** | Explicitly deferred optional Should Have items beyond core local acceptance criteria | Verified (`2026-12-13`) | Deliver only if separately scoped after core release approval. |

**Revision** — Initial charter-to-release traceability checklist.  
**Approval** — Team and guide review pending.
