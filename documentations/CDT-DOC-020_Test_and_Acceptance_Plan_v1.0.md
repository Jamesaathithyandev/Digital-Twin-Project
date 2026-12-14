# Test and Acceptance Plan

**CDT-DOC-020 · v1.0 · 24 November 2026**  
**Owner** — IoT and Quality Engineering with Software and AI workstreams  
**Status** — Planned verification. Execute against a recorded build and environment.  
**Inputs** — CDT-DOC-006–017, especially SRS, IoT Hardware Specification and Research Evaluation Framework

## 1. Verification levels and environment

- **Component.** Exercise validators, deduplication, event ordering, permission decisions, case scoring, output parsing and metric calculations with fixed inputs.
- **Integration.** Use three seeded tenants, separate physical/simulator/replay bindings, a controlled corpus, a deterministic model substitute and versioned case snapshots. Exercise failed calls and retries. Verify the substitute separately from evaluation using the final configured model.
- **System and acceptance.** Run the operator-to-engineer workflow, authorized transfer, recovery, physical integration and representative held-out replay. Verify charter targets using the frozen definitions in CDT-DOC-016.
- **Research.** Preserve the held-out split and frozen settings. Ad hoc defect fixtures and development runs do not enter the scored cohort.

Record build ID, environment, fixture versions, tenant roles, profile, service settings and evidence location. Use synthetic or approved data in fixtures.

## 2. Verification matrix

| ID and SRS trace | Setup and action | Expected result |
|---|---|---|
| VT-01 · FR-01, NFR-01 | Attempt private asset, document, observation, investigation and case access from another tenant. Repeat with an authorized role. | Unauthorized calls reveal no private content or identifying details. Authorized calls return the permitted records. |
| VT-02 · FR-02–04 | Register physical and simulated sources. Submit a reading under the wrong asset identity, a duplicate, a conflicting duplicate and a late reading. | Unauthorized source rejected. Identical events have one effect. Original event survives the conflict. Late valid data remains historical. |
| VT-03 · FR-03–05 | Send valid zero RPM, implausible values and missing readings, then stop the stream. Replay under a test scope. | Quality and staleness are visible. Valid zero remains a measurement. Replay never changes live state. |
| VT-04 · FR-05–06 | Replay all six faults and a healthy episode. Inspect model and retrieval inputs. | Scenarios repeat under saved settings. Anomalies reference the right window. Labels stay evaluator-controlled. |
| VT-05 · FR-07–08, NFR-08 | Generate supported, ambiguous and unsupported diagnostic outputs. Include a fabricated citation and an inaccessible citation. | Valid references resolve to the right version. Invalid claims are flagged, withheld or retried under the configured policy. Evidence gaps remain visible. |
| VT-06 · FR-09–10 | Confirm, correct and leave findings unresolved. Add an outcome, retrieve a distinct validated case and review a healthy baseline revision. | Prior hypothesis, human review and outcome remain distinguishable. Baseline provenance persists. Unvalidated anomalies cannot update the reference. |
| VT-07 · FR-11, FR-17 | Preview a minimized case, modify the source or audience, and attempt to commit the earlier preview. Retry a valid commit. | Changed preview requires review. Private fields stay local. An identical retry produces one approved version and traceable outcome. |
| VT-08 · FR-12, NFR-01–03 | Warm a retrieval cache, withdraw the case, then retry search and open a prior citation. | No new use after withdrawal. Historical version identifiers remain available subject to current access. |
| VT-09 · FR-13–14 | Give D1 and D2 the same initial candidates, including one matched and one missing required sensing capability. Exercise an exchange outage. | D2 records acceptance and withholding reasons. Mandatory checks prevail. Local fallback is identifiable. |
| VT-10 · FR-15, NFR-06–09 | Reproduce a frozen run and recompute a paired table from saved outcomes. | Fixed inputs and pool parity are verifiable. Counts, denominators and exclusions reconcile. |
| VT-11 · FR-16, NFR-05 | Run the approved instrumented motor and measure receipt-to-display time. | Physical source and channels are traceable. Latency is reported using CDT-DOC-016, including missed displays. |
| VT-12 · FR-17–18, NFR-02–04 | Interrupt the worker, retry a review or publication, and inspect logs and exports. | One current result per logical job. Existing evidence remains readable. Logs and exports omit credentials and unapproved content. |
| VT-13 · Hardware and recovery | Complete applicable HW-01–08 checks. Restore a clean demo environment and replay an approved episode. | Documented rig readiness and a reproducible release path. Any unavailable physical capability is reported. |

## 3. Defects and release decision

Treat unsafe operation, a tenant disclosure or compromised held-out data as blocking the affected workflow. Record tests as Pass, Fail, Blocked or Not Run with evidence. Repeat affected checks after a correction and record build and fixture revisions. Classify failed performance targets separately from functional regressions. Report all outstanding defects and any accepted limitations with the responsible reviewer.

| Test | Build and fixture | Expected | Observed | Result | Evidence or defect |
|---|---|---|---|---|---|
| [VT or HW ID] | [Versions] | [Criterion] | [Observation] | [Status] | [Reference] |

**Release review** — Verify mandatory features, tenant controls, approved physical operation and a reproducible comparison. Record deferred Should Have items and the evidence behind every reported metric.  
**Revision** — Initial test and acceptance plan.  
**Approval** — Team and guide review pending.
