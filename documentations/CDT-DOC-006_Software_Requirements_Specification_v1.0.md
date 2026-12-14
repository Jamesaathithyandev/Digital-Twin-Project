# Software Requirements Specification

**CDT-DOC-006 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed baseline for team and guide review

## 1. Purpose and scope

This specification translates CDT-DOC-005 into software behavior and verification criteria. The release supports three logically isolated organizations and three motor twins. The final demonstration uses one low-voltage motor and two simulated assets. The simulator covers six faults and healthy operation. Operators and engineers use the software for observation and advisory diagnosis. Authorized humans review diagnoses, interventions and publication decisions.

Mandatory behavior uses **shall**. §9 identifies charter Should Have features. Where a numeric target comes from the charter, §8 describes its measurement and reporting. Items pending a design decision have a resolution point in §11. The baseline assumes role-based authorization, versioned case publication and a shared telemetry interface as described in CDT-DOC-003–005.

## 2. Actors and authorization

Each request acts in a verified organization context. A user may enter a different organization only through a valid membership or explicitly authorized platform function. The following is the proposed minimum permission baseline.

| Action | Platform administrator | Organization administrator | Manager or operator | Maintenance engineer | Authorized publisher |
|---|---|---|---|---|---|
| Set up an organization and designate administrators | Yes | — | — | — | — |
| Manage organization members and machine registration | Platform configuration only | Own organization | — | — | — |
| Inspect machine condition | Explicit tenant access | Own organization | Assigned machines | Assigned machines | Based on underlying role |
| Inspect full investigation evidence | Explicit tenant access | According to assigned permissions | Manager oversight as assigned | Assigned investigations | As needed for assigned case review |
| Confirm or revise a diagnosis and record an intervention | — | With engineer permission | — | Yes | With engineer permission |
| Review, publish, supersede or withdraw a shared version | — | With publisher permission | — | With publisher permission | Yes, for source organization |

Publisher authority is a capability that can be assigned to an existing role. Access to exchange summaries depends on the publication audience. Evaluate a denied lookup by whether the response reveals private content or metadata. Research runs shall use authorized test environments and controlled snapshots.

## 3. Functional requirements

| ID | Requirement | Verification |
|---|---|---|
| FR-01 | The system shall authenticate users and authorize private reads and writes against the effective tenant, role and asset access. It shall enforce this at service boundaries, including evidence retrieval and exports. | Use authorized and unauthorized accounts against telemetry, machines, incidents, documents and cases. Verify permitted access and denial of unrelated tenant access. |
| FR-02 | An authorized user shall be able to register a machine with its tenant, stable asset identifier, permitted data source and available channels. Device or simulator credentials shall authorize only their assigned sources. | Register simulated and physical sources. Reject a telemetry message that supplies another tenant's asset identifier. |
| FR-03 | The common ingestion interface shall validate the source, machine association, observation timestamp, channel and unit before incorporating a reading. Unsupported or implausible readings shall be surfaced as quality issues under the configured validation profile. | Submit valid readings, malformed messages, unknown channels and values outside the configured plausibility range. Verify that invalid readings do not become valid observations or healthy baseline data. |
| FR-04 | The twin shall expose the most recent valid observation and time per channel, measurement source, and freshness or availability status. Duplicate delivery shall have no duplicate processing effect. Late observations shall preserve history without regressing the displayed most recent observation. | Send duplicate and out-of-order observations and interrupt a stream. Check history, current state and freshness. |
| FR-05 | The simulator shall support healthy operation and FLT-001–006, configurable load, noise or degradation where relevant, and replay using a saved configuration and seed. Reference labels shall remain in evaluator-controlled storage. | Replay each scenario and compare inputs. Confirm that labels do not appear in diagnostic requests, retrieval corpora or prompt content. |
| FR-06 | The system shall maintain threshold alert and ML anomaly evidence as distinct outputs where enabled, and link an anomaly to its relevant time window and investigation. It shall keep suspected causes separate from measured observations. | Replay a fault and inspect readings, alert, anomaly evidence and investigation. Verify that a detected anomaly is not recorded as a confirmed cause. |
| FR-07 | The diagnosis workflow shall use local evidence and the enabled reasoning configuration to produce a suspected cause, relevant alternatives when supported, recommended inspection or maintenance, and evidence references. It shall expose uncertainty or an unresolved result when evidence is insufficient. | Test a well-supported fault, a near-match and an ambiguous case. Inspect whether the output links each material inference to relevant evidence and identifies an unobservable feature. |
| FR-08 | Users shall be able to inspect accessible citations to the relevant telemetry window, approved document excerpt or case version. Stored diagnosis records shall preserve the evidence used at generation time. | Resolve citations with appropriate access. Attempt to open restricted evidence through a citation or export. Inspect a historical decision after a case is withdrawn. |
| FR-09 | An authorized engineer shall be able to confirm, correct or mark a diagnosis unresolved, with rationale and reviewer identity. The system shall preserve the original hypothesis and support subsequent recording of an intervention and outcome. | Exercise all three review paths, then add a later outcome. Verify author, timestamp and history. |
| FR-10 | The system shall retain validated experiences for local retrieval. Baseline updates shall use reviewed healthy evidence and preserve baseline version history. Significant updates shall require authorized review. | Retrieve a prior approved case for a distinct incident. Test a valid baseline revision and an attempted update using unvalidated anomalous observations. |
| FR-11 | The source tenant shall be able to prepare a minimized case summary and preview its fields and audience. The system shall permit publication only for an authorized publisher acting on an eligible source-validated case. Publication shall create an identifiable approved version. | Compare private and shared representations. Attempt publication with an unresolved source finding or without publisher authority. |
| FR-12 | The exchange shall enforce version status and audience at retrieval and citation access. Withdrawal or supersession shall remove a version from current diagnostic use. Prior decision records shall retain version identifiers, with evidence access subject to current authorization. | Warm the retrieval cache, withdraw or supersede a record, then retry retrieval and inspect a historical decision. Check authorized and unauthorized audiences. |
| FR-13 | In D1 and D2, the system shall draw external evidence from the same authorized, source-validated candidate pool for a given paired run. D1 shall use basic relevance. D2 shall evaluate mandatory compatibility conditions, rank applicable candidates using the configured score and withhold candidates where the evidence or threshold requires it. | Compare candidate identifiers and decisions in matched, incompatible and missing-metadata runs. Verify that a high similarity score cannot override a mandatory condition. |
| FR-14 | The system shall record the external case version, recipient context, policy version, decision and reason for each evaluated candidate. It shall continue with available local evidence when no external case is usable or the exchange is unavailable. | Verify admitted and withheld cases. Disable the exchange and check that the investigation identifies the evidence limitation and can continue. |
| FR-15 | The evaluator shall be able to run A, B, C, D1 and D2 on recorded incidents and associate outputs with configuration versions, incident keys and case snapshots. Ground truth shall be used for scoring outside the diagnostic path. | Reproduce a pilot from a saved run manifest and reconcile scores with source outputs. Group all replay windows for an incident under the same split. |
| FR-16 | The physical source shall use the common ingestion and twin interface and identify hardware provenance. The software shall support inspection of the physical trial data separately from simulation. | Stream available channels from one approved rig and confirm source, timestamps, synchronization and recorded trial conditions. |
| FR-17 | The system shall record security-sensitive and research-critical actions with actor or service identity, timestamp, affected asset or case version, and outcome. Log access shall follow authorization rules. | Verify records for review, publication, withdrawal, denied access and evaluation configuration changes. Check that user and service secrets are absent. |
| FR-18 | On an unsuccessful diagnosis or interrupted operation, the system shall return a reviewable status and preserve previously saved evidence. Repeated submissions shall avoid duplicate publications and duplicate outcome records. | Repeat a submission after a simulated timeout. Check that a single authorized transition is committed and that an unsuccessful AI run remains visible. |

Scenario mapping follows charter IDs. FLT-001 is overheating, FLT-002 mechanical overload, FLT-003 rotor imbalance, FLT-004 bearing degradation, FLT-005 sensor malfunction and FLT-006 motor stall.

## 4. Interfaces and data requirements

| Interface or entity | Minimum contract |
|---|---|
| Telemetry input | Source identity and classification, machine identifier, event identifier, observation time, channel, value, unit and quality indicators where available. Ingestion records receipt time. Explicit missing values carry a quality state. |
| Machine and channel profile | Tenant, asset identifier, motor type, registered source, supported channels, units and freshness policy. Where established, retain sensor capability and permitted operating context. |
| Investigation | Tenant and machine, observation window, anomaly evidence, hypotheses, recommendations, references and review state. Record the diagnostic configuration and relevant baseline or case versions. |
| Source case | Source provenance, machine and sensor context, operating envelope, fault signature, confirmed cause, intervention, observed outcome, evidence references, validation authority and applicability limits. |
| Shared version | Stable case/version identifiers, minimized content, audience, approval, publication time and lifecycle state. Confidential material stays in the source tenant. Published links shall expose only approved evidence to the audience. |
| Recipient decision | Target incident and case version, mandatory-check outcomes, relevant score inputs and score when computed, policy version, disposition and explanation. Preserve decision time. |
| Evaluation manifest | Scenario and episode identifiers, split, run settings, code or configuration version, model and baseline versions where applicable, knowledge snapshot, outputs, execution status and independent scoring references. |

The software shall use consistent time semantics for event and receipt time and store sufficient provenance to distinguish simulation, physical operation and replay. Evidence references shall remain identifiable when access changes. Transport, storage schema and concrete API routes belong in System Architecture. Field definitions, required transfer metadata and retention periods belong in the relevant design specifications.

## 5. State transitions and invariants

| Object | Allowed flow and required behavior |
|---|---|
| Investigation | Diagnosis pending → awaiting review on successful output, or failed when generation cannot complete. A failed run can be retried with its prior attempt retained. Engineer review yields confirmed, corrected or unresolved. A later review appends a decision without erasing the existing history. |
| Local case | Draft → validated once the source finding and supporting evidence are recorded by an authorized engineer. An unresolved finding stays ineligible for publication. Validation scope and observed outcome shall be recorded explicitly. |
| Shared version | Proposed → approved and published → withdrawn or superseded. Replacement creates a new version. Only an approved active version with the required audience is eligible for current retrieval. |
| Baseline | Candidate → reviewed → active or rejected. Activation updates the machine baseline used for subsequent inference. Prior investigations retain their reference. |

The system shall enforce authorization and eligibility when committing transitions, including under duplicate submission or concurrent changes. System C has no external cases. The D2 policy may consider a candidate only after the common authorization and source-validation checks pass. Missing critical metadata shall produce a withholding reason. Where a score is used, store its policy version and threshold. The same review and sharing rules apply to simulation and hardware records, with provenance visible.

## 6. Product interaction requirements

- **Machine view.** Show tenant, asset, latest measurements, timestamps, source and quality or freshness. Provide a path from a recorded anomaly to its investigation.
- **Investigation view.** Show observation, hypothesis, uncertainty, evidence and human decision as distinguishable elements. Indicate when an external case influenced the evidence set and when local fallback was used.
- **Publication review.** Show the exact fields being shared, intended audience, approval status and version before the publisher commits the decision.
- **Error and empty states.** Distinguish missing channel, stale data, unavailable diagnosis, no usable external evidence and access denial. Unauthorized responses shall avoid revealing private record details.
- **Readable status.** Critical machine and investigation states shall have text labels. Required reviewer actions shall be reachable without relying on chart or 3D interaction.

## 7. Security and recovery requirements

| ID | Requirement | Evidence |
|---|---|---|
| NFR-01 | Tenant access controls shall cover direct records, derived summaries, retrieval indexes, caches, evidence citations and exported results. | Isolation suite across two or more tenant accounts and a platform role. |
| NFR-02 | Service secrets and credentials shall be kept outside user-visible content, committed configuration and exported evaluation logs. Network connections carrying credentials or shared cases shall use protected transport for hosted operation. | Inspect deployment configuration, logs and an export. Check hosted transport if deployed. |
| NFR-03 | The exchange shall accept only approved fields and references. The authorized publisher shall be able to inspect the final shareable summary. | Review case with internal notes and restricted references. Confirm denial or exclusion from the visible shared output. |
| NFR-04 | Read and retry behavior shall preserve record consistency during interruption. The team shall be able to restore the demonstration from a documented setup, test inputs and reproducible configuration. | Simulate a failed call, replay the run and restore a clean demonstration environment. |

## 8. Performance and research targets

| ID | Measure | Target or reporting requirement |
|---|---|---|
| NFR-05 | Live telemetry latency | Charter target of 3 seconds under defined normal conditions. For the software path, measure from ingestion receipt to presentation of the corresponding twin update. Record load, sample count and environment, and document clock synchronization if measuring from physical observation. Report the distribution and share meeting the target. The team shall confirm the acceptance statistic before formal testing. |
| NFR-06 | Held-out anomaly detection F1 | Preliminary charter target of at least 0.90. Define event matching and the reference window in the Evaluation Framework. Report precision, recall and counts. |
| NFR-07 | Held-out root-cause accuracy | Preliminary charter target of at least 80% on labelled fault episodes. Report unresolved diagnoses and per-fault counts. |
| NFR-08 | Diagnostic traceability | Charter target of 100% traceability for generated diagnoses. Verify accessible supporting evidence and report evidence support separately from link coverage. |
| NFR-09 | Federation effectiveness | Compare C with D2, C with D1 and D1 with D2. Report paired useful and harmful reversals against C, applicability and coverage. Research acceptance requires a reproducible comparison, including inconclusive or negative findings. |

Keep physical trial observations distinguishable from simulated results. Test authorization and data isolation independently of diagnostic accuracy. Document the versions and conditions used before comparing results.

## 9. Should Have and deferred capabilities

| Capability | Scope when implemented |
|---|---|
| Interactive 3D twin | Inspect components with rotation, zoom and selection. Display live overlays and mark suspected fault locations as hypotheses. |
| Maintenance chat and reports | Use authorized sources and show evidence links. Reports distinguish generated conclusions and engineer review. |
| Historical analytics | Filter authorized machine observations and incidents by date and source. |
| Cloud deployment | Provide a working hosted path with protected transport and tenant checks. |
| Role dashboards and broader audit interface | Present role-relevant information and expose permitted audit records for review. |

Email alerts, custom widgets, advanced animation, remaining useful life, advanced retraining and additional machine families retain Could Have priority. Autonomous actuation, commercial billing, native mobile applications, decentralized exchange and federated model training are outside the baseline.

## 10. Test and traceability matrix

| PRD items | SRS coverage | Review evidence |
|---|---|---|
| PRD-01–04 | FR-01–05, NFR-01 and NFR-05 | Tenant checks, channel quality tests and deterministic scenario replay. |
| PRD-05–07 | FR-06–08 and NFR-06–08 | Alert and diagnosis trace, metrics and citation review. |
| PRD-08–09 | FR-09–10 and FR-17 | Review paths, local reuse and controlled healthy baseline updates. |
| PRD-10–12 | FR-11–14, FR-17–18, NFR-01, NFR-03 and NFR-09 | Publication lifecycle, isolation and common-pool CVFKS comparison. |
| PRD-13 | FR-02–04 and FR-16 | Physical telemetry through the common interface. |
| PRD-14 | FR-05, FR-13–15 and NFR-06–09 | Held-out runs, configuration manifests and scoring. |
| PRD-15 | FR-15–18 and NFR-04 | Reproducible handover and recorded evaluation evidence. |

Record evidence, result, environment and unresolved defect for each verification. The handover shall include setup and replay instructions, evaluation report, academic report and manuscript draft. Resolve or document any failed target and assess its effect on the demonstration or research conclusions.

## 11. Open decisions and document control

| Decision | Resolution point |
|---|---|
| Final role permissions, publication authority and retention periods | Confirm with the team and guide before enabling shared exchange. Update this SRS and the Federated Knowledge Sharing Protocol. |
| Transport, storage schema, detailed APIs and service boundaries | System Architecture, before transport or contract implementation diverges. |
| Exact channel ranges, units, hardware and freshness values | IoT Hardware Specification and Digital Twin Design. Use a documented simulation profile for initial validation. |
| Baseline review criteria and version handling | Digital Twin Design and ML Design before baseline adaptation tests. |
| Candidate limits, mandatory compatibility criteria, score weights and threshold | Federated Knowledge Sharing Protocol before evaluation freeze. |
| Evaluation volume, latency acceptance statistic and uncertainty reporting | Research Evaluation Framework before formal runs. |

**Inputs** — CDT-DOC-001 Project Charter v1.0, CDT-DOC-002 Problem Statement and Research Gap v1.0, CDT-DOC-003 Project Scope v1.0, CDT-DOC-004 Feasibility Study v1.0 and CDT-DOC-005 Product Requirements Document v1.0.  
**Revision** — v1.0 · 24 November 2026 · Initial software requirements specification.  
**Approval** — Team and guide review pending.
