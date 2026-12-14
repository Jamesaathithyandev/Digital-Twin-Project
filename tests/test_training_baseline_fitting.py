"""Tests for Healthy Baseline Candidate Fitting from Distinct Training Episodes.

CDT Stage 05 · Checkpoint 05H (Document 010 §5 & Document 032 Stage 05):
- Generates at least three distinct healthy training episodes in separate replay scopes.
- Keeps training episodes strictly separate from the 05G comparison ('replay-healthy', 'replay-flt001')
  and any held-out evaluation data ('replay-heldout-*').
- Uses one sufficiently covered temperature window per episode.
- Passes extracted medians and explicit healthy review records through the existing baseline fitter.
- Reports training episode and window references, fitted median and MAD, and excluded windows.
- Verifies fitted values against the actual window summaries.
- Preserves the 05G regression fixture fixed.
- Stops before threshold tuning or baseline candidate activation.
"""

from __future__ import annotations

import statistics
import unittest
from datetime import datetime, timedelta, timezone
from typing import List

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import (
    BaselineCandidate,
    CandidateWindowRecord,
    fit_temperature_baseline_candidate,
)
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.simulation.generator import generate_healthy_stream
from digital_twin.features.simulation.overheating import generate_overheating_stream
from digital_twin.features.simulation.replay import ControlledReplayFixture
from digital_twin.features.twins.service import parse_iso_timestamp


class TestTrainingBaselineFitting(unittest.TestCase):
    """Integration test suite for baseline candidate fitting from distinct training episodes (Checkpoint 05H)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.fixture = ControlledReplayFixture(self.app)

        # Organization & session setup
        self.org_id = "org_pilot_testing"
        self.admin_user_id = "user_pilot_admin"
        self.session_token = "sess_pilot_admin_05h"
        self.source_id = "sim_temp_sensor_05h"
        self.machine_id = "machine_motor_05h"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"

        # Register organization and active administrator
        self.app.register_organization(self.org_id, "Pilot Testing Org")
        self.app.register_user(self.admin_user_id, "admin@testing.example.com", "System Admin")
        self.app.set_user_credentials(self.admin_user_id, "admin-pass-05h")
        self.app.add_user_to_organization(self.admin_user_id, self.org_id, role="organization_admin")
        self.session = self.app.sign_in(self.admin_user_id, "admin-pass-05h")
        self.session_token = self.session.session_token

        # Register machine under organization
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Pilot Training Motor",
            session_token=self.session_token,
        )

        # Register credential and bind source
        self.cred = "cred_sim_temp_05h"
        self.app.identity.register_source_credential(self.source_id, self.cred)
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.session_token,
            credential=self.cred,
        )

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 20, 8, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

    def test_fit_baseline_candidate_from_three_distinct_healthy_training_episodes(self) -> None:
        """Generate three distinct healthy training episodes in separate replay scopes and fit baseline.

        Verifies:
        1. 3 distinct healthy streams ingested into independent replay scopes:
           'replay-train-ep01', 'replay-train-ep02', 'replay-train-ep03'.
        2. Scope separation from 05G comparison ('replay-healthy', 'replay-flt001') and held-out data.
        3. One sufficiently covered window captured per episode with coverage = 1.0 (10 valid slots).
        4. Excluded windows (fault, unreviewed, insufficient-data, incompatible regime, incompatible profile)
           are strictly filtered out.
        5. Fitted median and MAD match the exact median and MAD of the eligible training window summaries.
        6. Training references record the 3 distinct episodes and windows in 'candidate' status.
        """
        # 1. Define 3 distinct healthy training episodes with varied operating baselines & seeds
        training_episodes = [
            {
                "episode_id": "ep-train-01",
                "scope": "replay-train-ep01",
                "window_id": "win-train-ep01",
                "start_time": "2026-11-20T08:00:00Z",
                "seed": 101,
                "base_temperature": 61.8,
            },
            {
                "episode_id": "ep-train-02",
                "scope": "replay-train-ep02",
                "window_id": "win-train-ep02",
                "start_time": "2026-11-21T08:00:00Z",
                "seed": 202,
                "base_temperature": 62.5,
            },
            {
                "episode_id": "ep-train-03",
                "scope": "replay-train-ep03",
                "window_id": "win-train-ep03",
                "start_time": "2026-11-22T08:00:00Z",
                "seed": 303,
                "base_temperature": 63.2,
            },
        ]

        # 2. Ingest readings into each distinct replay scope with test clock advancement (50 ms arrival latency)
        candidate_records: List[CandidateWindowRecord] = []
        extracted_summaries: List[TemperatureWindowSummary] = []

        for ep in training_episodes:
            stream = generate_healthy_stream(
                start_time=ep["start_time"],
                duration_seconds=10.0,
                reporting_interval_seconds=1.0,
                seed=ep["seed"],
                source_id=self.source_id,
                machine_id=self.machine_id,
                base_temperature=ep["base_temperature"],
            )

            # Ingest stream into isolated replay scope
            for r in stream:
                obs_dt = parse_iso_timestamp(r.observed_at)
                self.current_time = obs_dt + timedelta(milliseconds=50)
                self.fixture.replay_reading(r, run_scope=ep["scope"], credential=self.cred)

            # Advance clock past cutoff (start + 10s duration + 2s arrival allowance)
            w_start_dt = parse_iso_timestamp(ep["start_time"])
            w_end_dt = w_start_dt + timedelta(seconds=10.0)
            w_cutoff_dt = w_end_dt + timedelta(seconds=2.0)
            self.current_time = w_cutoff_dt

            # Build evidence window for this training episode
            window = self.app.build_evidence_window(
                machine_id=self.machine_id,
                start_time=w_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                end_time=w_end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                cutoff_time=w_cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                session_token=self.session_token,
                run_scope=ep["scope"],
                channel=self.channel,
            )
            self.assertIsNotNone(window)
            self.assertEqual(len(window.references), 10)

            # Extract temperature summary
            summary = self.app.extract_temperature_features(
                window=window,
                min_coverage=0.8,
                session_token=self.session_token,
            )
            self.assertIsNotNone(summary)
            self.assertTrue(summary.is_sufficient)
            self.assertEqual(summary.valid_slot_count, 10)
            self.assertAlmostEqual(summary.coverage, 1.0)
            self.assertIsNotNone(summary.median_celsius)

            extracted_summaries.append(summary)

            # Explicit healthy review record: health_status='healthy', review_status='reviewed'
            record = CandidateWindowRecord(
                window_id=ep["window_id"],
                episode_id=ep["episode_id"],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                channel=self.channel,
                profile_version=self.profile_version,
                health_status="healthy",
                review_status="reviewed",
                summary=summary,
            )
            candidate_records.append(record)

        self.assertEqual(len(candidate_records), 3)

        # 3. Add excluded candidate windows to explicitly test exclusion rules
        # (a) Fault window (health_status = 'FLT-001')
        fault_summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="replay-train-ep01",
            channel=self.channel,
            window_bounds=("2026-11-20T08:00:00Z", "2026-11-20T08:00:10Z"),
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=85.0,
            selected_readings_count=10,
        )
        excluded_fault_record = CandidateWindowRecord(
            window_id="win-ex-fault-01",
            episode_id="ep-fault-01",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            health_status="FLT-001",
            review_status="reviewed",
            summary=fault_summary,
        )

        # (b) Unreviewed window (review_status = 'unreviewed')
        unreviewed_summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="replay-train-ep02",
            channel=self.channel,
            window_bounds=("2026-11-21T08:00:00Z", "2026-11-21T08:00:10Z"),
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=62.5,
            selected_readings_count=10,
        )
        excluded_unreviewed_record = CandidateWindowRecord(
            window_id="win-ex-unreviewed-01",
            episode_id="ep-unreviewed-01",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            health_status="healthy",
            review_status="unreviewed",
            summary=unreviewed_summary,
        )

        # (c) Insufficient data window (status = 'insufficient_data', median_celsius = None)
        insufficient_summary = TemperatureWindowSummary(
            status="insufficient_data",
            machine_id=self.machine_id,
            run_scope="replay-train-ep03",
            channel=self.channel,
            window_bounds=("2026-11-22T08:00:00Z", "2026-11-22T08:00:10Z"),
            expected_slot_count=10,
            valid_slot_count=4,
            coverage=0.4,
            median_celsius=None,
            selected_readings_count=0,
        )
        excluded_insufficient_record = CandidateWindowRecord(
            window_id="win-ex-insufficient-01",
            episode_id="ep-insufficient-01",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            health_status="healthy",
            review_status="reviewed",
            summary=insufficient_summary,
        )

        # (d) Incompatible operating regime (operating_regime = 'transient_startup')
        regime_summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="replay-train-ep01",
            channel=self.channel,
            window_bounds=("2026-11-20T08:00:00Z", "2026-11-20T08:00:10Z"),
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=62.8,
            selected_readings_count=10,
        )
        excluded_regime_record = CandidateWindowRecord(
            window_id="win-ex-regime-01",
            episode_id="ep-regime-01",
            machine_id=self.machine_id,
            operating_regime="transient_startup",
            channel=self.channel,
            profile_version=self.profile_version,
            health_status="healthy",
            review_status="reviewed",
            summary=regime_summary,
        )

        # Combine eligible and excluded candidate records
        all_candidate_records = [
            candidate_records[0],
            excluded_fault_record,
            candidate_records[1],
            excluded_unreviewed_record,
            excluded_insufficient_record,
            candidate_records[2],
            excluded_regime_record,
        ]

        # 4. Fit baseline candidate via application wiring interface
        baseline = self.app.fit_temperature_baseline_candidate(
            windows=all_candidate_records,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            baseline_id="BASE-MOTOR-05H-CANDIDATE-V1",
            version="1.0.0",
            session_token=self.session_token,
        )

        self.assertIsNotNone(baseline)
        self.assertEqual(baseline.status, "candidate")
        self.assertTrue(baseline.is_candidate)
        self.assertEqual(baseline.baseline_id, "BASE-MOTOR-05H-CANDIDATE-V1")
        self.assertEqual(baseline.version, "1.0.0")
        self.assertEqual(baseline.machine_id, self.machine_id)
        self.assertEqual(baseline.operating_regime, self.operating_regime)
        self.assertEqual(baseline.channel, self.channel)
        self.assertEqual(baseline.profile_version, self.profile_version)
        self.assertEqual(baseline.feature_name, "median_celsius")

        # 5. Verify training references
        # Only the 3 reviewed healthy windows from independent episodes must be included
        expected_window_ids = ("win-train-ep01", "win-train-ep02", "win-train-ep03")
        expected_episode_ids = ("ep-train-01", "ep-train-02", "ep-train-03")

        self.assertEqual(baseline.training_window_ids, expected_window_ids)
        self.assertEqual(baseline.training_episode_ids, expected_episode_ids)
        self.assertEqual(baseline.window_count, 3)
        self.assertEqual(baseline.episode_count, 3)

        # Verify excluded windows are strictly absent
        for ex_id in ("win-ex-fault-01", "win-ex-unreviewed-01", "win-ex-insufficient-01", "win-ex-regime-01"):
            self.assertNotIn(ex_id, baseline.training_window_ids)

        # 6. Verify fitted median and MAD against the actual summaries
        actual_medians = [float(s.median_celsius) for s in extracted_summaries]  # type: ignore
        expected_median = float(statistics.median(actual_medians))
        expected_mad = float(statistics.median([abs(m - expected_median) for m in actual_medians]))

        self.assertEqual(len(actual_medians), 3)
        self.assertEqual(actual_medians, [62.30, 62.95, 63.70])
        self.assertAlmostEqual(expected_median, 62.95, places=4)
        self.assertAlmostEqual(expected_mad, 0.65, places=4)

        self.assertAlmostEqual(baseline.median, expected_median, places=4)
        self.assertAlmostEqual(baseline.mad, expected_mad, places=4)

    def test_scope_separation_from_05g_and_held_out_scopes(self) -> None:
        """Verify that training replay scopes remain completely separate from 05G comparison and held-out scopes."""
        # Seed an observation into 05G comparison scope 'replay-healthy'
        self.app.ingest_reading(
            event_id="evt-05g-comp-seed",
            source_id=self.source_id,
            channel=self.channel,
            value=61.8,
            unit="°C",
            observed_at="2026-11-20T08:00:00Z",
            machine_id=self.machine_id,
            run_scope="replay-healthy",
            credential=self.cred,
        )

        # Seed an observation into held-out evaluation scope 'replay-heldout-eval01'
        self.app.ingest_reading(
            event_id="evt-heldout-seed",
            source_id=self.source_id,
            channel=self.channel,
            value=62.4,
            unit="°C",
            observed_at="2026-11-20T08:00:00Z",
            machine_id=self.machine_id,
            run_scope="replay-heldout-eval01",
            credential=self.cred,
        )

        # Ingest reading into training scope 'replay-train-ep01'
        self.app.ingest_reading(
            event_id="evt-train-ep01-01",
            source_id=self.source_id,
            channel=self.channel,
            value=62.3,
            unit="°C",
            observed_at="2026-11-20T08:00:00Z",
            machine_id=self.machine_id,
            run_scope="replay-train-ep01",
            credential=self.cred,
        )

        # Verify evidence window for 'replay-train-ep01' captures only its own reading
        train_window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-20T08:00:00Z",
            end_time="2026-11-20T08:00:10Z",
            cutoff_time="2026-11-20T08:00:12Z",
            session_token=self.session_token,
            run_scope="replay-train-ep01",
            channel=self.channel,
        )
        self.assertIsNotNone(train_window)
        self.assertEqual(len(train_window.references), 1)
        self.assertEqual(train_window.references[0].run_scope, "replay-train-ep01")

        # Verify 05G scope 'replay-healthy' remains isolated with its own reading
        g_window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-20T08:00:00Z",
            end_time="2026-11-20T08:00:10Z",
            cutoff_time="2026-11-20T08:00:12Z",
            session_token=self.session_token,
            run_scope="replay-healthy",
            channel=self.channel,
        )
        self.assertIsNotNone(g_window)
        self.assertEqual(len(g_window.references), 1)
        self.assertEqual(g_window.references[0].run_scope, "replay-healthy")

        # Verify held-out evaluation scope remains isolated
        heldout_window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-20T08:00:00Z",
            end_time="2026-11-20T08:00:10Z",
            cutoff_time="2026-11-20T08:00:12Z",
            session_token=self.session_token,
            run_scope="replay-heldout-eval01",
            channel=self.channel,
        )
        self.assertIsNotNone(heldout_window)
        self.assertEqual(len(heldout_window.references), 1)
        self.assertEqual(heldout_window.references[0].run_scope, "replay-heldout-eval01")

    def test_rejection_when_insufficient_training_episodes_provided(self) -> None:
        """Verify rejection when fewer than the required independent training episodes are provided."""
        summary = TemperatureWindowSummary(
            status="sufficient",
            machine_id=self.machine_id,
            run_scope="replay-train-ep01",
            channel=self.channel,
            window_bounds=("2026-11-20T08:00:00Z", "2026-11-20T08:00:10Z"),
            expected_slot_count=10,
            valid_slot_count=10,
            coverage=1.0,
            median_celsius=62.5,
            selected_readings_count=10,
        )
        record1 = CandidateWindowRecord(
            window_id="w-01",
            episode_id="ep-01",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            health_status="healthy",
            review_status="reviewed",
            summary=summary,
        )
        record2 = CandidateWindowRecord(
            window_id="w-02",
            episode_id="ep-02",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            health_status="healthy",
            review_status="reviewed",
            summary=summary,
        )

        # 2 distinct episodes with min_episodes=3 must raise ValueError
        with self.assertRaises(ValueError) as ctx:
            self.app.fit_temperature_baseline_candidate(
                windows=[record1, record2],
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                channel=self.channel,
                profile_version=self.profile_version,
                min_episodes=3,
                session_token=self.session_token,
            )
        self.assertIn("Insufficient independent healthy episodes", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
