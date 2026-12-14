# Context-Aware Transfer of Validated Maintenance Cases Between Cognitive Digital Twins

**CDT-DOC-028 · Research Manuscript Draft · v1.0 · 24 November 2026**  
**Status** — Pre-results draft for internal review  
**Charter deliverable** — DEL-017  
**Author list, affiliations and publication venue** — Confirm with the team and guide before submission.

## Abstract

Sharing approved maintenance experiences can help a cognitive digital twin with sparse local history. A shared precedent can also degrade diagnosis when comparable symptoms arise under different machine or operating conditions. This study proposes Context-Aware Validated Federated Knowledge Sharing (CVFKS), which applies receiving-side checks before admitting an approved case to a diagnostic evidence set. The planned paired experiment compares local-only reasoning, ordinary relevance retrieval of shared cases, and recipient-aware selection on held-out simulated motor episodes. Its outcomes are top-ranked cause accuracy, helpful and harmful reversals against local reasoning, and case admission coverage. A separate physical trial verifies telemetry integration under approved conditions.

**Keywords** — cognitive digital twins, industrial maintenance, case-based reasoning, negative transfer, explainable AI.

## 1. Introduction

A source engineer's validated diagnosis establishes evidence about the original event. It leaves the receiving twin with the problem of deciding whether its machine, observations and operating context make that experience applicable. In a bearing case, the original diagnosis might rely on a frequency feature unavailable from the recipient's aggregate vibration sensor. Ordinary relevance can retrieve the analogue. The receiving decision must reflect whether the underlying diagnostic comparison can be made.

The research contribution under study is a recipient policy and a paired measurement of its effect with the initial candidate pool held fixed. Success requires evidence of useful transfer alongside any change in harmful reversals. The design allows inconclusive or adverse outcomes and evaluates scope-limited proof-of-concept behavior.

## 2. Related work

Case-based reasoning defines established mechanisms for retrieving and reusing previous solutions. Industrial CBR already incorporates diagnostic indicators and adaptation. Shared-twin and maintenance knowledge exchange research establishes collaboration and governance precedents. Prior work on negative transfer motivates evaluation against a receiving-side baseline. The manuscript should position CVFKS within these lines of work and attribute the specific claims and closest methods using the verified literature comparison in CDT-DOC-002.

## 3. Proposed method

The exchange stores engineer-approved case summaries with explicit provenance, audience and version. Both shared variants receive the same authorized candidates retrieved by ordinary relevance. D2 checks machine and component restrictions, observable critical features and constraints on operating conditions. Among eligible candidates it ranks cases using a weighted combination of equipment compatibility, signature similarity, operating agreement and source evidence quality. When no case survives, the receiver continues with local evidence. Preserve a case version and decision rationale for audit.

In the completed manuscript, report the final feature definitions, required metadata, normalization, missing-value rule, weights, threshold, candidate cap and selection conditions. Identify deviations from the proposed protocol and version the implementation.

## 4. Experimental design

Run identical held-out simulated episodes with local-only C, ordinary case-sharing D1 and D2. Hold target observations, local history, model, prompts, knowledge snapshot and evidence allocation constant. Separate episode families across training, development and held-out splits. Label applicability independently of D2's decisions. Include misleading near-matches, missing critical measurements and cold-start recipients. Predefine exclusions and score unresolved diagnoses under the declared rule. Report paired counts and uncertainty at the independent episode or family level.

## 5. Results and discussion

**Awaiting execution** — Populate the primary C–D2 comparison, the D1–D2 common-triplet harm comparison, coverage and selected failure cases from the verified evaluation report. Include actual scope, sample size, interval or descriptive limitations and evidence-support review. Explain any lost useful transfers. Discuss whether the score and mandatory checks can be distinguished by the evidence. Report physical telemetry results separately and qualify inference to the benchmark and trial conditions.

## 6. Conclusion and availability

**Awaiting execution** — State the actual measured effect and limitations. Confirm whether data, code or sanitized synthetic manifests can be shared, under what conditions and through which approved archive. Fill contributor, resource, funding and conflict declarations based on confirmed facts.

**Reference completion** — Build the submission bibliography from the verified sources in CDT-DOC-002. Confirm citation details and venue formatting.  
**Revision** — Initial manuscript draft.  
**Approval** — Pending results, author confirmation and guide review.
