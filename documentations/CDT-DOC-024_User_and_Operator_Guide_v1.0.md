# User and Operator Guide

**CDT-DOC-024 · v1.0 · Updated 13 December 2026**  
**Owner** — Project team  
**Status** — Updated against implemented React UI (`web/src/app/App.jsx`) and HTTP API routes (`/v1/...`).  
**Inputs** — CDT-DOC-005, 006, 012–014 and 023

## 1. Start a session

Open the web interface (`http://127.0.0.1:5173`) against the running backend (`127.0.0.1:8000`). Use the top Session Control bar to apply a runtime session token (stored strictly in memory, sent only in `Authorization: Bearer ...`) or select one of the seeded demonstration presets:
- **MotorCorp Admin (2 machines)** (`token-admin-motorcorp`): inspect `Lathe Motor #1` (`machine-lathe-01`) and `Standby Motor #2` (`machine-new-standby`), review investigations (`engineer`), and publish/withdraw exchange cases (`publisher`).
- **MotorCorp Viewer (Read-Only)** (`token-viewer-motorcorp`): inspect twins and findings (`inspect_machine`), denied review/publish (`403`).
- **ForeignCorp Admin (1 machine)** (`token-admin-foreign`): sees only `Press Motor #2` (`machine-foreign-02`); requests against MotorCorp assets return generic masked denials and synchronously clear prior displayed state.
- **EmptyCorp Admin (0 machines)** / **Invalid Token (Access Denied)**: demonstrates empty machine list and session-denial screen wiping.

## 2. Read the machine view (`MachineRegistry` & `TwinMonitor`)

- Confirm the active organization list on the left (`MachineRegistry`) and select a machine (`machine-lathe-01`).
- In `TwinMonitor`, check each of the 4 channels (`Rotational Speed` in RPM, `Motor Temperature` in °C, `Vibration RMS` in m/s², `Motor Supply Current` in A):
  - Confirm **provenance** (`simulated`, `physical`, or replay scope isolation).
  - Check **freshness** (`Fresh` vs `Stale` once elapsed time exceeds 3x channel reporting interval) and timestamp. A valid zero (`0.0 RPM`, `0.0 A`) displays numerically, distinct from `Unavailable (Awaiting Data)`.

## 3. Review an investigation (`InvestigationReview`)

1. Select an investigation tab (`job-seed-overheat-01` or `job-seed-vib-02`) and inspect **Incident Window & Provenance** (channel, run scope, observation count, linked baseline).
2. Read **Original AI Finding (Immutable)**: leading cause, `Uncertainty` badge (`low`/`moderate`/`high`/`unresolved`), model version badge (including `Deterministic Software Substitute` when applicable), **Ranked Hypotheses**, disclosed `Missing measurements` (e.g., `bearing_spectral_feature` on aggregate RMS vibration), and **Advisory Recommendations** requiring explicit human authorization.
3. Click any **Inspect `ev-...`** chip to resolve cited telemetry (`obs:`) or manual excerpts (`doc:`) live in **Evidence Citation Inspector** (`GET /v1/evidence/{id}`).
4. Check **External Knowledge Assessment** to see `D1_ordinary_exchange` vs `D2_cvfks` (`pool_id`, `policy_version`, admitted/withheld counts, `Failed checks` such as `measurement_semantics`, and local fallback reason).
5. Submit **Record Engineer Review** (`Confirm leading diagnosis`, `Correct root cause` + required cause input, or `Mark unresolved` + required engineering rationale). Optionally log **Record Intervention & Observed Outcome**. Both append chronologically without ever mutating the original AI finding; confirmed/corrected cases promote versioned `LocalCaseRecord` entries (`1.0`, `2.0`, ...).

## 4. Share & withdraw a validated case (`KnowledgeSharing`)

An authorized publisher (`publisher` capability) opens **Controlled Knowledge Exchange**:
1. Select a validated local case (`lcase-job-...`), choose an audience scope (`All exchange participants`, `Explicit tenant allowlist`, or `Private hold`), and click **Generate Minimized Preview**.
2. Inspect the generated SHA-256 preview digest, redacted signature, and **Excluded Private Fields** list (confirming `tenant_id`, `machine_id`, incident IDs, notes, and internal evidence IDs were stripped).
3. Click **Approve & Publish Immutable Version** to mint `v1.0` (`published`).
4. Click **Withdraw Case** at any time on an active publication; status transitions to `withdrawn` and revalidation excludes it from new D1/D2 pools immediately even with warm caches populated.

## 5. Common problems

| What you see | What to check |
|---|---|
| No measurements | Machine, active source, channel registration and latest receipt status. |
| Stale or implausible channel | Last valid timestamp and quality note. Recheck the source or sensor under the approved lab procedure. |
| Pending or failed diagnosis | Inspect status and recorded evidence. Use the authorized retry path or notify the assigned operator. |
| No suitable external case | Identify whether the exchange was unavailable, no case was eligible or D2 withheld the available cases. Continue reviewing local evidence. |
| Private item unavailable | Verify active tenant and intended permissions. Ask the administrator about valid access. |
| Physical concern | Use the local approved stop procedure. Notify the rig lead and keep the motor out of operation until reviewed. |

## 6. Demonstrator handover

Before release, verify the page and action names, document the entry point and capture permitted screenshots if the team needs them. Record the supported roles, known limitations and point of contact in the final handover package.

**Revision** — Initial user and operator guide.  
**Approval** — Team review pending.
