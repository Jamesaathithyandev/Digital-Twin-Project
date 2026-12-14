# Research Evaluation Framework

**CDT-DOC-016 · Version 1.0 · 24 November 2026**  
**Study** — Context-Aware Validated Federated Knowledge Sharing for Cognitive Digital Twin Maintenance  
**Owner** — Project team  
**Status** — Proposed scoring and reporting plan for team and guide review

## 1. Evaluation decisions

The primary outcome is the paired difference in top-ranked root-cause accuracy for C versus D2 on eligible held-out simulated fault episodes. C versus D1 estimates the effect of basic sharing. D1 versus D2 evaluates the recipient applicability policy using the same opening candidate pool. For the method comparison, report harmful reversals against C both overall and for the prespecified misleading near-match subgroup. Report coverage and useful reversals alongside harm.

System A contributes threshold monitoring results. B adds ML detection and local retrieval. Score root-cause outcomes only for configurations that produce a ranked cause. Score A and the frozen ML detector on the same observation streams where applicable. Report the physical motor as a separate integration assessment.

## 2. Proposed sample and allocation

Use independent target episodes as the denominator. Repeated windows, replays and model calls do not add independent episodes. Share no parent episode or replay family across training, development and held-out splits. Record any shared scenario template across independent held-out episodes and use that grouping when assessing uncertainty.

| Phase | Proposed starting allocation | Use |
|---|---|---|
| Training and source knowledge | Reviewed healthy training data and distinct approved source cases. Final counts depend on profile coverage. | Fit healthy baselines and build the knowledge and shared case manifests. |
| Development pilot | 18 fault episodes, three per charter fault, and six healthy episodes. | Check observability, run cost, matching, rubric and D1/D2 parity. Choose thresholds and evaluate feasibility. |
| Held-out fault cohort | 60 target episodes, ten per charter fault. Within each fault aim for four compatible precedents, four misleading near-matches and two unavailable or insufficient-evidence conditions. | Primary accuracy and method comparisons. The last condition can include no eligible case or missing critical metadata. |
| Held-out healthy cohort | 18 healthy episodes including steady and changing loads. | False alerts, latency under normal operation and normal-context checks. |
| Physical integration | One approved rig with repeated normal trials under documented conditions. | Channel, source isolation, timing and twin synchronization evidence. |

Treat these allocations as planning targets. The pilot may justify revision before the freeze. Balance episodes across the three tenants where feasible and assign sparse local history to approximately half of each held-out fault stratum. Define sparse history as zero or a fixed small count of eligible local experiences before the target incident. Use the same local history for that incident across variants. Schedule at least 180 primary diagnostic runs for 60 episodes under C, D1 and D2 before retries or repeated generations. Use pilot duration and model usage to check the budget. Record actual episode counts and subgroup denominators. This allocation provides structured coverage. Detectable effect size and precision depend on independent clusters and the number of discordant pairs.

## 3. Freeze checklist and scoring inputs

- Approve the episode manifest, case manifest, parent-family split, cohort definitions, run budget and planned sample size before examining held-out outputs.
- Pin scorer, detector, thresholds, profile, baseline, local knowledge, exchange snapshot, CVFKS policy, evidence limits, model and prompt versions. Snapshot the ordinary candidate order before applying D2.
- Define a shared cause taxonomy, accepted aliases and the eligible alert types for each scenario. Record expected evidence limitations separately from the injected fault.
- Specify the retry cap and technical exclusion rules. Proposed starting policy is one retry for a transient failure under the same settings, retaining both attempts. Use one completed output per variant and episode as the main score.
- Verify label isolation in model inputs, corpus, candidate metadata and replay filenames. Ground truth remains evaluator-controlled.
- Record approvals, freeze date, planned contrasts, interval method and review sample. If a later defect requires correction, log the change and affected runs and label any reanalysis.

## 4. Diagnostic and transfer scoring

| Outcome | Scoring rule |
|---|---|
| Correct cause | Top-ranked output matches the frozen reference cause or an approved alias. A list without a designated leading cause counts as unresolved. |
| Incorrect cause | Top-ranked output differs from the reference. A supporting mention lower in the ranking does not change the score. |
| Diagnostic abstention | An explicit unresolved output is valid system behavior and counts as incorrect for root-cause accuracy. Report it separately. |
| Technical failure | When a scheduled valid run still fails after the bounded retry, count no correct diagnosis in the main delivery-oriented score and flag it as a technical failure. Report a sensitivity analysis restricted to completed comparable pairs. |
| Invalid episode or protocol deviation | Exclude a documented corrupted input, invalid reference or irreconcilable configuration mismatch under the frozen eligibility rule. For an affected contrast remove the entire pair or triplet. Report all exclusions and show coverage of planned episodes. |
| No useful external evidence | Record locally completed fallback as a valid diagnostic result. Separate policy withholding, empty pool and service failure in the trace. An allegedly paired D1/D2 comparison requires verified pool parity. |

For a D variant, use the same eligible C and D episodes to count changes. A useful reversal is C incorrect or unresolved and D correct. A harmful reversal is C correct and D incorrect or unresolved. Treat terminal technical failures as non-correct in the main analysis and report them explicitly as operational losses where applicable. Use completed comparable runs as a sensitivity check for evidence-specific harm. Assess D1 and D2 reversal rates against C on the same eligible triplets when comparing the two rates.

| Metric | Numerator / denominator |
|---|---|
| Accuracy | Correct top-ranked diagnoses / eligible fault episodes in the contrast. |
| Useful or harmful reversal rate | The respective reversal count / eligible paired fault episodes. |
| Net accuracy change | (Useful reversals − harmful reversals) / eligible paired episodes. Report in percentage points. |
| Transfer coverage | Episodes with at least one admitted external case / eligible episodes for the D variant. |
| Admission precision | Independently judged applicable admitted cases / all admitted cases. Report insufficient-evidence and unreviewed counts. If review is incomplete, label the observed applicable fraction as a lower bound and also report results within the reviewed set. |
| Mismatch rejection | Labelled incompatible candidates withheld / all labelled incompatible candidates. On D1, describe the corresponding non-admission rate and reasons. |
| Applicability review completeness | Candidates with independently recorded applicability judgements / candidates selected for review. |

Report undefined when the denominator is zero. Keep missing critical context, below-threshold, capacity omission and access failure distinct. A capacity omission can be counted as non-admission and should be separated from an incompatibility rejection in the reason breakdown.

**Worked example.** Across 20 eligible pairs, C and D2 are both correct on 9, D2 corrects 5 C errors, D2 loses 2 C-correct outcomes, and both are incorrect on 4. C accuracy is 11/20 or 55%. D2 accuracy is 14/20 or 70%. The useful rate is 25%, the harmful rate is 10% and the paired change is +15 percentage points. This example illustrates the arithmetic.

## 5. Alert, explanation and operational scoring

| Measure | Proposed rule |
|---|---|
| Episode detection | Collapse alert windows into alert episodes using the frozen trigger and clear policy. Within a machine and run, match each alert confirmation to at most one eligible reference interval. Require confirmation at or after reference onset, and by fault end plus 10 seconds in the initial simulator pilot. Match in confirmation order to the earliest eligible unmatched reference. Freeze the tolerance after pilot review. |
| Precision, recall and F1 | Matched alerts are TP. Unmatched alerts are FP. Unmatched eligible reference events are FN, including those with unscored intervals in the primary detector summary. Report coverage separately. F1 is 2TP / (2TP + FP + FN). |
| FLT-005 | Report sensor quality detection separately from mechanical anomaly detection. Provide an all-category summary only with a declared mapping from eligible quality and machinery alert types to their corresponding reference events. |
| Healthy false alerts and detection delay | Report unmatched eligible alerts per healthy monitored hour. For matched faults, report alert confirmation time minus reference onset. Report missed faults alongside delay. |
| Traceability | Count generated diagnoses with a versioned evidence ledger and inspectable evidence links over all generated diagnoses. Report generation failures separately. |
| Claim support | Rate material claims as supported, partially supported, contradicted or insufficient. Report supported claims over reviewed material claims, including uncited claims in the review. Separately count resolvable citations and verify rule and case decision displays against stored records. |
| Telemetry latency | Measure from API receipt to presentation of the corresponding twin update under declared normal load, cadence and refresh settings. Report median, 95th percentile and fraction within three seconds. Proposed acceptance is a 95th percentile at or below three seconds, for approval before freeze. Record samples with missing display updates separately and count them as missing the three-second target. |
| Diagnosis time and usage | Measure from eligible investigation job creation to reviewable result. Report median, tail latency, retries, failures and model usage by variant. |
| Tenant isolation | Run the defined permitted and denied access checks, including cached withdrawal and citation resolution. The charter target is all defined access-control tests passing. |

The charter's preliminary held-out targets are anomaly F1 of at least 0.90 and root-cause accuracy of at least 80%. Identify precisely which configuration and cohort each value describes. Charter traceability target is 100%. Federation effectiveness remains an empirical comparison. Record target shortfalls and retain interpretable results.

## 6. Review and statistical analysis

Have a reviewer label applicability from approved source evidence and pre-diagnosis recipient context without seeing the variant's decision. Use applicable, incompatible or insufficient evidence. For explanation review, use the CDT-DOC-012 claim rubric. Where feasible, double-review a prespecified overlapping sample of at least 20% of reviewed records, distributed across conditions. Preserve original ratings, raw agreement counts, adjudication and the final labels. If only one reviewer is available, record that limitation.

For RQ1, report a paired 2 × 2 table, absolute accuracy difference and an illustrative planning choice of a 95% paired bootstrap interval, resampling whole independent episodes and retaining paired outputs. If episodes share generating families, resample whole families with their episodes. Use descriptive summaries when too few independent units make uncertainty estimates unstable. Record the bootstrap seed and number of resamples if used. An optional exact McNemar test is appropriate for the primary contrast if the sample plan supports independent pairs. Use a two-sided test to capture degradation as well as improvement, and assess the sign and magnitude against the hypothesis. Confirm inferential choices before freeze. Report planned secondary and subgroup comparisons as descriptive by default. Any exploratory analysis should be identified in the report.

Show raw gains and losses alongside net effect. A method can improve average accuracy and still produce harmful reversals. If D2 reduces harm while broadly withholding cases, report coverage and useful reversals in the same table. Inspect selected avoided losses, missed useful transfers and failures under all variants to explain observed limits. A single comparison does not isolate the contributions of individual D2 checks.

## 7. Run records and reporting templates

### 7.1 Minimum per-run record

Store episode ID, parent family, split, tenant context, cohort tags, variant, observation and profile versions, baseline and model versions, index and exchange snapshot, ordered D candidates where applicable, admitted case IDs, decision reasons, output cause, status, evidence links, latency and usage. Store evaluator reference and score in a separate evaluator-controlled record joined by episode and run ID. Record exclusion reason and retry history. Restrict export access to approved evaluation participants.

### 7.2 Main result table

| Contrast | Planned | Eligible pairs | Both correct | Improved | Worsened | Both incorrect | Change in accuracy | Interval or limitation |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| C → D2 | — | — | — | — | — | — | — | — |
| C → D1 | — | — | — | — | — | — | — | — |
| D1 → D2 | — | — | — | — | — | — | — | — |

Report separately the common-triplet harm comparison against C, per-fault outcomes, planned subgroup counts, admission coverage and technical failures. Include a flow table from scheduled episodes to completed, technically failed and excluded outputs. Summarize hardware trials, tenant and withdrawal checks, and scope limitations in distinct parts of the final study report.

### 7.3 Release evidence

1. Reproduce a representative held-out run from archived inputs, configuration and case snapshot.
2. Verify the common candidate pool and pinned local evidence for compared D episodes.
3. Recalculate a paired table and alert metric independently from stored outcomes.
4. Review evidence references and withdrawal behavior under current access.
5. Record threshold outcomes, missing evidence, protocol deviations and limitations before handover.

## 8. Document control

**Inputs** — Project Charter v1.0 and CDT-DOC-002, 006 and 010–015.  
**Proposed defaults** — Sample allocation, sparse-history treatment, retry rule, alert tolerance, reviewer overlap and latency acceptance statistic require pilot confirmation and approval before held-out scoring.  
**Revision** — v1.0 · 24 November 2026 · Initial research evaluation framework.  
**Approval** — Team and guide review pending.
