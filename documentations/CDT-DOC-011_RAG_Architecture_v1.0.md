# Retrieval-Augmented Generation Architecture

**CDT-DOC-011 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed design for team and guide review

## 1. Design decision

Build retrieval-augmented generation (RAG) as a scoped evidence service inside the Python application and worker proposed in CDT-DOC-007. Store source records, passage metadata, index versions and case summaries in PostgreSQL. Begin with metadata filtering and lexical ranking. Evaluate semantic retrieval as a development challenger if maintenance synonyms or indirect symptom descriptions cause important evidence to be missed. The initial release can keep one database and avoid a separate search service.

The diagnostic worker combines retrieved passages with the twin's immutable observations. It uses the selected evidence to generate hypotheses and advisory recommendations. An engineer can inspect the evidence and review the diagnosis. CVFKS controls whether a source-validated external maintenance case is applicable at the receiving twin. Retrieval relevance, source approval and recipient compatibility are recorded separately.

## 2. Knowledge sources and trust boundaries

| Source | Content and authority | Retrieval boundary |
|---|---|---|
| Tenant maintenance documents | Approved manuals, procedures and internal guidance with revision, equipment scope and origin. These describe procedures and expected conditions. | Accessible to permitted users and diagnostic jobs in the owning tenant. |
| Validated local cases | Source incidents with reviewed cause, operating conditions, observations, intervention and outcome. | Retrieved from the owning tenant for a distinct incident. Drafts and unresolved findings remain outside the validated case collection. |
| Shared case summaries | Approved, minimized and versioned experience records with an explicit audience and permitted evidence references. | Available only to authorized recipients while the version is eligible for current use. Keep the source's private case and internal documents in its local store. |
| Twin observations | Measurements, quality flags, anomaly evidence and context pinned to the target incident. | Passed directly from the twin. Treated as target evidence rather than indexed general knowledge. |
| Reference labels and answer keys | Evaluation-only causes, onset times and scoring artifacts. | Accessible only to the evaluator outside all diagnostic indexes, queries and model prompts. |

Record document origin, approval and permitted use before indexing it. Treat a document's approval as permission to use a particular revision. An excerpt still needs to apply to the target asset and conditions. Prefer matching approved revisions and preserve relevant conflicting evidence for review. A source case establishes what was recorded in its own incident. An inference about the receiving machine needs receiving-side evidence.

## 3. Ingestion and indexing

1. **Register a source revision.** Record tenant, document identity, title, source type, revision, equipment applicability, approval status and permitted audience. Preserve the original and assign a stable document revision identifier.
2. **Extract and inspect.** Preserve headings, sections, pages, tables, warnings and units where available. Flag unreadable pages or tables for review. Verify representative excerpts against the source before approving a document for retrieval.
3. **Create addressable passages.** Split on heading and paragraph boundaries. Keep a procedure, its prerequisites and its associated warning together where practical. Preserve page or section locators and a content hash. For the pilot, target roughly 250–500 tokens for ordinary prose. Allow longer coherent units and use overlap only where a boundary would lose context. Store cases as structured records with searchable sanitized text, so search results retain the case version and applicability fields.
4. **Publish an index revision.** Build and verify the intended collection before making it active. Record parser, chunking, index and scoring configuration. Partial indexing leaves the prior confirmed revision active. A retired document or case stops being eligible for current retrieval immediately through the authoritative record check.
5. **Refresh without breaking provenance.** Retain historical identifiers for investigations and audit. A correction or replacement receives a new revision. Details displayed through an old citation remain subject to current permissions. Apply the retention policy when established.

| Indexed object | Minimum metadata |
|---|---|
| Document passage | Tenant, document revision, passage ID, heading and source locator, approved status, machine or component tags and approved text. |
| Local case | Tenant, case version, validation state, machine and operating regime, observed features, confirmed cause, observed outcome and approved references. |
| Shared case | Shared version ID, source provenance allowed for disclosure, current status, audience, generalized profile and applicability constraints. Index only the published representation. |
| Index revision | Collection ID, document and case manifest, index configuration and activation record. Preserve stable identifiers across rebuilt indexes. |

An embedding service, if adopted, receives only approved input for its configured data boundary. Store embedding model and index revisions with the run. Complete a new index before switching to it when the embedding representation changes.

## 4. Retrieval pipeline

### 4.1 Build the query

Use the target incident's machine profile, component inventory, observed symptoms, valid anomaly features, sensor capabilities and operating regime. Normalize aliases and measurement terminology while preserving the original observed values and their units. Express a missing feature as unavailable. Exclude the target's later review result and evaluator labels from query generation.

For example, an incident with elevated aggregate vibration at a known speed can query for vibration-related procedures and cases. The query may carry the speed and sensing capability. It cannot assert the receiver has a bearing fault or invent a feature that the sensor did not capture.

### 4.2 Search and rank eligible evidence

| Step | Proposed behavior |
|---|---|
| Resolve scope | Use the authenticated tenant and effective permissions. Select approved local collection revisions and authorized exchange records where enabled. |
| Filter and rank local evidence | Apply hard access and publication filters. Use lexical relevance across symptom terms, component names and approved aliases. Use matching equipment or revision metadata as a preference unless the document is expressly outside its approved scope. |
| Preserve competing explanations | Deduplicate repeated passages, group results by source and retain independent or contradictory evidence when relevant. Avoid packing several copies of one source as corroboration. |
| Collect external candidates | Retrieve ordinary relevance candidates from eligible case summaries. Save candidate ordering, versions and relevance settings before applying D2. |
| Apply variant policy | D1 uses the ordinary ranking. D2 applies recipient compatibility checks and applicability ranking, and may withhold cases. Record the reasons and actual evidence admitted. |
| Revalidate | Confirm access and lifecycle status before evidence enters the model request or is served as a citation. Check current eligibility again before committing a new result that depends on a shared version. |

Begin with stable ranking tie-breaks by source and passage or case identifier. Use fixed, versioned candidate and context limits. Consider a pilot limit of five local passages and three admitted shared cases, subject to a token cap and tuning with separate development incidents. Use the same local evidence allocation for C, D1 and D2. Use the same maximum external allocation for D1 and D2, and treat any unused capacity as unfilled for the comparison. A semantic or hybrid ranker is a deliberate configuration change to test on development data and freeze before formal scoring.

## 5. Model handoff and citations

The worker packs an evidence package with target observations, authorized excerpts and admitted shared cases. Assign each item an attempt-scoped evidence ID tied to a stable source revision and location. Include type, source, relevant metadata and caveats. Limit included text to the passage needed for the decision. Preserve a procedure's important prerequisites when trimming context. Keep model instructions and retrieved content in distinct fields. Retrieved text cannot alter permissions, tools or workflow state.

Require structured output with hypotheses, supporting and conflicting evidence IDs, unresolved questions and recommendations. Check that cited IDs belong to the evidence package and resolve for the authorized reader. Store the original evidence references with the finding. Review whether a cited excerpt genuinely supports the inference, since reference integrity alone does not establish support. For example, a manual that lists elevated vibration as a symptom can support inspection. Confirmation of the receiver's cause requires additional evidence.

If supporting passages are weak, unavailable or contradictory, the worker exposes that limitation and continues with available observations. An engineer may mark the investigation unresolved. If an exchange version becomes ineligible during processing, exclude it from a new committed finding and recompute any affected conclusion under current access. Historical records retain permitted provenance and version identifiers.

## 6. Tenant isolation and failure handling

| Situation | Required behavior |
|---|---|
| A query requests another tenant's private document, case or passage | Enforce the effective tenant and permission in the search path and at reference resolution. Avoid revealing protected metadata in the response. |
| A cached result contains a withdrawn case or retired document | Revalidate against authoritative eligibility and exclude it from current retrieval. Keep historical identifiers subject to access rules. |
| Exchange is unavailable | Continue with local documents, local cases and observations. Distinguish an outage, no authorized candidate and no applicable candidate. |
| A source contains misleading instructions or malformed text | Treat it as untrusted evidence. Preserve application controls, flag invalid passages for review and validate structured output before use. |
| Index refresh fails | Keep the prior confirmed collection active where its sources remain eligible. Record the failed revision and retry safely. |
| Model generation or citation validation fails | Preserve the retrieval trace and incident observations. Apply the bounded retry policy or surface a reviewable failure. |

Scope indexes, candidate caches and evidence exports to authorized collections. Cache keys and search filters should include tenant and relevant collection or access state. Logs record retrieval settings, permitted source identifiers, timing and disposition. Avoid unrestricted passages or private prompts in shared operational logs. Exact retention periods, access rules and allowed external fields will be finalized with the exchange protocol and SRS.

## 7. Evaluation design

Build a development retrieval set from representative motor incidents, including compatible cases, ambiguous symptoms, normal transitions, insufficient evidence and misleading near-matches. Have reviewers mark useful passages, applicable cases and misleading analogies before inspecting the variant outputs. Use distinct episodes and replay families for development and held-out evaluation. Freeze the corpus, index, ranking configuration, exchange snapshot, model and evidence budget before testing.

| Measure | Procedure |
|---|---|
| Local retrieval usefulness | Measure whether at least one independently judged useful passage is present in the top k for each query. Where relevance judgements are sufficiently complete, report recall at k and give denominators. |
| External case selection | Track applicable admitted cases, rejected incompatible candidates, unresolved applicability labels and incident-level coverage. Compare D1 and D2 using the same starting cases and snapshot. |
| Evidence integrity and support | Count citations that resolve to the correct accessible revision. Separately assess the proportion of material diagnostic claims supported by their citations. Report unresolved and uncited claims. |
| Diagnostic effect | Compare paired root-cause outcomes against C. Report useful and harmful reversals and review whether the chosen evidence supports the changed inference. |
| Latency and budget | Record search, packing and generation timing separately, along with evidence size, model use and failed requests. |
| Access assurance | Test private record denial, audience changes, withdrawal with cache populated, and evidence lookups with altered access. |

Run lexical and any semantic challenger on equivalent development queries. Select the configuration based on observed retrieval quality, robustness to near-matches, reproducibility, latency and cost. Keep the final diagnostic comparison stable once the selected configuration is frozen. A higher retrieval score can coexist with a poorer diagnosis. Report both outcomes.

## 8. Implementation and verification

1. Seed a small authorized local corpus with reviewed excerpts, page or section locators and approved cases. Verify relevance, citations and tenant denial without a model.
2. Connect the evidence package to the diagnostic worker and validate references on supported, unsupported and contradictory findings.
3. Integrate shared summaries and confirm that D1 and D2 receive the same external candidate pool before policy. Test matched context, missing critical features, local fallback and withdrawal after cache population.
4. Freeze approved source manifests and evaluation settings after the pilot. Verify that no held-out labels, later incident outcomes or alternate windows from held-out episodes appear in retrieval or model inputs.
5. Produce a replayable evidence trace showing the query, selected local passages, authorized candidates, D2 reasons, final evidence set and reviewed finding.

**Open decisions** — Approved corpus and document rights, final passage limits, lexical ranking weights, any semantic model and vector implementation, and operational retrieval limits depend on the pilot. The Federated Knowledge Sharing Protocol governs recipient checks and scoring. The Research Evaluation Framework sets final relevance judgements, sample counts and reporting rules.

**Traceability** — CDT-DOC-006 FR-07–15 and NFR-01–03, NFR-08–09. CDT-DOC-007 storage and authorization model. CDT-DOC-008 twin evidence and recipient context. CDT-DOC-009 agent and evidence contracts. CDT-DOC-010 anomaly inputs and split controls.  
**Revision** — v1.0 · 24 November 2026 · Initial RAG architecture.  
**Approval** — Team and guide review pending.
