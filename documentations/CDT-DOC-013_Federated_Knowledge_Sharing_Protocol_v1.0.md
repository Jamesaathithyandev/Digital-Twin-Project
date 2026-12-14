# Federated Knowledge Sharing Protocol

**CDT-DOC-013 · Version 1.0 · 24 November 2026**  
**Method** — Context-Aware Validated Federated Knowledge Sharing (CVFKS)  
**Owner** — Project team  
**Status** — Proposed protocol for team and guide review

## 1. Purpose and authority

CVFKS lets a twin consider verified experience from another organization without opening that organization's private maintenance store. The source engineer validates the original finding. An authorized publisher approves the exact shareable version and recipient audience. The receiving twin assesses whether the case's evidence applies to its current observations. A receiving engineer remains responsible for confirming the local diagnosis.

The proof of concept uses a centralized exchange with tenant-scoped stores as defined in CDT-DOC-007. Agents consume approved summaries through the exchange and cannot grant access, approve cases or override mandatory checks. Authorizations, lifecycle checks and suitability decisions are application operations. The protocol uses case exchange. Collaborative model training is outside the scope.

## 2. Records and disclosure

| Record | Required fields and purpose |
|---|---|
| Private source case | Owning tenant and source incident, original hypothesis, engineer finding and rationale, machine and sensor profile, operating conditions, observed fault signature, actions, observed outcome, evidence and timestamps. |
| Publication preview | Exact minimized payload, intended audience, source revision, proposed schema version and content digest. Bind approval to this representation. |
| Shared case version | Stable case ID, immutable version ID, schema version, approved provenance, generalized machine and component information, measurement and feature definitions, operating envelope, confirmed cause, action, outcome, evidence quality and applicability constraints. Store approval, current status and audience in the authoritative exchange record. |
| Recipient context | Target incident and context version, generalized machine and component attributes, sensor capabilities, source and regime, valid observed features, units and known evidence gaps. Use information available before the outcome is known. |
| Access and transfer decision | Permitted case identifier and version, recipient and incident scope, initial rank, policy version, mandatory checks, score when computed, disposition, reason and time. |
| Evaluation manifest | Variant and run ID, episode and split, exchange snapshot ID, common candidate list, evidence budgets, retrieval settings, policy and diagnostic settings. Reference labels remain evaluator-controlled. |

The shared payload uses an explicit field allowlist. Exclude unrestricted raw telemetry, internal document links, personal information, private identifiers and secrets. Check sanitized evidence references from the recipient's viewpoint before publication. Preserve only the source provenance approved for disclosure, such as a stable exchange alias and a case version. Treat a missing optional attribute as unknown. If minimizing a record removes a critical feature definition or the evidence needed to interpret it, D2 withholds that precedent for recipients for whom the field is required.

## 3. Publication, retrieval and withdrawal

1. **Validate the source.** An authorized engineer confirms or corrects the cause and records evidence, action and outcome. An unresolved finding remains ineligible for publication. Where a repair outcome is unknown, preserve that state explicitly and withhold any claim of verified repair success.
2. **Prepare and preview.** Derive an allowlisted summary from the validated source revision. Verify field values, references, applicability constraints and recipient audience. Show the exact payload to the source publisher.
3. **Commit publication.** Recheck capability, validation, audience and preview digest on commit. A changed payload, source revision or audience requires another preview and approval. Store the immutable version and authorization together. Repeated requests for the same approved operation return the same result. A conflicting revision yields a conflict for review.
4. **Search and resolve.** Authorize the effective tenant, current version and active audience before returning candidate content, including through caches, exports and evidence links. Use the database as the source of truth. An audience denial yields no case content or private metadata.
5. **Supersede or withdraw.** Publish an approved replacement and retire its predecessor in a single lifecycle transition. Withdrawal excludes the version from new retrieval once the change commits. Recheck eligibility before model handoff and before committing a new finding. If eligibility changed while generating, discard the affected result and retry using currently eligible evidence. Historical findings retain permitted version identifiers. Resolve their content under current access rules.
6. **Audit.** Record source review, preview and approval, publication, withdrawal, relevant access denials and recipient dispositions. Use tenant-scoped log access and limit logged content to what the audit needs.

A validated local case can remain private. The shared lifecycle is proposed → published → withdrawn or superseded. Version retirement and audit history are distinct from deletion and retention. Frozen research snapshots are available only within a controlled evaluation workflow and remain subject to governing access and retention rules. Change the experiment manifest or record the affected run if a snapshot can no longer be used.

## 4. Common candidate retrieval and variant behavior

Retrieve candidates by ordinary relevance over authorized, active and source-validated versions. Construct the query from observed symptoms, available features and operating context. Use a stable ranking order with case version ID as the final tie-breaker. Capture the ordered candidate IDs before applying recipient-side selection. C has local evidence only. D1 takes candidates by relevance up to the external evidence limit. D2 receives the same initial pool and applies §5.

Keep the local evidence allocation fixed across C, D1 and D2 and the maximum external allowance equal across D1 and D2. D2 may pass fewer cases to diagnosis. Leave unused external capacity unfilled in the paired experiment. Record initial counts, admitted counts and the reason for local fallback. Start the pilot with up to three admitted shared cases, as proposed in CDT-DOC-011. Set the initial pool cap independently on development data. Freeze both caps before testing.

## 5. D2 recipient compatibility and ranking

### 5.1 Mandatory conditions

Apply eligibility before inspecting diagnostic applicability. A failure of any mandatory check withholds the case before scoring. A source case declares critical feature requirements and meaningful operating limits using a reviewed applicability profile. Apply the versioned policy to determine when those conditions are required.

| Check | Pass condition | Illustrative withholding reason |
|---|---|---|
| Component and machine support | Required component is present and the target falls within any mandatory machine or component restrictions. | Required component absent or presence unknown. |
| Measurement semantics | Critical quantities, features, units and observation windows are compatible or have a documented conversion. | Aggregate vibration cannot supply the required frequency feature. |
| Target evidence availability | Critical measurements are available, valid and adequate for comparison under the target profile. | Stale channel, insufficient coverage or missing critical observation. |
| Mandatory operating scope | Known operating mode, speed or load satisfies the source's declared hard applicability constraints. | Out-of-scope load regime or unknown value required by the restriction. |
| Protocol and source constraints | Required schema and evidence metadata are interpretable, with no disqualifying source limitation. | Unsupported schema or critical applicability field missing. |

Do not infer absence from an incomplete inventory. Preserve distinct reasons for known incompatibility and unknown critical data. Log all applicable failed checks when permitted. A user-facing explanation should identify the decisive condition in plain language.

### 5.2 Candidate score

For eligible cases use **S = wM × M + wF × F + wO × O + wE × E**, with each component in [0, 1] and weights summing to one. Pilot an equal-weight reference. Admit when the score meets the configured threshold and capacity remains. Sort descending by S, then ordinary relevance, then stable case version ID. Record a below-threshold case separately from a case omitted because of capacity. Interpret S as a ranking measure under the policy.

| Component | Proposed pilot calculation |
|---|---|
| M · Machine compatibility | Weighted agreement over defined machine and component attributes, based on reviewed equivalences. Exact or accepted equivalent matches receive full credit. Lesser compatibility uses explicit rubric values. |
| F · Fault-signature similarity | For comparable numeric features, use max(0, 1 − absolute source-to-target difference / feature tolerance). Use documented categorical matching for qualitative features. Combine via fixed feature weights. Tolerances come from development data and engineering review. |
| O · Operating-condition agreement | Compare mode, load and speed using fixed compatible ranges or documented tolerances. For continuous point-to-envelope checks, assign full credit inside the soft reference envelope and reduce credit with distance outside it. Hard restrictions are evaluated first. |
| E · Source evidence quality | Apply a reviewed rubric covering supporting diagnosis evidence, intervention and outcome specificity. For example, full credit can require direct supporting observations and a documented outcome. A plausible origin with confounded intervention gets less credit under the rubric. |

For optional values missing on either side, record unknown and give that comparison zero credit under the proposed pilot rule. Keep the predeclared denominator and weights so missing fields cannot inflate the score. If a component is genuinely inapplicable to an entire profile, define and version a separate profile before running comparisons. Use only development incidents to choose thresholds, weights, tolerances and profiles. Preserve the equal-weight reference and rationale for changes. Lock the configuration before held-out runs.

### 5.3 Worked example

One authorized source case documents bearing degradation under steady load and cites a vibration feature that its inspection corroborated. Both D1 and D2 receive it as the top ordinary relevance match for two hypothetical recipients.

| Recipient | D1 outcome | D2 outcome |
|---|---|---|
| Motor B with compatible operating conditions and a comparable measured feature | Includes the case under ordinary relevance if evidence capacity permits. | Mandatory checks pass. Illustrative components M = 1.00, F = 0.80, O = 0.85 and E = 0.95 yield S = 0.90 under equal weights. At an illustrative threshold of 0.75, admit as supporting evidence. |
| Motor C with aggregate vibration and no way to observe the critical feature | May include the same case based on symptom similarity. | Withhold before scoring and record critical feature unavailable. Continue locally, where bearing degradation and rotor imbalance may both remain plausible. |

The values in this example demonstrate the calculation. Set actual policy parameters through the pilot. Admission gives the diagnostic stage permission to consider the precedent. The engineer reviews the receiving observations before confirming a cause.

## 6. Outcomes and failure handling

| Condition | Protocol outcome |
|---|---|
| No authorized or active candidates exist | Continue locally and record an empty eligible pool. |
| Exchange is unavailable | Continue locally where possible and identify the service limitation. Treat the run as degraded during formal evaluation. |
| All D2 candidates fail checks, scoring or capacity | Keep the decision trace and use the local evidence package. |
| An external citation resolves to an ineligible version | Suppress the content under current scope. Recompute a new affected finding with eligible evidence. |
| Publication or withdrawal is retried | Return the existing outcome for an identical logical request. Avoid duplicate active versions and audit transitions. |
| Compatibility configuration is missing or invalid | Disable D2 external admission for the affected run. Record why and surface the operational limitation. |

## 7. Verification and research reporting

- Test cross-tenant private denial, authorized shared retrieval, denied audience changes, draft exclusion and withdrawn versions with caches populated. Verify that source-internal links cannot be opened through a shared reference.
- Test changed previews, concurrent replacement and duplicate requests. Verify one authoritative eligibility outcome per committed transition and a consistent audit history.
- Exercise a known incompatibility, unknown critical metadata, optional gaps, equal ranking scores, capacity limits and out-of-range values. Verify that a high relevance score cannot override a mandatory criterion.
- Replay C, D1 and D2 on independent held-out episodes with fixed local evidence, versions and budgets and a common D candidate pool. Record useful and harmful diagnostic reversals versus C, applicable admissions, incompatible withholding and transfer coverage. Count missed useful cases alongside avoided harm.
- Have reviewers assess applicability from source and target evidence without seeing the variant decision where feasible. Keep those labels and target outcomes outside retrieval and scoring inputs. Freeze cohort definitions, abstention handling and reporting rules in the Research Evaluation Framework.

## 8. Open decisions and document control

Team and guide review should confirm publication authority, audience rules, retention and allowed provenance before enabling exchange. The development pilot should establish the actual feature definitions, tolerances, weights, threshold, candidate caps and evidence-quality rubric. The equal-weight reference, optional-missing rule and candidate ordering are proposed implementation defaults.

**Traceability** — CDT-DOC-002 CVFKS and D variants. CDT-DOC-006 FR-11–15, FR-17–18 and NFR-01–03, NFR-08–09. CDT-DOC-007 exchange and storage. CDT-DOC-008 recipient context. CDT-DOC-009 worker orchestration. CDT-DOC-011 retrieval. CDT-DOC-012 explanation and evidence review.  
**Revision** — v1.0 · 24 November 2026 · Initial knowledge sharing protocol.  
**Approval** — Team and guide review pending.
