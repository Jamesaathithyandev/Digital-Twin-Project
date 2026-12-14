"""Temperature windowing and feature extraction for anomaly detection.

CDT Stage 05 · Checkpoint 05B (Document 010 §3 & Document 032 Stage 05):
- Evaluates temperature observations selected by an immutable evidence window.
- Counts expected reporting slots using the applicable profile's expected reporting interval,
  counting every reporting slot whose start lies within the half-open window [start, end),
  including a final partial slot.
- Counts at most one valid sample per slot so duplicate delivery and bursts cannot inflate coverage.
- Records expected and valid slot counts and the resulting coverage.
- Uses 80% (0.8) as the proposed pilot minimum coverage.
- At or above minimum coverage (>= 80%), calculates median Celsius value from one deterministically
  selected reading per occupied slot (earliest observation time with event_id tie-breaker).
- Below minimum coverage (< 80%), reports status='insufficient_data' without filling gaps with zeros.
- Preserves tenant boundaries, session authorization, and window evidence verification.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from digital_twin.features.telemetry.service import (
    DOCUMENTED_TEMPERATURE_UNITS,
    ChannelProfile,
    Observation,
)
from digital_twin.features.twins.service import (
    EvidenceWindow,
    ObservationReference,
    parse_iso_timestamp,
)

DEFAULT_PILOT_MIN_COVERAGE: float = 0.8


@dataclass(frozen=True)
class TemperatureWindowSummary:
    """Feature summary for temperature observations in an evidence window.

    CDT Stage 05 · Checkpoint 05B (Document 010 §3):
    - status: "sufficient" or "insufficient_data"
    - expected_slot_count: expected number of reporting slots over the window duration
    - valid_slot_count: number of distinct reporting slots containing at least one valid sample
    - coverage: valid_slot_count / expected_slot_count
    - min_coverage: minimum required coverage threshold (proposed pilot minimum: 0.8)
    - median_celsius: median temperature in Celsius computed across occupied slots (one per slot)
    - selected_readings_count: count of deterministically selected readings used for median
    - selected_references: tuple of ObservationReference for each selected reading
    - reason: explanation if data is insufficient
    """

    status: str  # "sufficient" or "insufficient_data"
    machine_id: str
    run_scope: str
    channel: str
    window_bounds: Tuple[str, str]
    expected_slot_count: int
    valid_slot_count: int
    coverage: float
    min_coverage: float = DEFAULT_PILOT_MIN_COVERAGE
    median_celsius: Optional[float] = None
    selected_readings_count: int = 0
    selected_references: Tuple[ObservationReference, ...] = field(default_factory=tuple)
    reason: Optional[str] = None

    @property
    def is_sufficient(self) -> bool:
        """True if reporting slot coverage meets or exceeds the required minimum."""
        return self.status == "sufficient"

    @property
    def is_insufficient_data(self) -> bool:
        """True if reporting slot coverage is below minimum or no valid readings exist."""
        return self.status == "insufficient_data"

    @property
    def expected_slots(self) -> int:
        """Alias for expected_slot_count."""
        return self.expected_slot_count

    @property
    def valid_slots(self) -> int:
        """Alias for valid_slot_count."""
        return self.valid_slot_count

    @property
    def references(self) -> Tuple[ObservationReference, ...]:
        """Convenience alias for selected_references."""
        return self.selected_references


def extract_temperature_window_features(
    window: EvidenceWindow,
    observations: Union[List[Observation], Dict[Tuple[str, str, str], Observation], Iterable[Observation]],
    profile: Optional[ChannelProfile] = None,
    min_coverage: float = DEFAULT_PILOT_MIN_COVERAGE,
) -> Optional[TemperatureWindowSummary]:
    """Extract temperature features from an evidence window per Document 010 §3.

    CDT Stage 05 · Checkpoint 05B:
    1. Indexes stored observations by identity (source_id, run_scope, event_id).
    2. Before feature extraction, verifies that each supplied observation reference resolves to
       a stored reading for the window's machine, run scope, channel, time bounds, and receipt cutoff.
       Rejects mismatched references by returning None without exposing details.
    3. Derives expected reporting slots from the window duration and the applicable profile's interval:
       expected_slots = int(round(duration_seconds / interval_seconds)).
    4. Groups valid Celsius temperature observations into reporting slots [0 .. expected_slots - 1].
       Counts at most one valid sample per slot so duplicate delivery and bursts cannot inflate coverage.
    5. Computes coverage = valid_slot_count / expected_slot_count.
    6. If coverage >= min_coverage (proposed pilot minimum 0.8):
       Deterministically selects one reading per occupied slot (earliest observation timestamp,
       tie-breaking on lowest event_id). Computes the median Celsius value across occupied slots.
    7. If coverage < min_coverage:
       Reports status='insufficient_data' without filling gaps with zeros.
    """
    if not (0.0 < min_coverage <= 1.0):
        raise ValueError(f"min_coverage must be between 0.0 and 1.0 exclusive/inclusive, got {min_coverage}")

    window_bounds = (window.start_time, window.end_time)

    # 1. Build lookup map for stored observations
    if isinstance(observations, dict):
        obs_map = observations
    else:
        obs_map = {
            (o.source_id, o.run_scope, o.event_id): o
            for o in observations
        }

    # 2. Verify that each supplied observation reference resolves to a stored reading
    # matching window machine_id, run_scope, channel, time bounds, and receipt cutoff
    start_dt = parse_iso_timestamp(window.start_time)
    end_dt = parse_iso_timestamp(window.end_time)
    cutoff_dt = parse_iso_timestamp(window.cutoff_time)

    duration_seconds = (end_dt - start_dt).total_seconds()
    if duration_seconds <= 0:
        raise ValueError(
            f"Invalid evidence window time bounds: start_time '{window.start_time}' "
            f"must be strictly before end_time '{window.end_time}'"
        )

    for ref in window.references:
        key = (ref.source_id, ref.run_scope, ref.event_id)
        obs = obs_map.get(key)
        if obs is None:
            # Reference does not resolve to any stored reading
            return None

        if obs.machine_id != window.machine_id:
            # Reference belongs to a foreign machine
            return None

        if obs.run_scope != window.run_scope:
            # Reference belongs to a different run scope
            return None

        if obs.channel.strip().lower() != window.channel.strip().lower():
            # Reference channel does not match window channel
            return None

        obs_dt = parse_iso_timestamp(obs.observed_at)
        if obs_dt < start_dt or obs_dt >= end_dt:
            # Observation timestamp is outside window time bounds [start_time, end_time)
            return None

        recv_dt = parse_iso_timestamp(obs.received_at) if obs.received_at else None
        if not recv_dt or recv_dt > cutoff_dt:
            # Observation was received after the processing cutoff or missing received_at
            return None

    # 3. Determine expected reporting interval and expected slot count
    # Count every reporting slot whose start lies within the half-open window [start, end),
    # including a final partial slot.
    interval_seconds = profile.expected_reporting_interval_seconds if profile else 1.0
    if interval_seconds <= 0:
        raise ValueError(f"expected_reporting_interval_seconds must be positive, got {interval_seconds}")

    ratio = duration_seconds / interval_seconds
    if abs(ratio - round(ratio)) < 1e-9:
        expected_slot_count = int(round(ratio))
    else:
        expected_slot_count = int(math.ceil(ratio))

    if expected_slot_count <= 0:
        raise ValueError(
            f"Window duration {duration_seconds}s with interval {interval_seconds}s yields 0 expected slots"
        )

    # 4. Group valid Celsius temperature observations into reporting slots
    # Slots: [0 .. expected_slot_count - 1]
    slots: Dict[int, List[Observation]] = {i: [] for i in range(expected_slot_count)}

    for ref in window.references:
        key = (ref.source_id, ref.run_scope, ref.event_id)
        obs = obs_map.get(key)
        if obs is None:
            continue

        # Must be temperature channel
        if obs.channel.strip().lower() != "temperature":
            continue

        # Must be a documented Celsius unit
        norm_unit = obs.unit.strip().lower()
        if norm_unit not in DOCUMENTED_TEMPERATURE_UNITS:
            continue

        # Must be a valid finite number
        if not isinstance(obs.value, (int, float)) or isinstance(obs.value, bool) or math.isnan(obs.value) or math.isinf(obs.value):
            continue

        # Calculate slot index based on elapsed offset from window start
        obs_dt = parse_iso_timestamp(obs.observed_at)
        offset = (obs_dt - start_dt).total_seconds()
        slot_idx = int(math.floor(offset / interval_seconds))
        # Clamp within slot bounds [0 .. expected_slot_count - 1]
        slot_idx = max(0, min(slot_idx, expected_slot_count - 1))
        slots[slot_idx].append(obs)

    # 5. Count occupied slots: at most one valid sample per slot so bursts cannot inflate coverage
    occupied_slots = [s_idx for s_idx in range(expected_slot_count) if len(slots[s_idx]) > 0]
    valid_slot_count = len(occupied_slots)
    coverage = round(valid_slot_count / expected_slot_count, 6)

    # 6. Check against minimum coverage threshold (e.g. 80%)
    if coverage < min_coverage:
        # Below minimum: report insufficient_data without filling gaps with zeros
        return TemperatureWindowSummary(
            status="insufficient_data",
            machine_id=window.machine_id,
            run_scope=window.run_scope,
            channel=window.channel,
            window_bounds=window_bounds,
            expected_slot_count=expected_slot_count,
            valid_slot_count=valid_slot_count,
            coverage=coverage,
            min_coverage=min_coverage,
            median_celsius=None,
            selected_readings_count=0,
            selected_references=(),
            reason=(
                f"Coverage {round(coverage * 100, 1)}% is below the required pilot minimum of "
                f"{round(min_coverage * 100, 1)}% ({valid_slot_count}/{expected_slot_count} valid reporting slots)"
            ),
        )

    # 7. Coverage meets or exceeds minimum: deterministically select one reading per occupied slot
    selected_values: List[float] = []
    selected_refs: List[ObservationReference] = []

    for s_idx in occupied_slots:
        slot_readings = slots[s_idx]
        # Deterministic selection: earliest observation timestamp, with lowest event_id as tie-breaker
        selected_obs = min(
            slot_readings,
            key=lambda o: (parse_iso_timestamp(o.observed_at), o.event_id),
        )
        selected_values.append(float(selected_obs.value))
        selected_refs.append(
            ObservationReference(
                source_id=selected_obs.source_id,
                run_scope=selected_obs.run_scope,
                event_id=selected_obs.event_id,
                provenance=selected_obs.provenance,
                profile_version=selected_obs.profile_version,
            )
        )

    # Calculate median Celsius value across the deterministically selected readings
    median_celsius = float(statistics.median(selected_values))

    return TemperatureWindowSummary(
        status="sufficient",
        machine_id=window.machine_id,
        run_scope=window.run_scope,
        channel=window.channel,
        window_bounds=window_bounds,
        expected_slot_count=expected_slot_count,
        valid_slot_count=valid_slot_count,
        coverage=coverage,
        min_coverage=min_coverage,
        median_celsius=median_celsius,
        selected_readings_count=len(selected_values),
        selected_references=tuple(selected_refs),
    )
