"""Versioned internal anomaly classification policies for temperature scores.

CDT Stage 05 · Checkpoint 05E (Document 010 §§4.2 & 4.4 & Document 032 Stage 05):
- Evaluates one TemperatureScoreResult against a versioned internal policy.
- Classifies the score as:
    - 'above_threshold' if score > threshold
    - 'at_or_below_threshold' if score <= threshold
    - 'unscored' if the score result is unscored, missing, or non-finite
- Requires a finite, positive configured threshold (> 0).
- Preserves the score, configured threshold, baseline version, window bounds,
  machine ID, baseline ID, policy version, and reason when unscored.
- Stops before consecutive-window incident handling, threshold tuning, or baseline activation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

from digital_twin.features.anomaly_detection.scoring import TemperatureScoreResult


class PolicyDecision(str, Enum):
    """Classification outcomes for a single window temperature score."""

    ABOVE_THRESHOLD = "above_threshold"
    AT_OR_BELOW_THRESHOLD = "at_or_below_threshold"
    UNSCORED = "unscored"


@dataclass(frozen=True)
class TemperaturePolicyClassification:
    """Outcome of classifying a single window temperature score under a policy.

    CDT Stage 05 · Checkpoint 05E (Document 010 §§4.2 & 4.4):
    - decision: "above_threshold", "at_or_below_threshold", or "unscored"
    - score: observed normalized deviation score, or None if unscored
    - threshold: configured positive score threshold
    - baseline_version: version of the baseline fixture
    - window_bounds: (start_time, end_time) of the evidence window
    - reason: explanation if unscored, or None
    - baseline_id: identifier of the baseline fixture
    - machine_id: machine identifier
    - policy_id: identifier of the policy
    - policy_version: version of the policy
    - direction: directional deviation ("above", "below", "equal", or None)
    - signed_score: signed deviation score, or None
    - operating_regime: target operating regime
    - profile_version: target profile version
    """

    decision: str  # "above_threshold", "at_or_below_threshold", or "unscored"
    threshold: float
    baseline_version: str
    window_bounds: Tuple[str, str]
    machine_id: str
    score: Optional[float] = None
    reason: Optional[str] = None
    baseline_id: str = ""
    policy_id: str = "POL-TEMP-SCORE-001"
    policy_version: str = "1.0.0"
    direction: Optional[str] = None
    signed_score: Optional[float] = None
    operating_regime: Optional[str] = None
    profile_version: Optional[str] = None

    @property
    def is_above_threshold(self) -> bool:
        """True if score strictly exceeds the configured threshold."""
        return self.decision == PolicyDecision.ABOVE_THRESHOLD.value

    @property
    def is_at_or_below_threshold(self) -> bool:
        """True if score is at or below the configured threshold."""
        return self.decision == PolicyDecision.AT_OR_BELOW_THRESHOLD.value

    @property
    def is_unscored(self) -> bool:
        """True if the score result could not be classified due to unusable evidence or incompatibility."""
        return self.decision == PolicyDecision.UNSCORED.value

    @property
    def is_scored(self) -> bool:
        """True if a valid score was evaluated against the threshold."""
        return self.decision != PolicyDecision.UNSCORED.value


@dataclass(frozen=True)
class TemperatureThresholdPolicy:
    """Versioned internal policy classifying temperature anomaly scores.

    CDT Stage 05 · Checkpoint 05E (Document 010 §§4.2 & 4.4):
    - Requires a finite, positive configured threshold (> 0).
    - Classifies one TemperatureScoreResult as:
        * 'above_threshold' if score > threshold
        * 'at_or_below_threshold' if score <= threshold
        * 'unscored' if score_result is unscored or score is missing/non-finite
    - Preserves score, threshold, baseline version, window bounds, and reason when unscored.
    """

    threshold: float
    policy_id: str = "POL-TEMP-SCORE-001"
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        if (
            not isinstance(self.threshold, (int, float))
            or isinstance(self.threshold, bool)
            or not math.isfinite(self.threshold)
            or self.threshold <= 0
        ):
            raise ValueError(f"threshold must be a finite, positive number, got {self.threshold}")

        if not self.policy_id or not isinstance(self.policy_id, str) or not self.policy_id.strip():
            raise ValueError("policy_id cannot be empty")

        if not self.version or not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("version cannot be empty")

    def classify(self, score_result: TemperatureScoreResult) -> TemperaturePolicyClassification:
        """Classify a single TemperatureScoreResult per Document 010 §§4.2 & 4.4."""
        # 1. Unscored score result: preserve baseline version, window bounds, and reason
        if score_result.status != "scored" or score_result.score is None:
            return TemperaturePolicyClassification(
                decision=PolicyDecision.UNSCORED.value,
                threshold=self.threshold,
                baseline_version=score_result.baseline_version,
                window_bounds=score_result.window_bounds,
                machine_id=score_result.machine_id,
                score=None,
                reason=score_result.reason or "Score result is unscored",
                baseline_id=score_result.baseline_id,
                policy_id=self.policy_id,
                policy_version=self.version,
                direction=None,
                signed_score=None,
                operating_regime=score_result.operating_regime,
                profile_version=score_result.profile_version,
            )

        score_val = float(score_result.score)

        # 2. Non-finite score value: treat as unscored
        if not math.isfinite(score_val):
            return TemperaturePolicyClassification(
                decision=PolicyDecision.UNSCORED.value,
                threshold=self.threshold,
                baseline_version=score_result.baseline_version,
                window_bounds=score_result.window_bounds,
                machine_id=score_result.machine_id,
                score=None,
                reason=f"Score value is non-finite: {score_val}",
                baseline_id=score_result.baseline_id,
                policy_id=self.policy_id,
                policy_version=self.version,
                direction=score_result.direction,
                signed_score=score_result.signed_score,
                operating_regime=score_result.operating_regime,
                profile_version=score_result.profile_version,
            )

        # 3. Classify scored result: strictly above threshold vs at or below threshold
        if score_val > self.threshold:
            decision = PolicyDecision.ABOVE_THRESHOLD.value
        else:
            decision = PolicyDecision.AT_OR_BELOW_THRESHOLD.value

        return TemperaturePolicyClassification(
            decision=decision,
            threshold=self.threshold,
            baseline_version=score_result.baseline_version,
            window_bounds=score_result.window_bounds,
            machine_id=score_result.machine_id,
            score=score_val,
            reason=None,
            baseline_id=score_result.baseline_id,
            policy_id=self.policy_id,
            policy_version=self.version,
            direction=score_result.direction,
            signed_score=score_result.signed_score,
            operating_regime=score_result.operating_regime,
            profile_version=score_result.profile_version,
        )

    def evaluate(self, score_result: TemperatureScoreResult) -> TemperaturePolicyClassification:
        """Alias for classify."""
        return self.classify(score_result)
