"""Robust statistical anomaly scoring for temperature feature windows.

CDT Stage 05 · Checkpoint 05D (Document 010 §4.2 & Document 032 Stage 05):
- Evaluates an eligible temperature window summary against an explicit baseline fixture.
- Requires target operating regime and profile version. Returns unscored with a clear reason
  if either is missing or blank. Never fills missing target context from the baseline.
- If the window contains observation references, verifies that their stored profile versions
  agree with the supplied target profile.
- Returns unscored with a clear reason for a non-finite baseline median, a non-finite MAD,
  or a negative MAD. Preserves the zero-MAD scale-floor behavior.
- Computes normalized deviation from baseline median divided by max(MAD, scale_floor):
    effective_scale = max(baseline.mad, scale_floor)
    score = abs(median_celsius - baseline.median) / effective_scale
- Requires a finite, positive floor (scale_floor > 0 and math.isfinite(scale_floor)).
- Preserves directional information (whether the reading is above, below, or equal to the median).
- Records baseline version, baseline ID, window bounds, and machine ID with the result.
- Returns an unscored result (status="unscored", score=None) for unusable evidence
  or mismatched machine ID, operating regime, profile version, or channel.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Sequence, Tuple

from digital_twin.features.anomaly_detection.baselines import BaselineCandidate
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary

DEFAULT_SCALE_FLOOR: float = 0.5


@dataclass(frozen=True)
class TemperatureScoreResult:
    """Outcome of scoring a temperature window summary against a baseline fixture.

    CDT Stage 05 · Checkpoint 05D (Document 010 §4.2):
    - status: "scored" or "unscored"
    - score: absolute deviation normalized by robust scale, or None if unscored
    - direction: "above", "below", "equal", or None if unscored
    - signed_score: signed normalized deviation (positive if above, negative if below), or None
    - median_celsius: observed window median temperature, or None
    - baseline_median: baseline healthy median, or None
    - baseline_mad: baseline median absolute deviation, or None
    - effective_scale: max(baseline.mad, scale_floor), or None
    - scale_floor: configured positive scale floor
    - window_bounds: (start_time, end_time) of the evidence window
    - machine_id: machine identifier
    - baseline_id: identifier of the baseline fixture (or None when unscored without baseline)
    - baseline_version: version of the baseline fixture (or None when unscored without baseline)
    - channel: measurement channel ('temperature')
    - operating_regime: target operating regime evaluated
    - profile_version: target sensor profile version evaluated
    - reason: explanation if unscored
    """

    status: str  # "scored" or "unscored"
    window_bounds: Tuple[str, str]
    machine_id: str
    baseline_id: Optional[str] = None
    baseline_version: Optional[str] = None
    channel: str = "temperature"
    score: Optional[float] = None
    direction: Optional[str] = None  # "above", "below", "equal", or None
    signed_score: Optional[float] = None
    median_celsius: Optional[float] = None
    baseline_median: Optional[float] = None
    baseline_mad: Optional[float] = None
    effective_scale: Optional[float] = None
    scale_floor: float = DEFAULT_SCALE_FLOOR
    operating_regime: Optional[str] = None
    profile_version: Optional[str] = None
    reason: Optional[str] = None

    @property
    def is_scored(self) -> bool:
        """True if the window was successfully scored against the baseline."""
        return self.status == "scored" and self.score is not None

    @property
    def is_unscored(self) -> bool:
        """True if the window could not be scored due to unusable evidence or incompatibility."""
        return self.status == "unscored"


def score_temperature_window(
    summary: TemperatureWindowSummary,
    baseline: BaselineCandidate,
    operating_regime: Optional[str] = None,
    profile_version: Optional[str] = None,
    scale_floor: float = DEFAULT_SCALE_FLOOR,
) -> TemperatureScoreResult:
    """Score a temperature window summary against a baseline fixture per Document 010 §4.2.

    CDT Stage 05 · Checkpoint 05D:
    1. Validates scale_floor is a finite, positive number. Raises ValueError if not.
    2. Validates target operating regime: required and cannot be blank or filled from baseline.
    3. Validates target profile version: required and cannot be blank or filled from baseline.
    4. Validates baseline statistics: median must be finite, MAD must be finite and non-negative.
       Preserves zero-MAD scale-floor behavior.
    5. Checks for unusable evidence: if summary.status != 'sufficient' or median_celsius is None
       or non-finite, returns an unscored result.
    6. Checks compatibility:
       - summary.machine_id must match baseline.machine_id
       - summary.channel must match baseline.channel
       - target operating_regime must match baseline.operating_regime
       - target profile_version must match baseline.profile_version
    7. Verifies observation references: if the window contains observation references, verifies
       that their stored profile versions agree with the target profile.
    8. Computes normalized deviation:
       effective_scale = max(baseline.mad, scale_floor)
       score = abs(summary.median_celsius - baseline.median) / effective_scale
    9. Preserves direction ('above', 'below', or 'equal').
    10. Records baseline version and window bounds with the scored result.
    """
    # 1. Validate scale_floor: require a finite, positive floor
    if (
        not isinstance(scale_floor, (int, float))
        or isinstance(scale_floor, bool)
        or not math.isfinite(scale_floor)
        or scale_floor <= 0
    ):
        raise ValueError(f"scale_floor must be a finite, positive number, got {scale_floor}")

    window_bounds = summary.window_bounds

    # 2. Validate target operating regime: required and cannot be blank or filled from baseline
    if (
        operating_regime is None
        or not isinstance(operating_regime, str)
        or not operating_regime.strip()
    ):
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=None,
            profile_version=str(profile_version).strip() if profile_version and isinstance(profile_version, str) and profile_version.strip() else None,
            reason="Missing target operating regime: target operating regime is required and cannot be blank or filled from baseline",
        )

    # 3. Validate target profile version: required and cannot be blank or filled from baseline
    if (
        profile_version is None
        or not isinstance(profile_version, str)
        or not profile_version.strip()
    ):
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=str(operating_regime).strip(),
            profile_version=None,
            reason="Missing target profile version: target profile version is required and cannot be blank or filled from baseline",
        )

    target_regime = str(operating_regime).strip()
    target_profile = str(profile_version).strip()

    # 4. Validate baseline statistics: median must be finite, MAD must be finite and non-negative
    if (
        baseline.median is None
        or not isinstance(baseline.median, (int, float))
        or isinstance(baseline.median, bool)
        or not math.isfinite(baseline.median)
    ):
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=None,
            baseline_mad=float(baseline.mad) if isinstance(baseline.mad, (int, float)) and not isinstance(baseline.mad, bool) and math.isfinite(baseline.mad) else None,
            reason=f"Invalid baseline statistics: baseline median must be a finite number, got {baseline.median}",
        )

    if (
        baseline.mad is None
        or not isinstance(baseline.mad, (int, float))
        or isinstance(baseline.mad, bool)
        or not math.isfinite(baseline.mad)
        or baseline.mad < 0
    ):
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=float(baseline.median),
            baseline_mad=None,
            reason=f"Invalid baseline statistics: baseline MAD must be a finite, non-negative number, got {baseline.mad}",
        )

    base_median = float(baseline.median)
    base_mad = float(baseline.mad)

    # 5. Check for unusable evidence in window summary
    if (
        not summary.is_sufficient
        or summary.status != "sufficient"
        or summary.median_celsius is None
        or not math.isfinite(summary.median_celsius)
    ):
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=base_median,
            baseline_mad=base_mad,
            reason="Unusable evidence: window has insufficient coverage or non-finite median",
        )

    # 6. Check machine ID compatibility
    if summary.machine_id != baseline.machine_id:
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=base_median,
            baseline_mad=base_mad,
            reason=(
                f"Machine mismatch: window has '{summary.machine_id}' "
                f"but baseline expects '{baseline.machine_id}'"
            ),
        )

    # 7. Check channel compatibility
    if summary.channel.strip().lower() != baseline.channel.strip().lower():
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=base_median,
            baseline_mad=base_mad,
            reason=(
                f"Channel mismatch: window channel '{summary.channel}' "
                f"is incompatible with baseline '{baseline.channel}'"
            ),
        )

    # 8. Check operating regime compatibility against baseline
    if target_regime.lower() != baseline.operating_regime.strip().lower():
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=base_median,
            baseline_mad=base_mad,
            reason=(
                f"Operating regime mismatch: target regime '{target_regime}' "
                f"is incompatible with baseline '{baseline.operating_regime}'"
            ),
        )

    # 9. Check sensor profile version compatibility against baseline
    if target_profile != baseline.profile_version.strip():
        return TemperatureScoreResult(
            status="unscored",
            window_bounds=window_bounds,
            baseline_id=baseline.baseline_id,
            baseline_version=baseline.version,
            machine_id=summary.machine_id,
            channel=summary.channel,
            scale_floor=scale_floor,
            operating_regime=target_regime,
            profile_version=target_profile,
            baseline_median=base_median,
            baseline_mad=base_mad,
            reason=(
                f"Profile version mismatch: target profile '{target_profile}' "
                f"is incompatible with baseline '{baseline.profile_version}'"
            ),
        )

    # 10. Verify stored profile versions of observation references agree with target profile
    refs = getattr(summary, "selected_references", None) or getattr(summary, "references", None) or ()
    if refs:
        for ref in refs:
            ref_profile = getattr(ref, "profile_version", None)
            if ref_profile is None or str(ref_profile).strip() != target_profile:
                return TemperatureScoreResult(
                    status="unscored",
                    window_bounds=window_bounds,
                    baseline_id=baseline.baseline_id,
                    baseline_version=baseline.version,
                    machine_id=summary.machine_id,
                    channel=summary.channel,
                    scale_floor=scale_floor,
                    operating_regime=target_regime,
                    profile_version=target_profile,
                    baseline_median=base_median,
                    baseline_mad=base_mad,
                    reason=(
                        f"Conflicting observation profile version: observation reference "
                        f"'{getattr(ref, 'source_id', 'unknown')}:{getattr(ref, 'event_id', 'unknown')}' "
                        f"has stored profile version '{ref_profile}' which does not agree with target profile '{target_profile}'"
                    ),
                )

    # 11. Compute normalized deviation and preserve direction
    observed_median = float(summary.median_celsius)
    effective_scale = max(base_mad, float(scale_floor))
    raw_diff = observed_median - base_median
    abs_diff = abs(raw_diff)

    score = float(abs_diff / effective_scale)
    signed_score = float(raw_diff / effective_scale)

    if raw_diff > 1e-12:
        direction = "above"
    elif raw_diff < -1e-12:
        direction = "below"
    else:
        direction = "equal"

    return TemperatureScoreResult(
        status="scored",
        window_bounds=window_bounds,
        baseline_id=baseline.baseline_id,
        baseline_version=baseline.version,
        machine_id=summary.machine_id,
        channel=summary.channel,
        score=score,
        direction=direction,
        signed_score=signed_score,
        median_celsius=observed_median,
        baseline_median=base_median,
        baseline_mad=base_mad,
        effective_scale=effective_scale,
        scale_floor=scale_floor,
        operating_regime=target_regime,
        profile_version=target_profile,
    )
