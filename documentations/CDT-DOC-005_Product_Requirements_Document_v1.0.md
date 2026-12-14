# Product Requirements Document

**CDT-DOC-005 · Version 1.0 · 24 November 2026**  
**Product** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Prepared for team and guide review

## 1. Product outcome

A maintenance engineer investigating an abnormal motor needs to see what changed, understand which causes the evidence supports, and decide what to inspect next. The product connects monitoring to an investigation record so that the engineer can review a hypothesis, record the observed outcome and reuse the experience later. When local history is sparse, the receiving twin can consider an approved external case and explain whether its conditions apply.

The first release is a simulation-first web proof of concept. It covers three organizations and three twins, six simulated fault categories and healthy operation. The final demonstration uses one physical motor and two simulated machines. Delivery is bounded by the charter's 12-week schedule and ₹5,000–₹10,000 budget. All physical operating conditions and interventions remain under authorized human oversight.

## 2. Users and jobs

| User | Job to complete | Evidence of a successful experience |
|---|---|---|
| Platform administrator | Set up organizations and grant administrative access. | Each organization can start work without visibility into another organization's private data. |
| Organization administrator | Manage tenant users, machines and permissions. | The administrator can identify the organization and machine associated with an account, record or telemetry stream. |
| Machine operator | Check current machine conditions and report an issue. | The operator can see whether readings are current and distinguish observed symptoms from diagnostic conclusions. |
| Maintenance manager | Review machine health and investigation progress. | The manager can tell which investigations are awaiting review, unresolved or confirmed. |
| Maintenance engineer | Diagnose the incident, inspect supporting evidence and record what happened. | The engineer can trace a recommendation to observations or approved references, revise a hypothesis and preserve the rationale. |
| Authorized case publisher | Approve a minimized case for exchange. | The publisher can review the shared fields and their audience before release, then withdraw or supersede the shared version. This responsibility may be assigned to an existing role. |
| Research evaluator | Replay incidents across configurations and compare outcomes. | Each run can be traced to its inputs, configuration, evidence snapshot and independent reference label through a documented procedure. This responsibility can be supported through test tooling. |

Detailed role permissions and approval assignments belong in the SRS and exchange protocol.

## 3. End-to-end workflow

1. A tenant administrator registers the asset and its channels. The operator opens the machine view and sees the most recent temperature, vibration, current and RPM readings where available, with timestamps and source.
2. The monitoring workflow identifies abnormal observations and makes the relevant interval available to a diagnosis. The engineer sees the suspected cause, relevant alternatives, supporting evidence, and a proposed inspection or maintenance action.
3. The engineer checks the evidence, then confirms, corrects or leaves the diagnosis unresolved. The original suggestion remains visible. The engineer adds the intervention and observed outcome when available.
4. An authorized publisher reviews a shareable summary of the validated experience and approves its release. The source tenant retains its private record.
5. Another tenant investigates a similar symptom. CVFKS checks the approved case against the recipient's equipment, measurements and operating conditions. The engineer sees accepted cases and the rationale for withholding relevant near-matches. When the external evidence is unsuitable or unavailable, the investigation proceeds locally.
6. The evaluator replays independent incidents under the charter configurations and records cases where sharing helped, harmed or left the diagnostic outcome unchanged.

## 4. Core product requirements

Core requirements describe observable product behavior. The trace column links each requirement to the expanded Project Scope.

| ID | Requirement | Acceptance evidence | Trace |
|---|---|---|---|
| PRD-01 | Authorized users can sign in, enter their organization and access its assigned machines. | Demonstrate separate organizations and machines. Attempt cross-tenant access to a private asset, telemetry record, document and case. Each request is denied without disclosing content. | SCP-01 |
| PRD-02 | Authorized users can register a motor, identify its source and see which measurement channels it provides. | A simulated and a physical stream update their corresponding registered twins through the common interface. Replay remains identifiable as replay. | SCP-01–03, SCP-07 |
| PRD-03 | The machine view shows timestamps, source, channel availability and health or anomaly status. | Verify a normal update, a delayed stream and an implausible reading. The twin surfaces stale or unavailable evidence. | SCP-02–03 |
| PRD-04 | The simulator supports healthy operation and overheating, mechanical overload, rotor imbalance, bearing degradation, sensor malfunction and motor stall. | Run and replay each case with recorded configuration. Vary load, noise or degradation where appropriate. Inspect diagnostic inputs and retrieval indexes for isolation of reference labels. | SCP-02 |
| PRD-05 | The product distinguishes threshold alerts, ML anomaly results and suspected fault causes in the workflows that expose them. | On representative replay incidents, an engineer can identify the abnormal interval and trace it into the diagnostic investigation. | SCP-03–04 |
| PRD-06 | The diagnostic workflow combines specialized reasoning and retrieval of available maintenance evidence. | A representative diagnosis contains the observed symptoms, suspected cause, plausible alternatives where relevant and proposed inspection or maintenance. Missing evidence is visible. | SCP-04 |
| PRD-07 | The engineer can inspect the evidence behind a recommendation. | Link diagnostic claims to relevant telemetry intervals, accessible knowledge excerpts or approved case versions. An engineer can determine what supports the stated inference. | SCP-04, SCP-06 |
| PRD-08 | The engineer can confirm, revise or leave a diagnosis unresolved and record an action and observed outcome. | Demonstrate all three review outcomes. Keep the original AI hypothesis and human decision identifiable in the investigation. | SCP-05 |
| PRD-09 | The product retains validated local experiences for later retrieval and supports controlled baseline review. | Retrieve a validated case for a distinct later incident. Show which baseline was active and demonstrate that unvalidated anomalous observations are excluded from reference updates. | SCP-05 |
| PRD-10 | An authorized publisher can review and release a minimized case, then withdraw or supersede it. | Compare private and shared views. Demonstrate that drafts, unapproved cases and withdrawn versions are excluded from current retrieval. Previous decisions retain their case version reference. | SCP-05–06 |
| PRD-11 | Receiving twins can retrieve only authorized approved records and assess applicability under CVFKS. | Use one shared case in a matched and a misleading near-match incident. Show D2 acceptance or withholding with machine, signal or operating-context rationale. Keep raw private telemetry and internal documents outside exchange access. | SCP-06 |
| PRD-12 | An investigation can proceed on local evidence when the exchange is unavailable or yields no applicable case. | Demonstrate both conditions and verify that the engineer can see the evidence limitation and continue the review. | SCP-04, SCP-06 |
| PRD-13 | Integrate one low-voltage physical motor through the same telemetry path used by simulation. | Demonstrate stable sensor-to-twin synchronization in approved hardware trials and document observable channels and conditions. Run all six fault categories in simulation. | SCP-07 |
| PRD-14 | The team can run and reproduce the comparative evaluation. | Preserve configurations, incident identifiers, case and evidence versions, outputs and scoring records for A, B, C, D1 and D2. | SCP-08 |
| PRD-15 | The handover includes a reproducible demonstration and technical and academic evidence. | Deliver setup and replay instructions, evaluation report, final academic report and manuscript draft. Record deferred features and known limitations. | SCP-09 |

## 5. Product surfaces and important states

| Surface | Minimum information and actions | Important states |
|---|---|---|
| Organization and machine management | Active tenant, registered machines, assigned access and data source. | No machines registered, invalid configuration, access denied. |
| Machine overview | Machine identity, latest observations, timestamps, source and anomaly status. Link to the corresponding investigation where available. | Healthy, abnormal, stale stream and missing channel. Label suspected faults separately from confirmed outcomes. |
| Investigation | Observations, evidence, suspected cause, alternatives, recommendation and engineer decision. | Diagnosis pending, evidence insufficient, awaiting review, unresolved and confirmed. |
| Case review and exchange | Provenance, applicable limits, shareable field preview, approval or withdrawal, and known version. The receiving engineer sees the basis for admitting or withholding a relevant case. | Private draft, validated local case, approved published version, superseded or withdrawn version, and no usable external evidence. |
| Evaluation evidence | Incident, system variant, configuration, candidate snapshot, decision and output. | Completed, failed or excluded run with reason recorded. A documented evaluator workflow is sufficient for the release. |

The interaction design should place the primary evidence and review action near the diagnosis. Critical status must be readable as text, including when charts or a 3D view are unavailable.

## 6. Exchange and evaluation requirements

A source case should identify machine and sensor characteristics, operating conditions, observed signature, supported cause, action, outcome, evidence references, provenance, publication status and version. Recipient-side assessment uses only information available before the target outcome is known. Missing critical measurements can make a case unsuitable even when the symptom wording matches.

| Configuration | User-visible diagnostic evidence |
|---|---|
| A | Threshold monitoring alerts. |
| B | ML anomaly detection and local retrieval in addition to threshold monitoring. |
| C | Local multi-agent explanation and diagnosis in addition to B. |
| D1 | C with authorized, source-validated external cases selected through ordinary relevance retrieval. |
| D2 | D1 with recipient compatibility checks, applicability ranking and withholding where warranted. |

D1 and D2 are variants of System D. Both use the same authorized candidate pool before compatibility assessment. Keep prompts, local history, diagnostic settings and evidence budget consistent across the paired runs where applicable. Hold out incidents by episode and replay family, including their reference labels. Support compatible transfers, misleading near-matches, sparse local history and missing metadata. Report accuracy, useful and harmful reversals against C, transfer coverage, applicability and evidence support. Record physical observations separately. Exact experiment sizing, thresholds and scoring rules belong in the Research Evaluation Framework.

## 7. Quality targets

| Concern | Charter target or release evidence |
|---|---|
| Live telemetry responsiveness | Within 3 seconds under defined normal test conditions. Define start and end measurement points in the SRS before testing. |
| Anomaly detection | F1 of at least 0.90 on held-out data as a preliminary target. |
| Root cause identification | At least 80% accuracy on labelled cases as a preliminary target. Report the size and composition of the test set. |
| Evidence traceability | Evidence traceability for all generated diagnoses. Review whether the referenced material actually supports the diagnostic claim. |
| Tenant isolation | All defined access control tests pass. Include negative tests for private, unauthorized and withdrawn records. |
| Federation effectiveness | Look for measurable improvement over local-only diagnosis, with harmful reversals and selection coverage reported. A completed comparison may find no improvement. |
| Resilience | A failed model call, stale sensor feed or unavailable exchange should surface the affected step and keep prior incident evidence accessible. |
| Physical safety | Hardware demonstration under agreed low-voltage operating conditions with engineer or team oversight. Product recommendations remain advisory. |

## 8. Delivery priorities and boundaries

**Must Have.** Deliver the core workflows in §4 with multi-tenancy, simulation and physical telemetry, anomaly detection, diagnosis and retrieval, explanation, human validation, controlled exchange and comparative evaluation.

**Should Have.** Interactive 3D with rotation, zoom, component inspection, overlays and suspected fault highlighting. Also include AI maintenance chat, automated reports, historical analytics, cloud deployment, role-based dashboards and a broader audit log as capacity permits. Minimum authorization, approval provenance and inspectable decision records belong to the core experience independent of dashboard and audit interface polish.

**Could Have.** Email alerts, custom widgets, advanced 3D animation, remaining useful life prediction, advanced retraining and further machine categories.

**Outside this release.** Autonomous actuation and robotic maintenance, safety certification, native mobile applications, commercial billing, foundation model training, full-scale industrial deployment, decentralized exchange, federated model training and unrestricted sharing of private data.

## 9. Release acceptance and open decisions

The team should be able to demonstrate a registered machine producing telemetry, an explainable diagnosis, a recorded engineer decision, authorized publication and two receiving decisions from a common external case. The physical motor should update its twin through the shared interface. Reproduce the held-out comparison from recorded inputs and configuration, including an example of incorrect or unresolved reasoning. Review charter targets and report shortfalls and deferred features in the handover.

| Decision | Resolve in |
|---|---|
| Role permissions, identity rules, state transitions, error messages and measurable timing definitions | SRS. |
| Data retention, approval authority and allowed fields for cross-organization sharing | SRS and Federated Knowledge Sharing Protocol. |
| Sensor selection, supported sampling, calibration and physical test conditions | IoT Hardware Specification after the simulation procurement gate. |
| Agent orchestration, deployment and knowledge collection | System Architecture, Multi-Agent Architecture and RAG Architecture. |
| Context scoring features, thresholds, reviewer rubric and evaluation volume | Federated Knowledge Sharing Protocol and Research Evaluation Framework. |

## 10. Document control

| Item | Record |
|---|---|
| Inputs | CDT-DOC-001 Project Charter v1.0, CDT-DOC-002 Problem Statement and Research Gap v1.0, CDT-DOC-003 Project Scope v1.0 and CDT-DOC-004 Feasibility Study v1.0. |
| Revision | v1.0 · 24 November 2026 · Initial product requirements. |
| Approval | Team and guide review pending. |
