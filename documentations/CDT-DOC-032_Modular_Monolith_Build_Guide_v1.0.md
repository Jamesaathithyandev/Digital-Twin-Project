# Modular Monolith Build Guide

**CDT-DOC-032 · v1.0 · 24 November 2026**  
**Project** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Modular monolith and feature-directory layout selected for implementation guidance. Detailed tooling choices are proposed until verified.

This is the working guide for Antigravity. Use §7 for the checkpoint sequence and first task and §6 to identify the next approved module. Read the specific specification sections cited for that module. Check [current status](STATUS.md) before continuing from an earlier session.

## 1. Architecture rule

Build one modular monolith in this Git repository. The backend has one application codebase, one database and shared configuration and migrations. Feature modules communicate through in-process interfaces. The web UI is part of the same product and release. It may use a separate development server. Slow diagnostic work may run in a second process from the same backend package and use its persisted jobs and feature code. The worker remains part of the monolith. Add that process when the investigation workflow requires it.

Use the proposed React UI, Python backend and PostgreSQL starting stack from [System Architecture](CDT-DOC-007_System_Architecture_v1.0.md). Confirm the first framework, dependency versions and database setup from the environment and project guidance before using them. Prefer native database transactions and a job table for the first release. Introduce infrastructure when a measured product requirement justifies it and the team approves the change. Use the same application with different research settings for A, B, C, D1 and D2.

## 2. Target directory structure

This is the target layout as modules become real. Create a feature directory when the assigned task first needs it. Each backend or web feature owns the code, tests and fixtures specific to that feature.

~~~text
Digital Twin Final Year Project/
  AGENTS.md
  README.md
  .gitignore
  documentations/
    STATUS.md
    CDT-DOC-031_Project_Document_Index_v1.0.md
    CDT-DOC-032_Modular_Monolith_Build_Guide_v1.0.md
    ...
  backend/
    src/
      digital_twin/
        app/                          # wiring, configuration, API and worker entry points
        features/
          identity/                   # users, tenant memberships and capabilities
          assets/                     # machines, registered sources and channel profiles
          telemetry/                  # input validation, observations and data quality
          twins/                      # current state, freshness and evidence windows
          simulation/                 # seeded scenarios, clock and replay adapters
          anomaly_detection/          # features, rules, scoring and reviewed baselines
          investigations/             # durable jobs, findings and evidence ledger
          knowledge/                  # local documents, validated case index and retrieval
          diagnosis/                  # model-assisted hypotheses and recommendations
          explanations/               # claim references, decision traces and rendering data
          case_review/                # human validation and private case lifecycle
          knowledge_exchange/         # approved shared versions, audience and withdrawal
          cvfks/                      # recipient checks, score, ranking and decision reasons
          reporting/                  # optional reports and permitted history export
  web/
    src/
      app/                            # bootstrap, router and shared page shell
      features/
        sign_in/
        machine_registry/
        twin_monitor/
        investigation_review/
        knowledge_sharing/
        evaluation_results/           # create only if a UI is needed
        maintenance_reporting/        # Should Have
        twin_visualization/           # Should Have
      shared/                         # proven reusable UI and transport primitives
  migrations/                         # one ordered migration history, with feature ownership
  tests/
    integration/                      # flows that cross feature boundaries
    acceptance/                       # product and charter release checks
  evaluation/
    protocols/                        # schemas, settings and permitted manifests
    runners/                          # replay, variant execution and scoring entry points
    labels/                           # evaluator-only local data, Git ignored
  hardware/
    motor_gateway/                    # future source firmware/adapter and verified setup records
~~~

Put an application tool in the feature that owns its behavior. Put evaluator-only scheduling, run manifests and scoring under evaluation. Put device-specific acquisition under hardware. A connector or command-line process lives in the same repository and consumes the common contract. Tenant-owned raw payloads and held-out labels have restricted storage. A Git ignore rule helps keep them out of the repository. Runtime permissions and test boundaries enforce access.

### 2.1 What belongs inside a feature

| Backend example | Put here |
|---|---|
| api.py | Transport-facing requests, response mapping and access to the feature's use cases. Use it only for features that expose a route. |
| service.py | The feature's public operations, orchestration and boundary validation. Other features call this surface or a deliberately exposed contract. |
| domain.py | Local entities, decisions and invariants when the feature has enough behavior to warrant it. |
| repository.py | Owned queries and persistence. Repository functions are implementation details. |
| schemas.py | Request, result or inter-feature schemas the feature owns. |
| tests/ | Tests and small fixtures belonging to this feature. Cross-feature checks go in root tests. |

For web features, co-locate pages, components, API calls, state and tests. Add subdirectories when a feature has enough files to benefit from them. Use the shared directory for genuinely reused UI primitives. Keep feature-specific query logic, labels and state in the owning feature. A folder name conveys ownership. It does not require a fixed set of files. For example, a small scorer may begin as a service and tests.

## 3. Feature boundaries and invariants

| Feature | Owns | Boundary other modules use |
|---|---|---|
| Identity and assets | Tenant membership, capabilities, machines, source authorization and channel semantics. | Pass the effective tenant and a verified asset or source context. |
| Telemetry | Event identity, validation, history and receipt time. | Return a valid observation or a quality outcome. Simulator and hardware write through this contract. |
| Twins | Current valid state, stale and missing channels, run isolation and versioned evidence windows. | Provide a machine view or immutable evidence package. Integrate telemetry and projection with a documented atomic or recoverable update. |
| Simulation | Configured inputs and deterministic replay. | Emit the same observation contract as the motor gateway. Keep reference answers in the evaluator's scope. |
| Anomaly detection | Rule and learned scores, feature coverage, baseline and alert decision. | Return a versioned anomaly result and its evidence. An alert opens or updates an investigation. |
| Investigations and diagnosis | Job identity and outcome, evidence ledger, hypotheses, recommendations and unresolved results. | Use a pinned evidence window and permitted retrieval contracts. Commit reviewable results and bounded retry status. |
| Knowledge and explanations | Authorized local excerpts, case lookup, evidence references and faithful presentation. | Return scoped excerpts and references. Resolve citations against current permissions. |
| Case review and exchange | Human review, private case evidence and versioned public representation for explicitly authorized audiences. | Return approved versions through the exchange interface. Apply withdrawal and audience rules on retrieval and evidence resolution. |
| CVFKS | Recipient compatibility and ordering of approved external cases. | Consume the common D1/D2 candidate pool, return admitted cases and a reason for each outcome. Deterministic checks precede score and model use. |

Route requests through the owning feature. Inject cross-feature collaborators at the application entry point or use their explicitly exposed service operations. Keep business rules out of route handlers and shared utilities. Treat one feature's persistence as private. Let its service perform changes and expose the reads it supports. If a workflow needs several features, coordinate it at the relevant application boundary. Keep dependency directions visible and avoid circular imports.

Apply tenant and source scope at the application and data access layers. Persist the data, decision and time needed to verify behavior after a retry or restart. Keep evaluation configuration and diagnostic inputs pinned. Record whether a value comes from a simulator, physical motor or replay. Human reviewers approve maintenance findings and publication. The prototype supplies advice and telemetry.

## 4. Rules for each Antigravity task

1. Read the current task, STATUS and the relevant guide section. Open the cited requirements and the implementation and tests closest to the change. Use targeted searches to confirm call paths. Expand reads when a dependency or failing check requires it.
2. State the selected module, the intended behavior and the acceptance checks in a short plan. Verify tool versions and commands before claiming support. Mark assumptions and unresolved choices.
3. Implement the smallest executable slice that proves the behavior. Create the feature directories needed for that slice. Use a versioned schema or migration when persisted data changes. Use deterministic fixtures for work that does not need an external model or service.
4. Run the feature tests and then a relevant integration smoke test if a shared interface changed. Record exact commands and actual results, including skipped or blocked steps. Verify the evidence before saying the module is done.
5. Update STATUS with verified progress, open work and the next suggested task. Stop at the assigned task boundary. Let the user review or steer before taking the next module.

Avoid filling context with complete logs, whole repository inventories or all 32 documents for routine tasks. Use small source excerpts and error output. Prefer one scoped agent session per task. Reserve provider calls for measured diagnosis trials that need them. Keep the evaluator's result records separate from model inputs for the whole project.

## 5. What counts as a module handoff

A handoff records the stage and requirements, affected files, actual tests, relevant output and assumptions that affect the next stage. Any unverified result stays marked pending. Include the next localized task with the relevant document or section. A passed unit test confirms that unit's behavior. An integration claim needs the corresponding integration evidence.

If a shared contract would change, identify its current callers and the migration impact. If a source or specification contradicts the intended behavior, report the exact conflict. Request user direction for material scope changes or when the available evidence cannot establish an essential decision. Routine reversible implementation choices can proceed with a stated assumption.

## 6. Build sequence by module

| Stage | Build in this order | Verify before moving on | Read only when working on the stage |
|---|---|---|---|
| 01 · Backend bootstrap and first RPM slice | Verify local Python, Git and the available database path. Add the backend entry point and minimal configuration. Create the smallest assets, telemetry and twins modules needed to accept one fixed simulated RPM event for a seeded test machine. | A repeatable local check reads the twin for that machine, proves an identical retry has one effect and proves a late event enters history without changing the latest value. Clearly label any test-only storage. | [Architecture §§3.1, 5](CDT-DOC-007_System_Architecture_v1.0.md), [Twin Design §§2–4](CDT-DOC-008_Digital_Twin_Design_v1.0.md), [SRS FR-02–04](CDT-DOC-006_Software_Requirements_Specification_v1.0.md) |
| 02 · Identity and registered assets | Implement tenant membership, review and publishing capabilities, machine registration and source binding. Add the database-backed fixture and migration path if needed. | Two tenants cannot read or write each other's private assets. A source cannot update another registered machine. Test the permitted path as well. | [SRS FR-01–04](CDT-DOC-006_Software_Requirements_Specification_v1.0.md), [VT-01–02](CDT-DOC-020_Test_and_Acceptance_Plan_v1.0.md) |
| 03 · Complete telemetry and twin | Add channel profiles, per-channel current values, quality, freshness, immutable windows and repeatable ingest history. Build the initial web registry and twin monitor for these verified contracts. | Test missing, stale, zero, late and conflicting events. A browser or endpoint smoke test shows correct provenance. | [Twin Design §§2–5](CDT-DOC-008_Digital_Twin_Design_v1.0.md) |
| 04 · Scenario simulation and replay | Add healthy operation, six fault scenarios, seeds, noise and run scopes. Add the ingestion adapter. | Replays produce repeatable inputs and never modify a live snapshot. Reference labels stay evaluator-controlled. | [Twin Design §8](CDT-DOC-008_Digital_Twin_Design_v1.0.md), [Research Methodology §4](CDT-DOC-015_Research_Methodology_v1.0.md) |
| 05 · Anomaly detection and baselines | Start with threshold rules, then develop the healthy-only statistical baseline. Add windows, quality flags, an alert policy and recorded baseline review. | Healthy and fault examples produce inspectable alert evidence. A missing feature stays unavailable. Evaluate basic detection before any physical procurement. | [ML Design §§3–7](CDT-DOC-010_Machine_Learning_Design_v1.0.md), [IoT Hardware §6](CDT-DOC-014_IoT_Hardware_Specification_v1.0.md) |
| 06 · Investigations, jobs and local knowledge | Persist jobs, attempts and findings. Add tenant-scoped document passages and versioned local case retrieval. Run the worker with deterministic model outputs during integration. | A timeout leaves telemetry usable. An identical retry yields one logical result. Retrieval omits unauthorized and retired material. | [Multi-Agent Architecture §§3–6](CDT-DOC-009_Multi_Agent_Architecture_v1.0.md), [RAG Architecture §§2–6](CDT-DOC-011_RAG_Architecture_v1.0.md) |
| 07 · Diagnosis, explanations and engineer review | Connect structured reasoning, citations, recommendations and the review UI. Preserve the original finding and human correction. Store validated experience for a later incident. | Reproduce local System C and demonstrate supported, insufficient and invalid citations. Confirm, correct and leave unresolved as distinct review outcomes. | [Multi-Agent Architecture](CDT-DOC-009_Multi_Agent_Architecture_v1.0.md), [XAI Framework §§2–7](CDT-DOC-012_Explainable_AI_Framework_v1.0.md) |
| 08 · Controlled knowledge exchange | Add minimized preview, approved audience, immutable versions, retrieval and withdrawal. Add ordinary shared retrieval for D1. | Check unauthorized denial, duplicate approval, revoked content in a warm cache and the permitted historical reference. | [Exchange Protocol §§2–4](CDT-DOC-013_Federated_Knowledge_Sharing_Protocol_v1.0.md) |
| 09 · CVFKS and D2 | Add required checks, versioned scoring, reasons and local fallback. Keep D1 and D2 on the same authorized candidate pool. | Demonstrate a compatible precedent and a misleading near-match with an unavailable critical feature. Both runs retain the initial pool trace. | [Exchange Protocol §§4–7](CDT-DOC-013_Federated_Knowledge_Sharing_Protocol_v1.0.md), [Evaluation Framework §§3–4](CDT-DOC-016_Research_Evaluation_Framework_v1.0.md) |
| 10 · Physical source integration | After simulated telemetry and detection pass and procurement is approved, proceed with the guarded motor and measurement checks. Integrate its adapter using the same telemetry contract. Hardware planning can run in parallel. | Approved operating conditions, calibrated or characterized channels and observable limitations are recorded. Physical provenance remains distinct. | [IoT Hardware Specification](CDT-DOC-014_IoT_Hardware_Specification_v1.0.md) |
| 11 · Research evaluation | Pilot, freeze and run A/B/C/D1/D2 as applicable. Use predetermined eligible episodes, versions and scoring. Keep the detector and local inputs matched across paired runs. | Independently reconcile paired accuracy, useful and harmful reversals, coverage, exclusions and traceability. Report physical integration separately. | [Research Methodology](CDT-DOC-015_Research_Methodology_v1.0.md), [Evaluation Framework](CDT-DOC-016_Research_Evaluation_Framework_v1.0.md) |
| 12 · Release, enhancements and handover | Rehearse the core local demo and verify setup. Add approved optional reporting, cloud deployment or 3D features if capacity permits. Fill reports using verified results. | Repeat a clean setup and an agreed replay. Deliver release evidence and record limitations, deferred items and unresolved defects. | [Roadmap](CDT-DOC-018_Development_Roadmap_v1.0.md), [Test Plan](CDT-DOC-020_Test_and_Acceptance_Plan_v1.0.md), [Handover Plan](CDT-DOC-025_Final_Demonstration_and_Handover_Plan_v1.0.md) |

Stages describe integration order. Use the roadmap for week targets and workstream overlap. For example, simulator design and identity planning can start together. Maintain one current task per agent conversation unless the user explicitly requests a broader package.

## 7. Stage 01 review checkpoints

Work on one checkpoint per assignment. At the end, report the evidence and wait for the user to approve the next checkpoint. If a required check fails, stay on that checkpoint and fix the specific failure before requesting approval to advance.

| Checkpoint | What Antigravity does | Evidence for the user to review |
|---|---|---|
| 01A · Environment check | Confirm the workspace and verify available Git, Python and local PostgreSQL tooling. Document gaps. | Exact commands and observed versions or availability. Distinguish an installed client from a verified running database. |
| 01B · Minimal backend startup | Create only the minimum backend entry point and its startup check. Record the actual start and test commands. | A repeatable startup check. |
| 01C · First simulated RPM reading | Add the small asset, source binding, telemetry and twin behavior needed for one registered simulated RPM event. | A test demonstrates machine identity, unit, observation time and simulated provenance. |
| 01D · Duplicate delivery | Add safe repeat delivery for the identical event. | A test demonstrates one logical observation and one update effect. Rerun 01C. |
| 01E · Late delivery and Stage 01 close | Preserve late valid data in history while retaining the newer current value. Verify the storage path used for the slice. | Current state and history tests pass. Rerun the Stage 01 checks and identify any database behavior still unverified. |

### First task to paste into Antigravity

~~~text
Read AGENTS.md, documentations/STATUS.md and §7 of documentations/CDT-DOC-032_Modular_Monolith_Build_Guide_v1.0.md.

Do checkpoint 01A only. Confirm this is the Digital Twin Final Year Project workspace. Check whether Git, Python and local PostgreSQL tooling are available. Report each command you ran and the version or result. Distinguish a PostgreSQL client from a verified running database. If anything is missing, explain whether the next checkpoint is blocked.

Keep this check read-only. Do not install anything, create application files or start 01B. Stop and show me the results so I can review them.
~~~

**Revision** — Initial build guide.  
**Approval** — Modular monolith and feature folders requested. Stage completion and proposed stack details remain subject to project review.
