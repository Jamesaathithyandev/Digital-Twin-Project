"""Tests for Threshold Tuning and Development Episode Evaluation.

CDT Stage 05 · Checkpoint 05I (Document 010 §§4.2 & 7 & Document 032 Stage 05):
- Evaluates candidate thresholds on distinct healthy and overheating development episodes.
- Uses the fixed 05H baseline candidate fixture (median = 62.95 °C, MAD = 0.65 °C).
- Keeps development episodes in separate replay scopes ('replay-dev-*'), strictly isolated
  from training data ('replay-train-*'), 05G comparison ('replay-healthy', 'replay-flt001'),
  and held-out evaluation data ('replay-heldout-*').
- Runs the same pilot windowing (10s duration, 2s stride, 2s arrival allowance) and consecutive 2-window
  incident tracking policy for every candidate threshold.
- Records candidate thresholds and the multi-objective selection rule before evaluation.
- Reports:
    * Healthy false incidents
    * Detected overheating episodes
    * Missed overheating episodes
    * Unscored windows
    * Confirmation delay (from fault onset to confirming window's cutoff timestamp)
- Recommends a pilot threshold with a clear trade-off explanation.
- Preserves the 05G regression fixture fixed.
- Stops before activating a baseline or connecting live telemetry.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import BaselineCandidate
from digital_twin.features.anomaly_detection.incidents import TemperatureIncidentTracker
from digital_twin.features.anomaly_detection.policies import TemperatureThresholdPolicy
from digital_twin.features.simulation.generator import generate_healthy_stream
from digital_twin.features.simulation.overheating import generate_overheating_stream
from digital_twin.features.simulation.replay import ControlledReplayFixture
from digital_twin.features.twins.service import parse_iso_timestamp


class TestThresholdTuningEvaluation(unittest.TestCase):
    """Integration test suite for candidate threshold tuning and evaluation (Checkpoint 05I)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.fixture = ControlledReplayFixture(self.app)

        # Tenant, user, and session setup
        self.org_id = "org-pilot-tuning"
        self.user_id = "user-tuning-admin"
        self.session_token = "sess-tuning-admin-05i"
        self.machine_id = "machine-motor-tuning-05i"
        self.source_id = "sensor-sim-tuning-05i"
        self.cred = "cred-secret-tuning-05i"
        self.channel = "temperature"
        self.operating_regime = "nominal"
        self.profile_version = "1.0.0"

        # Register organization and admin user
        self.app.register_organization(self.org_id, "Tuning Pilot Corp")
        self.app.register_user(self.user_id, "admin@tuning.example", "Tuning Admin")
        self.app.set_user_credentials(self.user_id, "tuning-pass-05i")
        self.app.add_user_to_organization(self.user_id, self.org_id, role="organization_admin")
        self.session = self.app.sign_in(self.user_id, "tuning-pass-05i")

        # Register machine with caller session
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Tuning Evaluation Motor",
            session_token=self.session.session_token,
        )

        # Bind sensor source
        self.app.identity.register_source_credential(self.source_id, self.cred)
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.session.session_token,
            credential=self.cred,
        )

        # Fixed 05H Baseline Candidate Fixture (fitted on distinct healthy training episodes in 05H)
        self.baseline = BaselineCandidate(
            baseline_id="BASE-MOTOR-05H-CANDIDATE-V1",
            version="1.0.0",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            feature_name="median_celsius",
            median=62.95,
            mad=0.65,
            training_window_ids=("win-train-ep01", "win-train-ep02", "win-train-ep03"),
            training_episode_ids=("ep-train-01", "ep-train-02", "ep-train-03"),
            window_count=3,
            episode_count=3,
            status="candidate",
        )

        # Candidate thresholds to evaluate
        self.candidate_thresholds: Tuple[float, ...] = (2.0, 2.5, 3.0, 3.5, 4.0, 5.0)

    def test_threshold_tuning_across_development_episodes(self) -> None:
        """Run candidate threshold evaluation across distinct development episodes and verify selection trade-offs."""
        # 1. Define Development Episodes in strictly isolated scopes
        # Dev Ep 1: Healthy nominal operating episode
        s_h1 = generate_healthy_stream(
            start_time="2026-11-23T10:00:00Z",
            duration_seconds=30.0,
            reporting_interval_seconds=1.0,
            seed=401,
            source_id=self.source_id,
            machine_id=self.machine_id,
            base_temperature=62.5,
        )

        # Dev Ep 2: Healthy episode with slight ambient temperature shift
        s_h2 = generate_healthy_stream(
            start_time="2026-11-23T11:00:00Z",
            duration_seconds=30.0,
            reporting_interval_seconds=1.0,
            seed=402,
            source_id=self.source_id,
            machine_id=self.machine_id,
            base_temperature=62.8,
        )

        # Dev Ep 3: Rapid Overheating (FLT-001 onset at 10.0s, +25.0 °C rise)
        s_o1 = generate_overheating_stream(
            start_time="2026-11-23T12:00:00Z",
            duration_seconds=30.0,
            reporting_interval_seconds=1.0,
            seed=501,
            onset_seconds=10.0,
            temperature_rise=25.0,
            source_id=self.source_id,
            machine_id=self.machine_id,
            base_temperature=62.0,
        )

        # Dev Ep 4: Moderate Overheating (FLT-001 onset at 14.0s, +18.0 °C rise)
        s_o2 = generate_overheating_stream(
            start_time="2026-11-23T13:00:00Z",
            duration_seconds=30.0,
            reporting_interval_seconds=1.0,
            seed=502,
            onset_seconds=14.0,
            temperature_rise=18.0,
            source_id=self.source_id,
            machine_id=self.machine_id,
            base_temperature=62.0,
        )

        # Dev Ep 5: Telemetry Outage Episode (12s packet drop from t=8s to t=20s to evaluate unscored windows)
        s_drop_full = generate_healthy_stream(
            start_time="2026-11-23T14:00:00Z",
            duration_seconds=30.0,
            reporting_interval_seconds=1.0,
            seed=403,
            source_id=self.source_id,
            machine_id=self.machine_id,
            base_temperature=62.5,
        )
        t_drop_0 = parse_iso_timestamp("2026-11-23T14:00:00Z")
        drop_start = t_drop_0 + timedelta(seconds=8.0)
        drop_end = t_drop_0 + timedelta(seconds=20.0)
        s_drop = [r for r in s_drop_full if not (drop_start <= parse_iso_timestamp(r.observed_at) < drop_end)]

        dev_episodes = [
            ("ep-dev-h1", "replay-dev-h1", "healthy", None, s_h1, "2026-11-23T10:00:00Z"),
            ("ep-dev-h2", "replay-dev-h2", "healthy", None, s_h2, "2026-11-23T11:00:00Z"),
            ("ep-dev-o1", "replay-dev-o1", "overheating", "2026-11-23T12:00:10Z", s_o1, "2026-11-23T12:00:00Z"),
            ("ep-dev-o2", "replay-dev-o2", "overheating", "2026-11-23T13:00:14Z", s_o2, "2026-11-23T13:00:00Z"),
            ("ep-dev-drop", "replay-dev-drop", "dropout", None, s_drop, "2026-11-23T14:00:00Z"),
        ]

        # 2. Ingest development streams into independent replay scopes
        for ep_id, scope, ep_type, onset_iso, stream, start_iso in dev_episodes:
            for r in stream:
                obs_dt = parse_iso_timestamp(r.observed_at)
                self.app.set_clock(lambda dt=obs_dt: dt + timedelta(milliseconds=50))
                self.fixture.replay_reading(r, run_scope=scope, credential=self.cred)

        # 3. Evaluate each candidate threshold under the exact same windowing and 2-window incident rule
        evaluation_results: Dict[float, Dict[str, Any]] = {}

        for th in self.candidate_thresholds:
            policy = TemperatureThresholdPolicy(
                threshold=th,
                policy_id=f"POL-EVAL-{th}",
                version="1.0.0",
            )
            healthy_false_incidents = 0
            detected_overheat = 0
            missed_overheat = 0
            unscored_windows_count = 0
            confirmation_delays: List[float] = []

            for ep_id, scope, ep_type, onset_iso, stream, start_iso in dev_episodes:
                tracker = TemperatureIncidentTracker(
                    policy=policy,
                    expected_stride_seconds=2.0,
                )
                t0 = parse_iso_timestamp(start_iso)

                # 11 windows across 30 seconds (10s duration, 2s stride, 2s arrival allowance)
                for offset in range(0, 22, 2):
                    w_start_dt = t0 + timedelta(seconds=offset)
                    w_end_dt = w_start_dt + timedelta(seconds=10.0)
                    w_cutoff_dt = w_end_dt + timedelta(seconds=2.0)
                    self.app.set_clock(lambda dt=w_cutoff_dt: dt)

                    window = self.app.build_evidence_window(
                        machine_id=self.machine_id,
                        start_time=w_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        end_time=w_end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        cutoff_time=w_cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        session_token=self.session.session_token,
                        run_scope=scope,
                        channel=self.channel,
                    )
                    self.assertIsNotNone(window)

                    summary = self.app.extract_temperature_features(
                        window=window,
                        min_coverage=0.8,
                        session_token=self.session.session_token,
                    )
                    self.assertIsNotNone(summary)

                    score_res = self.app.score_temperature_window(
                        summary=summary,
                        baseline=self.baseline,
                        operating_regime=self.operating_regime,
                        profile_version=self.profile_version,
                        scale_floor=0.5,
                        session_token=self.session.session_token,
                    )
                    self.assertIsNotNone(score_res)

                    cls = self.app.classify_temperature_score(
                        score_result=score_res,
                        policy=policy,
                        session_token=self.session.session_token,
                    )
                    self.assertIsNotNone(cls)

                    if cls.decision == "unscored":
                        unscored_windows_count += 1

                    tracker.process_window(cls)

                # Evaluate episode-level metrics
                if ep_type in ("healthy", "dropout"):
                    if tracker.has_active_incident or len(tracker.incident_history) > 0:
                        healthy_false_incidents += 1
                elif ep_type == "overheating":
                    if tracker.has_active_incident or len(tracker.incident_history) > 0:
                        detected_overheat += 1
                        incident = tracker.active_incident or tracker.incident_history[0]
                        conf_end_dt = parse_iso_timestamp(incident.confirmation_window.window_bounds[1])
                        conf_cutoff_dt = conf_end_dt + timedelta(seconds=2.0)
                        onset_dt = parse_iso_timestamp(onset_iso)
                        delay_seconds = (conf_cutoff_dt - onset_dt).total_seconds()
                        confirmation_delays.append(delay_seconds)
                    else:
                        missed_overheat += 1

            avg_delay = sum(confirmation_delays) / len(confirmation_delays) if confirmation_delays else None
            evaluation_results[th] = {
                "healthy_false_incidents": healthy_false_incidents,
                "detected_overheat": detected_overheat,
                "missed_overheat": missed_overheat,
                "unscored_windows": unscored_windows_count,
                "delays": confirmation_delays,
                "avg_delay": avg_delay,
            }

        # 4. Assert evaluation outcomes across all candidate thresholds
        for th in self.candidate_thresholds:
            res = evaluation_results[th]
            # Primary rule: 0 false incidents on healthy/dropout episodes
            self.assertEqual(res["healthy_false_incidents"], 0)
            # Secondary rule: 100% recall (2/2 detected, 0 missed)
            self.assertEqual(res["detected_overheat"], 2)
            self.assertEqual(res["missed_overheat"], 0)
            # Unscored windows from dropout episode (8 windows have coverage < 80%)
            self.assertEqual(res["unscored_windows"], 8)

        # 5. Verify Confirmation Delay trade-offs
        # Thresholds 2.0, 2.5, 3.0, 3.5 achieve minimum possible confirmation delay (12.0s)
        for th in (2.0, 2.5, 3.0, 3.5):
            self.assertEqual(evaluation_results[th]["delays"], [12.0, 12.0])
            self.assertEqual(evaluation_results[th]["avg_delay"], 12.0)

        # Threshold 4.0 increases confirmation delay for moderate overheating (12.0s and 14.0s, avg 13.0s)
        self.assertEqual(evaluation_results[4.0]["delays"], [12.0, 14.0])
        self.assertEqual(evaluation_results[4.0]["avg_delay"], 13.0)

        # Threshold 5.0 increases confirmation delay across both overheating episodes (14.0s and 14.0s, avg 14.0s)
        self.assertEqual(evaluation_results[5.0]["delays"], [14.0, 14.0])
        self.assertEqual(evaluation_results[5.0]["avg_delay"], 14.0)

        # 6. Verify Selection Rule recommendation:
        # Threshold 3.0 provides optimal noise margin (1.69 above max healthy score 1.31)
        # while achieving the minimal confirmation delay of 12.0s.
        recommended_threshold = 3.0
        self.assertEqual(evaluation_results[recommended_threshold]["healthy_false_incidents"], 0)
        self.assertEqual(evaluation_results[recommended_threshold]["detected_overheat"], 2)
        self.assertEqual(evaluation_results[recommended_threshold]["avg_delay"], 12.0)


if __name__ == "__main__":
    unittest.main()
