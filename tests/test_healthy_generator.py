"""Unit tests for deterministic healthy motor generator and replay ingestion.

CDT Stage 04 · Checkpoint 04B (Document 008 §8 & Document 032 Stage 04):
- Given explicit start time, duration, reporting interval, and seed, produces an
  ordered stream of simulated RPM, temperature, vibration RMS, and current RMS readings.
- Uses existing channel units and valid numeric ranges.
- Generates observation times and event IDs deterministically.
- Keeps scenario labels strictly out of the telemetry payload.
- Tests that identical config and seed produce identical readings.
- Tests that different seed changes generated variation.
- Tests that stream can be ingested through replay fixture without changing live state.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from typing import Dict, Optional

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
    generate_healthy_stream,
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


class TestHealthyMotorGenerator(unittest.TestCase):
    """Test suite for deterministic healthy motor generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.duration = 10.0
        self.interval = 1.0
        self.seed = 42
        self.source_id = "sensor-sim-01"
        self.machine_id = "machine-lathe-01"

    def test_same_configuration_and_seed_produce_identical_readings(self) -> None:
        """The same configuration and seed produce 100% identical readings and event IDs."""
        stream1 = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        stream2 = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        # 10 steps * 4 channels = 40 readings
        self.assertEqual(len(stream1), 40)
        self.assertEqual(len(stream2), 40)

        for r1, r2 in zip(stream1, stream2):
            self.assertEqual(r1.event_id, r2.event_id)
            self.assertEqual(r1.source_id, r2.source_id)
            self.assertEqual(r1.channel, r2.channel)
            self.assertEqual(r1.value, r2.value)
            self.assertEqual(r1.unit, r2.unit)
            self.assertEqual(r1.observed_at, r2.observed_at)
            self.assertEqual(r1.machine_id, r2.machine_id)

    def test_different_seed_changes_generated_variation(self) -> None:
        """A different seed changes the pseudorandom noise and generated values."""
        stream_a = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=101,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        stream_b = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=202,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        self.assertEqual(len(stream_a), len(stream_b))

        # Observation times and units are identical
        for r_a, r_b in zip(stream_a, stream_b):
            self.assertEqual(r_a.observed_at, r_b.observed_at)
            self.assertEqual(r_a.unit, r_b.unit)
            self.assertEqual(r_a.channel, r_b.channel)

        # But generated values differ across seeds
        values_a = [r.value for r in stream_a]
        values_b = [r.value for r in stream_b]
        self.assertNotEqual(values_a, values_b)

        # Event IDs incorporate seed and also differ
        events_a = [r.event_id for r in stream_a]
        events_b = [r.event_id for r in stream_b]
        self.assertNotEqual(events_a, events_b)

    def test_channel_units_and_valid_numeric_ranges(self) -> None:
        """Readings adhere strictly to canonical units and valid physical ranges."""
        stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        expected_units = {
            "rpm": "RPM",
            "temperature": "°C",
            "vibration": "m/s²",
            "current": "A",
        }

        for r in stream:
            self.assertIn(r.channel, expected_units)
            self.assertEqual(r.unit, expected_units[r.channel])

            # Check healthy physical ranges
            if r.channel == "rpm":
                self.assertGreater(r.value, 1600.0)
                self.assertLess(r.value, 1900.0)
            elif r.channel == "temperature":
                self.assertGreater(r.value, 50.0)
                self.assertLess(r.value, 75.0)
            elif r.channel == "vibration":
                self.assertGreaterEqual(r.value, 0.0)
                self.assertLess(r.value, 3.5)
            elif r.channel == "current":
                self.assertGreaterEqual(r.value, 0.0)
                self.assertLess(r.value, 12.0)

    def test_scenario_labels_kept_out_of_telemetry_payload(self) -> None:
        """Scenario labels (e.g. 'healthy') are strictly kept out of telemetry payload."""
        stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
        )

        forbidden_labels = ["healthy", "fault", "scenario", "flt", "normal"]

        for r in stream:
            # Check event ID and other fields
            for forbidden in forbidden_labels:
                self.assertNotIn(forbidden, r.event_id.lower())
                self.assertNotIn(forbidden, r.channel.lower())
                self.assertNotIn(forbidden, r.unit.lower())

            # Verify ReplayReading has no scenario label attribute
            self.assertFalse(hasattr(r, "scenario"))
            self.assertFalse(hasattr(r, "label"))

    def test_sub_second_interval_and_utc_timezone_conversion(self) -> None:
        """Start time with non-UTC offset is converted to UTC, and fractional seconds are preserved."""
        start_time_ist = "2026-11-24T21:30:00+05:30"
        duration = 1.0
        interval = 0.25  # 250 ms

        stream = generate_healthy_stream(
            start_time=start_time_ist,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=42,
        )

        # 4 steps * 4 channels = 16 readings
        self.assertEqual(len(stream), 16)

        # Extract RPM readings
        rpm_readings = [r for r in stream if r.channel == "rpm"]
        self.assertEqual(len(rpm_readings), 4)

        # Verify four RPM readings start at 16:00:00Z and advance by exactly 250 ms
        expected_rpm_timestamps = [
            "2026-11-24T16:00:00Z",
            "2026-11-24T16:00:00.250Z",
            "2026-11-24T16:00:00.500Z",
            "2026-11-24T16:00:00.750Z",
        ]
        actual_rpm_timestamps = [r.observed_at for r in rpm_readings]
        self.assertEqual(actual_rpm_timestamps, expected_rpm_timestamps)

        # Confirm that all channels sampled at the same step share the exact same timestamp
        for step in range(4):
            step_readings = stream[step * 4 : (step + 1) * 4]
            self.assertEqual(len(step_readings), 4)
            step_timestamps = {r.observed_at for r in step_readings}
            self.assertEqual(
                len(step_timestamps),
                1,
                f"Step {step} readings must all share the same timestamp",
            )
            self.assertEqual(next(iter(step_timestamps)), expected_rpm_timestamps[step])

    def test_invalid_configuration_raises_value_error(self) -> None:
        """Invalid duration, interval, or start timestamp raises ValueError."""
        with self.assertRaises(ValueError):
            HealthyGeneratorConfig(start_time=self.start_time, duration_seconds=0.0)

        with self.assertRaises(ValueError):
            HealthyGeneratorConfig(start_time=self.start_time, duration_seconds=-5.0)

        with self.assertRaises(ValueError):
            HealthyGeneratorConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                reporting_interval_seconds=0.0,
            )

        with self.assertRaises(ValueError):
            HealthyGeneratorConfig(
                start_time="not-a-timestamp",
                duration_seconds=10.0,
            )

    def test_stream_ingestion_through_replay_fixture_without_changing_live_state(
        self,
    ) -> None:
        """The healthy stream can be ingested via ControlledReplayFixture without changing live state."""
        app = DigitalTwinApp()
        http_client = HttpTestClient(DigitalTwinHttpApp(app))
        fixture = ControlledReplayFixture(app)

        # 1. Setup organization, admin session, machine, and source binding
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

        # 2. Ingest live readings on all four channels at 16:00:00Z
        t0_iso = "2026-11-24T16:00:00Z"
        app.ingest_reading("live-rpm-1", source_id, "rpm", 1750.0, "RPM", t0_iso, credential=cred)
        app.ingest_reading("live-temp-1", source_id, "temperature", 60.0, "°C", t0_iso, credential=cred)
        app.ingest_reading("live-vib-1", source_id, "vibration", 2.2, "m/s²", t0_iso, credential=cred)
        app.ingest_reading("live-curr-1", source_id, "current", 9.0, "A", t0_iso, credential=cred)

        # Verify initial live twin state
        live_twin = app.get_twin_state(machine_id, session_token=session.session_token)
        self.assertEqual(live_twin.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin.channels["temperature"].value, 60.0)

        # 3. Generate a 10-second healthy stream starting later at 16:10:00Z
        stream = generate_healthy_stream(
            start_time="2026-11-24T16:10:00Z",
            duration_seconds=10.0,
            reporting_interval_seconds=1.0,
            seed=42,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(stream), 40)

        # Ingest the entire stream into replay scope 'replay-healthy-pilot'
        replay_scope = "replay-healthy-pilot"
        ingested_obs = fixture.replay_stream(
            readings=stream,
            run_scope=replay_scope,
            credential=cred,
        )
        self.assertEqual(len(ingested_obs), 40)
        for obs in ingested_obs:
            self.assertEqual(obs.run_scope, replay_scope)

        # 4. VERIFY LIVE STATE IS COMPLETELY UNCHANGED
        live_twin_after = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope="live"
        )
        self.assertEqual(live_twin_after.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin_after.channels["temperature"].value, 60.0)
        self.assertEqual(live_twin_after.channels["vibration"].value, 2.2)
        self.assertEqual(live_twin_after.channels["current"].value, 9.0)
        self.assertEqual(live_twin_after.channels["rpm"].observed_at, t0_iso)

        # Verify HTTP response still returns live values
        http_resp = http_client.get(
            f"/v1/machines/{machine_id}/twin",
            headers={"Authorization": f"Bearer {session.session_token}"},
        )
        self.assertEqual(http_resp.status_code, 200)
        http_channels = http_resp.json()["channels"]
        self.assertEqual(http_channels["rpm"]["value"], 1750.0)
        self.assertEqual(http_channels["temperature"]["value"], 60.0)
        self.assertEqual(http_channels["vibration"]["value"], 2.2)
        self.assertEqual(http_channels["current"]["value"], 9.0)

        # 5. VERIFY REPLAY TWIN CONTAINS GENERATED REPLAY DATA
        replay_twin = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope=replay_scope
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        # Final step was at 16:10:09Z
        self.assertEqual(replay_twin.channels["rpm"].observed_at, "2026-11-24T16:10:09Z")
        self.assertNotEqual(replay_twin.channels["rpm"].value, 1750.0)


if __name__ == "__main__":
    unittest.main()
