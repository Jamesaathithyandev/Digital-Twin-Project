"""Healthy baseline candidate fitting and statistical reference models.

CDT Stage 05 · Checkpoint 05C (Document 010 §§4.2 and 5 & Document 032 Stage 05):
- Fits a versioned baseline candidate from median Celsius values of explicitly reviewed healthy windows.
- Pinned to one machine, operating regime, and compatible channel profile.
- Records the baseline median, median absolute deviation (MAD), training window references,
  and training episode references.
- Strictly excludes fault, unreviewed, insufficient-data, and incompatible windows.
- Enforces a configurable minimum number of independent episodes (default: 3).
- Multiple windows from one episode count as only one episode toward the minimum.
- Status is 'candidate' until explicitly reviewed and activated in later steps.
"""

from __future__ import annotations

import dataclasses
import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary

DEFAULT_MIN_INDEPENDENT_EPISODES: int = 3


@dataclass(frozen=True)
class CandidateWindowRecord:
    """A candidate window record evaluated for baseline inclusion.

    CDT Stage 05 · Checkpoint 05C (Document 010 §§4.2 & 5):
    - window_id: unambiguous identifier of the evidence window
    - episode_id: independent episode identifier (runs/scenarios)
    - machine_id: target machine
    - operating_regime: operational context/regime (e.g. 'nominal', 'regime_normal')
    - channel: measurement channel ('temperature')
    - profile_version: compatible sensor profile version
    - health_status: 'healthy' or fault label ('FLT-001', 'fault', etc.)
    - review_status: 'reviewed' or 'unreviewed'/'pending'
    - summary: TemperatureWindowSummary from feature extraction
    """

    window_id: str
    episode_id: str
    machine_id: str
    operating_regime: str
    channel: str
    profile_version: str
    health_status: str
    review_status: str
    summary: TemperatureWindowSummary

    @property
    def is_healthy(self) -> bool:
        """True if window is labeled healthy."""
        return self.health_status.strip().lower() == "healthy"

    @property
    def is_reviewed(self) -> bool:
        """True if window has been explicitly reviewed by an engineer or evaluator."""
        return self.review_status.strip().lower() == "reviewed"

    @property
    def is_sufficient(self) -> bool:
        """True if window has sufficient coverage and a valid median temperature."""
        return self.summary.is_sufficient and self.summary.median_celsius is not None


@dataclass(frozen=True)
class BaselineCandidate:
    """A versioned baseline candidate fitted on reviewed healthy training windows.

    CDT Stage 05 · Checkpoint 05C & 05J (Document 008 §6 & Document 010 §§4.2 & 5):
    - Records median, median absolute deviation (MAD), training window references,
      and training episode references.
    - Status transitions: 'candidate' -> 'approved' / 'rejected' -> 'active' -> 'retired'.
    - Review records: reviewer_user_id, reviewed_at, review_rationale.
    - Activation records: activated_by, activated_at, previous_version.
    """

    baseline_id: str
    version: str
    machine_id: str
    operating_regime: str
    channel: str
    profile_version: str
    feature_name: str
    median: float
    mad: float
    training_window_ids: Tuple[str, ...]
    training_episode_ids: Tuple[str, ...]
    window_count: int
    episode_count: int
    status: str = "candidate"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    scale_floor: float = 0.5
    review_status: str = "unreviewed"
    reviewer_user_id: Optional[str] = None
    reviewed_at: Optional[str] = None
    review_rationale: Optional[str] = None
    activated_at: Optional[str] = None
    activated_by: Optional[str] = None
    previous_version: Optional[str] = None

    @property
    def is_candidate(self) -> bool:
        """True if baseline is in candidate status awaiting review/activation."""
        return self.status == "candidate"

    @property
    def is_active(self) -> bool:
        """True if baseline is currently active for inference."""
        return self.status == "active"

    @property
    def is_approved(self) -> bool:
        """True if baseline has been explicitly approved by an authorized reviewer."""
        return self.review_status == "approved"

    @property
    def is_rejected(self) -> bool:
        """True if baseline was rejected by a reviewer."""
        return self.review_status == "rejected"

    @property
    def is_retired(self) -> bool:
        """True if baseline was superseded by a newer activated version."""
        return self.status == "retired"


class TestOnlyInMemoryBaselineRepository:
    """Test-only in-memory repository for baseline candidates and active references.

    CDT Stage 05 · Checkpoint 05J (Document 008 §6 & Document 010 §5):
    - Stores versioned baseline records indexed by (baseline_id, version).
    - Tracks active baseline reference by (machine_id, operating_regime, channel, profile_version).
    - Retains previous versions for historical review without rewriting older records.
    - Preserves training window and episode references permanently.
    """

    def __init__(self) -> None:
        self.baselines: Dict[Tuple[str, str], BaselineCandidate] = {}
        self.active_references: Dict[Tuple[str, str, str, str], Tuple[str, str]] = {}
        self.activation_history: List[Dict[str, Any]] = []

    def save_candidate(self, candidate: BaselineCandidate) -> BaselineCandidate:
        """Store a new baseline candidate. Every newly saved candidate starts unreviewed.

        Enforces Document 008 §6 & Document 010 §5:
        Every newly saved candidate must start unreviewed. Only the authorized review
        operation may record approval and stamp the reviewer, timestamp, and rationale.
        Any pre-stamped approval or activation metadata is sanitized to unreviewed candidate state.
        """
        sanitized = dataclasses.replace(
            candidate,
            status="candidate",
            review_status="unreviewed",
            reviewer_user_id=None,
            reviewed_at=None,
            review_rationale=None,
            activated_at=None,
            activated_by=None,
            previous_version=None,
        )
        key = (sanitized.baseline_id, sanitized.version)
        if key in self.baselines:
            raise ValueError(
                f"Baseline candidate '{sanitized.baseline_id}' version '{sanitized.version}' already exists"
            )
        self.baselines[key] = sanitized
        return sanitized

    def get_candidate(self, baseline_id: str, version: str) -> Optional[BaselineCandidate]:
        """Retrieve a baseline candidate by ID and version."""
        return self.baselines.get((baseline_id, version))

    def update_baseline(self, candidate: BaselineCandidate) -> BaselineCandidate:
        """Update a stored baseline record (e.g. review decision, status update)."""
        key = (candidate.baseline_id, candidate.version)
        if key not in self.baselines:
            raise ValueError(
                f"Baseline candidate '{candidate.baseline_id}' version '{candidate.version}' not found"
            )
        self.baselines[key] = candidate
        return candidate

    def get_active_baseline(
        self,
        machine_id: str,
        operating_regime: str,
        channel: str,
        profile_version: str,
    ) -> Optional[BaselineCandidate]:
        """Retrieve the currently active baseline for a machine, regime, channel, and profile."""
        norm_key = (
            machine_id,
            operating_regime.strip().lower(),
            channel.strip().lower(),
            profile_version.strip(),
        )
        ref = self.active_references.get(norm_key)
        if ref is None:
            return None
        return self.baselines.get(ref)

    def activate_baseline(
        self,
        baseline_id: str,
        version: str,
        activated_by: str,
        activated_at: str,
    ) -> BaselineCandidate:
        """Activate an approved baseline candidate, archiving any previously active version."""
        candidate = self.get_candidate(baseline_id, version)
        if candidate is None:
            raise ValueError(f"Baseline '{baseline_id}' version '{version}' not found")

        norm_key = (
            candidate.machine_id,
            candidate.operating_regime.strip().lower(),
            candidate.channel.strip().lower(),
            candidate.profile_version.strip(),
        )

        prev_version: Optional[str] = None
        prev_ref = self.active_references.get(norm_key)
        if prev_ref is not None:
            prev_baseline = self.baselines.get(prev_ref)
            if prev_baseline is not None and prev_baseline.is_active:
                # Retain previous version for historical review by setting status='retired'
                retired_prev = dataclasses.replace(
                    prev_baseline,
                    status="retired",
                )
                self.baselines[prev_ref] = retired_prev
                prev_version = prev_baseline.version

        # Activate candidate with recorded activation metadata
        active_candidate = dataclasses.replace(
            candidate,
            status="active",
            activated_by=activated_by,
            activated_at=activated_at,
            previous_version=prev_version,
        )
        self.baselines[(baseline_id, version)] = active_candidate
        self.active_references[norm_key] = (baseline_id, version)

        # Log historical activation record
        self.activation_history.append({
            "baseline_id": baseline_id,
            "version": version,
            "machine_id": candidate.machine_id,
            "operating_regime": candidate.operating_regime,
            "channel": candidate.channel,
            "profile_version": candidate.profile_version,
            "activated_by": activated_by,
            "activated_at": activated_at,
            "previous_version": prev_version,
            "training_window_ids": candidate.training_window_ids,
            "training_episode_ids": candidate.training_episode_ids,
        })

        return active_candidate

    def list_baselines(
        self,
        machine_id: str,
        operating_regime: Optional[str] = None,
        channel: Optional[str] = None,
    ) -> List[BaselineCandidate]:
        """List all baseline records matching the filter criteria."""
        results: List[BaselineCandidate] = []
        for (b_id, ver), b in self.baselines.items():
            if b.machine_id != machine_id:
                continue
            if (
                operating_regime is not None
                and b.operating_regime.strip().lower() != operating_regime.strip().lower()
            ):
                continue
            if channel is not None and b.channel.strip().lower() != channel.strip().lower():
                continue
            results.append(b)
        return results


def fit_temperature_baseline_candidate(
    windows: Sequence[CandidateWindowRecord],
    machine_id: str,
    operating_regime: str,
    channel: str = "temperature",
    profile_version: str = "1.0.0",
    min_episodes: int = DEFAULT_MIN_INDEPENDENT_EPISODES,
    baseline_id: Optional[str] = None,
    version: str = "1.0.0",
) -> BaselineCandidate:
    """Fit a versioned baseline candidate from reviewed healthy windows per Document 010 §§4.2 & 5.

    CDT Stage 05 · Checkpoint 05C:
    1. Validates configuration inputs (non-empty machine, regime, channel, positive min_episodes).
    2. Filters candidate windows, strictly excluding:
       - Incompatible machine ID
       - Incompatible operating regime
       - Incompatible channel or profile version
       - Fault windows (health_status != 'healthy')
       - Unreviewed windows (review_status != 'reviewed')
       - Insufficient-data windows (status != 'sufficient' or median_celsius is None)
    3. Counts distinct independent episodes among eligible windows.
       Multiple windows from one episode count as one episode toward min_episodes.
       Rejects with ValueError if distinct episodes < min_episodes.
    4. Computes baseline median: median(median_celsius for w in eligible_windows).
    5. Computes baseline MAD: median(|median_celsius - baseline_median| for w in eligible_windows).
    6. Returns a versioned BaselineCandidate recording median, MAD, training window IDs,
       and training episode IDs in 'candidate' status.
    """
    if not machine_id or not machine_id.strip():
        raise ValueError("machine_id must be a non-empty string")
    if not operating_regime or not operating_regime.strip():
        raise ValueError("operating_regime must be a non-empty string")
    if not channel or not channel.strip():
        raise ValueError("channel must be a non-empty string")
    if not profile_version or not profile_version.strip():
        raise ValueError("profile_version must be a non-empty string")
    if min_episodes < 1:
        raise ValueError(f"min_episodes must be at least 1, got {min_episodes}")

    norm_channel = channel.strip().lower()
    norm_regime = operating_regime.strip().lower()

    # 2. Filter eligible windows
    eligible_windows: List[CandidateWindowRecord] = []
    seen_eligible_window_ids: Set[str] = set()

    for w in windows:
        # Check machine compatibility
        if w.machine_id != machine_id:
            continue

        # Check operating regime compatibility
        if w.operating_regime.strip().lower() != norm_regime:
            continue

        # Check channel compatibility
        if w.channel.strip().lower() != norm_channel:
            continue

        # Check profile version compatibility
        if w.profile_version.strip() != profile_version.strip():
            continue

        # Exclude fault windows
        if not w.is_healthy:
            continue

        # Exclude unreviewed windows
        if not w.is_reviewed:
            continue

        # Exclude insufficient-data windows
        if not w.is_sufficient:
            continue

        # Exclude non-finite median values
        if not math.isfinite(w.summary.median_celsius):  # type: ignore
            continue

        # Verify that each eligible temperature summary matches the machine and channel claimed by its training record
        if w.summary.machine_id != w.machine_id:
            raise ValueError(
                f"Mismatched summary machine for window '{w.window_id}': "
                f"record claims machine '{w.machine_id}' but summary claims '{w.summary.machine_id}'"
            )
        if w.summary.channel.strip().lower() != w.channel.strip().lower():
            raise ValueError(
                f"Mismatched summary channel for window '{w.window_id}': "
                f"record claims channel '{w.channel}' but summary claims '{w.summary.channel}'"
            )

        # Reject duplicate eligible window IDs before fitting so one window cannot influence the statistics twice
        if w.window_id in seen_eligible_window_ids:
            raise ValueError(
                f"Duplicate eligible window ID '{w.window_id}' detected"
            )
        seen_eligible_window_ids.add(w.window_id)

        eligible_windows.append(w)

    # 3. Check independent episode count: multiple windows from one episode count as one
    distinct_episodes = sorted(set(w.episode_id for w in eligible_windows))
    episode_count = len(distinct_episodes)

    if episode_count < min_episodes:
        raise ValueError(
            f"Insufficient independent healthy episodes for baseline fitting: "
            f"found {episode_count} eligible episode(s) ({distinct_episodes}), "
            f"required at least {min_episodes}"
        )

    # 4. Extract median Celsius values and compute baseline median
    celsius_values = [float(w.summary.median_celsius) for w in eligible_windows]  # type: ignore
    baseline_median = float(statistics.median(celsius_values))

    # 5. Compute median absolute deviation (MAD)
    deviations = [abs(val - baseline_median) for val in celsius_values]
    baseline_mad = float(statistics.median(deviations))

    # 6. Build BaselineCandidate record
    assigned_id = baseline_id or f"BASE-{machine_id.upper()}-{norm_channel.upper()}-{operating_regime.upper()}"
    training_window_ids = tuple(w.window_id for w in eligible_windows)
    training_episode_ids = tuple(distinct_episodes)

    return BaselineCandidate(
        baseline_id=assigned_id,
        version=version,
        machine_id=machine_id,
        operating_regime=operating_regime,
        channel=channel,
        profile_version=profile_version,
        feature_name="median_celsius",
        median=baseline_median,
        mad=baseline_mad,
        training_window_ids=training_window_ids,
        training_episode_ids=training_episode_ids,
        window_count=len(eligible_windows),
        episode_count=episode_count,
        status="candidate",
    )
