"""PostgreSQL repository implementation for append-only engineer reviews and outcomes."""

from __future__ import annotations

import json
from typing import List, Tuple

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.case_review.domain import EngineerReview, InterventionOutcome


def _tuple_str(raw) -> Tuple[str, ...]:
    items = raw if isinstance(raw, list) else json.loads(raw)
    return tuple(str(x) for x in items)


class PostgresCaseReviewRepository:
    """PostgreSQL-backed append-only repository for engineer reviews and outcomes."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def append_review(self, review: EngineerReview) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO engineer_reviews (
                    review_id, job_id, tenant_id, machine_id, original_diagnosis_id,
                    original_leading_cause, decision, final_cause, rationale,
                    supporting_evidence_ids_json, reviewer_user_id, reviewed_at,
                    promoted_local_case_id, promoted_local_case_version
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                """,
                (
                    review.review_id,
                    review.job_id,
                    review.tenant_id,
                    review.machine_id,
                    review.original_diagnosis_id,
                    review.original_leading_cause,
                    review.decision,
                    review.final_cause,
                    review.rationale,
                    json.dumps(list(review.supporting_evidence_ids)),
                    review.reviewer_user_id,
                    review.reviewed_at,
                    review.promoted_local_case_id,
                    review.promoted_local_case_version,
                ),
            )

    def list_reviews(self, job_id: str) -> List[EngineerReview]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT review_id, job_id, tenant_id, machine_id, original_diagnosis_id,
                       original_leading_cause, decision, final_cause, rationale,
                       supporting_evidence_ids_json, reviewer_user_id, reviewed_at,
                       promoted_local_case_id, promoted_local_case_version
                FROM engineer_reviews
                WHERE job_id = %s
                ORDER BY seq ASC
                """,
                (job_id,),
            ).fetchall()
        return [
            EngineerReview(
                review_id=r[0],
                job_id=r[1],
                tenant_id=r[2],
                machine_id=r[3],
                original_diagnosis_id=r[4],
                original_leading_cause=r[5],
                decision=r[6],
                final_cause=r[7],
                rationale=r[8],
                supporting_evidence_ids=_tuple_str(r[9]),
                reviewer_user_id=r[10],
                reviewed_at=r[11],
                promoted_local_case_id=r[12],
                promoted_local_case_version=r[13],
            )
            for r in rows
        ]

    def append_outcome(self, outcome: InterventionOutcome) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO intervention_outcomes (
                    outcome_id, job_id, tenant_id, machine_id, intervention_taken,
                    observed_result, resolved_fault, recorded_by_user_id, recorded_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    outcome.outcome_id,
                    outcome.job_id,
                    outcome.tenant_id,
                    outcome.machine_id,
                    outcome.intervention_taken,
                    outcome.observed_result,
                    outcome.resolved_fault,
                    outcome.recorded_by_user_id,
                    outcome.recorded_at,
                ),
            )

    def list_outcomes(self, job_id: str) -> List[InterventionOutcome]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT outcome_id, job_id, tenant_id, machine_id, intervention_taken,
                       observed_result, resolved_fault, recorded_by_user_id, recorded_at
                FROM intervention_outcomes
                WHERE job_id = %s
                ORDER BY seq ASC
                """,
                (job_id,),
            ).fetchall()
        return [
            InterventionOutcome(
                outcome_id=r[0],
                job_id=r[1],
                tenant_id=r[2],
                machine_id=r[3],
                intervention_taken=r[4],
                observed_result=r[5],
                resolved_fault=r[6],
                recorded_by_user_id=r[7],
                recorded_at=r[8],
            )
            for r in rows
        ]
