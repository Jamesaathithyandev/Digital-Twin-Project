"""Unit tests for FLT-001 overheating scenario generator and replay isolation.

CDT Stage 04 · Checkpoint 04C (Document 008 §8 & Document 032 Stage 04):
- Baseline is the healthy motor generator.
- Deterministic overheating scenario with explicit onset and configurable temperature rise.
- Before onset, readings match the healthy run with the same seed.
- After onset, only temperature changes so the effect can be compared at the same simulated load.
- Fault label and onset metadata remain outside telemetry payloads and event IDs.
- Tests the onset boundary, gradual temperature rise relative to healthy run,
  unchanged RPM, vibration, and current, and replay isolation from live twin.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from typing import Dict, Optional

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation.generator import generate_healthy_stream
from digital_twin.features.simulation.overheating import (
    OverheatingScenarioConfig,
    OverheatingScenarioGenerator,
    generate_overheating_stream,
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


class TestOverheatingScenarioGenerator(unittest.TestCase):
    """Test suite for FLT-001 overheating scenario generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.duration = 30.0
        self.interval = 1.0
        self.seed = 42
        self.onset_seconds = 10.0
        self.temperature_rise = 25.0
        self.source_id = "sensor-sim-01"
        self.machine_id = "machine-lathe-01"

    def test_readings_before_onset_match_healthy_run_identically(self) -> None:
        """Before onset, all readings across all four channels match the healthy run with the same seed 100%."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        overheating_stream = generate_overheating_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            temperature_rise=self.temperature_rise,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        self.assertEqual(len(healthy_stream), len(overheating_stream))
        self.assertEqual(len(overheating_stream), 120)  # 30 steps * 4 channels

        # Check onset boundary (first 11 steps: k=0 through k=10, where elapsed <= 10.0s)
        # 11 steps * 4 channels = 44 readings
        for k in range(11):
            elapsed = k * self.interval
            self.assertLessEqual(elapsed, self.onset_seconds)
            for ch_idx in range(4):
                idx = k * 4 + ch_idx
                r_h = healthy_stream[idx]
                r_o = overheating_stream[idx]
                self.assertEqual(r_o.channel, r_h.channel)
                self.assertEqual(r_o.value, r_h.value, f"Step {k} channel {r_o.channel} must match healthy before onset")
                self.assertEqual(r_o.unit, r_h.unit)
                self.assertEqual(r_o.observed_at, r_h.observed_at)
                self.assertEqual(r_o.event_id, r_h.event_id)

    def test_gradual_temperature_rise_after_onset_relative_to_healthy(self) -> None:
        """After onset, temperature rises gradually relative to healthy baseline, reaching configured rise."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
        )

        overheating_stream = generate_overheating_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            temperature_rise=self.temperature_rise,
        )

        healthy_temps = [r for r in healthy_stream if r.channel == "temperature"]
        overheating_temps = [r for r in overheating_stream if r.channel == "temperature"]

        self.assertEqual(len(healthy_temps), 30)
        self.assertEqual(len(overheating_temps), 30)

        prev_rise = 0.0
        # Post-onset steps: k = 11 to 29 (elapsed = 11.0s to 29.0s)
        for k in range(11, 30):
            elapsed = k * self.interval
            self.assertGreater(elapsed, self.onset_seconds)

            temp_h = healthy_temps[k].value
            temp_o = overheating_temps[k].value

            rise = round(temp_o - temp_h, 1)

            # Rise must be strictly positive
            self.assertGreater(rise, 0.0)
            # Rise must increase monotonically
            self.assertGreaterEqual(rise, prev_rise)
            # Temperature must stay in reasonable range (e.g. healthy ~63 + 25 = ~88 °C)
            self.assertLess(temp_o, 100.0)
            prev_rise = rise

        # At the final step (k = 29, 29s into 30s run), rise is at maximum
        final_rise = round(overheating_temps[-1].value - healthy_temps[-1].value, 1)
        self.assertAlmostEqual(final_rise, self.temperature_rise, delta=1.5)

    def test_rpm_vibration_and_current_remain_completely_unchanged(self) -> None:
        """RPM, vibration, and current remain 100% identical to healthy baseline across the entire run."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
        )

        overheating_stream = generate_overheating_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            temperature_rise=self.temperature_rise,
        )

        non_temp_channels = ["rpm", "vibration", "current"]

        for ch in non_temp_channels:
            h_ch_readings = [r for r in healthy_stream if r.channel == ch]
            o_ch_readings = [r for r in overheating_stream if r.channel == ch]

            self.assertEqual(len(h_ch_readings), 30)
            self.assertEqual(len(o_ch_readings), 30)

            for step in range(30):
                self.assertEqual(
                    o_ch_readings[step].value,
                    h_ch_readings[step].value,
                    f"Step {step} channel {ch} must be identical to healthy run",
                )
                self.assertEqual(o_ch_readings[step].event_id, h_ch_readings[step].event_id)
                self.assertEqual(o_ch_readings[step].observed_at, h_ch_readings[step].observed_at)

    def test_fault_label_and_onset_metadata_kept_outside_telemetry_payload(self) -> None:
        """Fault label 'FLT-001' and onset metadata stay strictly outside ReplayReading payloads."""
        generator = OverheatingScenarioGenerator(
            OverheatingScenarioConfig(
                start_time=self.start_time,
                duration_seconds=self.duration,
                reporting_interval_seconds=self.interval,
                seed=self.seed,
                onset_seconds=self.onset_seconds,
                temperature_rise=self.temperature_rise,
            )
        )

        stream = generator.generate()
        forbidden = ["flt-001", "flt001", "overheating", "fault", "onset"]

        for r in stream:
            for f in forbidden:
                self.assertNotIn(f, r.event_id.lower())
                self.assertNotIn(f, r.channel.lower())
                self.assertNotIn(f, r.unit.lower())

            self.assertFalse(hasattr(r, "scenario"))
            self.assertFalse(hasattr(r, "label"))
            self.assertFalse(hasattr(r, "onset"))

        # In contrast, generate_episode packages evaluator-side metadata cleanly
        episode = generator.generate_episode()
        self.assertEqual(episode.scenario_id, "FLT-001")
        self.assertEqual(episode.scenario_name, "Overheating")
        self.assertEqual(episode.onset_seconds, 10.0)
        self.assertEqual(len(episode.readings), 120)

    def test_invalid_overheating_configuration_raises_value_error(self) -> None:
        """Negative onset, onset > duration, or non-positive temperature rise raises ValueError."""
        with self.assertRaises(ValueError):
            OverheatingScenarioConfig(
                start_time=self.start_time,
                duration_seconds=30.0,
                onset_seconds=-1.0,
            )

        with self.assertRaises(ValueError):
            OverheatingScenarioConfig(
                start_time=self.start_time,
                duration_seconds=30.0,
                onset_seconds=35.0,  # exceeds duration
            )

        with self.assertRaises(ValueError):
            OverheatingScenarioConfig(
                start_time=self.start_time,
                duration_seconds=30.0,
                temperature_rise=0.0,
            )

    def test_onset_producing_no_temperature_rise_is_rejected(self) -> None:
        """Reject any FLT-001 configuration where no emitted temperature reading exceeds the paired healthy baseline."""
        # 4-second run, 1-second interval, 3.5-second onset
        # Emitted steps are at t = 0s, 1s, 2s, 3s; all occur before onset (3.5s)
        config_no_rise = OverheatingScenarioConfig(
            start_time="2026-11-24T16:00:00Z",
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=3.5,
            temperature_rise=25.0,
        )
        generator_no_rise = OverheatingScenarioGenerator(config_no_rise)

        with self.assertRaises(ValueError) as ctx:
            generator_no_rise.generate()
        self.assertIn("no temperature reading above", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            generator_no_rise.generate_episode()
        self.assertIn("no temperature reading above", str(ctx.exception))

        # Also verify that an onset early enough to produce a measurable rise still works
        config_valid_rise = OverheatingScenarioConfig(
            start_time="2026-11-24T16:00:00Z",
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=2.0,
            temperature_rise=25.0,
        )
        generator_valid_rise = OverheatingScenarioGenerator(config_valid_rise)
        episode = generator_valid_rise.generate_episode()
        self.assertIsNotNone(episode)
        self.assertEqual(len(episode.readings), 16)  # 4 steps * 4 channels

        # Step at t = 3.0s has elevated temperature
        overheating_temps = [r.value for r in episode.readings if r.channel == "temperature"]
        healthy_temps = [
            r.value
            for r in generate_healthy_stream("2026-11-24T16:00:00Z", 4.0, 1.0, seed=42)
            if r.channel == "temperature"
        ]
        self.assertEqual(overheating_temps[0], healthy_temps[0])
        self.assertEqual(overheating_temps[1], healthy_temps[1])
        self.assertEqual(overheating_temps[2], healthy_temps[2])
        self.assertGreater(overheating_temps[3], healthy_temps[3])

    def test_replay_isolation_from_live_twin(self) -> None:
        """Ingesting overheating stream into replay scope leaves live twin state completely untouched."""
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

        # Generate a 20s overheating stream starting at 16:05:00Z with onset at 10.0s
        overheating_stream = generate_overheating_stream(
            start_time="2026-11-24T16:05:00Z",
            duration_seconds=20.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=10.0,
            temperature_rise=25.0,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(overheating_stream), 80)

        # Ingest entire overheating stream into replay scope 'replay-flt001'
        replay_scope = "replay-flt001"
        ingested = fixture.replay_stream(
            readings=overheating_stream,
            run_scope=replay_scope,
            credential=cred,
        )
        self.assertEqual(len(ingested), 80)

        # 1. VERIFY LIVE STATE IS UNTOUCHED
        live_twin = app.get_twin_state(machine_id, session_token=session.session_token, run_scope="live")
        self.assertEqual(live_twin.channels["temperature"].value, 62.0)
        self.assertEqual(live_twin.channels["temperature"].observed_at, t0)
        self.assertEqual(live_twin.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin.channels["vibration"].value, 2.3)
        self.assertEqual(live_twin.channels["current"].value, 9.1)

        # Verify live HTTP response is untouched
        http_resp = http_client.get(
            f"/v1/machines/{machine_id}/twin",
            headers={"Authorization": f"Bearer {session.session_token}"},
        )
        self.assertEqual(http_resp.status_code, 200)
        http_channels = http_resp.json()["channels"]
        self.assertEqual(http_channels["temperature"]["value"], 62.0)
        self.assertEqual(http_channels["rpm"]["value"], 1750.0)

        # 2. VERIFY REPLAY STATE REFLECTS OVERHEATING
        replay_twin = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope=replay_scope
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        # Replay temperature has elevated from ~62°C to ~87°C
        self.assertGreater(replay_twin.channels["temperature"].value, 80.0)
        self.assertEqual(replay_twin.channels["temperature"].observed_at, "2026-11-24T16:05:19Z")


if __name__ == "__main__":
    unittest.main()
