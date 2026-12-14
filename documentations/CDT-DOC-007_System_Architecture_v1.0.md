# System Architecture

**CDT-DOC-007 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed implementation baseline for team and guide review

## 1. Architecture decision

Build a modular web application backed by a relational database, with a separate background worker for diagnosis and evaluation. Begin with a local deployment and a shared HTTP telemetry contract for simulation and the physical motor. This arrangement gives the team one set of data contracts and access rules while keeping slow or unavailable AI calls off the live telemetry path. The centralized exchange publishes approved maintenance summaries for independent tenant knowledge stores. The exchange carries case evidence and provenance.

The proposed starting stack is a React web interface, a Python API and worker, and PostgreSQL. Python keeps ingestion, simulation, ML and experimental tooling in the same language. The API and worker can share application modules and deploy independently as processes. A persisted job table supports the initial workload. The model provider, embedding model, hosting service and hardware remain design decisions. This document proposes interfaces that allow those selections after the feasibility checks. The charter baseline remains three organizations and three twins within 12 weeks and ₹5,000–₹10,000.

## 2. System context and components

```mermaid
flowchart LR
    Operator[Operators and engineers] --> Web[Web interface]
    Sim[Simulator and replay] --> API
    Rig[Physical motor gateway] --> API
    Web --> API[Application API]
    API --> DB[(Relational database)]
    Worker[Diagnostic and evaluation worker] --> DB
    Worker --> Local[Local knowledge retrieval]
    Worker --> Exchange[Approved case exchange]
    Local --> DB
    Exchange --> DB
    Worker --> Model[Configured model endpoint]
    Eval[Research evaluator] --> API
```

The retrieval and exchange boxes are logical modules. The API, worker, database and browser are the initial runtime boundaries.

| Component | Responsibility | Contract and limit |
|---|---|---|
| Web interface | Machine overview, findings, engineer review, case preview and permitted history. | Reads through authenticated API routes. Simple polling refreshes current twin state. Choose the interval during latency tests. |
| Identity and asset registry | Tenant membership, capabilities, machine registration and device or simulator source binding. | Resolves effective tenant and permitted asset on every operation. Platform administration is separate from private case access. |
| Telemetry and twin | Validate and persist observations, materialize current channel state and derive freshness and quality. | Return ingestion acknowledgement independently of the diagnostic worker. Source classifications include simulated, physical and replayed. |
| Anomaly processing | Produce threshold alerts and ML anomaly evidence linked to observation windows. | Persist results and schedule investigations from eligible events. Define windowing and escalation rules in ML Design. |
| Diagnostic worker | Orchestrate evidence collection, diagnostics, recommendations and explanation. | Process durable jobs, record attempt status and apply the configured A/B/C/D variant. Keep hypothesis and engineer outcome in separate records. |
| Local knowledge | Index permitted maintenance sources and validated local experiences. | Query by tenant and audience before passing excerpts to a model. Return addressable evidence identifiers with versions. |
| Review and exchange | Record human decisions, prepare shareable summaries, enforce publication lifecycle and serve approved candidates. | Publication, access and withdrawal use the authoritative database state. Expose only the approved representation. |
| CVFKS policy | Apply mandatory recipient compatibility checks and score eligible records under D2. | Use the authorized candidate pool and target context available at diagnosis time. Persist reasons, policy version and score where applicable. |
| Evaluation runner | Replay held-out inputs and save settings and outputs per variant. | Isolate research labels from the API, retrieval and prompts used for diagnosis. Join labels to outputs only during scoring. |

## 3. Runtime data flows

### 3.1 Reading to investigation

1. The simulator, replay tool or physical gateway sends a reading with an authenticated source identity and an event identifier. The API determines machine and tenant from the registered binding and checks any supplied machine identifier against it.
2. Validate timestamp, channel, units and plausibility using the active channel profile. Persist valid observations and their receipt times. Record quality issues for rejected observations without replacing the latest valid value. Deduplicate by registered source and event identifier.
3. Update current state only when the reading is newer for the relevant channel. Keep late valid observations in history. Use a deterministic ordering rule for equal observation times and retain source provenance. Compute freshness from the active profile.
4. Persist work for anomaly evaluation, or make the observation available to the next processing window, as part of a recoverable write. The twin remains readable while analysis runs.
5. An eligible event creates an investigation job tied to the machine, evidence window, baseline and configuration. The worker gathers evidence, generates a structured result, validates references and saves a reviewable finding. A failed generation records its attempt and leaves the observation evidence accessible.

### 3.2 Review to recipient decision

1. The engineer confirms, corrects or leaves the source diagnosis unresolved. A validated local case retains the source evidence, intervention, observed outcome and any applicability limits.
2. The publisher previews the exact shared fields and audience. Commit the version and approval together. A later supersession or withdrawal updates active eligibility while preserving prior identifiers.
3. Recipient retrieval checks current audience and publication state before exposing case summaries. The candidate step applies ordinary relevance over the authorized pool. For paired D1 and D2 research runs, capture that same ordered pool before D2 selection.
4. D1 uses relevance order within the external evidence budget. D2 checks critical metadata and machine or sensor compatibility, ranks eligible cases using the versioned policy, and withholds cases below the threshold. Record candidate and decision reasons. When no case can be admitted, continue with local evidence.
5. Check current eligibility before including shared content in a diagnostic request and when serving citations. On a withdrawal during an in-flight run, exclude the obsolete content from a newly committed diagnosis and retry locally or with eligible evidence. Historical access follows current permissions.

### 3.3 Comparative run

Prepare independent development and held-out episodes. Pin incident inputs, configuration, model settings, evidence budget and knowledge versions. Model the configurations as feature settings on one pipeline.

| Variant | Threshold | ML | Local retrieval | Multi-agent diagnosis and explanation | Shared evidence |
|---|---|---|---|---|---|
| A | Yes | — | — | — | — |
| B | Yes | Yes | Yes | — | — |
| C | Yes | Yes | Yes | Yes | — |
| D1 | Yes | Yes | Yes | Yes | Approved cases by ordinary relevance |
| D2 | Yes | Yes | Yes | Yes | Same initial pool with recipient checks and applicability ranking |

Keep evaluation snapshots within the authorized research environment. Save source versions and candidate decisions for replay. Compare C–D2, C–D1 and D1–D2 using the same episodes. A replay of a frozen research snapshot is a controlled evaluation action. Live requests use current publication eligibility.

## 4. Storage and ownership

| Record group | Key relationships and ownership |
|---|---|
| Organization, user membership and capability | Membership binds an account to a tenant and role. Review and publishing capabilities are checked independently. |
| Machine, source and channel profile | Source binds to a registered machine and approved channels. Private access inherits machine ownership. Profile versions identify units, freshness and available sensor features. |
| Observation and twin state | Observation references machine, source and event identifier. Twin state references the latest valid observation per channel. Store observation and receipt timestamps separately. |
| Anomaly, job and investigation | Anomaly references the observation window and baseline. The job tracks its attempt and configuration. Investigation preserves hypotheses, citations and human reviews. |
| Document, excerpt and local case | All retain tenant ownership and version references. Local retrieval checks permissions before providing content. |
| Shared case version and audience | Store the minimized content separately from the private case. Metadata includes approval, status, recipient eligibility and approved evidence references. |
| Recipient applicability decision | Links investigation, captured recipient context, case version, policy and outcome. Withheld cases store a reason while respecting the recipient's right to see the record. |
| Evaluation run and audit entry | The manifest links episode and configuration versions, outputs and snapshots. Store ground truth in evaluator-controlled records outside diagnostic access. Audit records capture actor, action, outcome and affected identifiers. |

Use tenant ownership in queries and database constraints where applicable, including in relationships across private records. The exchange audience is an explicit grant on a shared version. Use current database eligibility to validate results returned by any index or cache. For the proof of concept, begin with relational filtering and a small evidence corpus. Select semantic indexing in RAG Architecture after testing corpus size, relevance and isolation. Apply the same ownership and version model to exports and backups.

## 5. Proposed API contracts

The routes below are design proposals. Use a versioned API prefix. Detailed payload validation and status codes will be specified as the interface is implemented. Server-side access rules also apply to resources referenced by request payloads.

| Operation | Proposed route | Minimum behavior |
|---|---|---|
| Register a machine | POST /v1/machines | Resolve tenant from validated membership and return a stable asset identifier. |
| Ingest observations | POST /v1/telemetry | Accept registered source, event ID, observed time, channel, value and unit. Return accepted, duplicate or rejected status and a reason where safe. |
| Read current and historical data | GET /v1/machines/{id}/twin and GET /v1/machines/{id}/observations | Return permitted state, data quality, provenance and bounded history. |
| Inspect an investigation | GET /v1/investigations/{id} | Return review state, hypotheses and evidence the caller may access. |
| Record a review or outcome | POST /v1/investigations/{id}/reviews and POST /v1/investigations/{id}/outcomes | Require the relevant capability and retain reviewer identity and history. |
| Preview a version | POST /v1/cases/{id}/publication-previews | Produce minimized fields and intended audience for review. Bind approval to the reviewed representation. |
| Publish or withdraw | POST /v1/cases/{id}/publications and POST /v1/publications/{id}/withdrawals | Recheck source validation, role and expected version at commit. Make retried writes idempotent. |
| Resolve evidence | GET /v1/evidence/{id} | Verify current access and version eligibility before serving content. |
| Start an evaluation run | POST /v1/evaluation-runs | Restrict to the evaluation environment or equivalent privileged tooling. Record configuration and run identifiers. |

The API shall distinguish invalid input, unauthorized access, conflicting state, and asynchronous job progress. Keep private identifiers and details out of denied responses where disclosure would reveal a protected resource. Job-specific records remain observable to permitted users even when generation fails.

## 6. Security, consistency and operational recovery

- **Tenant boundary.** Verify tenant and asset access on every read, write, index retrieval and citation resolution. Bind telemetry credentials to registered sources. Give the worker access only to the tenant context and approved exchange data needed for each job.
- **Publication boundary.** Preview the minimized case and accessible evidence before approval. Revalidate audience and current version when retrieving. Keep historical version references without exposing private or withdrawn content.
- **Model boundary.** Send only evidence permitted for the configured model endpoint. Treat retrieved content as data and validate structured model responses and evidence references before presentation. Generated output cannot directly publish a case, update a baseline or control machinery.
- **Retries and concurrent updates.** Uniquely identify observations and state-changing requests. Use atomic transitions or version checks for publication, review and baseline activation. The worker claims durable jobs and records attempts. A retry should publish one usable result for the same logical job.
- **Observability.** Record request and job identifiers, ingestion receipt and display times, processing lag, validation outcomes, model usage, publication changes and evaluation manifest IDs. Avoid logging credentials, unrestricted raw input or full private prompts in shared logs.
- **Recovery.** Exercise local diagnosis when the exchange or model endpoint is unavailable. Exchange failure allows local reasoning. Model failure leaves an inspectable incident and a retryable diagnostic step. Retain scoped backups and verify a clean setup using seeded replay.

## 7. Deployment and integration order

Start with browser, API, worker and database on a development machine. Use repeatable setup instructions and seed three tenants. Keep simulation and hardware adapters interchangeable at ingestion. A hosted demonstration is a charter Should Have item. If deployed, use protected transport, scoped account credentials and persistent storage. Configure health checks, log access, cost limits and database backups. Explicitly test ingest-to-display latency under the chosen polling interval, channel rates and concurrency. Measure receipt-to-display and retain the test conditions and distribution for the charter's 3-second target.

| Order | Deliverable | Exit evidence |
|---|---|---|
| 1 | Identity, asset registration and common ingestion | Tenant-scoped machine registration and a seeded simulated reading visible in the twin. |
| 2 | Current state, replay and anomaly pipeline | Invalid, duplicate and late observations handled consistently. A replay creates the expected investigation evidence. |
| 3 | Local knowledge, worker and human review | Reproducible local diagnosis and a versioned human outcome linked to its source evidence. |
| 4 | Exchange and CVFKS | Approve a case, show authorized retrieval, verify withdrawal with an existing retrieval cache and compare D1 and D2 from the same pool. |
| 5 | Physical integration | Pass the simulation-first procurement gate and observe safe physical telemetry through the common contract. |
| 6 | Evaluation and handover | Freeze configuration, verify held-out episode separation and reproduce paired outputs. Record any deployment or presentation features deferred. |

## 8. Requirements traceability and open decisions

| SRS coverage | Architecture response |
|---|---|
| FR-01–05, FR-16, NFR-01 and NFR-05 | Identity and source binding, telemetry contracts, twin state, replay provenance and latency measurement. |
| FR-06–10, FR-18 and NFR-04, NFR-06–08 | Diagnostic worker, quality and lifecycle records, evidence references, local experience, retry and metric support. |
| FR-11–14, FR-17 and NFR-01–03 | Authorized minimized exchange, current version checks, recipient decisions and audit records. |
| FR-15 and NFR-09 | Variant configuration, common candidate snapshot and evaluator-only reference labels. |

| Decision | Resolve in |
|---|---|
| Channel ranges, freshness values, equal-time ordering and baseline transitions | Digital Twin Design and IoT Hardware Specification. |
| Agent stages, model provider and fallback configuration | Multi-Agent Architecture and integration pilot. |
| Corpus, embedding model and retrieval index | RAG Architecture. |
| Required compatibility fields, score and withdrawal semantics | Federated Knowledge Sharing Protocol. |
| Deployment host, operational limits and paid services | Team review after measuring pilot usage and verifying budget. |
| Evaluation sample size, latency acceptance statistic and run repetitions | Research Evaluation Framework. |

**Inputs** — Project Charter v1.0 and CDT-DOC-002 through CDT-DOC-006 v1.0.  
**Revision** — v1.0 · 24 November 2026 · Initial system architecture proposal.  
**Approval** — Team and guide review pending.
