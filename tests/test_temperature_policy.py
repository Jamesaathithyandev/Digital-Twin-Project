"""Tests for Versioned Temperature Score Policy (Checkpoint 05E).

CDT Stage 05 · Checkpoint 05E (Document 010 §§4.2 & 4.4 & Document 032 Stage 05):
- Evaluates one TemperatureScoreResult against a versioned internal policy.
- Classifies the score as:
    * 'above_threshold' if score > threshold
    * 'at_or_below_threshold' if score <= threshold
    * 'unscored' if score result is unscored or score is missing/non-finite
- Requires a finite, positive configured threshold (> 0).
- Preserves the score, threshold, baseline version, window bounds, and reason when unscored.
- Uses synthetic test thresholds explicitly labeled as such.
- Verifies session authorization and machine inspection permissions on application wiring.
- Stops before consecutive-window incident handling, threshold tuning, or baseline activation.
"""

from __future__ import annotations

import math
import unittest
from datetime import datetime, timezone
from typing import Optional, Tuple

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import BaselineCandidate
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.anomaly_detection.policies import (
    PolicyDecision,
    TemperaturePolicyClassification,
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.scoring import (
    TemperatureScoreResult,
    score_temperature_window,
)

# Synthetic test threshold for unit and integration verification (Document 010 §4.2):
# This value is a synthetic scenario setting used to exercise threshold boundaries,
# not a tuned production threshold.
SYNTHETIC_TEST_THRESHOLD: float = 3.0


class TestTemperatureThresholdPolicy(unittest.TestCase):
    """Unit and integration test suite for versioned temperature score policy (Checkpoint 05E)."""

    def setUp(self) -> None:
        self.machine_id = "machine-motor-01"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"
        self.window_bounds = ("2026-11-24T16:00:00Z", "2026-11-24T16:00:10Z")
        self.baseline_id = "baseline-motor-01-temp-v1"
        self.baseline_version = "1.0.0"

        # Versioned policy configured with synthetic test threshold
        self.policy = TemperatureThresholdPolicy(
            threshold=SYNTHETIC_TEST_THRESHOLD,
            policy_id="POL-TEMP-SCORE-TEST-001",
            version="1.0.0",
        )

    def _create_score_result(
        self,
        score: Optional[float] = 2.0,
        status: str = "scored",
        direction: Optional[str] = "above",
        reason: Optional[str] = None,
        machine_id: Optional[str] = None,
        baseline_id: Optional[str] = None,
        baseline_version: Optional[str] = None,
        window_bounds: Optional[Tuple[str, str]] = None,
    ) -> TemperatureScoreResult:
        """Helper to create a TemperatureScoreResult fixture."""
        return TemperatureScoreResult(
            status=status,
            window_bounds=window_bounds or self.window_bounds,
            baseline_id=baseline_id or self.baseline_id,
            baseline_version=baseline_version or self.baseline_version,
            machine_id=machine_id or self.machine_id,
            channel=self.channel,
            score=score if status == "scored" else None,
            direction=direction if status == "scored" else None,
            signed_score=score if status == "scored" else None,
            median_celsius=66.0 if status == "scored" else None,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            reason=reason if status == "unscored" else None,
        )

    # -------------------------------------------------------------------------
    # 1. Scores Below, Equal to, and Above Threshold
    # -------------------------------------------------------------------------

    def test_score_below_threshold(self) -> None:
        """Verifies that a score strictly below the synthetic threshold is classified as at_or_below_threshold."""
        # Score 2.0 < Threshold 3.0
        score_result = self._create_score_result(score=2.0)

        classification = self.policy.classify(score_result)

        self.assertEqual(classification.decision, PolicyDecision.AT_OR_BELOW_THRESHOLD.value)
        self.assertEqual(classification.decision, "at_or_below_threshold")
        self.assertTrue(classification.is_at_or_below_threshold)
        self.assertFalse(classification.is_above_threshold)
        self.assertFalse(classification.is_unscored)
        self.assertTrue(classification.is_scored)

        # Preserved fields
        self.assertAlmostEqual(classification.score, 2.0)
        self.assertAlmostEqual(classification.threshold, SYNTHETIC_TEST_THRESHOLD)
        self.assertEqual(classification.baseline_version, self.baseline_version)
        self.assertEqual(classification.window_bounds, self.window_bounds)
        self.assertIsNone(classification.reason)
        self.assertEqual(classification.machine_id, self.machine_id)
        self.assertEqual(classification.baseline_id, self.baseline_id)
        self.assertEqual(classification.policy_id, "POL-TEMP-SCORE-TEST-001")
        self.assertEqual(classification.policy_version, "1.0.0")

    def test_score_equal_to_threshold(self) -> None:
        """Verifies that a score exactly equal to the synthetic threshold is classified as at_or_below_threshold."""
        # Score 3.0 == Threshold 3.0
        score_result = self._create_score_result(score=SYNTHETIC_TEST_THRESHOLD)

        classification = self.policy.classify(score_result)

        self.assertEqual(classification.decision, "at_or_below_threshold")
        self.assertTrue(classification.is_at_or_below_threshold)
        self.assertFalse(classification.is_above_threshold)
        self.assertAlmostEqual(classification.score, SYNTHETIC_TEST_THRESHOLD)
        self.assertAlmostEqual(classification.threshold, SYNTHETIC_TEST_THRESHOLD)
        self.assertEqual(classification.baseline_version, self.baseline_version)
        self.assertEqual(classification.window_bounds, self.window_bounds)
        self.assertIsNone(classification.reason)

    def test_score_above_threshold(self) -> None:
        """Verifies that a score strictly exceeding the synthetic threshold is classified as above_threshold."""
        # Score 4.5 > Threshold 3.0
        score_result = self._create_score_result(score=4.5)

        classification = self.policy.classify(score_result)

        self.assertEqual(classification.decision, PolicyDecision.ABOVE_THRESHOLD.value)
        self.assertEqual(classification.decision, "above_threshold")
        self.assertTrue(classification.is_above_threshold)
        self.assertFalse(classification.is_at_or_below_threshold)
        self.assertFalse(classification.is_unscored)
        self.assertTrue(classification.is_scored)

        # Preserved fields
        self.assertAlmostEqual(classification.score, 4.5)
        self.assertAlmostEqual(classification.threshold, SYNTHETIC_TEST_THRESHOLD)
        self.assertEqual(classification.baseline_version, self.baseline_version)
        self.assertEqual(classification.window_bounds, self.window_bounds)
        self.assertIsNone(classification.reason)
        self.assertEqual(classification.direction, "above")

    # -------------------------------------------------------------------------
    # 2. Unscored Window Result & Non-Finite Score
    # -------------------------------------------------------------------------

    def test_unscored_window_result(self) -> None:
        """Verifies that an unscored window result produces an unscored classification preserving reason."""
        unscored_reason = "Unusable evidence: window has insufficient coverage (50.0% < 80.0%)"
        unscored_result = self._create_score_result(
            score=None,
            status="unscored",
            reason=unscored_reason,
        )

        classification = self.policy.classify(unscored_result)

        self.assertEqual(classification.decision, PolicyDecision.UNSCORED.value)
        self.assertEqual(classification.decision, "unscored")
        self.assertTrue(classification.is_unscored)
        self.assertFalse(classification.is_scored)
        self.assertFalse(classification.is_above_threshold)
        self.assertFalse(classification.is_at_or_below_threshold)

        # Critical: preserve score as None, threshold, baseline version, window bounds, and reason
        self.assertIsNone(classification.score)
        self.assertAlmostEqual(classification.threshold, SYNTHETIC_TEST_THRESHOLD)
        self.assertEqual(classification.baseline_version, self.baseline_version)
        self.assertEqual(classification.window_bounds, self.window_bounds)
        self.assertEqual(classification.reason, unscored_reason)
        self.assertEqual(classification.machine_id, self.machine_id)
        self.assertEqual(classification.baseline_id, self.baseline_id)

    def test_non_finite_score_value_classified_as_unscored(self) -> None:
        """Verifies that a score result with a NaN or Inf score value is classified as unscored."""
        for non_finite in [float("nan"), float("inf"), float("-inf")]:
            with self.subTest(score=non_finite):
                score_result = self._create_score_result(score=non_finite, status="scored")
                classification = self.policy.classify(score_result)

                self.assertEqual(classification.decision, "unscored")
                self.assertTrue(classification.is_unscored)
                self.assertIsNone(classification.score)
                self.assertIn("non-finite", classification.reason.lower())

    # -------------------------------------------------------------------------
    # 3. Invalid Threshold Validation
    # -------------------------------------------------------------------------

    def test_invalid_thresholds_rejected(self) -> None:
        """Verifies that non-positive, non-finite, boolean, and non-numeric thresholds are rejected with ValueError."""
        invalid_thresholds = [
            0.0,
            -0.001,
            -1.0,
            -5.5,
            float("nan"),
            float("inf"),
            float("-inf"),
            "3.0",
            None,
            True,
            False,
        ]

        for invalid_th in invalid_thresholds:
            with self.subTest(threshold=invalid_th):
                with self.assertRaises(ValueError):
                    TemperatureThresholdPolicy(threshold=invalid_th)  # type: ignore

    def test_empty_policy_metadata_rejected(self) -> None:
        """Verifies that empty policy_id or version strings are rejected with ValueError."""
        with self.assertRaises(ValueError):
            TemperatureThresholdPolicy(threshold=3.0, policy_id="")

        with self.assertRaises(ValueError):
            TemperatureThresholdPolicy(threshold=3.0, policy_id="   ")

        with self.assertRaises(ValueError):
            TemperatureThresholdPolicy(threshold=3.0, version="")

        with self.assertRaises(ValueError):
            TemperatureThresholdPolicy(threshold=3.0, version="   ")

    # -------------------------------------------------------------------------
    # 4. End-to-End Pipeline: Window Summary -> Scorer -> Policy
    # -------------------------------------------------------------------------

    def test_end_to_end_scoring_and_policy_classification(self) -> None:
        """Verifies complete chain from TemperatureWindowSummary through score_temperature_window to policy classification."""
        baseline = BaselineCandidate(
            baseline_id="base-motor-01-temp",
            version="1.0.0",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            feature_name="median_celsius",
            median=60.0,
            mad=2.0,
            training_window_ids=("w1", "w2", "w3"),
            training_episode_ids=("e1", "e2", "e3"),
            window_count=3,
            episode_count=3,
            status="candidate",
        )

        # 1. Normal healthy window: median 62.0 °C
        # effective_scale = max(2.0, 0.5) = 2.0
        # raw_diff = 62.0 - 60.0 = 2.0 -> score = 2.0 / 2.0 = 1.0
        # 1.0 <= SYNTHETIC_TEST_THRESHOLD (3.0) -> at_or_below_threshold
        normal_summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="live",
            channel=self.channel,
            window_bounds=self.window_bounds,
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=62.0,
            selected_readings_count=10,
        )
        score_normal = score_temperature_window(
            summary=normal_summary,
            baseline=baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        self.assertEqual(score_normal.status, "scored")
        self.assertAlmostEqual(score_normal.score, 1.0)

        class_normal = self.policy.classify(score_normal)
        self.assertEqual(class_normal.decision, "at_or_below_threshold")
        self.assertTrue(class_normal.is_at_or_below_threshold)

        # 2. Elevated overheating window: median 68.0 °C
        # raw_diff = 68.0 - 60.0 = 8.0 -> score = 8.0 / 2.0 = 4.0
        # 4.0 > SYNTHETIC_TEST_THRESHOLD (3.0) -> above_threshold
        overheating_summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="live",
            channel=self.channel,
            window_bounds=self.window_bounds,
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=68.0,
            selected_readings_count=10,
        )
        score_overheat = score_temperature_window(
            summary=overheating_summary,
            baseline=baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        self.assertEqual(score_overheat.status, "scored")
        self.assertAlmostEqual(score_overheat.score, 4.0)

        class_overheat = self.policy.classify(score_overheat)
        self.assertEqual(class_overheat.decision, "above_threshold")
        self.assertTrue(class_overheat.is_above_threshold)

        # 3. Insufficient data window -> unscored
        insufficient_summary = TemperatureWindowSummary(
            status="insufficient_data",
            machine_id=self.machine_id,
            run_scope="live",
            channel=self.channel,
            window_bounds=self.window_bounds,
            expected_slot_count=10,
            valid_slot_count=4,
            coverage=0.4,
            median_celsius=None,
            selected_readings_count=0,
            reason="Coverage below minimum",
        )
        score_insufficient = score_temperature_window(
            summary=insufficient_summary,
            baseline=baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        self.assertEqual(score_insufficient.status, "unscored")

        class_insufficient = self.policy.classify(score_insufficient)
        self.assertEqual(class_insufficient.decision, "unscored")
        self.assertTrue(class_insufficient.is_unscored)
        self.assertIsNone(class_insufficient.score)
        self.assertIsNotNone(class_insufficient.reason)

    # -------------------------------------------------------------------------
    # 5. Application Wiring & Session Authorization Tests
    # -------------------------------------------------------------------------

    def test_application_wiring_session_gating(self) -> None:
        """Verifies that app.classify_temperature_score enforces session authorization and machine inspection permissions."""
        app = DigitalTwinApp()

        # Setup authorized organization, user, session, and machine
        org_acme = "org-acme"
        app.register_organization(org_acme, "Acme Motors")
        user_admin = "user-admin-01"
        app.register_user(user_admin, "admin@acme.com", "Admin User")
        app.set_user_credentials(user_admin, "admin-pass-123")
        app.add_user_to_organization(user_admin, org_acme, role="organization_admin")
        session = app.sign_in(user_admin, "admin-pass-123")

        app.register_machine(
            self.machine_id,
            org_acme,
            "Induction Motor 01",
            session_token=session.session_token,
        )

        # Setup foreign organization, user, and session
        org_foreign = "org-foreign"
        app.register_organization(org_foreign, "Foreign Corp")
        user_foreign = "user-foreign-01"
        app.register_user(user_foreign, "foreign@corp.com", "Foreign User")
        app.set_user_credentials(user_foreign, "foreign-pass-123")
        app.add_user_to_organization(user_foreign, org_foreign, role="organization_admin")
        foreign_session = app.sign_in(user_foreign, "foreign-pass-123")

        score_result = self._create_score_result(score=4.0)

        # 1. Missing session token returns None
        res_no_sess = app.classify_temperature_score(
            score_result=score_result,
            policy=self.policy,
            session_token=None,
        )
        self.assertIsNone(res_no_sess)

        # 2. Invalid session token returns None
        res_inv_sess = app.classify_temperature_score(
            score_result=score_result,
            policy=self.policy,
            session_token="invalid-token-xyz",
        )
        self.assertIsNone(res_inv_sess)

        # 3. Foreign user cannot inspect machine -> returns None
        res_foreign = app.classify_temperature_score(
            score_result=score_result,
            policy=self.policy,
            session_token=foreign_session.session_token,
        )
        self.assertIsNone(res_foreign)

        # 4. Unknown machine returns None
        unknown_score = self._create_score_result(score=4.0, machine_id="machine-unknown")
        res_unknown = app.classify_temperature_score(
            score_result=unknown_score,
            policy=self.policy,
            session_token=session.session_token,
        )
        self.assertIsNone(res_unknown)

        # 5. Authorized session returns classification
        res_auth = app.classify_temperature_score(
            score_result=score_result,
            policy=self.policy,
            session_token=session.session_token,
        )
        self.assertIsNotNone(res_auth)
        self.assertIsInstance(res_auth, TemperaturePolicyClassification)
        self.assertEqual(res_auth.decision, "above_threshold")
        self.assertAlmostEqual(res_auth.score, 4.0)


if __name__ == "__main__":
    unittest.main()
