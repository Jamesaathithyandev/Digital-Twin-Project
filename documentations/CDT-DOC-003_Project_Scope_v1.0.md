# Project Scope

**CDT-DOC-003 · Version 1.0 · 24 November 2026**  
**Project** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Basis** — Project Charter v1.0, expanded CDT-DOC-002 v1.0 and original 0th Review  
**Status** — Scope baseline for team and guide review

## 1. Project boundary

Deliver a web-based academic proof of concept for diagnosing faults in industrial motors and rotating machinery. A maintenance engineer can inspect a synchronized twin, investigate an anomaly, review the supporting evidence and validate an outcome. An authorized engineer can publish a minimized case for reuse by another organization. The receiving twin evaluates whether the case applies to its machine and operating conditions under Context-Aware Validated Federated Knowledge Sharing (CVFKS).

The minimum testbed contains three organizations and three twins. Begin with simulated telemetry for all three. The final demonstration uses one physical motor and two simulated machines. The charter allocates 12 weeks and ₹5,000–₹10,000. The evaluation tests diagnostic decision support and the effect of case sharing within this testbed.

## 2. Users and responsibilities

| Role | Work in scope |
|---|---|
| Platform administrator | Manage platform access and organization setup. |
| Organization administrator | Maintain tenant users, permissions and machine registrations. |
| Maintenance manager | Review machine health, open incidents and investigation outcomes. |
| Machine operator | Monitor assigned machines and report observed symptoms. |
| Maintenance engineer | Inspect telemetry and anomalies, review diagnoses, confirm outcomes and approve eligible cases for publication where authorized. |
| Research evaluator | Configure repeatable runs, hold out reference labels, record system outputs and compare results. This is a project responsibility. The project need not implement it as a separate application role. |

## 3. Functional scope and acceptance evidence

| ID | Work package | Minimum evidence of delivery |
|---|---|---|
| SCP-01 | Authentication, tenant isolation and machine registration | Register and load machines under three organizations. Verify that direct access to another tenant’s private machines, telemetry, documents and case records is denied under the tested roles. |
| SCP-02 | Simulator and common telemetry interface | Run healthy operation and six charter faults. Configure load, noise and degradation where relevant. Replay a seeded incident with its source and configuration recorded. Keep injected labels outside every diagnostic input and retrieval index. |
| SCP-03 | Twin synchronization and anomaly detection | Ingest timestamped observations, update machine state and distinguish live, simulated and replayed sources. Show threshold and ML anomaly outputs on labelled scenarios and measure telemetry latency and anomaly F1. |
| SCP-04 | Local diagnostic workflow | Use multi-agent reasoning and retrieval from the tenant’s knowledge store to produce a suspected root cause, supporting evidence and a maintenance recommendation for labelled incidents. Expose uncertainty and preserve the difference between suspected and engineer-confirmed causes. |
| SCP-05 | Engineer review and case lifecycle | Record the review outcome, evidence, action taken and provenance. Demonstrate approval, publication of a minimized case and withdrawal or supersession of its shared version. A generated diagnosis requires review before it becomes a confirmed case. |
| SCP-06 | Controlled exchange and CVFKS | Retrieve the same authorized, source-validated candidates for D1 and D2. Show a compatible case admitted by D2, a misleading near-match withheld, and local fallback when no suitable external evidence is available. Verify retrieval restrictions and trace decisions to case versions. |
| SCP-07 | Physical motor integration | Stream sensor readings from one low-voltage motor through the common telemetry interface. Verify basic synchronization and run only approved, safely reproducible physical conditions. Report those observations separately from simulations. |
| SCP-08 | Comparative evaluation | Run the charter configurations and D variants on repeatable held-out incidents. Retain scenario settings, variant outputs, case decisions, metrics and failure examples. |
| SCP-09 | Final handover | Provide the working demonstration, project documentation, test and evaluation results, final academic report and research manuscript. The manuscript deliverable is a prepared research artifact. Publication depends on external review. |

### 3.1 Machine registration and telemetry

Register each machine against a tenant with an asset identifier, machine category and available measurement channels. The initial channels are temperature, vibration, current and rotational speed. A stream carries a registered machine identifier, observation time and source so the same interface can accept hardware, simulation and replay. The twin shows the most recent observation and indicates stale or unavailable channels. Demonstrate a missing reading and verify that the diagnosis treats it as an evidence gap. Record the machine configuration, observation window and scenario seed for repeatable experiments. The hardware specification will settle the sensor models, units, sampling rates and calibration.

### 3.2 Investigation and human review

An investigation starts from an anomaly and presents the observed signal changes, suspected root cause, relevant competing explanations, supporting evidence and recommended inspection or maintenance. The engineer can trace a claim to the relevant time window, manual excerpt or case version. If supporting evidence is insufficient, the investigation records that limitation and identifies an observation that could resolve it.

Monitoring, anomaly detection, knowledge retrieval, diagnosis, recommendation and explanation are responsibilities in scope. The Multi-Agent Architecture will define the agent count and orchestration. The engineer can confirm the diagnosis, revise it with evidence or leave it unresolved. Keep the original AI hypothesis and the review outcome visible as distinct entries. Record interventions and observed outcomes when available. The workflow supports maintenance decisions under engineer oversight.

### 3.3 Cognitive memory and baseline updates

Demonstrate local learning by closing an investigated incident, retaining its validated experience and retrieving it for a distinct later incident. Private experience enters the exchange only through review of a minimized case. The receiver can trace its decision to the version reviewed.

For the charter's controlled adaptive baseline objective, demonstrate a healthy reference, a candidate update after a verified change in normal operation and review of significant changes. Link each investigation to the baseline active at the time. Exclude unvalidated anomalous observations from reference updates. Advanced retraining remains a Could Have item.

### 3.4 Integration acceptance cases

| Situation | Observable behavior |
|---|---|
| A second tenant requests another organization's private record | Access is denied without revealing private content. An approved record explicitly shared with that tenant remains retrievable. |
| A stream stops or sends implausible values | The twin identifies the affected channel and the diagnosis reports any evidence gap. |
| An engineer revises a suspected cause | The history preserves the original hypothesis, the engineer decision and its supporting evidence. |
| A draft or unresolved case is proposed for publication | It stays outside the approved exchange until publication criteria are met. |
| A case is withdrawn or superseded | Subsequent retrieval excludes the obsolete version. Past decision records identify the version that was used. |
| Two recipients have the same symptom and different measurement capabilities | D1 can retrieve the same source case by relevance. D2 records recipient applicability and continues locally where critical evidence is missing. |
| No suitable external case is available | The twin proceeds using local knowledge and observations, with its evidence limits visible. |
| A replay resembles an indexed episode | Evaluation checks episode and replay-family boundaries before use. Held-out labels stay outside diagnostic inputs. |

## 4. Scenario coverage

| Charter ID | Simulated scenario | Evidence to vary or observe |
|---|---|---|
| FLT-001 | Overheating | Temperature rise and normal versus abnormal thermal behavior under load. |
| FLT-002 | Mechanical overload | Current and temperature changes with possible speed reduction. |
| FLT-003 | Rotor imbalance | Vibration features and speed, with bearing degradation as a competing diagnosis. |
| FLT-004 | Bearing degradation | Vibration and thermal behavior across degradation stages and sensor capabilities. |
| FLT-005 | Sensor malfunction | Missing or implausible readings, with corroboration from other channels when available. |
| FLT-006 | Motor stall | Reduced or zero RPM alongside abnormal current in simulation. |

Healthy runs provide a reference for false alarms. The signals in the table are indicative. Use operating context and corroborating evidence to assign diagnoses. Physical coverage is limited to conditions that can be reproduced safely with the available rig.

## 5. Cross-organization data boundary

Private stores hold raw telemetry, internal documents and local investigation history. A centralized exchange makes approved case summaries available to authorized recipients. Shared fields may include generalized machine characteristics, operating envelope, fault signature, confirmed cause, intervention, outcome, evidence references, applicability limits, approval and version. Check that the recipient can see only shareable evidence behind an explanation. Test rejection of drafts, unauthorized records and withdrawn cases. Logical federation uses case exchange between separate organizational stores. Federated model training is outside the baseline.

A source approval confirms what the evidence supports for the source incident. D2 checks whether the receiving twin has compatible hardware and observations, and whether the operating conditions support reuse. Missing critical evidence may lead D2 to withhold a case while the twin continues local diagnosis. The review interface records the decision and any uncertainty relevant to the engineer.

## 6. Research scope

| Configuration | Capabilities |
|---|---|
| A | Threshold monitoring. |
| B | A plus ML anomaly detection and local retrieval-augmented generation. |
| C | B plus multi-agent reasoning and explainable diagnosis using local evidence. |
| D1 | C plus ordinary relevance retrieval of authorized, source-validated external cases. |
| D2 | D1 plus recipient compatibility checks, applicability ranking and the ability to withhold a case. |

D1 and D2 are settings of charter System D. C versus D2 addresses the charter’s federation hypothesis. C versus D1 measures the effect of basic sharing, and D1 versus D2 estimates the incremental effect of the proposed policy. Use the same incident, local history and diagnostic configuration in each paired comparison. D1 and D2 draw from the same exchange snapshot and initial candidate pool.

Include compatible cases, misleading near-matches, sparse local history and missing compatibility metadata. Split data by fault episode and replay family before building indexes or tuning thresholds. Track root-cause accuracy, paired harmful reversals against C, useful reversals, case applicability, transfer coverage and explanation support. Include the charter’s supporting metrics where each system produces the corresponding output. Report limits and inconclusive results alongside positive findings. Detailed statistical methods and thresholds belong in the Research Evaluation Framework.

## 7. Delivery priorities

| Priority | Charter scope |
|---|---|
| Must Have | Authentication and multi-tenancy, machine registration and simulation, telemetry and twin synchronization, ML anomaly detection, multi-agent diagnostics, retrieval-augmented generation, explainable recommendations, human validation, federated knowledge sharing, physical IoT integration and comparative evaluation. |
| Should Have | Interactive 3D twin, AI maintenance chat, automated reports, historical analytics, cloud deployment, role-based dashboards and audit logs. Preserve the minimum access controls and decision evidence needed by the core workflow even if dashboard polish or a general audit interface is deferred. |
| Could Have | Email notifications, custom widgets, advanced 3D animation, remaining useful life prediction, advanced retraining and additional machine categories. |
| Outside the baseline | Physical actuation and robotic maintenance, safety certification, native mobile applications, commercial billing, foundation model training, full-scale industrial deployment, fully decentralized federation, unrestricted private data sharing and physics-based mechanical or thermal simulation. |

The charter lists 3D visualization, maintenance reporting and cloud deployment as planned deliverables with Should Have priority. Review and record their delivery status during handover. If 3D visualization proceeds, scope it to rotation, zoom, component selection, live overlays and suspected fault highlighting.

## 8. Milestones and dependencies

| Target | Scope checkpoint |
|---|---|
| Weeks 1–3 | Establish documentation, architecture direction, tenant setup and machine registration. |
| Weeks 4–5 | Demonstrate simulated telemetry, ingestion, storage, twin synchronization and basic anomaly detection. Review sensor requirements and expenditure before procuring hardware. |
| Weeks 7–8 | Integrate diagnostic agents, retrieval, evidence, review and exchange. Verify D1 and D2 behavior in simulation. |
| Week 10 | Integrate the physical motor and verify its telemetry through the common interface. |
| Weeks 11–12 | Complete comparative experiments, final documentation and demonstration. |

The workstreams depend on a common machine and telemetry representation. Shared diagnoses depend on approved source records and meaningful receiving-side metadata. The evaluation depends on scenario ground truth held independently from diagnostic inputs. Workstream ownership and individual assignments belong in the Work Breakdown Structure.

## 9. Completion and scope changes

Close the baseline when the team can demonstrate the required workflow from machine registration through diagnosis, human review and authorized case reuse, show physical telemetry integration and reproduce the held-out evaluation. Use the charter’s proposed targets, including telemetry within 3 seconds under defined normal conditions, anomaly F1 of at least 0.90, root-cause accuracy of at least 80% and traceable evidence for generated diagnoses. Record measured results and target shortfalls. Research completion requires an interpretable comparison even when CVFKS yields no measured improvement.

Review progress and expenditure weekly. If delivery pressure threatens the core workflow, defer Could Have work first and then review noncritical Should Have work. For a significant change, document the rationale and effect on scope, budget, schedule, acceptance evidence and the research comparison. Obtain team review and guide approval where the academic scope changes. Subsequent requirements and design documents should trace their features to this baseline or to an approved change.

## 10. Final demonstration walkthrough

1. Sign in and show the machines registered under three organizations. Inspect their twin state, measurement channels and telemetry sources.
2. Replay a simulated incident with its answer held outside diagnostic inputs. Follow the anomaly through local reasoning and inspect the evidence behind the suspected root cause.
3. Review the incident as the maintenance engineer, record the source outcome and approve a minimized shareable version. Demonstrate access by an authorized recipient and denial for an unauthorized recipient.
4. Use the approved case in two receiving scenarios. One has comparable observations and operating conditions. The other has a similar symptom with a critical mismatch. Show the same D1 and D2 candidate pool, the D2 decision and the resulting local fallback when no case passes.
5. Show the physical motor updating its twin through the common telemetry interface under approved conditions. Identify which measurements and operating conditions were demonstrated.
6. Present the held-out results with paired gains and losses, applicability coverage, evidence traces and selected failure cases. Record missed targets and deferred planned deliverables.

Use the demonstration to illustrate individual decisions and the held-out experiment to quantify performance across incidents.

## 11. Decisions for subsequent documents

| Open decision | Resolve in | Scope consequence |
|---|---|---|
| Motor assembly, sensor models, sampling rates and approved physical trials | IoT Hardware Specification, following the simulation-first procurement gate | Determines the evidence available from the physical prototype. All six charter faults remain part of simulation coverage. |
| Permission matrix, publication approval roles and retention | SRS and Federated Knowledge Sharing Protocol | Determines who can view, validate, publish and withdraw a case. |
| Telemetry freshness, component interfaces and agent orchestration | SRS, System Architecture and Multi-Agent Architecture | Determines how evidence flows into the twin and which observations the engineer can inspect. |
| Case metadata, compatibility checks, scoring weights and thresholds | Federated Knowledge Sharing Protocol and Research Evaluation Framework | Determines which recipient decisions the experiment can reproduce. |
| Incident counts, applicability review rubric and uncertainty reporting | Research Methodology and Research Evaluation Framework | Determines how precisely the experiment can estimate benefit and harm. |
| Workstream assignments and actual completion dates | Work Breakdown Structure and Development Roadmap | Determines ownership and sequencing within the charter milestones. |

## 12. Charter objective traceability

| Objectives | Scope coverage |
|---|---|
| OBJ-001–004 · Platform, telemetry, simulation and anomaly detection | SCP-01–03 and scenario coverage. |
| OBJ-005–008 · Agents, root cause, retrieval and explanations | SCP-04 and the investigation workflow. |
| OBJ-009–012 · Human validation, experience, controlled baselines and exchange | SCP-05–06, cognitive memory and the cross-organization data boundary. |
| OBJ-013–015 · Visualization, reporting and physical IoT | Delivery priorities and SCP-07. |
| OBJ-016–018 · Comparative evaluation, documentation and manuscript | SCP-08–09, research scope and the final demonstration. |
