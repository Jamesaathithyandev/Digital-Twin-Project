"""Tests for FLT-006 Motor Stall Scenario Generator.

CDT Stage 04 · Checkpoint 04H (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy stream.
- All readings remain unchanged through the configured onset.
- After onset, speed drops to zero RPM alongside elevated stall current.
- Zero RPM is emitted as a valid reading so stall remains distinct from sensor dropout.
- Current values and stall_current settings are synthetic scenario parameters.
- Rejects configurations if a zero-RPM stall sample would have equal or lower current than its paired baseline.
- Temperature and vibration remain completely unchanged for this scenario.
- Fault labels ('FLT-006') and onset metadata stay strictly outside telemetry payloads and event IDs.
- Configurations producing no stall sample in emitted stream are rejected with ValueError.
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
)
from digital_twin.features.simulation.replay import ControlledReplayFixture
from digital_twin.features.simulation.stall import (
    MotorStallScenarioConfig,
    MotorStallScenarioGenerator,
    generate_motor_stall_stream,
)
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


class TestMotorStallScenarioGenerator(unittest.TestCase):
    """Unit and regression tests for FLT-006 Motor Stall Generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.seed = 2026

    def test_readings_at_and_before_onset_match_healthy_run_identically(self) -> None:
        """At and before onset, all readings across all four channels match the healthy baseline 100%."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        stall_current = 48.0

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

        stall_cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            stall_current=stall_current,
            base_rpm=1750.0,
            base_temperature=62.0,
            base_vibration=2.4,
            base_current=9.2,
        )
        stall_readings = MotorStallScenarioGenerator(stall_cfg).generate()

        self.assertEqual(len(stall_readings), len(healthy_readings))

        steps = len(healthy_readings) // 4
        for step in range(steps):
            elapsed = step * interval
            if elapsed <= onset:
                healthy_step = healthy_readings[step * 4 : (step + 1) * 4]
                stall_step = stall_readings[step * 4 : (step + 1) * 4]
                for h, s in zip(healthy_step, stall_step):
                    self.assertEqual(s.channel, h.channel)
                    self.assertEqual(
                        s.value,
                        h.value,
                        f"At elapsed {elapsed}s (<= onset {onset}s), channel {s.channel} value {s.value} != {h.value}",
                    )
                    self.assertEqual(s.unit, h.unit)
                    self.assertEqual(s.observed_at, h.observed_at)
                    self.assertEqual(s.event_id, h.event_id)

    def test_post_onset_speed_drops_to_zero_and_current_elevates(self) -> None:
        """After onset, RPM drops to zero and supply current elevates to abnormal stall current."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        stall_current = 48.0

        cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            stall_current=stall_current,
        )
        readings = MotorStallScenarioGenerator(cfg).generate()

        for r in readings:
            step = readings.index(r) // 4
            elapsed = step * interval
            if elapsed > onset:
                if r.channel == "rpm":
                    self.assertEqual(r.value, 0.0, f"At elapsed {elapsed}s, RPM should be 0.0, got {r.value}")
                    self.assertEqual(r.unit, "RPM")
                elif r.channel == "current":
                    self.assertEqual(r.value, stall_current, f"At elapsed {elapsed}s, current should be {stall_current}, got {r.value}")
                    self.assertEqual(r.unit, "A")

    def test_zero_rpm_emitted_as_valid_reading_distinct_from_dropout(self) -> None:
        """Zero RPM is explicitly emitted as a valid numeric reading, distinct from sample omission in dropout."""
        cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=6.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            stall_current=50.0,
        )
        readings = MotorStallScenarioGenerator(cfg).generate()

        # In a 6.0s run with 1.0s interval, exactly 6 steps * 4 channels = 24 readings are emitted
        self.assertEqual(len(readings), 24)

        # In steps 3, 4, 5 (elapsed = 3.0, 4.0, 5.0s > onset 2.0s):
        post_onset_rpms = [r for r in readings if r.channel == "rpm" and readings.index(r) // 4 > 2]
        self.assertEqual(len(post_onset_rpms), 3)

        for r in post_onset_rpms:
            # Must be a valid float 0.0, not None, not omitted
            self.assertIsInstance(r.value, float)
            self.assertEqual(r.value, 0.0)
            self.assertEqual(r.unit, "RPM")

    def test_temperature_and_vibration_remain_completely_unchanged(self) -> None:
        """Temperature and vibration remain 100% identical to healthy baseline across the entire run."""
        duration = 10.0
        interval = 1.0
        onset = 3.0
        stall_current = 45.0

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        stall_cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            stall_current=stall_current,
        )
        stall_readings = MotorStallScenarioGenerator(stall_cfg).generate()

        for h, s in zip(healthy_readings, stall_readings):
            if s.channel in ("temperature", "vibration"):
                self.assertEqual(
                    s.value,
                    h.value,
                    f"Channel {s.channel} at {s.observed_at} changed unexpectedly: {s.value} != {h.value}",
                )

    def test_fault_label_and_onset_metadata_kept_outside_telemetry(self) -> None:
        """Fault label 'FLT-006' and onset metadata stay strictly outside ReplayReading payloads."""
        cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=6.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            stall_current=48.0,
        )
        generator = MotorStallScenarioGenerator(cfg)
        readings = generator.generate()

        for r in readings:
            self.assertNotIn("FLT-006", r.event_id)
            self.assertNotIn("stall", r.event_id.lower())
            self.assertNotIn("onset", r.event_id.lower())
            self.assertNotIn("FLT-006", r.channel)
            self.assertNotIn("FLT-006", r.unit)
            self.assertNotIn("FLT-006", r.source_id)

        episode = generator.generate_episode()
        self.assertEqual(episode.scenario_id, "FLT-006")
        self.assertEqual(episode.scenario_name, "Motor Stall")
        self.assertEqual(episode.onset_seconds, 2.0)
        self.assertEqual(episode.seed, self.seed)
        self.assertEqual(len(episode.readings), len(readings))

    def test_invalid_configuration_raises_value_error(self) -> None:
        """Negative onset, onset > duration, non-positive duration, non-positive interval, or invalid stall current raises ValueError."""
        with self.assertRaises(ValueError):
            MotorStallScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=-1.0,
            )

        with self.assertRaises(ValueError):
            MotorStallScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=15.0,
            )

        with self.assertRaises(ValueError):
            MotorStallScenarioConfig(
                start_time=self.start_time,
                duration_seconds=-5.0,
                onset_seconds=2.0,
            )

        with self.assertRaises(ValueError):
            MotorStallScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                reporting_interval_seconds=0.0,
                onset_seconds=2.0,
            )

        with self.assertRaises(ValueError):
            MotorStallScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=2.0,
                stall_current=0.0,
            )

        with self.assertRaises(ValueError):
            MotorStallScenarioConfig(
                start_time="invalid-timestamp",
                duration_seconds=10.0,
                onset_seconds=2.0,
            )

    def test_reject_configuration_producing_no_stall_sample(self) -> None:
        """Reject configurations that produce zero stall samples in the emitted stream with ValueError."""
        # 4s run, 1s interval -> samples at 0s, 1s, 2s, 3s. Onset at 3.5s produces no post-onset samples.
        late_onset_cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=3.5,
            stall_current=48.0,
        )
        with self.assertRaises(ValueError) as ctx:
            MotorStallScenarioGenerator(late_onset_cfg).generate()
        self.assertIn("produces no stall sample", str(ctx.exception))

        # Conversely, onset early enough (e.g. 2.0s) emits post-onset samples at 3.0s and succeeds
        valid_onset_cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            stall_current=48.0,
        )
        readings = MotorStallScenarioGenerator(valid_onset_cfg).generate()
        self.assertEqual(len(readings), 16)

    def test_reject_stall_current_equal_or_lower_than_paired_baseline(self) -> None:
        """Reject configuration if stall_current=1.0 produces equal or lower current than paired baseline (synthetic scenario setting)."""
        # Default healthy baseline has base_current=9.2 A (emits ~8.8–9.8 A).
        # stall_current=1.0 A produces zero-RPM stall samples with current lower than healthy baseline.
        low_current_cfg = MotorStallScenarioConfig(
            start_time=self.start_time,
            duration_seconds=5.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            stall_current=1.0,
        )
        with self.assertRaises(ValueError) as ctx:
            MotorStallScenarioGenerator(low_current_cfg).generate()
        self.assertIn("equal to or lower than its paired healthy baseline", str(ctx.exception))

    def test_replay_isolation_from_live_twin(self) -> None:
        """Ingesting motor stall stream into replay scope leaves live twin state completely untouched."""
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

        machine_id = "machine-stall-01"
        app.register_machine(machine_id, org_id, "Stall Test Motor", session_token=session.session_token)

        source_id = "sensor-sim-stall"
        cred = "cred-secret-stall"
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

        # Generate a 20s motor stall stream starting at 16:05:00Z with onset at 10.0s
        stall_stream = generate_motor_stall_stream(
            start_time="2026-11-24T16:05:00Z",
            duration_seconds=20.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=10.0,
            stall_current=48.0,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(stall_stream), 80)

        # Ingest entire stall stream into replay scope 'replay-flt006'
        replay_scope = "replay-flt006"
        ingested = fixture.replay_stream(
            readings=stall_stream,
            run_scope=replay_scope,
            credential=cred,
        )
        self.assertEqual(len(ingested), 80)

        # 1. VERIFY LIVE STATE IS COMPLETELY UNTOUCHED
        live_twin = app.get_twin_state(machine_id, session_token=session.session_token, run_scope="live")
        self.assertEqual(live_twin.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin.channels["current"].value, 9.1)
        self.assertEqual(live_twin.channels["temperature"].value, 62.0)
        self.assertEqual(live_twin.channels["vibration"].value, 2.3)
        self.assertEqual(live_twin.channels["rpm"].observed_at, t0)

        # Live HTTP response is completely untouched
        http_resp = http_client.get(
            f"/v1/machines/{machine_id}/twin",
            headers={"Authorization": f"Bearer {session.session_token}"},
        )
        self.assertEqual(http_resp.status_code, 200)
        http_channels = http_resp.json()["channels"]
        self.assertEqual(http_channels["rpm"]["value"], 1750.0)
        self.assertEqual(http_channels["current"]["value"], 9.1)
        self.assertEqual(http_channels["temperature"]["value"], 62.0)
        self.assertEqual(http_channels["vibration"]["value"], 2.3)

        # 2. VERIFY REPLAY STATE REFLECTS ZERO RPM AND ELEVATED CURRENT
        replay_twin = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope=replay_scope
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        # Replay RPM drops to 0.0
        self.assertEqual(replay_twin.channels["rpm"].value, 0.0)
        # Replay current elevated to locked rotor stall current
        self.assertEqual(replay_twin.channels["current"].value, 48.0)
        # Replay temperature and vibration remain normal
        self.assertAlmostEqual(replay_twin.channels["temperature"].value, 62.0, delta=5.0)
        self.assertAlmostEqual(replay_twin.channels["vibration"].value, 2.4, delta=1.0)


if __name__ == "__main__":
    unittest.main()
