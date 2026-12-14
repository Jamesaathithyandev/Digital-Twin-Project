"""Test-only in-memory storage for engineer reviews and intervention outcomes.

WARNING: Non-persistent storage for unit testing only.
"""

from __future__ import annotations

from typing import Dict, List

from digital_twin.features.case_review.domain import EngineerReview, InterventionOutcome


class TestOnlyInMemoryCaseReviewRepository:
    """In-memory append-only store for reviews and intervention outcomes."""

    def __init__(self) -> None:
        self.reviews_by_job: Dict[str, List[EngineerReview]] = {}
        self.outcomes_by_job: Dict[str, List[InterventionOutcome]] = {}

    def append_review(self, review: EngineerReview) -> None:
        self.reviews_by_job.setdefault(review.job_id, []).append(review)

    def list_reviews(self, job_id: str) -> List[EngineerReview]:
        return list(self.reviews_by_job.get(job_id, ()))

    def append_outcome(self, outcome: InterventionOutcome) -> None:
        self.outcomes_by_job.setdefault(outcome.job_id, []).append(outcome)

    def list_outcomes(self, job_id: str) -> List[InterventionOutcome]:
        return list(self.outcomes_by_job.get(job_id, ()))
