"""Coordinated bounded multi-agent orchestration for industrial diagnostics.

Implements the six formal agent contracts from the target architecture:
1. Monitoring Agent (deterministic)
2. Anomaly Detection Agent (deterministic)
3. Knowledge Retrieval Agent (deterministic tenant/machine-scoped RAG + CVFKS)
4. Root Cause Analysis Agent (local LLM or constrained System C reasoner + consequential handoffs)
5. Recommendation Agent (local LLM or rule advisor, strictly human-review gated)
6. Report & Chat Agent (grounded Q&A and maintenance report synthesis)

Every run emits a bounded step trace (received -> action -> passed_onward) and
an explicit stop_reason. Scenario identifiers and held-out answers never enter agent inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from digital_twin.features.diagnosis.domain import (
    EvidenceLedgerEntry,
    Hypothesis,
    RawDiagnosisProposal,
    Recommendation,
)
from digital_twin.features.knowledge.domain import (
    RetrievalQuery,
    RetrievedLocalCase,
    RetrievedPassage,
)

MAX_AGENT_HANDOFFS = 4


@dataclass(frozen=True)
class AgentRoleContract:
    """Explicit operational contract for one role in the cognitive digital twin."""

    role: str
    display_name: str
    mode: str
    human_review_required: bool
    trigger: str
    inputs: Tuple[str, ...]
    permitted_tools: Tuple[str, ...]
    output_schema: Dict[str, str]
    failure_behavior: str
    handoff: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "display_name": self.display_name,
            "mode": self.mode,
            "human_review_required": self.human_review_required,
            "trigger": self.trigger,
            "inputs": list(self.inputs),
            "permitted_tools": list(self.permitted_tools),
            "output_schema": dict(self.output_schema),
            "failure_behavior": self.failure_behavior,
            "handoff": self.handoff,
        }


ROLE_CONTRACTS: Tuple[AgentRoleContract, ...] = (
    AgentRoleContract(
        role="monitoring",
        display_name="Monitoring Agent",
        mode="deterministic",
        human_review_required=False,
        trigger="Windowed telemetry packet arrival or simulation replay slice",
        inputs=("machine_id", "permitted_channels", "window_bounds", "cutoff_time"),
        permitted_tools=("telemetry.build_window", "twins.get_twin_state"),
        output_schema={
            "channels": "dict[channel -> sample_count, initial_median, window_median, latest_value]",
            "window_coverage": "float",
            "unavailable_channels": "list[str]",
        },
        failure_behavior="Marks low sample coverage or missing channels without imputing synthetic readings.",
        handoff="anomaly_detection",
    ),
    AgentRoleContract(
        role="anomaly_detection",
        display_name="Anomaly Detection Agent",
        mode="deterministic",
        human_review_required=False,
        trigger="Completed monitoring window channel summary",
        inputs=("channel_metrics", "active_baseline", "threshold_rule"),
        permitted_tools=("anomaly_detection.extract_features", "anomaly_detection.score_window"),
        output_schema={
            "threshold_status": "str",
            "baseline_score": "float|None",
            "flagged_signals": "list[str]",
        },
        failure_behavior="Returns explicit unscored status when baseline is absent or coverage is too low.",
        handoff="knowledge_retrieval",
    ),
    AgentRoleContract(
        role="knowledge_retrieval",
        display_name="Knowledge Retrieval Agent",
        mode="deterministic_rag",
        human_review_required=False,
        trigger="Anomaly symptom bundle OR targeted discriminant request from Root Cause Analysis",
        inputs=("tenant_id", "machine_id", "symptoms", "observed_channels", "exclude_passage_ids"),
        permitted_tools=("knowledge.retrieve_for_incident", "cvfks.evaluate_candidates"),
        output_schema={
            "passages": "list[RetrievedPassage + retrieval_reason]",
            "local_cases": "list[RetrievedLocalCase]",
            "external_cases": "list[SharedCaseRecord]",
        },
        failure_behavior="Returns empty set cleanly rather than crossing tenant, machine, or approval boundaries.",
        handoff="root_cause_analysis",
    ),
    AgentRoleContract(
        role="root_cause_analysis",
        display_name="Root Cause Analysis Agent",
        mode="llm_or_constrained_reasoner",
        human_review_required=True,
        trigger="Initial anomaly + retrieved evidence bundle, or refined secondary retrieval output",
        inputs=("evidence_ledger", "credible_options", "retrieved_evidence"),
        permitted_tools=("model_choice", "request_targeted_retrieval"),
        output_schema={
            "leading_cause": "str|None",
            "hypotheses": "list[Hypothesis(supporting, conflicting, missing_measurements)]",
            "uncertainty": "low|moderate|high|unresolved",
        },
        failure_behavior="Abstains as unresolved or high-uncertainty when model is offline or evidence conflicts.",
        handoff="knowledge_retrieval (bounded consequential retry) or recommendation",
    ),
    AgentRoleContract(
        role="recommendation",
        display_name="Recommendation Agent",
        mode="llm_or_advisory_rule",
        human_review_required=True,
        trigger="Grounded hypothesis or abstention state from Root Cause Analysis",
        inputs=("leading_hypothesis", "uncertainty", "evidence_ledger", "retrieved_passages"),
        permitted_tools=("model_choice", "diagnosis.validate_citations"),
        output_schema={
            "action": "str",
            "purpose": "str",
            "priority": "immediate|scheduled|advisory_inspection",
            "supporting_evidence_ids": "list[str]",
        },
        failure_behavior="Emits advisory inspection check or marks recommendation unavailable; never actuates machine.",
        handoff="report_and_chat (subject to engineer review)",
    ),
    AgentRoleContract(
        role="report_and_chat",
        display_name="Report & Chat Agent",
        mode="grounded_synthesis",
        human_review_required=False,
        trigger="Engineer requests Explainable Report export or 'Ask about this machine'",
        inputs=("tenant_id", "machine_id", "job_id", "question_or_report_scope"),
        permitted_tools=(
            "investigations.get_job",
            "twins.get_twin_state",
            "knowledge.retrieve_for_incident",
            "case_review.list_outcomes",
        ),
        output_schema={
            "answer_or_report": "str|dict",
            "citations": "list[EvidenceCitation]",
            "insufficient_records": "bool",
        },
        failure_behavior="States explicitly what records are missing when question falls outside authorized history.",
        handoff="engineer_decision",
    ),
)


def list_role_contracts() -> List[Dict[str, Any]]:
    """Serialize all six formal role contracts for API/UI/documentation consumers."""
    return [c.to_dict() for c in ROLE_CONTRACTS]


_BEARING_CUES = (
    "outer race",
    "outer_race",
    "inner race",
    "spalling",
    "raceway",
    "ball bearing",
    "roller bearing",
    "bearing wear",
    "bearing fault",
    "bpfo",
    "bpfi",
    "cage defect",
    "pitting",
    "seized bearing",
    "bearing degradation",
    "bearing replacement",
)

_IMBALANCE_CUES = (
    "rotor imbalance",
    "unbalance",
    "trim balance",
    "trim-balance",
    "balancing weight",
    "counterweight",
    "1x rotational",
    "shaft eccentricity",
    "rotor runout",
    "balance weight",
    "dynamic balance",
)


def _trace_step(
    step_index: int,
    role: str,
    mode: str,
    received: str,
    action: str,
    passed_onward: str,
    handoff_to: Optional[str],
    status: str = "completed",
) -> Dict[str, Any]:
    return {
        "step_index": step_index,
        "role": role,
        "mode": mode,
        "received": received,
        "action": action,
        "passed_onward": passed_onward,
        "handoff_to": handoff_to,
        "status": status,
    }


def analyze_vibration_discriminants(
    passages: Sequence[RetrievedPassage],
    local_cases: Sequence[RetrievedLocalCase],
    shared_cases: Sequence[Any],
    ledger: Sequence[EvidenceLedgerEntry],
) -> Dict[str, Any]:
    """Identify whether authorized local retrieved evidence unilaterally resolves bearing vs imbalance or conflicts."""
    ref_to_ev = {entry.source_ref: entry.evidence_id for entry in ledger}
    bearing_ev: List[str] = []
    imbalance_ev: List[str] = []

    for rp in passages:
        txt = f"{rp.document_title} {rp.passage.heading} {rp.passage.text}".lower()
        b_hits = sum(1 for cue in _BEARING_CUES if cue in txt)
        i_hits = sum(1 for cue in _IMBALANCE_CUES if cue in txt)
        # Skip balanced statements explicitly saying vibration alone cannot separate both causes
        if b_hits > 0 and i_hits > 0:
            continue
        ev_id = ref_to_ev.get(rp.evidence_id)
        if b_hits > 0 and i_hits == 0 and ev_id:
            bearing_ev.append(ev_id)
        elif i_hits > 0 and b_hits == 0 and ev_id:
            imbalance_ev.append(ev_id)

    for lc in local_cases:
        cause = (getattr(lc.case, "confirmed_cause", "") or "").lower()
        ev_id = ref_to_ev.get(lc.evidence_id)
        if cause == "bearing_degradation" and ev_id:
            bearing_ev.append(ev_id)
        elif cause == "rotor_imbalance" and ev_id:
            imbalance_ev.append(ev_id)

    return {
        "bearing_evidence_ids": tuple(dict.fromkeys(bearing_ev)),
        "imbalance_evidence_ids": tuple(dict.fromkeys(imbalance_ev)),
    }


def plan_targeted_retrieval_followup(
    *,
    proposal: RawDiagnosisProposal,
    observed_channels: Sequence[str],
    passages_count: int,
    local_cases_count: int,
    max_vibration: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Decide whether Root Cause Analysis should trigger a bounded follow-up retrieval pass."""
    lead = proposal.hypotheses[0] if proposal.hypotheses else None
    if lead is None:
        return None
    ch_set = {c.lower() for c in observed_channels}
    vib_elevated = True if max_vibration is None else float(max_vibration) >= 4.2
    need_vib = (
        lead.suspected_cause in ("bearing_degradation", "rotor_imbalance")
        or ("vibration" in ch_set and vib_elevated and lead.uncertainty in ("high", "unresolved"))
    )
    if need_vib:
        return {
            "focus": "vibration_discriminant",
            "reason": (
                f"Pass-1 hypothesis '{lead.suspected_cause}' carries uncertainty='{lead.uncertainty}' "
                "without spectral bearing evidence; querying machine history & logs for outer-race wear, "
                "spalling, or rotor trim-balance evidence."
            ),
            "symptoms": (
                "bearing",
                "outer race",
                "spalling",
                "rotor",
                "imbalance",
                "trim balance",
                "1x",
                "vibration",
            ),
        }
    if lead.suspected_cause in ("inconclusive_thermal_variation", "unresolved") or (
        passages_count == 0 and local_cases_count == 0 and len(observed_channels) > 0
    ):
        extra = ["pressure", "seal", "unloader"] if "pressure" in ch_set else ["cooling", "shroud", "overload"]
        return {
            "focus": "missing_sop_or_log",
            "reason": (
                f"Initial retrieval returned {passages_count} passage(s) with uncertainty='{lead.uncertainty}'; "
                "requesting expanded search across manuals, incident reports, and maintenance logs."
            ),
            "symptoms": tuple(dict.fromkeys(list(observed_channels) + extra + ["inspection"])),
        }
    return None


def apply_targeted_discriminant_evidence(
    *,
    proposal: RawDiagnosisProposal,
    passages: Sequence[RetrievedPassage],
    local_cases: Sequence[RetrievedLocalCase],
    shared_cases: Sequence[Any],
    ledger: Sequence[EvidenceLedgerEntry],
) -> Tuple[RawDiagnosisProposal, str]:
    """Refine Pass-1 proposal using Pass-2 retrieved records (may resolve or explicitly abstain)."""
    if not proposal.hypotheses:
        return proposal, "no_hypotheses_produced"

    lead = proposal.hypotheses[0]
    if lead.suspected_cause not in ("bearing_degradation", "rotor_imbalance"):
        return proposal, "resolved_on_initial_pass"

    disc = analyze_vibration_discriminants(passages, local_cases, shared_cases, ledger)
    b_ids = disc["bearing_evidence_ids"]
    i_ids = disc["imbalance_evidence_ids"]

    base_obs_ids = [
        e.evidence_id for e in ledger if e.source_type in ("observation", "anomaly")
    ][:3]

    # Conflicting approved local/machine evidence (both unilateral bearing AND imbalance records found)
    if b_ids and i_ids:
        hyp_b = Hypothesis(
            hypothesis_id="hyp-1",
            rank=1,
            suspected_cause="unresolved",
            rationale=(
                "Abstaining: elevated radial vibration is supported by conflicting authorized machine records "
                "pointing separately to bearing wear and rotor imbalance while high-frequency spectral measurements are absent."
            ),
            supporting_evidence_ids=tuple(dict.fromkeys([*base_obs_ids, *b_ids[:1], *i_ids[:1]])),
            conflicting_evidence_ids=tuple(dict.fromkeys([*b_ids, *i_ids])),
            missing_measurements=("bearing_spectral_feature",),
            uncertainty="unresolved",
            uncertainty_reason="Conflicting authorized records for bearing wear vs rotor imbalance without spectral envelope telemetry.",
        )
        hyp_alt = Hypothesis(
            hypothesis_id="hyp-2",
            rank=2,
            suspected_cause="bearing_degradation",
            rationale="Supported by bearing-specific record(s), contradicted by separate rotor-imbalance record(s).",
            supporting_evidence_ids=b_ids,
            conflicting_evidence_ids=i_ids,
            missing_measurements=("bearing_spectral_feature",),
            uncertainty="high",
            uncertainty_reason="Requires direct spectral bearing vs 1X rotor runout measurement to arbitrate conflict.",
        )
        rec = Recommendation(
            recommendation_id="rec-1",
            action="Acquire portable vibration spectrum (1X vs BPFO/BPFI) and inspect both bearing housing and rotor trim weights before replacement.",
            purpose="Resolve conflicting machine evidence prior to intrusive maintenance",
            priority="immediate",
            prerequisites=("Do not replace rotating assembly on RMS vibration alone",),
            supporting_evidence_ids=tuple(dict.fromkeys([*base_obs_ids, *b_ids[:1], *i_ids[:1]])),
        )
        return (
            replace(
                proposal,
                hypotheses=(hyp_b, hyp_alt),
                recommendations=(rec,),
                limitations=tuple(
                    dict.fromkeys(
                        list(proposal.limitations)
                        + ["Conflicting approved records retrieved for bearing wear vs rotor imbalance."]
                    )
                ),
            ),
            "conflicting_evidence_abstention",
        )

    # Unilateral machine-specific evidence resolves ambiguity cleanly!
    if b_ids or i_ids:
        winner = "bearing_degradation" if b_ids else "rotor_imbalance"
        loser = "rotor_imbalance" if winner == "bearing_degradation" else "bearing_degradation"
        win_ev = b_ids if winner == "bearing_degradation" else i_ids
        win_hyp = Hypothesis(
            hypothesis_id="hyp-1",
            rank=1,
            suspected_cause=winner,
            rationale=(
                f"Consequential follow-up retrieval resolved mechanical ambiguity toward {winner.replace('_', ' ')} "
                f"using machine-scoped evidence ({', '.join(win_ev)}) paired with elevated RMS vibration."
            ),
            supporting_evidence_ids=tuple(dict.fromkeys([*base_obs_ids, *win_ev])),
            conflicting_evidence_ids=(),
            missing_measurements=("bearing_spectral_feature",),
            uncertainty="moderate",
            uncertainty_reason=(
                f"Targeted local/case evidence supports {winner.replace('_', ' ')}; portable spectral confirmation remains advised."
            ),
        )
        lose_hyp = Hypothesis(
            hypothesis_id="hyp-2",
            rank=2,
            suspected_cause=loser,
            rationale=(
                f"Alternative {loser.replace('_', ' ')} lacks supporting precedent on this machine and is contradicted "
                f"by {win_ev[0]}."
            ),
            supporting_evidence_ids=tuple(base_obs_ids[:2]),
            conflicting_evidence_ids=win_ev,
            missing_measurements=("bearing_spectral_feature",),
            uncertainty="high",
            uncertainty_reason=f"Contradicted by retrieved record {win_ev[0]}.",
        )
        action_txt = (
            "Inspect drive-end bearing raceway acoustic signature, grease debris, and radial clearance."
            if winner == "bearing_degradation"
            else "Inspect rotor trim balance weights, shaft coupling alignment, and 1X runout."
        )
        rec = Recommendation(
            recommendation_id="rec-1",
            action=action_txt,
            purpose=f"Verify {winner.replace('_', ' ')} supported by retrieved record {win_ev[0]}",
            priority="scheduled",
            prerequisites=("Follow lockout/tagout verification before physical guard removal",),
            supporting_evidence_ids=tuple(dict.fromkeys([*base_obs_ids, *win_ev])),
        )
        return (
            replace(
                proposal,
                hypotheses=(win_hyp, lose_hyp),
                recommendations=(rec,),
            ),
            "resolved_via_targeted_retrieval",
        )

    return proposal, "targeted_evidence_unavailable_preserved_uncertainty"


def coordinate_diagnosis_workflow(
    *,
    app: Any,
    context: Any,
    reasoner: Any,
    admitted_shared_cases: Sequence[Any] = (),
    max_handoffs: int = MAX_AGENT_HANDOFFS,
) -> Tuple[Any, RawDiagnosisProposal, Tuple[Dict[str, Any], ...], str]:
    """Execute the coordinated multi-agent workflow with bounded RCA -> Retrieval handoffs."""
    snap = context.job.evidence_snapshot
    all_obs = list(context.pinned_observations) + list(getattr(context, "companion_observations", ()))
    chans = sorted({o.channel.lower() for o in all_obs})

    trace: List[Dict[str, Any]] = []
    # Step 1: Monitoring
    trace.append(
        _trace_step(
            1,
            "monitoring",
            "deterministic",
            received=f"Window {snap.start_time}..{snap.end_time} for {snap.machine_id}",
            action=f"Aggregated {len(all_obs)} valid {snap.source_provenance or 'telemetry'} readings across {chans}.",
            passed_onward=f"{len(chans)} observed channels ({', '.join(chans) or 'none'})",
            handoff_to="anomaly_detection",
        )
    )
    # Step 2: Anomaly Detection
    score_desc = (
        f"temp_score={context.temperature_score.score:.2f} ({context.temperature_score.status})"
        if getattr(context, "temperature_score", None) is not None and context.temperature_score.score is not None
        else f"temp_status={getattr(getattr(context, 'temperature_score', None), 'status', 'not_scored')}"
    )
    trace.append(
        _trace_step(
            2,
            "anomaly_detection",
            "deterministic",
            received=f"Channels {chans}, baseline={snap.baseline_id or 'none'}",
            action=f"Evaluated static thresholds and robust deviation ({score_desc}).",
            passed_onward=score_desc,
            handoff_to="knowledge_retrieval",
        )
    )
    # Step 3: Knowledge Retrieval Pass 1
    p1_passages = list(getattr(context, "retrieved_passages", ()))
    p1_cases = list(getattr(context, "retrieved_local_cases", ()))
    trace.append(
        _trace_step(
            3,
            "knowledge_retrieval",
            "deterministic_rag",
            received=f"Tenant={context.job.tenant_id}, machine={snap.machine_id}, channels={chans}",
            action=(
                f"Initial scoped retrieval returned {len(p1_passages)} approved document passage(s), "
                f"{len(p1_cases)} validated local case(s), and {len(admitted_shared_cases)} admitted shared case(s)."
            ),
            passed_onward=f"{len(p1_passages)} passages + {len(p1_cases)} local cases",
            handoff_to="root_cause_analysis",
        )
    )

    # Step 4: Root Cause Analysis Pass 1
    ledger_1 = app.diagnosis.build_evidence_ledger(context, admitted_shared_cases=admitted_shared_cases)
    proposal_1 = reasoner.generate(
        context,
        ledger_1,
        extra_observations=getattr(context, "companion_observations", ()),
        admitted_shared_cases=admitted_shared_cases,
    )
    lead_1 = proposal_1.hypotheses[0].suspected_cause if proposal_1.hypotheses else "unresolved"
    unc_1 = proposal_1.hypotheses[0].uncertainty if proposal_1.hypotheses else "unresolved"

    max_vib = max(
        (float(o.value) for o in all_obs if o.channel.lower() == "vibration"),
        default=None,
    )
    followup = plan_targeted_retrieval_followup(
        proposal=proposal_1,
        observed_channels=chans,
        passages_count=len(p1_passages),
        local_cases_count=len(p1_cases),
        max_vibration=max_vib,
    )

    handoffs_used = 0
    eff_context = context
    eff_proposal = proposal_1
    stop_reason = "resolved_on_initial_pass"

    if followup is not None and handoffs_used < max_handoffs and getattr(app, "knowledge", None) is not None:
        handoffs_used += 1
        trace.append(
            _trace_step(
                4,
                "root_cause_analysis",
                "llm_or_constrained_reasoner",
                received=f"Pass-1 evidence ledger ({len(ledger_1)} entries)",
                action=(
                    f"Initial pass yielded '{lead_1}' (uncertainty={unc_1}). "
                    f"Consequential handoff ({handoffs_used}/{max_handoffs}) requested: {followup['reason']}"
                ),
                passed_onward=f"Targeted search terms: {', '.join(followup['symptoms'][:5])}",
                handoff_to="knowledge_retrieval",
            )
        )
        # Step 5: Targeted Knowledge Retrieval Pass 2
        handoffs_used += 1
        ret2 = app.knowledge.retrieve_for_incident(
            RetrievalQuery(
                tenant_id=context.job.tenant_id,
                machine_id=snap.machine_id,
                symptoms=tuple(followup["symptoms"]),
                observed_channels=tuple(chans),
                max_passages=4,
                max_local_cases=3,
            )
        )
        seen_p_ids = {p.passage.passage_id for p in p1_passages}
        seen_c_ids = {(c.case.case_id, c.case.version) for c in p1_cases}
        new_passages = [p for p in ret2.passages if p.passage.passage_id not in seen_p_ids]
        new_cases = [c for c in ret2.local_cases if (c.case.case_id, c.case.version) not in seen_c_ids]
        merged_passages = tuple(p1_passages + new_passages)
        merged_cases = tuple(p1_cases + new_cases)
        eff_context = replace(
            context,
            retrieved_passages=merged_passages,
            retrieved_local_cases=merged_cases,
        )
        trace.append(
            _trace_step(
                5,
                "knowledge_retrieval",
                "deterministic_rag",
                received=f"Targeted request ({followup['focus']}) from Root Cause Analysis",
                action=(
                    f"Pass-2 machine-scoped search discovered {len(new_passages)} additional passage(s) "
                    f"and {len(new_cases)} additional local case(s)."
                ),
                passed_onward=f"{len(merged_passages)} total passages, {len(merged_cases)} local cases",
                handoff_to="root_cause_analysis",
            )
        )
        # Step 6: Root Cause Analysis Pass 2
        ledger_2 = app.diagnosis.build_evidence_ledger(eff_context, admitted_shared_cases=admitted_shared_cases)
        proposal_2 = reasoner.generate(
            eff_context,
            ledger_2,
            extra_observations=getattr(eff_context, "companion_observations", ()),
            admitted_shared_cases=admitted_shared_cases,
        )
        eff_proposal, stop_reason = apply_targeted_discriminant_evidence(
            proposal=proposal_2,
            passages=merged_passages,
            local_cases=merged_cases,
            shared_cases=admitted_shared_cases,
            ledger=ledger_2,
        )
        if stop_reason == "resolved_on_initial_pass" and (new_passages or new_cases):
            stop_reason = "enriched_via_targeted_retrieval"
        lead_2 = eff_proposal.hypotheses[0].suspected_cause if eff_proposal.hypotheses else "unresolved"
        unc_2 = eff_proposal.hypotheses[0].uncertainty if eff_proposal.hypotheses else "unresolved"
        trace.append(
            _trace_step(
                6,
                "root_cause_analysis",
                "llm_or_constrained_reasoner",
                received=f"Merged Pass-1+Pass-2 ledger ({len(ledger_2)} entries)",
                action=f"Pass-2 evaluation finalized '{lead_2}' (uncertainty={unc_2}; stop_reason={stop_reason}).",
                passed_onward=f"Leading={lead_2}, uncertainty={unc_2}",
                handoff_to="recommendation",
            )
        )
    else:
        trace.append(
            _trace_step(
                4,
                "root_cause_analysis",
                "llm_or_constrained_reasoner",
                received=f"Evidence ledger ({len(ledger_1)} entries)",
                action=f"Pass-1 evaluation produced '{lead_1}' (uncertainty={unc_1}) without requiring secondary retrieval.",
                passed_onward=f"Leading={lead_1}, uncertainty={unc_1}",
                handoff_to="recommendation",
            )
        )

    rec_step_num = len(trace) + 1
    top_rec = eff_proposal.recommendations[0].action if eff_proposal.recommendations else "Continue monitoring"
    trace.append(
        _trace_step(
            rec_step_num,
            "recommendation",
            "llm_or_advisory_rule",
            received=f"Final hypotheses + stop_reason={stop_reason}",
            action=f"Generated cited advisory recommendation (subject to human review): {top_rec}",
            passed_onward=top_rec,
            handoff_to="report_and_chat",
        )
    )
    trace.append(
        _trace_step(
            rec_step_num + 1,
            "report_and_chat",
            "grounded_synthesis",
            received="Validated findings, citations, and bounded multi-agent trace",
            action="Packaged investigation record for grounded engineer Q&A, report export, and review sign-off.",
            passed_onward="Ready for engineer review and report generation",
            handoff_to="engineer_decision",
        )
    )

    eff_proposal = replace(
        eff_proposal,
        agent_trace=tuple(trace),
        stop_reason=stop_reason,
    )
    return eff_context, eff_proposal, tuple(trace), stop_reason
