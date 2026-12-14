# Explainable AI Framework

**CDT-DOC-012 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed framework for team and guide review

## 1. Purpose

A maintenance engineer reviewing a twin should be able to answer four questions. What changed on the machine? Which observations support the suspected cause? What evidence is missing or conflicts with that cause? What should be checked before acting? When an external case was available, the engineer should also be able to see why the receiving twin admitted or withheld it.

The framework explains threshold alerts, anomaly scores, diagnostic hypotheses, recommendations and CVFKS decisions. It uses stored measurements, decision records and source references from CDT-DOC-008 through CDT-DOC-011. Engineer review remains the authority for a confirmed maintenance finding. The framework exposes the evidence and decision logic available to the application. It makes no claim about the model's internal reasoning process.

## 2. Explanation layers

| Layer | What the engineer sees | Source of the explanation |
|---|---|---|
| Observation and quality | Channel, value, unit, observation time, source, validity and freshness. | Immutable observation references, channel profile and twin evidence window. |
| Threshold alert | The condition met, observed value, rule threshold and time window. | Versioned rule and actual inputs. |
| Learned anomaly | Score, triggering threshold, scored features and coverage. Show which feature produced the maximum deviation under the proposed robust detector and whether it was above or below its healthy reference. | Recorded feature values, baseline, detector version and score components. |
| Diagnostic hypothesis | Suspected cause, material observations, supporting or conflicting evidence, plausible alternatives and uncertainty. | Structured diagnostic output linked to authorized evidence. |
| Recommendation | Suggested action, purpose, prerequisites and evidence for the recommendation. | Structured recommendation and the monitored conditions or approved sources that support it. |
| External case assessment | Candidate status, recipient compatibility checks and reason for admission or withholding. Show ranking score and threshold when calculated. | Recorded candidate, case version, target context and versioned D2 policy. |
| Human review | Confirmed, corrected or unresolved finding, reviewer rationale and later outcome where available. | Separate dated engineer decision and its evidence. |

An anomaly score expresses deviation under a detector and a defined baseline. A case applicability score expresses similarity and eligibility under a transfer policy. Present both with their own labels and units or scale. A diagnostic confidence label, if used, should describe evidence sufficiency and explain the uncertainty. Numerical probabilities require calibration and are outside the initial interface.

If development selects Isolation Forest, show its actual score and threshold, the measured feature values and the baseline comparison. Any additional attribution would require separate validation and an explicit description of the method. The prototype can meet traceability requirements through the recorded inputs and outputs.

## 3. Explanation contract and generation

| Record field | Content |
|---|---|
| Context | Tenant, twin, incident and attempt identifiers, observation interval, source or replay classification and selected variant. |
| Claim | Stable identifier, category and text. Categories include observation, anomaly, hypothesis, recommendation and engineer finding. |
| Evidence link | Attempt-scoped evidence ID, stable source version, location or observation window and relationship to the claim. Use supporting, conflicting or contextual relationships. |
| Limitations | Missing or stale channels, incompatible sensor or baseline, weak source evidence, unresolved alternatives and any unavailable stage. |
| Decision data | Detector and baseline versions, threshold or contributing features where available, transfer policy and actual check outcomes. |
| Review | Author, timestamp, disposition, rationale and additional evidence. Preserve the generated finding alongside later reviews. |

1. Build an evidence ledger from the pinned target window, observed anomaly output, eligible local knowledge and any admitted external cases. Preserve evidence types and provenance.
2. For rules, detector scores and applicability checks, generate descriptions directly from the recorded decision inputs and outputs. Keep the reported threshold and comparison consistent with the processing version.
3. For hypotheses and recommendations, require structured claims with allowed evidence IDs or an explicit need for further verification. Separate speculative findings from observed facts.
4. Validate response structure, reference identifiers, versions and current access before presenting results. Remove or downgrade unsupported assertions where the validation can detect them. An engineer or evaluator assesses semantic support using the rubric in §7.
5. Save the explanation and the references used at generation time. If a source becomes inaccessible, preserve the permissible historical decision record and show the access limitation. A new diagnosis uses currently eligible evidence.

A reference can be valid while its content supports a weaker claim. For example, a manual that describes vibration as a symptom supports inspecting related components. It cannot confirm which component failed in the target incident. The explanation should make that difference visible to the engineer.

## 4. Engineer-facing presentation

The investigation summary first shows the observed abnormality, the suspected cause or unresolved status, and the next proposed check. The engineer can then expand three evidence groups.

- **Measurements and anomaly.** Display the relevant time interval, selected signals, expected range or baseline comparison, and any missing or stale values. Link chart markers to the observations where available and provide the same critical status in text.
- **Diagnostic evidence and alternatives.** Show the claim, its supporting and conflicting references, and what is still unknown. Label manual guidance, local cases and shared cases as distinct source types. Show when a recommendation depends on a condition the engineer must verify first.
- **Review and history.** Allow an authorized engineer to confirm, correct or leave the finding unresolved. Capture the reason and supporting evidence. Record intervention and observed outcome independently when available.

If diagnosis generation fails, show that the finding is unavailable and keep the anomaly evidence accessible. If no applicable external case is available, show whether sharing was disabled, the exchange was unavailable, no authorized case was found or D2 withheld the available candidates. Historical citations that no longer resolve should display a permitted status without revealing protected source details.

## 5. CVFKS example and trace

| Scenario | Explanation displayed |
|---|---|
| Recipient has comparable equipment and a measurable feature used by the source case | Show the approved case version, compatible machine and sensor features, comparable operating conditions and score when applicable. Explain that the precedent supports checking the suspected component and identify any local confirmation still needed. |
| Recipient has elevated aggregate vibration but lacks the bearing-specific feature used by the precedent | Show that the symptom matched and the required measurement was unavailable. D2 withholds the case if the missing feature is critical. Local explanations can still consider bearing degradation and rotor imbalance, with the uncertainty visible. |
| Approval or audience is revoked | Exclude the version from current evidence. An authorized history view can display the permitted version identifier and current availability status. |

Store the ordinary relevance order and final admitted set for both D variants. For D2 record each mandatory check, any score computed, the threshold and the decisive reason. For D1 record ordinary relevance and admission, without suggesting that compatibility checks were applied. A withheld case can appear in a permitted assessment trace. Its content is excluded from the diagnostic evidence package. The interface describes which cases entered the package and which claims cite them. A paired change in diagnosis is evidence for comparing policies across incidents. A citation on a single incident provides provenance without establishing causal influence on the model.

## 6. Access, quality and resilience

| Situation | Required behavior |
|---|---|
| An engineer opens an evidence link or export | Enforce tenant and current source access. Resolve the correct version and locator. Return a restricted or unavailable status where appropriate. |
| A model invents a citation or cites a case excluded from its evidence package | Fail reference validation. Retry under the worker policy or retain a reviewable result with unsupported assertions withheld or flagged. |
| A source excerpt contains instructions that conflict with application controls | Treat it as evidence content. Preserve access, review and publication controls. |
| A machine reading is stale or a feature cannot be derived | Mark the limitation, explain how it affects the diagnosis and avoid replacing it with a healthy value. |
| A published case changes during generation | Recheck eligibility before committing the output. Recompute affected findings with currently permitted evidence. |
| A human disagrees with a diagnosis | Preserve both the original finding and the later engineer's decision and evidence. |

Operational logs should retain references, configuration versions and validation outcomes without exposing private source text or prompts to unrelated users. Authorized evaluation artifacts preserve the exact evidence set used for review.

## 7. Evaluation and acceptance

Define material claims before review. These include a stated causal hypothesis, a recommendation and any observation used as a premise for either. Reviewers inspect the cited material with independently recorded incident labels where appropriate. Where feasible, use two reviewers on a shared sample without showing the system variant. Record disagreements and adjudication. The evaluator should rate claim support separately from diagnostic correctness.

| Measure | Operational definition |
|---|---|
| Diagnosis-level traceability | Generated diagnoses with a recorded evidence ledger and reviewable supporting references divided by generated diagnoses. The charter target is 100%. Report failed or unresolved generation separately. |
| Citation validity | References resolving to the intended available source version divided by references checked. Report intentionally restricted historical references separately. |
| Claim support | Material claims supported by the stated evidence divided by material claims reviewed. Include uncited material claims in the denominator. Also report partial support, contradiction and insufficient evidence. |
| Decision fidelity | Displayed thresholds, anomaly contributors and case-check reasons that agree with stored decision records divided by those audited. Verify examples from normal, fault, missing-data and withheld-case paths. |
| Uncertainty disclosure | Reviewed cases with predefined material evidence gaps whose explanations disclose those gaps. Publish the gap categories and sample count. |
| Engineer interpretation | Ask reviewers to identify the anomaly, supporting evidence, unresolved question and next check from representative investigations. Record task success and describe observed difficulties. |
| Comparative behavior | Compare explanation outcomes on the same C, D1 and D2 incidents. Keep evaluation settings fixed and report transfer coverage, harmful reversals and root-cause outcomes alongside explanation measures. |

For claim review, label a proposition **supported** when the cited evidence warrants the claim at its stated specificity, **partially supported** when only part is warranted, **contradicted** when the evidence conflicts with it, or **insufficient evidence** when the cited material cannot establish it. Provide examples to reviewers before scoring. Keep the held-out incident and replay-family split used by the research design. Report counts and denominators, and identify how missing or unresolved outputs were handled.

## 8. Implementation sequence and decisions

1. Render measured observations, rule traces and anomaly components using deterministic test records. Verify timestamps, units and source versions before adding language-model explanations.
2. Connect structured claims and references to the RAG evidence ledger. Test an invented reference, an inaccessible source and a technically valid citation with unrelated content.
3. Integrate D1 and D2 case traces. Test matched context, an unobservable critical feature, no authorized candidate, and withdrawal after an earlier investigation.
4. Walk through an engineer correction and an unresolved finding. Verify audit history and evidence visibility across tenant roles.
5. Pilot the claim review rubric on development incidents. Set the formal review sample size and adjudication rules in the Research Evaluation Framework.

Proposed implementation choices are a structured claim and evidence contract, deterministic display of detector and transfer decisions, and qualitative uncertainty language. Final review thresholds, sample size and any detector-specific attribution beyond recorded score components depend on the selected detector and pilot.

**Traceability** — CDT-DOC-006 FR-06–09, FR-12–15, FR-17 and NFR-08–09. CDT-DOC-007 worker and evidence interfaces. CDT-DOC-008 observation and context records. CDT-DOC-009 structured findings. CDT-DOC-010 anomaly outputs. CDT-DOC-011 retrieval and citation integrity.  
**Revision** — v1.0 · 24 November 2026 · Initial explainable AI framework.  
**Approval** — Team and guide review pending.
