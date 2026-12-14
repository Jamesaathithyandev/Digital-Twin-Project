"""Tests for Internal Temperature Scorer (Normalized Robust Statistical Deviation).

CDT Stage 05 · Checkpoint 05D (Document 010 §4.2 & Document 032 Stage 05):
- Evaluates an eligible window summary against an explicit baseline fixture.
- Requires target operating regime and profile version. Returns unscored with a clear reason
  if either is missing or blank. Never fills missing target context from the baseline.
- If the window contains observation references, verifies that their stored profile versions
  agree with the supplied target profile.
- Returns unscored with a clear reason for a non-finite baseline median, a non-finite MAD,
  or a negative MAD. Preserves the zero-MAD scale-floor behavior.
- Computes absolute difference from the baseline median divided by max(MAD, scale_floor).
- Requires a finite, positive floor (scale_floor > 0 and math.isfinite(scale_floor)).
- Preserves whether the reading is above, below, or equal to the median.
- Records baseline version, baseline ID, and window bounds with the result.
- Returns an unscored result (status="unscored", score=None) for unusable evidence
  or mismatched machine ID, operating regime, profile version, or channel.
- Preserves tenant isolation and session authorization on application wiring.
"""

from __future__ import annotations

import math
import unittest
from datetime import datetime, timezone
from typing import Sequence

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import BaselineCandidate
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.anomaly_detection.scoring import (
    DEFAULT_SCALE_FLOOR,
    TemperatureScoreResult,
    score_temperature_window,
)
from digital_twin.features.twins.service import ObservationReference


class TestTemperatureScorer(unittest.TestCase):
    """Unit and integration test suite for internal temperature scorer (Checkpoint 05D)."""

    def setUp(self) -> None:
        self.machine_id = "machine-motor-01"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"
        self.window_bounds = ("2026-11-24T16:00:00Z", "2026-11-24T16:00:10Z")

        self.baseline = BaselineCandidate(
            baseline_id="baseline-motor-01-temp-v1",
            version="1.0.0",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            feature_name="median_celsius",
            median=60.0,
            mad=2.0,
            training_window_ids=("win-1", "win-2", "win-3", "win-4"),
            training_episode_ids=("ep-1", "ep-2", "ep-3", "ep-4"),
            window_count=4,
            episode_count=4,
            created_at="2026-11-24T15:00:00Z",
            status="candidate",
        )

    def _create_summary(
        self,
        median_celsius: float = 65.0,
        status: str = "sufficient",
        expected_slots: int = 10,
        valid_slots: int = 10,
        coverage: float = 1.0,
        machine_id: str | None = None,
        channel: str | None = None,
        selected_references: Sequence[ObservationReference] = (),
    ) -> TemperatureWindowSummary:
        return TemperatureWindowSummary(
            status=status,
            machine_id=machine_id or self.machine_id,
            run_scope="live",
            channel=channel or self.channel,
            window_bounds=self.window_bounds,
            expected_slot_count=expected_slots,
            valid_slot_count=valid_slots,
            coverage=coverage,
            median_celsius=median_celsius if status == "sufficient" else None,
            selected_readings_count=valid_slots if status == "sufficient" else 0,
            selected_references=tuple(selected_references),
        )

    # -------------------------------------------------------------------------
    # 1. Known Score Tests (Above, Below, and Equal to Median)
    # -------------------------------------------------------------------------

    def test_known_score_above_median(self) -> None:
        """Verifies normalized score when window median is strictly above baseline median."""
        summary = self._create_summary(median_celsius=65.0)

        result = score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            scale_floor=0.5,
        )

        self.assertEqual(result.status, "scored")
        self.assertTrue(result.is_scored)
        self.assertFalse(result.is_unscored)

        # effective_scale = max(2.0, 0.5) = 2.0
        # raw_diff = 65.0 - 60.0 = 5.0
        # score = 5.0 / 2.0 = 2.5
        self.assertAlmostEqual(result.score, 2.5)
        self.assertAlmostEqual(result.signed_score, 2.5)
        self.assertEqual(result.direction, "above")

        # Verify recorded metadata
        self.assertEqual(result.baseline_id, "baseline-motor-01-temp-v1")
        self.assertEqual(result.baseline_version, "1.0.0")
        self.assertEqual(result.window_bounds, self.window_bounds)
        self.assertEqual(result.machine_id, self.machine_id)
        self.assertEqual(result.channel, "temperature")
        self.assertEqual(result.operating_regime, self.operating_regime)
        self.assertEqual(result.profile_version, self.profile_version)
        self.assertAlmostEqual(result.median_celsius, 65.0)
        self.assertAlmostEqual(result.baseline_median, 60.0)
        self.assertAlmostEqual(result.baseline_mad, 2.0)
        self.assertAlmostEqual(result.effective_scale, 2.0)
        self.assertAlmostEqual(result.scale_floor, 0.5)

    def test_known_score_below_median(self) -> None:
        """Verifies normalized score and direction when window median is below baseline median."""
        summary = self._create_summary(median_celsius=57.0)

        result = score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            scale_floor=0.5,
        )

        self.assertEqual(result.status, "scored")
        self.assertTrue(result.is_scored)

        # raw_diff = 57.0 - 60.0 = -3.0
        # effective_scale = max(2.0, 0.5) = 2.0
        # score = |-3.0| / 2.0 = 1.5
        # signed_score = -1.5
        self.assertAlmostEqual(result.score, 1.5)
        self.assertAlmostEqual(result.signed_score, -1.5)
        self.assertEqual(result.direction, "below")

    def test_known_score_equal_to_median(self) -> None:
        """Verifies score of 0.0 and direction 'equal' when reading matches baseline median."""
        summary = self._create_summary(median_celsius=60.0)

        result = score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            scale_floor=0.5,
        )

        self.assertEqual(result.status, "scored")
        self.assertAlmostEqual(result.score, 0.0)
        self.assertAlmostEqual(result.signed_score, 0.0)
        self.assertEqual(result.direction, "equal")

    # -------------------------------------------------------------------------
    # 2. Zero MAD & Scale Floor Tests
    # -------------------------------------------------------------------------

    def test_zero_mad_uses_scale_floor(self) -> None:
        """Verifies that a baseline with zero MAD uses the positive scale floor, preventing division by zero."""
        zero_mad_baseline = BaselineCandidate(
            baseline_id="baseline-motor-01-temp-zero-mad",
            version="1.0.0",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            feature_name="median_celsius",
            median=60.0,
            mad=0.0,  # Zero MAD from perfectly identical training windows
            training_window_ids=("w1", "w2", "w3"),
            training_episode_ids=("e1", "e2", "e3"),
            window_count=3,
            episode_count=3,
            created_at="2026-11-24T15:00:00Z",
            status="candidate",
        )

        summary = self._create_summary(median_celsius=63.0)

        result = score_temperature_window(
            summary=summary,
            baseline=zero_mad_baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            scale_floor=1.0,
        )

        self.assertEqual(result.status, "scored")
        # effective_scale = max(0.0, 1.0) = 1.0
        # score = |63.0 - 60.0| / 1.0 = 3.0
        self.assertAlmostEqual(result.effective_scale, 1.0)
        self.assertAlmostEqual(result.score, 3.0)
        self.assertAlmostEqual(result.signed_score, 3.0)
        self.assertEqual(result.direction, "above")
        self.assertTrue(math.isfinite(result.score))

    def test_scale_floor_validation(self) -> None:
        """Verifies that non-positive, non-finite, or non-numeric scale floors are rejected with ValueError."""
        summary = self._create_summary(median_celsius=65.0)

        invalid_floors = [0.0, -0.5, -1.0, float("nan"), float("inf"), float("-inf"), "0.5", None, True, False]
        for invalid_floor in invalid_floors:
            with self.subTest(floor=invalid_floor):
                with self.assertRaises(ValueError):
                    score_temperature_window(
                        summary=summary,
                        baseline=self.baseline,
                        operating_regime=self.operating_regime,
                        profile_version=self.profile_version,
                        scale_floor=invalid_floor,  # type: ignore
                    )

    # -------------------------------------------------------------------------
    # 3. Missing or Blank Target Context Tests (Never Filled from Baseline)
    # -------------------------------------------------------------------------

    def test_missing_or_blank_operating_regime_returns_unscored(self) -> None:
        """Verifies that missing or blank target operating regime returns unscored and is never filled from baseline."""
        summary = self._create_summary(median_celsius=65.0)

        blank_regimes = [None, "", "   ", "\t\n"]
        for blank_regime in blank_regimes:
            with self.subTest(regime=repr(blank_regime)):
                result = score_temperature_window(
                    summary=summary,
                    baseline=self.baseline,
                    operating_regime=blank_regime,  # type: ignore
                    profile_version=self.profile_version,
                )

                self.assertEqual(result.status, "unscored")
                self.assertTrue(result.is_unscored)
                self.assertFalse(result.is_scored)
                self.assertIsNone(result.score)
                # CRITICAL: Missing context must NEVER be filled from baseline
                self.assertIsNone(result.operating_regime)
                self.assertNotEqual(result.operating_regime, self.baseline.operating_regime)
                self.assertIn("missing target operating regime", result.reason.lower())

    def test_missing_or_blank_profile_version_returns_unscored(self) -> None:
        """Verifies that missing or blank target profile version returns unscored and is never filled from baseline."""
        summary = self._create_summary(median_celsius=65.0)

        blank_profiles = [None, "", "   ", "\t\n"]
        for blank_profile in blank_profiles:
            with self.subTest(profile=repr(blank_profile)):
                result = score_temperature_window(
                    summary=summary,
                    baseline=self.baseline,
                    operating_regime=self.operating_regime,
                    profile_version=blank_profile,  # type: ignore
                )

                self.assertEqual(result.status, "unscored")
                self.assertTrue(result.is_unscored)
                self.assertFalse(result.is_scored)
                self.assertIsNone(result.score)
                # CRITICAL: Missing context must NEVER be filled from baseline
                self.assertIsNone(result.profile_version)
                self.assertNotEqual(result.profile_version, self.baseline.profile_version)
                self.assertIn("missing target profile version", result.reason.lower())

    # -------------------------------------------------------------------------
    # 4. Conflicting Observation References Profile Versions Tests
    # -------------------------------------------------------------------------

    def test_conflicting_observation_profile_version_returns_unscored(self) -> None:
        """Verifies that if window contains observation references whose profile version conflicts with target profile, unscored is returned."""
        ref_good = ObservationReference(
            source_id="sensor-01",
            run_scope="live",
            event_id="evt-01",
            provenance="simulated",
            profile_version="1.0.0",
        )
        ref_conflicting = ObservationReference(
            source_id="sensor-01",
            run_scope="live",
            event_id="evt-02",
            provenance="simulated",
            profile_version="2.0.0",  # Conflicting profile version
        )

        summary_with_conflict = self._create_summary(
            median_celsius=65.0,
            selected_references=[ref_good, ref_conflicting],
        )

        result = score_temperature_window(
            summary=summary_with_conflict,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version="1.0.0",
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("conflicting observation profile version", result.reason.lower())
        self.assertIn("evt-02", result.reason)
        self.assertIn("2.0.0", result.reason)

    def test_observation_reference_with_missing_profile_version_returns_unscored(self) -> None:
        """Verifies that an observation reference with profile_version=None conflicts with target profile."""
        ref_none = ObservationReference(
            source_id="sensor-01",
            run_scope="live",
            event_id="evt-none",
            provenance="simulated",
            profile_version=None,
        )

        summary_none = self._create_summary(
            median_celsius=65.0,
            selected_references=[ref_none],
        )

        result = score_temperature_window(
            summary=summary_none,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version="1.0.0",
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("conflicting observation profile version", result.reason.lower())

    def test_matching_observation_profile_versions_scored_successfully(self) -> None:
        """Verifies that observation references agreeing with target profile score successfully."""
        ref1 = ObservationReference(
            source_id="sensor-01",
            run_scope="live",
            event_id="evt-01",
            provenance="simulated",
            profile_version="1.0.0",
        )
        ref2 = ObservationReference(
            source_id="sensor-01",
            run_scope="live",
            event_id="evt-02",
            provenance="simulated",
            profile_version="1.0.0",
        )

        summary_matching = self._create_summary(
            median_celsius=65.0,
            selected_references=[ref1, ref2],
        )

        result = score_temperature_window(
            summary=summary_matching,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version="1.0.0",
        )

        self.assertEqual(result.status, "scored")
        self.assertAlmostEqual(result.score, 2.5)

    # -------------------------------------------------------------------------
    # 5. Invalid Baseline Statistics Tests (Non-finite Median, Non-finite/Negative MAD)
    # -------------------------------------------------------------------------

    def test_non_finite_baseline_median_returns_unscored(self) -> None:
        """Verifies that a non-finite baseline median (NaN, Inf, -Inf) returns unscored."""
        summary = self._create_summary(median_celsius=65.0)

        for bad_median in [float("nan"), float("inf"), float("-inf")]:
            with self.subTest(median=bad_median):
                bad_baseline = BaselineCandidate(
                    baseline_id="base-bad-med",
                    version="1.0.0",
                    machine_id=self.machine_id,
                    operating_regime=self.operating_regime,
                    channel=self.channel,
                    profile_version=self.profile_version,
                    feature_name="median_celsius",
                    median=bad_median,
                    mad=2.0,
                    training_window_ids=("w1", "w2", "w3"),
                    training_episode_ids=("e1", "e2", "e3"),
                    window_count=3,
                    episode_count=3,
                    status="candidate",
                )

                result = score_temperature_window(
                    summary=summary,
                    baseline=bad_baseline,
                    operating_regime=self.operating_regime,
                    profile_version=self.profile_version,
                )

                self.assertEqual(result.status, "unscored")
                self.assertIsNone(result.score)
                self.assertIn("invalid baseline statistics", result.reason.lower())
                self.assertIn("median", result.reason.lower())

    def test_non_finite_baseline_mad_returns_unscored(self) -> None:
        """Verifies that a non-finite baseline MAD (NaN, Inf, -Inf) returns unscored."""
        summary = self._create_summary(median_celsius=65.0)

        for bad_mad in [float("nan"), float("inf"), float("-inf")]:
            with self.subTest(mad=bad_mad):
                bad_baseline = BaselineCandidate(
                    baseline_id="base-bad-mad",
                    version="1.0.0",
                    machine_id=self.machine_id,
                    operating_regime=self.operating_regime,
                    channel=self.channel,
                    profile_version=self.profile_version,
                    feature_name="median_celsius",
                    median=60.0,
                    mad=bad_mad,
                    training_window_ids=("w1", "w2", "w3"),
                    training_episode_ids=("e1", "e2", "e3"),
                    window_count=3,
                    episode_count=3,
                    status="candidate",
                )

                result = score_temperature_window(
                    summary=summary,
                    baseline=bad_baseline,
                    operating_regime=self.operating_regime,
                    profile_version=self.profile_version,
                )

                self.assertEqual(result.status, "unscored")
                self.assertIsNone(result.score)
                self.assertIn("invalid baseline statistics", result.reason.lower())
                self.assertIn("mad", result.reason.lower())

    def test_negative_baseline_mad_returns_unscored(self) -> None:
        """Verifies that a negative baseline MAD returns unscored."""
        summary = self._create_summary(median_celsius=65.0)

        for neg_mad in [-0.1, -1.0, -5.5]:
            with self.subTest(mad=neg_mad):
                bad_baseline = BaselineCandidate(
                    baseline_id="base-neg-mad",
                    version="1.0.0",
                    machine_id=self.machine_id,
                    operating_regime=self.operating_regime,
                    channel=self.channel,
                    profile_version=self.profile_version,
                    feature_name="median_celsius",
                    median=60.0,
                    mad=neg_mad,
                    training_window_ids=("w1", "w2", "w3"),
                    training_episode_ids=("e1", "e2", "e3"),
                    window_count=3,
                    episode_count=3,
                    status="candidate",
                )

                result = score_temperature_window(
                    summary=summary,
                    baseline=bad_baseline,
                    operating_regime=self.operating_regime,
                    profile_version=self.profile_version,
                )

                self.assertEqual(result.status, "unscored")
                self.assertIsNone(result.score)
                self.assertIn("invalid baseline statistics", result.reason.lower())
                self.assertIn("non-negative", result.reason.lower())

    # -------------------------------------------------------------------------
    # 6. Unusable Evidence Tests (Insufficient Data, Non-finite Median)
    # -------------------------------------------------------------------------

    def test_unusable_evidence_insufficient_data(self) -> None:
        """Verifies that a window summary with insufficient data yields an unscored result."""
        insufficient_summary = self._create_summary(
            status="insufficient_data",
            expected_slots=10,
            valid_slots=5,
            coverage=0.5,
        )

        result = score_temperature_window(
            summary=insufficient_summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )

        self.assertEqual(result.status, "unscored")
        self.assertTrue(result.is_unscored)
        self.assertFalse(result.is_scored)
        self.assertIsNone(result.score)
        self.assertIsNone(result.direction)
        self.assertIsNone(result.signed_score)
        self.assertIn("insufficient coverage", result.reason.lower())

        # Still records baseline version and window bounds
        self.assertEqual(result.baseline_version, self.baseline.version)
        self.assertEqual(result.baseline_id, self.baseline.baseline_id)
        self.assertEqual(result.window_bounds, self.window_bounds)

    def test_unusable_evidence_non_finite_median(self) -> None:
        """Verifies that a summary with a NaN median produces an unscored result."""
        nan_summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="live",
            channel=self.channel,
            window_bounds=self.window_bounds,
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=float("nan"),
            selected_readings_count=10,
        )

        result = score_temperature_window(
            summary=nan_summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("non-finite", result.reason.lower())

    # -------------------------------------------------------------------------
    # 7. Incompatibility Tests (Machine, Regime, Profile, Channel)
    # -------------------------------------------------------------------------

    def test_incompatible_machine_id(self) -> None:
        """Verifies that a window summary for a different machine yields an unscored result."""
        foreign_summary = self._create_summary(
            median_celsius=65.0,
            machine_id="foreign-motor-99",
        )

        result = score_temperature_window(
            summary=foreign_summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("machine mismatch", result.reason.lower())
        self.assertEqual(result.machine_id, "foreign-motor-99")

    def test_incompatible_operating_regime(self) -> None:
        """Verifies that an operating regime mismatch yields an unscored result."""
        summary = self._create_summary(median_celsius=65.0)

        result = score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime="overload_120",  # Incompatible with baseline's "nominal"
            profile_version=self.profile_version,
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("operating regime mismatch", result.reason.lower())
        self.assertEqual(result.operating_regime, "overload_120")

    def test_incompatible_profile_version(self) -> None:
        """Verifies that a sensor profile version mismatch yields an unscored result."""
        summary = self._create_summary(median_celsius=65.0)

        result = score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version="2.0.0",  # Incompatible with baseline's "1.0.0"
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("profile version mismatch", result.reason.lower())
        self.assertEqual(result.profile_version, "2.0.0")

    def test_incompatible_channel(self) -> None:
        """Verifies that a channel mismatch yields an unscored result."""
        vibration_summary = self._create_summary(
            median_celsius=65.0,
            channel="vibration",
        )

        result = score_temperature_window(
            summary=vibration_summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )

        self.assertEqual(result.status, "unscored")
        self.assertIsNone(result.score)
        self.assertIn("channel mismatch", result.reason.lower())

    # -------------------------------------------------------------------------
    # 8. Application Wiring & Session Authorization Tests
    # -------------------------------------------------------------------------

    def test_application_wiring_session_gating(self) -> None:
        """Verifies that app.score_temperature_window enforces session authorization and machine inspection permissions."""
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

        summary = self._create_summary(median_celsius=65.0)

        # 1. Missing session token returns None
        result_no_session = app.score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            session_token=None,
        )
        self.assertIsNone(result_no_session)

        # 2. Invalid session token returns None
        result_invalid_session = app.score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            session_token="invalid-token-xyz",
        )
        self.assertIsNone(result_invalid_session)

        # 3. Foreign user cannot inspect machine -> returns None
        result_foreign = app.score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            session_token=foreign_session.session_token,
        )
        self.assertIsNone(result_foreign)

        # 4. Unknown machine returns None
        unknown_summary = self._create_summary(median_celsius=65.0, machine_id="machine-unknown")
        result_unknown = app.score_temperature_window(
            summary=unknown_summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            session_token=session.session_token,
        )
        self.assertIsNone(result_unknown)

        # 5. Missing target context in app call returns unscored result
        result_no_regime = app.score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=None,
            profile_version=self.profile_version,
            session_token=session.session_token,
        )
        self.assertIsNotNone(result_no_regime)
        self.assertEqual(result_no_regime.status, "unscored")
        self.assertIsNone(result_no_regime.operating_regime)

        # 6. Authorized session successfully returns scored result
        result_authorized = app.score_temperature_window(
            summary=summary,
            baseline=self.baseline,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            session_token=session.session_token,
        )
        self.assertIsNotNone(result_authorized)
        self.assertIsInstance(result_authorized, TemperatureScoreResult)
        self.assertEqual(result_authorized.status, "scored")
        self.assertAlmostEqual(result_authorized.score, 2.5)
        self.assertEqual(result_authorized.direction, "above")


if __name__ == "__main__":
    unittest.main()
