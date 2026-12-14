"""Anomaly detection threshold rules and evaluation models.

CDT Stage 05 · Checkpoint 05A (Document 010 §4.1 & Document 032 Stage 05):
- Versioned simulated temperature threshold rule applied to stored Celsius observations
  selected by an immutable evidence window.
- Alerts when a reading is strictly above the configured limit (measured_value > threshold).
- Records triggering observation reference, measured value, threshold, window bounds,
  and rule version.
- Reports insufficient data when the evidence window contains no eligible temperature readings.
- Evaluates paired healthy and fault replay episodes using documented synthetic thresholds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from digital_twin.features.telemetry.service import (
    DOCUMENTED_TEMPERATURE_UNITS,
    Observation,
)
from digital_twin.features.twins.service import (
    EvidenceWindow,
    ObservationReference,
    parse_iso_timestamp,
)


class ThresholdStatus(str, Enum):
    """Evaluation status of a threshold rule against an evidence window."""

    ALERT = "alert"
    NORMAL = "normal"
    INSUFFICIENT_DATA = "insufficient_data"


@dataclass(frozen=True)
class WindowBounds:
    """Time bounds and processing cutoff of an evaluated evidence window."""

    start_time: str
    end_time: str
    cutoff_time: str

    def as_tuple(self) -> Tuple[str, str]:
        """Return (start_time, end_time) tuple."""
        return (self.start_time, self.end_time)


@dataclass(frozen=True)
class ThresholdAlert:
    """Alert record produced when a reading strictly exceeds the configured threshold.

    Records the triggering observation reference, measured value, threshold,
    window bounds, rule version, and timing.
    """

    rule_id: str
    rule_version: str
    machine_id: str
    run_scope: str
    channel: str
    threshold: float
    measured_value: float
    unit: str
    window_bounds: Tuple[str, str]
    triggering_reference: ObservationReference
    observed_at: str


@dataclass(frozen=True)
class ThresholdEvaluationResult:
    """Complete evaluation outcome of a threshold rule applied to an evidence window.

    CDT Stage 05 · Checkpoint 05A (Document 010 §4.1):
    - status: "alert", "normal", or "insufficient_data"
    - Records triggering observation reference, measured value, threshold, window bounds,
      and rule version when triggered.
    - Reports insufficient data when no eligible readings exist in the window.
    """

    status: str  # "alert", "normal", or "insufficient_data"
    rule_id: str
    rule_version: str
    machine_id: str
    run_scope: str
    channel: str
    threshold: float
    window_bounds: Tuple[str, str]
    eligible_readings_count: int
    triggering_reference: Optional[ObservationReference] = None
    measured_value: Optional[float] = None
    unit: Optional[str] = None
    observed_at: Optional[str] = None
    alert: Optional[ThresholdAlert] = None
    alerts: Tuple[ThresholdAlert, ...] = field(default_factory=tuple)
    reason: Optional[str] = None

    @property
    def is_alert(self) -> bool:
        """True if threshold was strictly exceeded by at least one eligible observation."""
        return self.status == ThresholdStatus.ALERT.value

    @property
    def is_normal(self) -> bool:
        """True if all eligible observations were at or below threshold."""
        return self.status == ThresholdStatus.NORMAL.value

    @property
    def is_insufficient_data(self) -> bool:
        """True if no eligible observations were found in the evidence window."""
        return self.status == ThresholdStatus.INSUFFICIENT_DATA.value


@dataclass(frozen=True)
class TemperatureThresholdRule:
    """Versioned threshold rule for simulated motor housing temperature observations.

    CDT Stage 05 · Checkpoint 05A (Document 010 §4.1 & Document 032 Stage 05):
    - Applies to stored Celsius observations selected by an evidence window.
    - Alerts when an eligible Celsius temperature reading is strictly above threshold_celsius.
    - Records triggering reference, measured value, threshold, window bounds, and rule version.
    - Reports insufficient data if the window contains no eligible temperature readings.
    """

    threshold_celsius: float
    rule_id: str = "RULE-SIM-TEMP-001"
    version: str = "1.0.0"
    channel: str = "temperature"

    def __post_init__(self) -> None:
        if not isinstance(self.threshold_celsius, (int, float)) or isinstance(self.threshold_celsius, bool):
            raise ValueError(f"threshold_celsius must be a numeric value, got {type(self.threshold_celsius)}")
        if not self.rule_id or not self.rule_id.strip():
            raise ValueError("rule_id must be a non-empty string")
        if not self.version or not self.version.strip():
            raise ValueError("version must be a non-empty string")

    def evaluate(
        self,
        window: EvidenceWindow,
        observations: Union[List[Observation], Dict[Tuple[str, str, str], Observation], Iterable[Observation]],
    ) -> Optional[ThresholdEvaluationResult]:
        """Apply this threshold rule to the stored observations selected by window.references.

        CDT Stage 05 · Checkpoint 05A:
        1. Indexes stored observations by identity (source_id, run_scope, event_id).
        2. Before evaluating, verifies that each supplied observation reference resolves to
           a stored reading for the window's machine, run scope, channel, time bounds, and receipt cutoff.
           Rejects mismatched references by returning None without returning any reading or alert details.
        3. If the window has no eligible temperature readings, reports status='insufficient_data'.
        4. If any reading is strictly above threshold_celsius (measured_value > threshold),
           returns status='alert' recording triggering reference, measured value, threshold,
           window bounds, and rule version.
        5. If all readings are at or below threshold, returns status='normal'.
        """
        window_bounds = (window.start_time, window.end_time)

        # Build lookup map for stored observations
        if isinstance(observations, dict):
            obs_map = observations
        else:
            obs_map = {
                (o.source_id, o.run_scope, o.event_id): o
                for o in observations
            }

        # 1. Before evaluating, verify that each supplied observation reference resolves to
        # a stored reading for the window's machine, run scope, channel, time bounds, and receipt cutoff
        start_dt = parse_iso_timestamp(window.start_time)
        end_dt = parse_iso_timestamp(window.end_time)
        cutoff_dt = parse_iso_timestamp(window.cutoff_time)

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

        # Filter for eligible Celsius temperature observations in the evidence window
        eligible: List[Tuple[ObservationReference, Observation]] = []
        for ref in window.references:
            key = (ref.source_id, ref.run_scope, ref.event_id)
            obs = obs_map.get(key)
            if obs is None:
                continue

            # Must be temperature channel
            if obs.channel.strip().lower() != self.channel.lower():
                continue

            # Must be a documented Celsius unit
            norm_unit = obs.unit.strip().lower()
            if norm_unit not in DOCUMENTED_TEMPERATURE_UNITS:
                continue

            # Must be a valid finite number
            if not isinstance(obs.value, (int, float)) or isinstance(obs.value, bool):
                continue

            eligible.append((ref, obs))

        # Check for insufficient data (e.g. empty window or non-temperature window)
        if not eligible:
            return ThresholdEvaluationResult(
                status=ThresholdStatus.INSUFFICIENT_DATA.value,
                rule_id=self.rule_id,
                rule_version=self.version,
                machine_id=window.machine_id,
                run_scope=window.run_scope,
                channel=self.channel,
                threshold=self.threshold_celsius,
                window_bounds=window_bounds,
                eligible_readings_count=0,
                reason="No eligible temperature readings in evidence window",
            )

        # Evaluate against threshold: alert strictly when measured_value > threshold_celsius
        alerts: List[ThresholdAlert] = []
        for ref, obs in eligible:
            if obs.value > self.threshold_celsius:
                # Build triggering reference from verified stored observation,
                # preserving its source ID, run scope, event ID, provenance, and profile version
                stored_ref = ObservationReference(
                    source_id=obs.source_id,
                    run_scope=obs.run_scope,
                    event_id=obs.event_id,
                    provenance=obs.provenance,
                    profile_version=obs.profile_version,
                )
                alerts.append(
                    ThresholdAlert(
                        rule_id=self.rule_id,
                        rule_version=self.version,
                        machine_id=window.machine_id,
                        run_scope=window.run_scope,
                        channel=self.channel,
                        threshold=self.threshold_celsius,
                        measured_value=obs.value,
                        unit=obs.unit,
                        window_bounds=window_bounds,
                        triggering_reference=stored_ref,
                        observed_at=obs.observed_at,
                    )
                )

        if alerts:
            first_alert = alerts[0]
            return ThresholdEvaluationResult(
                status=ThresholdStatus.ALERT.value,
                rule_id=self.rule_id,
                rule_version=self.version,
                machine_id=window.machine_id,
                run_scope=window.run_scope,
                channel=self.channel,
                threshold=self.threshold_celsius,
                window_bounds=window_bounds,
                eligible_readings_count=len(eligible),
                triggering_reference=first_alert.triggering_reference,
                measured_value=first_alert.measured_value,
                unit=first_alert.unit,
                observed_at=first_alert.observed_at,
                alert=first_alert,
                alerts=tuple(alerts),
            )

        # Normal condition: all eligible readings at or below threshold
        return ThresholdEvaluationResult(
            status=ThresholdStatus.NORMAL.value,
            rule_id=self.rule_id,
            rule_version=self.version,
            machine_id=window.machine_id,
            run_scope=window.run_scope,
            channel=self.channel,
            threshold=self.threshold_celsius,
            window_bounds=window_bounds,
            eligible_readings_count=len(eligible),
        )
