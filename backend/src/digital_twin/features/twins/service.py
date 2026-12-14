"""Digital twin state projection service.

CDT Stage 01 (Checkpoints 01C, 01D, 01E) & Stage 03 (Checkpoint 03A).
Uses test-only in-memory storage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from digital_twin.features.telemetry.service import Observation, validate_iso_timestamp


def parse_iso_timestamp(ts: str) -> datetime:
    """Parse ISO 8601 timestamp string into timezone-aware datetime."""
    return validate_iso_timestamp(ts)


@dataclass(frozen=True)
class ChannelSnapshot:
    """Current state for a specific machine channel.

    CDT Stage 03 · Checkpoint 03D:
    Includes freshness indicator ('fresh', 'stale', 'awaiting_data').
    When a reading is stale, its value and timestamp remain visible.
    When a channel has never received a reading, it shows as awaiting_data with value=None.
    """

    channel: str
    value: Optional[float]
    unit: str
    observed_at: str
    source_id: str
    provenance: str
    event_id: str = ""
    received_at: str = ""
    freshness: str = "fresh"
    quality: str = "valid"

    @property
    def is_stale(self) -> bool:
        """True if the reading is older than the freshness limit."""
        return self.freshness == "stale"

    @property
    def is_fresh(self) -> bool:
        """True if the reading is within the freshness limit."""
        return self.freshness == "fresh"

    @property
    def status(self) -> str:
        """Status string matching freshness ('fresh', 'stale', 'awaiting_data')."""
        return self.freshness


@dataclass
class TwinState:
    """Current digital twin state for a registered machine in a specific run scope.

    CDT Stage 04 · Checkpoint 04A (Document 008 §§2, 8):
    Separates twin state by machine_id and run_scope.
    """

    machine_id: str
    run_scope: str = "live"
    channels: Dict[str, ChannelSnapshot] = field(default_factory=dict)


@dataclass(frozen=True)
class ObservationReference:
    """Unambiguous reference to a stored telemetry observation within an evidence window.

    Full observation identity: (source_id, run_scope, event_id).
    Preserves each observation's recorded provenance and profile version.
    """

    source_id: str
    run_scope: str
    event_id: str
    provenance: Optional[str] = None
    profile_version: Optional[str] = None

    @property
    def identity(self) -> Tuple[str, str, str]:
        """Full observation identity tuple (source_id, run_scope, event_id)."""
        return (self.source_id, self.run_scope, self.event_id)

    def __iter__(self):
        yield self.source_id
        yield self.run_scope
        yield self.event_id

    def __getitem__(self, index: int) -> str:
        return (self.source_id, self.run_scope, self.event_id)[index]

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, tuple) and len(other) == 3:
            return (self.source_id, self.run_scope, self.event_id) == other
        if isinstance(other, ObservationReference):
            return (
                self.source_id == other.source_id
                and self.run_scope == other.run_scope
                and self.event_id == other.event_id
                and self.provenance == other.provenance
                and self.profile_version == other.profile_version
            )
        return False

    def __hash__(self) -> int:
        return hash((self.source_id, self.run_scope, self.event_id, self.provenance, self.profile_version))


@dataclass(frozen=True)
class EvidenceWindow:
    """Immutable evidence window capturing observations for one machine within time bounds and cutoff.

    CDT Stage 03 · Checkpoint 03E (Document 008 §§2, 5):
    - Inclusive start time (observed_at >= start_time).
    - Exclusive end time (observed_at < end_time).
    - Processing cutoff (received_at <= cutoff_time).
    - Filters strictly by machine_id and run_scope.
    - Built from selected stored observations using full identity (source_id, run_scope, event_id).
    - Preserves each observation's recorded provenance and profile version.
    - An empty window has no observation provenance (source_provenance is None).
    - Immutable: captured window remains stable when late observations arrive.
    """

    machine_id: str
    run_scope: str
    start_time: str
    end_time: str
    cutoff_time: str
    references: Tuple[ObservationReference, ...] = field(default_factory=tuple)
    source_provenance: Optional[str] = None
    profile_version: Optional[str] = None
    channel: str = "rpm"

    @property
    def observation_ids(self) -> Tuple[Tuple[str, str, str], ...]:
        """Full observation identity tuples (source_id, run_scope, event_id)."""
        return tuple(ref.identity for ref in self.references)

    @property
    def observation_references(self) -> Tuple[ObservationReference, ...]:
        """Tuple of observation references."""
        return self.references

    @property
    def event_ids(self) -> Tuple[str, ...]:
        """Tuple of observation event IDs."""
        return tuple(ref.event_id for ref in self.references)

    @property
    def observations_count(self) -> int:
        """Number of observation identifiers in this evidence window."""
        return len(self.references)

    @property
    def is_empty(self) -> bool:
        """True if the window contains zero observation identifiers."""
        return len(self.references) == 0

    def contains_observation(
        self, ref: Union[str, Tuple[str, str, str], ObservationReference]
    ) -> bool:
        """Check whether an observation identifier or identity was captured in this window."""
        if isinstance(ref, str):
            return any(r.event_id == ref for r in self.references)
        if isinstance(ref, tuple):
            return any(r.identity == ref for r in self.references)
        if isinstance(ref, ObservationReference):
            return ref in self.references
        return False


class TwinStorage(dict):
    """Storage dictionary supporting both (machine_id, run_scope) tuples and machine_id string keys (defaulting to 'live')."""

    def __getitem__(self, key: Union[str, Tuple[str, str]]) -> TwinState:
        if isinstance(key, str):
            return super().__getitem__((key, "live"))
        return super().__getitem__(key)

    def __setitem__(self, key: Union[str, Tuple[str, str]], value: TwinState) -> None:
        if isinstance(key, str):
            super().__setitem__((key, "live"), value)
        else:
            super().__setitem__(key, value)

    def __contains__(self, key: object) -> bool:
        if isinstance(key, str):
            return super().__contains__((key, "live"))
        return super().__contains__(key)

    def get(self, key: Union[str, Tuple[str, str]], default: Any = None) -> Optional[TwinState]:
        if isinstance(key, str):
            return super().get((key, "live"), default)
        return super().get(key, default)

    def setdefault(self, key: Union[str, Tuple[str, str]], default: Any = None) -> TwinState:
        if isinstance(key, str):
            return super().setdefault((key, "live"), default)
        return super().setdefault(key, default)


class TestOnlyInMemoryTwinRepository:
    """Test-only in-memory storage for digital twin state.

    WARNING: Non-persistent storage for test and checkpoint verification only.
    CDT Stage 04 · Checkpoint 04A (Document 008 §§2, 8):
    Separates twin state by machine_id and run_scope.
    """

    def __init__(self) -> None:
        self.twins: TwinStorage = TwinStorage()

    def get_twin_state(self, machine_id: str, run_scope: str = "live") -> Optional[TwinState]:
        scope = run_scope or "live"
        return self.twins.get((machine_id, scope))

    def save_channel_snapshot(
        self, machine_id: str, run_scope: str, snapshot: ChannelSnapshot
    ) -> TwinState:
        scope = run_scope or "live"
        twin = self.twins.setdefault(
            (machine_id, scope),
            TwinState(machine_id=machine_id, run_scope=scope),
        )
        twin.channels[snapshot.channel] = snapshot
        return twin


class TwinService:
    """In-process interface for twin projection and current state queries."""

    def __init__(self, repository: Optional[object] = None) -> None:
        self._repo = repository or TestOnlyInMemoryTwinRepository()
        self.projection_count: int = 0

    def project_observation(self, observation: Observation) -> TwinState:
        """Update current twin state from an accepted observation in its run scope.

        Follows Document 008 §3.1 & §8:
        - Scoped to observation.run_scope (e.g. 'live' or replay run scope).
        - Choose the greater observation time (parsed datetime).
        - For equal observation times within the same source, prefer earlier persisted receipt,
          using event ID as a stable final tie-breaker.
        - Late readings are retained in telemetry history without overwriting current state.
        """
        self.projection_count += 1
        scope = observation.run_scope or "live"
        twin = self._repo.get_twin_state(observation.machine_id, scope)
        if twin is None:
            twin = TwinState(machine_id=observation.machine_id, run_scope=scope)

        current_snapshot = twin.channels.get(observation.channel)
        if current_snapshot is None or self._should_update_snapshot(current_snapshot, observation):
            new_snapshot = ChannelSnapshot(
                channel=observation.channel,
                value=observation.value,
                unit=observation.unit,
                observed_at=observation.observed_at,
                source_id=observation.source_id,
                provenance=observation.provenance,
                event_id=observation.event_id,
                received_at=observation.received_at,
                quality=getattr(observation, "quality", "valid"),
            )
            return self._repo.save_channel_snapshot(observation.machine_id, scope, new_snapshot)

        return twin

    @staticmethod
    def _should_update_snapshot(current: ChannelSnapshot, incoming: Observation) -> bool:
        """Evaluate whether incoming observation supersedes current channel snapshot."""
        curr_obs_dt = parse_iso_timestamp(current.observed_at)
        new_obs_dt = parse_iso_timestamp(incoming.observed_at)

        # 1. Greater observation time wins
        if new_obs_dt > curr_obs_dt:
            return True
        if new_obs_dt < curr_obs_dt:
            return False

        # 2. Equal observation times:
        # "For equal observation times within the same source, prefer the earlier persisted receipt
        # and use event ID as a stable final tie-breaker."
        if current.received_at and incoming.received_at:
            curr_recv_dt = parse_iso_timestamp(current.received_at)
            new_recv_dt = parse_iso_timestamp(incoming.received_at)
            if new_recv_dt < curr_recv_dt:
                return True
            if new_recv_dt > curr_recv_dt:
                return False

        # 3. Stable final tie-breaker on event ID (lexicographical smaller event ID preferred)
        if current.event_id and incoming.event_id:
            return incoming.event_id < current.event_id

        return False

    def get_twin_state(
        self, machine_id: str, run_scope: str = "live"
    ) -> Optional[TwinState]:
        """Retrieve current twin state for machine in specified run scope."""
        scope = run_scope or "live"
        return self._repo.get_twin_state(machine_id, scope)

    def build_evidence_window(
        self,
        machine_id: str,
        start_time: str,
        end_time: str,
        cutoff_time: str,
        observations: Iterable[Observation],
        run_scope: str = "live",
        channel: str = "rpm",
        profile_version: Optional[str] = None,
        source_provenance: Optional[str] = None,
    ) -> EvidenceWindow:
        """Construct an immutable evidence window for one machine's observations.

        CDT Stage 03 · Checkpoint 03E (Document 008 §§2, 5):
        - Include readings observed at or after the start and before the end:
          start_time <= observed_at < end_time
        - Provided the system received them by the processing cutoff:
          received_at <= cutoff_time
        - Exclude observations from other machines or other run scopes.
        - Record machine, run scope, time bounds, cutoff, observation identifiers,
          source provenance, and profile version.
        - Evidence window remains stable/immutable after capture even when late data arrives.
        """
        start_dt = parse_iso_timestamp(start_time)
        end_dt = parse_iso_timestamp(end_time)
        cutoff_dt = parse_iso_timestamp(cutoff_time)

        if start_dt >= end_dt:
            raise ValueError(
                f"Invalid evidence window time bounds: start_time '{start_time}' "
                f"must be before end_time '{end_time}'"
            )

        norm_channel = channel.lower()
        selected_obs: List[Observation] = []
        inferred_provenance = source_provenance
        inferred_profile_version = profile_version

        for obs in observations:
            # 1. Filter by machine_id
            if obs.machine_id != machine_id:
                continue

            # 2. Filter by run_scope
            if obs.run_scope != run_scope:
                continue

            # 3. Filter by channel
            if obs.channel.lower() != norm_channel:
                continue

            # 4. Filter by processing cutoff (received by cutoff)
            recv_dt = parse_iso_timestamp(obs.received_at)
            if recv_dt > cutoff_dt:
                continue

            # 5. Filter by observation time bounds: inclusive start, exclusive end
            obs_dt = parse_iso_timestamp(obs.observed_at)
            if obs_dt < start_dt or obs_dt >= end_dt:
                continue

            selected_obs.append(obs)
            if inferred_provenance is None and obs.provenance:
                inferred_provenance = obs.provenance
            if inferred_profile_version is None and obs.profile_version:
                inferred_profile_version = obs.profile_version

        # Stable ordering by observation time, tie-breaking by received_at, source_id, then event_id
        selected_obs.sort(
            key=lambda o: (
                parse_iso_timestamp(o.observed_at),
                parse_iso_timestamp(o.received_at) if o.received_at else datetime.min.replace(tzinfo=timezone.utc),
                o.source_id,
                o.event_id,
            )
        )

        references = tuple(
            ObservationReference(
                source_id=o.source_id,
                run_scope=o.run_scope,
                event_id=o.event_id,
                provenance=o.provenance,
                profile_version=o.profile_version,
            )
            for o in selected_obs
        )

        # Summary fields: set only when all selected observations agree on that field.
        # For a mixed or empty window, return None for the corresponding summary.
        window_provenance: Optional[str] = None
        if selected_obs:
            provenances = {o.provenance for o in selected_obs if o.provenance is not None}
            if len(provenances) == 1 and len([o for o in selected_obs if o.provenance is not None]) == len(selected_obs):
                window_provenance = next(iter(provenances))

        window_profile_version: Optional[str] = None
        if selected_obs:
            profile_versions = {o.profile_version for o in selected_obs if o.profile_version is not None}
            if len(profile_versions) == 1 and len([o for o in selected_obs if o.profile_version is not None]) == len(selected_obs):
                window_profile_version = next(iter(profile_versions))

        return EvidenceWindow(
            machine_id=machine_id,
            run_scope=run_scope,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            references=references,
            source_provenance=window_provenance,
            profile_version=window_profile_version,
            channel=norm_channel,
        )
