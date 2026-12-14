"""Investigation service for managing diagnostic jobs, attempts, and usable results.

CDT Stage 06 · Checkpoints 06A & 06B (Document 009 §§3-4, 6 and Document 032 Stage 06).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, List, Optional, Tuple

from digital_twin.features.assets.service import AssetService
from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationEvidenceSnapshot,
    InvestigationJob,
    InvestigationJobRequestInputs,
    InvestigationResult,
)
from digital_twin.features.investigations.repository import (
    TestOnlyInMemoryInvestigationRepository,
)
from digital_twin.features.twins.service import EvidenceWindow


class InvestigationService:
    """Service managing diagnostic investigation jobs, claims, retries, and results."""

    def __init__(
        self,
        asset_service: AssetService,
        repository: Optional[TestOnlyInMemoryInvestigationRepository] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._asset_service = asset_service
        self._repo = repository or TestOnlyInMemoryInvestigationRepository()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        """Set controllable clock for job creation and attempt timestamps."""
        self._clock = clock

    def _now_utc(self) -> datetime:
        dt = self._clock()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

    def resolve_idempotent_job(
        self,
        tenant_id: str,
        idempotency_key: str,
        request_inputs: InvestigationJobRequestInputs,
    ) -> Optional[InvestigationJob]:
        """Resolve an existing job by tenant-scoped idempotency key before rebuilding evidence.

        Returns the original job when request_inputs match the original accepted inputs.
        Raises ValueError when inputs differ under the same idempotency key.
        Returns None when no job exists for the idempotency key.
        """
        existing = self._repo.get_by_idempotency_key(tenant_id, idempotency_key)
        if existing is None:
            return None

        original_inputs = self._repo.get_idempotency_request(tenant_id, idempotency_key)
        if original_inputs is not None:
            if original_inputs == request_inputs:
                return existing
            raise ValueError(
                f"Conflicting payload for existing investigation job with idempotency key '{idempotency_key}'"
            )

        effective_cfg_version = request_inputs.configuration_version or request_inputs.profile_version
        expected_snapshot = InvestigationEvidenceSnapshot(
            machine_id=request_inputs.machine_id,
            run_scope=request_inputs.run_scope,
            start_time=request_inputs.start_time,
            end_time=request_inputs.end_time,
            cutoff_time=request_inputs.cutoff_time,
            references=tuple(request_inputs.references),
            source_provenance=request_inputs.source_provenance,
            channel=request_inputs.channel,
            profile_version=request_inputs.profile_version,
            baseline_id=request_inputs.baseline_id,
            baseline_version=request_inputs.baseline_version,
            configuration_version=effective_cfg_version,
        )
        if (
            existing.machine_id == request_inputs.machine_id
            and existing.tenant_id == request_inputs.tenant_id
            and existing.variant == request_inputs.variant
            and existing.evidence_snapshot == expected_snapshot
            and (request_inputs.job_id is None or existing.job_id == request_inputs.job_id)
        ):
            return existing

        raise ValueError(
            f"Conflicting payload for existing investigation job with idempotency key '{idempotency_key}'"
        )

    def create_job(
        self,
        tenant_id: str,
        machine_id: str,
        window: EvidenceWindow,
        idempotency_key: Optional[str] = None,
        baseline_id: Optional[str] = None,
        baseline_version: Optional[str] = None,
        configuration_version: Optional[str] = None,
        variant: str = "C",
        job_id: Optional[str] = None,
        created_by_user_id: Optional[str] = None,
        request_inputs: Optional[InvestigationJobRequestInputs] = None,
        max_attempts: int = 2,
    ) -> InvestigationJob:
        """Create a queued investigation job from an authorized evidence window."""
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")

        effective_inputs = request_inputs or InvestigationJobRequestInputs(
            tenant_id=tenant_id,
            machine_id=machine_id,
            run_scope=window.run_scope,
            start_time=window.start_time,
            end_time=window.end_time,
            cutoff_time=window.cutoff_time,
            channel=window.channel.lower(),
            references=tuple(window.references),
            source_provenance=window.source_provenance,
            profile_version=window.profile_version,
            baseline_id=baseline_id,
            baseline_version=baseline_version,
            configuration_version=configuration_version,
            variant=variant,
            job_id=job_id,
        )

        if idempotency_key:
            existing_match = self.resolve_idempotent_job(
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_inputs=effective_inputs,
            )
            if existing_match is not None:
                return existing_match

        effective_cfg_version = configuration_version or window.profile_version
        snapshot = InvestigationEvidenceSnapshot(
            machine_id=machine_id,
            run_scope=window.run_scope,
            start_time=window.start_time,
            end_time=window.end_time,
            cutoff_time=window.cutoff_time,
            references=tuple(window.references),
            source_provenance=window.source_provenance,
            channel=window.channel,
            profile_version=window.profile_version,
            baseline_id=baseline_id,
            baseline_version=baseline_version,
            configuration_version=effective_cfg_version,
        )

        if job_id:
            existing_by_id = self._repo.get_by_id(job_id)
            if existing_by_id is not None:
                if (
                    existing_by_id.machine_id == machine_id
                    and existing_by_id.tenant_id == tenant_id
                    and existing_by_id.variant == variant
                    and existing_by_id.evidence_snapshot == snapshot
                    and existing_by_id.idempotency_key == idempotency_key
                ):
                    return existing_by_id
                raise ValueError(
                    f"Conflicting payload for existing investigation job with job ID '{job_id}'"
                )

        new_job_id = job_id or f"job-{uuid.uuid4().hex[:12]}"
        created_at_iso = self._now_utc().isoformat()

        job = InvestigationJob(
            job_id=new_job_id,
            tenant_id=tenant_id,
            machine_id=machine_id,
            status="queued",
            created_at=created_at_iso,
            evidence_snapshot=snapshot,
            idempotency_key=idempotency_key,
            variant=variant,
            created_by_user_id=created_by_user_id,
            max_attempts=max_attempts,
        )

        try:
            self._repo.save(job, request_inputs=effective_inputs if idempotency_key else None)
            return job
        except ValueError:
            if idempotency_key:
                existing_match = self.resolve_idempotent_job(
                    tenant_id=tenant_id,
                    idempotency_key=idempotency_key,
                    request_inputs=effective_inputs,
                )
                if existing_match is not None:
                    return existing_match
            raise

    def get_job(self, job_id: str) -> Optional[InvestigationJob]:
        """Retrieve job by its logical ID."""
        return self._repo.get_by_id(job_id)

    def list_jobs(self, tenant_id: Optional[str] = None) -> List[InvestigationJob]:
        """List investigation jobs, optionally filtered by tenant."""
        return self._repo.list_jobs(tenant_id=tenant_id)

    def claim_next_job(
        self,
        worker_id: str,
        lease_seconds: float = 30.0,
        model_version: str = "deterministic-substitute-v1",
        prompt_version: str = "v1.0",
        retrieval_config_version: str = "v1.0",
        tenant_id: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> Optional[Tuple[InvestigationJob, InvestigationAttempt]]:
        """Claim the next eligible queued or lease-expired job for execution."""
        if not worker_id or not worker_id.strip():
            raise ValueError("worker_id must be a non-empty string")
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")

        now_dt = self._now_utc()
        lease_dt = now_dt + timedelta(seconds=lease_seconds)
        return self._repo.claim_next_job(
            worker_id=worker_id.strip(),
            now_iso=now_dt.isoformat(),
            lease_expires_at_iso=lease_dt.isoformat(),
            model_version=model_version,
            prompt_version=prompt_version,
            retrieval_config_version=retrieval_config_version,
            tenant_id=tenant_id,
            job_id=job_id,
        )

    def fail_attempt(
        self,
        attempt_id: str,
        failure_reason: str,
        error_code: str = "worker_error",
        is_timeout: bool = False,
        retryable: bool = True,
    ) -> Tuple[InvestigationJob, InvestigationAttempt]:
        """Record an execution failure or timeout for the active attempt."""
        now_iso = self._now_utc().isoformat()
        return self._repo.record_attempt_failure(
            attempt_id=attempt_id,
            completed_at_iso=now_iso,
            failure_reason=failure_reason,
            error_code=error_code,
            is_timeout=is_timeout,
            retryable=retryable,
        )

    def commit_result(
        self,
        attempt_id: str,
        suspected_cause: str,
        summary: str,
        uncertainty: str = "moderate",
        uncertainty_reason: str = "",
        evidence_refs_used: Tuple[str, ...] = (),
        limitations: Tuple[str, ...] = (),
        model_is_substitute: bool = True,
    ) -> Tuple[InvestigationJob, InvestigationAttempt, InvestigationResult]:
        """Commit one usable diagnostic result for a logical job using the active attempt fence."""
        attempt = self._repo.get_attempt(attempt_id)
        if attempt is None:
            raise ValueError(f"Attempt '{attempt_id}' not found")
        job = self._repo.get_by_id(attempt.job_id)
        if job is None:
            raise ValueError(f"Job '{attempt.job_id}' not found")

        now_iso = self._now_utc().isoformat()
        result = InvestigationResult(
            result_id=f"res-{uuid.uuid4().hex[:12]}",
            job_id=job.job_id,
            tenant_id=job.tenant_id,
            machine_id=job.machine_id,
            attempt_id=attempt.attempt_id,
            variant=job.variant,
            suspected_cause=suspected_cause,
            summary=summary,
            uncertainty=uncertainty,
            uncertainty_reason=uncertainty_reason,
            model_version=attempt.model_version,
            prompt_version=attempt.prompt_version,
            retrieval_config_version=attempt.retrieval_config_version,
            evidence_refs_used=tuple(evidence_refs_used),
            limitations=tuple(limitations),
            created_at=now_iso,
            model_is_substitute=model_is_substitute,
        )
        return self._repo.commit_usable_result(
            attempt_id=attempt_id,
            result=result,
            committed_at_iso=now_iso,
        )

    def retry_failed_job(
        self,
        job_id: str,
        additional_attempts: int = 1,
    ) -> InvestigationJob:
        """Requeue a failed logical job cleanly while preserving attempt history."""
        now_iso = self._now_utc().isoformat()
        return self._repo.requeue_failed_job(
            job_id=job_id,
            updated_at_iso=now_iso,
            additional_attempts=additional_attempts,
        )

    def list_attempts(self, job_id: str) -> List[InvestigationAttempt]:
        """List all recorded attempts for a job."""
        return self._repo.list_attempts(job_id)

    def get_usable_result(self, job_id: str) -> Optional[InvestigationResult]:
        """Retrieve the single usable result for a logical job, if committed."""
        return self._repo.get_usable_result(job_id)

    def mark_reviewed(self, job_id: str, decision: str) -> Optional[InvestigationJob]:
        """Transition a completed investigation job to its engineer-reviewed status."""
        status_map = {
            "confirmed": "reviewed_confirmed",
            "corrected": "reviewed_corrected",
            "unresolved": "reviewed_unresolved",
        }
        target_status = status_map.get((decision or "").strip().lower(), "reviewed")
        return self._repo.mark_reviewed(
            job_id=job_id,
            review_status=target_status,
            updated_at_iso=self._now_utc().isoformat(),
        )
