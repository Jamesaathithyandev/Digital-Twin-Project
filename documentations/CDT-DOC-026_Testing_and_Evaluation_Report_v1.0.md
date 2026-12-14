# Testing and Evaluation Report

**CDT-DOC-026 · v1.0 · 24 November 2026**  
**Owner** — Project team  
**Status** — Verified software & simulation execution record (`model_is_substitute=True`); physical motor hardware rig blocked per `CDT-DOC-014`.  
**Charter deliverable** — DEL-015  
**Inputs** — CDT-DOC-014–016, 020 and 025

## 1. Summary

Executed full end-to-end software testing (`370` Python unit, PostgreSQL 18.6 integration, hardware-contract, and clean-setup E2E acceptance tests; `35` Vitest React unit/integration tests; Vite production bundle) and reproducible research evaluation (`evaluation/runners/run_all.py`) comparing local cognitive twin **C**, ordinary shared retrieval **D1**, and context-validated federated knowledge sharing **D2** across identical authorized starting candidate pools (`100%` `pool_hash` parity across all `60` held-out pairs).

On **60 independent held-out simulated fault episodes** (`10` per charter fault `FLT-001`..`FLT-006`, `180` primary C/D1/D2 runs, `0` technical failures) evaluated under the deterministic substitute model (`DeterministicSystemCReasoner`, `model_is_substitute=True`):
- **D2** achieved **85.00% (51/60)** top-ranked accuracy vs **C = 78.33% (47/60)** (**+6.67 pp**, `4` useful reversals, `0` harmful reversals; exact two-sided McNemar `p = 0.125`, clustered bootstrap 95% CI `[0.0, +16.67] pp`), and **+10.00 pp** over **D1 = 75.00% (45/60)** (`D1 -> D2`: `10` improved, `4` worsened, `p = 0.179565`).
- In the prespecified **`misleading_near_match` subgroup (`n=24`)**, ordinary **D1** caused **6 harmful reversals (`25.0%` harm rate, `-8.33 pp`)**, whereas **D2 withheld all incompatible precedents before scoring (`0` harmful reversals, `0.0%`)**.
- **System B/ML Anomaly Detection (`NFR-06`)**: `F1 = 0.9744` (`TP=19, FP=0, FN=1`, `0` healthy false alarms across `18` healthy episodes, median delay `15.0s` vs System A `20.0s`), plus `10/10` `FLT-005` quality dropouts flagged separately.
- **Diagnostic Traceability (`NFR-08`)**: `100.0%` valid evidence ledgers and zero broken citations across all generated diagnoses.
- **Telemetry HTTP Latency (`NFR-05`)**: `p50 = 20.084 ms`, `p95 = 42.051 ms`, `100.0% <= 3.0s` over `60` live loopback HTTP `POST /v1/telemetry` -> `GET /twin` samples.

## 2. Execution record

| Item | Verified record |
|---|---|
| Build and environment | Python `3.11.9`, PostgreSQL `18.6` (`migrations/001`..`007`), React `18.3` / Vite `6.4.6` / Vitest `2.1.9` on Windows 11 + WSL2 Ubuntu (`127.0.0.1:5432`). Run date: `2026-12-13`. |
| Evaluation freeze | Frozen manifest `evaluation/protocols/pilot_protocol_v1.json` (`pilot-v1.0-frozen`); detector `alert_threshold=5.0`, `scale_floor=0.5`, two consecutive windows; CVFKS `cvfks-pilot-v1` (`0.25/0.25/0.25/0.25`, `threshold=0.70`, `capacity=2`); `DeterministicSystemCReasoner` (`model_is_substitute=True`). |
| Episode selection | Dev pilot: `18` fault (`3`/fault) + `6` healthy = `24` (`54` primary runs). Held-out: `60` fault (`10`/fault: `4` compatible, `4` misleading near-match, `2` unavailable/insufficient) + `18` healthy = `78` (`180` primary runs, `30` independent replay families). Zero label leaks (`verify_label_isolation` 0 violations). |
| Statistical & exclusion rules | Top-1 accuracy (explicit `unresolved` counted as incorrect for accuracy per `CDT-DOC-016 §4`), zero technical failures/exclusions, `pool_parity_verified = 60/60`, exact two-sided McNemar test, cluster-resampled bootstrap (`seed=20261213`, `B=2000`) by `replay_family_id`. |
| Important limitation | Uses `DeterministicSystemCReasoner` (`model_is_substitute=True`); live paid LLM evaluation and energized physical motor hardware testing were not executed. |

## 3. Verification results

| Area | Planned checks | Observed result and evidence |
|---|---|---|
| Tenant and source isolation | VT-01–02 and VT-08 | **PASS**: Cross-tenant masking, salted PBKDF2 passwords / SHA-256 credentials (`test_postgres_persistence.py`), audience enforcement, and stale warm-cache withdrawal (`test_knowledge_exchange.py`). |
| Telemetry, quality and replay | VT-02–04 and VT-11 | **PASS**: Unit/range validation, `0.0` stop zeros, stale timeout, late-arrival history preservation, replay isolation (`test_twin_pipeline.py`, `test_telemetry_validation.py`, `NFR-05 p95=42.05ms`). |
| Diagnostic claims and human review | VT-05–06 | **PASS**: Fabricated citation rejection (`withheld_invalid_citation`), confirm/correct/unresolved append-only history, `403` non-engineer block, promoted local experience (`test_diagnosis_and_review.py`, `InvestigationReview.integration.test.jsx`). |
| Case exchange and CVFKS | VT-07–09 | **PASS**: Allowlist minimization, SHA-256 digest binding (`VT-07`), warm-cache withdrawal (`VT-08`), 5 mandatory checks + fallback (`test_cvfks_d2.py`, `KnowledgeSharing.integration.test.jsx`). |
| Reproducibility and recovery | VT-10 and VT-12–13 | **PASS**: Clean PostgreSQL schema reset -> `001`..`007` -> full lifecycle -> process restart persistence (`tests/acceptance/test_end_to_end_acceptance.py`), concurrent `SKIP LOCKED` & atomic rollback (`test_postgres_persistence.py`). Live-Chrome UI walkthrough **blocked** pending `chrome://inspect/#remote-debugging`; covered via live-backend Vitest DOM integration (`35/35`). |
| Hardware acceptance | HW-01–08 | **PARTIAL (Software OK / Hardware Blocked)**: `HW-02..HW-07` verified with contract fixtures against `POST /v1/telemetry` (`tests/test_physical_gateway.py` `2/2`). `HW-01` rig assembly/E-stop & `HW-08` energized calibration **blocked** pending hardware rig & lab supervisor sign-off. |

## 4. Comparative outcomes (`evaluation/results/held_out_results.json`)

| Contrast | Eligible pairs | Both correct | Improved | Worsened | Both non-correct | Paired change | Interval / Exact p |
|---|---:|---:|---:|---:|---:|---:|---|
| C → D2 | 60 | 47 | 4 | 0 | 9 | +6.67 pp | McNemar p=0.125; 95% cluster CI `[0.0, +16.67] pp` |
| C → D1 | 60 | 41 | 4 | 6 | 9 | -3.33 pp | McNemar p=0.7539; 95% cluster CI `[-16.67, +10.0] pp` |
| D1 → D2 | 60 | 41 | 10 | 4 | 5 | +10.00 pp | McNemar p=0.1796; 95% cluster CI `[-6.67, +26.67] pp` |

Per-fault held-out accuracy (`n=10` each): `FLT-001 Overheating` (`C=9, D1=9, D2=9`), `FLT-002 Overload` (`C=10, D1=8, D2=10`), `FLT-003 Rotor Imbalance` (`C=9, D1=5, D2=9`), `FLT-004 Bearing Degradation` (`C=0, D1=4, D2=4`), `FLT-005 Sensor Malfunction` (`C=9, D1=9, D2=9`), `FLT-006 Motor Stall` (`C=10, D1=10, D2=10`). Note: 1 episode per fault in `FLT-001`, `FLT-003`, `FLT-005` intentionally injected empty primary evidence -> honest `unresolved` abstention across all variants.

| Secondary measure | Population and denominator | Observed value and evidence |
|---|---|---|
| Alert precision, recall and F1 (`NFR-06`) | Thermal fault cohort (`n=20` FLT-001+FLT-002) + `18` healthy (`held_out_results.json`) | System B ML: `TP=19, FP=0, FN=1`, `Precision=1.0`, `Recall=0.95`, **`F1=0.9744`**. `10/10` FLT-005 quality dropouts flagged separately. |
| Healthy false alerts and delay | `18` healthy held-out episodes (`0.15` monitored hours) | `0` false alerts (`0.0/hr`); median detection delay `15.0s` (ML) vs `20.0s` (System A). |
| Transfer coverage & subgroup harm | `60` held-out episodes / `24` misleading subgroup | Compatible `C->D2`: `83.33% -> 100.0%` (`+16.67 pp`, `0` harmful). Misleading `C->D1`: `25.0%` harm (`6/24`) vs **`C->D2`: `0.0%` harm (`0/24`)**. |
| Traceability (`NFR-08`) | All generated held-out diagnoses | **`100.0%`** verified evidence ledgers with zero invalid/unbacked citations. |
| Loopback HTTP latency (`NFR-05`) | `n=60` real TCP `POST /v1/telemetry` + `GET /twin` requests (`nfr05_latency_results.json`) | `median = 20.084 ms`, **`p95 = 42.051 ms`**, `100.0% <= 3.0s`. |

### Physical evidence

- Contract verification ran exclusively via synthetic gateway frames (`hardware/motor_gateway/gateway.py`) against live loopback HTTP (`POST /v1/telemetry`). Real physical rig assembly, rest/nominal calibration, and safety sign-off remain **blocked (`HW-01`, `HW-08`)** because no physical motor/sensor rig is connected to this development workstation.

## 5. Interpretation and closure

- **Helpful case**: On held-out `FLT-004 Bearing Degradation` compatible episodes (`n=4` without elevated temperature, so C locally defaulted to `rotor_imbalance`), `D2` validated target `bearing_spectral_feature` availability and admitted the compatible shared bearing precedent, producing `4/4` useful reversals over C.
- **Harmful transfer avoided by D2**: On `misleading_near_match` episodes (`n=24`), ordinary `D1` admitted unvalidated precedents (e.g., spectral bearing cases onto aggregate-vibration-only `FLT-003` rotors or nominal-regime cases onto `heavy_load` motors), causing `6` harmful reversals (`25.0%` harm). `D2` withheld every incompatible candidate before scoring via Check 2 (`measurement_semantics`) and Check 4 (`mandatory_operating_scope`), achieving `0` harmful reversals.
- **Unresolved / abstention behavior**: On intentionally injected empty-window `unavailable_insufficient` episodes (`3` total across `FLT-001`, `FLT-003`, `FLT-005`), C, D1, and D2 all properly abstained as `unresolved` without hallucinating causes.
- **Sample and substitute-model caveats**: Results reflect simulated scenario telemetry and `DeterministicSystemCReasoner` (`model_is_substitute=True`), not live LLMs or energized machinery; while directionally consistent (`+6.67 pp` C->D2, `0` harm), `exact McNemar p = 0.125` shows limited statistical power at `n=4` discordant pairs.

**Reproduction record** — `evaluation/protocols/pilot_protocol_v1.json`, command `$env:PYTHONPATH = "backend/src;."; python -m evaluation.runners.run_all`, artifacts in `evaluation/results/` (`2026-12-13`).  
**Revision** — v1.0 execution record added (`2026-12-13`).
