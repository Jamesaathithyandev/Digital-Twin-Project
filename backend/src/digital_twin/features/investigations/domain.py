"""Domain models for diagnostic investigation jobs, attempts, and usable results.

CDT Stage 06 · Checkpoints 06A & 06B (Document 009 §§3-4, 6 and Document 032 Stage 06).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Tuple

from digital_twin.features.twins.service import ObservationReference


@dataclass(frozen=True)
class InvestigationEvidenceSnapshot:
    """Immutable snapshot of the evidence window references, bounds, cutoff, and versions.

    Preserves the exact telemetry state at job creation time so that later telemetry
    arrivals cannot mutate the evidence used by this investigation job.
    """

    machine_id: str
    run_scope: str
    start_time: str
    end_time: str
    cutoff_time: str
    references: Tuple[ObservationReference, ...] = field(default_factory=tuple)
    source_provenance: Optional[str] = None
    channel: str = "temperature"
    profile_version: Optional[str] = None
    baseline_id: Optional[str] = None
    baseline_version: Optional[str] = None
    configuration_version: Optional[str] = None

    @property
    def observation_ids(self) -> Tuple[Tuple[str, str, str], ...]:
        """Full observation identity tuples (source_id, run_scope, event_id)."""
        return tuple(ref.identity for ref in self.references)

    @property
    def event_ids(self) -> Tuple[str, ...]:
        """Tuple of observation event IDs."""
        return tuple(ref.event_id for ref in self.references)

    @property
    def observations_count(self) -> int:
        """Count of captured observation references."""
        return len(self.references)


@dataclass(frozen=True)
class InvestigationJobRequestInputs:
    """Canonical accepted inputs used to verify idempotent job creation retries."""

    tenant_id: str
    machine_id: str
    run_scope: str
    start_time: str
    end_time: str
    cutoff_time: str
    channel: str
    references: Tuple[ObservationReference, ...] = field(default_factory=tuple)
    source_provenance: Optional[str] = None
    profile_version: Optional[str] = None
    baseline_id: Optional[str] = None
    baseline_version: Optional[str] = None
    configuration_version: Optional[str] = None
    variant: str = "C"
    job_id: Optional[str] = None
    simulation_request: Optional[Tuple[Tuple[str, str], ...]] = None


@dataclass(frozen=True)
class InvestigationAttempt:
    """Recorded execution attempt for a claimed diagnostic investigation job."""

    attempt_id: str
    job_id: str
    tenant_id: str
    attempt_number: int
    worker_id: str
    status: str  # "running", "completed", "failed", "timed_out", "lease_expired"
    started_at: str
    lease_expires_at: str
    completed_at: Optional[str] = None
    model_version: str = "deterministic-substitute-v1"
    prompt_version: str = "v1.0"
    retrieval_config_version: str = "v1.0"
    failure_reason: Optional[str] = None
    error_code: Optional[str] = None


@dataclass(frozen=True)
class InvestigationResult:
    """Single usable diagnostic result committed for one logical investigation job."""

    result_id: str
    job_id: str
    tenant_id: str
    machine_id: str
    attempt_id: str
    variant: str
    suspected_cause: str
    summary: str
    uncertainty: str = "moderate"
    uncertainty_reason: str = ""
    model_version: str = "deterministic-substitute-v1"
    prompt_version: str = "v1.0"
    retrieval_config_version: str = "v1.0"
    evidence_refs_used: Tuple[str, ...] = field(default_factory=tuple)
    limitations: Tuple[str, ...] = field(default_factory=tuple)
    created_at: str = ""
    model_is_substitute: bool = True


@dataclass(frozen=True)
class InvestigationJob:
    """Queued, running, completed, or failed diagnostic investigation job."""

    job_id: str
    tenant_id: str
    machine_id: str
    status: str  # "queued", "running", "awaiting_review", "failed"
    created_at: str  # ISO 8601 UTC timestamp
    evidence_snapshot: InvestigationEvidenceSnapshot
    idempotency_key: Optional[str] = None
    variant: str = "C"  # "A", "B", "C", "D1", "D2" per Document 009 §5
    created_by_user_id: Optional[str] = None
    current_attempt_id: Optional[str] = None
    attempt_count: int = 0
    max_attempts: int = 2
    usable_result_id: Optional[str] = None
    last_error: Optional[str] = None
    updated_at: Optional[str] = None

    @property
    def is_queued(self) -> bool:
        """True if the job is in queued status waiting for processing."""
        return self.status == "queued"

    @property
    def has_usable_result(self) -> bool:
        """True if one usable result has been committed for this logical job."""
        return self.usable_result_id is not None
