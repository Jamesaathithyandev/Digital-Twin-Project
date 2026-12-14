"""Integration test for Paired Healthy and Overheating Replay Pipeline.

CDT Stage 05 · Checkpoint 05G (Document 010 §§3–4.4 & Document 032 Stage 05):
- Runs paired healthy and FLT-001 overheating replays in separate run scopes.
- Feeds stored readings through the full Stage 05 pipeline:
    1. Evidence-window capture (build_evidence_window)
    2. Coverage and median extraction (extract_temperature_window_features)
    3. Robust statistical scoring (score_temperature_window)
    4. Threshold policy classification (classify_temperature_score)
    5. Consecutive-window incident tracking (TemperatureIncidentTracker)
- Uses an explicit baseline fixture and a documented synthetic test threshold.
- Uses documented pilot settings: 10-second windows, 2-second stride, 2-second arrival allowance.
- Advances the test clock as readings arrive so each window respects its receipt cutoff.
- Verifies:
    * Healthy replay stays closed (zero incidents opened).
    * Overheating opens an incident after two qualifying windows.
    * Live twin state stays completely unchanged.
    * Reports first qualifying and confirmation windows.
- Stops before threshold tuning, baseline activation, or connecting diagnostic jobs.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from typing import List, Tuple

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import BaselineCandidate
from digital_twin.features.anomaly_detection.incidents import TemperatureIncidentTracker
from digital_twin.features.anomaly_detection.policies import TemperatureThresholdPolicy
from digital_twin.features.anomaly_detection.scoring import TemperatureScoreResult
from digital_twin.features.simulation.generator import generate_healthy_stream
from digital_twin.features.simulation.overheating import generate_overheating_stream
from digital_twin.features.simulation.replay import ControlledReplayFixture
from digital_twin.features.twins.service import parse_iso_timestamp

# Synthetic test threshold for unit and integration verification (Document 010 §4.2 & §4.4):
# This value is a synthetic scenario setting used to exercise threshold boundaries,
# not a tuned production threshold.
SYNTHETIC_TEST_THRESHOLD: float = 3.0


class TestPairedReplayPipeline(unittest.TestCase):
    """Integration test suite for the complete Stage 05 anomaly detection pipeline (Checkpoint 05G)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.fixture = ControlledReplayFixture(self.app)

        self.org_id = "org-thermal-pilot"
        self.user_id = "user-admin-pilot"
        self.machine_id = "machine-motor-01"
        self.source_id = "sensor-sim-01"
        self.cred = "cred-secret-pilot"
        self.channel = "temperature"
        self.operating_regime = "nominal"
        self.profile_version = "1.0.0"

        # Register organization and admin user
        self.app.register_organization(self.org_id, "Thermal Pilot Corp")
        self.app.register_user(self.user_id, "admin@pilot.example", "Pilot Admin")
        self.app.set_user_credentials(self.user_id, "admin-pass-pilot")
        self.app.add_user_to_organization(self.user_id, self.org_id, role="organization_admin")
        self.session = self.app.sign_in(self.user_id, "admin-pass-pilot")

        # Register machine with caller session
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Pilot Induction Motor",
            session_token=self.session.session_token,
        )

        # Bind sensor source
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.session.session_token,
            credential=self.cred,
        )

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Explicit baseline candidate fixture fitted on nominal healthy operation
        # Motor housing runs ~62.0 °C to 63.2 °C in nominal operation
        self.baseline = BaselineCandidate(
            baseline_id="baseline-motor-01-temp-v1",
            version="1.0.0",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            feature_name="median_celsius",
            median=62.5,
            mad=1.0,
            training_window_ids=("w1", "w2", "w3"),
            training_episode_ids=("e1", "e2", "e3"),
            window_count=3,
            episode_count=3,
            created_at="2026-11-24T15:00:00Z",
            status="candidate",
        )

        # Versioned policy configured with synthetic test threshold (labeled as synthetic test setting)
        self.policy = TemperatureThresholdPolicy(
            threshold=SYNTHETIC_TEST_THRESHOLD,
            policy_id="POL-TEMP-SCORE-TEST-001",
            version="1.0.0",
        )

    def test_paired_healthy_and_overheating_replay_pipeline(self) -> None:
        """Runs paired healthy and FLT-001 replays through the full Stage 05 anomaly detection pipeline.

        Verifies:
        1. Live twin state stays unchanged before, during, and after replays.
        2. Healthy replay stays closed (zero incidents opened).
        3. FLT-001 overheating opens an incident after two qualifying windows.
        4. Accurately reports first qualifying and confirmation windows.
        """
        # 1. Establish initial live twin state
        # Ingest a baseline live reading to observe that replay scopes remain strictly isolated
        live_reading_time = "2026-11-24T16:00:00Z"
        self.current_time = self.t0
        self.app.ingest_reading(
            event_id="evt-live-init-temp",
            source_id=self.source_id,
            channel=self.channel,
            value=61.5,
            unit="°C",
            observed_at=live_reading_time,
            machine_id=self.machine_id,
            run_scope="live",
            credential=self.cred,
        )

        initial_live_state = self.app.get_twin_state(
            self.machine_id,
            session_token=self.session.session_token,
            run_scope="live",
        )
        self.assertIsNotNone(initial_live_state)
        self.assertAlmostEqual(initial_live_state.channels["temperature"].value, 61.5)
        self.assertEqual(initial_live_state.channels["temperature"].observed_at, live_reading_time)

        # 2. Simulation parameters (Document 010 §2 & §3)
        start_time_iso = "2026-11-24T16:00:00Z"
        duration_seconds = 30.0
        interval_seconds = 1.0
        seed = 42
        onset_seconds = 10.0
        temperature_rise = 25.0

        # Pilot windowing settings (Document 010 §3):
        # 10-second windows, 2-second stride, 2-second arrival allowance
        window_duration_seconds = 10.0
        stride_seconds = 2.0
        arrival_allowance_seconds = 2.0

        # 3. Generate paired healthy and FLT-001 overheating streams
        healthy_stream = generate_healthy_stream(
            start_time=start_time_iso,
            duration_seconds=duration_seconds,
            reporting_interval_seconds=interval_seconds,
            seed=seed,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        overheating_stream = generate_overheating_stream(
            start_time=start_time_iso,
            duration_seconds=duration_seconds,
            reporting_interval_seconds=interval_seconds,
            seed=seed,
            onset_seconds=onset_seconds,
            temperature_rise=temperature_rise,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        # 4. Ingest healthy stream into 'replay-healthy'
        # Advance test clock as readings arrive so each reading receives a realistic receipt timestamp
        for r in healthy_stream:
            obs_dt = parse_iso_timestamp(r.observed_at)
            self.current_time = obs_dt + timedelta(milliseconds=50)  # 50 ms arrival latency
            self.fixture.replay_reading(r, run_scope="replay-healthy", credential=self.cred)

        # 5. Ingest FLT-001 overheating stream into 'replay-flt001'
        # Advance test clock as readings arrive so each reading receives a realistic receipt timestamp
        for r in overheating_stream:
            obs_dt = parse_iso_timestamp(r.observed_at)
            self.current_time = obs_dt + timedelta(milliseconds=50)  # 50 ms arrival latency
            self.fixture.replay_reading(r, run_scope="replay-flt001", credential=self.cred)

        # 6. Verify live twin state remains unchanged after replay ingestion
        post_ingest_live_state = self.app.get_twin_state(
            self.machine_id,
            session_token=self.session.session_token,
            run_scope="live",
        )
        self.assertIsNotNone(post_ingest_live_state)
        self.assertAlmostEqual(post_ingest_live_state.channels["temperature"].value, 61.5)
        self.assertEqual(post_ingest_live_state.channels["temperature"].observed_at, live_reading_time)

        # 7. Generate ordered list of window bounds covering the 30-second duration
        # [0..10], [2..12], [4..14], [6..16], [8..18], [10..20], [12..22], [14..24], [16..26], [18..28], [20..30]
        window_configs: List[Tuple[str, str, str]] = []
        max_start = int(duration_seconds - window_duration_seconds)
        for offset_sec in range(0, max_start + 1, int(stride_seconds)):
            w_start_dt = self.t0 + timedelta(seconds=offset_sec)
            w_end_dt = w_start_dt + timedelta(seconds=window_duration_seconds)
            w_cutoff_dt = w_end_dt + timedelta(seconds=arrival_allowance_seconds)

            window_configs.append(
                (
                    w_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    w_end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    w_cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                )
            )

        self.assertEqual(len(window_configs), 11)

        # 8. Evaluate Healthy Replay Stream through Stage 05 Pipeline
        healthy_tracker = TemperatureIncidentTracker(
            policy=self.policy,
            expected_stride_seconds=stride_seconds,
        )

        healthy_scores: List[float] = []
        for w_start, w_end, w_cutoff in window_configs:
            # Advance test clock to cutoff time before finalizing window
            self.current_time = parse_iso_timestamp(w_cutoff)

            # Step A: Build evidence window
            window = self.app.build_evidence_window(
                machine_id=self.machine_id,
                start_time=w_start,
                end_time=w_end,
                cutoff_time=w_cutoff,
                session_token=self.session.session_token,
                run_scope="replay-healthy",
                channel="temperature",
            )
            self.assertIsNotNone(window)
            self.assertEqual(len(window.references), 10)  # 10 expected 1s slots

            # Step B: Coverage and median extraction
            summary = self.app.extract_temperature_features(
                window=window,
                min_coverage=0.8,
                session_token=self.session.session_token,
            )
            self.assertIsNotNone(summary)
            self.assertTrue(summary.is_sufficient)
            self.assertEqual(summary.valid_slot_count, 10)
            self.assertAlmostEqual(summary.coverage, 1.0)
            self.assertIsNotNone(summary.median_celsius)

            # Step C: Robust statistical scoring against baseline candidate
            score_res = self.app.score_temperature_window(
                summary=summary,
                baseline=self.baseline,
                operating_regime=self.operating_regime,
                profile_version=self.profile_version,
                scale_floor=0.5,
                session_token=self.session.session_token,
            )
            self.assertIsNotNone(score_res)
            self.assertEqual(score_res.status, "scored")
            self.assertIsNotNone(score_res.score)
            healthy_scores.append(score_res.score)

            # Step D: Policy threshold classification
            classification = self.app.classify_temperature_score(
                score_result=score_res,
                policy=self.policy,
                session_token=self.session.session_token,
            )
            self.assertIsNotNone(classification)
            # In healthy operation, score must remain at or below the synthetic threshold (3.0)
            self.assertEqual(classification.decision, "at_or_below_threshold")

            # Step E: Incident tracking
            healthy_tracker.process_window(classification)

        # Verification 1: Healthy replay stays closed throughout
        self.assertFalse(healthy_tracker.has_active_incident)
        self.assertIsNone(healthy_tracker.active_incident)
        self.assertEqual(len(healthy_tracker.incident_history), 0)
        # All healthy scores remained well below threshold 3.0 (typically ~0.0 - 0.7)
        self.assertTrue(all(s <= SYNTHETIC_TEST_THRESHOLD for s in healthy_scores))

        # 9. Evaluate FLT-001 Overheating Replay Stream through Stage 05 Pipeline
        overheat_tracker = TemperatureIncidentTracker(
            policy=self.policy,
            expected_stride_seconds=stride_seconds,
        )

        overheat_scores: List[float] = []
        for w_start, w_end, w_cutoff in window_configs:
            # Advance test clock to cutoff time before finalizing window
            self.current_time = parse_iso_timestamp(w_cutoff)

            # Step A: Build evidence window
            window = self.app.build_evidence_window(
                machine_id=self.machine_id,
                start_time=w_start,
                end_time=w_end,
                cutoff_time=w_cutoff,
                session_token=self.session.session_token,
                run_scope="replay-flt001",
                channel="temperature",
            )
            self.assertIsNotNone(window)
            self.assertEqual(len(window.references), 10)

            # Step B: Coverage and median extraction
            summary = self.app.extract_temperature_features(
                window=window,
                min_coverage=0.8,
                session_token=self.session.session_token,
            )
            self.assertIsNotNone(summary)
            self.assertTrue(summary.is_sufficient)
            self.assertEqual(summary.valid_slot_count, 10)
            self.assertAlmostEqual(summary.coverage, 1.0)
            self.assertIsNotNone(summary.median_celsius)

            # Step C: Robust statistical scoring against baseline candidate
            score_res = self.app.score_temperature_window(
                summary=summary,
                baseline=self.baseline,
                operating_regime=self.operating_regime,
                profile_version=self.profile_version,
                scale_floor=0.5,
                session_token=self.session.session_token,
            )
            self.assertIsNotNone(score_res)
            self.assertEqual(score_res.status, "scored")
            self.assertIsNotNone(score_res.score)
            overheat_scores.append(score_res.score)

            # Step D: Policy threshold classification
            classification = self.app.classify_temperature_score(
                score_result=score_res,
                policy=self.policy,
                session_token=self.session.session_token,
            )
            self.assertIsNotNone(classification)

            # Step E: Incident tracking
            overheat_tracker.process_window(classification)

        # Verification 2: Overheating opens an incident after two qualifying windows
        self.assertTrue(overheat_tracker.has_active_incident)
        self.assertIsNotNone(overheat_tracker.active_incident)
        self.assertEqual(len(overheat_tracker.incident_history), 1)

        active_incident = overheat_tracker.active_incident
        self.assertEqual(active_incident.status, "open")
        self.assertTrue(active_incident.is_open)
        self.assertFalse(active_incident.is_cleared)
        self.assertIsNone(active_incident.closing_window)

        # Report and assert first qualifying and confirmation windows
        first_win = active_incident.first_qualifying_window
        conf_win = active_incident.confirmation_window

        self.assertIsNotNone(first_win)
        self.assertIsNotNone(conf_win)

        # Verify first qualifying window:
        # Window bounds: 16:00:08Z to 16:00:18Z (onset occurred at 10.0s; median reaches 65.70 °C, score = 3.20 > 3.0)
        self.assertEqual(first_win.window_bounds, ("2026-11-24T16:00:08Z", "2026-11-24T16:00:18Z"))
        self.assertGreater(first_win.score, SYNTHETIC_TEST_THRESHOLD)
        self.assertAlmostEqual(first_win.score, 3.20, places=2)

        # Verify confirmation window:
        # Window bounds: 16:00:10Z to 16:00:20Z (second consecutive window > threshold 3.0; median reaches 68.30 °C, score = 5.80 > 3.0)
        self.assertEqual(conf_win.window_bounds, ("2026-11-24T16:00:10Z", "2026-11-24T16:00:20Z"))
        self.assertGreater(conf_win.score, SYNTHETIC_TEST_THRESHOLD)
        self.assertAlmostEqual(conf_win.score, 5.80, places=2)

        # Verification 3: Live twin state stays completely unchanged after full pipeline execution
        final_live_state = self.app.get_twin_state(
            self.machine_id,
            session_token=self.session.session_token,
            run_scope="live",
        )
        self.assertIsNotNone(final_live_state)
        self.assertAlmostEqual(final_live_state.channels["temperature"].value, 61.5)
        self.assertEqual(final_live_state.channels["temperature"].observed_at, live_reading_time)
        self.assertEqual(final_live_state.run_scope, "live")


if __name__ == "__main__":
    unittest.main()

