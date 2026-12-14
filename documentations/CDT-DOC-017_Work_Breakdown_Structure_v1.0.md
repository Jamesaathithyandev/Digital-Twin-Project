# Work Breakdown Structure

**CDT-DOC-017 · Version 1.0 · 24 November 2026**  
**Project** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed delivery baseline for team and guide review

## 1. Delivery structure

The first-level packages cover project coordination, the software platform, simulated machines, diagnosis, knowledge exchange, physical integration, evaluation and handover. A package is complete when its acceptance evidence is available to its reviewer. The workstream leads coordinate delivery and integration. The charter leaves individual assignments open, so this baseline assigns work by role for the team to confirm.

| Workstream | Lead responsibilities | Primary interfaces |
|---|---|---|
| Software Engineering (SE) | Web interface, identity, tenant boundaries, asset registry, ingestion, storage, twin projection, deployment and service operations. | Provides machine, telemetry, incident and authorization interfaces to the other workstreams. |
| AI and Research Engineering (AI) | Scenario research requirements, detector, agents, retrieval, explanations, CVFKS, study design and reporting. | Defines the evidence needed from sensors and the configuration required for repeatable evaluation. |
| IoT and Quality Engineering (IQ) | Simulator, replay, rig preparation, calibration, integration verification and trial records. | Provides telemetry adapters and verifies data quality, repeatability and physical readiness. |
| Project team | Milestone reviews, budget, documentation, approvals, integration and academic presentation. | Assign a lead and reviewer for each package and obtain guide input where academic scope changes. |

At kickoff, assign the three charter team members to the workstreams and capture a primary and backup for integration-critical tasks. The guide reviews academic scope and unresolved milestone changes under the charter. A reviewer should be able to check the evidence without relying on the package author's demonstration alone.

## 2. Work packages

Week ranges indicate proposed execution windows within the charter's 12-week schedule. Dependencies identify the outputs needed for completion. Interface planning can begin before a predecessor completes.

### 1. Project coordination and scope control

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 1.1 | Establish scope, requirements, system boundaries and interface owners | Team | 1 | Charter | Reviewed scope, SRS and architecture direction, with open decisions and owners recorded. M-001. |
| 1.2 | Set up source control, versioned documents, development environment and change log | SE | 1–2 | 1.1 | Another team member can reproduce the initial environment and locate controlling documents. |
| 1.3 | Track budget, task ownership, approvals and risk | Team | 1–12 | 1.1 | Weekly status includes actual cost, forecast, next integration milestone, dependencies and recovery actions. |
| 1.4 | Plan acceptance and test evidence | IQ | 1–3 | 1.1 | Review matrix links the SRS, milestone tests and planned evidence locations. |

### 2. Core software platform

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 2.1 | Implement authentication, memberships and tenant-scoped service access | SE | 1–3 | 1.1–1.2 | Authorized users reach their data. Negative tests verify tenant isolation. |
| 2.2 | Register machines, source bindings and channel profiles | SE | 2–3 | 2.1 | Three demonstration organizations and twins are provisioned. Source credentials bind to intended assets. Together with 2.1, closes M-002. |
| 2.3 | Implement common ingestion, raw observation and quality storage | SE | 2–4 | 2.2, 3.1 | Valid observations are stored once. Invalid, duplicate and unauthorized messages have documented outcomes. |
| 2.4 | Project current twin state and show recent observations | SE | 3–4 | 2.3 | Current values, timestamps, provenance and freshness appear in the machine view. Late readings preserve history. |
| 2.5 | Implement durable investigation jobs and diagnostic persistence | SE | 4–6 | 2.3–2.4 | One logical job retains its window, status, attempts and a reviewable result. A model timeout leaves telemetry usable. |
| 2.6 | Implement case review screens and investigation history | SE | 5–8 | 2.5, 4.3 | Engineer can confirm, correct or leave unresolved, with original findings and references retained. Supports M-006. |

### 3. Simulator, replay and data quality

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 3.1 | Define telemetry contract, feature definitions and initial simulation profiles | IQ | 1–2 | 1.1 | SE and AI agree on identity, time basis, units, channels, source and quality semantics. |
| 3.2 | Implement healthy runs, six fault scenarios and configurable conditions | IQ | 2–5 | 3.1 | Reproducible overheating, overload, imbalance, bearing degradation, sensor malfunction and stall, plus healthy runs. Episode labels remain evaluator-controlled. |
| 3.3 | Integrate simulator and replay with the twin | IQ | 3–4 | 2.3–2.4, 3.1 | Demonstrate simulated transmission, ingestion, storage and synchronization for representative scenarios. M-003. Complete the full six-scenario set through 3.2. |
| 3.4 | Verify replay separation, missing data and ordering | IQ | 4–6 | 2.4, 3.2–3.3 | A seeded replay reproduces the intended timeline and stays outside live state. Zero, missing, stale and implausible values remain distinguishable. |

### 4. Local detection and maintenance diagnosis

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 4.1 | Implement alert rules, feature windows and healthy-only baseline | AI | 3–5 | 2.3, 3.1, representative 3.2 data | Basic anomaly detection against seeded runs. Record contributing observations, baseline version and trigger. M-004. |
| 4.2 | Prepare approved document corpus and local retrieval | AI | 3–6 | 1.1, 2.1 | Inspect source metadata and citations. Test retrieval relevance and private record denial. |
| 4.3 | Orchestrate hypotheses, recommendations and evidence validation | AI | 5–7 | 2.5, 4.1–4.2 | Reproduce a local diagnosis with evidence links and an insufficient-evidence result. M-005. |
| 4.4 | Expose anomaly, hypothesis and recommendation explanations | AI | 6–8 | 4.3 and SE review interface | Inspect recorded detector inputs, cited evidence, uncertainty and engineer rationale. Verify unsupported and inaccessible citations. |
| 4.5 | Demonstrate local memory and reviewed baseline updates | AI | 6–8 | 2.6, 4.1, 4.3 | A distinct incident retrieves reviewed experience. A reviewed healthy baseline revision takes effect with historical provenance intact. |

### 5. Federated case exchange and CVFKS

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 5.1 | Define shareable case schema, capabilities and publication lifecycle | AI | 4–6 | 1.1, 2.1, 3.1 | Reviewed field allowlist, provenance rules, recipient context and version transitions conform to CDT-DOC-013. |
| 5.2 | Implement validation, minimized preview and publication controls | SE | 5–8 | 2.6 review contract, 5.1 | Approved audience and version are committed together. Drafts and unauthorized or withdrawn versions are unavailable for new retrieval. |
| 5.3 | Implement common candidate retrieval and D1/D2 selection | AI | 6–8 | 4.2–4.3, 5.1–5.2 | D1 and D2 share an initial authorized pool. D2 records eligibility, rank or withholding reasons. Demonstrate local fallback. |
| 5.4 | Verify end-to-end sharing and explanation | IQ | 7–8 | 4.4, 5.2–5.3 | Demonstrate an approved compatible case and a misleading near-match, then test withdrawal with cached results and restricted citations. M-006. |

### 6. Physical motor integration

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 6.1 | Gate and cost the complete rig | IQ | 4–6 | 3.3, 4.1 | Demonstrate the charter's simulated pipeline through anomaly detection. Review sensor requirements, all rig costs, availability and expenditure before purchasing. |
| 6.2 | Obtain parts, prepare the fixture and confirm permitted trials | IQ | 6–9 | 6.1 | Record selected parts, ratings, mounting and guarding, independent stop and trial approval. Resolve shortages or escalate their effect on M-007. |
| 6.3 | Build the acquisition adapter and verify channels under approved conditions | IQ | 7–10 | 2.3, 6.2 for physical trials | Version firmware and profiles. Record measurement definitions, reference checks, timing and unavailable features. Adapter development can start with simulation. |
| 6.4 | Integrate physical data and verify synchronization | IQ | 9–10 | 2.4, 6.2–6.3 | One physical motor updates its authorized twin through the common path. Observe disconnect and reconnect, timing and profile provenance. M-007. |

### 7. Research evaluation

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 7.1 | Construct episode, knowledge and reference manifests | AI | 2–7 | 3.1, 5.1 for shared cases | Independent source and target episodes, grouped splits, balanced condition plan and restricted reference labels. |
| 7.2 | Establish pilot coverage, reviewer rubric and run cost | AI | 6–9 | 4.3, 5.3 for paired pilot | Rehearse common-pool comparison, verify label isolation and estimate usage before locking sample size and settings. |
| 7.3 | Freeze the held-out study | AI | 9–10 | 5.4, 7.1–7.2 | Approved split, detector, retrieval and transfer configuration, snapshots, retry/scoring rules and registered deviations. |
| 7.4 | Run comparisons and collect physical evidence separately | AI | 10–11 | 7.3, 6.4 for hardware data | Archive planned and completed A/B/C/D1/D2 outputs as applicable. Verify D pool parity and maintain an exclusion and retry record. |
| 7.5 | Score and interpret results | AI | 11 | 7.4 | Reconcile paired tables, applicability and coverage, failure cases, explanation support and anomaly metrics. M-008. |

### 8. Handover and priority-controlled enhancements

| ID | Work package | Lead | Weeks | Depends on | Completion evidence |
|---|---|---|---|---|---|
| 8.1 | Prepare documentation, setup and demonstration records | Team | 8–12 | 2.4, 5.4, 6.4, 7.5 for finalization | An authorized teammate reproduces a representative run and rehearses the demonstration. Include known limitations and deferred features. |
| 8.2 | Prepare evaluation report, academic report and manuscript draft | Team | 9–12 | 7.5 for findings | Review claims against the evidence and report null, adverse or inconclusive outcomes where observed. |
| 8.3 | Deliver final demonstration and archive | Team | 12 | 8.1–8.2 | Demonstrate the physical and simulated twins, reviewable diagnosis and a paired sharing example. Submit the agreed handover package. M-009. |
| 8.4 | Deliver prioritized visualization, cloud and reporting enhancements | SE | 8–12 if capacity permits | Relevant core interfaces and weekly priority review | Record delivered or deferred status for interactive 3D, cloud deployment and reports. Assess chat, analytics, dashboards and broader audit UI under the same Should Have priority. |

## 3. Integration path and milestone dependencies

The main research dependency path runs from the common telemetry contract through the twin and anomaly detector, then through local diagnosis, approved exchange, matched D variants, evaluation freeze and scoring. The hardware path branches after simulated telemetry and basic anomaly detection are accepted. It rejoins at physical evidence and final demonstration. Preparation of the research manifests, reviewer guidance and report can proceed in parallel.

| Checkpoint | Evidence owner | Evidence required |
|---|---|---|
| M-001 · Week 1 | Team | Package 1.1. Architecture direction and role ownership sufficient to start interfaces. |
| M-002 · Week 3 | SE | Packages 2.1–2.2. Authentication, organizations and registered machines. |
| M-003 · Week 4 | IQ and SE | Packages 2.3–2.4 and 3.3. Simulated measurements update twin state. |
| M-004 · Week 5 | AI | Package 4.1. Basic anomaly detection and inputs for procurement review. |
| M-005 · Week 7 | AI | Packages 4.2–4.3. Local retrieval and evidence-backed diagnostic workflow. |
| M-006 · Week 8 | AI, SE and IQ | Packages 2.6, 4.4 and 5.2–5.4. Explainable diagnosis and controlled, tested knowledge exchange. |
| M-007 · Week 10 | IQ | Package 6.4. Approved physical telemetry integration. |
| M-008 · Week 11 | AI | Packages 7.4–7.5. Reproducible evaluation and interpretation. |
| M-009 · Week 12 | Team | Packages 8.1–8.3. Final documentation and demonstration. |

## 4. Assignment and progress review

For each package record the lead, backup for critical work, reviewer, target week, status, predecessor, acceptance evidence and next action. Use the week ranges as the basis for the Development Roadmap. Confirm actual calendar dates, effort and team availability there. At weekly review, update the forecast when a dependency slips and record the package affected.

If the simulator gate slips, continue software and research preparation and hold hardware procurement. If physical integration slips, continue the simulated comparison and escalate the missed physical milestone. If model budget or service access is constrained, review the pilot-based evaluation volume and protect matched comparisons before final freeze. Apply charter priorities when deferring work. Review Could Have items first, followed by noncritical Should Have items. Core scope changes require the charter's review and approvals.

**Completion rule** — A package is complete when its reviewer can find and inspect the agreed evidence. Record an unmet requirement or deferred item with its impact and next owner rather than closing it on partial integration.

## 5. Document control

**Inputs** — CDT-DOC-001 Project Charter v1.0. CDT-DOC-003 Project Scope, CDT-DOC-004 Feasibility Study, CDT-DOC-006 Software Requirements Specification and CDT-DOC-007–016 technical and research specifications.  
**Planning decisions** — Package boundaries, workstream leads and relative week ranges are proposed. Named assignments, effort and calendar dates await team confirmation.  
**Revision** — v1.0 · 24 November 2026 · Initial work breakdown and milestone mapping.  
**Approval** — Team and guide review pending.
