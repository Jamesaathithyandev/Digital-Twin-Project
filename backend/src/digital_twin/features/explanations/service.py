"""Explainable AI presentation assembler matching Document 012 §§2-4.

Separates measured observations, anomaly assessments, structured AI hypotheses,
citation audit results, external CVFKS assessment, and append-only engineer reviews.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional, Sequence

from digital_twin.features.case_review.domain import EngineerReview, InterventionOutcome
from digital_twin.features.diagnosis.domain import StructuredDiagnosis
from digital_twin.features.knowledge.domain import LocalCaseRecord
from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationJob,
    InvestigationResult,
)


def assemble_investigation_explanation(
    job: InvestigationJob,
    attempts: Sequence[InvestigationAttempt],
    result: Optional[InvestigationResult],
    finding: Optional[StructuredDiagnosis],
    reviews: Sequence[EngineerReview],
    outcomes: Sequence[InterventionOutcome],
    external_assessment: Optional[Dict[str, Any]] = None,
    *,
    validated_case: Optional[LocalCaseRecord] = None,
) -> Dict[str, Any]:
    """Assemble full multi-layer explainable view dictionary for API/UI consumption."""
    snap = job.evidence_snapshot
    latest_review = reviews[-1] if reviews else None

    if finding is not None:
        diag_block: Dict[str, Any] = {
            "diagnosis_id": finding.diagnosis_id,
            "status": finding.status,
            "leading_cause": finding.leading_cause,
            "uncertainty": finding.uncertainty,
            "uncertainty_reason": finding.uncertainty_reason,
            "model_version": finding.model_version,
            "prompt_version": finding.prompt_version,
            "model_is_substitute": finding.model_is_substitute,
            "created_at": finding.created_at,
            "hypotheses": [asdict(h) for h in finding.hypotheses],
            "recommendations": [asdict(r) for r in finding.recommendations],
            "evidence_ledger": [asdict(e) for e in finding.evidence_ledger],
            "limitations": list(finding.limitations),
            "citation_audit": dict(finding.citation_audit),
            "agent_trace": [dict(step) for step in finding.agent_trace],
            "stop_reason": finding.stop_reason,
        }
    elif result is not None:
        diag_block = {
            "diagnosis_id": result.result_id,
            "status": "generated",
            "leading_cause": result.suspected_cause,
            "uncertainty": result.uncertainty,
            "uncertainty_reason": result.uncertainty_reason,
            "model_version": result.model_version,
            "prompt_version": result.prompt_version,
            "model_is_substitute": result.model_is_substitute,
            "created_at": result.created_at,
            "hypotheses": [],
            "recommendations": [],
            "evidence_ledger": [],
            "limitations": list(result.limitations),
            "citation_audit": {"total_cited": len(result.evidence_refs_used), "valid_cited": len(result.evidence_refs_used), "invalid_refs": [], "downgraded_claims": []},
            "agent_trace": [],
            "stop_reason": "",
        }
    else:
        diag_block = {
            "diagnosis_id": None,
            "status": "unavailable" if job.status == "failed" else job.status,
            "leading_cause": None,
            "uncertainty": "unresolved",
            "uncertainty_reason": job.last_error or "Diagnostic finding pending worker completion.",
            "model_version": None,
            "prompt_version": None,
            "model_is_substitute": True,
            "created_at": None,
            "hypotheses": [],
            "recommendations": [],
            "evidence_ledger": [],
            "limitations": [job.last_error] if job.last_error else [],
            "citation_audit": {"total_cited": 0, "valid_cited": 0, "invalid_refs": [], "downgraded_claims": []},
            "agent_trace": [],
            "stop_reason": "",
        }

    ext_block = external_assessment or {
        "mode": "local_only",
        "pool_id": None,
        "admitted_count": 0,
        "withheld_count": 0,
        "decisions": [],
        "fallback_reason": (
            f"Variant {job.variant} uses local evidence only."
            if job.variant in ("A", "B", "C")
            else "No external cases evaluated."
        ),
    }

    return {
        "job_id": job.job_id,
        "tenant_id": job.tenant_id,
        "machine_id": job.machine_id,
        "status": job.status,
        "variant": job.variant,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "usable_result_id": job.usable_result_id,
        "last_error": job.last_error,
        "context": {
            "run_scope": snap.run_scope,
            "channel": snap.channel,
            "start_time": snap.start_time,
            "end_time": snap.end_time,
            "cutoff_time": snap.cutoff_time,
            "source_provenance": snap.source_provenance,
            "profile_version": snap.profile_version,
            "configuration_version": snap.configuration_version,
            "baseline_id": snap.baseline_id,
            "baseline_version": snap.baseline_version,
            "observations_count": snap.observations_count,
            "event_ids": list(snap.event_ids),
        },
        "attempts": [asdict(a) for a in attempts],
        "original_finding": diag_block,
        "external_case_assessment": ext_block,
        "human_review": {
            "current_decision": latest_review.decision if latest_review else "pending_review",
            "final_cause": latest_review.final_cause if latest_review else None,
            "reviews": [asdict(r) for r in reviews],
            "outcomes": [asdict(o) for o in outcomes],
            "validated_local_case_id": validated_case.case_id if validated_case else None,
            "validated_local_case_version": validated_case.version if validated_case else None,
        },
    }
