# Project Charter

## An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support

**PPG Institute of Technology — Department of Information Technology**  
Affiliated to Anna University, Chennai  
Academic year: 2026–2027

**Project team:** L. S. Ewans Angel, P. Vinothini, A. James Aathithyan  
**Project guide:** Mrs. R. Deekshaya, Assistant Professor

## 1. Document Control

| Attribute | Value |
|---|---|
| Document ID | CDT-DOC-001 |
| Version | 1.0 |
| Date | 24 November 2026 |
| Status | Pending Formal Approval |
| Owner | Project Development Team |
| Reviewing authority | Project Guide |

| Version | Description |
|---|---|
| 0.1 | Initial foundation from 0th Review |
| 0.2 | Scope, constraints and development approach |
| 0.3 | Federation, simulation and evaluation decisions |
| 1.0 | Consolidated charter for formal approval |

This charter establishes the objectives, scope, deliverables, constraints and governance for subsequent requirements, architecture, implementation and research documentation.

## 2. Project Identification

| Parameter | Decision |
|---|---|
| Working abbreviation | EMACDT |
| Domain | Industrial AI, IoT, Digital Twins, Industry 4.0 |
| Application | Intelligent industrial maintenance |
| Classification | Academic proof of concept |
| Product model | Multi-tenant SaaS |
| Initial use case | Industrial motors and rotating machinery |
| Architecture | Extensible to other industrial equipment |
| Development approach | Simulation-first, iterative |
| AI autonomy | Human-in-the-loop decision support |
| Duration | 12 weeks |
| Budget | ₹5,000–₹10,000 |
| Primary contribution | Validated federated knowledge sharing |
| Future ambition | Research publication attempt and commercial potential |

## 3. Executive Summary

The project proposes a cloud-based multi-tenant cognitive digital twin platform integrating real-time telemetry, machine learning, specialized AI agents, Retrieval-Augmented Generation (RAG), Large Language Models (LLMs), Explainable AI (XAI) and validated federated knowledge sharing. Digital twins shall maintain synchronized machine states, detect anomalies, investigate possible causes and provide evidence-based maintenance recommendations. Engineers retain authority over diagnosis validation and maintenance decisions.

The primary research contribution is a logically federated architecture with a centralized exchange service that allows independent organizational knowledge stores to exchange approved maintenance experiences without unrestricted disclosure of private data. Development begins with simulated machines, followed by one physical IoT motor prototype. Four comparative system configurations shall be evaluated. The outcome is an academic proof of concept, not a certified industrial product.

## 4. Project Background and Justification

Industrial equipment failures can cause downtime and maintenance costs. Monitoring systems improve visibility but may still require manual interpretation, document consultation and fault investigation. Maintenance experience may remain isolated within organizations.

The cognitive twin extends monitoring through perception (telemetry), attention (anomaly prioritization), memory (historical states and experiences), reasoning (diagnostic evidence and knowledge), and learning (validated experience retrieval and controlled baseline adaptation). The project integrates software engineering, IoT, AI, knowledge engineering, security and experimental research.

## 5. Vision and Mission

**Vision:** To enable intelligent, explainable and collaboratively learning industrial environments through cognitive digital twins that transform real-time machine data into actionable maintenance intelligence.

**Mission:** To develop a secure, extensible and explainable multi-agent cognitive digital twin platform integrating real-time IoT monitoring, AI-assisted fault diagnosis, knowledge-based reasoning and validated federated knowledge sharing to support industrial maintenance decisions.

Guiding principles: research-first, simulation-first, human oversight, explainability, privacy, modularity, extensibility, reproducibility, evidence-based learning and responsible AI.

## 6. Problem Statement

Industrial monitoring and digital twin systems may still require engineers to manually interpret abnormal readings, investigate root causes, consult fragmented documentation and determine maintenance actions. Knowledge acquired in one environment may remain unavailable to others facing similar faults.

| ID | Problem |
|---|---|
| PRB-001 | Reactive maintenance |
| PRB-002 | Manual diagnosis |
| PRB-003 | Fragmented maintenance knowledge |
| PRB-004 | Limited diagnostic explainability |
| PRB-005 | Knowledge isolation |
| PRB-006 | Limited collaborative learning |
| PRB-007 | Confidentiality risks in knowledge exchange |
| PRB-008 | Cost and accessibility of physical experimentation |

The preliminary research gap concerns integrating explainable multi-agent reasoning with validated cross-twin knowledge sharing. Novelty remains subject to detailed literature verification; the project does not claim that existing systems universally lack these capabilities.

## 7. Proposed Solution

| Component | Responsibility |
|---|---|
| Simulation engine | Controlled telemetry and fault scenarios |
| Physical IoT layer | Motor sensor measurements |
| Telemetry ingestion | Receive, validate and store measurements |
| Cognitive twin | State synchronization, history and baselines |
| ML engine | Anomaly detection |
| Multi-agent engine | Coordinated diagnosis |
| RAG engine | Technical and historical knowledge retrieval |
| XAI framework | Evidence, uncertainty and model explanations |
| Human validation | Confirm, reject or modify diagnoses |
| Federation | Controlled approved knowledge exchange |
| Web application | Monitoring, administration and diagnostics |
| 3D visualization | Interactive machine condition representation |
| Cloud infrastructure | Deployment and communication |

### 7.1 Operational Workflow

1. Generate physical or simulated telemetry.
2. Validate measurements and synchronize the twin.
3. Detect anomalies and trigger diagnostic agents.
4. Retrieve local and authorized shared knowledge.
5. Evaluate possible causes and generate explainable recommendations.
6. Obtain engineer validation and record actual outcomes.
7. Store validated experience locally.
8. Sanitize and approve shareable records before publication.
9. Allow other authorized twins to retrieve applicable knowledge.

### 7.2 Simulation-First Procurement Gate

Simulation is a permanent platform feature. Hardware shall be purchased only after simulated telemetry transmission, ingestion, storage, twin synchronization and basic anomaly detection are functional, and sensor requirements and expenditure have been reviewed. Both sources use a common telemetry interface with explicit provenance distinguishing physical, simulated and replayed data.

## 8. Project Objectives

| ID | Objective |
|---|---|
| OBJ-001 | Develop an extensible cognitive digital twin platform |
| OBJ-002 | Monitor physical and simulated machines in real time |
| OBJ-003 | Develop reproducible simulation scenarios |
| OBJ-004 | Implement ML anomaly detection |
| OBJ-005 | Develop specialized multi-agent diagnostics |
| OBJ-006 | Perform AI-assisted root cause analysis |
| OBJ-007 | Implement RAG maintenance retrieval |
| OBJ-008 | Generate explainable recommendations |
| OBJ-009 | Enable human validation |
| OBJ-010 | Accumulate and retrieve validated experiences |
| OBJ-011 | Support controlled adaptive baselines |
| OBJ-012 | Enable secure cross-organizational knowledge sharing |
| OBJ-013 | Develop interactive 3D visualization |
| OBJ-014 | Support automated maintenance reporting |
| OBJ-015 | Integrate one physical IoT motor prototype |
| OBJ-016 | Evaluate four baseline and proposed configurations |
| OBJ-017 | Produce technical and academic documentation |
| OBJ-018 | Prepare a research manuscript |

## 9. Stakeholders and Target Users

Stakeholders include the project team, guide, department, academic review committee, maintenance personnel, potential industrial adopters and research community.

| Role | Responsibility |
|---|---|
| Platform Administrator | Platform and organization management |
| Organization Administrator | Tenant users, machines and permissions |
| Maintenance Manager | Machine health and incident oversight |
| Maintenance Engineer | Fault investigation and validation; primary user |
| Machine Operator | Monitor conditions and report issues |

Detailed permissions shall be defined in requirements documentation.

## 10. High-Level Scope

### 10.1 Machine Parameters and Fault Scenarios

Initial measurements: temperature, vibration, electrical current and RPM. Final sensors, units, calibration and sampling rates shall be specified later.

| ID | Scenario | Indicative observations |
|---|---|---|
| FLT-001 | Overheating | Abnormal temperature increase |
| FLT-002 | Mechanical overload | Increased current and temperature, possible RPM reduction |
| FLT-003 | Rotor imbalance | Abnormal vibration |
| FLT-004 | Bearing degradation | Vibration and thermal changes |
| FLT-005 | Sensor malfunction | Missing, inconsistent or unrealistic readings |
| FLT-006 | Motor stall | Reduced or zero RPM with abnormal current |

Indicators are not definitive diagnoses. All six scenarios shall be simulated; physical validation is restricted to safe, reproducible conditions.

### 10.2 Simulation and Demonstration

The simulator shall support configurable machines, healthy operation, controlled fault injection, gradual degradation, load variation, sensor noise, repeatable scenarios, replay, ground-truth labels and provenance. Ground truth shall be excluded from diagnostic inputs.

Minimum environment: three organizations and three twins, initially all simulated; final demonstration includes one physical motor and two simulated machines. Additional organizations and machines may be registered dynamically.

### 10.3 Multi-Agent Responsibilities

Monitoring, anomaly detection, knowledge retrieval, root cause analysis, recommendation, explainability, report/chat and knowledge validation are proposed specialized responsibilities. Final agent count and orchestration shall be defined in the architecture document.

### 10.4 Human Oversight and Cognitive Learning

AI may monitor, detect, hypothesize, retrieve, recommend and prepare reports. Authorized humans confirm diagnoses, approve maintenance and knowledge publication, record outcomes and review significant baseline changes. No autonomous physical control is permitted.

Learning comprises validated experience accumulation, similar-case retrieval, approved shared knowledge, historical memory and adaptive baselines. Exclude unvalidated anomalous conditions from baseline updates. Continuous retraining and LLM fine-tuning are not mandatory.

### 10.5 Interactive 3D

Support rotation, zoom, component selection, live sensor overlays, health indicators and suspected fault highlighting. Distinguish suspected from confirmed failures. Physics-based mechanical and thermal simulation is excluded.

### 10.6 MoSCoW Priorities

**Must Have**
- Authentication and multi-tenancy
- Machine registration and simulation
- Real-time telemetry and twin synchronization
- ML anomaly detection
- Multi-agent diagnostic workflow
- RAG knowledge retrieval
- Explainable recommendations
- Human validation
- Federated knowledge sharing
- Physical IoT integration
- Comparative research evaluation

**Should Have**
- Interactive 3D twin
- AI maintenance chat
- Automated reports
- Historical analytics
- Cloud deployment
- Role-based dashboards
- Audit logs

**Could Have**
- Email notifications
- Custom dashboard widgets
- Advanced 3D animations
- Remaining useful life prediction
- Advanced model retraining
- Additional machine categories

**Won't Have**
- Autonomous physical control or robotic maintenance
- Industrial safety certification
- Commercial billing and subscriptions
- Native mobile applications
- Foundation model training
- Full-scale industrial deployment
- Fully decentralized federation
- Unrestricted private data sharing
- Guaranteed industrial reliability or downtime reduction

## 11. Research Contribution

### 11.1 Federation

Each organization maintains a logically isolated private knowledge store. A validation and privacy gateway regulates publication to a centralized exchange. Authorized twins retrieve approved records and assess applicability to their own operating context. This is logical federation, not fully decentralized infrastructure or federated model training.

Shareable records may include generalized machine characteristics, validated fault signatures, operating conditions, symptoms, confirmed causes, evidence, resolutions, limitations and provenance. Confidential documents, personal information and unrestricted raw telemetry are excluded without appropriate authorization.

Lifecycle: identify incident → diagnose → engineer investigation → validate outcome → store locally → prepare and sanitize record → approve publication → exchange → retrieve and assess applicability.

### 11.2 Research Questions and Hypotheses

Primary question: Can validated cross-twin knowledge sharing improve the accuracy, efficiency and explainability of AI-assisted maintenance decisions compared with isolated cognitive twins?

Supporting questions address anomaly detection effectiveness, multi-agent reasoning, RAG relevance, evidence traceability, tenant isolation and shared knowledge applicability across operating conditions.

- H0: Federation produces no measurable improvement in selected diagnostic metrics compared with an otherwise equivalent local-only cognitive twin.
- H1: Federation produces measurable improvement in one or more predefined diagnostic metrics.

### 11.3 Four-System Comparison

| Capability | A | B | C | D |
|---|---|---|---|---|
| Threshold monitoring | Yes | Yes | Yes | Yes |
| ML anomaly detection | No | Yes | Yes | Yes |
| Local knowledge and RAG | No | Yes | Yes | Yes |
| Multi-agent reasoning | No | No | Yes | Yes |
| Explainable diagnostics | No | No | Yes | Yes |
| Federated knowledge | No | No | No | Yes |

A: Traditional monitoring. B: Local AI. C: Multi-agent cognitive twin. D: Complete proposed system. C versus D is the primary comparison; other capabilities should remain consistent between these configurations.

Use repeatable scenarios, held-out evaluation data, separate ground truth, documented configurations and separate simulated/physical results. Prevent evaluation answer leakage into knowledge stores. Report negative results and limitations. Novelty and improvements must be established by evidence.

## 12. Expected Deliverables

| ID | Deliverable |
|---|---|
| DEL-001 | Documentation repository |
| DEL-002 | Multi-tenant web application |
| DEL-003 | Six-scenario simulation engine |
| DEL-004 | Cognitive digital twin engine |
| DEL-005 | ML anomaly detection engine |
| DEL-006 | Multi-agent AI engine |
| DEL-007 | RAG knowledge engine |
| DEL-008 | XAI framework |
| DEL-009 | Human validation workflow |
| DEL-010 | Federated knowledge exchange |
| DEL-011 | Physical IoT prototype |
| DEL-012 | Interactive 3D visualization |
| DEL-013 | Maintenance reporting |
| DEL-014 | Cloud deployment |
| DEL-015 | Testing and evaluation report |
| DEL-016 | Final academic report |
| DEL-017 | Research manuscript |
| DEL-018 | Final demonstration |

Deliverables follow MoSCoW priorities. Publication acceptance is not required.

## 13. Success Criteria

Functional targets: three isolated organizations, three synchronized twins, six simulated fault categories, one physical prototype, functional telemetry, anomaly detection, diagnosis, retrieval, explanations, human validation, shared knowledge publication and retrieval, cognitive memory, tenant isolation tests and four-system evaluation.

| Metric | Preliminary target |
|---|---|
| Live telemetry latency | Within 3 seconds under defined normal test conditions |
| Anomaly detection F1 | ≥ 0.90 on held-out data |
| Root cause identification accuracy | ≥ 80% on labelled cases |
| Diagnostic evidence traceability | 100% of generated diagnoses |
| Tenant isolation | All defined access-control tests pass |
| Federation effectiveness | Measurable improvement over local-only diagnosis |
| Cloud deployment | Functional end-to-end deployment |

These are proposed targets, not achieved results. Evaluate precision, recall, F1, root cause accuracy, diagnosis time, recommendation correctness, retrieval relevance, traceability and shared knowledge applicability. Final definitions and thresholds belong in the evaluation framework. Failure to support the hypothesis shall be reported honestly and does not invalidate properly conducted research.

## 14. Assumptions, Constraints and Dependencies

Assumptions: access to development computers, internet, appropriate datasets, maintenance documents, affordable hardware and AI services, team participation and academic guidance.

Constraints: 12 weeks, ₹5,000–₹10,000, simulation before procurement, safe physical experiments, initial motor domain, academic proof of concept, human-supervised AI, authorized sharing only and evidence-limited research claims. Optional features must not compromise core research.

Dependencies: hardware suppliers, AI and cloud providers, public datasets, maintenance documentation, open-source libraries, academic review schedules and guide feedback.

## 15. Team and Responsibilities

| Member | Workstream |
|---|---|
| L. S. Ewans Angel | TBD |
| P. Vinothini | TBD |
| A. James Aathithyan | TBD |

Proposed workstreams:
- **Software Engineering:** frontend, backend, database, authentication, multi-tenancy, twin state, APIs, visualization and deployment.
- **AI and Research Engineering:** datasets, ML, agents, RAG, XAI, federation and evaluation.
- **IoT and Quality Engineering:** simulation, sensors, communication, calibration, integration testing and data collection.

All members contribute to research, documentation, reviews, integration and presentations. Individual assignments are deferred to the Work Breakdown Structure.

## 16. Development Milestones

| ID | Deadline | Completion condition |
|---|---|---|
| M-001 | Week 1 | Core documentation and architecture direction |
| M-002 | Week 3 | Authentication, organizations and machine management |
| M-003 | Week 4 | Simulated telemetry and twin synchronization |
| M-004 | Week 5 | Basic anomaly detection |
| M-005 | Week 7 | Multi-agent diagnosis and RAG |
| M-006 | Week 8 | Explainability and federation |
| M-007 | Week 10 | Physical prototype integration |
| M-008 | Week 11 | Comparative experiments |
| M-009 | Week 12 | Final documentation and demonstration |

Activities overlap across workstreams. Hardware procurement follows the simulation gate; integration is planned for weeks 9–10. Review progress weekly, defer Could Have features first and non-critical Should Have features next. Core research changes require guide review.

## 17. Budget and Resources

| Category | Allocation | ₹5,000 | ₹7,500 | ₹10,000 |
|---|---:|---:|---:|---:|
| Hardware | 45% | 2,250 | 3,375 | 4,500 |
| AI services | 20% | 1,000 | 1,500 | 2,000 |
| Cloud | 15% | 750 | 1,125 | 1,500 |
| Documentation and miscellaneous | 5% | 250 | 375 | 500 |
| Contingency | 15% | 750 | 1,125 | 1,500 |
| Total | 100% | 5,000 | 7,500 | 10,000 |

₹7,500 is a preliminary working budget. Allocations are estimates, not quotations. Hardware categories include microcontroller, low-voltage motor, temperature/vibration/current/RPM sensors, power supply, driver, mounting and protection. Software resources include development frameworks, databases, ML libraries, model access, embeddings, IoT communication, cloud and version control. Final selections belong in architecture and hardware specifications. Prefer suitable open-source/free-tier resources, control API usage and record expenses. Publication fees are considered separately.

## 18. Risk Register

| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| RSK-001 | Excessive scope | High | MoSCoW and milestone control |
| RSK-002 | Limited real fault data | High | Public datasets, simulation, physical validation |
| RSK-003 | Incorrect AI diagnoses | High | Evidence, uncertainty and human review |
| RSK-004 | Weak novelty | High | Literature review and controlled experiments |
| RSK-005 | Hardware delays | Medium | Simulation-first |
| RSK-006 | Simulation-to-real differences | High | Calibration and separate evaluation |
| RSK-007 | AI expenditure | Medium | Usage limits and event-driven processing |
| RSK-008 | Tenant leakage | High | Authorization and security tests |
| RSK-009 | 3D complexity | Medium | Reusable model and limited interactions |
| RSK-010 | Schedule delays | High | Weekly reviews and parallel workstreams |
| RSK-011 | Service interruptions | Medium | Modular interfaces and fallbacks |
| RSK-012 | Incorrect shared knowledge | High | Validation, provenance and applicability |
| RSK-013 | Evaluation leakage | High | Separate training and evaluation inputs |
| RSK-014 | Baseline contamination | High | Exclude anomalous/unvalidated data |
| RSK-015 | Team coordination | Medium | Clear ownership and integration reviews |
| RSK-016 | Physical safety | High | Safe low-voltage equipment; no destructive tests |
| RSK-017 | No federation improvement | High | Report findings and limitations honestly |
| RSK-018 | Unauthorized publication | High | Approval, sanitization and auditability |

Review risks weekly and assign owners in the detailed risk document. Prioritize safety, confidentiality and academic integrity.

## 19. Governance and Approval

The team implements, tests, documents and reports progress under the guide's academic supervision. Major documents shall include IDs, versions, status, ownership, revision history, references and approval information. Maintain version-controlled documentation and traceability to objectives.

Significant changes require a documented rationale, impact assessment on scope/budget/schedule/research, team review, guide approval where academic scope changes, and updated documentation. Minor implementation choices may be recorded as Architecture Decision Records.

Completion requires mandatory capabilities, physical and simulated environments, federation demonstration, functional and comparative evaluation, honest reporting of limitations, academic submissions and review. Optional features and publication acceptance are not mandatory.

| Approving authority | Signature | Date |
|---|---|---|
| L. S. Ewans Angel | __________ | __________ |
| P. Vinothini | __________ | __________ |
| A. James Aathithyan | __________ | __________ |
| Mrs. R. Deekshaya | __________ | __________ |

**Approval status: Pending Formal Approval.**

## Appendix A — Terminology

- **Digital twin:** Synchronized digital representation of an identified asset.
- **Cognitive digital twin:** Twin extended with perception, attention, memory, reasoning and learning.
- **IoT:** Internet of Things.
- **Telemetry:** Operational measurements communicated by machines.
- **RAG:** Retrieval-Augmented Generation.
- **LLM:** Large Language Model.
- **XAI:** Explainable Artificial Intelligence.
- **Federated knowledge sharing:** Controlled exchange of approved knowledge between logically independent environments.
- **Multi-tenancy:** Multiple organizations using an application with appropriate data isolation.
- **Adaptive baseline:** Controlled updating of expected normal machine behaviour.
- **Ground truth:** Verified actual condition or expected experimental outcome.
- **MoSCoW:** Must, Should, Could and Won't Have prioritization.
- **ADR:** Architecture Decision Record.
- **WBS:** Work Breakdown Structure.

## Appendix B — Related Documentation

Problem Statement and Research Gap; Project Scope; Feasibility Study; PRD; SRS; System Architecture; Digital Twin Design; Multi-Agent Architecture; ML Design; RAG Architecture; XAI Framework; Federated Knowledge Sharing Protocol; IoT Hardware Specification; Research Methodology; Research Evaluation Framework; WBS; Development Roadmap; Risk Management.

## Appendix C — Source Foundation

Primary source: *0th Review main.pdf*, Department of Information Technology, PPG Institute of Technology, particularly pages 1–2 (identification and abstract), 4–5 (problem and objectives), and 9–10 (existing and proposed methodology). Supplementary basis: agreed project charter decisions in the foundation discussion. The literature cited in the original presentation remains subject to independent verification.

---
**End of document — CDT-DOC-001 | v1.0 | Pending Formal Approval**
