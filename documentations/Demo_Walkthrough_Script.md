# Five-Minute Panel Demo Walkthrough & Local Launch Runbook

This guide walks a presenter step by step through demonstrating the complete **Industrial Cognitive Digital Twin** locally (without AWS cloud dependencies).

---

## 1. Local Startup Commands (Clean Terminal Sequence)

> **Data Safety:** Live user sessions use **`digital_twin_dev`**. Automated test suites run exclusively against isolated **`digital_twin_test`** and never modify development records.

### Terminal 1 — Start PostgreSQL 18 & Local Mosquitto MQTT Broker (WSL)
```powershell
wsl -u root sh -c "service postgresql start; mosquitto -d -p 1883 || true"
```

### Terminal 2 — Start Local Qwen2.5-1.5B Model Server (`http://127.0.0.1:18441`)
```powershell
$rt = Join-Path $env:LOCALAPPDATA 'FactoryDemoAI'
Set-Location $rt
& (Join-Path $rt 'b13171\llama-server.exe') -m model.gguf --alias qwen-college --host 127.0.0.1 --port 18441 -c 3072 -np 1 -t 4
```

### Terminal 3 — Start Durable Backend (`--postgres --mqtt` on `:8000`) & Simulation Worker Bridge (`:18442`)
```powershell
$env:PYTHONPATH = "backend\src"
python -m digital_twin.run_local_server --postgres --mqtt
```
*(In a separate terminal if using the optional classroom simulation bridge: `$env:PYTHONPATH="backend\src"; python -m digital_twin.classroom_server`)*

### Terminal 4 — Start React Frontend (`http://127.0.0.1:5173`)
```powershell
Set-Location web
npm run dev
```

### Optional Hardware / ESP32 Development Fixture (MQTT Ingestion Path)
To inject synthetic 5-channel `physical`-provenance telemetry (temperature, vibration, pressure `bar`, current, RPM) into the local Mosquitto broker:
```powershell
$env:PYTHONPATH = "backend\src;."
python hardware\mqtt_publisher_fixture.py --host 127.0.0.1 --port 1883 --source-id sensor-lathe-01 --machine-id machine-lathe-01 --credential cred-lathe-01
```
To compile the ESP32 PlatformIO edge firmware:
```powershell
Set-Location hardware\esp32_firmware
python -m platformio run
```

---

## 2. Five-Minute Panel Demonstration Script

Open **`http://127.0.0.1:5173`** in a browser (defaults to **MotorCorp Operations · Admin**, left navigation rail visible).

### [0:00 – 0:45] Factory Floor, Provenance & Multi-Site Switching
- **Click:** Ensure **North Precision Machining Plant** is active on **Factory Overview**. Click **CNC Lathe #1** on the isometric floor and point out the synchronized **Equipment List** selection on the left. Click **Coolant Pump Drive #1** on **West Utilities & Compression Plant**, then click **View Machine history** (in the right-hand side card).
- **Say:** *"Every plant has its own equipment layout and sensor configuration. You can immediately see which machines are real digital twins vs illustrative floor assets, and each channel card separates Measured, Simulated, Stale, and Missing readings rather than guessing numbers."*
- **Point out:** Temperature, Vibration, RPM, Pressure (`bar`), and `Unavailable` current on the 3-channel Coolant Pump vs Stale compressor alerts.

### [0:45 – 1:30] Machine-Scoped Knowledge Library (SOP Upload & Approval)
- **Click:** Open **Knowledge Library** from the left rail. Paste or upload a pump cooling SOP (e.g., *"§6.4 Glycol Pump Cooling: When housing exceeds 78 °C, vent bypass valve and clean suction strainer"*). Select **West Utilities -> Coolant Pump Drive #1** only. Click **Extract & Preview Sections**, **Save Draft**, and then **Approve Revision**.
- **Say:** *"The knowledge base stores maintenance manuals, SOPs, incident reports, and maintenance logs. Drafts never enter AI retrieval until an authorized engineer approves them, and scoping to Coolant Pump prevents manuals from leaking onto unrelated machines in the same plant."*
- **Point out:** The document-type filter pills (`Manuals`, `SOPs`, `Incident reports`, `Maintenance logs`) and version/approval badges.

### [1:30 – 2:30] Fault Simulation & Coordinated Multi-Agent Roles
- **Click:** Open **Fault Simulation** (carries Coolant Pump Drive #1 automatically). Show that unavailable faults (e.g. *Mechanical overload* when `current` is absent) explain why right beside the dropdown. Select **Overheating** and click **Run fault scenario**.
- **Say:** *"Simulated streams stay isolated in a tagged simulation run scope so they never overwrite live factory state. Notice all five diagnostic roles plus the handoff trace run step by step: Monitoring & Anomaly Detection use deterministic statistics, RAG retrieves only approved scoped manuals, and our local Qwen model synthesizes diagnosis and action without ever seeing the scenario answer."*
- **Click:** Step through **1. Monitoring** -> **2. Anomaly detection** -> **3. Retrieval** (click **Inspect source** to verify the exact SOP revision & `§6.4` locator, plus *why* it matched) -> **4. Diagnosis** -> **5. Recommendation** -> **6. Workflow trace** (and toggle **Technical details** to show underlying `job_id`, `run_id`, and `stop_reason`).

### [2:30 – 3:30] Investigation Review, Grounded Assistant & Maintenance Report
- **Click:** Click **Open this investigation** (jumps straight to the exact `job_id` in **Case Files / Investigations**). Confirm **Observations**, **AI Interpretation**, and **Engineer Decision** sit in distinct labeled sections.
- **Click:** Click **Ask about this machine** in the investigation or navigate to **Assistant**. Click *"Why was this pump flagged?"* (and *"What happened after the last intervention?"* to show honest *"Insufficient records"* behavior before logging a repair).
- **Click:** Return to **Investigations**, record an Engineer Decision (**Confirmed**) and Intervention Outcome (*"Cleaned glycol suction strainer; temp returned to 63.5 °C"*), then click **Maintenance Report** to open **Reports** and download the Markdown or printable HTML report.
- **Say:** *"Nothing executes autonomously—an engineer verifies the citations, logs the physical outcome, and exports an auditable maintenance report directly from PostgreSQL."*

### [3:30 – 4:30] Cross-Factory Knowledge Exchange & CVFKS Compatibility Gate
- **Click:** Click **Prepare sharing preview** from the reviewed investigation. Point out that tenant secrets and personal identifiers are redacted automatically in the preview digest. Select audience **All participating plants** and click **Approve & Publish Case**.
- **Click:** Expand **Why External Cases Are Helped or Withheld (CVFKS)** (or switch organization via Demo Settings -> **ForeignCorp** -> **Shared Cases**).
- **Say:** *"Before a shared case helps another plant, CVFKS checks machine category, operating regime, and sensor capabilities. Here it explains in plain language why a compatible thermal case helps a pump, while a bearing wear precedent is withheld because the receiving machine lacks high-frequency spectral measurements."*

### [4:30 – 5:00] Durability, Outage Honesty & Research Boundaries
- **Demo Action:** Refresh the browser or restart Terminal 3 (`run_local_server --postgres --mqtt`) and reopen **Investigations** and **Reports** to verify identical `job_id`, `v1.0` SOP citations (even if a `v2.0` draft/revision is created later), reviews, and published case versions remain intact.
- **Say:** *"Physical motor rig sensor trials and IRB human participant usability timing trials remain explicitly separate pending hardware and participant sessions; every software claim, MQTT broker trace, ESP32 firmware binary, and live local Qwen held-out benchmark reported in our documentation comes from reproducible automated runs."*
