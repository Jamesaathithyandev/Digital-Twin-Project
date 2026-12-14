
# Digital Twin Final Year Project

An explainable cognitive digital twin for industrial motor maintenance. The project investigates whether Context-Aware Validated Federated Knowledge Sharing (CVFKS) can improve diagnosis while avoiding misleading maintenance precedents.

## Start here

Finish the Digital Twin Final Year Project end to end in this repository. Implement the remaining work, run it, verify it, and prepare the handover. Treat this as an execution assignment.

I authorize you to proceed through the remaining checkpoints without asking for routine approval between them. This overrides the per-checkpoint approval pause in AGENTS.md for this assignment only. Keep every other repository instruction. Work on one checkpoint at a time, fix required failures before advancing, and record the result of each checkpoint. Preserve my existing changes and do not reset or overwrite unrelated work.

START HERE

1. Read AGENTS.md, documentations/STATUS.md, README.md, and Documents 030–032. Use the document index to open only the sections relevant to your current checkpoint. Verify the actual checkout before trusting a status entry.
2. Start with Checkpoint 06A. The last review reproduced an identical retry failure when a job was created before its receipt cutoff and another eligible reading arrived before that cutoff. After session and machine authorization, check the tenant-scoped idempotency record before rebuilding the evidence. If the request matches the original accepted inputs, return the original job, creation timestamp, and frozen snapshot. Reject changed inputs under the same key and retain full evidence and version validation for new jobs. Add a regression for the reproduced timing case.
3. Run the focused tests, full backend suite, and full frontend suite. Start the documented seeded loopback backend for the frontend integration tests and stop the test instance you started afterward. The last independently verified counts were 14 focused, 342 backend, and 28 frontend tests. Use them as a starting point and report current results.

BUILD THE REMAINING PROJECT

• Stage 06 — Investigations, jobs, and local knowledge. Complete job claiming, attempt tracking, failure and timeout handling, retry safety, and storage of one usable result per logical job. Prove a diagnostic timeout leaves telemetry and the twin usable. Add tenant-scoped document passages and versioned local case retrieval. Run integration tests with deterministic model outputs and verify that unauthorized and retired material stays out of retrieval.

• PostgreSQL — Close the open persistence gap recorded in STATUS.md. Add repeatable migrations, configuration, and repository implementations for the data required by the release. Keep in-memory adapters clearly test-only. Verify clean database setup, restart retention, tenant isolation, concurrent job claiming and idempotency, and atomic writes for operations that update multiple records. Use a dedicated local test database.

• Stage 07 — Diagnosis, explanations, and engineer review. Complete the System C workflow with structured findings, citation validation, uncertainty, and reviewable recommendations. Implement the required engineer review UI and verify confirm, correct, and unresolved outcomes. Preserve the original finding and review history. Make validated local experience retrievable for a later incident according to the project’s approval rules.

• Stage 08 — Controlled knowledge exchange and D1. Implement minimized sharing previews, authorized human approval, audience restrictions, immutable case versions, withdrawal, and ordinary shared-case ranking for D1. Verify cross-tenant denial, duplicate approval, withdrawal with a warm cache, and permitted historical references.

• Stage 09 — CVFKS and D2. Use the exact same authorized starting candidate pool for D1 and D2. Persist the pool and case versions for paired evaluation. Apply the documented mandatory compatibility checks, versioned scoring, reasons for withholding, and local fallback. Demonstrate both a compatible precedent and a misleading near-match that depends on an unavailable critical feature. Keep the policy decision in application code.

• Stage 10 — Physical source integration. Complete the adapter and test the telemetry contract with clearly labelled fixtures. Follow Document 014 for the physical pilot. Proceed with actual procurement or equipment operation only when the required approval, equipment, and safe operating conditions are in place. If physical validation is blocked, document the exact blocker and continue the independent simulator, evaluation, and release work. Keep physical, simulated, and replay provenance distinct.

• Stage 11 — Research evaluation. Pilot and freeze the protocol before running held-out episodes. Run the specified A/B/C/D1/D2 comparisons as applicable, with episode and replay-family splits, matched paired inputs, pinned settings, and evaluator-only labels. Save reproducible commands and raw results. Report accuracy, useful and harmful reversals, coverage, exclusions, and limitations using actual runs. Distinguish deterministic model fixtures from any real-provider evaluation. Describe novelty within the evidence and avoid first-ever claims.

• Stage 12 — Release and handover. Rehearse the core local demo from a clean setup with an agreed replay. Verify the required user workflows in the browser. Complete the setup runbook, operator guide, demo script, test and evaluation report, academic report, and requirements traceability checklist using verified evidence. Keep optional cloud, 3D, or extra reporting features behind the core acceptance criteria and deliver them only if already approved.

WORKING RULES

• Keep one modular monolith with feature-owned directories and published in-process interfaces. Reuse working modules. Use targeted file searches and small reads. Keep logs concise and reserve paid model calls for approved evaluation that needs them.
• Use Document 006 and Documents 020 and 030 as the acceptance checklist. Revisit earlier stages wherever the checklist exposes a required gap. Passing unit tests alone does not establish that a workflow works end to end.
• Preserve tenant, session, and source boundaries throughout. Keep secrets out of source and logs. Keep the product advisory and preserve human approval for case publication. Keep held-out labels out of diagnostic and retrieval inputs.
• After each checkpoint, record the requirements covered, actual commands and results, relevant evidence, and the next task in STATUS.md. Run the smallest useful checks first, then broader suites when shared contracts change and at stage boundaries. Keep changes reviewable.
• For a material blocker that requires my input, report the exact decision, resource, or approval needed and continue independent work. Leave unverified results marked pending. Do not fabricate model runs, hardware measurements, citations, or evaluation results.

DONE MEANS

Every required item in the release checklist has evidence or a named blocker. From a clean local setup, demonstrate the agreed replay through telemetry, anomaly detection, investigation, cited finding, engineer review, controlled knowledge exchange, and the D1/D2 comparison. Verify persistent data after restart and deliver the exact startup, test, evaluation, and demo commands.

Finish with a stage-by-stage handover showing what was verified, where the evidence lives, what remains blocked, and which optional items were deferred. Report the local software release and physical pilot separately.

Begin with the 06A retry regression now and continue through the remaining checkpoints.

- [Modular monolith layout and module-by-module build guide](documentations/CDT-DOC-032_Modular_Monolith_Build_Guide_v1.0.md)
- [Current status and first implementation task](documentations/STATUS.md)
- [Project document index and reading guide](documentations/CDT-DOC-031_Project_Document_Index_v1.0.md)
- [Rules for Antigravity and other coding agents](AGENTS.md)

Open this folder as the Antigravity workspace. For each task, specify the desired behavior, link the relevant specification section and name the check that will prove it works. Use targeted reads of the current implementation and tests.

## Repository map

| Path | Contents |
| --- | --- |
| AGENTS.md | Persistent project instructions. |
| documentations/ | Charter, specifications, delivery plans, review material and report drafts. |
| documentations/STATUS.md | Verified implementation state, open decisions and next task. |
| .gitignore | Local configuration, generated output and private data exclusions. |

## Implementation and setup

### Verified backend startup (Checkpoint 01B)

The backend package uses Python's standard library for its initial entry point and startup verification (Python 3.11+).

- **Backend entry point execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m digital_twin.app.main
  ```

  Or directly:

  ```powershell
  python backend/src/digital_twin/app/main.py
  ```

- **Startup smoke test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_startup.py -v
  ```

### Verified simulated RPM slice (Checkpoint 01C)

- **Focused 01C RPM slice test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_rpm_slice.py -v
  ```

- **Combined test suite execution (Startup + RPM slice):**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest discover -s tests -p "test_*.py" -v
  ```

### Verified duplicate delivery handling (Checkpoint 01D)

- **Focused 01D deduplication test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_deduplication.py -v
  ```

- **Full test suite execution (Startup + RPM slice + Deduplication):**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest discover -s tests -p "test_*.py" -v
  ```

### Verified late delivery & Stage 01 close (Checkpoint 01E)

- **Focused 01E late delivery test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_late_delivery.py -v
  ```

- **Full Stage 01 test suite execution (All 10 tests):**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest discover -s tests -p "test_*.py" -v
  ```

### Verified tenant membership, role permissions & access boundaries (Checkpoints 02A–02K)

- **Focused identity & authorization test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_identity.py -v
  ```

### Verified telemetry timestamp, channel values, profiles, freshness, windows, and HTTP twin read adapter (Checkpoints 03A–03I)

- **Focused 03A–03H telemetry validation test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_telemetry_validation.py -v
  ```

- **Focused 03I HTTP twin read adapter test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_twin_http_adapter.py -v
  ```

- **Focused 03K HTTP machines read adapter test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_machines_http_adapter.py -v
  ```

- **Focused 04A replay isolation and run-scope test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_replay_isolation.py -v
  ```

- **Focused 04B healthy generator test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_healthy_generator.py -v
  ```

- **Focused 04C overheating scenario test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_overheating_scenario.py -v
  ```

- **Focused 04D mechanical overload scenario test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_overload_scenario.py -v
  ```

- **Focused 04E rotor imbalance scenario test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_imbalance_scenario.py -v
  ```

- **Focused 04F bearing degradation scenario test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_bearing_scenario.py -v
  ```

- **Focused 04G sensor malfunction scenario test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_malfunction_scenario.py -v
  ```

- **Focused 04H motor stall scenario test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_stall_scenario.py -v
  ```

- **Focused 05A temperature threshold rule test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_temperature_threshold_rule.py -v
  ```

- **Focused 05B temperature window feature extraction test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_temperature_features.py -v
  ```

- **Focused 05C healthy baseline candidate fitting test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_baseline_candidate.py -v
  ```

- **Focused 05D internal temperature scorer test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_temperature_scorer.py -v
  ```

- **Focused 05E temperature score classification policy test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_temperature_policy.py -v
  ```

- **Focused 05F consecutive-window incident tracker test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_temperature_incidents.py -v
  ```

- **Focused 05G paired healthy and overheating replay pipeline test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_paired_replay_pipeline.py -v
  ```

- **Focused 05H distinct training episodes baseline fitting test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_training_baseline_fitting.py -v
  ```

- **Focused 05I candidate threshold tuning and evaluation test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_threshold_tuning_evaluation.py -v
  ```

- **Focused 05J baseline candidate review and activation test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_baseline_review_activation.py -v
  ```

- **Focused 05K on-demand live temperature scoring test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_live_temperature_scoring.py -v
  ```

- **Focused 06A investigation job creation test execution:**

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -m unittest tests/test_investigation_jobs.py -v
  ```

- **Full backend, PostgreSQL 18 persistence, WSL Mosquitto MQTT broker, hardware contract, evaluation & clean-setup E2E acceptance suite:**

  ```powershell
  $env:PYTHONPATH = "backend/src;."
  python -m unittest discover -s tests -p "test_*.py"
  python -m unittest discover -s tests/acceptance -p "test_*.py"
  ```

- **Frontend unit and isolated loopback integration test suite (All `51` tests across `15` files) + production bundle:**

  ```powershell
  # Terminal 1: start isolated in-memory seeded loopback backend on port 18090 without modifying digital_twin_dev
  $env:PYTHONPATH = "backend/src"; $env:DIGITAL_TWIN_PORT = "18090"
  python -m digital_twin.run_local_server

  # Terminal 2: run Vitest against isolated loopback + production Vite build
  $env:CDT_TEST_API_URL = "http://127.0.0.1:18090"
  cd web; npx vitest run --no-coverage; npm run build
  ```

- **Durable Multi-Factory Interactive Stack & One-Command College Demo (`http://127.0.0.1:5173`):**

  ```powershell
  # Starts WSL PostgreSQL (if stopped), WSL Mosquitto MQTT (:1883), local Qwen (:18441),
  # durable --postgres --mqtt backend (:8000), simulation bridge (:18442), and Vite frontend (:5173):
  .\Start-CollegeDemo.ps1

  # Stop all running demo services cleanly (while preserving PostgreSQL data):
  .\Start-CollegeDemo.ps1 -Stop
  ```

  - **Demo Factories & Navigation (`Factory Overview`, `Knowledge Library`, `Fault Simulation`, `Investigations`, `Assistant`, `Reports`, `Shared Cases`):**
    - **North Precision Machining Plant (`factory-machining-north`)**: Connected spindle twins `CNC Lathe #1 (Spindle Twin)` (`machine-lathe-01` — telemetry, history charts, approved baseline `BASE-LATHE-01`, lathe-scoped manual `CNC Lathe Main Motor Maintenance Manual v1.0`, and seeded overheating/vibration investigations) & `Standby Spindle Motor #2` (`machine-new-standby`); illustrative floor models `Gantry Loading Robot R-1`, `CNC Cell #2 (Floor Layout)`, `Main Pallet Conveyor C-1`.
    - **West Utilities & Compression Plant (`factory-utilities-west`)**: Connected twins `Coolant Pump Drive #1` (`machine-pump-drive-01` — `rpm`/`temperature`/`vibration` with missing `current`) & `Plant Air Compressor #2` (`machine-compressor-02` — stale reading freshness demo); illustrative models `Standby Booster Motor M-01`, `Coolant Return Header Line`.
    - **Foreign Press Plant (`factory-foreign-press`, `org_foreign_corp`)**: Isolated tenant owning `Press Motor #2` (`machine-foreign-02`) plus two seeded partner shared cases (`Plant Partner B` compatible overheating & `Heavy Stamping Partner` spectral-dependent bearing wear).

- **Reproducible Live `Qwen2.5-1.5B` Benchmark & Paper Asset Regeneration (separated from `archive_pilot_v1/`):**

  ```powershell
  $env:PYTHONPATH = "backend/src;."
  python -m evaluation.runners.qwen_eval --split all
  python -m evaluation.runners.generate_paper_assets
  ```

  Outputs live-model tables and figures into `evaluation/results/qwen_live_v1/` and `evaluation/results/paper_assets/`. Archived deterministic substitute evaluation remains isolated under `evaluation/results/archive_pilot_v1/` (`python -m evaluation.runners.run_all`). Human UI participant trials (`documentations/UI_Evaluation_Study_Protocol.md`) and physical ESP32 sensor rig mounting (`PENDING_HARDWARE_RIG`) remain separate deliverables.

- **ESP32 Edge Firmware Build & Local MQTT Publisher Fixture:**

  ```powershell
  cd hardware/esp32_firmware; python -m platformio run
  # Separate synthetic 5-channel fixture publisher against WSL Mosquitto (:1883):
  $env:PYTHONPATH = "backend/src;."
  python hardware/mqtt_publisher_fixture.py --host 127.0.0.1 --port 1883 --source-id sensor-lathe-01 --machine-id machine-lathe-01 --credential cred-lathe-01
  ```

- **PostgreSQL 18 initialization & migrations (`001`–`011`):**

  Copy `.env.example` to `.env` with `DIGITAL_TWIN_DATABASE_URL` (`digital_twin_dev`) and `DIGITAL_TWIN_TEST_DATABASE_URL` (`digital_twin_test`). Migrations apply automatically on `run_local_server --postgres` startup, or manually:

  ```powershell
  $env:PYTHONPATH = "backend/src"
  python -c "from digital_twin.app.config import load_database_config; from digital_twin.app.db import PostgresDatabase; from digital_twin.app.migrations import apply_migrations; db = PostgresDatabase(load_database_config().database_url); print(apply_migrations(db)); db.close()"
  ```

### College demo walkthrough & Key Documentation

- **5-Minute Presenter Script:** [Demo_Walkthrough_Script.md](documentations/Demo_Walkthrough_Script.md)
- **Architecture Diagram Feature-to-Evidence Checklist:** [Architecture_Checklist.md](documentations/Architecture_Checklist.md)
- **Paper Claims Table:** [Paper_Claims_Table.md](documentations/Paper_Claims_Table.md)
- **UI Decision-Support Study Protocol (Human Trials Pending):** [UI_Evaluation_Study_Protocol.md](documentations/UI_Evaluation_Study_Protocol.md)
- **Project Status & Traceability:** [STATUS.md](documentations/STATUS.md) · [CDT-DOC-030](documentations/CDT-DOC-030_Requirements_Traceability_and_Release_Checklist_v1.0.md)

