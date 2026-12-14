# Feasibility Study

**CDT-DOC-004 · Version 1.0 · 24 November 2026**  
**Project** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Version 1.0 prepared for team and guide review  
**Decision sought** — Proceed with simulator-first development and review hardware procurement against the charter gate.

## 1. Feasibility finding

The 12-week project is feasible as a phased academic proof of concept if the team proves the simulated telemetry path early, verifies that receiving twins can distinguish applicable and misleading cases, and secures a safe physical setup within the remaining budget. The highest-risk dependency is the complete research workflow from validated source cases through paired C, D1 and D2 evaluation. A successful live demonstration alone cannot establish that CVFKS improves diagnosis.

The working budget is ₹7,500 within the charter range of ₹5,000–₹10,000. The assessment uses charter allocations. Supplier quotations, lab access, paid service allowances and individual availability require confirmation before the team relies on them. Financial feasibility remains provisional until the cost of a complete safe motor rig and the expected evaluation workload are known.

## 2. Technical feasibility

| Work package | Why it is achievable | Critical dependency and verification |
|---|---|---|
| Simulation and telemetry | Three logical organizations and three twins can run from seeded streams before the hardware is available. The same ingestion path can accept physical data. | Replay a configured incident and trace a reading through transmission, ingestion, storage, twin display and basic anomaly detection. Test missing and stale values. Keep fault labels separate. |
| Local diagnosis | A bounded motor domain and a limited, reviewed collection of maintenance material make local retrieval and evidence checking manageable. | Show that the diagnostic workflow can produce an inspectable hypothesis from observed evidence and identify insufficient evidence. Establish a repeatable System C before measuring sharing. |
| Human review and local memory | A structured maintenance record can store a diagnosis, intervention, observed outcome and evidence without requiring a model retraining pipeline. | Demonstrate confirmation, correction and unresolved outcomes. Verify that only an approved case can be published and that a later incident can retrieve a distinct validated episode. |
| Tenant isolation and exchange | Separate tenant stores and a centrally managed exchange establish a practical prototype boundary for approved case summaries. | Test both successful authorized retrieval and denial of private, draft, unauthorized and withdrawn records. If isolation fails, suspend cross-tenant demonstration until corrected. |
| CVFKS | A small case schema and explicit recipient checks can be implemented and inspected independently of the diagnostic model. | For one approved candidate, show relevance retrieval by D1 and different D2 decisions when the recipient has compatible evidence or lacks a critical observation. Preserve the reason and case version. |
| Physical prototype | One low-voltage motor can demonstrate the sensor-to-twin path using common ingestion, with the simulator covering the complete fault set. | Confirm availability of the motor, sensors, power, mounting and protective equipment. Verify channel behavior and synchronization under approved conditions. |
| Presentation and deployment | The research and demonstration depend on stable core screens and a reproducible runtime. The charter assigns cloud deployment, interactive 3D and automated reporting Should Have priority. | Check deployment and 3D effort after core integration. A reproducible local run can protect evaluation continuity if hosting is delayed. Record any deferred charter deliverable. |

The prototype should accommodate data provenance from the first simulator integration. Carry source, incident and measurement context through storage and retrieval so later work can distinguish simulated, replayed and physical evidence. Validate the expected diagnostic features against the actual channels. For example, a vibration sensor that provides only an aggregate reading cannot corroborate a feature requiring finer resolution.

## 3. Research feasibility

Use all six charter fault categories plus healthy episodes in simulation. Design independent source and receiver incidents with matched contexts, misleading near-matches, missing critical metadata and limited local history. Set the evaluation unit to the fault episode. Windows from the same episode or replay family cannot provide independent evidence.

| Feasibility question | Evidence before the main study |
|---|---|
| Can the baseline run consistently? | Run C on a small pilot, check that its prompts and case index are reproducible, and confirm that labels remain outside its inputs. |
| Can sharing and compatibility assessment be isolated? | Run D1 and D2 from the same authorized candidate pool with the same local knowledge, diagnostics and evidence budget. Freeze the scoring policy after development runs. |
| Can applicability and diagnostic correctness be measured independently? | Prepare a receiving-side applicability rubric and separate cause labels. Review case applicability without seeing the D2 decision where practical. Keep an insufficient-evidence category. |
| Is there enough diversity to estimate useful and harmful transfer? | Count distinct episodes and stratify by fault, context and local-history availability. Check for informative near-matches and avoid treating repeated seeds or windows as new evidence. Set test volume after the pilot. |
| Can a run be repeated? | Save configuration versions, exchange snapshot, inputs, outputs, case decisions and diagnostic references. Record stochastic variability where practical. |

Compare C versus D2 for the charter federation hypothesis, C versus D1 for basic sharing and D1 versus D2 for the contribution of the receiving-side policy. Retain A and B as charter baselines. Report root-cause accuracy, useful and harmful paired reversals, and transfer coverage together. If D2 withholds nearly all cases, inspect lost opportunities before attributing the lower harm rate to better selection. Small strata support descriptive findings and examples. A result showing no improvement remains reportable.

The physical trial assesses telemetry integration and records a limited set of approved conditions. Report those observations separately from the simulation benchmark. Findings about industrial reliability, downtime or fleet-wide diagnostic effectiveness require broader field evidence.

## 4. Schedule and critical dependencies

| Charter milestone | Evidence due | Response if evidence is missing |
|---|---|---|
| Week 1, M-001 | Core documents, architecture direction and a common telemetry contract sufficient to connect workstreams. | Resolve the shared interface before independent implementations diverge. |
| Week 3, M-002 | Tenant setup, authentication and machine registration working for the demonstration organizations. | Prioritize tenant ownership and the registration path before dashboard polish. |
| Weeks 4–5, M-003–004 | Simulated telemetry transmission, ingestion, storage, synchronization and basic anomaly detection. | Keep hardware spending pending. Debug the common pipeline in simulation. |
| Week 7, M-005 | Evidence-backed local diagnosis on representative replay incidents, with repeatable runs. | Stabilize the local baseline and narrow document ingestion to reviewed motor material. |
| Week 8, M-006 | Explanation, engineer-approved publication, authorized retrieval and visible D1 and D2 behavior. | Prioritize provenance, authorization and compatibility decisions. Defer optional interface features where needed. |
| Week 10, M-007 | Approved physical integration and recorded telemetry checks. | Continue research runs in simulation. Bring the physical milestone risk to the guide for a decision on recovery or approved scope change. |
| Week 11, M-008 | Held-out comparisons, collected case decisions and paired outcomes. | Record incomplete strata or failed runs. Use descriptive analysis where counts limit inference. |
| Week 12, M-009 | Final demonstration, academic report, evaluation report and manuscript draft. | Disclose outstanding deliverables and evidence limitations. |

Software engineering can build authentication and ingestion while research engineering prepares the case schema, scenario definitions and evaluation rubric. IoT and quality engineering can validate simulated signal behavior and plan the rig before procurement. Align workstreams on machine identity, measurement semantics and case provenance before integrating them. Individual assignments belong in the Work Breakdown Structure.

## 5. Cost feasibility

| Charter category | ₹5,000 scenario | ₹7,500 working plan | ₹10,000 scenario |
|---|---:|---:|---:|
| Hardware | ₹2,250 | ₹3,375 | ₹4,500 |
| AI services | ₹1,000 | ₹1,500 | ₹2,000 |
| Cloud | ₹750 | ₹1,125 | ₹1,500 |
| Documentation and miscellaneous | ₹250 | ₹375 | ₹500 |
| Contingency | ₹750 | ₹1,125 | ₹1,500 |
| **Total** | **₹5,000** | **₹7,500** | **₹10,000** |

Treat contingency as part of each total. At ₹7,500, planned categories account for ₹6,375 and leave ₹1,125 for unforeseen costs. Log actual spending, outstanding commitments and expected remaining costs against the approved total. Publication fees are a separate decision under the charter.

**Hardware estimate.** Before ordering, itemize the motor, controller, temperature, vibration, current and speed measurement, power supply, driver, mounting, wiring and protection. Include shipping and identify equipment already available to borrow before costing purchases. If the rig estimate exceeds its allocation, confirm which items can be reused, review a reallocation with the team and guide where required, and keep adequate protection in the bill of materials.

**AI and hosting estimate.** Use pilot runs to measure calls and usage for each configuration. Project total usage from development runs, planned held-out runs, repeated trials, case indexing and a retry allowance. Estimate hosting from expected runtime, storage and network use. Measure call volume under anomaly-triggered processing. Apply usage limits before the main run and preserve the configuration used for each comparison. Local replay can continue during a hosted outage, provided the team records any capability or model difference and keeps comparisons consistent.

**Cost decision.** Procure only after the simulator gate and once estimated committed costs plus the remaining essential work fit the project budget. If the ₹5,000 scenario depends on borrowed equipment or zero-cost service allowances, treat those as conditions to verify. Optional presentation work is the first candidate for deferral if it competes with hardware or evaluation.

## 6. Operational feasibility and safeguards

- **Engineer oversight.** Record who reviewed the diagnosis and what evidence supports it. Only authorized staff review publication and any intervention. Use approved scenarios and safe operating conditions on the physical rig.
- **Sharing and provenance.** Keep raw telemetry and internal documents private. Review shared summaries for confidential details and verify that recipient-visible evidence references expose only shareable information. Retain enough version history to explain past decisions after a case changes.
- **Continuity.** Save representative seeded replays, local knowledge snapshots and configuration versions for evaluation and demonstration. Exercise local diagnosis with the exchange unavailable and identify the missing external evidence.
- **Team readiness.** Assign responsibilities for the working platform, the experiments and hardware safety before integration. Review schedule, costs and important risks weekly. Record decisions where delivery or academic scope changes.

## 7. Decision gates

| Gate | Proceed when | If delayed or unsuccessful |
|---|---|---|
| Simulation and procurement | Simulated telemetry transmission, ingestion, storage, synchronization and basic anomaly detection work. Sensor requirements and total rig expenditure have been reviewed. | Keep physical purchasing pending and finish integration with replayed data. |
| Exchange demonstration | An engineer can approve and publish a minimized case, authorized retrieval works and private or withdrawn records fail the relevant checks. | Use local diagnosis and simulation while correcting the exchange path. |
| Evaluation freeze | Incident splits, system settings, exchange snapshot, reference labels, scoring criteria and run budget are documented. | Repair leakage or configuration drift before rerunning affected comparisons. |
| Physical demonstration | Approved operating conditions, rig protection and repeatable telemetry are verified. | Retain the simulated demonstration and raise the physical deliverable shortfall for guide review. |

**Decision.** Proceed with simulator-first implementation and an early evaluation pilot. Review hardware spend after the procurement gate, and confirm that the isolated exchange and repeatable paired comparisons work before committing to the final evaluation run. The preliminary assessment supports the proof of concept subject to those checks.

## 8. Document control

| Item | Record |
|---|---|
| Governing inputs | CDT-DOC-001 Project Charter v1.0, particularly §§7, 10–13 and 16–19. |
| Research input | CDT-DOC-002 Problem Statement and Research Gap v1.0, expanded edition. |
| Scope input | CDT-DOC-003 Project Scope v1.0, expanded edition. |
| Revision history | v1.0 · 24 November 2026 · Initial feasibility study. |
| Approval | Team and guide review pending. |
