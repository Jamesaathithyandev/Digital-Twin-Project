"""Tests for FLT-003 Rotor Imbalance Scenario Generator.

CDT Stage 04 · Checkpoint 04E (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy generator.
- Configurable onset that elevates radial acceleration RMS vibration in m/s².
- Readings at and before onset match the healthy baseline 100%.
- RPM, temperature, and current remain unchanged across the entire run.
- Current profile exposes aggregate RMS, leaving frequency and order features out of telemetry.
- Fault labels and onset metadata stay strictly outside telemetry payloads and event IDs.
- Configurations producing no measurable vibration rise in emitted samples are rejected with ValueError.
- Replaying the scenario leaves the live digital twin state completely untouched.
"""

from __future__ import annotations

import unittest
from typing import Dict, Optional

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
    generate_healthy_stream,
)
from digital_twin.features.simulation.imbalance import (
    RotorImbalanceScenarioConfig,
    RotorImbalanceScenarioGenerator,
    generate_rotor_imbalance_stream,
)
from digital_twin.features.simulation.replay import ControlledReplayFixture
from digital_twin.features.twins.api import HttpResponse


class HttpTestClient:
    """In-memory HTTP test client for local adapter verification."""

    def __init__(self, app: DigitalTwinHttpApp) -> None:
        self.app = app

    def get(
        self,
        path: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> HttpResponse:
        return self.app.handle("GET", path, headers=headers)


class TestRotorImbalanceScenarioGenerator(unittest.TestCase):
    """Unit and regression tests for FLT-003 Rotor Imbalance Generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.seed = 2026

    def test_readings_at_and_before_onset_match_healthy_run_identically(self) -> None:
        """At and before onset, all readings across all four channels match the healthy run with the same seed 100%."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        vibration_rise = 4.2

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            base_rpm=1750.0,
            base_temperature=62.0,
            base_vibration=2.4,
            base_current=9.2,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        fault_cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
            base_rpm=1750.0,
            base_temperature=62.0,
            base_vibration=2.4,
            base_current=9.2,
        )
        fault_readings = RotorImbalanceScenarioGenerator(fault_cfg).generate()

        self.assertEqual(len(fault_readings), len(healthy_readings))

        steps = len(healthy_readings) // 4
        for step in range(steps):
            elapsed = step * interval
            if elapsed <= onset:
                healthy_step = healthy_readings[step * 4 : (step + 1) * 4]
                fault_step = fault_readings[step * 4 : (step + 1) * 4]
                for h, f in zip(healthy_step, fault_step):
                    self.assertEqual(f.channel, h.channel)
                    self.assertEqual(
                        f.value,
                        h.value,
                        f"At elapsed {elapsed}s (<= onset {onset}s), channel {f.channel} value {f.value} != {h.value}",
                    )
                    self.assertEqual(f.unit, h.unit)
                    self.assertEqual(f.observed_at, h.observed_at)
                    self.assertEqual(f.event_id, h.event_id)

    def test_vibration_rises_measurably_after_onset(self) -> None:
        """After onset, vibration RMS rises measurably above healthy baseline and reaches configured rise."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        vibration_rise = 4.2

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            base_vibration=2.4,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        fault_cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
            base_vibration=2.4,
        )
        fault_readings = RotorImbalanceScenarioGenerator(fault_cfg).generate()

        post_onset_vibrations = [
            (f.observed_at, f.value, h.value)
            for f, h in zip(fault_readings, healthy_readings)
            if f.channel == "vibration" and fault_readings.index(f) // 4 * interval > onset
        ]

        self.assertTrue(len(post_onset_vibrations) > 0)
        prev_rise = 0.0
        for obs_time, fault_val, healthy_val in post_onset_vibrations:
            rise = round(fault_val - healthy_val, 2)
            self.assertGreater(
                rise,
                0.0,
                f"Vibration at {obs_time} should exceed healthy baseline ({fault_val} vs {healthy_val})",
            )
            # Should have stepped up measurably by at least 80% of configured rise
            self.assertGreaterEqual(
                rise,
                round(vibration_rise * 0.79, 2),
            )
            # Rise is monotonically non-decreasing
            self.assertGreaterEqual(rise, prev_rise)
            prev_rise = rise

        # Check final sample approaches full configured rise
        last_obs_time, last_fault_val, last_healthy_val = post_onset_vibrations[-1]
        self.assertAlmostEqual(
            last_fault_val - last_healthy_val,
            vibration_rise,
            delta=0.20,
        )

    def test_rpm_temperature_and_current_remain_completely_unchanged(self) -> None:
        """RPM, temperature, and current remain 100% identical to baseline across the entire run."""
        duration = 10.0
        interval = 1.0
        onset = 3.0
        vibration_rise = 5.0

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        fault_cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
        )
        fault_readings = RotorImbalanceScenarioGenerator(fault_cfg).generate()

        for h, f in zip(healthy_readings, fault_readings):
            if f.channel in ("rpm", "temperature", "current"):
                self.assertEqual(
                    f.value,
                    h.value,
                    f"Channel {f.channel} at {f.observed_at} changed unexpectedly: {f.value} != {h.value}",
                )

    def test_fault_label_and_onset_metadata_kept_outside_telemetry_payload(self) -> None:
        """Fault label 'FLT-003' and onset metadata stay strictly outside ReplayReading payloads."""
        cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=6.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            vibration_rise=3.5,
        )
        generator = RotorImbalanceScenarioGenerator(cfg)
        readings = generator.generate()

        for r in readings:
            self.assertNotIn("FLT-003", r.event_id)
            self.assertNotIn("imbalance", r.event_id.lower())
            self.assertNotIn("onset", r.event_id.lower())
            self.assertNotIn("FLT-003", r.channel)
            self.assertNotIn("FLT-003", r.unit)
            self.assertNotIn("FLT-003", r.source_id)

        episode = generator.generate_episode()
        self.assertEqual(episode.scenario_id, "FLT-003")
        self.assertEqual(episode.scenario_name, "Rotor Imbalance")
        self.assertEqual(episode.onset_seconds, 2.0)
        self.assertEqual(episode.seed, self.seed)
        self.assertEqual(len(episode.readings), len(readings))

    def test_no_frequency_or_order_features_in_telemetry_payload(self) -> None:
        """Telemetry exposes aggregate RMS only; frequency/order features remain strictly absent."""
        cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=5.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            vibration_rise=4.0,
        )
        readings = RotorImbalanceScenarioGenerator(cfg).generate()
        channels = {r.channel for r in readings}

        # Must strictly match the standard 4-channel set
        self.assertEqual(channels, {"rpm", "temperature", "vibration", "current"})

        for r in readings:
            if r.channel == "vibration":
                self.assertEqual(r.unit, "m/s²")
                self.assertIsInstance(r.value, float)
                # Confirm no complex dict or list structures for spectral bins
                self.assertNotIsInstance(r.value, (dict, list, tuple))

    def test_invalid_imbalance_configuration_raises_value_error(self) -> None:
        """Negative onset, onset > duration, non-positive duration, non-positive interval, or invalid rise raises ValueError."""
        with self.assertRaises(ValueError):
            RotorImbalanceScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=-1.0,
            )

        with self.assertRaises(ValueError):
            RotorImbalanceScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=15.0,
            )

        with self.assertRaises(ValueError):
            RotorImbalanceScenarioConfig(
                start_time=self.start_time,
                duration_seconds=-5.0,
                onset_seconds=2.0,
            )

        with self.assertRaises(ValueError):
            RotorImbalanceScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                reporting_interval_seconds=0.0,
                onset_seconds=2.0,
            )

        with self.assertRaises(ValueError):
            RotorImbalanceScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=2.0,
                vibration_rise=0.0,
            )

        with self.assertRaises(ValueError):
            RotorImbalanceScenarioConfig(
                start_time="invalid-timestamp",
                duration_seconds=10.0,
                onset_seconds=2.0,
            )

    def test_reject_configuration_producing_no_measurable_change(self) -> None:
        """Reject configurations that produce no measurable vibration rise in emitted samples with ValueError."""
        # 4s run, 1s interval -> samples at 0s, 1s, 2s, 3s. Onset at 3.5s produces no post-onset samples.
        late_onset_cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=3.5,
            vibration_rise=4.2,
        )
        with self.assertRaises(ValueError) as ctx:
            RotorImbalanceScenarioGenerator(late_onset_cfg).generate()
        self.assertIn("produces no measurable vibration rise", str(ctx.exception))

        # Conversely, onset early enough (e.g. 2.0s) emits post-onset samples at 3.0s and succeeds
        valid_onset_cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            vibration_rise=4.2,
        )
        readings = RotorImbalanceScenarioGenerator(valid_onset_cfg).generate()
        self.assertEqual(len(readings), 16)

    def test_replay_isolation_from_live_twin(self) -> None:
        """Ingesting rotor imbalance stream into replay scope leaves live twin state completely untouched."""
        app = DigitalTwinApp()
        http_client = HttpTestClient(DigitalTwinHttpApp(app))
        fixture = ControlledReplayFixture(app)

        # Setup organization, admin session, machine, source binding
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        machine_id = "machine-lathe-01"
        app.register_machine(machine_id, org_id, "Lathe Motor 01", session_token=session.session_token)

        source_id = "sensor-sim-01"
        cred = "cred-secret-01"
        app.bind_source(
            source_id=source_id,
            machine_id=machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=session.session_token,
            credential=cred,
        )

        # Ingest live readings on all four channels at 16:00:00Z
        t0 = "2026-11-24T16:00:00Z"
        app.ingest_reading("live-rpm-1", source_id, "rpm", 1750.0, "RPM", t0, credential=cred)
        app.ingest_reading("live-temp-1", source_id, "temperature", 62.0, "°C", t0, credential=cred)
        app.ingest_reading("live-vib-1", source_id, "vibration", 2.3, "m/s²", t0, credential=cred)
        app.ingest_reading("live-curr-1", source_id, "current", 9.1, "A", t0, credential=cred)

        # Generate a 20s rotor imbalance stream starting at 16:05:00Z with onset at 10.0s
        imbalance_stream = generate_rotor_imbalance_stream(
            start_time="2026-11-24T16:05:00Z",
            duration_seconds=20.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=10.0,
            vibration_rise=4.5,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(imbalance_stream), 80)

        # Ingest entire rotor imbalance stream into replay scope 'replay-flt003'
        replay_scope = "replay-flt003"
        ingested = fixture.replay_stream(
            readings=imbalance_stream,
            run_scope=replay_scope,
            credential=cred,
        )
        self.assertEqual(len(ingested), 80)

        # 1. VERIFY LIVE STATE IS COMPLETELY UNTOUCHED
        live_twin = app.get_twin_state(machine_id, session_token=session.session_token, run_scope="live")
        self.assertEqual(live_twin.channels["current"].value, 9.1)
        self.assertEqual(live_twin.channels["temperature"].value, 62.0)
        self.assertEqual(live_twin.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin.channels["vibration"].value, 2.3)
        self.assertEqual(live_twin.channels["vibration"].observed_at, t0)

        # Live HTTP response is completely untouched
        http_resp = http_client.get(
            f"/v1/machines/{machine_id}/twin",
            headers={"Authorization": f"Bearer {session.session_token}"},
        )
        self.assertEqual(http_resp.status_code, 200)
        http_channels = http_resp.json()["channels"]
        self.assertEqual(http_channels["current"]["value"], 9.1)
        self.assertEqual(http_channels["temperature"]["value"], 62.0)
        self.assertEqual(http_channels["rpm"]["value"], 1750.0)
        self.assertEqual(http_channels["vibration"]["value"], 2.3)

        # 2. VERIFY REPLAY STATE REFLECTS ELEVATED VIBRATION
        replay_twin = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope=replay_scope
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        # Replay vibration elevated from ~2.4 m/s² to ~6.9 m/s²
        self.assertGreater(replay_twin.channels["vibration"].value, 6.0)
        # Replay RPM, temperature, and current remain healthy
        self.assertAlmostEqual(replay_twin.channels["rpm"].value, 1750.0, delta=25.0)
        self.assertAlmostEqual(replay_twin.channels["temperature"].value, 62.0, delta=5.0)
        self.assertAlmostEqual(replay_twin.channels["current"].value, 9.2, delta=1.5)


if __name__ == "__main__":
    unittest.main()
