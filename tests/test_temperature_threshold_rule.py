"""Tests for Versioned Temperature Threshold Rule.

CDT Stage 05 · Checkpoint 05A (Document 010 §4.1 & Document 032 Stage 05):
- Versioned simulated temperature threshold rule under features/anomaly_detection/.
- Applies to stored Celsius observations selected by an immutable evidence window.
- Alerts strictly when a reading exceeds the configured limit (measured_value > threshold).
- Records triggering observation reference, measured value, threshold, window bounds, and rule version.
- Reports insufficient data when the window contains zero eligible temperature readings (empty or non-temperature).
- Tests values below, equal to, and above threshold, plus empty window.
- Compares paired healthy and FLT-001 replays using a documented synthetic threshold.
- Replay and live twin isolation maintained.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.rules import (
    TemperatureThresholdRule,
    ThresholdStatus,
)
from digital_twin.features.simulation.generator import generate_healthy_stream
from digital_twin.features.simulation.overheating import generate_overheating_stream
from digital_twin.features.simulation.replay import ControlledReplayFixture
from digital_twin.features.telemetry.service import Observation
from digital_twin.features.twins.service import EvidenceWindow, ObservationReference


class TestTemperatureThresholdRule(unittest.TestCase):
    """Unit and integration test suite for TemperatureThresholdRule."""

    def setUp(self) -> None:
        self.machine_id = "machine-test-01"
        self.source_id = "sensor-sim-01"
        self.run_scope = "live"
        self.rule = TemperatureThresholdRule(
            threshold_celsius=75.0,
            rule_id="RULE-SIM-TEMP-001",
            version="1.0.0",
        )

    def _create_observation(
        self,
        event_id: str,
        value: float,
        unit: str = "°C",
        channel: str = "temperature",
        observed_at: str = "2026-11-24T16:00:01Z",
        received_at: str = "2026-11-24T16:00:01.050Z",
        run_scope: str = "live",
    ) -> Observation:
        return Observation(
            event_id=event_id,
            source_id=self.source_id,
            machine_id=self.machine_id,
            channel=channel,
            value=value,
            unit=unit,
            observed_at=observed_at,
            received_at=received_at,
            provenance="simulated",
            run_scope=run_scope,
            profile_version="1.0.0",
        )

    def _create_window(
        self,
        references: tuple[ObservationReference, ...],
        start_time: str = "2026-11-24T16:00:00Z",
        end_time: str = "2026-11-24T16:00:10Z",
        cutoff_time: str = "2026-11-24T16:00:10Z",
        channel: str = "temperature",
        run_scope: str = "live",
    ) -> EvidenceWindow:
        return EvidenceWindow(
            machine_id=self.machine_id,
            run_scope=run_scope,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            references=references,
            source_provenance="simulated",
            profile_version="1.0.0",
            channel=channel,
        )

    def test_value_strictly_below_threshold_produces_normal_status(self) -> None:
        """When measured temperature is strictly below threshold, status is normal and no alert is triggered."""
        obs = self._create_observation("evt-001", value=65.0)
        ref = ObservationReference(
            source_id=obs.source_id,
            run_scope=obs.run_scope,
            event_id=obs.event_id,
            provenance=obs.provenance,
            profile_version=obs.profile_version,
        )
        window = self._create_window((ref,))

        result = self.rule.evaluate(window, [obs])

        self.assertEqual(result.status, ThresholdStatus.NORMAL.value)
        self.assertTrue(result.is_normal)
        self.assertFalse(result.is_alert)
        self.assertFalse(result.is_insufficient_data)
        self.assertIsNone(result.alert)
        self.assertIsNone(result.triggering_reference)
        self.assertEqual(result.threshold, 75.0)
        self.assertEqual(result.eligible_readings_count, 1)
        self.assertEqual(result.window_bounds, (window.start_time, window.end_time))
        self.assertEqual(result.rule_version, "1.0.0")

    def test_value_exactly_equal_to_threshold_produces_normal_status(self) -> None:
        """When measured temperature is exactly equal to threshold, no alert is triggered (rule triggers strictly above)."""
        obs = self._create_observation("evt-002", value=75.0)
        ref = ObservationReference(
            source_id=obs.source_id,
            run_scope=obs.run_scope,
            event_id=obs.event_id,
            provenance=obs.provenance,
            profile_version=obs.profile_version,
        )
        window = self._create_window((ref,))

        result = self.rule.evaluate(window, [obs])

        self.assertEqual(result.status, ThresholdStatus.NORMAL.value)
        self.assertTrue(result.is_normal)
        self.assertFalse(result.is_alert)
        self.assertIsNone(result.alert)
        self.assertEqual(result.eligible_readings_count, 1)

    def test_value_strictly_above_threshold_triggers_alert(self) -> None:
        """When measured temperature is strictly above threshold, an alert is triggered with all required metadata recorded."""
        obs = self._create_observation("evt-003", value=78.5, observed_at="2026-11-24T16:00:05Z")
        ref = ObservationReference(
            source_id=obs.source_id,
            run_scope=obs.run_scope,
            event_id=obs.event_id,
            provenance=obs.provenance,
            profile_version=obs.profile_version,
        )
        window = self._create_window((ref,))

        result = self.rule.evaluate(window, [obs])

        self.assertEqual(result.status, ThresholdStatus.ALERT.value)
        self.assertTrue(result.is_alert)
        self.assertFalse(result.is_normal)
        self.assertFalse(result.is_insufficient_data)

        # Verify all recorded alert attributes mandated by Checkpoint 05A
        self.assertIsNotNone(result.alert)
        self.assertEqual(result.measured_value, 78.5)
        self.assertEqual(result.threshold, 75.0)
        self.assertEqual(result.window_bounds, (window.start_time, window.end_time))
        self.assertEqual(result.rule_version, "1.0.0")
        self.assertEqual(result.rule_id, "RULE-SIM-TEMP-001")
        self.assertEqual(result.triggering_reference, ref)
        self.assertEqual(result.observed_at, "2026-11-24T16:00:05Z")
        self.assertEqual(result.eligible_readings_count, 1)

    def test_empty_window_reports_insufficient_data(self) -> None:
        """An empty evidence window (zero references) reports insufficient data."""
        window = self._create_window(references=())
        result = self.rule.evaluate(window, [])

        self.assertEqual(result.status, ThresholdStatus.INSUFFICIENT_DATA.value)
        self.assertTrue(result.is_insufficient_data)
        self.assertFalse(result.is_alert)
        self.assertFalse(result.is_normal)
        self.assertIsNone(result.alert)
        self.assertIsNone(result.triggering_reference)
        self.assertEqual(result.eligible_readings_count, 0)
        self.assertEqual(result.threshold, 75.0)
        self.assertEqual(result.window_bounds, (window.start_time, window.end_time))
        self.assertEqual(result.rule_version, "1.0.0")
        self.assertIn("No eligible temperature readings", result.reason or "")

    def test_window_with_no_temperature_readings_reports_insufficient_data(self) -> None:
        """An evidence window containing only non-temperature observations reports insufficient data."""
        obs_rpm = self._create_observation("evt-rpm-1", value=1750.0, unit="RPM", channel="rpm")
        ref_rpm = ObservationReference(
            source_id=obs_rpm.source_id,
            run_scope=obs_rpm.run_scope,
            event_id=obs_rpm.event_id,
            provenance=obs_rpm.provenance,
            profile_version=obs_rpm.profile_version,
        )
        window = self._create_window((ref_rpm,), channel="rpm")

        result = self.rule.evaluate(window, [obs_rpm])

        self.assertEqual(result.status, ThresholdStatus.INSUFFICIENT_DATA.value)
        self.assertTrue(result.is_insufficient_data)
        self.assertEqual(result.eligible_readings_count, 0)

    def test_first_exceeding_observation_recorded_as_triggering_reference(self) -> None:
        """When multiple observations exceed the threshold, the first exceeding observation is recorded as triggering."""
        obs1 = self._create_observation("evt-t1", value=62.0, observed_at="2026-11-24T16:00:01Z")
        obs2 = self._create_observation("evt-t2", value=76.2, observed_at="2026-11-24T16:00:02Z")
        obs3 = self._create_observation("evt-t3", value=82.0, observed_at="2026-11-24T16:00:03Z")

        ref1 = ObservationReference(obs1.source_id, obs1.run_scope, obs1.event_id, obs1.provenance, obs1.profile_version)
        ref2 = ObservationReference(obs2.source_id, obs2.run_scope, obs2.event_id, obs2.provenance, obs2.profile_version)
        ref3 = ObservationReference(obs3.source_id, obs3.run_scope, obs3.event_id, obs3.provenance, obs3.profile_version)

        window = self._create_window((ref1, ref2, ref3))
        result = self.rule.evaluate(window, [obs1, obs2, obs3])

        self.assertTrue(result.is_alert)
        self.assertEqual(result.triggering_reference, ref2)
        self.assertEqual(result.measured_value, 76.2)
        self.assertEqual(result.observed_at, "2026-11-24T16:00:02Z")
        self.assertEqual(result.eligible_readings_count, 3)
        self.assertEqual(len(result.alerts), 2)  # obs2 and obs3 exceeded

    def test_paired_healthy_and_overheating_replays_using_documented_synthetic_threshold(self) -> None:
        """Compare paired healthy and FLT-001 replays using documented synthetic threshold 75.0 °C.

        Healthy baseline operates around ~62 °C (stays normal <= 75.0 °C).
        FLT-001 overheating rises to ~87 °C after onset (triggers alert > 75.0 °C).
        """
        app = DigitalTwinApp()
        fixture = ControlledReplayFixture(app)

        # Set controllable clock so ingested observations receive deterministic received_at timestamp
        reception_time = datetime(2026, 11, 24, 16, 0, 26, tzinfo=timezone.utc)
        app.set_clock(lambda: reception_time)

        # Setup organization, admin user, session, and machine
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        machine_id = "machine-thermal-01"
        app.register_machine(machine_id, org_id, "Thermal Test Motor", session_token=session.session_token)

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

        start_time = "2026-11-24T16:00:00Z"
        duration = 30.0
        interval = 1.0
        seed = 42

        # 1. Replay healthy stream into 'replay-healthy'
        healthy_stream = generate_healthy_stream(
            start_time=start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=seed,
            source_id=source_id,
            machine_id=machine_id,
        )
        fixture.replay_stream(
            readings=healthy_stream,
            run_scope="replay-healthy",
            credential=cred,
        )

        # 2. Replay FLT-001 overheating stream into 'replay-flt001' (onset at 10.0s, rise 25.0 °C)
        overheating_stream = generate_overheating_stream(
            start_time=start_time,
            duration_seconds=duration,
            reporting_interval_seconds=interval,
            seed=seed,
            onset_seconds=10.0,
            temperature_rise=25.0,
            source_id=source_id,
            machine_id=machine_id,
        )
        fixture.replay_stream(
            readings=overheating_stream,
            run_scope="replay-flt001",
            credential=cred,
        )

        # Documented synthetic threshold: 75.0 °C
        # Normal motor housing runs ~60–65 °C; overheating reaches ~87 °C
        rule = TemperatureThresholdRule(
            threshold_celsius=75.0,
            rule_id="RULE-SIM-TEMP-001",
            version="1.0.0",
        )

        # Build post-onset evidence window covering 16:00:15Z to 16:00:25Z (elapsed 15s to 25s)
        window_start = "2026-11-24T16:00:15Z"
        window_end = "2026-11-24T16:00:25Z"
        cutoff = "2026-11-24T16:00:30Z"

        # A. Evaluate Healthy Replay Window
        healthy_window = app.build_evidence_window(
            machine_id=machine_id,
            start_time=window_start,
            end_time=window_end,
            cutoff_time=cutoff,
            session_token=session.session_token,
            run_scope="replay-healthy",
            channel="temperature",
        )
        self.assertIsNotNone(healthy_window)
        self.assertEqual(len(healthy_window.references), 10)

        healthy_eval = app.evaluate_temperature_threshold(
            window=healthy_window,
            rule=rule,
            session_token=session.session_token,
        )
        self.assertIsNotNone(healthy_eval)
        self.assertEqual(healthy_eval.status, ThresholdStatus.NORMAL.value)
        self.assertTrue(healthy_eval.is_normal)
        self.assertFalse(healthy_eval.is_alert)
        self.assertIsNone(healthy_eval.alert)

        # B. Evaluate FLT-001 Overheating Replay Window
        flt_window = app.build_evidence_window(
            machine_id=machine_id,
            start_time=window_start,
            end_time=window_end,
            cutoff_time=cutoff,
            session_token=session.session_token,
            run_scope="replay-flt001",
            channel="temperature",
        )
        self.assertIsNotNone(flt_window)
        self.assertEqual(len(flt_window.references), 10)

        flt_eval = app.evaluate_temperature_threshold(
            window=flt_window,
            rule=rule,
            session_token=session.session_token,
        )
        self.assertIsNotNone(flt_eval)
        self.assertEqual(flt_eval.status, ThresholdStatus.ALERT.value)
        self.assertTrue(flt_eval.is_alert)
        self.assertFalse(flt_eval.is_normal)

        # Verify alert payload records
        self.assertGreater(flt_eval.measured_value, 75.0)
        self.assertEqual(flt_eval.threshold, 75.0)
        self.assertEqual(flt_eval.window_bounds, (window_start, window_end))
        self.assertEqual(flt_eval.rule_version, "1.0.0")
        self.assertEqual(flt_eval.rule_id, "RULE-SIM-TEMP-001")
        self.assertIsNotNone(flt_eval.triggering_reference)
        self.assertEqual(flt_eval.triggering_reference.run_scope, "replay-flt001")

    def test_tenant_authorization_enforced_on_evaluation(self) -> None:
        """Unauthorized or missing session token returns None and denies threshold evaluation."""
        app = DigitalTwinApp()
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        # Another organization
        app.register_organization("org_other", "Other Corp")
        other_user = app.register_user("other-01", "other@other.com", "Other User")
        app.set_user_credentials("other-01", "other-pass")
        app.add_user_to_organization("other-01", "org_other", role="organization_admin")
        foreign_session = app.sign_in("other-01", "other-pass", ttl_seconds=3600)

        machine_id = "machine-auth-01"
        app.register_machine(machine_id, org_id, "Auth Motor", session_token=session.session_token)

        window = EvidenceWindow(
            machine_id=machine_id,
            run_scope="live",
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:10Z",
            cutoff_time="2026-11-24T16:00:10Z",
            references=(),
            source_provenance="simulated",
            profile_version="1.0.0",
            channel="temperature",
        )

        # 1. Foreign tenant admin is denied
        foreign_eval = app.evaluate_temperature_threshold(
            window=window,
            rule=self.rule,
            session_token=foreign_session.session_token,
        )
        self.assertIsNone(foreign_eval)

        # 2. Invalid session token is denied
        invalid_eval = app.evaluate_temperature_threshold(
            window=window,
            rule=self.rule,
            session_token="invalid-token-xyz",
        )
        self.assertIsNone(invalid_eval)

        # 3. Omitted session token is denied
        omitted_eval = app.evaluate_temperature_threshold(
            window=window,
            rule=self.rule,
            session_token=None,
        )
        self.assertIsNone(omitted_eval)

    def test_omitted_session_returns_none_and_never_reads_telemetry(self) -> None:
        """When session_token is omitted (None or empty), evaluate_temperature_threshold returns None and never reads telemetry."""
        app = DigitalTwinApp()
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        machine_id = "machine-auth-01"
        app.register_machine(machine_id, org_id, "Auth Motor", session_token=session.session_token)

        window = EvidenceWindow(
            machine_id=machine_id,
            run_scope="live",
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:10Z",
            cutoff_time="2026-11-24T16:00:10Z",
            references=(),
            source_provenance="simulated",
            profile_version="1.0.0",
            channel="temperature",
        )

        read_telemetry_called = False
        original_get_observations = app.telemetry.get_observations

        def spy_get_observations(*args, **kwargs):
            nonlocal read_telemetry_called
            read_telemetry_called = True
            return original_get_observations(*args, **kwargs)

        app.telemetry.get_observations = spy_get_observations

        # 1. None session token
        res_none = app.evaluate_temperature_threshold(window, self.rule, session_token=None)
        self.assertIsNone(res_none)
        self.assertFalse(read_telemetry_called)

        # 2. Empty string session token
        res_empty = app.evaluate_temperature_threshold(window, self.rule, session_token="")
        self.assertIsNone(res_empty)
        self.assertFalse(read_telemetry_called)

    def test_authorized_window_with_foreign_machine_reference_rejected(self) -> None:
        """An authorized evidence window containing a foreign machine's reference is rejected prior to evaluation, returning None."""
        app = DigitalTwinApp()
        reception_time = datetime(2026, 11, 24, 16, 0, 5, tzinfo=timezone.utc)
        app.set_clock(lambda: reception_time)

        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        machine_a = "machine-motor-a"
        machine_b = "machine-motor-b"
        app.register_machine(machine_a, org_id, "Motor A", session_token=session.session_token)
        app.register_machine(machine_b, org_id, "Motor B", session_token=session.session_token)

        cred_a = "cred-secret-a"
        cred_b = "cred-secret-b"
        app.bind_source("sensor-a", machine_a, "simulated", ("temperature",), session.session_token, credential=cred_a)
        app.bind_source("sensor-b", machine_b, "simulated", ("temperature",), session.session_token, credential=cred_b)

        # Ingest reading for machine A and machine B
        app.ingest_reading(
            event_id="evt-a-1",
            source_id="sensor-a",
            channel="temperature",
            value=65.0,
            unit="°C",
            observed_at="2026-11-24T16:00:02Z",
            credential=cred_a,
        )
        app.ingest_reading(
            event_id="evt-b-1",
            source_id="sensor-b",
            channel="temperature",
            value=95.0,
            unit="°C",
            observed_at="2026-11-24T16:00:03Z",
            credential=cred_b,
        )

        # Build window for machine A, but inject a reference from machine B
        ref_a = ObservationReference(source_id="sensor-a", run_scope="live", event_id="evt-a-1")
        ref_b_foreign = ObservationReference(source_id="sensor-b", run_scope="live", event_id="evt-b-1")

        window_with_foreign = EvidenceWindow(
            machine_id=machine_a,
            run_scope="live",
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:10Z",
            cutoff_time="2026-11-24T16:00:10Z",
            references=(ref_a, ref_b_foreign),
            source_provenance="simulated",
            profile_version="1.0.0",
            channel="temperature",
        )

        # Evaluating with admin's session must reject the window and return None (no readings or alerts leaked)
        result = app.evaluate_temperature_threshold(window_with_foreign, self.rule, session_token=session.session_token)
        self.assertIsNone(result)

        # Also verify rule evaluator directly rejects foreign machine reference
        direct_result = self.rule.evaluate(window_with_foreign, app.telemetry.get_observations())
        self.assertIsNone(direct_result)

    def test_authorized_empty_window_reports_insufficient_data(self) -> None:
        """An authorized evidence window with zero references reports insufficient data."""
        app = DigitalTwinApp()
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        machine_id = "machine-empty-01"
        app.register_machine(machine_id, org_id, "Empty Window Motor", session_token=session.session_token)

        empty_window = EvidenceWindow(
            machine_id=machine_id,
            run_scope="live",
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:10Z",
            cutoff_time="2026-11-24T16:00:10Z",
            references=(),
            source_provenance="simulated",
            profile_version="1.0.0",
            channel="temperature",
        )

        result = app.evaluate_temperature_threshold(empty_window, self.rule, session_token=session.session_token)
        self.assertIsNotNone(result)
        self.assertEqual(result.status, ThresholdStatus.INSUFFICIENT_DATA.value)
        self.assertTrue(result.is_insufficient_data)
        self.assertFalse(result.is_alert)
        self.assertFalse(result.is_normal)
        self.assertIsNone(result.alert)
        self.assertEqual(result.eligible_readings_count, 0)
        self.assertEqual(result.threshold, 75.0)
        self.assertEqual(result.rule_version, "1.0.0")

    def test_mismatched_references_rejected_without_reading_or_alert_details(self) -> None:
        """Any reference failing resolution to stored readings for the window's machine, run scope, channel, time bounds, or receipt cutoff returns None."""
        base_obs = self._create_observation(
            event_id="evt-base",
            value=80.0,  # Exceeding value
            channel="temperature",
            observed_at="2026-11-24T16:00:05Z",
            received_at="2026-11-24T16:00:05.100Z",
            run_scope="live",
        )

        ref_base = ObservationReference(
            source_id=base_obs.source_id,
            run_scope=base_obs.run_scope,
            event_id=base_obs.event_id,
        )

        # 1. Reference not in stored observations
        unknown_ref = ObservationReference(source_id=self.source_id, run_scope="live", event_id="evt-unknown")
        window_unknown = self._create_window((unknown_ref,))
        self.assertIsNone(self.rule.evaluate(window_unknown, [base_obs]))

        # 2. Scope mismatch: window is replay, observation is live
        window_scope_mismatch = self._create_window((ref_base,), run_scope="replay-01")
        self.assertIsNone(self.rule.evaluate(window_scope_mismatch, [base_obs]))

        # 3. Channel mismatch: window channel is rpm, observation channel is temperature
        obs_rpm = self._create_observation("evt-rpm", value=1750.0, channel="rpm")
        ref_rpm = ObservationReference(source_id=obs_rpm.source_id, run_scope="live", event_id="evt-rpm")
        window_chan_mismatch = self._create_window((ref_rpm,), channel="temperature")
        self.assertIsNone(self.rule.evaluate(window_chan_mismatch, [obs_rpm]))

        # 4. Observed before start_time (start is 16:00:00Z, obs is 15:59:59Z)
        obs_early = self._create_observation("evt-early", value=80.0, observed_at="2026-11-24T15:59:59Z")
        ref_early = ObservationReference(source_id=obs_early.source_id, run_scope="live", event_id="evt-early")
        window_early = self._create_window((ref_early,), start_time="2026-11-24T16:00:00Z", end_time="2026-11-24T16:00:10Z")
        self.assertIsNone(self.rule.evaluate(window_early, [obs_early]))

        # 5. Observed at/after end_time (end is 16:00:10Z, obs is 16:00:10Z)
        obs_late = self._create_observation("evt-late", value=80.0, observed_at="2026-11-24T16:00:10Z")
        ref_late = ObservationReference(source_id=obs_late.source_id, run_scope="live", event_id="evt-late")
        window_late = self._create_window((ref_late,), start_time="2026-11-24T16:00:00Z", end_time="2026-11-24T16:00:10Z")
        self.assertIsNone(self.rule.evaluate(window_late, [obs_late]))

        # 6. Received after cutoff_time (cutoff is 16:00:10Z, received is 16:00:11Z)
        obs_cutoff = self._create_observation("evt-cutoff", value=80.0, received_at="2026-11-24T16:00:11Z")
        ref_cutoff = ObservationReference(source_id=obs_cutoff.source_id, run_scope="live", event_id="evt-cutoff")
        window_cutoff = self._create_window((ref_cutoff,), cutoff_time="2026-11-24T16:00:10Z")
        self.assertIsNone(self.rule.evaluate(window_cutoff, [obs_cutoff]))

    def test_alert_triggering_reference_preserves_stored_provenance_and_profile_metadata(self) -> None:
        """A valid observation reference with mismatched provenance and profile metadata in the supplied window results in an alert reporting the verified stored metadata."""
        stored_obs = self._create_observation(
            event_id="evt-prov-test",
            value=84.0,  # Exceeds threshold 75.0 °C
            channel="temperature",
            observed_at="2026-11-24T16:00:04Z",
            received_at="2026-11-24T16:00:04.050Z",
            run_scope="live",
        )
        self.assertEqual(stored_obs.provenance, "simulated")
        self.assertEqual(stored_obs.profile_version, "1.0.0")

        # Window reference has valid identity (source_id, run_scope, event_id)
        # but contains mismatched provenance and profile_version claims
        mismatched_window_ref = ObservationReference(
            source_id=stored_obs.source_id,
            run_scope=stored_obs.run_scope,
            event_id=stored_obs.event_id,
            provenance="untrusted_claimed_provenance",
            profile_version="9.9.9",
        )

        window = self._create_window((mismatched_window_ref,))
        result = self.rule.evaluate(window, [stored_obs])

        self.assertIsNotNone(result)
        self.assertTrue(result.is_alert)
        self.assertEqual(result.status, ThresholdStatus.ALERT.value)

        # The alert's triggering reference must be built from the verified stored observation,
        # reporting the stored metadata, NOT the window's claimed metadata
        triggering_ref = result.triggering_reference
        self.assertIsNotNone(triggering_ref)
        self.assertEqual(triggering_ref.source_id, stored_obs.source_id)
        self.assertEqual(triggering_ref.run_scope, stored_obs.run_scope)
        self.assertEqual(triggering_ref.event_id, stored_obs.event_id)
        self.assertEqual(triggering_ref.provenance, "simulated")
        self.assertEqual(triggering_ref.profile_version, "1.0.0")
        self.assertNotEqual(triggering_ref.provenance, "untrusted_claimed_provenance")
        self.assertNotEqual(triggering_ref.profile_version, "9.9.9")

        # Verify alert dataclass inside result
        self.assertIsNotNone(result.alert)
        self.assertEqual(result.alert.triggering_reference, triggering_ref)
        self.assertEqual(result.alert.triggering_reference.provenance, "simulated")
        self.assertEqual(result.alert.triggering_reference.profile_version, "1.0.0")

    def test_invalid_rule_configuration_raises_value_error(self) -> None:
        """Non-numeric threshold, empty rule_id, or empty version raises ValueError."""
        with self.assertRaises(ValueError):
            TemperatureThresholdRule(threshold_celsius="invalid")  # type: ignore

        with self.assertRaises(ValueError):
            TemperatureThresholdRule(threshold_celsius=75.0, rule_id="")

        with self.assertRaises(ValueError):
            TemperatureThresholdRule(threshold_celsius=75.0, version="")


if __name__ == "__main__":
    unittest.main()
