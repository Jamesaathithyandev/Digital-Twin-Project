"""Tests for On-Demand Live Temperature Window Scoring.

CDT Stage 05 · Checkpoint 05K (Document 008 §§2, 5, 6 & Document 010 §§4.2, 5 & Document 032 Stage 05):
- Internal, on-demand application operation that scores a live temperature window.
- Resolves caller session and verifies inspection permission for the machine before reading
  baseline or telemetry data.
- Builds the evidence window from stored 'live' observations using existing time bounds and receipt cutoff.
- Resolves the approved active baseline from storage for the same machine, temperature channel,
  operating regime, and compatible profile version.
- Reuses existing feature extractor and scorer, including the baseline's recorded scale floor.
- Returns baseline ID and version used when scoring succeeds.
- Returns an explicit unscored result when there is no compatible active baseline or too little valid data.
- Keeps baseline objects and precomputed summaries out of the operation's inputs.
- Verifies:
    * Authorized live scoring with active baseline and sufficient data.
    * A replacement baseline becoming the version used on the next call.
    * An unreviewed candidate being unavailable for scoring.
    * Insufficient coverage returning an explicit unscored result.
    * Replay isolation: replay scope readings are completely excluded from the live window.
    * Cross-tenant denial before baseline or telemetry access.
"""

from __future__ import annotations

import dataclasses
import unittest
from datetime import datetime, timezone
from typing import List, Sequence

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import (
    CandidateWindowRecord,
)
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.telemetry.service import (
    DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
    Observation,
)


class TestLiveTemperatureScoring(unittest.TestCase):
    """Unit and integration test suite for on-demand live temperature scoring (Checkpoint 05K)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()

        # Controllable clock initialized first
        self.current_time = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
        self.app.set_clock(lambda: self.current_time)

        # Organization A (owner) & Admin / Reviewer
        self.org_a = "org-alpha-corp"
        self.admin_a = "user-admin-alpha"
        self.app.register_organization(self.org_a, "Alpha Corp")
        self.app.register_user(self.admin_a, "admin@alpha.example", "Alpha Admin")
        self.app.set_user_credentials(self.admin_a, "pass-alpha")
        self.app.add_user_to_organization(self.admin_a, self.org_a, role="organization_admin")
        self.session_a = self.app.sign_in(self.admin_a, "pass-alpha")
        self.token_a = self.session_a.session_token

        # Organization B (foreign) & Admin
        self.org_b = "org-beta-corp"
        self.admin_b = "user-admin-beta"
        self.app.register_organization(self.org_b, "Beta Corp")
        self.app.register_user(self.admin_b, "admin@beta.example", "Beta Admin")
        self.app.set_user_credentials(self.admin_b, "pass-beta")
        self.app.add_user_to_organization(self.admin_b, self.org_b, role="organization_admin")
        self.session_b = self.app.sign_in(self.admin_b, "pass-beta")
        self.token_b = self.session_b.session_token

        # Machine registered under Organization A
        self.machine_id = "machine-motor-05k"
        self.app.register_machine(
            self.machine_id,
            self.org_a,
            "Monitored Induction Motor 05K",
            session_token=self.token_a,
        )

        # Source binding and credential
        self.source_id = "source-temp-sensor-01"
        self.cred_token = "cred-secret-temp-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            permitted_channels=["temperature", "rpm"],
            credential=self.cred_token,
            session_token=self.token_a,
        )

        # Baseline parameters
        self.baseline_id = "BASE-MOTOR-05K-TEMP"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"

    def _create_reviewed_training_windows(
        self,
        medians: Sequence[float] = (62.30, 62.95, 63.70),
        tag: str = "v1",
    ) -> List[CandidateWindowRecord]:
        """Assemble reviewed healthy training records using trusted project structures."""
        windows: List[CandidateWindowRecord] = []
        for i, med in enumerate(medians, 1):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=self.machine_id,
                run_scope=f"replay-train-{tag}-ep{i}",
                channel=self.channel,
                window_bounds=(f"2026-11-25T09:0{i}:00Z", f"2026-11-25T09:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=med,
                selected_readings_count=10,
            )
            record = CandidateWindowRecord(
                window_id=f"win-{tag}-{i}",
                episode_id=f"ep-{tag}-{i}",
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                channel=self.channel,
                profile_version=self.profile_version,
                health_status="healthy",
                review_status="reviewed",
                summary=summary,
            )
            windows.append(record)
        return windows

    def _fit_review_and_activate_baseline(
        self,
        version: str = "1.0.0",
        medians: Sequence[float] = (62.30, 62.95, 63.70),
        tag: str = "v1",
    ):
        """Fit candidate, review, and activate it for the machine."""
        windows = self._create_reviewed_training_windows(medians=medians, tag=tag)
        self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            baseline_id=self.baseline_id,
            version=version,
            session_token=self.token_a,
            save=True,
        )
        self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version=version,
            decision="approved",
            rationale=f"Approved baseline version {version}",
            session_token=self.token_a,
        )
        return self.app.activate_baseline(
            baseline_id=self.baseline_id,
            version=version,
            session_token=self.token_a,
        )

    def _ingest_live_reading(self, observed_at: str, value: float, event_id: str) -> None:
        """Ingest a live temperature reading with clock advance."""
        self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            machine_id=self.machine_id,
            channel="temperature",
            value=value,
            unit="°C",
            observed_at=observed_at,
            credential=self.cred_token,
        )

    def test_authorized_live_temperature_scoring(self) -> None:
        """Authorized live scoring resolves active baseline, extracts features, and returns score."""
        # Fit, review, and activate baseline v1.0.0 (median=62.95, MAD=0.65, scale_floor=0.5)
        self._fit_review_and_activate_baseline(version="1.0.0", medians=(62.30, 62.95, 63.70), tag="v1")

        # Ingest 10 live temperature readings (1Hz, 10s window: 10:00:00Z to 10:00:10Z)
        # Observed temperatures ~ 64.9 °C -> median = 64.9 °C
        # Expected score: abs(64.9 - 62.95) / max(0.65, 0.5) = 1.95 / 0.65 = 3.0
        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:12Z"

        for s in range(10):
            t_str = f"2026-11-25T10:00:0{s}Z"
            self.current_time = datetime(2026, 11, 25, 10, 0, s, 50000, tzinfo=timezone.utc)
            self._ingest_live_reading(observed_at=t_str, value=64.9, event_id=f"evt-live-{s}")

        # Set clock past receipt cutoff
        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)

        # Call on-demand scoring operation
        result = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.status, "scored")
        self.assertTrue(result.is_scored)
        self.assertFalse(result.is_unscored)
        self.assertEqual(result.machine_id, self.machine_id)
        self.assertEqual(result.channel, "temperature")
        self.assertEqual(result.baseline_id, self.baseline_id)
        self.assertEqual(result.baseline_version, "1.0.0")
        self.assertEqual(result.window_bounds, (start_time, end_time))
        self.assertEqual(result.direction, "above")
        self.assertEqual(result.median_celsius, 64.9)
        self.assertEqual(result.baseline_median, 62.95)
        self.assertAlmostEqual(result.baseline_mad, 0.65, places=4)
        self.assertEqual(result.scale_floor, 0.5)
        self.assertAlmostEqual(result.effective_scale, 0.65, places=4)
        self.assertAlmostEqual(result.score, 3.0, places=4)

    def test_replacement_version_used_on_next_call(self) -> None:
        """When an approved replacement baseline is activated, subsequent scoring calls use the new version."""
        # 1. Activate v1.0.0
        self._fit_review_and_activate_baseline(version="1.0.0", medians=(62.30, 62.95, 63.70), tag="v1")

        # Ingest 10 live readings
        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:12Z"

        for s in range(10):
            t_str = f"2026-11-25T10:00:0{s}Z"
            self.current_time = datetime(2026, 11, 25, 10, 0, s, 50000, tzinfo=timezone.utc)
            self._ingest_live_reading(observed_at=t_str, value=65.0, event_id=f"evt-v1-{s}")

        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)

        # Initial call uses active version v1.0.0
        result_v1 = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(result_v1)
        self.assertEqual(result_v1.baseline_version, "1.0.0")
        self.assertEqual(result_v1.baseline_median, 62.95)

        # 2. Fit, review, and activate replacement version v2.0.0 (median=63.20, MAD=0.70)
        self.current_time = datetime(2026, 11, 25, 10, 30, 0, tzinfo=timezone.utc)
        self._fit_review_and_activate_baseline(version="2.0.0", medians=(62.50, 63.20, 63.90), tag="v2")

        # 3. Next call to score_live_temperature_window automatically resolves and uses v2.0.0
        result_v2 = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(result_v2)
        self.assertEqual(result_v2.status, "scored")
        self.assertEqual(result_v2.baseline_version, "2.0.0")
        self.assertEqual(result_v2.baseline_median, 63.20)
        self.assertAlmostEqual(result_v2.baseline_mad, 0.70, places=4)
        # Score calculation updated against v2.0.0: abs(65.0 - 63.20) / 0.70 = 1.80 / 0.70 = 2.5714
        self.assertAlmostEqual(result_v2.score, 1.80 / 0.70, places=4)

    def test_unreviewed_candidate_unavailable_for_scoring(self) -> None:
        """An unreviewed candidate cannot be used for scoring; returns explicit unscored if no active baseline exists."""
        # 1. Fit candidate into storage via save=True, but leave it UNREVIEWED
        windows = self._create_reviewed_training_windows(medians=(62.30, 62.95, 63.70), tag="v1")
        saved = self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            baseline_id=self.baseline_id,
            version="1.0.0",
            session_token=self.token_a,
            save=True,
        )
        self.assertEqual(saved.review_status, "unreviewed")
        self.assertEqual(saved.status, "candidate")

        # Ingest live readings
        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        for s in range(10):
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z", value=63.0, event_id=f"evt-unrev-{s}"
            )

        # Attempt to score live window: no baseline is active!
        result = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.status, "unscored")
        self.assertTrue(result.is_unscored)
        self.assertFalse(result.is_scored)
        self.assertIsNone(result.score)
        self.assertIsNone(result.baseline_id)
        self.assertIsNone(result.baseline_version)
        self.assertIn("No compatible active baseline found", str(result.reason))

        # 2. Now activate v1.0.0, and store v2.0.0 as unreviewed
        self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="1.0.0",
            decision="approved",
            rationale="Approved v1",
            session_token=self.token_a,
        )
        self.app.activate_baseline(self.baseline_id, "1.0.0", session_token=self.token_a)

        # Store v2.0.0 as unreviewed
        windows_v2 = self._create_reviewed_training_windows(medians=(62.50, 63.20, 63.90), tag="v2")
        saved_v2 = self.app.fit_temperature_baseline_candidate(
            windows=windows_v2,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            baseline_id=self.baseline_id,
            version="2.0.0",
            session_token=self.token_a,
            save=True,
        )
        self.assertEqual(saved_v2.review_status, "unreviewed")

        # Score again: MUST resolve active v1.0.0 and NOT unreviewed v2.0.0
        result_active = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(result_active)
        self.assertEqual(result_active.status, "scored")
        self.assertEqual(result_active.baseline_version, "1.0.0")
        self.assertEqual(result_active.baseline_median, 62.95)

    def test_insufficient_coverage_returns_unscored(self) -> None:
        """Window with insufficient coverage returns an explicit unscored result with active baseline ID/version."""
        self._fit_review_and_activate_baseline(version="1.0.0", medians=(62.30, 62.95, 63.70), tag="v1")

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"

        # Ingest only 2 readings out of 10 expected slots (20% coverage < 80% pilot threshold)
        self._ingest_live_reading(observed_at="2026-11-25T10:00:01Z", value=63.0, event_id="evt-cov-1")
        self._ingest_live_reading(observed_at="2026-11-25T10:00:02Z", value=63.2, event_id="evt-cov-2")

        result = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.status, "unscored")
        self.assertTrue(result.is_unscored)
        self.assertFalse(result.is_scored)
        self.assertIsNone(result.score)
        # Returns the active baseline ID and version
        self.assertEqual(result.baseline_id, self.baseline_id)
        self.assertEqual(result.baseline_version, "1.0.0")
        self.assertIn("Unusable evidence", str(result.reason))

    def test_replay_isolation_excludes_replay_scope_readings(self) -> None:
        """Observations in replay run scopes are strictly excluded from the live evidence window."""
        self._fit_review_and_activate_baseline(version="1.0.0", medians=(62.30, 62.95, 63.70), tag="v1")

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"

        # 1. Ingest 10 observations directly under a replay run scope (high fault temperatures: 95.0 °C)
        for s in range(10):
            self.app.ingest_reading(
                event_id=f"evt-replay-{s}",
                source_id=self.source_id,
                machine_id=self.machine_id,
                channel="temperature",
                value=95.0,
                unit="°C",
                observed_at=f"2026-11-25T10:00:0{s}Z",
                run_scope="replay-isolation-scope",
                credential=self.cred_token,
            )

        # 2. At this moment, ZERO live readings exist.
        # Calling score_live_temperature_window MUST yield unscored due to zero live coverage.
        result_no_live = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(result_no_live)
        self.assertEqual(result_no_live.status, "unscored")
        self.assertTrue(result_no_live.is_unscored)

        # 3. Now ingest nominal live readings (63.0 °C) under live scope
        for s in range(10):
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z", value=63.0, event_id=f"evt-live-iso-{s}"
            )

        result_with_live = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )

        self.assertIsNotNone(result_with_live)
        self.assertEqual(result_with_live.status, "scored")
        # Median is strictly 63.0 °C from live readings, NOT contaminated by the 95.0 °C replay readings
        self.assertEqual(result_with_live.median_celsius, 63.0)
        self.assertAlmostEqual(result_with_live.score, abs(63.0 - 62.95) / 0.65, places=4)

    def test_cross_tenant_denial_before_baseline_or_telemetry_access(self) -> None:
        """Cross-tenant or unauthenticated callers return None before accessing baseline or telemetry data."""
        self._fit_review_and_activate_baseline(version="1.0.0", medians=(62.30, 62.95, 63.70), tag="v1")

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"

        for s in range(10):
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z", value=63.0, event_id=f"evt-auth-{s}"
            )

        # 1. Foreign caller (token_b from Org B) -> returns None
        foreign_result = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_b,
        )
        self.assertIsNone(foreign_result)

        # 2. Omitted session token -> returns None
        no_token_result = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=None,
        )
        self.assertIsNone(no_token_result)

        # 3. Invalid or expired token -> returns None
        invalid_token_result = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token="invalid-token-xyz",
        )
        self.assertIsNone(invalid_token_result)

        # 4. Unknown machine -> returns None
        unknown_machine_result = self.app.score_live_temperature_window(
            machine_id="unknown-machine-999",
            start_time=start_time,
            end_time=end_time,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNone(unknown_machine_result)

    def test_regression_profile_version_mismatch_and_historical_coverage(self) -> None:
        """Regression test: use same profile version for baseline, coverage, and observations.

        - Approved and active 1.0.0 baseline (1.0s interval).
        - Five 1.0.0 readings in a 10-second window (5 readings / 10 expected slots = 50% coverage).
        - Register profile 2.0.0 with a 2-second reporting interval.
        - A request for 1.0.0 must still return unscored (since 50% < 80% pilot minimum).
        - Verify that the historical profile configuration's 1-second interval still yields 50% coverage.
        - Verify that if a requested profile version's configuration is unavailable, unscored is returned.
        """
        # 1. Approved and active 1.0.0 baseline
        self._fit_review_and_activate_baseline(version="1.0.0", medians=(62.30, 62.95, 63.70), tag="v1")

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:12Z"

        # Ingest five 1.0.0 readings in the 10-second window
        for s in range(5):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, 50000, tzinfo=timezone.utc)
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z",
                value=64.0,
                event_id=f"evt-reg-5readings-{s}",
            )

        # 2. Register profile 2.0.0 with a two-second reporting interval
        profile_v2 = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="2.0.0",
            expected_reporting_interval_seconds=2.0,
        )
        self.app.telemetry.register_channel_profile(profile_v2, machine_id=self.machine_id)

        # Confirm that active profile is now 2.0.0 with 2.0s interval
        active_prof = self.app.telemetry.get_channel_profile("temperature", machine_id=self.machine_id)
        self.assertIsNotNone(active_prof)
        self.assertEqual(active_prof.version, "2.0.0")
        self.assertEqual(active_prof.expected_reporting_interval_seconds, 2.0)

        # 3. Request scoring for 1.0.0: MUST still return unscored
        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)
        result_v1 = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            operating_regime=self.operating_regime,
            profile_version="1.0.0",
            session_token=self.token_a,
        )
        self.assertIsNotNone(result_v1)
        self.assertEqual(result_v1.status, "unscored")
        self.assertTrue(result_v1.is_unscored)
        self.assertEqual(result_v1.baseline_id, self.baseline_id)
        self.assertEqual(result_v1.baseline_version, "1.0.0")
        self.assertIn("Unusable evidence", str(result_v1.reason))

        # 4. If historical profile configuration is available, verify that its one-second interval still yields 50% coverage
        hist_profile = self.app.telemetry.get_channel_profile("temperature", machine_id=self.machine_id, version="1.0.0")
        self.assertIsNotNone(hist_profile)
        self.assertEqual(hist_profile.version, "1.0.0")
        self.assertEqual(hist_profile.expected_reporting_interval_seconds, 1.0)

        # Build window and extract features directly using historical profile
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(window)
        summary = self.app.extract_temperature_features(
            window=window,
            profile=hist_profile,
            session_token=self.token_a,
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "insufficient_data")
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 5)
        self.assertEqual(summary.coverage, 0.5)

        # 5. If requested profile version's configuration is unavailable, return an explicit unscored result
        result_unavail = self.app.score_live_temperature_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            operating_regime=self.operating_regime,
            profile_version="3.0.0",
            session_token=self.token_a,
        )
        self.assertIsNotNone(result_unavail)
        self.assertEqual(result_unavail.status, "unscored")
        self.assertTrue(result_unavail.is_unscored)
        self.assertIsNone(result_unavail.baseline_id)
        self.assertIsNone(result_unavail.baseline_version)
        self.assertIn("unavailable", str(result_unavail.reason).lower())

    def test_regression_replacing_used_machine_specific_profile_version_rejected(self) -> None:
        """Regression test (Path 1): replacing a machine-specific profile version used by observations is rejected.

        - Explicitly registers a machine-specific 1.0.0 profile with 1.0s reporting interval.
        - Ingests 5 observations in a 10-second window using that 1.0.0 profile.
        - Re-registering an identical configuration is allowed.
        - Attempting to register a conflicting 1.0.0 profile (e.g. 2.0s interval) is rejected with ValueError.
        - Rejection leaves current and historical lookups intact.
        - Five readings in a 10-second window still give 50% coverage under original 1.0s profile and remain unscored.
        """
        machine_id = "machine-motor-path1"
        self.app.register_machine(machine_id, self.org_a, "Path 1 Motor", session_token=self.token_a)
        self.app.bind_source(
            source_id="source-path1-01",
            machine_id=machine_id,
            permitted_channels=["temperature"],
            credential="cred-path1-01",
            session_token=self.token_a,
        )

        # 1. Register machine-specific 1.0.0 profile with 1.0s interval
        profile_v1 = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="1.0.0",
            expected_reporting_interval_seconds=1.0,
        )
        self.app.telemetry.register_channel_profile(profile_v1, machine_id=machine_id)

        # 2. Fit, review, and activate 1.0.0 baseline
        windows = []
        for i in range(1, 4):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=machine_id,
                run_scope=f"replay-train-p1-ep{i}",
                channel="temperature",
                window_bounds=(f"2026-11-25T09:0{i}:00Z", f"2026-11-25T09:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=62.0 + (i * 0.5),
                selected_readings_count=10,
            )
            windows.append(CandidateWindowRecord(
                window_id=f"win-p1-{i}",
                episode_id=f"ep-p1-{i}",
                machine_id=machine_id,
                operating_regime="nominal",
                channel="temperature",
                profile_version="1.0.0",
                health_status="healthy",
                review_status="reviewed",
                summary=summary,
            ))
        self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=machine_id,
            operating_regime="nominal",
            channel="temperature",
            profile_version="1.0.0",
            min_episodes=3,
            baseline_id="BASE-PATH1-TEMP",
            version="1.0.0",
            session_token=self.token_a,
            save=True,
        )
        self.app.review_baseline_candidate("BASE-PATH1-TEMP", "1.0.0", "approved", "Approved p1", session_token=self.token_a)
        self.app.activate_baseline("BASE-PATH1-TEMP", "1.0.0", session_token=self.token_a)

        # 3. Ingest five 1.0.0 readings in a 10-second window (0..4s)
        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        for s in range(5):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, 50000, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"evt-p1-{s}",
                source_id="source-path1-01",
                machine_id=machine_id,
                channel="temperature",
                value=64.0,
                unit="°C",
                observed_at=f"2026-11-25T10:00:0{s}Z",
                credential="cred-path1-01",
            )

        # 4. Identical re-registration is allowed
        self.app.telemetry.register_channel_profile(profile_v1, machine_id=machine_id)

        # 5. Attempt to register a conflicting 1.0.0 profile (interval=2.0s) -> MUST be rejected with ValueError
        conflicting_v1 = dataclasses.replace(
            profile_v1,
            expected_reporting_interval_seconds=2.0,
        )
        with self.assertRaises(ValueError) as ctx:
            self.app.telemetry.register_channel_profile(conflicting_v1, machine_id=machine_id)
        self.assertIn("Cannot overwrite used profile version '1.0.0'", str(ctx.exception))
        self.assertIn("Require a new version", str(ctx.exception))

        # 6. Verify rejection left current and historical lookups intact
        current = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_id)
        self.assertIsNotNone(current)
        self.assertEqual(current.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(current.version, "1.0.0")

        historical = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_id, version="1.0.0")
        self.assertIsNotNone(historical)
        self.assertEqual(historical.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(historical.version, "1.0.0")

        # 7. Five readings in a 10-second window still give 50% coverage under original 1.0s profile and remain unscored
        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)
        result = self.app.score_live_temperature_window(
            machine_id=machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime="nominal",
            profile_version="1.0.0",
            session_token=self.token_a,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.status, "unscored")
        self.assertTrue(result.is_unscored)
        self.assertIn("Unusable evidence", str(result.reason))

        # Check coverage directly under original profile
        window = self.app.build_evidence_window(
            machine_id=machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=end_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        summary = self.app.extract_temperature_features(
            window=window,
            profile=historical,
            session_token=self.token_a,
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 5)
        self.assertEqual(summary.coverage, 0.5)

    def test_regression_adding_machine_override_of_used_global_version_rejected(self) -> None:
        """Regression test (Path 2): adding a machine-specific override of a used global version is rejected.

        - Machine records observations under global 1.0.0 profile (1.0s reporting interval).
        - Re-registering an identical override is allowed.
        - Attempting to register a conflicting machine override (e.g. 2.0s interval) is rejected with ValueError.
        - Rejection leaves current and historical lookups intact.
        - Five readings in a 10-second window still give 50% coverage under original 1.0s profile and remain unscored.
        """
        machine_id = "machine-motor-path2"
        self.app.register_machine(machine_id, self.org_a, "Path 2 Motor", session_token=self.token_a)
        self.app.bind_source(
            source_id="source-path2-01",
            machine_id=machine_id,
            permitted_channels=["temperature"],
            credential="cred-path2-01",
            session_token=self.token_a,
        )
        # Note: NO machine-specific profile registered; resolves to global 1.0.0 profile

        # 1. Fit, review, and activate 1.0.0 baseline
        windows = []
        for i in range(1, 4):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=machine_id,
                run_scope=f"replay-train-p2-ep{i}",
                channel="temperature",
                window_bounds=(f"2026-11-25T09:0{i}:00Z", f"2026-11-25T09:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=62.0 + (i * 0.5),
                selected_readings_count=10,
            )
            windows.append(CandidateWindowRecord(
                window_id=f"win-p2-{i}",
                episode_id=f"ep-p2-{i}",
                machine_id=machine_id,
                operating_regime="nominal",
                channel="temperature",
                profile_version="1.0.0",
                health_status="healthy",
                review_status="reviewed",
                summary=summary,
            ))
        self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=machine_id,
            operating_regime="nominal",
            channel="temperature",
            profile_version="1.0.0",
            min_episodes=3,
            baseline_id="BASE-PATH2-TEMP",
            version="1.0.0",
            session_token=self.token_a,
            save=True,
        )
        self.app.review_baseline_candidate("BASE-PATH2-TEMP", "1.0.0", "approved", "Approved p2", session_token=self.token_a)
        self.app.activate_baseline("BASE-PATH2-TEMP", "1.0.0", session_token=self.token_a)

        # 2. Ingest five readings in a 10-second window under global profile 1.0.0
        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        for s in range(5):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, 50000, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"evt-p2-{s}",
                source_id="source-path2-01",
                machine_id=machine_id,
                channel="temperature",
                value=64.0,
                unit="°C",
                observed_at=f"2026-11-25T10:00:0{s}Z",
                credential="cred-path2-01",
            )

        # 3. Identical machine-specific override (same as global 1.0.0 profile) is allowed
        identical_override = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="1.0.0",
            expected_reporting_interval_seconds=1.0,
        )
        self.app.telemetry.register_channel_profile(identical_override, machine_id=machine_id)

        # 4. Attempting to register a conflicting machine override (interval=2.0s) MUST be rejected with ValueError
        conflicting_override = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="1.0.0",
            expected_reporting_interval_seconds=2.0,
        )
        with self.assertRaises(ValueError) as ctx:
            self.app.telemetry.register_channel_profile(conflicting_override, machine_id=machine_id)
        self.assertIn("Cannot overwrite used profile version '1.0.0'", str(ctx.exception))
        self.assertIn("Require a new version", str(ctx.exception))

        # 5. Verify rejection left current and historical lookups intact
        current = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_id)
        self.assertIsNotNone(current)
        self.assertEqual(current.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(current.version, "1.0.0")

        historical = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_id, version="1.0.0")
        self.assertIsNotNone(historical)
        self.assertEqual(historical.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(historical.version, "1.0.0")

        # 6. Five readings in a 10-second window still give 50% coverage under original 1.0s profile and remain unscored
        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)
        result = self.app.score_live_temperature_window(
            machine_id=machine_id,
            start_time=start_time,
            end_time=end_time,
            operating_regime="nominal",
            profile_version="1.0.0",
            session_token=self.token_a,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.status, "unscored")
        self.assertTrue(result.is_unscored)
        self.assertIn("Unusable evidence", str(result.reason))

        # Check coverage directly under original profile
        window = self.app.build_evidence_window(
            machine_id=machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=end_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        summary = self.app.extract_temperature_features(
            window=window,
            profile=historical,
            session_token=self.token_a,
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 5)
        self.assertEqual(summary.coverage, 0.5)

    def test_regression_re_registering_unchanged_global_profile_with_machine_override(self) -> None:
        """Regression test: allow identical global profile re-registration when a machine has a machine override.

        - Machine A registers a machine-specific override (version 1.0.0, 2.0s interval).
        - Records a reading under that machine override.
        - Machine B records a reading under the global profile (version 1.0.0, 1.0s interval).
        - Re-registering the unchanged global profile (version 1.0.0, 1.0s interval) succeeds.
        - Verifies that Machine A's historical lookup still returns its override (2.0s interval).
        - Verifies that Machine B's historical lookup returns the global profile (1.0s interval).
        - Verifies that attempting to register a conflicting global profile (e.g. 3.0s interval) is rejected
          with ValueError because Machine B relies on the global version.
        - Verifies rejection leaves current and historical lookups free of state changes.
        """
        machine_a = "machine-motor-rereg-a"
        machine_b = "machine-motor-rereg-b"
        self.app.register_machine(machine_a, self.org_a, "Re-reg Machine A", session_token=self.token_a)
        self.app.register_machine(machine_b, self.org_a, "Re-reg Machine B", session_token=self.token_a)
        self.app.bind_source(
            source_id="source-rereg-a",
            machine_id=machine_a,
            permitted_channels=["temperature"],
            credential="cred-rereg-a",
            session_token=self.token_a,
        )
        self.app.bind_source(
            source_id="source-rereg-b",
            machine_id=machine_b,
            permitted_channels=["temperature"],
            credential="cred-rereg-b",
            session_token=self.token_a,
        )

        # 1. Register machine-specific override for Machine A with 2.0s reporting interval
        override_a = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="1.0.0",
            expected_reporting_interval_seconds=2.0,
        )
        self.app.telemetry.register_channel_profile(override_a, machine_id=machine_a)

        # 2. Record reading under machine override for Machine A
        self.current_time = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-rereg-a-0",
            source_id="source-rereg-a",
            machine_id=machine_a,
            channel="temperature",
            value=63.5,
            unit="°C",
            observed_at="2026-11-25T10:00:00Z",
            credential="cred-rereg-a",
        )

        # 3. Record reading for Machine B under global profile (1.0s interval)
        self.app.ingest_reading(
            event_id="evt-rereg-b-0",
            source_id="source-rereg-b",
            machine_id=machine_b,
            channel="temperature",
            value=62.0,
            unit="°C",
            observed_at="2026-11-25T10:00:00Z",
            credential="cred-rereg-b",
        )

        # 4. Re-register the unchanged global profile (1.0.0 with 1.0s interval) -> MUST succeed
        self.app.telemetry.register_channel_profile(DEFAULT_SIMULATED_TEMPERATURE_PROFILE)

        # 5. Verify Machine A's historical and active lookups still return its machine override
        hist_a = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_a, version="1.0.0")
        self.assertIsNotNone(hist_a)
        self.assertEqual(hist_a.version, "1.0.0")
        self.assertEqual(hist_a.expected_reporting_interval_seconds, 2.0)

        active_a = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_a)
        self.assertIsNotNone(active_a)
        self.assertEqual(active_a.expected_reporting_interval_seconds, 2.0)

        # 6. Verify Machine B's historical and active lookups return the global profile (1.0s interval)
        hist_b = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_b, version="1.0.0")
        self.assertIsNotNone(hist_b)
        self.assertEqual(hist_b.version, "1.0.0")
        self.assertEqual(hist_b.expected_reporting_interval_seconds, 1.0)

        active_b = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_b)
        self.assertIsNotNone(active_b)
        self.assertEqual(active_b.expected_reporting_interval_seconds, 1.0)

        # Global lookup returns global profile
        global_prof = self.app.telemetry.get_channel_profile("temperature", version="1.0.0")
        self.assertIsNotNone(global_prof)
        self.assertEqual(global_prof.expected_reporting_interval_seconds, 1.0)

        # 7. Attempting to register a conflicting global profile (3.0s interval) MUST be rejected with ValueError
        # because Machine B has stored observations relying on global version 1.0.0
        conflicting_global = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="1.0.0",
            expected_reporting_interval_seconds=3.0,
        )
        with self.assertRaises(ValueError) as ctx:
            self.app.telemetry.register_channel_profile(conflicting_global)
        self.assertIn("Cannot overwrite used global profile version '1.0.0'", str(ctx.exception))
        self.assertIn(machine_b, str(ctx.exception))

        # 8. Verify state remains free of changes after rejection
        hist_a_after = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_a, version="1.0.0")
        self.assertEqual(hist_a_after.expected_reporting_interval_seconds, 2.0)
        hist_b_after = self.app.telemetry.get_channel_profile("temperature", machine_id=machine_b, version="1.0.0")
        self.assertEqual(hist_b_after.expected_reporting_interval_seconds, 1.0)
        global_after = self.app.telemetry.get_channel_profile("temperature", version="1.0.0")
        self.assertEqual(global_after.expected_reporting_interval_seconds, 1.0)


if __name__ == "__main__":
    unittest.main()
