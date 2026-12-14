"""Consecutive-window incident tracking for anomaly detection.

CDT Stage 05 · Checkpoint 05F (Document 010 §4.4 & Document 032 Stage 05):
- Evaluates an ordered stream of window results against a configured threshold.
- Trigger rule: opens an incident after two consecutive scores strictly above the threshold.
- Clear rule: clears an open incident after two consecutive scores strictly below the threshold.
- Streak breaks: a score at the threshold, a missing window, or an unscored window breaks the streak.
- Persistence: an open incident stays open until the clear rule is met.
- Provenance: records the first qualifying window (onset), confirmation window, and closing window.
- Normalization: parses window bounds and normalizes them to UTC before checking for duplicates.
- Idempotency & Order: ignores duplicate, invalid, or out-of-order windows without changing streaks,
  incident state, or the last accepted window.
- Gap detection: keeps temporal gap detection for genuinely newer windows.
- Kept internal: stops before connecting incidents to diagnostic jobs or live telemetry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, List, Optional, Set, Tuple

from digital_twin.features.anomaly_detection.policies import (
    PolicyDecision,
    TemperaturePolicyClassification,
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.scoring import TemperatureScoreResult
from digital_twin.features.twins.service import parse_iso_timestamp


@dataclass
class TemperatureIncident:
    """An anomaly incident tracked over consecutive temperature evaluation windows.

    CDT Stage 05 · Checkpoint 05F (Document 010 §4.4):
    - incident_id: unambiguous identifier for the incident episode
    - machine_id: machine identifier
    - first_qualifying_window: first window scoring strictly above threshold (candidate onset)
    - confirmation_window: second consecutive window strictly above threshold (confirmed trigger)
    - closing_window: second consecutive window strictly below threshold (clear trigger)
    - threshold: positive decision threshold under which the incident was evaluated
    - status: "open" or "cleared"
    - windows_during_incident: all windows observed while the incident was open
    - opened_at: timestamp when the incident was confirmed and opened
    - closed_at: timestamp when the incident met the clear rule and closed
    """

    incident_id: str
    machine_id: str
    first_qualifying_window: Any
    confirmation_window: Any
    threshold: float
    status: str = "open"  # "open" or "cleared"
    closing_window: Optional[Any] = None
    policy_id: Optional[str] = None
    policy_version: Optional[str] = None
    baseline_id: Optional[str] = None
    baseline_version: Optional[str] = None
    opened_at: Optional[str] = None
    closed_at: Optional[str] = None
    windows_during_incident: List[Any] = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        """True if the incident is currently active/open."""
        return self.status == "open"

    @property
    def is_cleared(self) -> bool:
        """True if the incident has been cleared."""
        return self.status in ("cleared", "closed")

    @property
    def is_closed(self) -> bool:
        """True if the incident has been closed/cleared."""
        return self.is_cleared

    def close(self, closing_window: Any, closed_at: Optional[str] = None) -> None:
        """Close/clear this incident with the closing window."""
        self.status = "cleared"
        self.closing_window = closing_window
        if closed_at:
            self.closed_at = closed_at
        elif hasattr(closing_window, "window_bounds"):
            self.closed_at = closing_window.window_bounds[1]
        else:
            self.closed_at = datetime.now(timezone.utc).isoformat()


class TemperatureIncidentTracker:
    """Stateful consecutive-window incident tracker per Document 010 §4.4.

    CDT Stage 05 · Checkpoint 05F:
    - Opens an incident after two consecutive scores strictly above threshold (> threshold).
    - Clears an open incident after two consecutive scores strictly below threshold (< threshold).
    - A score equal to threshold, a missing window, or an unscored window breaks the streak.
    - An open incident stays open until the clear rule is met.
    - Parses window bounds and normalizes them to UTC before checking for duplicates.
    - Ignores duplicate, invalid, or out-of-order windows without changing streaks, incident state,
      or the last accepted window.
    - Preserves gap detection for genuinely newer windows.
    - Records first qualifying window, confirmation window, and closing window.
    """

    def __init__(
        self,
        threshold: Optional[float] = None,
        policy: Optional[TemperatureThresholdPolicy] = None,
        expected_stride_seconds: Optional[float] = None,
    ) -> None:
        if policy is not None:
            self.policy = policy
            self.threshold = policy.threshold
            self.policy_id = policy.policy_id
            self.policy_version = policy.version
        elif threshold is not None:
            if (
                not isinstance(threshold, (int, float))
                or isinstance(threshold, bool)
                or not math.isfinite(threshold)
                or threshold <= 0
            ):
                raise ValueError(f"threshold must be a finite, positive number, got {threshold}")
            self.threshold = float(threshold)
            self.policy = TemperatureThresholdPolicy(threshold=self.threshold)
            self.policy_id = self.policy.policy_id
            self.policy_version = self.policy.version
        else:
            raise ValueError("Either threshold or policy must be provided")

        self.expected_stride_seconds = expected_stride_seconds

        # Tracker state
        self.active_incident: Optional[TemperatureIncident] = None
        self.incident_history: List[TemperatureIncident] = []
        self.above_streak: int = 0
        self.candidate_onset_window: Optional[Any] = None
        self.below_streak: int = 0
        self.candidate_clear_window: Optional[Any] = None

        # Normalized UTC window tracking & ordering
        self.seen_normalized_windows: Set[Tuple[datetime, datetime]] = set()
        self.last_accepted_window: Optional[Tuple[datetime, datetime]] = None
        self.last_window_bounds: Optional[Tuple[str, str]] = None
        self.incident_counter: int = 0

    @property
    def has_active_incident(self) -> bool:
        """True if there is currently an open incident."""
        return self.active_incident is not None and self.active_incident.is_open

    def record_missing_window(self, reason: str = "Missing window in stream") -> None:
        """Record an explicit missing window or gap, breaking any active streak."""
        self.above_streak = 0
        self.candidate_onset_window = None
        self.below_streak = 0
        self.candidate_clear_window = None

    def process_window(self, window_result: Any) -> Optional[TemperatureIncident]:
        """Process one window result in the ordered stream.

        Accepts TemperatureScoreResult, TemperaturePolicyClassification, or compatible object.
        Returns the active or newly opened/cleared TemperatureIncident, or None if no incident is active.
        """
        # 1. Extract raw window bounds
        raw_bounds = getattr(window_result, "window_bounds", None)
        if (
            raw_bounds is None
            or not isinstance(raw_bounds, (tuple, list))
            or len(raw_bounds) != 2
            or not isinstance(raw_bounds[0], str)
            or not isinstance(raw_bounds[1], str)
        ):
            # Invalid window bounds: ignore without changing streaks, incident state, or last accepted window
            return self.active_incident

        # 2. Parse window bounds and normalize to UTC
        try:
            start_dt = parse_iso_timestamp(raw_bounds[0]).astimezone(timezone.utc)
            end_dt = parse_iso_timestamp(raw_bounds[1]).astimezone(timezone.utc)
        except Exception:
            # Unparseable timestamp: ignore invalid window
            return self.active_incident

        if start_dt >= end_dt:
            # Invalid time bounds (start >= end): ignore invalid window
            return self.active_incident

        normalized_bounds = (start_dt, end_dt)

        # 3. Check for duplicate window: duplicate windows cannot advance either streak
        if normalized_bounds in self.seen_normalized_windows:
            # Duplicate window detected (including equivalent non-UTC offsets):
            # ignore without changing streaks, incident state, or last accepted window
            return self.active_incident

        # 4. Check for out-of-order window (older window delivered after a newer one)
        if self.last_accepted_window is not None:
            last_start_dt, _ = self.last_accepted_window
            if start_dt <= last_start_dt:
                # Out-of-order / late delivery: ignore without changing streaks, incident state, or last accepted window
                return self.active_incident

            # 5. Genuinely newer window: check for missing window / temporal gap if expected stride is configured
            if self.expected_stride_seconds is not None and self.expected_stride_seconds > 0:
                stride = (start_dt - last_start_dt).total_seconds()
                # If gap between window starts exceeds 1.5 * expected_stride, a window is missing
                if stride > (self.expected_stride_seconds * 1.5):
                    self.record_missing_window(reason=f"Gap of {stride}s exceeds stride {self.expected_stride_seconds}s")

        # 6. Mark window as seen and record as last accepted window
        self.seen_normalized_windows.add(normalized_bounds)
        self.last_accepted_window = normalized_bounds
        self.last_window_bounds = (raw_bounds[0], raw_bounds[1])

        # 7. Extract score and usability
        status = getattr(window_result, "status", None)
        decision = getattr(window_result, "decision", None)
        score = getattr(window_result, "score", None)
        machine_id = getattr(window_result, "machine_id", "machine-unknown")
        baseline_id = getattr(window_result, "baseline_id", "")
        baseline_version = getattr(window_result, "baseline_version", "")

        is_unscored = (
            status == "unscored"
            or decision == PolicyDecision.UNSCORED.value
            or score is None
            or not isinstance(score, (int, float))
            or isinstance(score, bool)
            or not math.isfinite(score)
        )

        # 8. Handle unscored window: breaks streak; open incident stays open
        if is_unscored:
            self.above_streak = 0
            self.candidate_onset_window = None
            self.below_streak = 0
            self.candidate_clear_window = None

            if self.active_incident is not None:
                self.active_incident.windows_during_incident.append(window_result)
            return self.active_incident

        score_val = float(score)

        # 9. Evaluate against threshold
        # Case A: Score strictly above threshold (> threshold)
        if score_val > self.threshold:
            self.below_streak = 0
            self.candidate_clear_window = None

            if self.active_incident is not None:
                # Incident is already open: continues open
                self.active_incident.windows_during_incident.append(window_result)
                return self.active_incident
            else:
                # Tracking opening streak
                self.above_streak += 1
                if self.above_streak == 1:
                    self.candidate_onset_window = window_result
                    return None
                elif self.above_streak >= 2:
                    # Open incident: 2 consecutive scores strictly above threshold
                    self.incident_counter += 1
                    inc_id = f"inc-{machine_id}-{self.incident_counter}"
                    opened_at = raw_bounds[1]

                    incident = TemperatureIncident(
                        incident_id=inc_id,
                        machine_id=machine_id,
                        first_qualifying_window=self.candidate_onset_window,
                        confirmation_window=window_result,
                        threshold=self.threshold,
                        status="open",
                        policy_id=self.policy_id,
                        policy_version=self.policy_version,
                        baseline_id=baseline_id,
                        baseline_version=baseline_version,
                        opened_at=opened_at,
                        windows_during_incident=[self.candidate_onset_window, window_result],
                    )
                    self.active_incident = incident
                    self.incident_history.append(incident)
                    self.above_streak = 0
                    self.candidate_onset_window = None
                    return incident

        # Case B: Score exactly equal to threshold (== threshold)
        # "A score at the threshold, a missing window, or an unscored window breaks the streak.
        #  An open incident stays open until the clear rule is met."
        elif score_val == self.threshold:
            self.above_streak = 0
            self.candidate_onset_window = None
            self.below_streak = 0
            self.candidate_clear_window = None

            if self.active_incident is not None:
                self.active_incident.windows_during_incident.append(window_result)
            return self.active_incident

        # Case C: Score strictly below threshold (< threshold)
        else:
            self.above_streak = 0
            self.candidate_onset_window = None

            if self.active_incident is not None:
                # Tracking clear streak while incident is open
                self.active_incident.windows_during_incident.append(window_result)
                self.below_streak += 1

                if self.below_streak == 1:
                    self.candidate_clear_window = window_result
                    return self.active_incident
                elif self.below_streak >= 2:
                    # Clear incident: 2 consecutive scores strictly below threshold
                    cleared_incident = self.active_incident
                    closed_at = raw_bounds[1]
                    cleared_incident.close(closing_window=window_result, closed_at=closed_at)

                    self.active_incident = None
                    self.below_streak = 0
                    self.candidate_clear_window = None
                    return cleared_incident
            else:
                # No active incident: normal healthy reading
                self.below_streak = 0
                self.candidate_clear_window = None
                return None
