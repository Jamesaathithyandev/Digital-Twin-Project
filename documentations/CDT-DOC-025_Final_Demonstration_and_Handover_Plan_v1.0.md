# Final Demonstration and Handover Plan

**CDT-DOC-025 · v1.1 · 14 December 2026**  
**Owner** — Project team  
**Status** — Updated for durable PostgreSQL College Launcher, Manuals & SOPs upload/approval/scoping, 5-role connected Qwen simulation workflows, and reproducible D1 evaluation metrics.

---

## 1. Startup, Test, and Evaluation Commands

- **Launch Durable College Stack (PostgreSQL `digital_twin_dev` + Local Qwen + Backend + UI):**
  ```powershell
  .\Start-CollegeDemo.ps1
  # Open http://127.0.0.1:5173/
  # Clean stop (PostgreSQL data preserved):
  .\Start-CollegeDemo.ps1 -Stop
  ```
- **Run Full Python Backend & PostgreSQL Suite (Disposable `_test` DB):**
  ```powershell
  $env:PYTHONPATH = "backend/src;."
  python -m unittest discover -s tests -v
  ```
- **Run Full Frontend Unit + Live-Backend Integration Suite & Production Build:**
  ```powershell
  # Terminal 1 (isolated in-memory loopback backend for integration specs):
  $env:PYTHONPATH = "backend/src"; python -m digital_twin.run_local_server
  # Terminal 2:
  cd web; npx vitest run; npm run build
  ```
- **Run Reproducible Stage 11 Pilot Benchmark (Deterministic Substitute Model):**
  ```powershell
  $env:PYTHONPATH = "backend/src;."
  python -m evaluation.runners.run_all
  ```

---

## 2. Plain-English Five-Minute Presenter Script

What to click, what to say aloud, and which evidence to show:

1. **0:00 – 0:50 · Factories & Multi-Asset Layout (`Factory` tab)**
   - **Click**: Open `http://127.0.0.1:5173/`. Click **CNC Lathe #1** on the floor (`North Precision Machining Plant`) -> check the side telemetry preview (`1750 RPM`, `65.0 °C`, `2.8 m/s²`, `9.4 A`), click **View details** / **Reading history**, then click **Back to factory**, switch to **West Utilities & Compression Plant**, and click **Coolant Pump Drive #1**.
   - **Say**: *"Our workspace isolates tenants and models two distinct plants. Notice the CNC Lathe carries a full 4-sensor twin, whereas Coolant Pump Drive #1 monitors speed, temperature, and vibration without supply current sensing."*

2. **0:50 – 1:45 · Manuals & SOPs (`Manuals` tab)**
   - **Click**: Switch to **Manuals**. Paste SOP text or upload a text-based Pump PDF, check **West Utilities** and **Coolant Pump Drive #1** (exclusively), click **Extract & preview sections** to show parsed `Page / §` citations, click **Save as draft**, then click **Approve for retrieval**. Optionally show **Demo settings -> Observer (`token-viewer-motorcorp`)** displays a read-only badge and rejects writes with `403`.
   - **Say**: *"New SOPs start as drafts so unverified text never enters AI retrieval. Once approved, this SOP is locked — editing creates a new draft revision v2.0 — and because we checked only Coolant Pump Drive #1, CNC Lathe #1 in the same factory cannot retrieve it."*

3. **1:45 – 2:55 · Fault Simulation & 5 Diagnostic Roles (`Simulation` tab)**
   - **Click**: Open **Simulation** with **Coolant Pump Drive #1** selected. Point out **Mechanical overload** and **Motor stall** are marked *Unavailable* (missing current telemetry). Run **Overheating fault** (`Run fault scenario`). Inspect all 5 tabs: **Monitoring**, **Anomaly detection** (75 °C rule + absence of personal baseline noted honestly), **Retrieval** (displays your uploaded Pump SOP!), **Diagnosis · Qwen #1**, and **Recommendation · Qwen #2**. Click **Read source** to inspect the verified citation excerpt. Also demonstrate **Bearing degradation** to show high-uncertainty disclosure without spectral features.
   - **Say**: *"Simulated readings stay inside an isolated `sim-<run_id>` scope so the factory's live twin snapshot never changes. Two separate constrained calls to local Qwen2.5-1.5B inspect signals and retrieved SOPs — never the scenario answer."*

4. **2:55 – 3:55 · Investigation Review & Outcomes (`Investigations` tab)**
   - **Click**: Click **Open this investigation (`job-...`)** directly inside Simulation to land on that exact job ID. Expand **Reading and investigation details** to show exact model version (`Qwen2.5-1.5B-Instruct · Q4_K_M`, `model_is_substitute: false`), evidence references, and cited SOP revision `v1.0`. Under **Engineer review**, save a decision (**Confirmed**, **Corrected**, or **Mark unresolved**) and record a **Maintenance outcome**.
   - **Say**: *"The AI output is strictly advisory and saved under immutable snapshot Provenance. Only an authorized engineer can confirm, correct, or leave it unresolved before it qualifies as validated plant experience."*

5. **3:55 – 5:00 · Shared Cases & Durable Restart (`Shared Cases` tab)**
   - **Click**: Click **Prepare sharing preview ->**, pick audience scope, preview redacted payload, approve publication to **Shared Cases**, and optionally demonstrate **Withdraw**. Run `.\Start-CollegeDemo.ps1 -Stop` then `.\Start-CollegeDemo.ps1`, refresh the page, and reopen that exact `job_id`, `v1.0` SOP citation, review, and shared case.
   - **Say**: *"All uploaded manuals, revisions, simulation evidence, human reviews, and shared publications persist in PostgreSQL across full restarts."*

---

## 3. Verified Handover Inventory & External Deliverables

| Item | Verified Status | Evidence & Notes |
|---|---|---|
| Core Software & Persistence | **Verified** | Migrations `001`–`009` in PostgreSQL 18.6; `386/386` Python backend/acceptance tests; `44/44` Vitest unit & integration tests; Vite production bundle (`dist/`). |
| Reproducible Pilot Evaluation | **Verified (Substitute Model)** | Variant C `47/60` (`78.3%`), D1 `43/60` (`71.7%`, fixed UUID tie ordering vs `45/60` initial archive preserved in `evaluation/results/archive_pilot_v1/`), D2 CVFKS `51/60` (`85.0%`), `NFR-05` `p50=4.217ms / p95=31.374ms`. |
| Live Local Qwen Demo & Edge Cases | **Verified via Live Stack** | Tested through `:5173 -> :8000 -> :18441` (`Qwen2.5-1.5B-Instruct`): Pump SOP PDF extraction, draft/approve/v2 revision, `403` viewer, `422` image-only PDF, unavailable scenarios on Pump, ambiguous vibration high uncertainty, offline model recovery on exact `job_id`, and service restart continuity. *(Note: Chrome DevTools MCP could not attach on host because Chrome remote debugging `DevToolsActivePort` was disabled.)* |
| Physical Motor Rig (`HW-01`, `HW-08`) | **Blocked (External Deliverable)** | Gateway software contract & `POST /v1/telemetry` tests pass (`tests/test_physical_gateway.py`); physical procurement, sensor mounting, and lab safety approval remain outside software prototype. |
| Cloud Hosting & Academic Sign-Off | **Separate Deliverables** | Deployment architecture documented in `CDT-DOC-023`; academic review and final committee sign-off pending submission. |
