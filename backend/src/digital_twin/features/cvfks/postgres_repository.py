"""PostgreSQL repository implementation for CVFKS candidate pools and decision traces."""

from __future__ import annotations

import json
from typing import List, Optional, Tuple

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.cvfks.domain import (
    CandidateDecisionRecord,
    CandidatePoolSnapshot,
)


class PostgresCvfksRepository:
    """PostgreSQL persistence for common D1/D2 candidate pools and CVFKS compatibility decisions."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def save_pool(self, snapshot: CandidatePoolSnapshot) -> None:
        refs_payload = [[c_id, c_ver] for c_id, c_ver in snapshot.candidate_refs]
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cvfks_candidate_pools (
                    pool_id, job_id, tenant_id, machine_id, variant, pool_hash,
                    candidate_refs_json, policy_version, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (pool_id) DO NOTHING
                """,
                (
                    snapshot.pool_id,
                    snapshot.job_id,
                    snapshot.tenant_id,
                    snapshot.machine_id,
                    snapshot.variant,
                    snapshot.pool_hash,
                    json.dumps(refs_payload),
                    snapshot.policy_version,
                    snapshot.created_at,
                ),
            )

    def save_decisions(self, decisions: List[CandidateDecisionRecord]) -> None:
        if not decisions:
            return
        with self._db.transaction() as conn:
            for d in decisions:
                conn.execute(
                    """
                    INSERT INTO cvfks_compatibility_decisions (
                        decision_id, pool_id, job_id, case_id, case_version, outcome,
                        failed_checks_json, reasons_json, score, m_score, f_score,
                        o_score, e_score, ordinary_relevance, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (decision_id) DO NOTHING
                    """,
                    (
                        d.decision_id,
                        d.pool_id,
                        d.job_id,
                        d.case_id,
                        d.case_version,
                        d.outcome,
                        json.dumps(list(d.failed_checks)),
                        json.dumps(list(d.reasons)),
                        d.score,
                        d.m_score,
                        d.f_score,
                        d.o_score,
                        d.e_score,
                        d.ordinary_relevance,
                        d.created_at,
                    ),
                )

    def get_pool(self, pool_id: str) -> Optional[CandidatePoolSnapshot]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT pool_id, job_id, tenant_id, machine_id, variant, pool_hash,
                       candidate_refs_json, policy_version, created_at
                FROM cvfks_candidate_pools
                WHERE pool_id = %s
                """,
                (pool_id,),
            ).fetchone()
        if row is None:
            return None
        refs_raw = json.loads(row[6]) if isinstance(row[6], str) else row[6]
        refs = tuple((str(pair[0]), str(pair[1])) for pair in (refs_raw or ()))
        return CandidatePoolSnapshot(
            pool_id=row[0],
            job_id=row[1],
            tenant_id=row[2],
            machine_id=row[3],
            variant=row[4],
            pool_hash=row[5],
            candidate_refs=refs,
            policy_version=row[7],
            created_at=row[8],
        )

    def list_decisions(self, pool_id: str) -> List[CandidateDecisionRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT decision_id, pool_id, job_id, case_id, case_version, outcome,
                       failed_checks_json, reasons_json, score, m_score, f_score,
                       o_score, e_score, ordinary_relevance, created_at
                FROM cvfks_compatibility_decisions
                WHERE pool_id = %s
                ORDER BY seq ASC
                """,
                (pool_id,),
            ).fetchall()
        results: List[CandidateDecisionRecord] = []
        for r in rows:
            failed = json.loads(r[6]) if isinstance(r[6], str) else r[6]
            reasons = json.loads(r[7]) if isinstance(r[7], str) else r[7]
            results.append(
                CandidateDecisionRecord(
                    decision_id=r[0],
                    pool_id=r[1],
                    job_id=r[2],
                    case_id=r[3],
                    case_version=r[4],
                    source_alias="",
                    confirmed_cause="",
                    outcome=r[5],
                    failed_checks=tuple(failed or ()),
                    reasons=tuple(reasons or ()),
                    score=r[8],
                    m_score=r[9],
                    f_score=r[10],
                    o_score=r[11],
                    e_score=r[12],
                    ordinary_relevance=float(r[13] or 0.0),
                    created_at=r[14],
                )
            )
        return results
