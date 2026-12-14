# Research Methodology

**CDT-DOC-015 · Version 1.0 · 24 November 2026**  
**Study** — Context-Aware Validated Federated Knowledge Sharing for Cognitive Digital Twin Maintenance  
**Owner** — Project team  
**Status** — Proposed protocol for team and guide review. No experimental results are reported.

## 1. Study design

Use a paired, simulation-first experiment to investigate whether a receiving twin can benefit from approved maintenance experience without being misled by an incompatible precedent. Each held-out motor episode is run under the relevant system configurations. The primary research comparison pairs the local cognitive twin, C, with D2, which assesses recipient applicability. A second paired comparison, D1 versus D2, tests the incremental effect of the compatibility and ranking policy when both configurations start with the same authorized candidates.

The experimental unit is an independent target fault episode. A time window, a replay, a second stochastic generation or an additional source case is a repeated observation associated with that episode. Use healthy episodes to assess false alerts. Use one physical motor to verify telemetry and identify measurement limits under approved conditions. Report those observations separately.

## 2. Research questions and hypotheses

| ID | Question | Prespecified comparison and outcome |
|---|---|---|
| RQ1 | Does CVFKS improve root-cause identification relative to equivalent local reasoning? | C versus D2. Primary outcome is the difference in top-ranked root-cause accuracy across paired held-out fault episodes. |
| RQ2 | Can recipient applicability assessment reduce harmful use of shared cases? | D1 versus D2. Compare harmful reversals against C, with misleading near-matches as a prespecified subgroup. Report useful reversals and coverage alongside harm. |
| RQ3 | What does basic case sharing contribute? | C versus D1. Estimate the gains and losses when approved cases enter by ordinary relevance. |
| RQ4 | Under which contexts does transfer help or fail? | Examine cold-start history, critical feature availability and operating-context match. Report subgroup counts and limitations. |
| RQ5 | Are the decisions inspectable? | Assess applicability judgements, actual evidence admitted, trace integrity and support for material diagnostic claims. |

For RQ1, the charter hypothesis is operationalized as no improvement versus a positive paired difference in accuracy. Also report any observed decline and its uncertainty. For RQ2, the expected result is fewer harmful reversals under D2 on misleading near-matches. No benefit is assumed. The team should agree before evaluation whether RQ2 will support formal inference or remain a descriptive method comparison, based on pilot-informed sample planning. Record the plan before held-out outcomes are examined.

## 3. Experimental configurations and controls

| System | Configuration | Role in the study |
|---|---|---|
| A | Threshold monitoring | Compare alert-level behavior where it produces eligible outputs. |
| B | A plus ML anomaly detection and local retrieval | Assess the added detector and retrieval where outputs are comparable. |
| C | B plus multi-agent diagnostic reasoning and explanation, with local evidence | Reference for diagnosis and for gains or losses under federation. |
| D1 | C plus authorized source-validated external cases by ordinary relevance | Basic sharing comparator. |
| D2 | Same initial case pool as D1, with recipient checks, applicability ranking and withholding | Full CVFKS selection policy. |

Fix target observations, baseline, local history, model version, prompts, generation parameters and local evidence allocation across C, D1 and D2. Give D1 and D2 equal maximum external evidence allocations. D2 can leave capacity unused. Save the common ordered candidate pool before recipient checks and the evidence actually presented to each variant. Both D variants enforce source validation, authorization, audience and lifecycle checks. Only D2 applies the recipient selection policy.

Treat each run as an independent session with frozen state. Disable cross-run learning, outcome writes to retrieval and any reuse of earlier variant responses. Where practical, vary execution order across episodes to reduce service-order effects and record actual order. If repeated generations are needed, choose matched settings and a declared aggregation rule before the main experiment. Keep calls from the same episode clustered in analysis.

## 4. Episode construction and split

Use the charter's three tenant contexts and six simulated fault categories. Separate source cases from recipient episodes so the experiment tests analogical reuse. Each intended case has its own observed features, operating envelope, evidence and reviewed source outcome. The source outcome and receiving label are independently attributable to their respective incidents.

| Condition | Construction and purpose |
|---|---|
| Compatible precedent | Source and recipient have comparable component, observable signature and operating regime. Test useful transfer where the diagnosis can benefit from the precedent. |
| Misleading near-match | Source and target share a symptom, such as elevated vibration, but a relevant component, feature or operating condition differs. Include distinct plausible causes. |
| Missing critical evidence | Simulate a recipient profile with insufficient measurement capability or coverage. Check whether D2 withholds and how that affects diagnosis. |
| Cold start | Provide a small or empty local case history, defined before execution. Keep the same history for all variants within that condition. |
| No eligible or usable precedent | Expose a controlled empty pool or cases that all fail selection. Verify local fallback and distinguish it from a service failure. |
| Healthy and sensor quality controls | Include normal load changes, healthy transients, dropout and invalid samples. Score quality alerts and mechanical anomaly outputs under declared rules. |

Vary load, speed, noise, severity and sensor profile where they are meaningful. Include overheating, overload, imbalance, bearing degradation, sensor malfunction and stall. Plan coverage across conditions without requiring every possible combination. Record the number of independent episodes per condition, fault and tenant. A cohort with multiple conditions can appear in several subgroup summaries. Preserve one observation per episode for the overall primary metric.

1. Create training, development and held-out manifests before fitting, tuning or indexing. Assign a parent identifier for correlated scenario templates, incident windows and replay families. Keep those families together across splits.
2. Fit healthy baselines and any preprocessing on allowed training windows. Select detector settings, feature definitions, retrieval parameters and D2 scoring on development episodes.
3. Build the knowledge store from approved documents and eligible source experiences. Exclude held-out target episodes, alternate windows and their later maintenance outcomes. Keep evaluator labels, filenames or metadata that reveal the answer outside diagnostic paths.
4. Review overlap between source precedents and held-out targets. Valid transfer can use shared symptoms and comparable conditions. It requires a distinct target incident and independent target evidence.
5. Freeze the episode split, corpus, exchange snapshot, versioned policy and evaluation plan before formal runs. Record any later deviations, their reason and affected episodes.

## 5. Reference standards and review

| Judgement | Source and procedure |
|---|---|
| Target cause and anomaly interval | Evaluator-controlled scenario manifest identifies the injected fault and onset and end. Check that the observed timeline reflects the intended injection before admitting the episode to formal scoring. |
| Case applicability | Review the source evidence and pre-diagnosis target context against a written rubric. Label applicable, incompatible or insufficient evidence and record the grounds. Shared symptoms alone are insufficient. |
| Evidence support | Inspect each material observation, diagnosis or recommendation against its cited content. Record supported, partially supported, contradicted or insufficient evidence as defined in CDT-DOC-012. |
| Physical observation | Record actual channels, conditions, provenance, timing and the limitations of any independent reference. Restrict conclusions to what was observed. |

Where feasible, have two reviewers independently assess an overlapping sample without seeing system variant or selection outcome. Agree on examples during development. Preserve initial labels, disagreement counts and adjudication. A confirmed simulation cause is the evaluator's reference. It does not make the cause observable to the receiving twin if the available channels cannot distinguish it.

## 6. Execution and analysis

1. Run a development pilot across representative healthy and fault conditions. Verify label isolation, alert matching, shared candidate parity, human review and worker recovery. Use pilot counts and variability to plan the number of independent episodes and repetitions. Document the effect size of interest and expected number of discordant pairs if planning formal inference.
2. Freeze conditions, including a fixed evidence allocation, variant definitions, reviewer guidance, outage handling, exclusion criteria and the main analysis. Archive configuration and a manifest of documents and case revisions.
3. Run each episode under the relevant configurations. Save the raw output, status, versions, evidence and candidate decisions. Validate pool parity before comparing D1 and D2.
4. Score using the independent labels. For the primary diagnostic outcome, count an unresolved model diagnosis as incorrect and report it separately. Define treatment of execution failures and technical exclusions in advance. Preserve all scheduled attempts in a flow count, and show how exclusions affect the conclusion.
5. Report counts, denominators and paired differences. Review avoided losses and missed useful transfers. Show why the two policies differed where the recorded evidence permits that inference.

### 6.1 Primary and supporting measures

Let N be the number of eligible paired target fault episodes for the relevant contrast. A gain under a D variant is a C-incorrect episode that becomes correct. A loss is a C-correct episode that becomes incorrect or unresolved. Report gains/N and losses/N separately. The accuracy difference against C equals (gains − losses)/N under the same scoring and denominator. For D1 versus D2, compare outcomes on the intersection of evaluable C, D1 and D2 episodes so both harm rates use the same C reference.

| Measure | Reporting method |
|---|---|
| Top-ranked root-cause accuracy | Correct top-ranked cause / scored fault episodes. Freeze the cause taxonomy and synonym mapping. Count unresolved cases separately. |
| Harm, benefit and coverage | Report paired changes against C and the fraction of incidents with any admitted external case. Review episodes where D2 avoided a loss and where it rejected a case that helped D1. |
| Applicable admissions and mismatch rejection | Report applicable admitted cases / all admitted cases and incompatible withheld cases / independently labelled incompatible candidates. Show the insufficient-evidence category and flag undefined ratios when denominators are zero. |
| Anomaly performance | Use prespecified episode matching and count true, false and missed alerts. Report F1, healthy false alerts and delay, with FLT-005 handling defined in advance. |
| Explanation and review | Report provenance coverage and semantic claim support separately. Include representative correct, misleading and unresolved outputs. |
| Operational outcomes | Report diagnosis time, failed runs, model use, tenant isolation and software telemetry latency under stated conditions. |

Report paired contingency counts and uncertainty. If the independent episode count and planning support formal comparison of two binary outcomes, use an appropriate paired test such as exact McNemar for the primary contrast and state its assumptions. Where episodes cluster by underlying template, use the cluster in uncertainty estimation or limit claims to descriptive comparisons. Give effect estimates and interval procedures even when formal significance testing is unsuitable. Document all subgroup analyses and distinguish planned analyses from exploratory ones.

## 7. Validity, ethics and reproducibility

| Threat | Control and remaining limitation |
|---|---|
| Simulator assumptions favor D2 | Include ambiguous and misleading near-matches, missing fields and varied operating conditions. Performance still depends on how the simulator represents faults. |
| Output changes due to unrelated settings | Freeze local context, model, evidence and preprocessing. Record actual differences and affected runs. |
| Case approval is mistaken or outcome is confounded | Record inspection evidence, intervention and source uncertainty. Review problematic cases. Approval establishes a documented source judgement. |
| Leakage or duplicate evidence | Split by incident family and verify the index manifest and prompts. Track versioned source and target records. |
| Reviewer disagreement | Use independent review on an overlapping sample, written rules and preserved adjudication. Report uncertainty where available evidence is weak. |
| Sparse sample and limited field exposure | Report subgroup denominators, limitations and descriptive results. One motor trial cannot establish fleet or cross-company performance. |
| Privacy and physical safety | Use approved or synthetic materials. Restrict exchange to minimized authorized case summaries. Conduct physical trials only under the approved operating envelope and supervision. |

Archive the scenario and split manifests, configuration versions, detector artifacts, candidate pools, outcome records, audit references and scoring procedure. Preserve protected material in authorized storage. Reproduce a representative run from the manifest during handover. Record null, adverse and inconclusive findings alongside successes. Claims about industrial reliability, cost savings or reduced downtime require field studies.

## 8. Decisions before formal evaluation

The Research Evaluation Framework will settle independent episode counts, stratum targets, sample limitations, alert match windows, technical-failure scoring, any exact tests and interval methods, inter-reviewer procedures and the report layout. Use development data to confirm the final CVFKS threshold, compatibility rubric and candidate caps. Approve physical conditions through CDT-DOC-014. Record protocol approval and the freeze date before accessing held-out outcomes.

**Traceability** — Project Charter research and evaluation provisions. CDT-DOC-002 problem, gaps and comparisons. CDT-DOC-003 project scope. CDT-DOC-006 FR-13–16 and NFR-05–09. CDT-DOC-010 through CDT-DOC-014 detector, evidence, explanation, exchange and hardware designs.  
**Revision** — v1.0 · 24 November 2026 · Initial research methodology.  
**Approval** — Team and guide review pending.
