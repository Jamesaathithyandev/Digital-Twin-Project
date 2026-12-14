# An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support

**CDT-DOC-027 · Final Academic Report Draft · v1.0 · 24 November 2026**  
**Department** — Information Technology, PPG Institute of Technology  
**Project team** — L. S. Ewans Angel, P. Vinothini and A. James Aathithyan  
**Guide** — Mrs. R. Deekshaya  
**Status** — Draft populated with verified software implementation and simulation evaluation evidence (`model_is_substitute=True`); institutional formatting & physical hardware trial pending.  
**Charter deliverable** — DEL-016

## Abstract

Industrial maintenance investigations often rely on evidence spread across measurements, manuals and earlier incidents. A precedent from another organization may expand the receiving engineer's evidence, especially with limited local history, but similar symptoms can conceal different causes. This project implements and evaluates an explainable cognitive digital twin platform incorporating Context-Aware Validated Federated Knowledge Sharing (CVFKS). The system integrates simulated/physical motor telemetry ingestion, robust two-window anomaly scoring (`F1 = 0.9744` on held-out thermal scenarios), System C structured diagnostic reasoning (`100.0%` verified evidence citation traceability), append-only engineer review (`confirmed`/`corrected`/`unresolved`), digest-bound minimized cross-tenant case publication, and CVFKS compatibility validation. Across `60` independent held-out simulated fault episodes (`180` primary C, D1, and D2 runs evaluated under a deterministic software model substitute from identical candidate pools), ordinary shared retrieval (`D1`) achieved `75.00%` accuracy (`45/60`) with `6` harmful reversals (`25.0%` harm rate on misleading near-matches), whereas CVFKS (`D2`) achieved **`85.00%` (`51/60`)** (`+6.67 pp` over local `C = 78.33%` with `4` useful reversals and **`0` harmful reversals**, exact McNemar `p = 0.125`, and `+10.00 pp` over `D1`). Loopback HTTP telemetry ingestion-to-twin latency measured `p95 = 42.05 ms` (`n=60`, `100% <= 3.0s`). Physical motor hardware assembly (`HW-01`) and live sensor calibration (`HW-08`) remain blocked pending equipment procurement and lab supervisor approval, while the software gateway contract (`HW-02..HW-07`) is verified.

## Chapter 1. Introduction

The project addresses the receiving engineer's decision about whether a prior maintenance experience can support a current motor diagnosis. Elevated vibration, for example, can arise from bearing degradation or rotor imbalance. A confirmed source incident can provide a useful hypothesis, but its diagnostic value depends on whether the recipient can observe the relevant feature and whether the operating conditions are comparable.

The primary objective is to build and evaluate a workflow that connects machine observation, evidence-backed investigation, engineer review and controlled exchange across independent tenant stores. The baseline covers six simulated faults, three organizational twins and one physical motor integration demonstration. Design targets and project limits come from CDT-DOC-001 and CDT-DOC-003.

## Chapter 2. Related work and contribution

Case-based reasoning provides established methods for reusing and adapting experiences. Maintenance research already uses work histories and health indicators to isolate faults, and cross-organization maintenance exchange and shared digital twins establish precedents for collaboration. The project's proposed contribution is a specific receiving-side assessment policy and a controlled comparison of gains and losses when candidate availability is held constant. Use CDT-DOC-002 for the literature matrix, verified references, closest work and limitations of novelty claims.

## Chapter 3. Requirements and architecture

The design uses a web application, application API, relational store and background worker. A registered simulated, replayed or physical source sends telemetry through a shared ingestion contract. The twin records valid observations, clock and source information, stale or missing channels, and diagnostic windows. The worker evaluates abnormalities and gathers authorized local evidence. Engineering review can confirm, correct or leave a finding unresolved. Publication creates a versioned minimized case visible to its approved audience.

Trace the implemented configuration to the SRS and architecture. Include actual component, schema and deployment diagrams from the implemented build. Describe tenant isolation, error states and recovery with evidence.

## Chapter 4. Methods

Describe the final detector, healthy baseline, model and source corpus with versioned configurations. For CVFKS, explain source validation and publication, the common candidate pool, mandatory recipient checks and applicability ranking. Include the actual policy parameters, operating assumptions and one worked case. Distinguish design examples from recorded experimental episodes.

For evaluation, describe discovery and development inputs, held-out episode and family splits, frozen settings, case review, admissible comparisons and technical failure rules. C is local diagnosis. D1 adds ordinary authorized case retrieval. D2 adds recipient applicability assessment. A and B support threshold and ML comparisons where their outputs permit. Use CDT-DOC-015–016 for the specified methodology.

## Chapter 5. Implementation and verification

Implemented as one Python 3.11.9 modular monolith (`backend/src/digital_twin/`) backed by PostgreSQL 18.6 (`migrations/001`–`007`) and a React 18.3 / Vite 6.4.6 web workspace (`web/src/features/`), plus an external IoT gateway adapter (`hardware/motor_gateway/gateway.py`) and deterministic evaluation pipeline (`evaluation/runners/`). Six charter fault scenarios (`FLT-001` overheating, `FLT-002` mechanical overload, `FLT-003` rotor imbalance, `FLT-004` bearing degradation, `FLT-005` sensor malfunction, `FLT-006` motor stall) generate replay telemetry without embedding ground-truth labels. All `370` Python tests (unit, PostgreSQL persistence, concurrent `SKIP LOCKED`, atomic rollback, physical contract, and clean-setup end-to-end acceptance) and `35` Vitest React unit/live-integration tests pass (`vite build` verified). Optional Should Have capabilities (`DEL-012` Interactive 3D viewer, `DEL-013` Maintenance PDF/CSV report export, and `DEL-014` Cloud hosted deployment) remain deferred cleanly outside the local core release acceptance baseline.

## Chapter 6. Results and discussion

Across `60` held-out fault episodes (`18` healthy + `60` fault across `30` independent replay families; `100%` common-pool `pool_hash` parity between `D1` and `D2`, `0` technical failures, evaluated via `DeterministicSystemCReasoner`, `model_is_substitute=True`), local System `C` resolved `47/60` (`78.33%`), with misses primarily caused by insufficient local evidence (`3` intentionally withheld empty primary windows) and unresolvable aggregate-vibration ambiguity on `FLT-004` bearing degradation (`0/10` locally without external spectral evidence). Ordinary sharing (`D1`) lifted compatible bearing accuracy (`4/10`) but suffered `6` harmful reversals (`4/24 -> 25.0%` harm rate on the `misleading_near_match` subgroup), dropping net accuracy to `75.00%`. Adding CVFKS (`D2`) preserved all `4` useful bearing reversals (`FLT-004`: `0 -> 4`, compatible subgroup `83.33% -> 100.0%`) while withholding misleading precedents via Check 2 (`measurement_semantics`) and Check 4 (`mandatory_operating_scope`), achieving **`85.00%` (`51/60`)** with **`0` harmful reversals vs C** (`+6.67 pp`, 95% cluster bootstrap CI `[0.0, +16.67] pp`, exact McNemar `p = 0.125`). Anomaly F1 reached `0.9744` (`NFR-06`), diagnostic citation traceability reached `100.0%` (`NFR-08`), and HTTP loopback latency `p95` was `42.05 ms` (`NFR-05`). Key limitations remain: results depend on deterministic scenario generators and deterministic reasoning logic rather than real plant machinery or live external LLM APIs, and exact McNemar precision reflects the modest count of discordant pairs (`n=4` for `C vs D2`).

## Chapter 7. Conclusion and future work

The evidence verifies every software workflow in the modular monolith—tenant-isolated telemetry, anomaly scoring, citation-validated System C reasoning, immutable review/outcome promotion, digest-bound exchange sharing with warm-cache withdrawal, and CVFKS compatibility gating with local fallback. Within this deterministic evaluation scope, CVFKS demonstrates how pre-scoring recipient checks prevent ordinary cross-tenant sharing harm on misleading near-matches while retaining beneficial precedent transfer on verified compatible assets. Immediate future work motivated directly by observed gaps includes connecting live LLM provider endpoints under the frozen `pilot_protocol_v1.json` manifest and completing physical rig procurement, lab safety inspection (`HW-01`), and calibrated hardware trials (`HW-08`).

## Submission checklist

- Confirm department format, required declarations and title page. Use verified approvals, signatures and acknowledgement language.
- Populate figures, tables and references from the verified project record. Identify representative examples and measured findings.
- Include approved appendices for test evidence, hardware specifications, data manifests and reproducibility.
- Review privacy, contributor names, guide feedback and scope claims before submission.

**Revision** — Initial academic report draft.  
**Approval** — Pending institutional formatting, execution evidence and guide review.
