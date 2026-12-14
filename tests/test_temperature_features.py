"""Tests for Temperature Windowing and Feature Extraction.

CDT Stage 05 · Checkpoint 05B (Document 010 §3 & Document 032 Stage 05):
- Evaluates temperature observations selected by a verified evidence window.
- Counts expected reporting slots using applicable profile's interval.
- Counts at most one valid sample per slot so duplicate delivery and bursts cannot inflate coverage.
- Records expected and valid slot counts and the resulting coverage.
- Uses 80% as the proposed pilot minimum.
- At or above minimum (>= 80%), calculates median Celsius value from one deterministically
  selected reading per occupied slot (earliest observation time with event_id tie-breaker).
- Below minimum (< 80%), reports 'insufficient_data' without filling gaps with zeros.
- Tests full coverage, exactly 80%, below 80%, and several readings in one slot (burst delivery).
- Enforces session authorization and reference resolution checks.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.features import (
    DEFAULT_PILOT_MIN_COVERAGE,
    TemperatureWindowSummary,
    extract_temperature_window_features,
)
from digital_twin.features.telemetry.service import (
    ChannelProfile,
    Observation,
)
from digital_twin.features.twins.service import EvidenceWindow, ObservationReference


class TestTemperatureWindowFeatures(unittest.TestCase):
    """Unit and integration test suite for temperature window feature extraction (Checkpoint 05B)."""

    def setUp(self) -> None:
        self.machine_id = "machine-motor-01"
        self.source_id = "sensor-temp-01"
        self.run_scope = "live"
        self.start_time = "2026-11-24T16:00:00Z"
        self.end_time = "2026-11-24T16:00:10Z"  # 10 seconds duration
        self.cutoff_time = "2026-11-24T16:00:15Z"
        self.profile = ChannelProfile(
            channel_key="temperature",
            version="1.0.0",
            canonical_unit="°C",
            accepted_unit_aliases=("°C", "c", "celsius"),
            expected_reporting_interval_seconds=1.0,
            measurement_quantity="temperature",
        )

    def _create_observation(
        self,
        event_id: str,
        value: float,
        observed_at: str,
        unit: str = "°C",
        channel: str = "temperature",
        received_at: str = "2026-11-24T16:00:10.050Z",
        run_scope: str = "live",
        machine_id: Optional[str] = None,
        source_id: Optional[str] = None,
    ) -> Observation:
        return Observation(
            event_id=event_id,
            source_id=source_id or self.source_id,
            machine_id=machine_id or self.machine_id,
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
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        cutoff_time: Optional[str] = None,
        channel: str = "temperature",
        run_scope: str = "live",
        machine_id: Optional[str] = None,
    ) -> EvidenceWindow:
        return EvidenceWindow(
            machine_id=machine_id or self.machine_id,
            run_scope=run_scope,
            start_time=start_time or self.start_time,
            end_time=end_time or self.end_time,
            cutoff_time=cutoff_time or self.cutoff_time,
            references=references,
            source_provenance="simulated",
            profile_version="1.0.0",
            channel=channel,
        )

    def test_full_coverage_ten_slots_calculates_median(self) -> None:
        """Full coverage (10/10 slots occupied, 100% coverage) calculates median Celsius across all 10 slots."""
        # 10 readings at 1s intervals from 16:00:00Z to 16:00:09Z
        # Values: 60, 61, 62, 63, 64, 65, 66, 67, 68, 69
        # Median of [60..69] is (64 + 65) / 2 = 64.5 °C
        obs_list = []
        ref_list = []
        for i in range(10):
            ts = f"2026-11-24T16:00:0{i}Z"
            obs = self._create_observation(f"evt-{i}", value=60.0 + float(i), observed_at=ts)
            ref = ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version)
            obs_list.append(obs)
            ref_list.append(ref)

        window = self._create_window(tuple(ref_list))
        summary = extract_temperature_window_features(window, obs_list, profile=self.profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "sufficient")
        self.assertTrue(summary.is_sufficient)
        self.assertFalse(summary.is_insufficient_data)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 10)
        self.assertEqual(summary.expected_slots, 10)
        self.assertEqual(summary.valid_slots, 10)
        self.assertEqual(summary.coverage, 1.0)
        self.assertEqual(summary.min_coverage, 0.8)
        self.assertEqual(summary.selected_readings_count, 10)
        self.assertEqual(summary.median_celsius, 64.5)
        self.assertEqual(len(summary.selected_references), 10)
        self.assertEqual(summary.window_bounds, (self.start_time, self.end_time))

    def test_exactly_eighty_percent_coverage_calculates_median_without_zero_filling(self) -> None:
        """Exactly 80% coverage (8/10 slots occupied) calculates median Celsius from the 8 occupied slots without filling gaps with zeros."""
        # 8 readings in slots: 0, 1, 2, 3, 4, 6, 7, 9 (slots 5 and 8 missing)
        # Values: 62.0, 62.5, 63.0, 63.5, 64.0, 65.0, 66.0, 67.0
        # Sorted values: [62.0, 62.5, 63.0, 63.5, 64.0, 65.0, 66.0, 67.0]
        # Median of 8 values is (63.5 + 64.0) / 2 = 63.75 °C
        # If gaps were filled with zeros, values would include 0.0, 0.0, shifting median to 62.75 °C!
        slots_to_include = [0, 1, 2, 3, 4, 6, 7, 9]
        values = [62.0, 62.5, 63.0, 63.5, 64.0, 65.0, 66.0, 67.0]

        obs_list = []
        ref_list = []
        for slot_idx, val in zip(slots_to_include, values):
            ts = f"2026-11-24T16:00:0{slot_idx}Z"
            obs = self._create_observation(f"evt-{slot_idx}", value=val, observed_at=ts)
            ref = ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version)
            obs_list.append(obs)
            ref_list.append(ref)

        window = self._create_window(tuple(ref_list))
        summary = extract_temperature_window_features(window, obs_list, profile=self.profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "sufficient")
        self.assertTrue(summary.is_sufficient)
        self.assertFalse(summary.is_insufficient_data)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 8)
        self.assertEqual(summary.coverage, 0.8)
        self.assertEqual(summary.selected_readings_count, 8)
        # Verify genuine median without zero filling
        self.assertEqual(summary.median_celsius, 63.75)
        self.assertNotEqual(summary.median_celsius, 62.75)

    def test_below_eighty_percent_coverage_reports_insufficient_data(self) -> None:
        """Below 80% coverage (7/10 slots occupied, 70% coverage) reports insufficient_data without filling gaps with zeros."""
        # 7 readings in slots 0..6 (slots 7..9 missing)
        obs_list = []
        ref_list = []
        for i in range(7):
            ts = f"2026-11-24T16:00:0{i}Z"
            obs = self._create_observation(f"evt-{i}", value=60.0 + float(i), observed_at=ts)
            ref = ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version)
            obs_list.append(obs)
            ref_list.append(ref)

        window = self._create_window(tuple(ref_list))
        summary = extract_temperature_window_features(window, obs_list, profile=self.profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "insufficient_data")
        self.assertTrue(summary.is_insufficient_data)
        self.assertFalse(summary.is_sufficient)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 7)
        self.assertEqual(summary.coverage, 0.7)
        self.assertIsNone(summary.median_celsius)
        self.assertEqual(summary.selected_readings_count, 0)
        self.assertIn("Coverage 70.0% is below the required pilot minimum of 80.0%", summary.reason or "")

    def test_several_readings_in_one_slot_burst_cannot_inflate_coverage(self) -> None:
        """Multiple readings in one slot (burst delivery) count as at most one valid sample for that slot and cannot inflate coverage."""
        # Total 10 readings in window, but 4 of them are in slot 0 (elapsed 0.0s, 0.2s, 0.5s, 0.8s)
        # Slots 1..6 have 1 reading each. Slots 7..9 are empty.
        # Occupied slots = 7 (slots 0, 1, 2, 3, 4, 5, 6).
        # Coverage must be 7/10 = 70% (< 80%), so status is insufficient_data despite 10 total readings!
        obs_list = []
        ref_list = []

        # Burst in slot 0
        burst_offsets = ["00.000", "00.200", "00.500", "00.800"]
        for j, frac in enumerate(burst_offsets):
            ts = f"2026-11-24T16:00:{frac}Z"
            obs = self._create_observation(f"evt-burst-{j}", value=61.0 + float(j), observed_at=ts)
            ref = ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version)
            obs_list.append(obs)
            ref_list.append(ref)

        # Single readings in slots 1..6
        for i in range(1, 7):
            ts = f"2026-11-24T16:00:0{i}Z"
            obs = self._create_observation(f"evt-slot-{i}", value=65.0, observed_at=ts)
            ref = ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version)
            obs_list.append(obs)
            ref_list.append(ref)

        self.assertEqual(len(obs_list), 10)  # Total 10 readings

        window = self._create_window(tuple(ref_list))
        summary = extract_temperature_window_features(window, obs_list, profile=self.profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "insufficient_data")
        self.assertTrue(summary.is_insufficient_data)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 7)  # At most 1 valid sample per slot
        self.assertEqual(summary.coverage, 0.7)
        self.assertIsNone(summary.median_celsius)

    def test_several_readings_in_one_slot_deterministic_selection(self) -> None:
        """When multiple readings occupy the same slot and coverage >= 80%, deterministically selects the earliest reading."""
        # 8 occupied slots: slot 0 (burst of 3 readings) + slots 1..7 (1 reading each)
        # Total occupied slots = 8 -> 80% coverage (meets minimum).
        # In slot 0:
        #   evt-b: 16:00:00.200Z, value=62.0 (earliest)
        #   evt-c: 16:00:00.500Z, value=75.0
        #   evt-d: 16:00:00.900Z, value=88.0
        # Deterministic selection must pick evt-b (value=62.0).
        # For slots 1..7: values 63.0, 64.0, 65.0, 66.0, 67.0, 68.0, 69.0.
        # Occupied slot values: [62.0, 63.0, 64.0, 65.0, 66.0, 67.0, 68.0, 69.0].
        # Median = (65.0 + 66.0) / 2 = 65.5.
        obs_list = []
        ref_list = []

        obs_0_late2 = self._create_observation("evt-d", value=88.0, observed_at="2026-11-24T16:00:00.900Z")
        obs_0_early = self._create_observation("evt-b", value=62.0, observed_at="2026-11-24T16:00:00.200Z")
        obs_0_late1 = self._create_observation("evt-c", value=75.0, observed_at="2026-11-24T16:00:00.500Z")

        for obs in [obs_0_late2, obs_0_early, obs_0_late1]:
            obs_list.append(obs)
            ref_list.append(ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version))

        for i in range(1, 8):
            ts = f"2026-11-24T16:00:0{i}Z"
            obs = self._create_observation(f"evt-{i}", value=62.0 + float(i), observed_at=ts)
            obs_list.append(obs)
            ref_list.append(ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version))

        window = self._create_window(tuple(ref_list))
        summary = extract_temperature_window_features(window, obs_list, profile=self.profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "sufficient")
        self.assertEqual(summary.valid_slot_count, 8)
        self.assertEqual(summary.coverage, 0.8)
        self.assertEqual(summary.median_celsius, 65.5)

        # Confirm selected reference for slot 0 is evt-b
        slot_0_ref = summary.selected_references[0]
        self.assertEqual(slot_0_ref.event_id, "evt-b")

    def test_empty_window_reports_insufficient_data(self) -> None:
        """An empty evidence window (zero references) reports insufficient_data."""
        window = self._create_window(references=())
        summary = extract_temperature_window_features(window, [], profile=self.profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.status, "insufficient_data")
        self.assertTrue(summary.is_insufficient_data)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 0)
        self.assertEqual(summary.coverage, 0.0)
        self.assertIsNone(summary.median_celsius)

    def test_wiring_access_checks_and_session_gating(self) -> None:
        """DigitalTwinApp.extract_temperature_features enforces caller session, tenant isolation, and machine permissions."""
        app = DigitalTwinApp()
        org_id = "org_motor_corp"
        app.register_organization(org_id, "Motor Corp")
        admin = app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        app.set_user_credentials("admin-01", "admin-pass-01")
        app.add_user_to_organization("admin-01", org_id, role="organization_admin")
        session = app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        # Foreign organization
        app.register_organization("org_foreign", "Foreign Corp")
        foreign_user = app.register_user("foreign-01", "user@foreign.com", "Foreign User")
        app.set_user_credentials("foreign-01", "foreign-pass")
        app.add_user_to_organization("foreign-01", "org_foreign", role="organization_admin")
        foreign_session = app.sign_in("foreign-01", "foreign-pass", ttl_seconds=3600)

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

        # 1. Omitted session token returns None and NEVER reads telemetry
        self.assertIsNone(app.extract_temperature_features(window, session_token=None))
        self.assertFalse(read_telemetry_called)

        # 2. Empty string session token returns None and never reads telemetry
        self.assertIsNone(app.extract_temperature_features(window, session_token=""))
        self.assertFalse(read_telemetry_called)

        # 3. Foreign session token is denied
        self.assertIsNone(app.extract_temperature_features(window, session_token=foreign_session.session_token))
        self.assertFalse(read_telemetry_called)

        # 4. Invalid session token is denied
        self.assertIsNone(app.extract_temperature_features(window, session_token="invalid-token-xyz"))
        self.assertFalse(read_telemetry_called)

        # 5. Authorized session on empty window returns insufficient_data
        result = app.extract_temperature_features(window, session_token=session.session_token)
        self.assertTrue(read_telemetry_called)
        self.assertIsNotNone(result)
        self.assertEqual(result.status, "insufficient_data")
        self.assertEqual(result.valid_slot_count, 0)
        self.assertEqual(result.coverage, 0.0)

    def test_window_with_foreign_machine_reference_rejected(self) -> None:
        """An authorized evidence window containing a foreign machine's reference is rejected, returning None."""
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

        app.ingest_reading(event_id="evt-a-1", source_id="sensor-a", channel="temperature", value=65.0, unit="°C", observed_at="2026-11-24T16:00:02Z", credential=cred_a)
        app.ingest_reading(event_id="evt-b-1", source_id="sensor-b", channel="temperature", value=68.0, unit="°C", observed_at="2026-11-24T16:00:03Z", credential=cred_b)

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

        result = app.extract_temperature_features(window_with_foreign, session_token=session.session_token)
        self.assertIsNone(result)

    def test_custom_interval_and_duration_calculates_slots_accurately(self) -> None:
        """Custom reporting interval (2.0s) and duration (20s) produces 10 expected slots and correct median."""
        custom_profile = ChannelProfile(
            channel_key="temperature",
            version="1.0.0",
            canonical_unit="°C",
            accepted_unit_aliases=("°C", "c"),
            expected_reporting_interval_seconds=2.0,
            measurement_quantity="temperature",
        )

        # 20s window: 16:00:00Z to 16:00:20Z -> 20 / 2.0 = 10 expected slots
        obs_list = []
        ref_list = []
        for i in range(10):
            sec = i * 2
            ts = f"2026-11-24T16:00:{sec:02d}Z"
            obs = self._create_observation(f"evt-{i}", value=55.0 + float(i), observed_at=ts)
            ref = ObservationReference(obs.source_id, obs.run_scope, obs.event_id, obs.provenance, obs.profile_version)
            obs_list.append(obs)
            ref_list.append(ref)

        window = self._create_window(tuple(ref_list), end_time="2026-11-24T16:00:20Z")
        summary = extract_temperature_window_features(window, obs_list, profile=custom_profile)

        self.assertIsNotNone(summary)
        self.assertEqual(summary.expected_slot_count, 10)
        self.assertEqual(summary.valid_slot_count, 10)
        self.assertEqual(summary.coverage, 1.0)
        self.assertEqual(summary.median_celsius, 59.5)

    def test_partial_final_slot_and_insufficient_coverage_regression(self) -> None:
        """A 2.4-second window with 1.0s interval counts every reporting slot whose start lies within [start, end), yielding 3 expected slots.

        With readings at seconds 0, 1, and 2 (values 50, 60, 70):
        - 3 expected slots, 3 valid slots, coverage 1.0 (100%), and median of 60.0 °C.
        When omitting the final reading (leaving readings at seconds 0 and 1):
        - 3 expected slots, 2 valid slots, coverage 2/3 (66.7%), reporting insufficient_data at 80% pilot minimum without zero filling.
        """
        start = "2026-11-24T16:00:00Z"
        end = "2026-11-24T16:00:02.400Z"  # 2.4-second window
        cutoff = "2026-11-24T16:00:05Z"

        obs_0 = self._create_observation("evt-0", value=50.0, observed_at="2026-11-24T16:00:00Z", received_at="2026-11-24T16:00:00.050Z")
        obs_1 = self._create_observation("evt-1", value=60.0, observed_at="2026-11-24T16:00:01Z", received_at="2026-11-24T16:00:01.050Z")
        obs_2 = self._create_observation("evt-2", value=70.0, observed_at="2026-11-24T16:00:02Z", received_at="2026-11-24T16:00:02.050Z")

        ref_0 = ObservationReference(obs_0.source_id, obs_0.run_scope, obs_0.event_id, obs_0.provenance, obs_0.profile_version)
        ref_1 = ObservationReference(obs_1.source_id, obs_1.run_scope, obs_1.event_id, obs_1.provenance, obs_1.profile_version)
        ref_2 = ObservationReference(obs_2.source_id, obs_2.run_scope, obs_2.event_id, obs_2.provenance, obs_2.profile_version)

        # Case A: Full occupancy across all 3 slots (seconds 0, 1, 2)
        window_all = self._create_window((ref_0, ref_1, ref_2), start_time=start, end_time=end, cutoff_time=cutoff)
        summary_all = extract_temperature_window_features(window_all, [obs_0, obs_1, obs_2], profile=self.profile)

        self.assertIsNotNone(summary_all)
        self.assertEqual(summary_all.expected_slot_count, 3)
        self.assertEqual(summary_all.valid_slot_count, 3)
        self.assertEqual(summary_all.coverage, 1.0)
        self.assertEqual(summary_all.status, "sufficient")
        self.assertTrue(summary_all.is_sufficient)
        self.assertEqual(summary_all.median_celsius, 60.0)
        self.assertEqual(summary_all.selected_readings_count, 3)

        # Case B: Omitting the final reading at second 2 gives 2 of 3 slots
        window_omitted = self._create_window((ref_0, ref_1), start_time=start, end_time=end, cutoff_time=cutoff)
        summary_omitted = extract_temperature_window_features(window_omitted, [obs_0, obs_1], profile=self.profile)

        self.assertIsNotNone(summary_omitted)
        self.assertEqual(summary_omitted.expected_slot_count, 3)
        self.assertEqual(summary_omitted.valid_slot_count, 2)
        self.assertAlmostEqual(summary_omitted.coverage, 2.0 / 3.0, places=5)
        self.assertEqual(summary_omitted.status, "insufficient_data")
        self.assertTrue(summary_omitted.is_insufficient_data)
        self.assertFalse(summary_omitted.is_sufficient)
        self.assertIsNone(summary_omitted.median_celsius)
        self.assertEqual(summary_omitted.selected_readings_count, 0)
        self.assertIn("below the required pilot minimum of 80.0%", summary_omitted.reason or "")


if __name__ == "__main__":
    unittest.main()
