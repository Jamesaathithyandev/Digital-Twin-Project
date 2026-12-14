"""Test-only in-memory storage for diagnostic investigation jobs, attempts, and results.

CDT Stage 06 · Checkpoints 06A & 06B (Document 009 §§3-4, 6 and Document 032 Stage 06).
WARNING: Non-persistent storage for test and checkpoint verification only.
Persistent storage with PostgreSQL migration is handled by PostgresInvestigationRepository.
"""

from __future__ import annotations

import dataclasses
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationJob,
    InvestigationJobRequestInputs,
    InvestigationResult,
)
from digital_twin.features.twins.service import parse_iso_timestamp


class TestOnlyInMemoryInvestigationRepository:
    """Thread-safe test-only in-memory repository for investigation jobs, attempts, and results."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.jobs: Dict[str, InvestigationJob] = {}
        # Index by (tenant_id, idempotency_key)
        self.by_idempotency_key: Dict[Tuple[str, str], InvestigationJob] = {}
        self.idempotency_requests: Dict[Tuple[str, str], InvestigationJobRequestInputs] = {}
        # Attempts keyed by attempt_id, plus order index by job_id
        self.attempts: Dict[str, InvestigationAttempt] = {}
        self.attempts_by_job: Dict[str, List[str]] = {}
        # One usable result keyed by result_id and enforced unique by job_id
        self.results: Dict[str, InvestigationResult] = {}
        self.result_by_job: Dict[str, InvestigationResult] = {}

    def save(
        self,
        job: InvestigationJob,
        request_inputs: Optional[InvestigationJobRequestInputs] = None,
    ) -> None:
        """Save or update an investigation job and its idempotency record if present."""
        with self._lock:
            self.jobs[job.job_id] = job
            if job.idempotency_key:
                key = (job.tenant_id, job.idempotency_key)
                self.by_idempotency_key[key] = job
                if request_inputs is not None:
                    self.idempotency_requests[key] = request_inputs

    def get_by_id(self, job_id: str) -> Optional[InvestigationJob]:
        """Retrieve job by its logical ID."""
        with self._lock:
            return self.jobs.get(job_id)

    def get_by_idempotency_key(
        self, tenant_id: str, idempotency_key: str
    ) -> Optional[InvestigationJob]:
        """Retrieve job by tenant and idempotency key."""
        with self._lock:
            return self.by_idempotency_key.get((tenant_id, idempotency_key))

    def get_idempotency_request(
        self, tenant_id: str, idempotency_key: str
    ) -> Optional[InvestigationJobRequestInputs]:
        """Retrieve the original accepted request inputs for an idempotency key."""
        with self._lock:
            return self.idempotency_requests.get((tenant_id, idempotency_key))

    def list_jobs(self, tenant_id: Optional[str] = None) -> List[InvestigationJob]:
        """List all jobs, optionally filtered by tenant, in stable creation order."""
        with self._lock:
            jobs = list(self.jobs.values())
            if tenant_id:
                jobs = [j for j in jobs if j.tenant_id == tenant_id]
            jobs.sort(key=lambda j: (j.created_at, j.job_id))
            return jobs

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
        """Atomically claim the next queued or lease-expired job for execution."""
        now_dt = parse_iso_timestamp(now_iso)
        with self._lock:
            candidates = (
                [self.jobs[job_id]] if (job_id is not None and job_id in self.jobs) else list(self.jobs.values())
            )
            candidates.sort(key=lambda j: (j.created_at, j.job_id))

            for job in candidates:
                if tenant_id is not None and job.tenant_id != tenant_id:
                    continue
                if job.usable_result_id is not None or job.job_id in self.result_by_job:
                    continue

                if job.status == "queued":
                    if job.attempt_count >= job.max_attempts:
                        failed_job = dataclasses.replace(
                            job,
                            status="failed",
                            current_attempt_id=None,
                            last_error=job.last_error or "Retry limit exhausted",
                            updated_at=now_iso,
                        )
                        self.save(failed_job)
                        continue
                    return self._issue_attempt_locked(
                        job=job,
                        worker_id=worker_id,
                        now_iso=now_iso,
                        lease_expires_at_iso=lease_expires_at_iso,
                        model_version=model_version,
                        prompt_version=prompt_version,
                        retrieval_config_version=retrieval_config_version,
                    )

                if job.status == "running" and job.current_attempt_id:
                    active_att = self.attempts.get(job.current_attempt_id)
                    if active_att is None:
                        continue
                    lease_dt = parse_iso_timestamp(active_att.lease_expires_at)
                    if now_dt < lease_dt:
                        # Lease still active; another worker holds this job
                        continue

                    # Lease has expired: mark expired attempt
                    expired_att = dataclasses.replace(
                        active_att,
                        status="lease_expired",
                        completed_at=now_iso,
                        failure_reason="Worker lease expired before completion",
                        error_code="lease_expired",
                    )
                    self.attempts[expired_att.attempt_id] = expired_att

                    if job.attempt_count >= job.max_attempts:
                        failed_job = dataclasses.replace(
                            job,
                            status="failed",
                            current_attempt_id=None,
                            last_error="Worker lease expired; max attempts exhausted",
                            updated_at=now_iso,
                        )
                        self.save(failed_job)
                        continue

                    return self._issue_attempt_locked(
                        job=job,
                        worker_id=worker_id,
                        now_iso=now_iso,
                        lease_expires_at_iso=lease_expires_at_iso,
                        model_version=model_version,
                        prompt_version=prompt_version,
                        retrieval_config_version=retrieval_config_version,
                    )

            return None

    def _issue_attempt_locked(
        self,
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
        self.attempts[attempt.attempt_id] = attempt
        self.attempts_by_job.setdefault(job.job_id, []).append(attempt.attempt_id)

        claimed_job = dataclasses.replace(
            job,
            status="running",
            current_attempt_id=attempt.attempt_id,
            attempt_count=attempt_number,
            updated_at=now_iso,
        )
        self.save(claimed_job)
        return claimed_job, attempt

    def record_attempt_failure(
        self,
        attempt_id: str,
        completed_at_iso: str,
        failure_reason: str,
        error_code: str = "worker_error",
        is_timeout: bool = False,
        retryable: bool = True,
    ) -> Tuple[InvestigationJob, InvestigationAttempt]:
        """Record failure or timeout for the currently active attempt."""
        with self._lock:
            attempt = self.attempts.get(attempt_id)
            if attempt is None:
                raise ValueError(f"Attempt '{attempt_id}' not found")
            job = self.jobs.get(attempt.job_id)
            if job is None:
                raise ValueError(f"Job '{attempt.job_id}' not found")
            if job.usable_result_id is not None or job.job_id in self.result_by_job:
                raise ValueError(f"Logical job '{job.job_id}' already has a committed usable result")
            if job.current_attempt_id != attempt_id or attempt.status != "running":
                raise ValueError(
                    f"Stale attempt '{attempt_id}' is not the current running attempt for job '{job.job_id}'"
                )

            updated_attempt = dataclasses.replace(
                attempt,
                status="timed_out" if is_timeout else "failed",
                completed_at=completed_at_iso,
                failure_reason=failure_reason,
                error_code=error_code,
            )
            self.attempts[attempt_id] = updated_attempt

            next_status = "queued" if (retryable and job.attempt_count < job.max_attempts) else "failed"
            updated_job = dataclasses.replace(
                job,
                status=next_status,
                current_attempt_id=None,
                last_error=failure_reason,
                updated_at=completed_at_iso,
            )
            self.save(updated_job)
            return updated_job, updated_attempt

    def commit_usable_result(
        self,
        attempt_id: str,
        result: InvestigationResult,
        committed_at_iso: str,
    ) -> Tuple[InvestigationJob, InvestigationAttempt, InvestigationResult]:
        """Atomically commit the single usable result if attempt holds current active fence and valid lease."""
        commit_dt = parse_iso_timestamp(committed_at_iso)
        with self._lock:
            attempt = self.attempts.get(attempt_id)
            if attempt is None:
                raise ValueError(f"Attempt '{attempt_id}' not found")
            job = self.jobs.get(attempt.job_id)
            if job is None:
                raise ValueError(f"Job '{attempt.job_id}' not found")
            if result.job_id != job.job_id or result.attempt_id != attempt_id:
                raise ValueError("Result job_id/attempt_id mismatch")
            if job.usable_result_id is not None or job.job_id in self.result_by_job:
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

            completed_attempt = dataclasses.replace(
                attempt,
                status="completed",
                completed_at=committed_at_iso,
            )
            completed_result = dataclasses.replace(
                result,
                created_at=result.created_at or committed_at_iso,
            )
            updated_job = dataclasses.replace(
                job,
                status="awaiting_review",
                current_attempt_id=None,
                usable_result_id=completed_result.result_id,
                last_error=None,
                updated_at=committed_at_iso,
            )

            self.results[completed_result.result_id] = completed_result
            self.result_by_job[job.job_id] = completed_result
            self.attempts[attempt_id] = completed_attempt
            self.save(updated_job)
            return updated_job, completed_attempt, completed_result

    def requeue_failed_job(
        self,
        job_id: str,
        updated_at_iso: str,
        additional_attempts: int = 1,
    ) -> InvestigationJob:
        """Requeue a failed job without erasing prior attempt history, provided no usable result exists."""
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise ValueError(f"Job '{job_id}' not found")
            if job.usable_result_id is not None or job.job_id in self.result_by_job:
                raise ValueError(f"Cannot requeue logical job '{job_id}' that already has a usable result")
            if job.status != "failed":
                raise ValueError(f"Only failed jobs can be requeued (current status='{job.status}')")

            updated_job = dataclasses.replace(
                job,
                status="queued",
                max_attempts=job.attempt_count + max(1, additional_attempts),
                current_attempt_id=None,
                updated_at=updated_at_iso,
            )
            self.save(updated_job)
            return updated_job

    def get_attempt(self, attempt_id: str) -> Optional[InvestigationAttempt]:
        """Retrieve an attempt record by ID."""
        with self._lock:
            return self.attempts.get(attempt_id)

    def list_attempts(self, job_id: str) -> List[InvestigationAttempt]:
        """Return all attempts for a job ordered by attempt_number."""
        with self._lock:
            attempt_ids = self.attempts_by_job.get(job_id, [])
            records = [self.attempts[aid] for aid in attempt_ids if aid in self.attempts]
            records.sort(key=lambda a: (a.attempt_number, a.attempt_id))
            return records

    def get_usable_result(self, job_id: str) -> Optional[InvestigationResult]:
        """Retrieve the single usable result for a logical job, if committed."""
        with self._lock:
            return self.result_by_job.get(job_id)

    def get_result_by_id(self, result_id: str) -> Optional[InvestigationResult]:
        """Retrieve result by result_id."""
        with self._lock:
            return self.results.get(result_id)

    def mark_reviewed(
        self, job_id: str, review_status: str, updated_at_iso: str
    ) -> Optional[InvestigationJob]:
        """Transition an investigated job to its engineer-reviewed status."""
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                return None
            updated = dataclasses.replace(
                job,
                status=review_status,
                updated_at=updated_at_iso,
            )
            self.save(updated)
            return updated
