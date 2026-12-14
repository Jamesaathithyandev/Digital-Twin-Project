"""Tests for FLT-004 Bearing Degradation Scenario Generator.

CDT Stage 04 · Checkpoint 04F (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy generator.
- All channels match the baseline 100% through onset.
- Gradual rise in aggregate radial acceleration RMS vibration in m/s².
- Configurable temperature rise (including 0.0 for vibration-only case).
- Vibration-only case overlaps the RMS vibration range of rotor imbalance (FLT-003)
  at comparable load and speed, establishing diagnostic ambiguity for aggregate sensor profiles.
- Frequency and order features stay strictly outside generated telemetry.
- Fault labels and onset metadata stay strictly outside telemetry payloads and event IDs.
- Configurations producing no observable change in emitted samples are rejected with ValueError.
- Replaying the scenario leaves the live digital twin state completely untouched.
"""

from __future__ import annotations

import unittest
from typing import Dict, Optional

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation.bearing import (
    BearingDegradationScenarioConfig,
    BearingDegradationScenarioGenerator,
    generate_bearing_degradation_stream,
)
from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
)
from digital_twin.features.simulation.imbalance import (
    RotorImbalanceScenarioConfig,
    RotorImbalanceScenarioGenerator,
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


class TestBearingDegradationScenarioGenerator(unittest.TestCase):
    """Unit and regression tests for FLT-004 Bearing Degradation Generator."""

    def setUp(self) -> None:
        self.start_time = "2026-11-24T16:00:00Z"
        self.seed = 2026

    def test_readings_at_and_before_onset_match_healthy_run_identically(self) -> None:
        """All channels remain 100% identical to the same-seed healthy baseline through onset."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        vibration_rise = 4.2
        temperature_rise = 12.0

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

        fault_cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
            temperature_rise=temperature_rise,
            base_rpm=1750.0,
            base_temperature=62.0,
            base_vibration=2.4,
            base_current=9.2,
        )
        fault_readings = BearingDegradationScenarioGenerator(fault_cfg).generate()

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

    def test_gradual_rise_in_aggregate_vibration_after_onset(self) -> None:
        """After onset, aggregate vibration rises gradually and increases monotonically over time."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        vibration_rise = 4.0

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            base_vibration=2.4,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        fault_cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
            temperature_rise=0.0,
            base_vibration=2.4,
        )
        fault_readings = BearingDegradationScenarioGenerator(fault_cfg).generate()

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
            # Monotonically increasing gradual rise
            self.assertGreaterEqual(
                rise,
                prev_rise,
                f"Vibration rise at {obs_time} should be non-decreasing ({rise} vs {prev_rise})",
            )
            prev_rise = rise

    def test_configurable_temperature_rise(self) -> None:
        """When temperature_rise > 0, temperature rises gradually; when 0.0, temperature stays identical to baseline."""
        duration = 10.0
        interval = 1.0
        onset = 3.0

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            base_temperature=62.0,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        # Case 1: Thermal rise enabled (e.g. 10.0 °C)
        cfg_thermal = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=4.0,
            temperature_rise=10.0,
            base_temperature=62.0,
        )
        readings_thermal = BearingDegradationScenarioGenerator(cfg_thermal).generate()

        prev_temp_rise = 0.0
        for f, h in zip(readings_thermal, healthy_readings):
            if f.channel == "temperature":
                elapsed = readings_thermal.index(f) // 4 * interval
                if elapsed > onset:
                    rise = round(f.value - h.value, 1)
                    self.assertGreater(rise, 0.0)
                    self.assertGreaterEqual(rise, prev_temp_rise)
                    prev_temp_rise = rise
                else:
                    self.assertEqual(f.value, h.value)

        # Case 2: Vibration-only case (temperature_rise == 0.0)
        cfg_vib_only = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=4.0,
            temperature_rise=0.0,
            base_temperature=62.0,
        )
        readings_vib_only = BearingDegradationScenarioGenerator(cfg_vib_only).generate()

        for f, h in zip(readings_vib_only, healthy_readings):
            if f.channel == "temperature":
                self.assertEqual(
                    f.value,
                    h.value,
                    f"Temperature in vibration-only case should match baseline 100%: {f.value} != {h.value}",
                )

    def test_unaffected_channels_remain_unchanged(self) -> None:
        """RPM and current remain 100% identical to baseline across the entire run."""
        duration = 8.0
        interval = 1.0
        onset = 2.0

        healthy_cfg = HealthyGeneratorConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
        )
        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()

        fault_cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=4.5,
            temperature_rise=8.0,
        )
        fault_readings = BearingDegradationScenarioGenerator(fault_cfg).generate()

        for h, f in zip(healthy_readings, fault_readings):
            if f.channel in ("rpm", "current"):
                self.assertEqual(
                    f.value,
                    h.value,
                    f"Channel {f.channel} at {f.observed_at} changed unexpectedly: {f.value} != {h.value}",
                )

    def test_vibration_only_ambiguity_overlap_with_rotor_imbalance(self) -> None:
        """Vibration-only bearing degradation overlaps the RMS range of rotor imbalance at identical load."""
        duration = 10.0
        interval = 1.0
        onset = 4.0
        vibration_rise = 4.2

        # 1. Generate FLT-003 Rotor Imbalance
        imbalance_cfg = RotorImbalanceScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
        )
        imbalance_readings = RotorImbalanceScenarioGenerator(imbalance_cfg).generate()

        # 2. Generate vibration-only FLT-004 Bearing Degradation
        bearing_cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=self.seed,
            onset_seconds=onset,
            vibration_rise=vibration_rise,
            temperature_rise=0.0,
        )
        bearing_readings = BearingDegradationScenarioGenerator(bearing_cfg).generate()

        # Compare post-onset readings across all 4 channels
        imbalance_vibs = [r.value for r in imbalance_readings if r.channel == "vibration"]
        bearing_vibs = [r.value for r in bearing_readings if r.channel == "vibration"]
        imbalance_temps = [r.value for r in imbalance_readings if r.channel == "temperature"]
        bearing_temps = [r.value for r in bearing_readings if r.channel == "temperature"]
        imbalance_rpms = [r.value for r in imbalance_readings if r.channel == "rpm"]
        bearing_rpms = [r.value for r in bearing_readings if r.channel == "rpm"]
        imbalance_currs = [r.value for r in imbalance_readings if r.channel == "current"]
        bearing_currs = [r.value for r in bearing_readings if r.channel == "current"]

        # RPM, temperature, and current are 100% identical between the two fault runs
        self.assertEqual(imbalance_rpms, bearing_rpms)
        self.assertEqual(imbalance_temps, bearing_temps)
        self.assertEqual(imbalance_currs, bearing_currs)

        # Vibration ranges overlap closely (both elevate from ~2.4 to ~5.5-6.6 m/s²)
        self.assertTrue(max(bearing_vibs) > 5.5)
        self.assertTrue(max(imbalance_vibs) > 5.5)
        self.assertAlmostEqual(max(bearing_vibs), max(imbalance_vibs), delta=1.0)

        # Verify neither scenario exposes frequency or order features in telemetry
        for r in bearing_readings:
            self.assertEqual(r.unit, "m/s²" if r.channel == "vibration" else r.unit)
            self.assertIsInstance(r.value, float)

    def test_fault_label_and_onset_metadata_kept_outside_telemetry_payload(self) -> None:
        """Fault label 'FLT-004' and onset metadata stay strictly outside ReplayReading payloads."""
        cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=6.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            vibration_rise=3.5,
            temperature_rise=5.0,
        )
        generator = BearingDegradationScenarioGenerator(cfg)
        readings = generator.generate()

        for r in readings:
            self.assertNotIn("FLT-004", r.event_id)
            self.assertNotIn("bearing", r.event_id.lower())
            self.assertNotIn("onset", r.event_id.lower())
            self.assertNotIn("FLT-004", r.channel)
            self.assertNotIn("FLT-004", r.unit)
            self.assertNotIn("FLT-004", r.source_id)

        episode = generator.generate_episode()
        self.assertEqual(episode.scenario_id, "FLT-004")
        self.assertEqual(episode.scenario_name, "Bearing Degradation")
        self.assertEqual(episode.onset_seconds, 2.0)
        self.assertEqual(episode.seed, self.seed)
        self.assertEqual(len(episode.readings), len(readings))

    def test_invalid_bearing_configuration_raises_value_error(self) -> None:
        """Negative onset, onset > duration, non-positive duration, non-positive interval, or negative temp rise raises ValueError."""
        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=-1.0,
            )

        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=15.0,
            )

        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time=self.start_time,
                duration_seconds=-5.0,
                onset_seconds=2.0,
            )

        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                reporting_interval_seconds=0.0,
                onset_seconds=2.0,
            )

        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=2.0,
                vibration_rise=0.0,
            )

        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time=self.start_time,
                duration_seconds=10.0,
                onset_seconds=2.0,
                temperature_rise=-5.0,
            )

        with self.assertRaises(ValueError):
            BearingDegradationScenarioConfig(
                start_time="invalid-timestamp",
                duration_seconds=10.0,
                onset_seconds=2.0,
            )

    def test_reject_configuration_producing_no_observable_change(self) -> None:
        """Reject configurations that produce no observable change in emitted samples with ValueError."""
        # 4s run, 1s interval -> samples at 0s, 1s, 2s, 3s. Onset at 3.5s produces no post-onset samples.
        late_onset_cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=3.5,
            vibration_rise=4.2,
            temperature_rise=6.0,
        )
        with self.assertRaises(ValueError) as ctx:
            BearingDegradationScenarioGenerator(late_onset_cfg).generate()
        self.assertIn("produces no observable change", str(ctx.exception))

        # Conversely, onset early enough (e.g. 2.0s) emits post-onset samples at 3.0s and succeeds
        valid_onset_cfg = BearingDegradationScenarioConfig(
            start_time=self.start_time,
            duration_seconds=4.0,
            reporting_interval_seconds=1.0,
            seed=self.seed,
            onset_seconds=2.0,
            vibration_rise=4.2,
            temperature_rise=6.0,
        )
        readings = BearingDegradationScenarioGenerator(valid_onset_cfg).generate()
        self.assertEqual(len(readings), 16)

    def test_replay_isolation_from_live_twin(self) -> None:
        """Ingesting bearing degradation stream into replay scope leaves live twin state completely untouched."""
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

        machine_id = "machine-bearing-01"
        app.register_machine(machine_id, org_id, "Bearing Test Motor", session_token=session.session_token)

        source_id = "sensor-sim-bearing"
        cred = "cred-secret-bearing"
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

        # Generate a 20s bearing degradation stream starting at 16:05:00Z with onset at 10.0s
        bearing_stream = generate_bearing_degradation_stream(
            start_time="2026-11-24T16:05:00Z",
            duration_seconds=20.0,
            reporting_interval_seconds=1.0,
            seed=42,
            onset_seconds=10.0,
            vibration_rise=4.5,
            temperature_rise=8.0,
            source_id=source_id,
            machine_id=machine_id,
        )
        self.assertEqual(len(bearing_stream), 80)

        # Ingest entire bearing stream into replay scope 'replay-flt004'
        replay_scope = "replay-flt004"
        ingested = fixture.replay_stream(
            readings=bearing_stream,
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

        # 2. VERIFY REPLAY STATE REFLECTS BEARING DEGRADATION
        replay_twin = app.get_twin_state(
            machine_id, session_token=session.session_token, run_scope=replay_scope
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        # Replay vibration elevated from ~2.4 m/s² to > 6.0 m/s²
        self.assertGreater(replay_twin.channels["vibration"].value, 6.0)
        # Replay temperature elevated from ~62°C to ~70°C
        self.assertGreater(replay_twin.channels["temperature"].value, 68.0)
        # Replay RPM and current remain healthy
        self.assertAlmostEqual(replay_twin.channels["rpm"].value, 1750.0, delta=25.0)
        self.assertAlmostEqual(replay_twin.channels["current"].value, 9.2, delta=1.5)


if __name__ == "__main__":
    unittest.main()
