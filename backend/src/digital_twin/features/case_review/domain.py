"""Domain models for engineer diagnosis review and intervention outcomes.

CDT Stage 07 (Document 006 FR-09-10, FR-17, Document 009 §4, Document 012 §§2-4).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Tuple


@dataclass(frozen=True)
class EngineerReview:
    """Append-only human engineer review record preserving original AI finding."""

    review_id: str
    job_id: str
    tenant_id: str
    machine_id: str
    original_diagnosis_id: str
    original_leading_cause: Optional[str]
    decision: str  # "confirmed", "corrected", "unresolved"
    final_cause: Optional[str]
    rationale: str
    reviewer_user_id: str
    reviewed_at: str
    supporting_evidence_ids: Tuple[str, ...] = field(default_factory=tuple)
    promoted_local_case_id: Optional[str] = None
    promoted_local_case_version: Optional[str] = None


@dataclass(frozen=True)
class InterventionOutcome:
    """Recorded field maintenance intervention and observed outcome for an investigation."""

    outcome_id: str
    job_id: str
    tenant_id: str
    machine_id: str
    intervention_taken: str
    observed_result: str
    resolved_fault: Optional[bool]
    recorded_by_user_id: str
    recorded_at: str
