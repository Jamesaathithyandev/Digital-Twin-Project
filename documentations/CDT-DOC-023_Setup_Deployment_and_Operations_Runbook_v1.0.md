# Setup, Deployment and Operations Runbook

**CDT-DOC-023 · v1.0 · 24 November 2026**  
**Owner** — Software Engineering with IoT and AI workstreams  
**Status** — Runbook for the proposed architecture. Exact repository commands and deployment values are implementation records.  
**Inputs** — CDT-DOC-006–009, 011, 013–014 and 020–021

## 1. Environment record

The system uses a web interface, API, worker and relational database. Maintain separate operating data for development, integration and frozen research evaluation. Document the build or commit, runtime versions, migration revision, data manifest, approved endpoint configuration, storage location, responsible operator and backup plan for each environment. Provision credentials through protected configuration with the minimum required scope.

| Configuration group | Record for the installed environment |
|---|---|
| Application | Python `3.11.9` stdlib HTTP/WSGI backend (`127.0.0.1:8000`) + Vite `6.4.6` / React `18.3` frontend (`127.0.0.1:5173`, production bundle `web/dist/`). Migrations `001`–`007` under `migrations/`. |
| Identity and device sources | Seeded orgs `org_motor_corp`, `org_foreign_corp`, `org_empty_corp`; demo tokens `token-admin-motorcorp` (admin+engineer+publisher), `token-viewer-motorcorp` (read-only observer), `token-admin-foreign`, `token-admin-empty`; salted PBKDF2-SHA256 passwords & SHA-256 token/source credential hashes stored in PostgreSQL; `.env` (gitignored, template `.env.example`). |
| Model and exchange | `DeterministicSystemCReasoner` (`deterministic-system-c-v1`, `prompt=system-c-prompt-v1`, `model_is_substitute=True`); CVFKS policy `cvfks-pilot-v1` (weights `0.25/0.25/0.25/0.25`, threshold `0.70`, capacity `2`); exchange warm-cache revalidated against PostgreSQL. Real LLM API keys not provisioned. |
| Evaluation | Frozen protocol `evaluation/protocols/pilot_protocol_v1.json` (`pilot-v1.0-frozen`); runner package `evaluation/runners/run_all.py`; evaluator-only ground-truth labels isolated in gitignored `evaluation/labels/`; raw verified artifacts in `evaluation/results/`. |
| Hardware | Gateway adapter `hardware/motor_gateway/gateway.py` (`gw-fw-v1.0.0`, profile `pilot_rig_profile.json` v`1.0.0`) verified against `POST /v1/telemetry` with synthetic contract fixtures. Physical motor rig assembly & lab sign-off (`HW-01`, `HW-08`) blocked pending hardware procurement. |

## 2. Clean Local Setup, Startup & Verification Commands

1. **Dependencies & Environment (Windows PowerShell + WSL2 PostgreSQL 18.6):**
   - Python deps: `pip install -r backend/requirements.txt` (`psycopg[binary]==3.3.10`)
   - Node deps: `cd web; npm ci`
   - Configure `.env` from `.env.example` setting `DIGITAL_TWIN_DATABASE_URL` (`digital_twin_dev`) and `DIGITAL_TWIN_TEST_DATABASE_URL` (`digital_twin_test`) on `127.0.0.1:5432`. Ensure PostgreSQL 18.6 service is listening (`pg_isready -h 127.0.0.1 -p 5432`).
2. **Database Migration:**
   ```powershell
   $env:PYTHONPATH = "backend/src"
   python -c "from digital_twin.app.config import load_database_config; from digital_twin.app.db import PostgresDatabase; from digital_twin.app.migrations import apply_migrations; db = PostgresDatabase(load_database_config().database_url); print(apply_migrations(db)); db.close()"
   ```
3. **Seeded Backend & Frontend Loopback Startup:**
   - In-memory seeded backend (port `8000`):
     ```powershell
     $env:PYTHONPATH = "backend/src"
     python -m digital_twin.run_local_server
     ```
   - PostgreSQL-backed persistent seeded backend (`digital_twin_dev`):
     ```powershell
     $env:PYTHONPATH = "backend/src"
     python -m digital_twin.run_local_server --postgres
     ```
   - Frontend dev UI (`http://127.0.0.1:5173`, proxying `/v1` -> `127.0.0.1:8000`):
     ```powershell
     cd web; npm run dev -- --host 127.0.0.1 --port 5173
     ```
4. **Full Verification & Reproducible Research Evaluation:**
   - Backend + PostgreSQL + Clean-Setup E2E Acceptance (`370` tests across `37` suites):
     ```powershell
     $env:PYTHONPATH = "backend/src;."
     python -m unittest discover -s tests -p "test_*.py"
     ```
   - Frontend Unit + Live Backend Integration (`35` tests across `9` files against running `run_local_server`) + Production Build:
     ```powershell
     cd web; npx vitest run; npm run build
     ```
   - Research Evaluation Cohort Run (Pilot 18+6 -> Held-Out 60+18 + Loopback NFR-05 Latency):
     ```powershell
     $env:PYTHONPATH = "backend/src;."
     python -m evaluation.runners.run_all
     ```

## 3. Routine operations and recovery

| Symptom | Check | Recovery and evidence |
|---|---|---|
| Twin stale or unavailable | Source binding, clock basis, channel quality, delivery attempts and recent receipt times. | Restore the intended source and verify that retried or late data keeps its provenance. Record dropped intervals. |
| Anomaly exists and investigation is pending | Job state, worker health, queue lag and model limits. | Restore the worker, retry the logical job under its pinned settings and verify one usable result. |
| Model unavailable | Endpoint and quota status, timeout log and failed attempt. | Keep observations inspectable and record the failed run. Resume with the configured model after recovery or use a separately labelled demonstration mode. |
| Exchange unavailable or outdated | Service availability, current version and audience, and cached candidate state. | Continue locally. Restore retrieval and verify that withdrawn versions remain excluded. |
| Suspected tenant isolation problem | Effective tenant, resource ownership and relevant access record. | Pause affected access, preserve restricted incident evidence and verify the fix before resuming. |
| Failed rollout or migration | Release and migration versions, last working configuration and backup availability. | Stop affected writes where needed. Restore the last compatible version using the verified backup or documented rollback procedure. Reapply smoke checks. |

## 4. Backup, rollback and handover

Record where backups are stored, who may access them and what periods were approved. Before a significant migration, verify a usable recovery point against a separate environment. Keep the demonstration seed and replay inputs versioned. Do not place live secrets or private data into the reproducibility archive. At handover, have a teammate perform a clean start and one representative run from the recorded versions. Record final commands, unresolved issues, recovery ownership and available audit evidence.

**Revision** — Initial setup and operations runbook.  
**Approval** — Team review pending.
