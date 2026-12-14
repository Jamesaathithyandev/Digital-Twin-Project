"""Unit tests for FLT-002 mechanical overload scenario generator and replay isolation.

CDT Stage 04 · Checkpoint 04D (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy generator.
- Configurable overload onset that increases current and temperature, with optional RPM reduction.
- Readings at and before onset remain 100% identical to the healthy baseline.
- Vibration remains completely unchanged for this scenario.
- Fault labels and onset metadata remain strictly outside telemetry payloads and event IDs.
- Tests affected channels against paired healthy run.
- Tests rejection of configurations producing no measurable overload.
- Tests replay isolation leaving live twin unchanged.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from typing import Dict, Optional

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation.generator import generate_healthy_stream
from digital_twin.features.simulation.overload import (
    MechanicalOverloadScenarioConfig,
    MechanicalOverloadScenarioGenerator,
    generate_mechanical_overload_stream,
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


class TestMechanicalOverloadScenarioGenerator(unittest.TestCase):
    """Test suite for FLT-002 mechanical overload scenario generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.duration = 30.0
        self.interval = 1.0
        self.seed = 42
        self.onset_seconds = 10.0
        self.current_rise = 4.5
        self.temperature_rise = 18.0
        self.rpm_drop = 85.0
        self.source_id = "sensor-sim-01"
        self.machine_id = "machine-lathe-01"

    def test_readings_at_and_before_onset_match_healthy_run_identically(self) -> None:
        """At and before onset, all readings across all four channels match the healthy run with the same seed 100%."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        overload_stream = generate_mechanical_overload_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            current_rise=self.current_rise,
            temperature_rise=self.temperature_rise,
            rpm_drop=self.rpm_drop,
            source_id=self.source_id,
            machine_id=self.machine_id,
        )

        self.assertEqual(len(healthy_stream), len(overload_stream))
        self.assertEqual(len(overload_stream), 120)  # 30 steps * 4 channels

        # Check steps k = 0 through 10 (elapsed <= 10.0s, 11 steps * 4 channels = 44 readings)
        for k in range(11):
            elapsed = k * self.interval
            self.assertLessEqual(elapsed, self.onset_seconds)
            for ch_idx in range(4):
                idx = k * 4 + ch_idx
                r_h = healthy_stream[idx]
                r_o = overload_stream[idx]
                self.assertEqual(r_o.channel, r_h.channel)
                self.assertEqual(
                    r_o.value,
                    r_h.value,
                    f"Step {k} channel {r_o.channel} at/before onset must match healthy baseline",
                )
                self.assertEqual(r_o.unit, r_h.unit)
                self.assertEqual(r_o.observed_at, r_h.observed_at)
                self.assertEqual(r_o.event_id, r_h.event_id)

    def test_affected_channels_post_onset_increase_current_and_temperature_and_reduce_rpm(
        self,
    ) -> None:
        """After onset, current and temperature increase above healthy baseline and RPM is reduced."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
        )

        overload_stream = generate_mechanical_overload_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            current_rise=self.current_rise,
            temperature_rise=self.temperature_rise,
            rpm_drop=self.rpm_drop,
        )

        h_curr = [r.value for r in healthy_stream if r.channel == "current"]
        o_curr = [r.value for r in overload_stream if r.channel == "current"]

        h_temp = [r.value for r in healthy_stream if r.channel == "temperature"]
        o_temp = [r.value for r in overload_stream if r.channel == "temperature"]

        h_rpm = [r.value for r in healthy_stream if r.channel == "rpm"]
        o_rpm = [r.value for r in overload_stream if r.channel == "rpm"]

        # Steps k = 11 to 29 (elapsed 11.0s to 29.0s)
        for k in range(11, 30):
            elapsed = k * self.interval
            self.assertGreater(elapsed, self.onset_seconds)

            # 1. Current increases
            self.assertGreater(
                o_curr[k],
                h_curr[k],
                f"Step {k} current must exceed healthy baseline",
            )
            # Current rise is significant (overload draw)
            self.assertGreaterEqual(round(o_curr[k] - h_curr[k], 2), 3.0)

            # 2. Temperature increases
            self.assertGreater(
                o_temp[k],
                h_temp[k],
                f"Step {k} temperature must exceed healthy baseline",
            )

            # 3. RPM decreases
            self.assertLess(
                o_rpm[k],
                h_rpm[k],
                f"Step {k} RPM must be lower than healthy baseline under mechanical overload",
            )
            self.assertGreaterEqual(round(h_rpm[k] - o_rpm[k], 1), 60.0)

    def test_optional_rpm_reduction_can_be_zero(self) -> None:
        """When rpm_drop is 0.0, RPM remains 100% identical to healthy baseline across the entire run."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
        )

        overload_stream_no_rpm_drop = generate_mechanical_overload_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            current_rise=self.current_rise,
            temperature_rise=self.temperature_rise,
            rpm_drop=0.0,  # Zero RPM drop
        )

        h_rpm = [r for r in healthy_stream if r.channel == "rpm"]
        o_rpm = [r for r in overload_stream_no_rpm_drop if r.channel == "rpm"]

        # Every RPM reading across all 30 steps must be identical
        for step in range(30):
            self.assertEqual(o_rpm[step].value, h_rpm[step].value)
            self.assertEqual(o_rpm[step].event_id, h_rpm[step].event_id)

        # But current and temperature still elevate after onset
        h_curr = [r.value for r in healthy_stream if r.channel == "current"]
        o_curr = [r.value for r in overload_stream_no_rpm_drop if r.channel == "current"]
        self.assertGreater(o_curr[-1], h_curr[-1])

    def test_vibration_remains_completely_unchanged_across_entire_run(self) -> None:
        """Vibration RMS is completely unchanged across the entire run for FLT-002."""
        healthy_stream = generate_healthy_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
        )

        overload_stream = generate_mechanical_overload_stream(
            start_time=self.start_time,
            duration_seconds=self.duration,
            reporting_interval_seconds=self.interval,
            seed=self.seed,
            onset_seconds=self.onset_seconds,
            current_rise=self.current_rise,
            temperature_rise=self.temperature_rise,
            rpm_drop=self.rpm_drop,
        )

        h_vib = [r for r in healthy_stream if r.channel == "vibration"]
        o_vib = [r for r in overload_stream if r.channel == "vibration"]

        self.assertEqual(len(h_vib), 30)
        self.assertEqual(len(o_vib), 30)

        for step in range(30):
            self.assertEqual(
                o_vib[step].value,
                h_vib[step].value,
                f"Step {step} vibration must be 100% identical to healthy baseline",
            )
            self.assertEqual(o_vib[step].event_id, h_vib[step].event_id)
            self.assertEqual(o_vib[step].observed_at, h_vib[step].observed_at)
            self.assertEqual(o_vib[step].unit, "m/s²")

    def test_fault_label_and_onset_metadata_kept_outside_telemetry_payload(self) -> None:
        """Fault label 'FLT-002' and onset metadata stay strictly outside ReplayReading payloads."""
        generator = MechanicalOverloadScenarioGenerator(
            MechanicalOverloadScenarioConfig(
                start_time=self.start_time,
                duration_seconds=self.duration,
                reporting_interval_seconds=self.interval,
                seed=self.seed,
                onset_seconds=self.onset_seconds,
                current_rise=self.current_rise,
                temperature_rise=self.temperature_rise,
                rpm_drop=self.rpm_drop,
            )
        )

        stream = generator.generate()
        forbidden = ["flt-002", "flt002", "overload", "mechanical", "fault", "onset"]

        for r in stream:
            for f in forbidden:
                self.assertNotIn(f, r.event_id.lower())
                self.assertNotIn(f, r.channel.lower())
                self.assertNotIn(f, r.unit.lower())

            self.assertFalse(hasattr(r, "scenario"))
            self.assertFalse(hasattr(r, "label"))
            self.assertFalse(hasattr(r, "onset"))

        # Evaluator container packages metadata separately
        episode = generator.generate_episode()
        self.assertEqual(episode.scenario_id, "FLT-002")
        self.assertEqual(episode.scenario_name, "Mechanical Overload")
        self.assertEqual(episode.onset_seconds, 10.0)
        self.assertEqual(len(episode.readings), 120)

    def test_reject_configuration_producing_no_measurable_overload(self) -> None:
        """Reject configurations that produce no measurable overload in emitted samples with ValueError."""
        # 4-second run, 1-second interval, 3.5-second onset (samples at 0s, 1s, 2s, 3s; all before 3.5s)
        config_no_overload = MechanicalOverloadScenarioConfig(
            start_time="2026-11-24T16:00:00Z",
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=3.5,
            current_rise=4.5,
            temperature_rise=18.0,
        )
        gen_no_overload = MechanicalOverloadScenarioGenerator(config_no_overload)

        with self.assertRaises(ValueError) as ctx:
            gen_no_overload.generate()
        self.assertIn("no measurable overload", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            gen_no_overload.generate_episode()
        self.assertIn("no measurable overload", str(ctx.exception))

        # Onset early enough (2.0s) produces measurable overload at t=3.0s
        config_valid = MechanicalOverloadScenarioConfig(
            start_time="2026-11-24T16:00:00Z",
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=2.0,
            current_rise=4.5,
            temperature_rise=18.0,
        )
        gen_valid = MechanicalOverloadScenarioGenerator(config_valid)
        episode = gen_valid.generate_episode()
        self.assertEqual(len(episode.readings), 16)

    def test_invalid_overload_configuration_raises_value_error(self) -> None:
        """Negative onset, onset > duration, negative current_rise, or negative rpm_drop raises ValueError."""
        with self.assertRaises(ValueError):
            MechanicalOverloadScenarioConfig(
                start_time=self.start_time, duration_seconds=30.0, onset_seconds=-1.0
            )

        with self.assertRaises(ValueError):
            MechanicalOverloadScenarioConfig(
                start_time=self.start_time, duration_seconds=30.0, onset_seconds=35.0
            )

        with self.assertRaises(ValueError):
            MechanicalOverloadScenarioConfig(
                start_time=self.start_time, duration_seconds=30.0, current_rise=0.0
            )

        with self.assertRaises(ValueError):
            MechanicalOverloadScenarioConfig(
                start_time=self.start_time, duration_seconds=30.0, temperature_rise=0.0
            )

        with self.assertRaises(ValueError):
            MechanicalOverloadScenarioConfig(
                start_time=self.start_time, duration_seconds=30.0, rpm_drop=-10.0
            )

    def test_replay_isolation_from_live_twin(self) -> None:
        """Ingesting mechanical overload stream into replay scope leaves live twin state completely untouched."""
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

        # Generate a 20s mechanical overload stream starting at 16:05:00Z with onset at 10.0s
        overload_stream = generate_mechanical_overload_stream(
            start_time="2026-11-24T16:05:00Z",
            duration_seconds=20.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=10.0,
            current_rise=4.5,
            temperature_rise=18.0,
            rpm_drop=85.0,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(overload_stream), 80)

        # Ingest entire overload stream into replay scope 'replay-flt002'
        replay_scope = "replay-flt002"
        ingested = fixture.replay_stream(
            readings=overload_stream,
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
        self.assertEqual(live_twin.channels["current"].observed_at, t0)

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

        # 2. VERIFY REPLAY STATE REFLECTS OVERLOAD
        replay_twin = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope=replay_scope
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        # Replay current elevated from ~9.1A to ~13.6A
        self.assertGreater(replay_twin.channels["current"].value, 13.0)
        # Replay temperature elevated from ~62°C to ~80°C
        self.assertGreater(replay_twin.channels["temperature"].value, 78.0)
        # Replay RPM reduced from ~1750 to ~1665
        self.assertLess(replay_twin.channels["rpm"].value, 1680.0)
        # Replay vibration remains normal
        self.assertLess(replay_twin.channels["vibration"].value, 3.0)


if __name__ == "__main__":
    unittest.main()
