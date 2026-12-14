"""Case review and validated local experience lifecycle service.

CDT Stage 07 (Document 006 FR-09-10, FR-17, Document 012 §§2-4, Document 020 VT-06):
- Supports distinct 'confirmed', 'corrected', and 'unresolved' engineer review outcomes.
- Preserves original generated finding and chronological history without rewriting prior entries.
- Records subsequent interventions and observed outcomes independently.
- Promotes confirmed/corrected experience into validated local cases for future distinct
  incidents while keeping unresolved findings ineligible for retrieval and publication.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Callable, List, Optional, Tuple

from digital_twin.features.case_review.domain import EngineerReview, InterventionOutcome
from digital_twin.features.case_review.repository import TestOnlyInMemoryCaseReviewRepository
from digital_twin.features.diagnosis.domain import StructuredDiagnosis
from digital_twin.features.investigations.domain import InvestigationJob
from digital_twin.features.knowledge.domain import LocalCaseRecord
from digital_twin.features.knowledge.service import KnowledgeService


class CaseReviewService:
    """Service coordinating human engineer review, outcomes, and validated local experience."""

    def __init__(
        self,
        knowledge_service: KnowledgeService,
        repository: Optional[object] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._knowledge = knowledge_service
        self._repo = repository or TestOnlyInMemoryCaseReviewRepository()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock

    def _now_iso(self) -> str:
        dt = self._clock()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    def _next_local_case_version(self, case_id: str, tenant_id: str) -> Tuple[str, Optional[LocalCaseRecord]]:
        existing = [
            c
            for c in self._knowledge._repo.list_local_cases(tenant_id=tenant_id)
            if c.case_id == case_id
        ]
        if not existing:
            return "1.0", None
        latest = existing[-1]
        major = len(existing) + 1
        return f"{major}.0", latest

    def submit_review(
        self,
        job: InvestigationJob,
        finding: StructuredDiagnosis,
        decision: str,
        rationale: str,
        reviewer_user_id: str,
        *,
        corrected_cause: Optional[str] = None,
        supporting_evidence_ids: Tuple[str, ...] = (),
        fault_signature: Optional[str] = None,
        operating_regime: str = "nominal",
        machine_category: str = "induction_motor",
        component_inventory: Tuple[str, ...] = (),
        sensor_capabilities: Tuple[str, ...] = (),
        observed_features: Tuple[str, ...] = (),
        replay_family_id: Optional[str] = None,
    ) -> EngineerReview:
        """Record an append-only engineer review decision and update local case eligibility."""
        norm_decision = (decision or "").strip().lower()
        if norm_decision not in ("confirmed", "corrected", "unresolved"):
            raise ValueError(
                f"Invalid review decision '{decision}': expected 'confirmed', 'corrected', or 'unresolved'"
            )
        clean_rationale = (rationale or "").strip()
        if not clean_rationale:
            raise ValueError("Review rationale is required and cannot be empty")

        if norm_decision == "confirmed":
            if not finding.leading_cause or finding.leading_cause.lower() == "unresolved":
                raise ValueError(
                    "Cannot confirm an unresolved diagnosis; use 'corrected' with an explicit cause or keep 'unresolved'"
                )
            final_cause: Optional[str] = finding.leading_cause
        elif norm_decision == "corrected":
            clean_cause = (corrected_cause or "").strip()
            if not clean_cause or clean_cause.lower() == "unresolved":
                raise ValueError("A 'corrected' review requires a specific non-empty corrected_cause")
            final_cause = clean_cause
        else:
            final_cause = None

        case_id = f"lcase-{job.job_id}"
        next_version, prev_case = self._next_local_case_version(case_id, job.tenant_id)
        promoted_case_id: Optional[str] = None
        promoted_case_version: Optional[str] = None

        if prev_case is not None and prev_case.status == "validated":
            self._knowledge.retire_local_case(prev_case.case_id, prev_case.version)

        if final_cause is not None:
            sig = fault_signature or (
                finding.hypotheses[0].rationale if finding.hypotheses else f"{final_cause} event on {job.machine_id}"
            )
            obs_feats = observed_features or (job.evidence_snapshot.channel,)
            self._knowledge.record_local_case(
                case_id=case_id,
                version=next_version,
                tenant_id=job.tenant_id,
                machine_id=job.machine_id,
                source_incident_id=job.job_id,
                source_provenance=job.evidence_snapshot.source_provenance or "simulated",
                operating_regime=operating_regime,
                machine_category=machine_category,
                component_inventory=component_inventory or ("stator", "rotor", "bearing"),
                sensor_capabilities=sensor_capabilities or (job.evidence_snapshot.channel,),
                observed_features=obs_feats,
                fault_signature=sig,
                confirmed_cause=final_cause,
                intervention="",
                observed_outcome="",
                evidence_refs=tuple(supporting_evidence_ids or finding.hypotheses[0].supporting_evidence_ids if finding.hypotheses else ()),
                replay_family_id=replay_family_id,
            )
            self._knowledge.validate_local_case(
                case_id=case_id,
                version=next_version,
                validated_by=reviewer_user_id,
                confirmed_cause=final_cause,
            )
            promoted_case_id = case_id
            promoted_case_version = next_version

        review = EngineerReview(
            review_id=f"rev-{uuid.uuid4().hex[:12]}",
            job_id=job.job_id,
            tenant_id=job.tenant_id,
            machine_id=job.machine_id,
            original_diagnosis_id=finding.diagnosis_id,
            original_leading_cause=finding.leading_cause,
            decision=norm_decision,
            final_cause=final_cause,
            rationale=clean_rationale,
            reviewer_user_id=reviewer_user_id,
            reviewed_at=self._now_iso(),
            supporting_evidence_ids=tuple(supporting_evidence_ids),
            promoted_local_case_id=promoted_case_id,
            promoted_local_case_version=promoted_case_version,
        )
        self._repo.append_review(review)
        return review

    def record_outcome(
        self,
        job: InvestigationJob,
        intervention_taken: str,
        observed_result: str,
        recorded_by_user_id: str,
        *,
        resolved_fault: Optional[bool] = None,
    ) -> InterventionOutcome:
        """Append an observed maintenance intervention outcome and version-enrich validated local case."""
        clean_action = (intervention_taken or "").strip()
        clean_obs = (observed_result or "").strip()
        if not clean_action or not clean_obs:
            raise ValueError("Both intervention_taken and observed_result are required")

        outcome = InterventionOutcome(
            outcome_id=f"out-{uuid.uuid4().hex[:12]}",
            job_id=job.job_id,
            tenant_id=job.tenant_id,
            machine_id=job.machine_id,
            intervention_taken=clean_action,
            observed_result=clean_obs,
            resolved_fault=resolved_fault,
            recorded_by_user_id=recorded_by_user_id,
            recorded_at=self._now_iso(),
        )
        self._repo.append_outcome(outcome)

        # If an engineer already validated a local case for this job, create a new version carrying intervention/outcome
        case_id = f"lcase-{job.job_id}"
        next_version, prev_case = self._next_local_case_version(case_id, job.tenant_id)
        if prev_case is not None and prev_case.status == "validated" and prev_case.confirmed_cause:
            self._knowledge.retire_local_case(prev_case.case_id, prev_case.version)
            self._knowledge.record_local_case(
                case_id=case_id,
                version=next_version,
                tenant_id=prev_case.tenant_id,
                machine_id=prev_case.machine_id,
                source_incident_id=prev_case.source_incident_id,
                source_provenance=prev_case.source_provenance,
                operating_regime=prev_case.operating_regime,
                machine_category=prev_case.machine_category,
                component_inventory=prev_case.component_inventory,
                sensor_capabilities=prev_case.sensor_capabilities,
                observed_features=prev_case.observed_features,
                fault_signature=prev_case.fault_signature,
                confirmed_cause=prev_case.confirmed_cause,
                intervention=clean_action,
                observed_outcome=clean_obs,
                evidence_refs=prev_case.evidence_refs,
                applicability_limits=prev_case.applicability_limits,
                replay_family_id=prev_case.replay_family_id,
            )
            self._knowledge.validate_local_case(
                case_id=case_id,
                version=next_version,
                validated_by=recorded_by_user_id,
                confirmed_cause=prev_case.confirmed_cause,
            )

        return outcome

    def list_reviews(self, job_id: str) -> List[EngineerReview]:
        return self._repo.list_reviews(job_id)

    def list_outcomes(self, job_id: str) -> List[InterventionOutcome]:
        return self._repo.list_outcomes(job_id)

    def get_latest_validated_local_case(
        self, job_id: str, tenant_id: str
    ) -> Optional[LocalCaseRecord]:
        case_id = f"lcase-{job_id}"
        matches = [
            c
            for c in self._knowledge._repo.list_local_cases(tenant_id=tenant_id)
            if c.case_id == case_id and c.status == "validated"
        ]
        return matches[-1] if matches else None
