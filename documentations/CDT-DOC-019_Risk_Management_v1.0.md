# Risk Management Plan and Register

**CDT-DOC-019 · v1.0 · 24 November 2026**  
**Owner** — Project team  
**Status** — Initial open register for review  
**Inputs** — Project Charter §§17–19, CDT-DOC-004 and CDT-DOC-017–018

## 1. Review method

A risk is an uncertain event with an impact on safety, confidentiality, schedule, budget, deliverables or research validity. Record the trigger, accountable workstream, planned reduction and response if it occurs. The initial severity column carries the charter’s High and Medium labels. Additional risks use proposed ratings. During weekly reviews, assess remaining severity and record observed triggers as issues. Close a risk when the reviewer can point to evidence or the exposure has ended.

Address unsafe rig conditions before physical operation. If a tenant leak or unauthorized publication is suspected, pause the affected exchange path, preserve restricted evidence and verify the correction. If a held-out split or label leak is suspected, pause affected comparisons and trace the evidence before interpreting results. Use the charter change process for material academic scope, budget or schedule changes.

## 2. Risk register

| ID | Risk and initial severity | Lead | Trigger to watch | Reduction and response |
|---|---|---|---|---|
| RSK-001 | Excessive scope · High | Team | Core packages slip while optional features consume capacity. | Review WBS dependencies and defer Could Have work, then noncritical Should Have work. Bring changes to required scope to the guide. |
| RSK-002 | Limited real fault evidence · High | AI | Available cases cover few independent conditions. | Plan explicit simulation coverage and use eligible public or approved sources when appropriate. Report limits on physical generalization. |
| RSK-003 | Incorrect AI diagnosis · High | AI | Unsupported cause, contradictory evidence or unsafe recommendation in a review. | Require inspectable evidence and human review. Preserve incorrect and unresolved examples. Block use of any recommendation outside approved conditions. |
| RSK-004 | Weak novelty claim · High | AI | Related work already demonstrates the capability being claimed. | Use CDT-DOC-002 to ground the comparison. Narrow the claim to the tested policy and its observed behavior. |
| RSK-005 | Hardware delay · Medium | IQ | Quote, shipping or lab access extends past the integration window. | Verify lead time at procurement review. Use the simulator for the research path and raise any hardware milestone impact. |
| RSK-006 | Simulation-to-real gap · High | IQ | Hardware cannot observe a simulated feature reliably. | Record capability and measurement limits. Test physical telemetry independently and qualify any transfer inference. |
| RSK-007 | Service expenditure · Medium | AI / SE | Pilot call volume or hosting forecast exceeds the allocation. | Track usage and retry costs. Set limits, reduce waste and review run volume before evaluation freeze. |
| RSK-008 | Tenant data leakage · High | SE | A private record resolves through another tenant, a cache or an export. | Test scoped retrieval and citations. Suspend affected access, document exposure and verify remediation. |
| RSK-009 | 3D implementation effort · Medium | SE | 3D work threatens required integration. | Use the standard twin view for the core demo. Limit or defer 3D according to charter priority. |
| RSK-010 | Milestone delay · High | Team | A prerequisite misses its forecast or integration has no reviewer. | Review the next dependency early and reassign capacity. Escalate changes to mandatory milestones. |
| RSK-011 | Service interruption · Medium | SE | Model, exchange or hosting becomes unavailable. | Rehearse local fallback and record degraded runs. Keep reproducible local setup and replay. |
| RSK-012 | Wrong or inapplicable shared case · High | AI | An approved precedent lacks adequate source evidence or misleads the receiver. | Capture source validation and recipient reasons. Withdraw defective cases and report harmful reversals. |
| RSK-013 | Evaluation leakage · High | AI | Related episodes cross splits or target labels reach prompts or indexes. | Validate episode families and manifests before freeze. Invalidate affected comparisons and rerun from an eligible split. |
| RSK-014 | Healthy baseline contamination · High | AI | Unvalidated anomalies enter healthy evidence or change a frozen baseline. | Review healthy evidence and version activation. Restore an eligible baseline and assess affected runs. |
| RSK-015 | Team coordination · Medium | Team | Overlapping ownership, missing inputs or undocumented interface change. | Record lead, reviewer and backup. Confirm contract changes before downstream integration. |
| RSK-016 | Physical safety · High | IQ | Mounting, guarding, stop capability or an operating limit fails inspection. | Stop and isolate the rig using approved procedures. Resolve the issue and obtain approval before resuming. |
| RSK-017 | No D2 improvement · High | AI | D2 produces no useful net gain or suppresses useful cases. | Report paired counts, uncertainty and coverage. Preserve null, negative and inconclusive findings. |
| RSK-018 | Unauthorized publication · High | SE / AI | A shared version differs from the approved preview or audience. | Recheck approval at commit, revoke affected versions and validate the publication and audit trail. |
| RSK-019 | Insufficient independent episodes · High, proposed | AI | Pilot indicates too few independent families or discordant pairs. | Revisit allocation before freeze. Use descriptive findings where formal inference is weak and report precision limits. |
| RSK-020 | Unverified reproducibility · Medium, proposed | IQ / AI | A teammate cannot reproduce a representative run from archived versions. | Capture manifests and run a clean replay before the final review. Document remaining differences. |

## 3. Issue and review records

| ID | Date and observed trigger | Affected package or run | Immediate action | Lead and due date | Validation or closure evidence |
|---|---|---|---|---|---|
| [Issue] | [Observed facts] | [WBS or run ID] | [Action taken] | [Owner and target] | [Evidence or open] |

| Review week | Risks changed | Remaining severity and reason | Decision and escalation | Next review |
|---|---|---|---|---|
| [Week] | [Risk IDs] | [Assessment] | [Responsible authority] | [Date] |

Use SE, AI and IQ as the workstream leads defined in the WBS. Confirm individual owners during team review.

**Revision** — Initial risk and issue management baseline.  
**Approval** — Team and guide review pending.
