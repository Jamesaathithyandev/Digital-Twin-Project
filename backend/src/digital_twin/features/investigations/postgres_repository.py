"""PostgreSQL repository implementation for investigation jobs, attempts, and usable results.

Uses FOR UPDATE SKIP LOCKED for safe concurrent worker claiming, UNIQUE constraints for
idempotency and single-result-per-job enforcement, and row locks for attempt fencing.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

import psycopg

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationEvidenceSnapshot,
    InvestigationJob,
    InvestigationJobRequestInputs,
    InvestigationResult,
)
from digital_twin.features.twins.service import ObservationReference, parse_iso_timestamp


def _ref_to_dict(r: ObservationReference) -> Dict[str, Any]:
    return {
        "source_id": r.source_id,
        "run_scope": r.run_scope,
        "event_id": r.event_id,
        "provenance": r.provenance,
        "profile_version": r.profile_version,
    }


def _dict_to_ref(d: Dict[str, Any]) -> ObservationReference:
    return ObservationReference(
        source_id=d["source_id"],
        run_scope=d["run_scope"],
        event_id=d["event_id"],
        provenance=d.get("provenance"),
        profile_version=d.get("profile_version"),
    )


def _snapshot_to_json(snap: InvestigationEvidenceSnapshot) -> str:
    return json.dumps(
        {
            "machine_id": snap.machine_id,
            "run_scope": snap.run_scope,
            "start_time": snap.start_time,
            "end_time": snap.end_time,
            "cutoff_time": snap.cutoff_time,
            "references": [_ref_to_dict(r) for r in snap.references],
            "source_provenance": snap.source_provenance,
            "channel": snap.channel,
            "profile_version": snap.profile_version,
            "baseline_id": snap.baseline_id,
            "baseline_version": snap.baseline_version,
            "configuration_version": snap.configuration_version,
        }
    )


def _json_to_snapshot(raw: Any) -> InvestigationEvidenceSnapshot:
    d = raw if isinstance(raw, dict) else json.loads(raw)
    return InvestigationEvidenceSnapshot(
        machine_id=d["machine_id"],
        run_scope=d["run_scope"],
        start_time=d["start_time"],
        end_time=d["end_time"],
        cutoff_time=d["cutoff_time"],
        references=tuple(_dict_to_ref(r) for r in d.get("references", ())),
        source_provenance=d.get("source_provenance"),
        channel=d.get("channel", "temperature"),
        profile_version=d.get("profile_version"),
        baseline_id=d.get("baseline_id"),
        baseline_version=d.get("baseline_version"),
        configuration_version=d.get("configuration_version"),
    )


def _inputs_to_json(inp: InvestigationJobRequestInputs) -> str:
    return json.dumps(
        {
            "tenant_id": inp.tenant_id,
            "machine_id": inp.machine_id,
            "run_scope": inp.run_scope,
            "start_time": inp.start_time,
            "end_time": inp.end_time,
            "cutoff_time": inp.cutoff_time,
            "channel": inp.channel,
            "references": [_ref_to_dict(r) for r in inp.references],
            "source_provenance": inp.source_provenance,
            "profile_version": inp.profile_version,
            "baseline_id": inp.baseline_id,
            "baseline_version": inp.baseline_version,
            "configuration_version": inp.configuration_version,
            "variant": inp.variant,
            "job_id": inp.job_id,
            "simulation_request": (
                [list(pair) for pair in inp.simulation_request]
                if inp.simulation_request is not None
                else None
            ),
        }
    )


def _json_to_inputs(raw: Any) -> Optional[InvestigationJobRequestInputs]:
    if raw is None:
        return None
    d = raw if isinstance(raw, dict) else json.loads(raw)
    return InvestigationJobRequestInputs(
        tenant_id=d["tenant_id"],
        machine_id=d["machine_id"],
        run_scope=d["run_scope"],
        start_time=d["start_time"],
        end_time=d["end_time"],
        cutoff_time=d["cutoff_time"],
        channel=d["channel"],
        references=tuple(_dict_to_ref(r) for r in d.get("references", ())),
        source_provenance=d.get("source_provenance"),
        profile_version=d.get("profile_version"),
        baseline_id=d.get("baseline_id"),
        baseline_version=d.get("baseline_version"),
        configuration_version=d.get("configuration_version"),
        variant=d.get("variant", "C"),
        job_id=d.get("job_id"),
        simulation_request=(
            tuple((str(item[0]), str(item[1])) for item in d["simulation_request"])
            if d.get("simulation_request") is not None
            else None
        ),
    )


_JOB_COLS = (
    "job_id, tenant_id, machine_id, status, created_at, evidence_snapshot_json, "
    "idempotency_key, variant, created_by_user_id, current_attempt_id, attempt_count, "
    "max_attempts, usable_result_id, last_error, updated_at"
)


def _row_to_job(row: Tuple[Any, ...]) -> InvestigationJob:
    return InvestigationJob(
        job_id=row[0],
        tenant_id=row[1],
        machine_id=row[2],
        status=row[3],
        created_at=row[4],
        evidence_snapshot=_json_to_snapshot(row[5]),
        idempotency_key=row[6],
        variant=row[7],
        created_by_user_id=row[8],
        current_attempt_id=row[9],
        attempt_count=int(row[10]),
        max_attempts=int(row[11]),
        usable_result_id=row[12],
        last_error=row[13],
        updated_at=row[14],
    )


_ATTEMPT_COLS = (
    "attempt_id, job_id, tenant_id, attempt_number, worker_id, status, started_at, "
    "lease_expires_at, completed_at, model_version, prompt_version, retrieval_config_version, "
    "failure_reason, error_code"
)


def _row_to_attempt(row: Tuple[Any, ...]) -> InvestigationAttempt:
    return InvestigationAttempt(
        attempt_id=row[0],
        job_id=row[1],
        tenant_id=row[2],
        attempt_number=int(row[3]),
        worker_id=row[4],
        status=row[5],
        started_at=row[6],
        lease_expires_at=row[7],
        completed_at=row[8],
        model_version=row[9],
        prompt_version=row[10],
        retrieval_config_version=row[11],
        failure_reason=row[12],
        error_code=row[13],
    )


_RESULT_COLS = (
    "result_id, job_id, tenant_id, machine_id, attempt_id, variant, suspected_cause, "
    "summary, uncertainty, uncertainty_reason, model_version, prompt_version, "
    "retrieval_config_version, evidence_refs_used_json, limitations_json, created_at, model_is_substitute"
)


def _row_to_result(row: Tuple[Any, ...]) -> InvestigationResult:
    refs = row[13] if isinstance(row[13], list) else json.loads(row[13])
    lims = row[14] if isinstance(row[14], list) else json.loads(row[14])
    return InvestigationResult(
        result_id=row[0],
        job_id=row[1],
        tenant_id=row[2],
        machine_id=row[3],
        attempt_id=row[4],
        variant=row[5],
        suspected_cause=row[6],
        summary=row[7],
        uncertainty=row[8],
        uncertainty_reason=row[9],
        model_version=row[10],
        prompt_version=row[11],
        retrieval_config_version=row[12],
        evidence_refs_used=tuple(refs),
        limitations=tuple(lims),
        created_at=row[15],
        model_is_substitute=bool(row[16]),
    )


class PostgresInvestigationRepository:
    """PostgreSQL-backed investigation repository supporting concurrent claiming & idempotency."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def save(
        self,
        job: InvestigationJob,
        request_inputs: Optional[InvestigationJobRequestInputs] = None,
    ) -> None:
        snap_json = _snapshot_to_json(job.evidence_snapshot)
        inputs_json = _inputs_to_json(request_inputs) if request_inputs is not None else None
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO investigation_jobs (
                            job_id, tenant_id, machine_id, status, created_at,
                            evidence_snapshot_json, idempotency_key, idempotency_requests_json,
                            variant, created_by_user_id, current_attempt_id, attempt_count,
                            max_attempts, usable_result_id, last_error, updated_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (job_id) DO UPDATE SET
                            status = EXCLUDED.status,
                            current_attempt_id = EXCLUDED.current_attempt_id,
                            attempt_count = EXCLUDED.attempt_count,
                            max_attempts = EXCLUDED.max_attempts,
                            usable_result_id = EXCLUDED.usable_result_id,
                            last_error = EXCLUDED.last_error,
                            updated_at = EXCLUDED.updated_at
                        """,
                        (
                            job.job_id,
                            job.tenant_id,
                            job.machine_id,
                            job.status,
                            job.created_at,
                            snap_json,
                            job.idempotency_key,
                            inputs_json,
                            job.variant,
                            job.created_by_user_id,
                            job.current_attempt_id,
                            job.attempt_count,
                            job.max_attempts,
                            job.usable_result_id,
                            job.last_error,
                            job.updated_at,
                        ),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError(
                    f"Conflicting payload or concurrent duplicate for investigation job '{job.job_id}' "
                    f"(idempotency_key='{job.idempotency_key}')"
                ) from exc

    def get_by_id(self, job_id: str) -> Optional[InvestigationJob]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s",
                (job_id,),
            ).fetchone()
        return _row_to_job(row) if row is not None else None

    def get_by_idempotency_key(
        self, tenant_id: str, idempotency_key: str
    ) -> Optional[InvestigationJob]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"""
                SELECT {_JOB_COLS} FROM investigation_jobs
                WHERE tenant_id = %s AND idempotency_key = %s
                """,
                (tenant_id, idempotency_key),
            ).fetchone()
        return _row_to_job(row) if row is not None else None

    def get_idempotency_request(
        self, tenant_id: str, idempotency_key: str
    ) -> Optional[InvestigationJobRequestInputs]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT idempotency_requests_json FROM investigation_jobs
                WHERE tenant_id = %s AND idempotency_key = %s
                """,
                (tenant_id, idempotency_key),
            ).fetchone()
        return _json_to_inputs(row[0]) if row is not None else None

    def list_jobs(self, tenant_id: Optional[str] = None) -> List[InvestigationJob]:
        with self._db.transaction() as conn:
            if tenant_id is not None:
                rows = conn.execute(
                    f"""
                    SELECT {_JOB_COLS} FROM investigation_jobs
                    WHERE tenant_id = %s
                    ORDER BY created_at ASC, job_id ASC
                    """,
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {_JOB_COLS} FROM investigation_jobs ORDER BY created_at ASC, job_id ASC"
                ).fetchall()
        return [_row_to_job(r) for r in rows]

    def claim_next_job(
        self,
        worker_id: str,
        now_iso: str,
        lease_expires_at_iso: str,
        model_version: str = "deterministic-substitute-v1",
        prompt_version: str = "v1.0",
        retrieval_config_version: str = "v1.0",
        tenant_id: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> Optional[Tuple[InvestigationJob, InvestigationAttempt]]:
        now_dt = parse_iso_timestamp(now_iso)
        with self._db.transaction() as conn:
            clauses = ["usable_result_id IS NULL", "status IN ('queued', 'running')"]
            params: List[Any] = []
            if tenant_id is not None:
                clauses.append("tenant_id = %s")
                params.append(tenant_id)
            if job_id is not None:
                clauses.append("job_id = %s")
                params.append(job_id)

            where_sql = " AND ".join(clauses)
            rows = conn.execute(
                f"""
                SELECT {_JOB_COLS}
                FROM investigation_jobs
                WHERE {where_sql}
                ORDER BY created_at ASC, job_id ASC
                FOR UPDATE SKIP LOCKED
                """,
                tuple(params),
            ).fetchall()

            for row in rows:
                job = _row_to_job(row)
                if job.status == "queued":
                    if job.attempt_count >= job.max_attempts:
                        conn.execute(
                            """
                            UPDATE investigation_jobs
                            SET status = 'failed', current_attempt_id = NULL,
                                last_error = COALESCE(last_error, 'Retry limit exhausted'),
                                updated_at = %s
                            WHERE job_id = %s
                            """,
                            (now_iso, job.job_id),
                        )
                        continue
                    return self._issue_attempt_conn(
                        conn=conn,
                        job=job,
                        worker_id=worker_id,
                        now_iso=now_iso,
                        lease_expires_at_iso=lease_expires_at_iso,
                        model_version=model_version,
                        prompt_version=prompt_version,
                        retrieval_config_version=retrieval_config_version,
                    )

                if job.status == "running" and job.current_attempt_id:
                    att_row = conn.execute(
                        f"SELECT {_ATTEMPT_COLS} FROM investigation_attempts WHERE attempt_id = %s FOR UPDATE",
                        (job.current_attempt_id,),
                    ).fetchone()
                    if att_row is None:
                        continue
                    active_att = _row_to_attempt(att_row)
                    lease_dt = parse_iso_timestamp(active_att.lease_expires_at)
                    if now_dt < lease_dt:
                        continue

                    conn.execute(
                        """
                        UPDATE investigation_attempts
                        SET status = 'lease_expired',
                            completed_at = %s,
                            failure_reason = 'Worker lease expired before completion',
                            error_code = 'lease_expired'
                        WHERE attempt_id = %s
                        """,
                        (now_iso, active_att.attempt_id),
                    )
                    if job.attempt_count >= job.max_attempts:
                        conn.execute(
                            """
                            UPDATE investigation_jobs
                            SET status = 'failed',
                                current_attempt_id = NULL,
                                last_error = 'Worker lease expired; max attempts exhausted',
                                updated_at = %s
                            WHERE job_id = %s
                            """,
                            (now_iso, job.job_id),
                        )
                        continue

                    return self._issue_attempt_conn(
                        conn=conn,
                        job=job,
                        worker_id=worker_id,
                        now_iso=now_iso,
                        lease_expires_at_iso=lease_expires_at_iso,
                        model_version=model_version,
                        prompt_version=prompt_version,
                        retrieval_config_version=retrieval_config_version,
                    )
        return None

    def _issue_attempt_conn(
        self,
        conn: psycopg.Connection,
        job: InvestigationJob,
        worker_id: str,
        now_iso: str,
        lease_expires_at_iso: str,
        model_version: str,
        prompt_version: str,
        retrieval_config_version: str,
    ) -> Tuple[InvestigationJob, InvestigationAttempt]:
        attempt_number = job.attempt_count + 1
        attempt = InvestigationAttempt(
            attempt_id=f"att-{uuid.uuid4().hex[:12]}",
            job_id=job.job_id,
            tenant_id=job.tenant_id,
            attempt_number=attempt_number,
            worker_id=worker_id,
            status="running",
            started_at=now_iso,
            lease_expires_at=lease_expires_at_iso,
            model_version=model_version,
            prompt_version=prompt_version,
            retrieval_config_version=retrieval_config_version,
        )
        conn.execute(
            """
            INSERT INTO investigation_attempts (
                attempt_id, job_id, tenant_id, attempt_number, worker_id, status,
                started_at, lease_expires_at, completed_at, model_version, prompt_version,
                retrieval_config_version, failure_reason, error_code
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                attempt.attempt_id,
                attempt.job_id,
                attempt.tenant_id,
                attempt.attempt_number,
                attempt.worker_id,
                attempt.status,
                attempt.started_at,
                attempt.lease_expires_at,
                attempt.completed_at,
                attempt.model_version,
                attempt.prompt_version,
                attempt.retrieval_config_version,
                attempt.failure_reason,
                attempt.error_code,
            ),
        )
        conn.execute(
            """
            UPDATE investigation_jobs
            SET status = 'running',
                current_attempt_id = %s,
                attempt_count = %s,
                updated_at = %s
            WHERE job_id = %s
            """,
            (attempt.attempt_id, attempt_number, now_iso, job.job_id),
        )
        row = conn.execute(
            f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s",
            (job.job_id,),
        ).fetchone()
        return _row_to_job(row), attempt

    def record_attempt_failure(
        self,
        attempt_id: str,
        completed_at_iso: str,
        failure_reason: str,
        error_code: str = "worker_error",
        is_timeout: bool = False,
        retryable: bool = True,
    ) -> Tuple[InvestigationJob, InvestigationAttempt]:
        with self._db.transaction() as conn:
            # Canonical lock order: investigation_jobs -> investigation_attempts (matches claim_next_queued_job)
            att_meta = conn.execute(
                "SELECT job_id FROM investigation_attempts WHERE attempt_id = %s",
                (attempt_id,),
            ).fetchone()
            if att_meta is None:
                raise ValueError(f"Attempt '{attempt_id}' not found")

            job_row = conn.execute(
                f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s FOR UPDATE",
                (att_meta[0],),
            ).fetchone()
            if job_row is None:
                raise ValueError(f"Job '{att_meta[0]}' not found")
            job = _row_to_job(job_row)

            att_row = conn.execute(
                f"SELECT {_ATTEMPT_COLS} FROM investigation_attempts WHERE attempt_id = %s FOR UPDATE",
                (attempt_id,),
            ).fetchone()
            if att_row is None:
                raise ValueError(f"Attempt '{attempt_id}' not found")
            attempt = _row_to_attempt(att_row)

            if job.usable_result_id is not None:
                raise ValueError(f"Logical job '{job.job_id}' already has a committed usable result")
            if job.current_attempt_id != attempt_id or attempt.status != "running":
                raise ValueError(
                    f"Stale attempt '{attempt_id}' is not the current running attempt for job '{job.job_id}'"
                )

            new_att_status = "timed_out" if is_timeout else "failed"
            conn.execute(
                """
                UPDATE investigation_attempts
                SET status = %s, completed_at = %s, failure_reason = %s, error_code = %s
                WHERE attempt_id = %s
                """,
                (new_att_status, completed_at_iso, failure_reason, error_code, attempt_id),
            )
            next_job_status = (
                "queued" if (retryable and job.attempt_count < job.max_attempts) else "failed"
            )
            conn.execute(
                """
                UPDATE investigation_jobs
                SET status = %s, current_attempt_id = NULL, last_error = %s, updated_at = %s
                WHERE job_id = %s
                """,
                (next_job_status, failure_reason, completed_at_iso, job.job_id),
            )
            updated_job = _row_to_job(
                conn.execute(f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s", (job.job_id,)).fetchone()
            )
            updated_att = _row_to_attempt(
                conn.execute(f"SELECT {_ATTEMPT_COLS} FROM investigation_attempts WHERE attempt_id = %s", (attempt_id,)).fetchone()
            )
            return updated_job, updated_att

    def commit_usable_result(
        self,
        attempt_id: str,
        result: InvestigationResult,
        committed_at_iso: str,
    ) -> Tuple[InvestigationJob, InvestigationAttempt, InvestigationResult]:
        commit_dt = parse_iso_timestamp(committed_at_iso)
        with self._db.transaction() as conn:
            # Canonical lock order: investigation_jobs -> investigation_attempts (matches claim_next_queued_job)
            att_meta = conn.execute(
                "SELECT job_id FROM investigation_attempts WHERE attempt_id = %s",
                (attempt_id,),
            ).fetchone()
            if att_meta is None:
                raise ValueError(f"Attempt '{attempt_id}' not found")

            job_row = conn.execute(
                f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s FOR UPDATE",
                (att_meta[0],),
            ).fetchone()
            if job_row is None:
                raise ValueError(f"Job '{att_meta[0]}' not found")
            job = _row_to_job(job_row)

            att_row = conn.execute(
                f"SELECT {_ATTEMPT_COLS} FROM investigation_attempts WHERE attempt_id = %s FOR UPDATE",
                (attempt_id,),
            ).fetchone()
            if att_row is None:
                raise ValueError(f"Attempt '{attempt_id}' not found")
            attempt = _row_to_attempt(att_row)

            if result.job_id != job.job_id or result.attempt_id != attempt_id:
                raise ValueError("Result job_id/attempt_id mismatch")
            if job.usable_result_id is not None:
                raise ValueError(f"Logical job '{job.job_id}' already has a committed usable result")
            if job.status != "running" or job.current_attempt_id != attempt_id or attempt.status != "running":
                raise ValueError(
                    f"Stale attempt '{attempt_id}' cannot commit result for job '{job.job_id}'"
                )

            lease_dt = parse_iso_timestamp(attempt.lease_expires_at)
            if commit_dt >= lease_dt:
                raise ValueError(
                    f"Worker lease for attempt '{attempt_id}' expired before result commit"
                )

            effective_created_at = result.created_at or committed_at_iso
            conn.execute(
                """
                INSERT INTO investigation_results (
                    result_id, job_id, tenant_id, machine_id, attempt_id, variant,
                    suspected_cause, summary, uncertainty, uncertainty_reason,
                    model_version, prompt_version, retrieval_config_version,
                    evidence_refs_used_json, limitations_json, created_at, model_is_substitute
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
                """,
                (
                    result.result_id,
                    result.job_id,
                    result.tenant_id,
                    result.machine_id,
                    result.attempt_id,
                    result.variant,
                    result.suspected_cause,
                    result.summary,
                    result.uncertainty,
                    result.uncertainty_reason,
                    result.model_version,
                    result.prompt_version,
                    result.retrieval_config_version,
                    json.dumps(list(result.evidence_refs_used)),
                    json.dumps(list(result.limitations)),
                    effective_created_at,
                    result.model_is_substitute,
                ),
            )
            conn.execute(
                """
                UPDATE investigation_attempts
                SET status = 'completed', completed_at = %s
                WHERE attempt_id = %s
                """,
                (committed_at_iso, attempt_id),
            )
            conn.execute(
                """
                UPDATE investigation_jobs
                SET status = 'awaiting_review',
                    current_attempt_id = NULL,
                    usable_result_id = %s,
                    last_error = NULL,
                    updated_at = %s
                WHERE job_id = %s
                """,
                (result.result_id, committed_at_iso, job.job_id),
            )
            updated_job = _row_to_job(
                conn.execute(f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s", (job.job_id,)).fetchone()
            )
            updated_att = _row_to_attempt(
                conn.execute(f"SELECT {_ATTEMPT_COLS} FROM investigation_attempts WHERE attempt_id = %s", (attempt_id,)).fetchone()
            )
            saved_res = _row_to_result(
                conn.execute(f"SELECT {_RESULT_COLS} FROM investigation_results WHERE result_id = %s", (result.result_id,)).fetchone()
            )
            return updated_job, updated_att, saved_res

    def requeue_failed_job(
        self,
        job_id: str,
        updated_at_iso: str,
        additional_attempts: int = 1,
    ) -> InvestigationJob:
        with self._db.transaction() as conn:
            job_row = conn.execute(
                f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            ).fetchone()
            if job_row is None:
                raise ValueError(f"Job '{job_id}' not found")
            job = _row_to_job(job_row)
            if job.usable_result_id is not None:
                raise ValueError(f"Cannot requeue logical job '{job_id}' that already has a usable result")
            if job.status != "failed":
                raise ValueError(f"Only failed jobs can be requeued (current status='{job.status}')")

            new_max = job.attempt_count + max(1, additional_attempts)
            conn.execute(
                """
                UPDATE investigation_jobs
                SET status = 'queued', max_attempts = %s, current_attempt_id = NULL, updated_at = %s
                WHERE job_id = %s
                """,
                (new_max, updated_at_iso, job_id),
            )
            return _row_to_job(
                conn.execute(f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s", (job_id,)).fetchone()
            )

    def get_attempt(self, attempt_id: str) -> Optional[InvestigationAttempt]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_ATTEMPT_COLS} FROM investigation_attempts WHERE attempt_id = %s",
                (attempt_id,),
            ).fetchone()
        return _row_to_attempt(row) if row is not None else None

    def list_attempts(self, job_id: str) -> List[InvestigationAttempt]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                f"""
                SELECT {_ATTEMPT_COLS} FROM investigation_attempts
                WHERE job_id = %s
                ORDER BY attempt_number ASC, attempt_id ASC
                """,
                (job_id,),
            ).fetchall()
        return [_row_to_attempt(r) for r in rows]

    def get_usable_result(self, job_id: str) -> Optional[InvestigationResult]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_RESULT_COLS} FROM investigation_results WHERE job_id = %s",
                (job_id,),
            ).fetchone()
        return _row_to_result(row) if row is not None else None

    def get_result_by_id(self, result_id: str) -> Optional[InvestigationResult]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_RESULT_COLS} FROM investigation_results WHERE result_id = %s",
                (result_id,),
            ).fetchone()
        return _row_to_result(row) if row is not None else None

    def mark_reviewed(
        self, job_id: str, review_status: str, updated_at_iso: str
    ) -> Optional[InvestigationJob]:
        """Persist engineer-reviewed job status transition."""
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE investigation_jobs
                SET status = %s, updated_at = %s
                WHERE job_id = %s
                """,
                (review_status, updated_at_iso, job_id),
            )
            row = conn.execute(
                f"SELECT {_JOB_COLS} FROM investigation_jobs WHERE job_id = %s",
                (job_id,),
            ).fetchone()
        return _row_to_job(row) if row is not None else None
