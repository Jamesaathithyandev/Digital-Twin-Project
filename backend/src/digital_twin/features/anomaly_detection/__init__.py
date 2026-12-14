"""Anomaly detection feature package.

CDT Stage 05 (Document 010 §§3–7 & Document 032 Stage 05).
"""

from digital_twin.features.anomaly_detection.baselines import (
    DEFAULT_MIN_INDEPENDENT_EPISODES,
    BaselineCandidate,
    CandidateWindowRecord,
    fit_temperature_baseline_candidate,
)
from digital_twin.features.anomaly_detection.features import (
    DEFAULT_PILOT_MIN_COVERAGE,
    TemperatureWindowSummary,
    extract_temperature_window_features,
)
from digital_twin.features.anomaly_detection.incidents import (
    TemperatureIncident,
    TemperatureIncidentTracker,
)
from digital_twin.features.anomaly_detection.policies import (
    PolicyDecision,
    TemperaturePolicyClassification,
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.rules import (
    TemperatureThresholdRule,
    ThresholdAlert,
    ThresholdEvaluationResult,
    ThresholdStatus,
    WindowBounds,
)
from digital_twin.features.anomaly_detection.scoring import (
    DEFAULT_SCALE_FLOOR,
    TemperatureScoreResult,
    score_temperature_window,
)

__all__ = [
    "DEFAULT_MIN_INDEPENDENT_EPISODES",
    "DEFAULT_PILOT_MIN_COVERAGE",
    "DEFAULT_SCALE_FLOOR",
    "BaselineCandidate",
    "CandidateWindowRecord",
    "PolicyDecision",
    "TemperatureIncident",
    "TemperatureIncidentTracker",
    "TemperaturePolicyClassification",
    "TemperatureScoreResult",
    "TemperatureThresholdPolicy",
    "TemperatureThresholdRule",
    "TemperatureWindowSummary",
    "ThresholdAlert",
    "ThresholdEvaluationResult",
    "ThresholdStatus",
    "WindowBounds",
    "extract_temperature_window_features",
    "fit_temperature_baseline_candidate",
    "score_temperature_window",
]
