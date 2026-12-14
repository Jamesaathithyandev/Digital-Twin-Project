"""Tests for Consecutive-Window Temperature Incident Tracking (Checkpoint 05F).

CDT Stage 05 · Checkpoint 05F (Document 010 §4.4 & Document 032 Stage 05):
- Evaluates an ordered stream of window results against a configured threshold.
- Trigger rule: opens an incident after two consecutive scores strictly above the threshold.
- Clear rule: clears an open incident after two consecutive scores strictly below the threshold.
- Streak breaks: a score at the threshold, a missing window, or an unscored window breaks the streak.
- Persistence: an open incident stays open until the clear rule is met.
- Provenance: records the first qualifying window (onset), confirmation window, and closing window.
- Idempotency: duplicate windows cannot advance either streak.
- Kept internal: stops before connecting incidents to diagnostic jobs or live telemetry.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from digital_twin.features.anomaly_detection.incidents import (
    TemperatureIncident,
    TemperatureIncidentTracker,
)
from digital_twin.features.anomaly_detection.policies import (
    PolicyDecision,
    TemperaturePolicyClassification,
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.scoring import TemperatureScoreResult

# Synthetic test threshold for unit and integration verification (Document 010 §4.2 & §4.4):
SYNTHETIC_TEST_THRESHOLD: float = 3.0


class TestTemperatureIncidentTracker(unittest.TestCase):
    """Unit and integration test suite for consecutive-window incident tracker (Checkpoint 05F)."""

    def setUp(self) -> None:
        self.machine_id = "machine-motor-01"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"
        self.baseline_id = "baseline-motor-01-temp-v1"
        self.baseline_version = "1.0.0"

        self.tracker = TemperatureIncidentTracker(
            threshold=SYNTHETIC_TEST_THRESHOLD,
            expected_stride_seconds=10.0,
        )

    def _create_score_result(
        self,
        start_sec: int,
        score: Optional[float] = 4.0,
        status: str = "scored",
        reason: Optional[str] = None,
    ) -> TemperatureScoreResult:
        """Helper to create sequentially stamped TemperatureScoreResult fixtures."""
        base_dt = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        start_dt = base_dt + timedelta(seconds=start_sec)
        end_dt = start_dt + timedelta(seconds=10)
        window_bounds = (
            start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

        return TemperatureScoreResult(
            status=status,
            window_bounds=window_bounds,
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=score if status == "scored" else None,
            direction="above" if (score and score > SYNTHETIC_TEST_THRESHOLD) else "below",
            signed_score=score if status == "scored" else None,
            median_celsius=68.0 if status == "scored" else None,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
            reason=reason if status == "unscored" else None,
        )

    # -------------------------------------------------------------------------
    # 1. Normal Opening and Clearing Cycle
    # -------------------------------------------------------------------------

    def test_incident_opens_after_two_consecutive_scores_strictly_above_threshold(self) -> None:
        """Verifies an incident opens only after two consecutive scores strictly above threshold."""
        # Window 1: score 3.5 > threshold 3.0 -> Streak 1 (candidate onset)
        w1 = self._create_score_result(start_sec=0, score=3.5)
        res1 = self.tracker.process_window(w1)

        self.assertIsNone(res1)
        self.assertFalse(self.tracker.has_active_incident)
        self.assertIsNone(self.tracker.active_incident)

        # Window 2: score 4.0 > threshold 3.0 -> Streak 2 (incident OPENS!)
        w2 = self._create_score_result(start_sec=10, score=4.0)
        res2 = self.tracker.process_window(w2)

        self.assertIsNotNone(res2)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(res2.status, "open")
        self.assertTrue(res2.is_open)
        self.assertFalse(res2.is_cleared)

        # Record first qualifying window and confirmation window
        self.assertEqual(res2.first_qualifying_window, w1)
        self.assertEqual(res2.confirmation_window, w2)
        self.assertIsNone(res2.closing_window)
        self.assertEqual(res2.machine_id, self.machine_id)
        self.assertAlmostEqual(res2.threshold, SYNTHETIC_TEST_THRESHOLD)

    def test_incident_clears_after_two_consecutive_scores_strictly_below_threshold(self) -> None:
        """Verifies an open incident clears only after two consecutive scores strictly below threshold."""
        # Open the incident: 2 windows above threshold
        w1 = self._create_score_result(start_sec=0, score=3.5)
        w2 = self._create_score_result(start_sec=10, score=4.0)
        self.tracker.process_window(w1)
        incident = self.tracker.process_window(w2)
        self.assertTrue(self.tracker.has_active_incident)

        # Window 3: score 2.0 < threshold 3.0 -> Clear streak 1 (incident stays open!)
        w3 = self._create_score_result(start_sec=20, score=2.0)
        res3 = self.tracker.process_window(w3)

        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(res3, incident)
        self.assertTrue(incident.is_open)
        self.assertIsNone(incident.closing_window)

        # Window 4: score 1.8 < threshold 3.0 -> Clear streak 2 (incident CLEARS!)
        w4 = self._create_score_result(start_sec=30, score=1.8)
        res4 = self.tracker.process_window(w4)

        self.assertFalse(self.tracker.has_active_incident)
        self.assertIsNone(self.tracker.active_incident)
        self.assertEqual(res4.status, "cleared")
        self.assertTrue(res4.is_cleared)
        self.assertFalse(res4.is_open)

        # Record closing window
        self.assertEqual(res4.closing_window, w4)
        self.assertEqual(res4.first_qualifying_window, w1)
        self.assertEqual(res4.confirmation_window, w2)

    # -------------------------------------------------------------------------
    # 2. Score Equal to Threshold Breaks Streaks
    # -------------------------------------------------------------------------

    def test_score_equal_to_threshold_breaks_opening_streak(self) -> None:
        """Verifies that a score equal to threshold breaks the opening streak, preventing incident opening."""
        # Window 1: score 3.5 > 3.0 -> Streak 1
        w1 = self._create_score_result(start_sec=0, score=3.5)
        self.tracker.process_window(w1)

        # Window 2: score 3.0 == threshold 3.0 -> Breaks streak!
        w2 = self._create_score_result(start_sec=10, score=SYNTHETIC_TEST_THRESHOLD)
        self.tracker.process_window(w2)
        self.assertFalse(self.tracker.has_active_incident)

        # Window 3: score 4.0 > 3.0 -> New Streak 1 (does not open yet!)
        w3 = self._create_score_result(start_sec=20, score=4.0)
        res3 = self.tracker.process_window(w3)
        self.assertIsNone(res3)
        self.assertFalse(self.tracker.has_active_incident)

        # Window 4: score 4.5 > 3.0 -> Streak 2 (opens now!)
        w4 = self._create_score_result(start_sec=30, score=4.5)
        incident = self.tracker.process_window(w4)

        self.assertIsNotNone(incident)
        self.assertTrue(self.tracker.has_active_incident)
        # First qualifying window is w3, confirmation window is w4
        self.assertEqual(incident.first_qualifying_window, w3)
        self.assertEqual(incident.confirmation_window, w4)

    def test_score_equal_to_threshold_breaks_clearing_streak_incident_stays_open(self) -> None:
        """Verifies that an open incident stays open when a score equals threshold, resetting the clear streak."""
        # Open incident
        w1 = self._create_score_result(start_sec=0, score=3.5)
        w2 = self._create_score_result(start_sec=10, score=4.0)
        self.tracker.process_window(w1)
        incident = self.tracker.process_window(w2)

        # Window 3: score 2.0 < 3.0 -> Clear streak 1
        w3 = self._create_score_result(start_sec=20, score=2.0)
        self.tracker.process_window(w3)
        self.assertTrue(incident.is_open)

        # Window 4: score 3.0 == threshold 3.0 -> Breaks clear streak! Incident stays OPEN!
        w4 = self._create_score_result(start_sec=30, score=SYNTHETIC_TEST_THRESHOLD)
        res4 = self.tracker.process_window(w4)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertTrue(incident.is_open)

        # Window 5: score 2.2 < 3.0 -> Clear streak 1 again (stays open)
        w5 = self._create_score_result(start_sec=40, score=2.2)
        self.tracker.process_window(w5)
        self.assertTrue(incident.is_open)

        # Window 6: score 1.9 < 3.0 -> Clear streak 2 (now CLEARS!)
        w6 = self._create_score_result(start_sec=50, score=1.9)
        cleared = self.tracker.process_window(w6)
        self.assertFalse(self.tracker.has_active_incident)
        self.assertTrue(cleared.is_cleared)
        self.assertEqual(cleared.closing_window, w6)

    # -------------------------------------------------------------------------
    # 3. Unscored Windows Break Streaks
    # -------------------------------------------------------------------------

    def test_unscored_window_breaks_opening_streak(self) -> None:
        """Verifies that an unscored window breaks the opening streak."""
        # Window 1: score 4.0 > 3.0 -> Streak 1
        w1 = self._create_score_result(start_sec=0, score=4.0)
        self.tracker.process_window(w1)

        # Window 2: Unscored window (insufficient coverage) -> Breaks streak!
        w2 = self._create_score_result(start_sec=10, status="unscored", reason="Coverage below minimum")
        self.tracker.process_window(w2)
        self.assertFalse(self.tracker.has_active_incident)

        # Window 3: score 4.2 > 3.0 -> Streak 1 (does not open yet!)
        w3 = self._create_score_result(start_sec=20, score=4.2)
        self.tracker.process_window(w3)
        self.assertFalse(self.tracker.has_active_incident)

        # Window 4: score 4.1 > 3.0 -> Streak 2 (opens now)
        w4 = self._create_score_result(start_sec=30, score=4.1)
        incident = self.tracker.process_window(w4)
        self.assertIsNotNone(incident)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(incident.first_qualifying_window, w3)
        self.assertEqual(incident.confirmation_window, w4)

    def test_unscored_window_breaks_clearing_streak_incident_stays_open(self) -> None:
        """Verifies that an unscored window breaks the clearing streak while the incident stays open."""
        # Open incident
        w1 = self._create_score_result(start_sec=0, score=4.0)
        w2 = self._create_score_result(start_sec=10, score=4.0)
        self.tracker.process_window(w1)
        incident = self.tracker.process_window(w2)

        # Window 3: score 1.5 < 3.0 -> Clear streak 1
        w3 = self._create_score_result(start_sec=20, score=1.5)
        self.tracker.process_window(w3)
        self.assertTrue(incident.is_open)

        # Window 4: Unscored window -> Breaks clear streak! Incident stays OPEN!
        w4 = self._create_score_result(start_sec=30, status="unscored", reason="Insufficient data")
        self.tracker.process_window(w4)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertTrue(incident.is_open)

        # Window 5: score 1.8 < 3.0 -> Clear streak 1 again (stays open)
        w5 = self._create_score_result(start_sec=40, score=1.8)
        self.tracker.process_window(w5)
        self.assertTrue(incident.is_open)

        # Window 6: score 1.7 < 3.0 -> Clear streak 2 (now CLEARS!)
        w6 = self._create_score_result(start_sec=50, score=1.7)
        cleared = self.tracker.process_window(w6)
        self.assertFalse(self.tracker.has_active_incident)
        self.assertTrue(cleared.is_cleared)
        self.assertEqual(cleared.closing_window, w6)

    # -------------------------------------------------------------------------
    # 4. Missing Windows Break Streaks
    # -------------------------------------------------------------------------

    def test_missing_window_breaks_opening_and_clearing_streaks(self) -> None:
        """Verifies that an explicit missing window notification breaks both opening and clearing streaks."""
        # 1. Opening streak broken by missing window
        w1 = self._create_score_result(start_sec=0, score=4.0)
        self.tracker.process_window(w1)

        # Missing window notified
        self.tracker.record_missing_window("Telemetry dropped")

        w2 = self._create_score_result(start_sec=20, score=4.0)
        res2 = self.tracker.process_window(w2)
        # w2 is new streak 1, does NOT open incident
        self.assertIsNone(res2)
        self.assertFalse(self.tracker.has_active_incident)

        w3 = self._create_score_result(start_sec=30, score=4.0)
        incident = self.tracker.process_window(w3)
        self.assertIsNotNone(incident)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(incident.first_qualifying_window, w2)
        self.assertEqual(incident.confirmation_window, w3)

        # 2. Clearing streak broken by missing window
        w4 = self._create_score_result(start_sec=40, score=1.5)
        self.tracker.process_window(w4)
        self.assertTrue(incident.is_open)

        # Missing window notified during clearing
        self.tracker.record_missing_window("Gap in replay")
        self.assertTrue(incident.is_open)

        w5 = self._create_score_result(start_sec=60, score=1.5)
        self.tracker.process_window(w5)
        # w5 is new clear streak 1, incident stays open
        self.assertTrue(incident.is_open)

        w6 = self._create_score_result(start_sec=70, score=1.5)
        cleared = self.tracker.process_window(w6)
        self.assertTrue(cleared.is_cleared)
        self.assertEqual(cleared.closing_window, w6)

    def test_stride_gap_automatically_breaks_opening_streak(self) -> None:
        """Verifies that a gap between consecutive window timestamps exceeding stride breaks the streak."""
        # Window 1: start at 0s
        w1 = self._create_score_result(start_sec=0, score=4.0)
        self.tracker.process_window(w1)

        # Window 2: starts at 40s (gap of 40s > 10s * 1.5 = 15s) -> Missing window detected!
        w2 = self._create_score_result(start_sec=40, score=4.0)
        res2 = self.tracker.process_window(w2)
        # Gap reset streak to 0, so w2 becomes streak 1, does NOT open
        self.assertIsNone(res2)
        self.assertFalse(self.tracker.has_active_incident)

        # Window 3: starts at 50s (consecutive stride 10s) -> Streak 2 (opens now)
        w3 = self._create_score_result(start_sec=50, score=4.0)
        incident = self.tracker.process_window(w3)
        self.assertIsNotNone(incident)
        self.assertEqual(incident.first_qualifying_window, w2)
        self.assertEqual(incident.confirmation_window, w3)

    # -------------------------------------------------------------------------
    # 5. Duplicate Windows Cannot Advance Either Streak
    # -------------------------------------------------------------------------

    def test_duplicate_window_cannot_advance_opening_streak(self) -> None:
        """Verifies that duplicate delivery of the same window cannot advance the opening streak."""
        # Window 1 arrives
        w1 = self._create_score_result(start_sec=0, score=4.0)
        self.tracker.process_window(w1)
        self.assertFalse(self.tracker.has_active_incident)

        # Exact same Window 1 arrives again (duplicate delivery / retry)
        w1_dup = self._create_score_result(start_sec=0, score=4.0)
        self.tracker.process_window(w1_dup)
        # Streak must NOT advance to 2!
        self.assertFalse(self.tracker.has_active_incident)

        # Exact same Window 1 arrives a third time
        self.tracker.process_window(w1)
        self.assertFalse(self.tracker.has_active_incident)

        # A new distinct Window 2 arrives -> now advances to streak 2 and OPENS!
        w2 = self._create_score_result(start_sec=10, score=4.0)
        incident = self.tracker.process_window(w2)
        self.assertIsNotNone(incident)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(incident.first_qualifying_window, w1)
        self.assertEqual(incident.confirmation_window, w2)

    def test_duplicate_window_cannot_advance_clearing_streak(self) -> None:
        """Verifies that duplicate delivery of a window below threshold cannot advance the clearing streak."""
        # Open incident
        w1 = self._create_score_result(start_sec=0, score=4.0)
        w2 = self._create_score_result(start_sec=10, score=4.0)
        self.tracker.process_window(w1)
        incident = self.tracker.process_window(w2)

        # Window 3 arrives (< threshold) -> Clear streak 1
        w3 = self._create_score_result(start_sec=20, score=2.0)
        self.tracker.process_window(w3)
        self.assertTrue(incident.is_open)

        # Window 3 duplicate arrives again (< threshold)
        w3_dup = self._create_score_result(start_sec=20, score=2.0)
        res_dup = self.tracker.process_window(w3_dup)
        # Must NOT clear incident! Clear streak remains 1!
        self.assertTrue(self.tracker.has_active_incident)
        self.assertTrue(incident.is_open)

        # Another duplicate of Window 3
        self.tracker.process_window(w3)
        self.assertTrue(incident.is_open)

        # A new distinct Window 4 arrives (< threshold) -> now advances to clear streak 2 and CLEARS!
        w4 = self._create_score_result(start_sec=30, score=1.8)
        cleared = self.tracker.process_window(w4)
        self.assertFalse(self.tracker.has_active_incident)
        self.assertTrue(cleared.is_cleared)
        self.assertEqual(cleared.closing_window, w4)

    # -------------------------------------------------------------------------
    # 6. Policy Classification Compatibility & Invalid Thresholds
    # -------------------------------------------------------------------------

    def test_processes_temperature_policy_classification_objects(self) -> None:
        """Verifies that the tracker seamlessly accepts TemperaturePolicyClassification objects."""
        policy = TemperatureThresholdPolicy(threshold=SYNTHETIC_TEST_THRESHOLD)
        tracker = TemperatureIncidentTracker(policy=policy)

        # Create two policy classifications above threshold
        w1 = self._create_score_result(start_sec=0, score=4.0)
        w2 = self._create_score_result(start_sec=10, score=4.5)
        c1 = policy.classify(w1)
        c2 = policy.classify(w2)

        tracker.process_window(c1)
        incident = tracker.process_window(c2)

        self.assertIsNotNone(incident)
        self.assertTrue(tracker.has_active_incident)
        self.assertEqual(incident.first_qualifying_window, c1)
        self.assertEqual(incident.confirmation_window, c2)

    def test_invalid_tracker_threshold_rejected(self) -> None:
        """Verifies that invalid, non-positive, or missing thresholds are rejected with ValueError."""
        for invalid_th in [0.0, -1.0, float("nan"), float("inf"), "3.0", True, False, None]:
            with self.subTest(threshold=invalid_th):
                with self.assertRaises(ValueError):
                    TemperatureIncidentTracker(threshold=invalid_th)  # type: ignore

    # -------------------------------------------------------------------------
    # 7. Regression Tests: Timezone Normalization, Out-of-Order Windows & Invalid Bounds
    # -------------------------------------------------------------------------

    def test_regression_timezone_normalized_duplicate_cannot_advance_opening_or_clearing_streak(self) -> None:
        """Regression test: the same window submitted as 16:00Z and 21:30+05:30 is recognized as a duplicate and cannot advance opening or clearing streak."""
        # 1. Opening streak verification
        # Window 1 submitted as UTC Z: 16:00:00Z to 16:00:10Z
        w1_z = TemperatureScoreResult(
            status="scored",
            window_bounds=("2026-11-24T16:00:00Z", "2026-11-24T16:00:10Z"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=4.0,  # > threshold 3.0
            direction="above",
            signed_score=4.0,
            median_celsius=68.0,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        self.tracker.process_window(w1_z)
        self.assertFalse(self.tracker.has_active_incident)

        # Same Window 1 submitted with +05:30 offset: 21:30:00+05:30 to 21:30:10+05:30
        # (21:30:00+05:30 is exactly 16:00:00Z in UTC)
        w1_offset = TemperatureScoreResult(
            status="scored",
            window_bounds=("2026-11-24T21:30:00+05:30", "2026-11-24T21:30:10+05:30"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=4.5,  # > threshold 3.0
            direction="above",
            signed_score=4.5,
            median_celsius=69.0,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        # Duplicate delivery must be ignored: opening streak does NOT advance to 2!
        self.tracker.process_window(w1_offset)
        self.assertFalse(self.tracker.has_active_incident)

        # Distinct Window 2 arrives: 16:00:10Z to 16:00:20Z -> advances streak to 2, OPENS!
        w2 = self._create_score_result(start_sec=10, score=4.0)
        incident = self.tracker.process_window(w2)
        self.assertIsNotNone(incident)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(incident.first_qualifying_window, w1_z)
        self.assertEqual(incident.confirmation_window, w2)

        # 2. Clearing streak verification
        # Window 3 submitted as UTC Z (< threshold 3.0) -> Clear streak 1
        w3_z = TemperatureScoreResult(
            status="scored",
            window_bounds=("2026-11-24T16:00:20Z", "2026-11-24T16:00:30Z"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=1.5,
            direction="below",
            signed_score=-1.5,
            median_celsius=63.0,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        self.tracker.process_window(w3_z)
        self.assertTrue(incident.is_open)

        # Same Window 3 submitted with +05:30 offset: 21:30:20+05:30 to 21:30:30+05:30
        w3_offset = TemperatureScoreResult(
            status="scored",
            window_bounds=("2026-11-24T21:30:20+05:30", "2026-11-24T21:30:30+05:30"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=1.2,
            direction="below",
            signed_score=-1.8,
            median_celsius=62.4,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        # Duplicate delivery must be ignored: clear streak does NOT advance to 2!
        self.tracker.process_window(w3_offset)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertTrue(incident.is_open)

        # Distinct Window 4 arrives (< threshold 3.0) -> advances clear streak to 2, CLEARS!
        w4 = self._create_score_result(start_sec=30, score=1.8)
        cleared = self.tracker.process_window(w4)
        self.assertFalse(self.tracker.has_active_incident)
        self.assertTrue(cleared.is_cleared)
        self.assertEqual(cleared.closing_window, w4)

    def test_regression_older_window_delivered_after_newer_cannot_advance_opening_or_clearing_streak(self) -> None:
        """Regression test: an older window delivered after a newer one is ignored without changing streaks or incident state."""
        # 1. Opening streak verification
        # Window 2 delivered first: 16:00:10Z to 16:00:20Z (score > 3.0) -> Streak 1
        w2 = self._create_score_result(start_sec=10, score=4.0)
        self.tracker.process_window(w2)
        self.assertFalse(self.tracker.has_active_incident)

        # Older Window 1 delivered out-of-order: 16:00:00Z to 16:00:10Z (score > 3.0)
        w1_older = self._create_score_result(start_sec=0, score=4.5)
        self.tracker.process_window(w1_older)
        # Must be ignored: streak does NOT advance to 2 (no incident opened) and streak is NOT broken!
        self.assertFalse(self.tracker.has_active_incident)

        # Genuinely newer Window 3 arrives: 16:00:20Z to 16:00:30Z (score > 3.0)
        w3 = self._create_score_result(start_sec=20, score=4.2)
        incident = self.tracker.process_window(w3)
        # Advances streak to 2, opens incident!
        self.assertIsNotNone(incident)
        self.assertTrue(self.tracker.has_active_incident)
        self.assertEqual(incident.first_qualifying_window, w2)
        self.assertEqual(incident.confirmation_window, w3)

        # 2. Clearing streak verification
        # Window 4 arrives (< threshold 3.0): 16:00:30Z to 16:00:40Z -> Clear streak 1
        w4 = self._create_score_result(start_sec=30, score=1.5)
        self.tracker.process_window(w4)
        self.assertTrue(incident.is_open)

        # Older window delivered out-of-order (< threshold 3.0): 16:00:25Z to 16:00:35Z
        older_clear_win = TemperatureScoreResult(
            status="scored",
            window_bounds=("2026-11-24T16:00:25Z", "2026-11-24T16:00:35Z"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=1.2,
            direction="below",
            signed_score=-1.8,
            median_celsius=62.4,
            baseline_median=60.0,
            baseline_mad=2.0,
            effective_scale=2.0,
            scale_floor=0.5,
            operating_regime=self.operating_regime,
            profile_version=self.profile_version,
        )
        self.tracker.process_window(older_clear_win)
        # Must be ignored: clear streak does NOT advance to 2, incident stays OPEN!
        self.assertTrue(self.tracker.has_active_incident)
        self.assertTrue(incident.is_open)

        # Genuinely newer Window 5 arrives (< threshold 3.0): 16:00:40Z to 16:00:50Z
        w5 = self._create_score_result(start_sec=40, score=1.6)
        cleared = self.tracker.process_window(w5)
        # Advances clear streak to 2, incident CLEARS!
        self.assertFalse(self.tracker.has_active_incident)
        self.assertTrue(cleared.is_cleared)
        self.assertEqual(cleared.closing_window, w5)

    def test_invalid_window_bounds_ignored_without_changing_streaks(self) -> None:
        """Verifies that invalid window bounds (None, unparseable, start >= end) are ignored without altering streaks."""
        w1 = self._create_score_result(start_sec=0, score=4.0)
        self.tracker.process_window(w1)
        self.assertFalse(self.tracker.has_active_incident)

        # 1. None bounds
        inv_none = TemperatureScoreResult(
            status="scored",
            window_bounds=None,  # type: ignore
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=4.5,
        )
        self.tracker.process_window(inv_none)
        self.assertFalse(self.tracker.has_active_incident)

        # 2. Unparseable string bounds
        inv_str = TemperatureScoreResult(
            status="scored",
            window_bounds=("not-a-timestamp", "also-not-a-timestamp"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=4.5,
        )
        self.tracker.process_window(inv_str)
        self.assertFalse(self.tracker.has_active_incident)

        # 3. start_time >= end_time
        inv_inverted = TemperatureScoreResult(
            status="scored",
            window_bounds=("2026-11-24T16:00:10Z", "2026-11-24T16:00:00Z"),
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            machine_id=self.machine_id,
            channel=self.channel,
            score=4.5,
        )
        self.tracker.process_window(inv_inverted)
        self.assertFalse(self.tracker.has_active_incident)

        # Window 2 arrives normally -> advances streak to 2 and OPENS!
        w2 = self._create_score_result(start_sec=10, score=4.0)
        incident = self.tracker.process_window(w2)
        self.assertIsNotNone(incident)
        self.assertEqual(incident.first_qualifying_window, w1)
        self.assertEqual(incident.confirmation_window, w2)



if __name__ == "__main__":
    unittest.main()
