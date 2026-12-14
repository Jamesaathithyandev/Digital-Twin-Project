"""Tests for Healthy Baseline Candidate Fitting.

CDT Stage 05 · Checkpoint 05C (Document 010 §§4.2 & 5 & Document 032 Stage 05):
- Fits a versioned baseline candidate using median Celsius values from explicitly reviewed
  healthy windows for one machine, operating regime, and compatible channel profile.
- Records median, median absolute deviation (MAD), training window references, and episode references.
- Strictly excludes fault, unreviewed, insufficient-data, and incompatible windows.
- Enforces configurable minimum number of independent episodes (multiple windows from one episode
  count as one episode toward that minimum).
- Status is 'candidate' awaiting review/activation (stops before activating or scoring).
- Session authorization and tenant boundaries preserved.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import (
    DEFAULT_MIN_INDEPENDENT_EPISODES,
    BaselineCandidate,
    CandidateWindowRecord,
    fit_temperature_baseline_candidate,
)
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary


class TestBaselineCandidate(unittest.TestCase):
    """Unit and integration test suite for baseline candidate fitting (Checkpoint 05C)."""

    def setUp(self) -> None:
        self.machine_id = "machine-motor-01"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"

    def _create_summary(
        self,
        median_celsius: float = 62.0,
        status: str = "sufficient",
        expected_slots: int = 10,
        valid_slots: int = 10,
        coverage: float = 1.0,
        machine_id: Optional[str] = None,
        channel: Optional[str] = None,
    ) -> TemperatureWindowSummary:
        return TemperatureWindowSummary(
            status=status,
            machine_id=machine_id or self.machine_id,
            run_scope="live",
            channel=channel or self.channel,
            window_bounds=("2026-11-24T16:00:00Z", "2026-11-24T16:00:10Z"),
            expected_slot_count=expected_slots,
            valid_slot_count=valid_slots,
            coverage=coverage,
            median_celsius=median_celsius if status == "sufficient" else None,
            selected_readings_count=valid_slots if status == "sufficient" else 0,
        )

    def _create_candidate_window(
        self,
        window_id: str,
        episode_id: str,
        median_celsius: float = 62.0,
        health_status: str = "healthy",
        review_status: str = "reviewed",
        status: str = "sufficient",
        operating_regime: Optional[str] = None,
        machine_id: Optional[str] = None,
        channel: Optional[str] = None,
        profile_version: Optional[str] = None,
        summary_machine_id: Optional[str] = None,
        summary_channel: Optional[str] = None,
    ) -> CandidateWindowRecord:
        eff_machine = machine_id or self.machine_id
        eff_channel = channel or self.channel
        summary = self._create_summary(
            median_celsius=median_celsius,
            status=status,
            machine_id=summary_machine_id or eff_machine,
            channel=summary_channel or eff_channel,
        )
        return CandidateWindowRecord(
            window_id=window_id,
            episode_id=episode_id,
            machine_id=eff_machine,
            operating_regime=operating_regime or self.operating_regime,
            channel=eff_channel,
            profile_version=profile_version or self.profile_version,
            health_status=health_status,
            review_status=review_status,
            summary=summary,
        )

    def test_known_median_and_mad_calculated_accurately(self) -> None:
        """Fit a baseline candidate from 3 independent healthy episodes with known median and MAD."""
        # 3 independent episodes with median Celsius values: 61.0, 63.0, 65.0
        # Baseline median: median([61.0, 63.0, 65.0]) = 63.0 °C
        # Deviations: |61-63|=2.0, |63-63|=0.0, |65-63|=2.0 -> [0.0, 2.0, 2.0]
        # Baseline MAD: median([0.0, 2.0, 2.0]) = 2.0 °C
        win1 = self._create_candidate_window("win-1", "ep-1", median_celsius=61.0)
        win2 = self._create_candidate_window("win-2", "ep-2", median_celsius=63.0)
        win3 = self._create_candidate_window("win-3", "ep-3", median_celsius=65.0)

        candidate = fit_temperature_baseline_candidate(
            windows=[win1, win2, win3],
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            version="1.0.0",
        )

        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.median, 63.0)
        self.assertEqual(candidate.mad, 2.0)
        self.assertEqual(candidate.status, "candidate")
        self.assertTrue(candidate.is_candidate)
        self.assertEqual(candidate.machine_id, self.machine_id)
        self.assertEqual(candidate.operating_regime, self.operating_regime)
        self.assertEqual(candidate.channel, self.channel)
        self.assertEqual(candidate.profile_version, self.profile_version)
        self.assertEqual(candidate.feature_name, "median_celsius")
        self.assertEqual(candidate.version, "1.0.0")
        self.assertEqual(candidate.window_count, 3)
        self.assertEqual(candidate.episode_count, 3)
        self.assertEqual(candidate.training_window_ids, ("win-1", "win-2", "win-3"))
        self.assertEqual(candidate.training_episode_ids, ("ep-1", "ep-2", "ep-3"))

    def test_rejection_when_too_few_independent_episodes(self) -> None:
        """Reject baseline candidate fitting when fewer than min_episodes independent episodes are provided."""
        # Only 2 independent episodes (ep-1, ep-2) when min_episodes = 3
        win1 = self._create_candidate_window("win-1", "ep-1", median_celsius=62.0)
        win2 = self._create_candidate_window("win-2", "ep-2", median_celsius=63.0)

        with self.assertRaises(ValueError) as ctx:
            fit_temperature_baseline_candidate(
                windows=[win1, win2],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                min_episodes=3,
            )

        self.assertIn("Insufficient independent healthy episodes", str(ctx.exception))
        self.assertIn("found 2 eligible episode(s)", str(ctx.exception))
        self.assertIn("required at least 3", str(ctx.exception))

    def test_multiple_windows_from_same_episode_count_as_one_episode(self) -> None:
        """Multiple windows from one episode count as only one episode toward min_episodes."""
        # 6 windows total, but only 2 independent episodes:
        # ep-1 has 3 windows, ep-2 has 3 windows.
        # Total distinct episodes = 2 < min_episodes (3) -> must be rejected!
        w1 = self._create_candidate_window("win-1", "ep-1", median_celsius=62.0)
        w2 = self._create_candidate_window("win-2", "ep-1", median_celsius=62.2)
        w3 = self._create_candidate_window("win-3", "ep-1", median_celsius=62.1)

        w4 = self._create_candidate_window("win-4", "ep-2", median_celsius=63.0)
        w5 = self._create_candidate_window("win-5", "ep-2", median_celsius=63.1)
        w6 = self._create_candidate_window("win-6", "ep-2", median_celsius=63.2)

        with self.assertRaises(ValueError) as ctx:
            fit_temperature_baseline_candidate(
                windows=[w1, w2, w3, w4, w5, w6],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                min_episodes=3,
            )

        self.assertIn("found 2 eligible episode(s)", str(ctx.exception))
        self.assertIn("required at least 3", str(ctx.exception))

    def test_multiple_windows_per_episode_included_when_min_episodes_met(self) -> None:
        """When min_episodes is met, all eligible windows across those episodes are included in median/MAD."""
        # 3 distinct episodes: ep-1 (2 windows: 60.0, 61.0), ep-2 (1 window: 62.0), ep-3 (2 windows: 63.0, 64.0)
        # Distinct episodes: 3 >= 3.
        # Values: [60.0, 61.0, 62.0, 63.0, 64.0].
        # Baseline median: 62.0 °C.
        # Deviations: [2.0, 1.0, 0.0, 1.0, 2.0] -> sorted: [0, 1, 1, 2, 2].
        # Baseline MAD: 1.0 °C.
        w1 = self._create_candidate_window("win-1", "ep-1", median_celsius=60.0)
        w2 = self._create_candidate_window("win-2", "ep-1", median_celsius=61.0)
        w3 = self._create_candidate_window("win-3", "ep-2", median_celsius=62.0)
        w4 = self._create_candidate_window("win-4", "ep-3", median_celsius=63.0)
        w5 = self._create_candidate_window("win-5", "ep-3", median_celsius=64.0)

        candidate = fit_temperature_baseline_candidate(
            windows=[w1, w2, w3, w4, w5],
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            min_episodes=3,
        )

        self.assertEqual(candidate.median, 62.0)
        self.assertEqual(candidate.mad, 1.0)
        self.assertEqual(candidate.window_count, 5)
        self.assertEqual(candidate.episode_count, 3)
        self.assertEqual(candidate.training_episode_ids, ("ep-1", "ep-2", "ep-3"))

    def test_exclusion_of_ineligible_windows(self) -> None:
        """Strictly exclude fault, unreviewed, insufficient-data, and incompatible windows from baseline fitting."""
        # Eligible windows:
        # win-ok-1 (ep-1, 60.0), win-ok-2 (ep-2, 62.0), win-ok-3 (ep-3, 64.0)
        win_ok1 = self._create_candidate_window("win-ok-1", "ep-1", median_celsius=60.0)
        win_ok2 = self._create_candidate_window("win-ok-2", "ep-2", median_celsius=62.0)
        win_ok3 = self._create_candidate_window("win-ok-3", "ep-3", median_celsius=64.0)

        # Ineligible windows:
        # 1. Fault window (e.g. FLT-001 overheating)
        win_fault = self._create_candidate_window("win-fault", "ep-4", median_celsius=85.0, health_status="FLT-001")
        # 2. Unreviewed window (review_status='unreviewed')
        win_unrev = self._create_candidate_window("win-unrev", "ep-5", median_celsius=61.0, review_status="unreviewed")
        # 3. Insufficient data window (status='insufficient_data')
        win_insuf = self._create_candidate_window("win-insuf", "ep-6", status="insufficient_data")
        # 4. Incompatible operating regime (regime='high_load' instead of 'nominal')
        win_regime = self._create_candidate_window("win-regime", "ep-7", median_celsius=75.0, operating_regime="high_load")
        # 5. Incompatible machine (machine_id='foreign-motor')
        win_mach = self._create_candidate_window("win-mach", "ep-8", median_celsius=61.0, machine_id="foreign-motor")
        # 6. Incompatible profile version (profile_version='2.0.0')
        win_prof = self._create_candidate_window("win-prof", "ep-9", median_celsius=61.0, profile_version="2.0.0")
        # 7. Incompatible channel (channel='rpm')
        win_chan = self._create_candidate_window("win-chan", "ep-10", median_celsius=61.0, channel="rpm")
        # 8. Non-finite median windows (NaN and Inf)
        win_nan = self._create_candidate_window("win-nan", "ep-11", median_celsius=float("nan"))
        win_inf = self._create_candidate_window("win-inf", "ep-12", median_celsius=float("inf"))

        all_windows = [
            win_ok1, win_fault, win_ok2, win_unrev, win_insuf,
            win_regime, win_ok3, win_mach, win_prof, win_chan,
            win_nan, win_inf,
        ]

        candidate = fit_temperature_baseline_candidate(
            windows=all_windows,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
        )

        self.assertIsNotNone(candidate)
        # Verify only the 3 eligible windows were used
        self.assertEqual(candidate.window_count, 3)
        self.assertEqual(candidate.episode_count, 3)
        self.assertEqual(candidate.training_window_ids, ("win-ok-1", "win-ok-2", "win-ok-3"))
        self.assertEqual(candidate.training_episode_ids, ("ep-1", "ep-2", "ep-3"))

        # Verify statistics: median of [60.0, 62.0, 64.0] is 62.0, MAD is 2.0
        self.assertEqual(candidate.median, 62.0)
        self.assertEqual(candidate.mad, 2.0)

        # Confirm none of the ineligible windows affected training_window_ids
        for bad_id in ["win-fault", "win-unrev", "win-insuf", "win-regime", "win-mach", "win-prof", "win-chan", "win-nan", "win-inf"]:
            self.assertNotIn(bad_id, candidate.training_window_ids)

    def test_wiring_access_checks_for_baseline_candidate_fitting(self) -> None:
        """DigitalTwinApp.fit_temperature_baseline_candidate enforces caller session and tenant permissions."""
        app = DigitalTwinApp()
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        # Foreign organization
        app.register_organization("org_foreign", "Foreign Corp")
        foreign_user = app.register_user("foreign-01", "user@foreign.com", "Foreign User")
        app.set_user_credentials("foreign-01", "foreign-pass")
        app.add_user_to_organization("foreign-01", "org_foreign", role="organization_admin")
        foreign_session = app.sign_in("foreign-01", "foreign-pass", ttl_seconds=3600)

        machine_id = "machine-auth-01"
        app.register_machine(machine_id, org_id, "Auth Motor", session_token=session.session_token)

        win1 = self._create_candidate_window("win-1", "ep-1", median_celsius=61.0, machine_id=machine_id)
        win2 = self._create_candidate_window("win-2", "ep-2", median_celsius=63.0, machine_id=machine_id)
        win3 = self._create_candidate_window("win-3", "ep-3", median_celsius=65.0, machine_id=machine_id)
        windows = [win1, win2, win3]

        # 1. Omitted session token is denied
        self.assertIsNone(
            app.fit_temperature_baseline_candidate(
                windows=windows,
                machine_id=machine_id,
                operating_regime=self.operating_regime,
                session_token=None,
            )
        )

        # 2. Foreign tenant session token is denied
        self.assertIsNone(
            app.fit_temperature_baseline_candidate(
                windows=windows,
                machine_id=machine_id,
                operating_regime=self.operating_regime,
                session_token=foreign_session.session_token,
            )
        )

        # 3. Invalid session token is denied
        self.assertIsNone(
            app.fit_temperature_baseline_candidate(
                windows=windows,
                machine_id=machine_id,
                operating_regime=self.operating_regime,
                session_token="invalid-token-xyz",
            )
        )

        # 4. Authorized admin session succeeds
        candidate = app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=machine_id,
            operating_regime=self.operating_regime,
            session_token=session.session_token,
        )
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.median, 63.0)
        self.assertEqual(candidate.mad, 2.0)
        self.assertEqual(candidate.status, "candidate")
        self.assertTrue(candidate.is_candidate)

    def test_mismatched_summary_rejected_with_value_error(self) -> None:
        """Verify that each eligible temperature summary matches the machine and channel claimed by its training record.

        A candidate window claiming machine A whose summary claims machine B raises ValueError.
        A candidate window claiming channel 'temperature' whose summary claims channel 'rpm' raises ValueError.
        """
        win1 = self._create_candidate_window("win-1", "ep-1", median_celsius=61.0)
        win2 = self._create_candidate_window("win-2", "ep-2", median_celsius=63.0)

        # 1. Mismatched summary machine: record is machine-motor-01, summary is foreign-motor
        mismatched_machine_win = self._create_candidate_window(
            window_id="win-mismatch-mach",
            episode_id="ep-3",
            median_celsius=65.0,
            summary_machine_id="foreign-motor",
        )

        with self.assertRaises(ValueError) as ctx_mach:
            fit_temperature_baseline_candidate(
                windows=[win1, win2, mismatched_machine_win],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                min_episodes=3,
            )

        self.assertIn("Mismatched summary machine", str(ctx_mach.exception))
        self.assertIn("win-mismatch-mach", str(ctx_mach.exception))

        # 2. Mismatched summary channel: record is temperature, summary is rpm
        mismatched_chan_win = self._create_candidate_window(
            window_id="win-mismatch-chan",
            episode_id="ep-3",
            median_celsius=65.0,
            summary_channel="rpm",
        )

        with self.assertRaises(ValueError) as ctx_chan:
            fit_temperature_baseline_candidate(
                windows=[win1, win2, mismatched_chan_win],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                min_episodes=3,
            )

        self.assertIn("Mismatched summary channel", str(ctx_chan.exception))
        self.assertIn("win-mismatch-chan", str(ctx_chan.exception))

    def test_duplicate_eligible_window_id_rejected(self) -> None:
        """Reject duplicate eligible window IDs before fitting so one window cannot influence the statistics twice."""
        win1 = self._create_candidate_window("win-1", "ep-1", median_celsius=61.0)
        win2 = self._create_candidate_window("win-2", "ep-2", median_celsius=63.0)
        # Duplicate of win-1 with same window_id="win-1"
        win1_dup = self._create_candidate_window("win-1", "ep-3", median_celsius=65.0)

        with self.assertRaises(ValueError) as ctx:
            fit_temperature_baseline_candidate(
                windows=[win1, win2, win1_dup],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                min_episodes=3,
            )

        self.assertIn("Duplicate eligible window ID 'win-1' detected", str(ctx.exception))

    def test_duplicate_ineligible_window_id_not_rejected(self) -> None:
        """Duplicate window IDs among excluded/ineligible windows do not trigger rejection since they never enter eligible windows."""
        win1 = self._create_candidate_window("win-1", "ep-1", median_celsius=61.0)
        win2 = self._create_candidate_window("win-2", "ep-2", median_celsius=63.0)
        win3 = self._create_candidate_window("win-3", "ep-3", median_celsius=65.0)

        # Two excluded fault windows sharing the same window_id="win-flt-dup"
        fault_win_a = self._create_candidate_window("win-flt-dup", "ep-4", health_status="FLT-001")
        fault_win_b = self._create_candidate_window("win-flt-dup", "ep-5", health_status="FLT-001")

        candidate = fit_temperature_baseline_candidate(
            windows=[win1, win2, win3, fault_win_a, fault_win_b],
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            min_episodes=3,
        )

        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.window_count, 3)
        self.assertEqual(candidate.training_window_ids, ("win-1", "win-2", "win-3"))


if __name__ == "__main__":
    unittest.main()
