# Multi-Agent Architecture

**CDT-DOC-009 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed design for team and guide review

## 1. Architecture decision

Use a bounded, orchestrated workflow inside the Python background worker proposed in CDT-DOC-007. Each stage has an explicit input, output and failure outcome. Monitoring, access enforcement, case eligibility, compatibility rules and evidence reference checks use application code. Language-model stages interpret authorized evidence, propose hypotheses and formulate recommendations for human review. Several stages may share a model endpoint. The proposal allows a combined diagnosis and recommendation call if the pilot shows that it preserves both output contracts and evidence attribution.

Telemetry ingestion, twin projection and display remain independent of diagnostic jobs. The worker receives a fixed evidence window from the twin and writes a reviewable investigation. It has no authority to actuate a motor, confirm a local cause, activate a baseline or publish a case. The product continues to support simulation and hardware through the same worker contract, with source provenance retained.

## 2. Agent and application responsibilities

| Role | Implementation boundary | Input | Output and limits |
|---|---|---|---|
| Monitoring | Application module on the telemetry and twin path | Current channel state, freshness, quality and profile | Available observations and quality issues. Never substitutes a stale reading for a fresh one. |
| Anomaly detection | Threshold and ML modules | Evidence window and pinned baseline | Threshold flags and ML anomaly scores where enabled, with affected channels and evidence references. A score does not establish a root cause. |
| Knowledge retrieval | Scoped retrieval service | Tenant, machine context and observed symptoms | Local document excerpts and validated cases. For System D, obtain authorized exchange candidates and apply the configured selection mode. |
| Diagnostic reasoning | Model-assisted stage | Immutable evidence package and permitted excerpts | Supported hypotheses, observations for and against each hypothesis, missing measurements, uncertainty and unresolved status where warranted. |
| Recommendation | Model-assisted stage | Structured hypotheses and supporting evidence | Prioritized inspection or maintenance suggestions, prerequisites and cited rationale. Advice remains subject to engineer review. |
| Explanation | Application checks and structured presentation | Hypotheses, recommendations, retrieval and policy decisions, evidence ledger | Inspectable explanation with stable references. A valid reference proves provenance. Evidence support is assessed separately. |
| Review and validation | Authorized engineer using the application | Finding, supporting evidence, observations from inspection and outcome | Confirmed, corrected or unresolved review. Publication uses the separate authorized exchange workflow. |
| Report and chat | Optional user-facing consumers | Authorized views of findings and approved evidence | Draft reports or answers with citations and review status. Apply the same tenant and evidence checks as the core workflow. |

Stages communicate through validated records under one coordinator. They cannot select new tools, credentials, tenants or arbitrary destinations. The coordinator owns routing and retries. The background worker uses scoped service access throughout the job.

## 3. Diagnostic sequence

~~~mermaid
flowchart TD
    W[Evidence window and baseline] --> A[Threshold and ML assessment]
    A --> V[Load investigation configuration]
    V --> L[Collect local evidence]
    V --> X[Collect authorized cases when enabled]
    X --> K[Apply D1 relevance or D2 compatibility policy]
    K --> E[Build evidence package]
    L --> E
    E --> H[Generate supported hypotheses]
    H --> R[Prepare advisory recommendations]
    R --> C[Validate references and case eligibility]
    C --> F[Store reviewable finding]
    F --> U[Engineer confirms corrects or leaves unresolved]
~~~

The diagram shows the full workflow. The coordinator stops at the outputs enabled for the selected configuration.

1. **Start from a pinned incident.** Validate tenant and asset ownership, then load observation IDs, time window, profile, baseline, anomaly evidence, source, run scope and missing channels. New telemetry enters a later analysis window. It cannot alter evidence used in an existing attempt.
2. **Prepare retrieval from observations.** Build the query from symptoms and known operating context before a model produces a diagnosis. Preserve the original symptoms if retrieval yields weak or conflicting results.
3. **Construct the evidence package.** Deduplicate references and pack evidence under configured local and external limits. Preserve the distinction between a sensor observation, a rule result, a manual excerpt and an approved case. Give each record an identifier eligible for citation in this attempt.
4. **Generate and validate.** Require a structured response. Check that cited identifiers exist in this attempt, resolve under current authorization and refer to the right version. Withhold unsupported claims from the reviewable finding or mark them as requiring verification. Preserve evidence that conflicts with the leading hypothesis.
5. **Commit and review.** Store output, attempt state, versions and references under the logical job identifier. Show the engineer the AI finding and any limitations. Later reviews append human decisions without rewriting the original output.

## 4. Evidence and output contracts

| Contract | Fields required by orchestration |
|---|---|
| Investigation request | Logical job ID, effective tenant and machine, evidence window ID, source and run scope, variant, baseline and configuration versions. |
| Evidence package | Observed telemetry and quality flags, allowed context and feature definitions, relevant anomalies, local excerpts, admitted shared records and traceable evidence IDs. |
| Candidate decision | Case version, recipient context version, policy version, disposition and reason, and component scores or threshold when applicable. Include enough metadata to compare D1 and D2. |
| Hypothesis | Suspected cause, supporting and conflicting evidence IDs, unresolved questions and a qualitative uncertainty explanation. An uncertainty label is an assessment of evidence strength. Probability claims require a separately calibrated method. |
| Recommendation | Proposed action, intended diagnostic or maintenance purpose, prerequisites, evidence IDs and approval status. |
| Attempt record | Job and attempt IDs, input snapshot, stage status, model and prompt versions, retrieval settings, timing and usage, and output or failure reason. |
| Human review | Engineer identity, time, outcome, rationale, evidence and later intervention or observed result when available. |

For every material diagnostic claim, provide an allowed evidence reference or identify the claim as a hypothesis requiring verification. Store a concise rationale suitable for the engineer. Keep retrieved records as data within the model request. Validate output against an allowed schema and prevent generated content from authorizing application operations.

## 5. CVFKS and configuration control

| Variant | Worker behavior |
|---|---|
| A | Return threshold monitoring evidence. |
| B | Add ML anomaly results and local retrieval under the charter configuration. |
| C | Run the local multi-agent diagnosis, recommendation and explanation workflow. |
| D1 | Use C with authorized source-validated cases ranked by ordinary relevance. |
| D2 | Use the same starting pool as D1, apply required recipient compatibility checks, rank eligible cases and withhold cases below the configured threshold or lacking critical metadata. |

The exchange module checks approval and audience before candidate contents become available. The policy applies mandatory compatibility checks in application code. The reasoning model receives admitted case evidence and cannot override a withholding decision. The engineer can inspect the reason for withholding where permitted. Save candidate identifiers, ordering and case versions before selection to verify that paired D1 and D2 runs use the same pool.

For example, a bearing case may depend on a vibration feature the recipient cannot measure. D1 can include the case based on generic vibration similarity. D2 records the unavailable feature and withholds the case if it is critical. Local reasoning can still consider bearing degradation and rotor imbalance. The reviewable finding identifies the missing evidence and why the remaining observations are ambiguous.

Keep model, prompts, knowledge snapshots, diagnostic inputs and evidence budgets consistent across C, D1 and D2. D2 may admit fewer external cases. Log the actual counts so the evaluation can separate selection and coverage. Keep injected labels outside the worker and score under evaluator control. The exchange protocol will define compatibility fields, component scores and thresholds before evaluation freeze.

## 6. Reliability and cost controls

| Situation | Coordinator behavior |
|---|---|
| Duplicate job or expired worker lease | Claim a persisted logical job with an attempt identifier. Ensure only a current attempt can commit the usable result for that job. Record duplicates and retries without creating duplicate findings. |
| Local corpus yields no relevant results | Retain available telemetry and validation evidence. State the missing source and permit an unresolved finding. |
| Exchange unavailable or no suitable candidate | Use local evidence. Distinguish service failure, an empty authorized pool and cases withheld by D2. |
| Case becomes ineligible during a run | Recheck before supplying the case to the model and when committing or displaying an evidence-backed result. Recompute any affected conclusion with eligible evidence. Preserve prior version identifiers subject to current access rules. |
| Model request times out or yields invalid output | Apply a bounded retry under the same pinned settings. If it fails, keep the evidence accessible, record the failure and allow a later retry. |
| Tenant or evidence authorization cannot be verified | Stop affected retrieval or response publication and record a scoped failure. Do not surface protected content in the error. |
| Job is waiting for capacity | Keep telemetry projections available and show pending status. Process jobs against configured concurrency, time and usage limits. |

Trigger model calls on eligible investigation events or authorized reruns. Define the trigger and deduplication policy with ML Design. During the pilot, record call counts, latency, context size and retry frequency by variant. Use these measurements to set the job deadline, evidence limits and per-run cost budget. Avoid logging raw private prompts or unrestricted evidence in shared logs. Record enough version and timing metadata to reproduce the workflow in the authorized evaluation environment.

## 7. Integration and verification

| Check | Acceptance evidence |
|---|---|
| Worker boundary | A diagnosis timeout leaves receipt, twin display and anomaly evidence usable. |
| Evidence integrity | A result citing an unknown, inaccessible or obsolete record fails reference validation. A valid citation whose content fails to support the claim is flagged during evidence review. |
| Mandatory compatibility | A high-similarity case cannot bypass a missing critical measurement. When D2 withholds all cases, the worker proceeds locally. |
| Tenant isolation | Two tenants receive only their own local evidence and exchange records approved for their audience. Test with cached candidates and a withdrawn case. |
| Retry safety | Repeating a logical job after a worker interruption produces one current reviewable result with recorded attempts. |
| Human authority | A generated hypothesis cannot confirm an investigation or publish a case. Authorized engineer actions preserve both the original output and the recorded outcome. |
| Paired reproducibility | Reuse one held-out incident with C, D1 and D2. Verify fixed local inputs, a common D starting pool, versioned decisions and independently applied labels. |

Build the pipeline first with a deterministic model substitute and seeded evidence to verify the contracts and failure handling. Next connect the chosen model and establish repeatable local diagnosis. Add exchange retrieval and D2 selection after local diagnosis is inspectable. Run a pilot before freezing settings for the held-out study.

## 8. Open decisions and traceability

| Decision | Resolve before |
|---|---|
| Model provider, model version, permitted data handling and engineering budget | Connecting a model endpoint to protected project evidence. |
| One or two model calls for reasoning and recommendations, prompt templates, deadlines and retry budget | Freezing the diagnostic configuration after pilot measurements. |
| Anomaly windowing, reviewable trigger rules and model inputs | Integrating the detector and enabling automated job creation. |
| Local retrieval limits, ranking and corpus versioning | Finalizing the RAG Architecture. |
| Mandatory transfer checks, case scoring and threshold | Freezing the exchange protocol and evaluation policy. |

**Traceability** — CDT-DOC-006 FR-05–18, NFR-01–04 and NFR-06–09. CDT-DOC-007 background worker, model boundary and shared case exchange. CDT-DOC-008 twin state, evidence windows, baseline references and recipient context.  
**Revision** — v1.0 · 24 November 2026 · Initial multi-agent architecture proposal.  
**Approval** — Team and guide review pending.
