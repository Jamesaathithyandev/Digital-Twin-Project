"""Tests for FLT-005 Sensor Malfunction Scenario Generator.

CDT Stage 04 · Checkpoint 04G (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy stream.
- Omits readings from one named channel during a configurable dropout interval [start, end).
- Retains all other readings, including their timestamps, event IDs, and values 100% intact.
- Represents the dropout as missing samples so a valid zero never stands in for missing data.
- Recovers after a dropout that ends within the run, emitting healthy readings again.
- Fault labels ('FLT-005') and interval metadata stay strictly outside telemetry payloads and event IDs.
- Configurations that omit zero samples are safely rejected with ValueError.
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
from digital_twin.features.simulation.malfunction import (
    SensorMalfunctionScenarioConfig,
    SensorMalfunctionScenarioGenerator,
    generate_sensor_malfunction_stream,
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


class TestSensorMalfunctionScenarioGenerator(unittest.TestCase):
    """Unit and regression tests for FLT-005 Sensor Malfunction Generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.seed = 2026

    def test_exact_dropout_interval_boundaries(self) -> None:
        """Readings are present before start, omitted during [start, end), and present at/after end."""
        duration = 10.0
        interval = 1.0
        dropout_start = 3.0
        dropout_end = 7.0
        channel = "vibration"

        cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            dropout_channel=channel,
            dropout_start_seconds=dropout_start,
            dropout_end_seconds=dropout_end,
        )
        readings = SensorMalfunctionScenarioGenerator(cfg).generate()

        # Healthy would produce 40 readings (10 steps * 4 channels)
        # Dropout at steps 3, 4, 5, 6 (elapsed = 3.0, 4.0, 5.0, 6.0) omits 4 vibration readings
        # Total readings = 40 - 4 = 36 readings
        self.assertEqual(len(readings), 36)

        # Inspect readings per step timestamp
        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        for step in range(10):
            elapsed = step * interval
            healthy_step = [r for r in healthy_readings if r.observed_at == healthy_readings[step * 4].observed_at]
            malfunction_step = [r for r in readings if r.observed_at == healthy_readings[step * 4].observed_at]

            step_channels = {r.channel for r in malfunction_step}

            if dropout_start <= elapsed < dropout_end:
                # Inside dropout window: vibration is omitted, 3 channels present
                self.assertNotIn(channel, step_channels, f"Channel {channel} should be omitted at step {step} ({elapsed}s)")
                self.assertEqual(len(malfunction_step), 3)
            else:
                # Outside dropout window: all 4 channels present
                self.assertIn(channel, step_channels, f"Channel {channel} should be present at step {step} ({elapsed}s)")
                self.assertEqual(len(malfunction_step), 4)

    def test_recovery_after_dropout_ends_within_run(self) -> None:
        """When dropout ends within the run, the channel recovers and matches the healthy baseline identically."""
        duration = 10.0
        interval = 1.0
        dropout_start = 2.0
        dropout_end = 5.0
        channel = "temperature"

        cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            dropout_channel=channel,
            dropout_start_seconds=dropout_start,
            dropout_end_seconds=dropout_end,
        )
        readings = SensorMalfunctionScenarioGenerator(cfg).generate()

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        # Recovery occurs at step 5 (elapsed = 5.0s >= dropout_end 5.0s), and continues through steps 6, 7, 8, 9
        for step in range(5, 10):
            timestamp = healthy_readings[step * 4].observed_at
            h_reading = next(r for r in healthy_readings if r.observed_at == timestamp and r.channel == channel)
            m_reading = next((r for r in readings if r.observed_at == timestamp and r.channel == channel), None)

            self.assertIsNotNone(m_reading, f"Channel {channel} should have recovered at timestamp {timestamp}")
            self.assertEqual(m_reading.value, h_reading.value)
            self.assertEqual(m_reading.unit, h_reading.unit)
            self.assertEqual(m_reading.event_id, h_reading.event_id)

    def test_unaffected_channels_remain_completely_unchanged(self) -> None:
        """All other channels retain exact healthy values, timestamps, units, and event IDs across the entire run."""
        duration = 8.0
        interval = 1.0
        dropout_start = 2.0
        dropout_end = 6.0
        channel = "vibration"

        cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            dropout_channel=channel,
            dropout_start_seconds=dropout_start,
            dropout_end_seconds=dropout_end,
        )
        malfunction_readings = SensorMalfunctionScenarioGenerator(cfg).generate()

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        for h in healthy_readings:
            if h.channel != channel:
                # Find matching reading in malfunction stream
                m = next((r for r in malfunction_readings if r.event_id == h.event_id), None)
                self.assertIsNotNone(m, f"Reading for channel {h.channel} at {h.observed_at} missing from stream")
                self.assertEqual(m.value, h.value)
                self.assertEqual(m.unit, h.unit)
                self.assertEqual(m.observed_at, h.observed_at)
                self.assertEqual(m.source_id, h.source_id)

    def test_dropout_represented_as_missing_samples_not_dummy_zeros(self) -> None:
        """Dropout is represented strictly by sample omission; zero never stands in for missing data."""
        cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=6.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            dropout_channel="rpm",
            dropout_start_seconds=2.0,
            dropout_end_seconds=4.0,
        )
        readings = SensorMalfunctionScenarioGenerator(cfg).generate()

        # In steps 2 and 3 (elapsed = 2.0s, 3.0s), rpm should not be present at all
        for step in (2, 3):
            step_readings = [r for r in readings if readings.index(r) // 3 == step or r.observed_at.endswith(f":0{step}Z")]
            rpm_readings = [r for r in step_readings if r.channel == "rpm"]
            self.assertEqual(
                len(rpm_readings),
                0,
                "No reading should be emitted for dropped channel (neither 0.0 nor None)",
            )
            # Ensure no reading has value == 0.0 or value is None representing the dropout
            for r in step_readings:
                self.assertIsNotNone(r.value)

    def test_fault_labels_and_interval_metadata_kept_outside_telemetry(self) -> None:
        """Fault label 'FLT-005' and interval metadata stay strictly outside ReplayReading payloads."""
        cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=6.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            dropout_channel="current",
            dropout_start_seconds=2.0,
            dropout_end_seconds=4.0,
        )
        generator = SensorMalfunctionScenarioGenerator(cfg)
        readings = generator.generate()

        for r in readings:
            self.assertNotIn("FLT-005", r.event_id)
            self.assertNotIn("malfunction", r.event_id.lower())
            self.assertNotIn("dropout", r.event_id.lower())
            self.assertNotIn("FLT-005", r.channel)
            self.assertNotIn("FLT-005", r.unit)
            self.assertNotIn("FLT-005", r.source_id)

        episode = generator.generate_episode()
        self.assertEqual(episode.scenario_id, "FLT-005")
        self.assertEqual(episode.scenario_name, "Sensor Malfunction")
        self.assertEqual(episode.onset_seconds, 2.0)
        self.assertEqual(episode.seed, self.seed)
        self.assertEqual(len(episode.readings), len(readings))

    def test_invalid_configuration_raises_value_error(self) -> None:
        """Invalid channel, negative start, end <= start, start >= duration, or invalid timestamp raises ValueError."""
        with self.assertRaises(ValueError):
            SensorMalfunctionScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                dropout_channel="invalid_channel",
                dropout_start_seconds=2.0,
                dropout_end_seconds=5.0,
            )

        with self.assertRaises(ValueError):
            SensorMalfunctionScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                dropout_channel="vibration",
                dropout_start_seconds=-1.0,
                dropout_end_seconds=5.0,
            )

        with self.assertRaises(ValueError):
            SensorMalfunctionScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                dropout_channel="vibration",
                dropout_start_seconds=5.0,
                dropout_end_seconds=5.0,
            )

        with self.assertRaises(ValueError):
            SensorMalfunctionScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                dropout_channel="vibration",
                dropout_start_seconds=6.0,
                dropout_end_seconds=4.0,
            )

        with self.assertRaises(ValueError):
            SensorMalfunctionScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                dropout_channel="vibration",
                dropout_start_seconds=12.0,
                dropout_end_seconds=15.0,
            )

        with self.assertRaises(ValueError):
            SensorMalfunctionScenarioConfig(
                start_time="invalid-timestamp",
                duration_seconds=10.0,
                dropout_channel="vibration",
                dropout_start_seconds=2.0,
                dropout_end_seconds=5.0,
            )

    def test_reject_configuration_omitting_no_samples(self) -> None:
        """Reject configurations that omit zero samples in the emitted stream with ValueError."""
        # 10s run, 1s interval -> samples at 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0s
        # Interval [3.2, 3.8) contains no sample point -> omits 0 samples!
        sub_sample_cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=10.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            dropout_channel="vibration",
            dropout_start_seconds=3.2,
            dropout_end_seconds=3.8,
        )
        with self.assertRaises(ValueError) as ctx:
            SensorMalfunctionScenarioGenerator(sub_sample_cfg).generate()
        self.assertIn("omits zero samples", str(ctx.exception))

        # 4s run, 1s interval -> samples at 0, 1, 2, 3s. Interval [3.5, 3.9) falls after last sample
        past_last_cfg = SensorMalfunctionScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            dropout_channel="vibration",
            dropout_start_seconds=3.5,
            dropout_end_seconds=3.9,
        )
        with self.assertRaises(ValueError) as ctx:
            SensorMalfunctionScenarioGenerator(past_last_cfg).generate()
        self.assertIn("omits zero samples", str(ctx.exception))

    def test_dropout_on_different_named_channels(self) -> None:
        """Configuring dropout on temperature, rpm, or current omits strictly that channel."""
        for target_channel in ("rpm", "temperature", "current"):
            cfg = SensorMalfunctionScenarioConfig(
                start_time=self.start_time,
                duration_seconds=5.0,
                reporting_interval_seconds=1.0,
                seed=self.seed,
                dropout_channel=target_channel,
                dropout_start_seconds=1.0,
                dropout_end_seconds=3.0,
            )
            readings = SensorMalfunctionScenarioGenerator(cfg).generate()

            # 5 steps * 4 channels = 20 healthy; 2 steps omitted for target_channel = 18 total
            self.assertEqual(len(readings), 18)

            # In step 1 (elapsed = 1.0s), only target_channel is missing
            step1_readings = [r for r in readings if r.observed_at == "2026-11-24T16:00:01Z"]
            self.assertEqual(len(step1_readings), 3)
            self.assertNotIn(target_channel, {r.channel for r in step1_readings})

    def test_replay_isolation_from_live_twin(self) -> None:
        """Ingesting sensor malfunction stream into replay scope leaves live twin state completely untouched."""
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

        machine_id = "machine-malfunction-01"
        app.register_machine(machine_id, org_id, "Sensor Test Motor", session_token=session.session_token)

        source_id = "sensor-sim-malfunction"
        cred = "cred-secret-malfunction"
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

        # Generate a 10s sensor malfunction stream starting at 16:05:00Z with vibration dropout [3.0, 7.0)
        malfunction_stream = generate_sensor_malfunction_stream(
            start_time="2026-11-24T16:05:00Z",
            duration_seconds=10.0,
            reporting_interval_seconds=1.0,
            seed=42,
            dropout_channel="vibration",
            dropout_start_seconds=3.0,
            dropout_end_seconds=7.0,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(malfunction_stream), 36)

        # Ingest entire malfunction stream into replay scope 'replay-flt005'
        replay_scope = "replay-flt005"
        ingested = fixture.replay_stream(
            readings=malfunction_stream,
            run_scope=replay_scope,
            credential=cred,
        )
        self.assertEqual(len(ingested), 36)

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


if __name__ == "__main__":
    unittest.main()
