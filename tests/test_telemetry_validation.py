"""Tests for Telemetry Validation (Checkpoints 03A, 03B, 03C, 03D, & 03E).

CDT Stage 03 · Checkpoint 03A:
- Validate observed_at before writing to telemetry history, reserving event ID, or updating twin.
- Require valid timestamp with an explicit time zone (reject malformed and timezone-less).
- Rejecting invalid timestamp leaves history and twin state unchanged.
- Rejecting invalid timestamp does not reserve event ID (corrected retry with same ID is accepted).
- Ordering of valid readings is preserved across different UTC offsets.

CDT Stage 03 · Checkpoint 03B:
- Validate RPM value and unit before writing telemetry, reserving event ID, or updating twin.
- Accept finite numeric values, including valid zero RPM.
- Reject booleans, missing or nonnumeric values, NaN, infinity, and missing or incompatible units.
- Use documented RPM units (e.g. RPM, rev/min, revolutions per minute, r/min).
- Leave hardware-specific operating limits for the channel profile.
- Rejecting invalid inputs leaves history and current twin state unchanged.
- A corrected reading can reuse the same event ID.

CDT Stage 03 · Checkpoint 03C:
- Versioned profile for registered simulated RPM channel.
- Canonical unit, accepted unit aliases, expected reporting interval, and optional plausibility bounds.
- Preserves existing RPM behavior when unbounded.
- Applies bounds only when explicitly configured; uses synthetic bounds in tests.
- Reading within configured bounds is accepted.
- Out-of-bounds reading leaves history and twin state unchanged.
- Unbounded profile still accepts zero RPM.
- Corrected reading can reuse the same event ID.

CDT Stage 03 · Checkpoint 03D:
- Calculate freshness dynamically on authorized live twin read from observation time and profile.
- Simulator pilot limit of three reporting intervals (age_seconds > 3.0 * interval -> stale).
- Exact freshness boundary is fresh (age_seconds == 3.0 * interval is not older than limit).
- Stale readings retain value and timestamp visible.
- Registered channel with no valid readings shows as awaiting_data with value=None.
- Zero RPM remains valid reading and distinguishable from awaiting_data.
- Reading the twin has zero side effects on stored telemetry history.

CDT Stage 03 · Checkpoint 03E:
- Build internal evidence window for one machine's live RPM observations.
- Include readings observed at or after start and before end (start_time <= observed_at < end_time).
- Include readings received by processing cutoff (received_at <= cutoff_time).
- Record machine, run scope, time bounds, cutoff, observation identifiers, source provenance, profile version.
- Exclude readings from another machine or run scope.
- Late reading inside window appears in telemetry history and leaves captured window unchanged.
"""

from __future__ import annotations

import dataclasses
import math
import unittest
from datetime import datetime, timedelta, timezone

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.telemetry.service import (
    ChannelProfile,
    DEFAULT_SIMULATED_CURRENT_PROFILE,
    DEFAULT_SIMULATED_RPM_PROFILE,
    DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
    DEFAULT_SIMULATED_VIBRATION_PROFILE,
    DOCUMENTED_CURRENT_UNITS,
    DOCUMENTED_RPM_UNITS,
    DOCUMENTED_TEMPERATURE_UNITS,
    DOCUMENTED_VIBRATION_UNITS,
    TelemetryService,
    validate_current_reading,
    validate_iso_timestamp,
    validate_rpm_reading,
    validate_temperature_reading,
    validate_vibration_reading,
)
from digital_twin.features.twins.service import EvidenceWindow


class TestTelemetryTimestampValidation(unittest.TestCase):
    """Test suite for checkpoint 03A telemetry timestamp validation and offset ordering."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_id = "org_motor_corp"
        self.app.register_organization(self.org_id, "Motor Corp")

        # Admin user and session
        self.admin_user = self.app.register_user(
            "admin-01", "admin@motorcorp.com", "Admin User"
        )
        self.app.set_user_credentials("admin-01", "admin-secret-pass")
        self.app.add_user_to_organization(
            "admin-01", self.org_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in("admin-01", "admin-secret-pass")

        # Register machine
        self.machine_id = "machine-lathe-01"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Lathe Motor #1",
            session_token=self.admin_session.session_token,
        )

        # Bind source with credential
        self.source_id = "sensor-sim-01"
        self.credential = "cred-secret-lathe-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=["rpm", "temperature"],
            credential=self.credential,
            session_token=self.admin_session.session_token,
        )

    # -------------------------------------------------------------------------
    # Unit tests for validate_iso_timestamp
    # -------------------------------------------------------------------------

    def test_validate_iso_timestamp_valid_formats(self) -> None:
        """Explicit timezones with 'Z' and offset notations are successfully parsed."""
        valid_cases = [
            ("2026-11-24T16:00:00Z", 0),
            ("2026-11-24T16:00:00+00:00", 0),
            ("2026-11-24T21:30:00+05:30", 5 * 3600 + 30 * 60),
            ("2026-11-24T12:00:00-04:00", -4 * 3600),
            ("2026-11-24T16:00:00.123456Z", 0),
            ("2026-11-24T16:00:00.500+00:00", 0),
        ]
        for ts_str, expected_offset_sec in valid_cases:
            with self.subTest(ts=ts_str):
                dt = validate_iso_timestamp(ts_str)
                self.assertIsInstance(dt, datetime)
                self.assertIsNotNone(dt.tzinfo)
                self.assertEqual(
                    int(dt.tzinfo.utcoffset(dt).total_seconds()),
                    expected_offset_sec,
                )

    def test_validate_iso_timestamp_rejects_timezone_less(self) -> None:
        """Timestamps without explicit timezone are rejected with ValueError."""
        naive_cases = [
            "2026-11-24T16:00:00",
            "2026-11-24 16:00:00",
            "2026-11-24",
            "2026-11-24T16:00:00.000",
        ]
        for ts_str in naive_cases:
            with self.subTest(ts=ts_str):
                with self.assertRaises(ValueError) as ctx:
                    validate_iso_timestamp(ts_str)
                self.assertIn("explicit time zone is required", str(ctx.exception))

    def test_validate_iso_timestamp_rejects_malformed(self) -> None:
        """Malformed and non-string inputs are rejected with ValueError."""
        malformed_cases = [
            "not-a-timestamp",
            "",
            "   ",
            "2026-13-45T00:00:00Z",
            "2026-11-24T25:00:00Z",
            "invalid-iso",
        ]
        for ts_str in malformed_cases:
            with self.subTest(ts=ts_str):
                with self.assertRaises(ValueError):
                    validate_iso_timestamp(ts_str)

    # -------------------------------------------------------------------------
    # Ingestion boundary tests: malformed and timezone-less timestamps
    # -------------------------------------------------------------------------

    def test_malformed_timestamp_rejected_at_ingestion(self) -> None:
        """A reading with a malformed timestamp is rejected before writing history or twin."""
        event_id = "evt-malformed-01"

        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=1500.0,
                unit="rpm",
                observed_at="malformed-date-time",
                credential=self.credential,
            )

        # Telemetry history remains empty
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 0)

        # Twin snapshot is not created; channel remains awaiting data
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_state.channels["rpm"].value)

        # A corrected reading with the SAME event_id is accepted (event ID was not reserved)
        corrected_obs = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="rpm",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected_obs.event_id, event_id)
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

        twin_state_after = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state_after)
        self.assertIn("rpm", twin_state_after.channels)
        self.assertEqual(twin_state_after.channels["rpm"].value, 1500.0)

    def test_timezone_less_timestamp_rejected_at_ingestion(self) -> None:
        """A reading with a timezone-less timestamp is rejected before writing history or twin."""
        event_id = "evt-naive-01"

        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=1500.0,
                unit="rpm",
                observed_at="2026-11-24T16:00:00",
                credential=self.credential,
            )
        self.assertIn("explicit time zone is required", str(ctx.exception))

        # Telemetry history remains empty
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)

        # Twin snapshot is not created; channel remains awaiting data
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_state.channels["rpm"].value)

        # Corrected reading with the SAME event_id is accepted
        corrected_obs = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="rpm",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected_obs.event_id, event_id)
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

    def test_rejected_reading_cannot_alter_existing_twin_snapshot(self) -> None:
        """A rejected reading cannot alter an established twin snapshot."""
        # Step 1: Establish baseline snapshot
        valid_obs = self.app.ingest_reading(
            event_id="evt-baseline-01",
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="rpm",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(valid_obs.value, 1500.0)

        twin_state_before = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_state_before.channels["rpm"].value, 1500.0)
        self.assertEqual(
            twin_state_before.channels["rpm"].observed_at, "2026-11-24T16:00:00Z"
        )

        # Step 2: Attempt readings with malformed and timezone-less timestamps
        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id="evt-corrupt-01",
                source_id=self.source_id,
                channel="rpm",
                value=9999.0,
                unit="rpm",
                observed_at="corrupt-timestamp",
                credential=self.credential,
            )

        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id="evt-corrupt-02",
                source_id=self.source_id,
                channel="rpm",
                value=8888.0,
                unit="rpm",
                observed_at="2026-11-24T17:00:00",  # timezone-less
                credential=self.credential,
            )

        # Twin snapshot must remain completely unchanged
        twin_state_after = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_state_after.channels["rpm"].value, 1500.0)
        self.assertEqual(
            twin_state_after.channels["rpm"].observed_at, "2026-11-24T16:00:00Z"
        )
        self.assertEqual(
            twin_state_after.channels["rpm"].event_id, "evt-baseline-01"
        )

        # Telemetry history contains only the 1 valid baseline observation
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].event_id, "evt-baseline-01")

        # Step 3: Corrected retries for the rejected event IDs are accepted
        obs_fixed_1 = self.app.ingest_reading(
            event_id="evt-corrupt-01",
            source_id=self.source_id,
            channel="rpm",
            value=1600.0,
            unit="rpm",
            observed_at="2026-11-24T16:05:00Z",
            credential=self.credential,
        )
        self.assertEqual(obs_fixed_1.event_id, "evt-corrupt-01")

        twin_state_updated = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_state_updated.channels["rpm"].value, 1600.0)
        self.assertEqual(
            twin_state_updated.channels["rpm"].observed_at, "2026-11-24T16:05:00Z"
        )

    # -------------------------------------------------------------------------
    # Ordering preservation across different UTC offsets
    # -------------------------------------------------------------------------

    def test_ordering_preserved_across_different_utc_offsets(self) -> None:
        """Twin state projection correctly orders readings expressed with different UTC offsets."""
        # Reading 1: 21:30:00 at +05:30 -> 16:00:00 UTC
        obs1 = self.app.ingest_reading(
            event_id="evt-offset-01",
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="rpm",
            observed_at="2026-11-24T21:30:00+05:30",
            credential=self.credential,
        )
        twin_1 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_1.channels["rpm"].value, 1500.0)
        self.assertEqual(
            twin_1.channels["rpm"].observed_at, "2026-11-24T21:30:00+05:30"
        )

        # Reading 2: 12:00:05 at -04:00 -> 16:00:05 UTC (5 seconds newer in absolute time)
        obs2 = self.app.ingest_reading(
            event_id="evt-offset-02",
            source_id=self.source_id,
            channel="rpm",
            value=1550.0,
            unit="rpm",
            observed_at="2026-11-24T12:00:05-04:00",
            credential=self.credential,
        )
        twin_2 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        # Snapshot must update to Reading 2 because 16:00:05 UTC > 16:00:00 UTC
        self.assertEqual(twin_2.channels["rpm"].value, 1550.0)
        self.assertEqual(
            twin_2.channels["rpm"].observed_at, "2026-11-24T12:00:05-04:00"
        )
        self.assertEqual(twin_2.channels["rpm"].event_id, "evt-offset-02")

        # Reading 3: 16:00:02Z -> 16:00:02 UTC (late delivery, between Reading 1 and 2)
        obs3 = self.app.ingest_reading(
            event_id="evt-offset-03",
            source_id=self.source_id,
            channel="rpm",
            value=1525.0,
            unit="rpm",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.credential,
        )
        twin_3 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        # Snapshot must remain at Reading 2 (16:00:05 UTC) because Reading 3 is older
        self.assertEqual(twin_3.channels["rpm"].value, 1550.0)
        self.assertEqual(
            twin_3.channels["rpm"].observed_at, "2026-11-24T12:00:05-04:00"
        )
        self.assertEqual(twin_3.channels["rpm"].event_id, "evt-offset-02")

        # Reading 4: 17:00:00 at +01:00 -> 16:00:00 UTC (identical absolute time to Reading 1)
        # But earlier than current snapshot (16:00:05 UTC), so it does not replace Reading 2
        obs4 = self.app.ingest_reading(
            event_id="evt-offset-04",
            source_id=self.source_id,
            channel="rpm",
            value=1505.0,
            unit="rpm",
            observed_at="2026-11-24T17:00:00+01:00",
            credential=self.credential,
        )
        twin_4 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_4.channels["rpm"].value, 1550.0)
        self.assertEqual(
            twin_4.channels["rpm"].observed_at, "2026-11-24T12:00:05-04:00"
        )

        # Reading 5: 16:00:10+00:00 -> 16:00:10 UTC (newer than Reading 2)
        obs5 = self.app.ingest_reading(
            event_id="evt-offset-05",
            source_id=self.source_id,
            channel="rpm",
            value=1620.0,
            unit="rpm",
            observed_at="2026-11-24T16:00:10+00:00",
            credential=self.credential,
        )
        twin_5 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        # Snapshot updates to Reading 5
        self.assertEqual(twin_5.channels["rpm"].value, 1620.0)
        self.assertEqual(
            twin_5.channels["rpm"].observed_at, "2026-11-24T16:00:10+00:00"
        )
        self.assertEqual(twin_5.channels["rpm"].event_id, "evt-offset-05")

        # All 5 observations are preserved in telemetry history
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 5)
        self.assertEqual(
            [o.event_id for o in observations],
            ["evt-offset-01", "evt-offset-02", "evt-offset-03", "evt-offset-04", "evt-offset-05"],
        )


class TestRpmValueAndUnitValidation(unittest.TestCase):
    """Test suite for checkpoint 03B RPM value and unit validation."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_id = "org_motor_corp"
        self.app.register_organization(self.org_id, "Motor Corp")

        # Admin user and session
        self.admin_user = self.app.register_user(
            "admin-01", "admin@motorcorp.com", "Admin User"
        )
        self.app.set_user_credentials("admin-01", "admin-secret-pass")
        self.app.add_user_to_organization(
            "admin-01", self.org_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in("admin-01", "admin-secret-pass")

        # Register machine
        self.machine_id = "machine-lathe-02"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Lathe Motor #2",
            session_token=self.admin_session.session_token,
        )

        # Bind source with credential
        self.source_id = "sensor-sim-02"
        self.credential = "cred-secret-lathe-02"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=["rpm", "temperature"],
            credential=self.credential,
            session_token=self.admin_session.session_token,
        )

    # -------------------------------------------------------------------------
    # Unit tests for validate_rpm_reading
    # -------------------------------------------------------------------------

    def test_validate_rpm_reading_valid_values_and_units(self) -> None:
        """Finite numeric values and documented RPM units are accepted."""
        valid_cases = [
            (1750.5, "RPM", 1750.5),
            (1500, "rpm", 1500.0),
            (0.0, "RPM", 0.0),  # Valid zero RPM
            (0, "rev/min", 0.0),  # Valid zero RPM integer
            (1200.0, "revolutions per minute", 1200.0),
            (1800, "r/min", 1800.0),
            (-50.0, "rpm", -50.0),  # Finite numeric negative (directional rotational speed)
        ]
        for val, unit, expected in valid_cases:
            with self.subTest(val=val, unit=unit):
                res = validate_rpm_reading(val, unit)
                self.assertIsInstance(res, float)
                self.assertEqual(res, expected)

    def test_validate_rpm_reading_rejects_booleans(self) -> None:
        """Boolean values (True/False) are rejected even though bool is a subclass of int."""
        for val in (True, False):
            with self.subTest(val=val):
                with self.assertRaises(ValueError) as ctx:
                    validate_rpm_reading(val, "RPM")
                self.assertIn("finite numeric value required", str(ctx.exception).lower())

    def test_validate_rpm_reading_rejects_missing_and_nonnumeric(self) -> None:
        """Missing (None) and nonnumeric types (str, list, dict) are rejected."""
        nonnumeric_cases = [None, "1500", "0", [1500], {"rpm": 1500}, (1500,)]
        for val in nonnumeric_cases:
            with self.subTest(val=val):
                with self.assertRaises(ValueError) as ctx:
                    validate_rpm_reading(val, "RPM")
                self.assertIn("finite numeric value required", str(ctx.exception).lower())

    def test_validate_rpm_reading_rejects_nan_and_infinity(self) -> None:
        """NaN and positive/negative infinity are rejected."""
        non_finite_cases = [float("nan"), float("inf"), float("-inf")]
        for val in non_finite_cases:
            with self.subTest(val=val):
                with self.assertRaises(ValueError) as ctx:
                    validate_rpm_reading(val, "RPM")
                self.assertIn("non-finite numeric value", str(ctx.exception).lower())

    def test_validate_rpm_reading_rejects_missing_and_incompatible_units(self) -> None:
        """Missing units and units from incompatible quantities are rejected."""
        invalid_unit_cases = [
            "",
            "   ",
            None,
            123,
            "C",
            "degC",
            "celsius",
            "mm/s",
            "Hz",
            "A",
            "volts",
            "unknown_unit",
        ]
        for unit in invalid_unit_cases:
            with self.subTest(unit=unit):
                with self.assertRaises(ValueError):
                    validate_rpm_reading(1500.0, unit)

    # -------------------------------------------------------------------------
    # Ingestion boundary tests: valid zero RPM, invalid value/unit rejections
    # -------------------------------------------------------------------------

    def test_valid_zero_rpm_reading_accepted_and_updates_twin(self) -> None:
        """A valid zero RPM observation is accepted and updates the twin snapshot."""
        obs = self.app.ingest_reading(
            event_id="evt-rpm-zero-01",
            source_id=self.source_id,
            channel="rpm",
            value=0.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(obs.value, 0.0)
        self.assertEqual(obs.unit, "RPM")

        # History contains the reading
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].value, 0.0)

        # Twin state has zero RPM channel snapshot
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertIn("rpm", twin_state.channels)
        self.assertEqual(twin_state.channels["rpm"].value, 0.0)
        self.assertEqual(twin_state.channels["rpm"].event_id, "evt-rpm-zero-01")

    def test_boolean_rpm_rejected_leaves_history_and_twin_unchanged(self) -> None:
        """Ingesting a boolean for RPM is rejected, leaving history and twin unchanged."""
        event_id = "evt-rpm-bool-01"

        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=True,
                unit="RPM",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )
        self.assertIn("finite numeric value required", str(ctx.exception).lower())

        # Telemetry history remains empty
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)

        # Twin state is not created; channel remains awaiting data
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_state.channels["rpm"].value)

        # Corrected reading with the SAME event_id is accepted
        corrected = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected.event_id, event_id)
        self.assertEqual(corrected.value, 1750.0)
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

    def test_nonnumeric_and_missing_rpm_rejected_leaves_history_and_twin_unchanged(self) -> None:
        """Ingesting string or None RPM is rejected, leaving history and twin unchanged."""
        event_id = "evt-rpm-str-01"

        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value="1500",  # String value
                unit="RPM",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )

        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=None,  # Missing value
                unit="RPM",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )

        # History remains empty and channel remains awaiting data
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_state.channels["rpm"].value)

        # Corrected reading with the SAME event_id is accepted
        corrected = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected.event_id, event_id)
        self.assertEqual(corrected.value, 1500.0)

    def test_nan_and_infinity_rpm_rejected_leaves_history_and_twin_unchanged(self) -> None:
        """Ingesting NaN or infinity is rejected, leaving history and twin unchanged."""
        for bad_val, event_id in [
            (float("nan"), "evt-rpm-nan-01"),
            (float("inf"), "evt-rpm-inf-01"),
            (float("-inf"), "evt-rpm-neginf-01"),
        ]:
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValueError) as ctx:
                    self.app.ingest_reading(
                        event_id=event_id,
                        source_id=self.source_id,
                        channel="rpm",
                        value=bad_val,
                        unit="RPM",
                        observed_at="2026-11-24T16:00:00Z",
                        credential=self.credential,
                    )
                self.assertIn("non-finite numeric value", str(ctx.exception).lower())

                # Corrected reading with the SAME event_id is accepted
                corrected = self.app.ingest_reading(
                    event_id=event_id,
                    source_id=self.source_id,
                    channel="rpm",
                    value=1600.0,
                    unit="RPM",
                    observed_at="2026-11-24T16:00:00Z",
                    credential=self.credential,
                )
                self.assertEqual(corrected.event_id, event_id)

    def test_missing_and_incompatible_units_rejected_leaves_history_and_twin_unchanged(self) -> None:
        """Missing or incompatible units are rejected, leaving history and twin unchanged."""
        event_id = "evt-bad-unit-01"

        # Incompatible unit: Celsius
        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=1500.0,
                unit="C",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )
        self.assertIn("incompatible unit 'c' for rpm channel", str(ctx.exception).lower())

        # Missing unit: empty string
        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=1500.0,
                unit="",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )
        self.assertIn("non-empty string required", str(ctx.exception).lower())

        # History remains empty and channel remains awaiting data
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_state.channels["rpm"].value)

        # Corrected reading with SAME event_id and documented unit is accepted
        corrected = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="rev/min",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected.event_id, event_id)
        self.assertEqual(corrected.unit, "rev/min")
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

    def test_rejected_rpm_reading_cannot_alter_existing_twin_snapshot(self) -> None:
        """A rejected RPM reading cannot alter an established twin snapshot."""
        # Step 1: Establish baseline snapshot
        valid_obs = self.app.ingest_reading(
            event_id="evt-rpm-base-01",
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(valid_obs.value, 1500.0)

        twin_before = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_before.channels["rpm"].value, 1500.0)
        self.assertEqual(twin_before.channels["rpm"].event_id, "evt-rpm-base-01")

        # Step 2: Attempt various invalid readings
        invalid_attempts = [
            ("evt-bad-1", float("nan"), "RPM"),
            ("evt-bad-2", True, "RPM"),
            ("evt-bad-3", float("inf"), "RPM"),
            ("evt-bad-4", 1800.0, "C"),
            ("evt-bad-5", "not_a_number", "RPM"),
            ("evt-bad-6", 1800.0, ""),
        ]
        for evt_id, val, unit in invalid_attempts:
            with self.subTest(evt_id=evt_id):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id=evt_id,
                        source_id=self.source_id,
                        channel="rpm",
                        value=val,
                        unit=unit,
                        observed_at="2026-11-24T16:05:00Z",
                        credential=self.credential,
                    )

        # Twin snapshot must remain completely unchanged
        twin_after = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_after.channels["rpm"].value, 1500.0)
        self.assertEqual(twin_after.channels["rpm"].event_id, "evt-rpm-base-01")
        self.assertEqual(
            twin_after.channels["rpm"].observed_at, "2026-11-24T16:00:00Z"
        )

        # Telemetry history contains only the 1 baseline observation
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].event_id, "evt-rpm-base-01")

        # Step 3: Corrected retry for rejected event evt-bad-1 is accepted and updates twin
        corrected = self.app.ingest_reading(
            event_id="evt-bad-1",
            source_id=self.source_id,
            channel="rpm",
            value=1650.0,
            unit="RPM",
            observed_at="2026-11-24T16:05:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected.event_id, "evt-bad-1")
        self.assertEqual(corrected.value, 1650.0)

        twin_updated = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_updated.channels["rpm"].value, 1650.0)
        self.assertEqual(twin_updated.channels["rpm"].event_id, "evt-bad-1")
        self.assertEqual(len(self.app.telemetry.get_observations()), 2)


class TestChannelProfileAndPlausibilityBounds(unittest.TestCase):
    """Test suite for checkpoint 03C versioned channel profiles and plausibility bounds."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_id = "org_motor_corp"
        self.app.register_organization(self.org_id, "Motor Corp")

        # Admin user and session
        self.admin_user = self.app.register_user(
            "admin-01", "admin@motorcorp.com", "Admin User"
        )
        self.app.set_user_credentials("admin-01", "admin-secret-pass")
        self.app.add_user_to_organization(
            "admin-01", self.org_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in("admin-01", "admin-secret-pass")

        # Register machine
        self.machine_id = "machine-lathe-03"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Lathe Motor #3",
            session_token=self.admin_session.session_token,
        )

        # Bind source with credential
        self.source_id = "sensor-sim-03"
        self.credential = "cred-secret-lathe-03"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=["rpm", "temperature"],
            credential=self.credential,
            session_token=self.admin_session.session_token,
        )

    # -------------------------------------------------------------------------
    # Unit tests for ChannelProfile
    # -------------------------------------------------------------------------

    def test_default_simulated_rpm_profile_attributes(self) -> None:
        """Default simulated RPM profile has expected canonical unit, aliases, interval, and is unbounded."""
        profile = self.app.telemetry.get_channel_profile("rpm")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.channel_key, "rpm")
        self.assertEqual(profile.version, "1.0.0")
        self.assertEqual(profile.canonical_unit, "RPM")
        self.assertEqual(profile.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(profile.expected_interval_seconds, 1.0)
        self.assertIsNone(profile.plausibility_bounds)
        self.assertEqual(profile.measurement_quantity, "rotational_speed")

        # Accepted aliases
        for alias in ("RPM", "rpm", "rev/min", "revolutions per minute", "r/min"):
            self.assertTrue(profile.is_unit_accepted(alias))
            self.assertIn(alias, profile.accepted_unit_aliases)
            self.assertIn(alias, profile.accepted_units)

        # Incompatible units rejected
        self.assertFalse(profile.is_unit_accepted("C"))
        self.assertFalse(profile.is_unit_accepted("mm/s"))
        self.assertFalse(profile.is_unit_accepted(""))

        # Unbounded profile accepts any finite value
        self.assertTrue(profile.is_value_plausible(0.0))
        self.assertTrue(profile.is_value_plausible(1750.5))
        self.assertTrue(profile.is_value_plausible(-50.0))
        self.assertTrue(profile.is_value_plausible(100000.0))

    def test_channel_profile_configured_bounds_behavior(self) -> None:
        """Configured plausibility bounds correctly evaluate values inside and outside bounds."""
        synthetic_profile = ChannelProfile(
            channel_key="rpm",
            version="1.1.0",
            canonical_unit="RPM",
            accepted_unit_aliases=("RPM", "rpm"),
            expected_reporting_interval_seconds=0.5,
            plausibility_bounds=(500.0, 3000.0),
            measurement_quantity="rotational_speed",
        )
        self.assertEqual(synthetic_profile.plausibility_bounds, (500.0, 3000.0))
        self.assertTrue(synthetic_profile.is_value_plausible(500.0))  # At lower bound
        self.assertTrue(synthetic_profile.is_value_plausible(1750.0))  # Inside bounds
        self.assertTrue(synthetic_profile.is_value_plausible(3000.0))  # At upper bound
        self.assertFalse(synthetic_profile.is_value_plausible(499.9))  # Below lower bound
        self.assertFalse(synthetic_profile.is_value_plausible(3000.1))  # Above upper bound
        self.assertFalse(synthetic_profile.is_value_plausible(-10.0))

    # -------------------------------------------------------------------------
    # Ingestion tests with unbounded and bounded profiles
    # -------------------------------------------------------------------------

    def test_unbounded_profile_accepts_zero_rpm_and_various_speeds(self) -> None:
        """An unbounded profile accepts zero RPM and normal operating speeds."""
        # 1. Zero RPM under default unbounded profile
        obs_zero = self.app.ingest_reading(
            event_id="evt-unbounded-zero",
            source_id=self.source_id,
            channel="rpm",
            value=0.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(obs_zero.value, 0.0)
        self.assertEqual(obs_zero.profile_version, "1.0.0")

        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].value, 0.0)

        # 2. Operating speed
        obs_run = self.app.ingest_reading(
            event_id="evt-unbounded-run",
            source_id=self.source_id,
            channel="rpm",
            value=1750.5,
            unit="rev/min",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.credential,
        )
        self.assertEqual(obs_run.value, 1750.5)
        self.assertEqual(len(self.app.telemetry.get_observations()), 2)

    def test_reading_within_configured_bounds_accepted(self) -> None:
        """A reading within explicitly configured synthetic bounds is accepted."""
        # Configure synthetic bounds: [500.0, 3000.0] RPM
        synthetic_profile = ChannelProfile(
            channel_key="rpm",
            version="2.0.0-test",
            canonical_unit="RPM",
            accepted_unit_aliases=("RPM", "rpm", "rev/min"),
            expected_reporting_interval_seconds=1.0,
            plausibility_bounds=(500.0, 3000.0),
        )
        self.app.telemetry.register_channel_profile(synthetic_profile, machine_id=self.machine_id)

        obs = self.app.ingest_reading(
            event_id="evt-bounded-ok-01",
            source_id=self.source_id,
            channel="rpm",
            value=1800.0,  # Within [500.0, 3000.0]
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(obs.value, 1800.0)
        self.assertEqual(obs.profile_version, "2.0.0-test")

        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_state.channels["rpm"].value, 1800.0)
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

    def test_out_of_bounds_reading_leaves_history_and_twin_unchanged(self) -> None:
        """An out-of-bounds reading leaves history and twin state unchanged, and corrected reading reuses event ID."""
        # Configure synthetic bounds: [500.0, 3000.0] RPM
        synthetic_profile = ChannelProfile(
            channel_key="rpm",
            version="2.0.0-test",
            canonical_unit="RPM",
            accepted_unit_aliases=("RPM", "rpm"),
            expected_reporting_interval_seconds=1.0,
            plausibility_bounds=(500.0, 3000.0),
        )
        self.app.telemetry.register_channel_profile(synthetic_profile, machine_id=self.machine_id)

        # 1. Attempt reading above upper bound: 3500.0 > 3000.0
        event_id = "evt-out-of-bounds-01"
        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=3500.0,
                unit="RPM",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )
        self.assertIn("out of plausibility bounds", str(ctx.exception).lower())

        # Telemetry history remains empty and channel remains awaiting data
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_state.channels["rpm"].value)

        # 2. Attempt reading below lower bound: 200.0 < 500.0 with another event ID
        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id="evt-out-of-bounds-02",
                source_id=self.source_id,
                channel="rpm",
                value=200.0,
                unit="RPM",
                observed_at="2026-11-24T16:00:00Z",
                credential=self.credential,
            )
        self.assertIn("out of plausibility bounds", str(ctx.exception).lower())
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)

        # 3. Corrected reading reusing the first event ID with value within bounds is accepted
        corrected = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,  # Valid within [500.0, 3000.0]
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected.event_id, event_id)
        self.assertEqual(corrected.value, 1750.0)
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

        twin_state = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_state)
        self.assertEqual(twin_state.channels["rpm"].value, 1750.0)

    def test_out_of_bounds_reading_cannot_alter_existing_twin_snapshot(self) -> None:
        """An out-of-bounds reading cannot alter an established twin snapshot."""
        # Configure synthetic bounds: [100.0, 2500.0]
        synthetic_profile = ChannelProfile(
            channel_key="rpm",
            version="2.1.0-test",
            canonical_unit="RPM",
            accepted_unit_aliases=("RPM", "rpm"),
            expected_reporting_interval_seconds=1.0,
            plausibility_bounds=(100.0, 2500.0),
        )
        self.app.telemetry.register_channel_profile(synthetic_profile, machine_id=self.machine_id)

        # Step 1: Establish baseline snapshot within bounds
        baseline_obs = self.app.ingest_reading(
            event_id="evt-base-bounded-01",
            source_id=self.source_id,
            channel="rpm",
            value=1500.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        self.assertEqual(baseline_obs.value, 1500.0)

        twin_before = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_before.channels["rpm"].value, 1500.0)
        self.assertEqual(twin_before.channels["rpm"].event_id, "evt-base-bounded-01")

        # Step 2: Attempt out-of-bounds readings (too high, too low, negative)
        for bad_val, bad_evt in [(4000.0, "evt-too-high"), (50.0, "evt-too-low"), (-10.0, "evt-negative")]:
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id=bad_evt,
                        source_id=self.source_id,
                        channel="rpm",
                        value=bad_val,
                        unit="RPM",
                        observed_at="2026-11-24T16:01:00Z",
                        credential=self.credential,
                    )

        # Twin snapshot must remain completely unchanged
        twin_after = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_after.channels["rpm"].value, 1500.0)
        self.assertEqual(twin_after.channels["rpm"].event_id, "evt-base-bounded-01")
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

        # Step 3: Corrected reading reusing evt-too-high is accepted and updates snapshot
        corrected = self.app.ingest_reading(
            event_id="evt-too-high",
            source_id=self.source_id,
            channel="rpm",
            value=2200.0,  # Within [100.0, 2500.0]
            unit="RPM",
            observed_at="2026-11-24T16:01:00Z",
            credential=self.credential,
        )
        self.assertEqual(corrected.event_id, "evt-too-high")
        self.assertEqual(corrected.value, 2200.0)

        twin_updated = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_updated.channels["rpm"].value, 2200.0)
        self.assertEqual(twin_updated.channels["rpm"].event_id, "evt-too-high")
        self.assertEqual(len(self.app.telemetry.get_observations()), 2)

    def test_digital_twin_app_profile_boundary_and_dependency_injection(self) -> None:
        """Unauthenticated profile methods are removed from DigitalTwinApp; profiles resolve inside telemetry or via DI."""
        # 1. DigitalTwinApp does not expose unauthenticated profile methods
        self.assertFalse(
            hasattr(self.app, "register_channel_profile"),
            "register_channel_profile must not be exposed on DigitalTwinApp facade",
        )
        self.assertFalse(
            hasattr(self.app, "get_channel_profile"),
            "get_channel_profile must not be exposed on DigitalTwinApp facade",
        )

        # 2. Dependency injection configuration of synthetic channel profiles
        custom_telemetry = TelemetryService(asset_service=self.app.assets)
        synthetic_profile = ChannelProfile(
            channel_key="rpm",
            version="3.0.0-di",
            canonical_unit="RPM",
            accepted_unit_aliases=("RPM", "rpm"),
            expected_reporting_interval_seconds=0.25,
            plausibility_bounds=(700.0, 2800.0),
        )
        custom_telemetry.register_channel_profile(synthetic_profile, machine_id="injected-machine")

        injected_app = DigitalTwinApp(
            asset_service=self.app.assets,
            telemetry_service=custom_telemetry,
            twin_service=self.app.twins,
            identity_service=self.app.identity,
        )

        # Profile is resolved inside the telemetry feature
        resolved = injected_app.telemetry.get_channel_profile("rpm", machine_id="injected-machine")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.version, "3.0.0-di")
        self.assertEqual(resolved.plausibility_bounds, (700.0, 2800.0))


class TestLiveTwinFreshnessAndChannelState(unittest.TestCase):
    """Test suite for Checkpoint 03D live twin freshness, pilot limit, and awaiting data state."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app = DigitalTwinApp(clock=lambda: self.current_time)
        self.app.set_clock(lambda: self.current_time)

        self.org_id = "org_motor_freshness"
        self.app.register_organization(self.org_id, "Motor Freshness Corp")

        self.admin_user = self.app.register_user(
            "admin-fresh", "admin@freshness.com", "Admin Freshness"
        )
        self.app.set_user_credentials("admin-fresh", "fresh-secret-pass")
        self.app.add_user_to_organization(
            "admin-fresh", self.org_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in("admin-fresh", "fresh-secret-pass")

        self.machine_id = "machine-freshness-01"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Freshness Test Motor",
            session_token=self.admin_session.session_token,
        )

        self.source_id = "sensor-sim-fresh"
        self.credential = "cred-secret-fresh-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=["rpm", "temperature"],
            credential=self.credential,
            session_token=self.admin_session.session_token,
        )

    def test_registered_channel_never_received_readings_shows_as_awaiting_data(self) -> None:
        """A registered channel that has never received a valid reading shows awaiting_data with value=None."""
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertIn("rpm", twin.channels)
        snapshot = twin.channels["rpm"]
        self.assertEqual(snapshot.channel, "rpm")
        self.assertIsNone(snapshot.value)
        self.assertEqual(snapshot.freshness, "awaiting_data")
        self.assertEqual(snapshot.status, "awaiting_data")
        self.assertFalse(snapshot.is_fresh)
        self.assertFalse(snapshot.is_stale)
        self.assertEqual(snapshot.unit, "RPM")
        self.assertEqual(snapshot.source_id, self.source_id)
        self.assertEqual(snapshot.provenance, "simulated")
        self.assertEqual(snapshot.observed_at, "")

    def test_fresh_reading_within_pilot_limit(self) -> None:
        """A reading observed within 3 reporting intervals (3.0s) is marked fresh."""
        self.app.ingest_reading(
            event_id="evt-fresh-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )

        # Advance clock to 2.0s after observation (within 3.0s limit)
        self.current_time = self.t0 + timedelta(seconds=2.0)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        snapshot = twin.channels["rpm"]
        self.assertEqual(snapshot.value, 1750.0)
        self.assertEqual(snapshot.freshness, "fresh")
        self.assertTrue(snapshot.is_fresh)
        self.assertFalse(snapshot.is_stale)
        self.assertEqual(snapshot.status, "fresh")
        self.assertEqual(snapshot.observed_at, "2026-11-24T16:00:00Z")

    def test_exact_freshness_boundary_is_fresh(self) -> None:
        """At exactly 3 reporting intervals (age == 3.0s), the reading is NOT older than the limit and remains fresh."""
        self.app.ingest_reading(
            event_id="evt-boundary-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )

        # Exact boundary: 3.0s elapsed (3.0 * 1.0s interval)
        self.current_time = self.t0 + timedelta(seconds=3.0)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        snapshot = twin.channels["rpm"]
        self.assertEqual(snapshot.freshness, "fresh")
        self.assertTrue(snapshot.is_fresh)
        self.assertFalse(snapshot.is_stale)
        self.assertEqual(snapshot.value, 1750.0)

    def test_reading_becomes_stale_without_another_packet(self) -> None:
        """When clock advances past the limit (> 3.0s), the reading becomes stale without receiving any new packet."""
        self.app.ingest_reading(
            event_id="evt-stale-01",
            source_id=self.source_id,
            channel="rpm",
            value=1820.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )

        # 1. Initially fresh at t0 + 1.0s
        self.current_time = self.t0 + timedelta(seconds=1.0)
        twin_fresh = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_fresh.channels["rpm"].freshness, "fresh")

        # 2. Advance clock past 3.0s limit (to 3.05s) WITHOUT ingesting any new packet
        self.current_time = self.t0 + timedelta(seconds=3.05)
        twin_stale = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_stale)
        snapshot = twin_stale.channels["rpm"]
        self.assertEqual(snapshot.freshness, "stale")
        self.assertTrue(snapshot.is_stale)
        self.assertFalse(snapshot.is_fresh)
        self.assertEqual(snapshot.status, "stale")

        # Value and timestamp remain visible
        self.assertEqual(snapshot.value, 1820.0)
        self.assertEqual(snapshot.observed_at, "2026-11-24T16:00:00Z")

    def test_zero_rpm_remains_valid_reading_and_distinguishable(self) -> None:
        """A valid zero RPM reading is accepted, computes freshness, and is distinguishable from awaiting data."""
        self.app.ingest_reading(
            event_id="evt-zero-01",
            source_id=self.source_id,
            channel="rpm",
            value=0.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )

        # Fresh zero RPM reading
        self.current_time = self.t0 + timedelta(seconds=1.5)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        snapshot = twin.channels["rpm"]
        self.assertEqual(snapshot.value, 0.0)
        self.assertIsNotNone(snapshot.value)
        self.assertEqual(snapshot.freshness, "fresh")
        self.assertTrue(snapshot.is_fresh)

        # Stale zero RPM reading: value remains 0.0, freshness becomes stale
        self.current_time = self.t0 + timedelta(seconds=4.0)
        twin_stale = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_stale.channels["rpm"].value, 0.0)
        self.assertEqual(twin_stale.channels["rpm"].freshness, "stale")
        self.assertTrue(twin_stale.channels["rpm"].is_stale)

    def test_reading_twin_leaves_stored_telemetry_unchanged(self) -> None:
        """Calling get_twin_state computes freshness dynamically and leaves stored telemetry history unchanged."""
        obs = self.app.ingest_reading(
            event_id="evt-read-noop-01",
            source_id=self.source_id,
            channel="rpm",
            value=1650.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )
        stored_observations = list(self.app.telemetry.get_observations())
        self.assertEqual(len(stored_observations), 1)

        # Read twin state multiple times across different clock states
        for sec in [1.0, 2.5, 3.0, 5.0, 10.0]:
            self.current_time = self.t0 + timedelta(seconds=sec)
            twin = self.app.get_twin_state(
                self.machine_id, session_token=self.admin_session.session_token
            )
            self.assertIsNotNone(twin)

        # Verify stored telemetry observations are completely unchanged
        observations_after = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_after), 1)
        self.assertEqual(observations_after[0], obs)

    def test_custom_reporting_interval_freshness_limit(self) -> None:
        """Freshness limit scales with expected reporting interval (e.g. 2.0s interval -> 6.0s freshness limit)."""
        custom_profile = ChannelProfile(
            channel_key="rpm",
            version="2.0.0-slow",
            canonical_unit="RPM",
            accepted_unit_aliases=("RPM", "rpm"),
            expected_reporting_interval_seconds=2.0,  # 2.0s interval -> 6.0s limit
        )
        self.app.telemetry.register_channel_profile(custom_profile, machine_id=self.machine_id)

        self.app.ingest_reading(
            event_id="evt-custom-interval-01",
            source_id=self.source_id,
            channel="rpm",
            value=1720.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.credential,
        )

        # At 5.0s: age (5.0s) <= 6.0s -> fresh
        self.current_time = self.t0 + timedelta(seconds=5.0)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["rpm"].freshness, "fresh")
        self.assertTrue(twin.channels["rpm"].is_fresh)

        # At exactly 6.0s: boundary -> fresh
        self.current_time = self.t0 + timedelta(seconds=6.0)
        twin_bound = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_bound.channels["rpm"].freshness, "fresh")

        # At 6.1s: age (6.1s) > 6.0s -> stale
        self.current_time = self.t0 + timedelta(seconds=6.1)
        twin_stale = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_stale.channels["rpm"].freshness, "stale")
        self.assertTrue(twin_stale.channels["rpm"].is_stale)
        self.assertEqual(twin_stale.channels["rpm"].value, 1720.0)
        self.assertEqual(twin_stale.channels["rpm"].observed_at, "2026-11-24T16:00:00Z")


class TestEvidenceWindowConstruction(unittest.TestCase):
    """Test suite for Checkpoint 03E internal evidence window construction and late arrival stability."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app = DigitalTwinApp(clock=lambda: self.current_time)
        self.app.set_clock(lambda: self.current_time)

        self.org_id = "org_motor_windows"
        self.app.register_organization(self.org_id, "Motor Windows Corp")

        self.admin_user = self.app.register_user(
            "admin-win", "admin@windows.com", "Admin Windows"
        )
        self.app.set_user_credentials("admin-win", "win-secret-pass")
        self.app.add_user_to_organization(
            "admin-win", self.org_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in("admin-win", "win-secret-pass")

        # Machine Alpha
        self.machine_alpha = "machine-win-alpha"
        self.app.register_machine(
            self.machine_alpha,
            self.org_id,
            "Window Test Motor Alpha",
            session_token=self.admin_session.session_token,
        )
        self.source_alpha = "sensor-sim-alpha"
        self.cred_alpha = "cred-secret-alpha-win"
        self.app.bind_source(
            source_id=self.source_alpha,
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=["rpm", "temperature"],
            credential=self.cred_alpha,
            session_token=self.admin_session.session_token,
        )

        # Machine Beta (for machine isolation tests)
        self.machine_beta = "machine-win-beta"
        self.app.register_machine(
            self.machine_beta,
            self.org_id,
            "Window Test Motor Beta",
            session_token=self.admin_session.session_token,
        )
        self.source_beta = "sensor-sim-beta"
        self.cred_beta = "cred-secret-beta-win"
        self.app.bind_source(
            source_id=self.source_beta,
            machine_id=self.machine_beta,
            source_type="simulated",
            permitted_channels=["rpm"],
            credential=self.cred_beta,
            session_token=self.admin_session.session_token,
        )

    def _assert_denied_without_reading_telemetry(
        self,
        *,
        machine_id: str,
        session_token: Optional[str],
        start_time: str = "2026-11-24T16:00:00Z",
        end_time: str = "2026-11-24T16:00:05Z",
        cutoff_time: str = "2026-11-24T16:00:10Z",
    ) -> None:
        """Helper to verify that denied calls return no window (None) and never access telemetry history."""
        history_accessed = False
        orig_get_observations = self.app.telemetry.get_observations

        def spy_get_observations():
            nonlocal history_accessed
            history_accessed = True
            return orig_get_observations()

        self.app.telemetry.get_observations = spy_get_observations
        try:
            window = self.app.build_evidence_window(
                machine_id=machine_id,
                start_time=start_time,
                end_time=end_time,
                cutoff_time=cutoff_time,
                session_token=session_token,
            )
            self.assertIsNone(window, "Denied call must return no window (None)")
            self.assertFalse(
                history_accessed, "Denied call must never read telemetry history"
            )
        finally:
            self.app.telemetry.get_observations = orig_get_observations

    def test_evidence_window_records_all_required_metadata(self) -> None:
        """Evidence window records machine, run scope, time bounds, cutoff, observation references, provenance, and profile version."""
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-meta-01",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred_alpha,
        )

        self.current_time = self.t0 + timedelta(seconds=3)
        self.app.ingest_reading(
            event_id="evt-meta-02",
            source_id=self.source_alpha,
            channel="rpm",
            value=1760.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred_alpha,
        )

        start_time = "2026-11-24T16:00:00Z"
        end_time = "2026-11-24T16:00:05Z"
        cutoff_time = "2026-11-24T16:00:10Z"

        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        self.assertEqual(window.machine_id, self.machine_alpha)
        self.assertEqual(window.run_scope, "live")
        self.assertEqual(window.start_time, start_time)
        self.assertEqual(window.end_time, end_time)
        self.assertEqual(window.cutoff_time, cutoff_time)
        expected_ids = (
            (self.source_alpha, "live", "evt-meta-01"),
            (self.source_alpha, "live", "evt-meta-02"),
        )
        self.assertEqual(window.observation_ids, expected_ids)
        self.assertEqual(tuple(r.identity for r in window.references), expected_ids)
        self.assertEqual(window.references[0].provenance, "simulated")
        self.assertEqual(window.references[0].profile_version, "1.0.0")
        self.assertEqual(window.references[1].provenance, "simulated")
        self.assertEqual(window.references[1].profile_version, "1.0.0")
        self.assertEqual(window.source_provenance, "simulated")
        self.assertEqual(window.profile_version, "1.0.0")
        self.assertEqual(window.channel, "rpm")
        self.assertEqual(window.observations_count, 2)
        self.assertFalse(window.is_empty)
        self.assertTrue(window.contains_observation((self.source_alpha, "live", "evt-meta-01")))
        self.assertTrue(window.contains_observation("evt-meta-01"))
        self.assertTrue(window.contains_observation("evt-meta-02"))
        self.assertFalse(window.contains_observation("evt-meta-unknown"))

    def test_inclusive_start_time_boundary(self) -> None:
        """Readings observed at or after start are included; readings observed before start are excluded."""
        start_time = "2026-11-24T16:00:02Z"
        end_time = "2026-11-24T16:00:05Z"
        cutoff_time = "2026-11-24T16:00:10Z"

        # Reading just before start (16:00:01.999Z) -> excluded
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-before-start",
            source_id=self.source_alpha,
            channel="rpm",
            value=1700.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01.999Z",
            credential=self.cred_alpha,
        )

        # Reading exactly at start (16:00:02.000Z) -> included
        self.current_time = self.t0 + timedelta(seconds=2)
        self.app.ingest_reading(
            event_id="evt-at-start",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02.000Z",
            credential=self.cred_alpha,
        )

        # Reading inside window (16:00:03.000Z) -> included
        self.current_time = self.t0 + timedelta(seconds=3)
        self.app.ingest_reading(
            event_id="evt-inside-window",
            source_id=self.source_alpha,
            channel="rpm",
            value=1760.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:03.000Z",
            credential=self.cred_alpha,
        )

        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        expected_ids = (
            (self.source_alpha, "live", "evt-at-start"),
            (self.source_alpha, "live", "evt-inside-window"),
        )
        self.assertEqual(window.observation_ids, expected_ids)
        self.assertNotIn((self.source_alpha, "live", "evt-before-start"), window.observation_ids)
        self.assertIn((self.source_alpha, "live", "evt-at-start"), window.observation_ids)

    def test_exclusive_end_time_boundary(self) -> None:
        """Readings observed before end are included; readings observed at or after end are excluded."""
        start_time = "2026-11-24T16:00:00Z"
        end_time = "2026-11-24T16:00:05Z"
        cutoff_time = "2026-11-24T16:00:10Z"

        # Reading inside window before end (16:00:04.999Z) -> included
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-before-end",
            source_id=self.source_alpha,
            channel="rpm",
            value=1740.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:04.999Z",
            credential=self.cred_alpha,
        )

        # Reading exactly at end (16:00:05.000Z) -> excluded (exclusive end)
        self.current_time = self.t0 + timedelta(seconds=2)
        self.app.ingest_reading(
            event_id="evt-at-end",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:05.000Z",
            credential=self.cred_alpha,
        )

        # Reading after end (16:00:06.000Z) -> excluded
        self.current_time = self.t0 + timedelta(seconds=3)
        self.app.ingest_reading(
            event_id="evt-after-end",
            source_id=self.source_alpha,
            channel="rpm",
            value=1760.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:06.000Z",
            credential=self.cred_alpha,
        )

        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        self.assertEqual(window.observation_ids, ((self.source_alpha, "live", "evt-before-end"),))
        self.assertNotIn((self.source_alpha, "live", "evt-at-end"), window.observation_ids)
        self.assertNotIn((self.source_alpha, "live", "evt-after-end"), window.observation_ids)

    def test_processing_cutoff_boundary(self) -> None:
        """Readings received by processing cutoff are included; readings received after cutoff are excluded."""
        start_time = "2026-11-24T16:00:00Z"
        end_time = "2026-11-24T16:00:10Z"
        cutoff_time = "2026-11-24T16:00:05Z"

        # Reading 1: observed at 16:00:01Z, received at 16:00:03Z (<= cutoff) -> included
        self.current_time = datetime(2026, 11, 24, 16, 0, 3, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-before-cutoff",
            source_id=self.source_alpha,
            channel="rpm",
            value=1720.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred_alpha,
        )

        # Reading 2: observed at 16:00:02Z, received at exactly 16:00:05Z (== cutoff) -> included
        self.current_time = datetime(2026, 11, 24, 16, 0, 5, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-at-cutoff",
            source_id=self.source_alpha,
            channel="rpm",
            value=1730.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred_alpha,
        )

        # Reading 3: observed at 16:00:03Z (inside window), but received at 16:00:05.500Z (> cutoff) -> excluded
        self.current_time = datetime(2026, 11, 24, 16, 0, 5, 500000, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-after-cutoff",
            source_id=self.source_alpha,
            channel="rpm",
            value=1740.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred_alpha,
        )

        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        expected_ids = (
            (self.source_alpha, "live", "evt-before-cutoff"),
            (self.source_alpha, "live", "evt-at-cutoff"),
        )
        self.assertEqual(window.observation_ids, expected_ids)
        self.assertNotIn((self.source_alpha, "live", "evt-after-cutoff"), window.observation_ids)

    def test_reading_received_after_cutoff_is_excluded(self) -> None:
        """Focused test: a reading received after the cutoff is strictly excluded from the window."""
        start_time = "2026-11-24T16:00:00Z"
        end_time = "2026-11-24T16:00:05Z"
        cutoff_time = "2026-11-24T16:00:05Z"

        # Ingest reading 1 received before cutoff
        self.current_time = datetime(2026, 11, 24, 16, 0, 2, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-on-time",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred_alpha,
        )

        # Advance backend clock past cutoff to 16:00:08Z and ingest reading 2
        self.current_time = datetime(2026, 11, 24, 16, 0, 8, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-after-cutoff-late",
            source_id=self.source_alpha,
            channel="rpm",
            value=1760.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred_alpha,
        )

        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        self.assertEqual(window.observations_count, 1)
        self.assertEqual(window.references[0].identity, (self.source_alpha, "live", "evt-on-time"))
        self.assertTrue(window.contains_observation((self.source_alpha, "live", "evt-on-time")))
        self.assertFalse(window.contains_observation((self.source_alpha, "live", "evt-after-cutoff-late")))

        # Telemetry history records both observations
        history = self.app.telemetry.get_observations()
        self.assertEqual(len(history), 2)
        history_ids = [o.event_id for o in history]
        self.assertIn("evt-on-time", history_ids)
        self.assertIn("evt-after-cutoff-late", history_ids)

    def test_two_sources_can_reuse_same_event_id_without_ambiguous_references(self) -> None:
        """Two sources can reuse the same event ID; window references use full identity (source_id, run_scope, event_id) without ambiguity."""
        # Bind a second source to machine_alpha
        source_gamma = "sensor-sim-gamma"
        cred_gamma = "cred-secret-gamma-win"
        self.app.bind_source(
            source_id=source_gamma,
            machine_id=self.machine_alpha,
            source_type="physical",
            permitted_channels=["rpm"],
            credential=cred_gamma,
            session_token=self.admin_session.session_token,
        )

        # Source Alpha emits event with ID "evt-shared-999"
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-shared-999",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred_alpha,
        )

        # Source Gamma emits event with the SAME event ID "evt-shared-999"
        self.current_time = self.t0 + timedelta(seconds=2)
        self.app.ingest_reading(
            event_id="evt-shared-999",
            source_id=source_gamma,
            channel="rpm",
            value=1755.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02Z",
            credential=cred_gamma,
        )

        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        self.assertEqual(window.observations_count, 2)

        ref_alpha = window.references[0]
        ref_gamma = window.references[1]

        # Full observation identities distinguish them unambiguously
        self.assertEqual(ref_alpha.identity, (self.source_alpha, "live", "evt-shared-999"))
        self.assertEqual(ref_gamma.identity, (source_gamma, "live", "evt-shared-999"))

        # Provenance is preserved per observation
        self.assertEqual(ref_alpha.provenance, "simulated")
        self.assertEqual(ref_gamma.provenance, "physical")

        # References are non-equal despite identical event_id
        self.assertNotEqual(ref_alpha, ref_gamma)
        self.assertTrue(window.contains_observation((self.source_alpha, "live", "evt-shared-999")))
        self.assertTrue(window.contains_observation((source_gamma, "live", "evt-shared-999")))

        # Mixed provenance across observations results in window-level summary None
        self.assertIsNone(
            window.source_provenance,
            "Window-level source_provenance must be None when observations have mixed provenance",
        )
        # All observations agree on profile_version "1.0.0", so summary field reflects agreement
        self.assertEqual(window.profile_version, "1.0.0")

    def test_profile_change_leaves_earlier_observations_labelled_with_original_version(self) -> None:
        """A channel profile change leaves earlier observations labelled with their original version."""
        # 1. Ingest reading under initial profile v1.0.0
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-profile-v1",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred_alpha,
        )

        # 2. Register updated profile v2.0.0
        v2_profile = ChannelProfile(
            channel_key="rpm",
            canonical_unit="RPM",
            version="2.0.0",
            expected_reporting_interval_seconds=0.5,
        )
        self.app.telemetry.register_channel_profile(v2_profile, machine_id=self.machine_alpha)

        # 3. Ingest reading under profile v2.0.0
        self.current_time = self.t0 + timedelta(seconds=3)
        self.app.ingest_reading(
            event_id="evt-profile-v2",
            source_id=self.source_alpha,
            channel="rpm",
            value=1760.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred_alpha,
        )

        # 4. Telemetry history preserves individual profile versions
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 2)
        self.assertEqual(observations[0].event_id, "evt-profile-v1")
        self.assertEqual(observations[0].profile_version, "1.0.0")
        self.assertEqual(observations[1].event_id, "evt-profile-v2")
        self.assertEqual(observations[1].profile_version, "2.0.0")

        # 5. Evidence window references preserve each observation's profile version
        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window)
        self.assertEqual(window.observations_count, 2)
        self.assertEqual(window.references[0].identity, (self.source_alpha, "live", "evt-profile-v1"))
        self.assertEqual(window.references[0].profile_version, "1.0.0")
        self.assertEqual(window.references[1].identity, (self.source_alpha, "live", "evt-profile-v2"))
        self.assertEqual(window.references[1].profile_version, "2.0.0")

        # Mixed profile versions across observations results in window-level summary None
        self.assertIsNone(
            window.profile_version,
            "Window-level profile_version must be None when observations have mixed profile versions",
        )
        # All observations agree on source_provenance "simulated", so summary field reflects agreement
        self.assertEqual(window.source_provenance, "simulated")

    def test_empty_evidence_window_has_no_observation_provenance(self) -> None:
        """An empty window contains no observations and returns None for both summary fields."""
        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
        )
        self.assertIsNotNone(window)
        self.assertTrue(window.is_empty)
        self.assertEqual(window.observations_count, 0)
        self.assertEqual(len(window.references), 0)
        self.assertIsNone(window.source_provenance, "Empty window must have source_provenance is None")
        self.assertIsNone(window.profile_version, "Empty window must have profile_version is None")

    def test_machine_isolation_excludes_other_machines(self) -> None:
        """Observations from another machine within the same time bounds and cutoff are strictly excluded."""
        self.current_time = self.t0 + timedelta(seconds=2)
        # Ingest reading for Machine Alpha
        self.app.ingest_reading(
            event_id="evt-alpha-only",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred_alpha,
        )

        # Ingest reading for Machine Beta in same time range
        self.app.ingest_reading(
            event_id="evt-beta-only",
            source_id=self.source_beta,
            channel="rpm",
            value=1800.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred_beta,
        )

        # Build window for Machine Alpha
        window_alpha = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
        )

        self.assertIsNotNone(window_alpha)
        self.assertEqual(window_alpha.observation_ids, ((self.source_alpha, "live", "evt-alpha-only"),))
        self.assertNotIn((self.source_beta, "live", "evt-beta-only"), window_alpha.observation_ids)

        # Build window for Machine Beta
        window_beta = self.app.build_evidence_window(
            machine_id=self.machine_beta,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
        )
        self.assertIsNotNone(window_beta)
        self.assertEqual(window_beta.observation_ids, ((self.source_beta, "live", "evt-beta-only"),))
        self.assertNotIn((self.source_alpha, "live", "evt-alpha-only"), window_beta.observation_ids)

    def test_run_scope_isolation_excludes_other_run_scopes(self) -> None:
        """Observations with another run scope (e.g. replay) are strictly excluded from the live window."""
        self.current_time = self.t0 + timedelta(seconds=2)
        # Ingest live observation
        self.app.ingest_reading(
            event_id="evt-live-01",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02Z",
            run_scope="live",
            credential=self.cred_alpha,
        )

        # Ingest replay observation for same machine and source in same time window
        self.app.ingest_reading(
            event_id="evt-replay-01",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:03Z",
            run_scope="replay",
            credential=self.cred_alpha,
        )

        window_live = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
            run_scope="live",
        )

        self.assertIsNotNone(window_live)
        self.assertEqual(window_live.observation_ids, ((self.source_alpha, "live", "evt-live-01"),))
        self.assertNotIn((self.source_alpha, "replay", "evt-replay-01"), window_live.observation_ids)

    def test_late_reading_inside_window_leaves_captured_window_unchanged(self) -> None:
        """A late reading inside the observation window appears in history and leaves already captured window unchanged."""
        start_time = "2026-11-24T16:00:00Z"
        end_time = "2026-11-24T16:00:05Z"
        cutoff_time = "2026-11-24T16:00:05Z"

        # Step 1: Ingest on-time reading at t0 + 2s
        self.current_time = self.t0 + timedelta(seconds=2)
        self.app.ingest_reading(
            event_id="evt-ontime-01",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred_alpha,
        )

        # Step 2: Build and capture the EvidenceWindow instance at processing cutoff
        captured_window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )
        self.assertIsNotNone(captured_window)
        expected_ontime = ((self.source_alpha, "live", "evt-ontime-01"),)
        self.assertEqual(captured_window.observation_ids, expected_ontime)
        self.assertEqual(captured_window.observations_count, 1)

        # Step 3: Advance clock past cutoff (to t0 + 15s) and ingest a late reading
        # Its observation time (16:00:02Z) falls INSIDE the window [16:00:00Z, 16:00:05Z)
        self.current_time = self.t0 + timedelta(seconds=15)
        late_obs = self.app.ingest_reading(
            event_id="evt-late-02",
            source_id=self.source_alpha,
            channel="rpm",
            value=1770.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred_alpha,
        )

        # Step 4: Verify late reading appears in telemetry history
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 2)
        self.assertEqual(observations[1].event_id, "evt-late-02")
        self.assertEqual(observations[1].observed_at, "2026-11-24T16:00:02Z")

        # Step 5: Verify the ALREADY CAPTURED evidence window instance is completely unchanged
        self.assertEqual(captured_window.observation_ids, expected_ontime)
        self.assertEqual(captured_window.observations_count, 1)
        self.assertFalse(captured_window.contains_observation("evt-late-02"))
        self.assertFalse(captured_window.contains_observation((self.source_alpha, "live", "evt-late-02")))

        # Step 6: Rebuilding the window with the original cutoff also excludes the late reading
        rebuilt_window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            session_token=self.admin_session.session_token,
        )
        self.assertIsNotNone(rebuilt_window)
        self.assertEqual(rebuilt_window.observation_ids, expected_ontime)
        self.assertNotIn((self.source_alpha, "live", "evt-late-02"), rebuilt_window.observation_ids)

        # Note: A new window with an updated cutoff that includes the late receipt time can capture it
        updated_cutoff_window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time=start_time,
            end_time=end_time,
            cutoff_time="2026-11-24T16:00:20Z",
            session_token=self.admin_session.session_token,
        )
        self.assertIsNotNone(updated_cutoff_window)
        self.assertEqual(
            updated_cutoff_window.observation_ids,
            (
                (self.source_alpha, "live", "evt-ontime-01"),
                (self.source_alpha, "live", "evt-late-02"),
            ),
        )

    def test_invalid_time_bounds_rejected(self) -> None:
        """When start_time >= end_time, building an evidence window raises ValueError."""
        with self.assertRaises(ValueError) as ctx:
            self.app.build_evidence_window(
                machine_id=self.machine_alpha,
                start_time="2026-11-24T16:00:10Z",
                end_time="2026-11-24T16:00:05Z",
                cutoff_time="2026-11-24T16:00:15Z",
                session_token=self.admin_session.session_token,
            )
        self.assertIn("start_time", str(ctx.exception))
        self.assertIn("must be before end_time", str(ctx.exception))

    def test_evidence_window_is_frozen_immutable(self) -> None:
        """EvidenceWindow is a frozen dataclass; attempting attribute mutation raises FrozenInstanceError."""
        window = self.app.build_evidence_window(
            machine_id=self.machine_alpha,
            start_time="2026-11-24T16:00:00Z",
            end_time="2026-11-24T16:00:05Z",
            cutoff_time="2026-11-24T16:00:10Z",
            session_token=self.admin_session.session_token,
        )
        self.assertIsNotNone(window)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            window.references = ()  # type: ignore[misc]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            window.machine_id = "tampered"  # type: ignore[misc]

    def test_omitted_token_denied_returns_no_window_and_never_reads_telemetry(self) -> None:
        """Omitted or None session token returns no window (None) and never reads telemetry history."""
        # 1. Verification with explicit session_token=None
        self._assert_denied_without_reading_telemetry(
            machine_id=self.machine_alpha,
            session_token=None,
        )

        # 2. Verification when omitting session_token argument entirely
        history_accessed = False
        orig_get_observations = self.app.telemetry.get_observations

        def spy_get_observations():
            nonlocal history_accessed
            history_accessed = True
            return orig_get_observations()

        self.app.telemetry.get_observations = spy_get_observations
        try:
            window = self.app.build_evidence_window(
                machine_id=self.machine_alpha,
                start_time="2026-11-24T16:00:00Z",
                end_time="2026-11-24T16:00:05Z",
                cutoff_time="2026-11-24T16:00:10Z",
            )
            self.assertIsNone(window)
            self.assertFalse(history_accessed, "Omitted token must never read telemetry history")
        finally:
            self.app.telemetry.get_observations = orig_get_observations

    def test_unknown_token_denied_returns_no_window_and_never_reads_telemetry(self) -> None:
        """Unknown session token returns no window (None) and never reads telemetry history."""
        self._assert_denied_without_reading_telemetry(
            machine_id=self.machine_alpha,
            session_token="synthetic-unknown-session-token-xyz",
        )

    def test_expired_token_denied_returns_no_window_and_never_reads_telemetry(self) -> None:
        """Expired session token returns no window (None) and never reads telemetry history."""
        # Advance clock past session TTL (3600 seconds)
        self.current_time = self.t0 + timedelta(seconds=3601)
        self._assert_denied_without_reading_telemetry(
            machine_id=self.machine_alpha,
            session_token=self.admin_session.session_token,
        )

    def test_foreign_organization_session_denied_returns_no_window_and_never_reads_telemetry(self) -> None:
        """Valid session from another organization returns no window (None) and never reads telemetry history."""
        foreign_admin = self.app.register_user(
            "foreign-admin-win", "foreign@corp.com", "Foreign Admin"
        )
        self.app.set_user_credentials("foreign-admin-win", "foreign-pass")
        self.app.register_organization("org_foreign_win", "Foreign Corp")
        self.app.add_user_to_organization(
            "foreign-admin-win", "org_foreign_win", role="organization_admin"
        )
        foreign_session = self.app.sign_in("foreign-admin-win", "foreign-pass")

        self._assert_denied_without_reading_telemetry(
            machine_id=self.machine_alpha,
            session_token=foreign_session.session_token,
        )

    def test_ordinary_member_session_denied_returns_no_window_and_never_reads_telemetry(self) -> None:
        """Ordinary member (non-admin) session returns no window (None) and never reads telemetry history."""
        self.app.register_user("member-win", "member@windows.com", "Member Windows")
        self.app.set_user_credentials("member-win", "member-pass")
        self.app.add_user_to_organization("member-win", self.org_id, role="member")
        member_session = self.app.sign_in("member-win", "member-pass")

        self._assert_denied_without_reading_telemetry(
            machine_id=self.machine_alpha,
            session_token=member_session.session_token,
        )

    def test_unknown_machine_denied_returns_no_window_and_never_reads_telemetry(self) -> None:
        """Unknown machine request returns no window (None) and never reads telemetry history."""
        self._assert_denied_without_reading_telemetry(
            machine_id="unknown-machine-9999",
            session_token=self.admin_session.session_token,
        )

    def test_authorized_session_builds_window_and_reads_telemetry(self) -> None:
        """Authorized owning organization admin session builds window and accesses telemetry history."""
        history_accessed = False
        orig_get_observations = self.app.telemetry.get_observations

        def spy_get_observations():
            nonlocal history_accessed
            history_accessed = True
            return orig_get_observations()

        self.app.telemetry.get_observations = spy_get_observations
        try:
            window = self.app.build_evidence_window(
                machine_id=self.machine_alpha,
                start_time="2026-11-24T16:00:00Z",
                end_time="2026-11-24T16:00:05Z",
                cutoff_time="2026-11-24T16:00:10Z",
                session_token=self.admin_session.session_token,
            )
            self.assertIsNotNone(window)
            self.assertEqual(window.machine_id, self.machine_alpha)
            self.assertTrue(history_accessed, "Authorized call must read telemetry history")
        finally:
            self.app.telemetry.get_observations = orig_get_observations


class TestTemperatureChannelValidation(unittest.TestCase):
    """Test suite for Checkpoint 03F versioned temperature profile and validation."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app = DigitalTwinApp(clock=lambda: self.current_time)
        self.app.set_clock(lambda: self.current_time)

        self.org_id = "org_motor_temp"
        self.app.register_organization(self.org_id, "Motor Temp Corp")

        self.admin_user = self.app.register_user(
            "admin-temp", "admin@temp.com", "Admin Temp"
        )
        self.app.set_user_credentials("admin-temp", "temp-pass")
        self.app.add_user_to_organization(
            "admin-temp", self.org_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in("admin-temp", "temp-pass")

        self.machine_id = "machine-temp-01"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Motor Temperature Unit",
            session_token=self.admin_session.session_token,
        )
        self.source_id = "sensor-temp-sim"
        self.cred = "cred-secret-temp"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=["rpm", "temperature"],
            credential=self.cred,
            session_token=self.admin_session.session_token,
        )

    def test_default_simulated_temperature_profile_attributes(self) -> None:
        """Default simulated temperature profile has expected canonical unit, aliases, interval, and measurement point."""
        prof = DEFAULT_SIMULATED_TEMPERATURE_PROFILE
        self.assertEqual(prof.channel_key, "temperature")
        self.assertEqual(prof.version, "1.0.0")
        self.assertEqual(prof.canonical_unit, "°C")
        self.assertEqual(prof.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(prof.measurement_quantity, "temperature")
        self.assertEqual(prof.measurement_point, "motor_housing")
        self.assertIsNone(prof.plausibility_bounds)

        # Documented unit variants are accepted
        self.assertTrue(prof.is_unit_accepted("°C"))
        self.assertTrue(prof.is_unit_accepted("degC"))
        self.assertTrue(prof.is_unit_accepted("deg C"))
        self.assertTrue(prof.is_unit_accepted("C"))
        self.assertTrue(prof.is_unit_accepted("c"))
        self.assertTrue(prof.is_unit_accepted("Celsius"))
        self.assertTrue(prof.is_unit_accepted("celsius"))
        self.assertTrue(prof.is_unit_accepted("degree Celsius"))
        self.assertTrue(prof.is_unit_accepted("degrees Celsius"))

        # Incompatible units are rejected
        self.assertFalse(prof.is_unit_accepted("RPM"))
        self.assertFalse(prof.is_unit_accepted("Fahrenheit"))
        self.assertFalse(prof.is_unit_accepted("degF"))
        self.assertFalse(prof.is_unit_accepted("K"))
        self.assertFalse(prof.is_unit_accepted("Kelvin"))

    def test_registered_temperature_channel_shows_awaiting_data_before_first_valid_reading(self) -> None:
        """Registered temperature channel displays awaiting data before any valid reading is ingested."""
        # Ingest an RPM reading first
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-rpm-init",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        # RPM is active and fresh
        self.assertIn("rpm", twin.channels)
        self.assertEqual(twin.channels["rpm"].value, 1750.0)
        self.assertEqual(twin.channels["rpm"].freshness, "fresh")

        # Temperature channel is registered through the binding but has no readings yet
        self.assertIn("temperature", twin.channels)
        temp_snap = twin.channels["temperature"]
        self.assertEqual(temp_snap.freshness, "awaiting_data")
        self.assertIsNone(temp_snap.value)
        self.assertEqual(temp_snap.unit, "°C")
        self.assertEqual(temp_snap.observed_at, "")

    def test_valid_celsius_reading_reaches_temperature_channel_without_changing_rpm(self) -> None:
        """A valid Celsius reading updates the temperature channel while leaving RPM intact."""
        # 1. Establish valid RPM snapshot
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-rpm-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        # 2. Ingest valid temperature reading in degrees Celsius
        self.current_time = self.t0 + timedelta(seconds=2)
        temp_obs = self.app.ingest_reading(
            event_id="evt-temp-01",
            source_id=self.source_id,
            channel="temperature",
            value=65.5,
            unit="°C",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(temp_obs.channel, "temperature")
        self.assertEqual(temp_obs.value, 65.5)
        self.assertEqual(temp_obs.unit, "°C")

        # 3. Verify twin state: temperature is updated, RPM is completely unchanged
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        temp_snap = twin.channels["temperature"]
        self.assertEqual(temp_snap.value, 65.5)
        self.assertEqual(temp_snap.unit, "°C")
        self.assertEqual(temp_snap.freshness, "fresh")
        self.assertEqual(temp_snap.observed_at, "2026-11-24T16:00:02Z")

        rpm_snap = twin.channels["rpm"]
        self.assertEqual(rpm_snap.value, 1750.0)
        self.assertEqual(rpm_snap.unit, "RPM")
        self.assertEqual(rpm_snap.observed_at, "2026-11-24T16:00:01Z")

        # 4. Ingest second temperature reading using unit alias "degrees Celsius"
        self.current_time = self.t0 + timedelta(seconds=3)
        self.app.ingest_reading(
            event_id="evt-temp-02",
            source_id=self.source_id,
            channel="temperature",
            value=66.2,
            unit="degrees Celsius",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred,
        )
        twin2 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin2.channels["temperature"].value, 66.2)
        self.assertEqual(twin2.channels["rpm"].value, 1750.0)

    def test_incompatible_unit_leaves_history_and_twin_unchanged(self) -> None:
        """Incompatible units leave telemetry history and twin state unchanged, and allow corrected retry."""
        # Establish valid baseline
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-temp-base",
            source_id=self.source_id,
            channel="temperature",
            value=60.0,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        observations_before = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_before), 1)

        # Attempting incompatible units raises ValueError
        for bad_unit in ("RPM", "Fahrenheit", "degF", "K", "Kelvin", "", "   "):
            with self.subTest(bad_unit=bad_unit):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id="evt-temp-bad-unit",
                        source_id=self.source_id,
                        channel="temperature",
                        value=72.0,
                        unit=bad_unit,
                        observed_at="2026-11-24T16:00:02Z",
                        credential=self.cred,
                    )

        # Telemetry history remains unchanged
        observations_after = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_after), 1)

        # Twin state remains unchanged
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["temperature"].value, 60.0)

        # Corrected reading using the same event ID succeeds
        corrected = self.app.ingest_reading(
            event_id="evt-temp-bad-unit",
            source_id=self.source_id,
            channel="temperature",
            value=72.0,
            unit="°C",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(corrected.value, 72.0)
        twin_corrected = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_corrected.channels["temperature"].value, 72.0)

    def test_non_finite_values_leave_history_and_twin_unchanged(self) -> None:
        """Non-finite values (NaN, infinity, bool, string, None) leave history and twin unchanged."""
        # Establish valid baseline
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-temp-base-2",
            source_id=self.source_id,
            channel="temperature",
            value=55.0,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        history_count = len(self.app.telemetry.get_observations())
        self.assertEqual(history_count, 1)

        bad_values = (
            float("nan"),
            float("inf"),
            float("-inf"),
            True,
            False,
            "hot",
            None,
        )

        for bad_val in bad_values:
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id="evt-temp-bad-val",
                        source_id=self.source_id,
                        channel="temperature",
                        value=bad_val,  # type: ignore[arg-type]
                        unit="°C",
                        observed_at="2026-11-24T16:00:02Z",
                        credential=self.cred,
                    )

        # History and twin remain intact
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["temperature"].value, 55.0)

        # Corrected reading can reuse the event ID
        corrected = self.app.ingest_reading(
            event_id="evt-temp-bad-val",
            source_id=self.source_id,
            channel="temperature",
            value=58.0,
            unit="°C",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(corrected.value, 58.0)
        twin_corrected = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_corrected.channels["temperature"].value, 58.0)

    def test_temperature_plausibility_bounds_when_explicitly_configured(self) -> None:
        """Plausibility bounds apply only when explicitly configured on the temperature profile."""
        # Configure synthetic plausibility bounds: 0.0 to 120.0 °C
        bounded_profile = ChannelProfile(
            channel_key="temperature",
            version="1.1.0",
            canonical_unit="°C",
            accepted_unit_aliases=("°C", "celsius", "degC", "degrees Celsius"),
            expected_reporting_interval_seconds=1.0,
            plausibility_bounds=(0.0, 120.0),
            measurement_quantity="temperature",
            measurement_point="motor_housing",
        )
        self.app.telemetry.register_channel_profile(bounded_profile, machine_id=self.machine_id)

        # Ingest reading within bounds -> accepted
        self.current_time = self.t0 + timedelta(seconds=1)
        obs_valid = self.app.ingest_reading(
            event_id="evt-temp-bound-ok",
            source_id=self.source_id,
            channel="temperature",
            value=85.0,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.assertEqual(obs_valid.value, 85.0)
        self.assertEqual(obs_valid.profile_version, "1.1.0")

        # Ingest reading above bounds (140.0 °C) -> rejected
        self.current_time = self.t0 + timedelta(seconds=2)
        with self.assertRaises(ValueError) as ctx_high:
            self.app.ingest_reading(
                event_id="evt-temp-bound-high",
                source_id=self.source_id,
                channel="temperature",
                value=140.0,
                unit="°C",
                observed_at="2026-11-24T16:00:02Z",
                credential=self.cred,
            )
        self.assertIn("out of plausibility bounds", str(ctx_high.exception))

        # Ingest reading below bounds (-10.0 °C) -> rejected
        with self.assertRaises(ValueError) as ctx_low:
            self.app.ingest_reading(
                event_id="evt-temp-bound-low",
                source_id=self.source_id,
                channel="temperature",
                value=-10.0,
                unit="°C",
                observed_at="2026-11-24T16:00:02Z",
                credential=self.cred,
            )
        self.assertIn("out of plausibility bounds", str(ctx_low.exception))

        # Twin state reflects last valid reading (85.0 °C)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["temperature"].value, 85.0)

    def test_unbounded_temperature_profile_accepts_negative_and_high_temperatures(self) -> None:
        """The default unbounded temperature profile accepts negative and high operating temperatures."""
        # Negative temperature (e.g. ambient motor startup in freezing environment)
        self.current_time = self.t0 + timedelta(seconds=1)
        obs_neg = self.app.ingest_reading(
            event_id="evt-temp-neg",
            source_id=self.source_id,
            channel="temperature",
            value=-15.5,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.assertEqual(obs_neg.value, -15.5)

        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["temperature"].value, -15.5)

        # High temperature (e.g. overheating)
        self.current_time = self.t0 + timedelta(seconds=2)
        obs_high = self.app.ingest_reading(
            event_id="evt-temp-high",
            source_id=self.source_id,
            channel="temperature",
            value=135.0,
            unit="°C",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(obs_high.value, 135.0)

        twin2 = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin2.channels["temperature"].value, 135.0)


class TestVibrationChannelValidation(unittest.TestCase):
    """Test suite for Checkpoint 03G vibration channel profile and validation."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.clock = lambda: self.current_time

        self.app = DigitalTwinApp(clock=self.clock)
        self.org_id = "org_motor_corp"
        self.app.register_organization(self.org_id, "Motor Corp")

        self.admin = self.app.register_user("admin-01", "admin@motorcorp.com", "Admin")
        self.app.set_user_credentials("admin-01", "admin-secret")
        self.app.add_user_to_organization("admin-01", self.org_id, role="organization_admin")
        self.admin_session = self.app.sign_in("admin-01", "admin-secret")

        self.machine_id = "machine-motor-01"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Motor #1",
            session_token=self.admin_session.session_token,
        )

        self.source_id = "sensor-sim-01"
        self.cred = "cred-secret-01"
        # Permitted channels include rpm, temperature, and vibration
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration"),
            session_token=self.admin_session.session_token,
            credential=self.cred,
        )

    def test_default_simulated_vibration_profile_attributes(self) -> None:
        """Default simulated vibration profile has expected canonical unit, aliases, interval, axis, and window."""
        profile = self.app.telemetry.get_channel_profile("vibration")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.channel_key, "vibration")
        self.assertEqual(profile.version, "1.0.0")
        self.assertEqual(profile.canonical_unit, "m/s²")
        self.assertEqual(profile.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(profile.measurement_quantity, "acceleration_rms")
        self.assertEqual(profile.measurement_point, "motor_housing")
        self.assertEqual(profile.axis, "radial")
        self.assertEqual(profile.aggregation_window_seconds, 1.0)
        self.assertIsNone(profile.plausibility_bounds)
        self.assertIsNone(profile.upper_bound)

        # Check unit aliases
        self.assertTrue(profile.is_unit_accepted("m/s²"))
        self.assertTrue(profile.is_unit_accepted("m/s^2"))
        self.assertTrue(profile.is_unit_accepted("m/s2"))
        self.assertTrue(profile.is_unit_accepted("m / s^2"))
        self.assertTrue(profile.is_unit_accepted("m/s**2"))
        self.assertTrue(profile.is_unit_accepted("meters per second squared"))
        self.assertFalse(profile.is_unit_accepted("RPM"))
        self.assertFalse(profile.is_unit_accepted("°C"))
        self.assertFalse(profile.is_unit_accepted("m/s"))

    def test_registered_vibration_channel_shows_awaiting_data_before_first_valid_reading(self) -> None:
        """Registered vibration channel displays awaiting data before any valid reading is ingested."""
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertIn("vibration", twin.channels)
        snapshot = twin.channels["vibration"]
        self.assertEqual(snapshot.channel, "vibration")
        self.assertEqual(snapshot.freshness, "awaiting_data")
        self.assertIsNone(snapshot.value)
        self.assertEqual(snapshot.unit, "m/s²")
        self.assertEqual(snapshot.observed_at, "")

    def test_valid_vibration_reading_updates_only_its_own_channel(self) -> None:
        """A valid vibration reading updates only its own channel without altering RPM or temperature."""
        # 1. Ingest RPM reading
        self.app.ingest_reading(
            event_id="evt-rpm-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.cred,
        )

        # 2. Ingest Temperature reading
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-temp-01",
            source_id=self.source_id,
            channel="temperature",
            value=62.5,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        # 3. Ingest Vibration reading
        self.current_time = self.t0 + timedelta(seconds=2)
        obs_vib = self.app.ingest_reading(
            event_id="evt-vib-01",
            source_id=self.source_id,
            channel="vibration",
            value=2.45,
            unit="m/s²",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(obs_vib.value, 2.45)
        self.assertEqual(obs_vib.unit, "m/s²")
        self.assertEqual(obs_vib.channel, "vibration")

        # 4. Verify twin state: vibration is fresh and updated, rpm and temperature are intact
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertIn("vibration", twin.channels)
        self.assertEqual(twin.channels["vibration"].value, 2.45)
        self.assertEqual(twin.channels["vibration"].unit, "m/s²")
        self.assertEqual(twin.channels["vibration"].freshness, "fresh")
        self.assertEqual(twin.channels["rpm"].value, 1750.0)
        self.assertEqual(twin.channels["temperature"].value, 62.5)

        # Ingest valid zero vibration (stationary motor at rest)
        self.current_time = self.t0 + timedelta(seconds=3)
        obs_zero = self.app.ingest_reading(
            event_id="evt-vib-zero",
            source_id=self.source_id,
            channel="vibration",
            value=0.0,
            unit="m/s²",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred,
        )
        self.assertEqual(obs_zero.value, 0.0)
        twin_zero = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_zero.channels["vibration"].value, 0.0)
        self.assertEqual(twin_zero.channels["rpm"].value, 1750.0)
        self.assertEqual(twin_zero.channels["temperature"].value, 62.5)

    def test_incompatible_unit_leaves_history_and_twin_unchanged(self) -> None:
        """Incompatible units leave telemetry history and twin state unchanged, and allow corrected retry."""
        # Establish valid baseline
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-vib-base-1",
            source_id=self.source_id,
            channel="vibration",
            value=1.8,
            unit="m/s²",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        observations_before = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_before), 1)

        # Attempting incompatible units raises ValueError
        for bad_unit in ("RPM", "°C", "degC", "m/s", "mm/s", "Hz", "A", "volts", "", "   "):
            with self.subTest(bad_unit=bad_unit):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id="evt-vib-bad-unit",
                        source_id=self.source_id,
                        channel="vibration",
                        value=2.0,
                        unit=bad_unit,
                        observed_at="2026-11-24T16:00:02Z",
                        credential=self.cred,
                    )

        # Telemetry history remains unchanged
        observations_after = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_after), 1)

        # Twin state remains unchanged
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["vibration"].value, 1.8)

        # Corrected reading using the same event ID succeeds
        corrected = self.app.ingest_reading(
            event_id="evt-vib-bad-unit",
            source_id=self.source_id,
            channel="vibration",
            value=2.0,
            unit="m/s²",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(corrected.value, 2.0)
        twin_corrected = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_corrected.channels["vibration"].value, 2.0)

    def test_invalid_and_negative_values_leave_history_and_twin_unchanged(self) -> None:
        """Negative values and non-finite values leave history and twin unchanged, and permit corrected retry."""
        # Establish valid baseline
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-vib-base-2",
            source_id=self.source_id,
            channel="vibration",
            value=1.5,
            unit="m/s²",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        history_count = len(self.app.telemetry.get_observations())
        self.assertEqual(history_count, 1)

        bad_values = (
            -0.01,
            -1.5,
            -10.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            True,
            False,
            "fast",
            None,
        )

        for bad_val in bad_values:
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id="evt-vib-bad-val",
                        source_id=self.source_id,
                        channel="vibration",
                        value=bad_val,  # type: ignore[arg-type]
                        unit="m/s²",
                        observed_at="2026-11-24T16:00:02Z",
                        credential=self.cred,
                    )

        # History and twin remain intact
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["vibration"].value, 1.5)

        # Corrected reading can reuse the event ID
        corrected = self.app.ingest_reading(
            event_id="evt-vib-bad-val",
            source_id=self.source_id,
            channel="vibration",
            value=3.2,
            unit="m/s²",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(corrected.value, 3.2)
        twin_corrected = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_corrected.channels["vibration"].value, 3.2)

    def test_vibration_upper_plausibility_bounds_when_explicitly_configured(self) -> None:
        """Plausibility bounds apply only when explicitly configured on the vibration profile."""
        # Configure synthetic upper plausibility bound: 0.0 to 50.0 m/s²
        bounded_profile = ChannelProfile(
            channel_key="vibration",
            version="1.1.0",
            canonical_unit="m/s²",
            accepted_unit_aliases=("m/s²", "m/s^2", "m/s2"),
            expected_reporting_interval_seconds=1.0,
            plausibility_bounds=(0.0, 50.0),
            measurement_quantity="acceleration_rms",
            measurement_point="motor_housing",
            axis="radial",
            aggregation_window_seconds=1.0,
        )
        self.app.telemetry.register_channel_profile(bounded_profile, machine_id=self.machine_id)
        self.assertEqual(bounded_profile.upper_bound, 50.0)

        # Ingest reading within bounds -> accepted
        self.current_time = self.t0 + timedelta(seconds=1)
        obs_valid = self.app.ingest_reading(
            event_id="evt-vib-bound-ok",
            source_id=self.source_id,
            channel="vibration",
            value=35.0,
            unit="m/s²",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.assertEqual(obs_valid.value, 35.0)
        self.assertEqual(obs_valid.profile_version, "1.1.0")

        # Ingest reading exceeding upper bound (65.0 m/s²) -> rejected
        self.current_time = self.t0 + timedelta(seconds=2)
        with self.assertRaises(ValueError) as ctx_high:
            self.app.ingest_reading(
                event_id="evt-vib-bound-high",
                source_id=self.source_id,
                channel="vibration",
                value=65.0,
                unit="m/s²",
                observed_at="2026-11-24T16:00:02Z",
                credential=self.cred,
            )
        self.assertIn("out of plausibility bounds", str(ctx_high.exception))

        # Twin state reflects last valid reading (35.0 m/s²)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["vibration"].value, 35.0)

    def test_unbounded_vibration_profile_accepts_high_vibration_readings(self) -> None:
        """The default unbounded vibration profile accepts high fault-level vibration."""
        self.current_time = self.t0 + timedelta(seconds=1)
        obs_high = self.app.ingest_reading(
            event_id="evt-vib-high",
            source_id=self.source_id,
            channel="vibration",
            value=125.0,
            unit="m/s²",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.assertEqual(obs_high.value, 125.0)

        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["vibration"].value, 125.0)


class TestCurrentChannelValidation(unittest.TestCase):
    """Test suite for Checkpoint 03H motor-supply current profile and validation."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.clock = lambda: self.current_time

        self.app = DigitalTwinApp(clock=self.clock)
        self.org_id = "org_motor_corp"
        self.app.register_organization(self.org_id, "Motor Corp")

        self.admin = self.app.register_user("admin-01", "admin@motorcorp.com", "Admin")
        self.app.set_user_credentials("admin-01", "admin-secret")
        self.app.add_user_to_organization("admin-01", self.org_id, role="organization_admin")
        self.admin_session = self.app.sign_in("admin-01", "admin-secret")

        self.machine_id = "machine-motor-01"
        self.app.register_machine(
            self.machine_id,
            self.org_id,
            "Motor #1",
            session_token=self.admin_session.session_token,
        )

        self.source_id = "sensor-sim-01"
        self.cred = "cred-secret-01"
        # Permitted channels include rpm, temperature, vibration, and current
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.admin_session.session_token,
            credential=self.cred,
        )

    def test_default_simulated_current_profile_attributes(self) -> None:
        """Default simulated current profile has canonical unit A, aliases, interval, point, and aggregation window."""
        profile = self.app.telemetry.get_channel_profile("current")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.channel_key, "current")
        self.assertEqual(profile.version, "1.0.0")
        self.assertEqual(profile.canonical_unit, "A")
        self.assertEqual(profile.expected_reporting_interval_seconds, 1.0)
        self.assertEqual(profile.measurement_quantity, "current_rms")
        self.assertEqual(profile.measurement_point, "motor_supply")
        self.assertEqual(profile.aggregation_window_seconds, 1.0)
        self.assertIsNone(profile.plausibility_bounds)
        self.assertIsNone(profile.upper_bound)

        # Check unit aliases
        self.assertTrue(profile.is_unit_accepted("A"))
        self.assertTrue(profile.is_unit_accepted("a"))
        self.assertTrue(profile.is_unit_accepted("amp"))
        self.assertTrue(profile.is_unit_accepted("amps"))
        self.assertTrue(profile.is_unit_accepted("ampere"))
        self.assertTrue(profile.is_unit_accepted("amperes"))
        self.assertFalse(profile.is_unit_accepted("RPM"))
        self.assertFalse(profile.is_unit_accepted("°C"))
        self.assertFalse(profile.is_unit_accepted("m/s²"))
        self.assertFalse(profile.is_unit_accepted("volts"))
        self.assertFalse(profile.is_unit_accepted("V"))

    def test_registered_current_channel_shows_awaiting_data_before_first_valid_reading(self) -> None:
        """Registered current channel displays awaiting data before any valid reading is ingested."""
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertIn("current", twin.channels)
        snapshot = twin.channels["current"]
        self.assertEqual(snapshot.channel, "current")
        self.assertEqual(snapshot.freshness, "awaiting_data")
        self.assertIsNone(snapshot.value)
        self.assertEqual(snapshot.unit, "A")
        self.assertEqual(snapshot.observed_at, "")

    def test_valid_current_reading_updates_own_channel_while_others_stay_unchanged(self) -> None:
        """A valid current reading updates its own channel while RPM, temperature, and vibration stay unchanged."""
        # 1. Ingest RPM reading
        self.app.ingest_reading(
            event_id="evt-rpm-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.cred,
        )

        # 2. Ingest Temperature reading
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-temp-01",
            source_id=self.source_id,
            channel="temperature",
            value=65.0,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        # 3. Ingest Vibration reading
        self.current_time = self.t0 + timedelta(seconds=2)
        self.app.ingest_reading(
            event_id="evt-vib-01",
            source_id=self.source_id,
            channel="vibration",
            value=2.8,
            unit="m/s²",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )

        # 4. Ingest Current reading
        self.current_time = self.t0 + timedelta(seconds=3)
        obs_curr = self.app.ingest_reading(
            event_id="evt-curr-01",
            source_id=self.source_id,
            channel="current",
            value=9.4,
            unit="A",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred,
        )
        self.assertEqual(obs_curr.value, 9.4)
        self.assertEqual(obs_curr.unit, "A")
        self.assertEqual(obs_curr.channel, "current")

        # 5. Verify twin state: current is fresh and updated, all other channels are intact
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertIn("current", twin.channels)
        self.assertEqual(twin.channels["current"].value, 9.4)
        self.assertEqual(twin.channels["current"].unit, "A")
        self.assertEqual(twin.channels["current"].freshness, "fresh")
        self.assertEqual(twin.channels["rpm"].value, 1750.0)
        self.assertEqual(twin.channels["temperature"].value, 65.0)
        self.assertEqual(twin.channels["vibration"].value, 2.8)

        # Ingest valid zero current (motor de-energized/idle)
        self.current_time = self.t0 + timedelta(seconds=4)
        obs_zero = self.app.ingest_reading(
            event_id="evt-curr-zero",
            source_id=self.source_id,
            channel="current",
            value=0.0,
            unit="A",
            observed_at="2026-11-24T16:00:04Z",
            credential=self.cred,
        )
        self.assertEqual(obs_zero.value, 0.0)
        twin_zero = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_zero.channels["current"].value, 0.0)
        self.assertEqual(twin_zero.channels["rpm"].value, 1750.0)
        self.assertEqual(twin_zero.channels["temperature"].value, 65.0)
        self.assertEqual(twin_zero.channels["vibration"].value, 2.8)

    def test_incompatible_unit_leaves_history_and_twin_unchanged(self) -> None:
        """Incompatible units leave telemetry history and twin state unchanged, and allow corrected retry."""
        # Establish valid baseline
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-curr-base-1",
            source_id=self.source_id,
            channel="current",
            value=7.5,
            unit="A",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        observations_before = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_before), 1)

        # Attempting incompatible units raises ValueError
        for bad_unit in ("RPM", "°C", "degC", "m/s²", "volts", "V", "Hz", "mA", "W", "", "   "):
            with self.subTest(bad_unit=bad_unit):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id="evt-curr-bad-unit",
                        source_id=self.source_id,
                        channel="current",
                        value=8.0,
                        unit=bad_unit,
                        observed_at="2026-11-24T16:00:02Z",
                        credential=self.cred,
                    )

        # Telemetry history remains unchanged
        observations_after = self.app.telemetry.get_observations()
        self.assertEqual(len(observations_after), 1)

        # Twin state remains unchanged
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["current"].value, 7.5)

        # Corrected reading using the same event ID succeeds
        corrected = self.app.ingest_reading(
            event_id="evt-curr-bad-unit",
            source_id=self.source_id,
            channel="current",
            value=8.2,
            unit="A",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(corrected.value, 8.2)
        twin_corrected = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_corrected.channels["current"].value, 8.2)

    def test_invalid_and_negative_values_leave_history_and_twin_unchanged(self) -> None:
        """Negative values and non-finite values leave history and twin unchanged, and permit corrected retry."""
        # Establish valid baseline
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-curr-base-2",
            source_id=self.source_id,
            channel="current",
            value=6.0,
            unit="A",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )

        history_count = len(self.app.telemetry.get_observations())
        self.assertEqual(history_count, 1)

        bad_values = (
            -0.01,
            -2.5,
            -50.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            True,
            False,
            "high",
            None,
        )

        for bad_val in bad_values:
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValueError):
                    self.app.ingest_reading(
                        event_id="evt-curr-bad-val",
                        source_id=self.source_id,
                        channel="current",
                        value=bad_val,  # type: ignore[arg-type]
                        unit="A",
                        observed_at="2026-11-24T16:00:02Z",
                        credential=self.cred,
                    )

        # History and twin remain intact
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["current"].value, 6.0)

        # Corrected reading can reuse the event ID
        corrected = self.app.ingest_reading(
            event_id="evt-curr-bad-val",
            source_id=self.source_id,
            channel="current",
            value=10.5,
            unit="A",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.assertEqual(corrected.value, 10.5)
        twin_corrected = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin_corrected.channels["current"].value, 10.5)

    def test_current_upper_plausibility_bounds_when_explicitly_configured(self) -> None:
        """Upper plausibility bounds apply only when explicitly configured on the current profile."""
        # Configure synthetic upper plausibility bound: 0.0 to 30.0 A
        bounded_profile = ChannelProfile(
            channel_key="current",
            version="1.1.0",
            canonical_unit="A",
            accepted_unit_aliases=("A", "amp", "amperes"),
            expected_reporting_interval_seconds=1.0,
            plausibility_bounds=(0.0, 30.0),
            measurement_quantity="current_rms",
            measurement_point="motor_supply",
            aggregation_window_seconds=1.0,
        )
        self.app.telemetry.register_channel_profile(bounded_profile, machine_id=self.machine_id)
        self.assertEqual(bounded_profile.upper_bound, 30.0)

        # Ingest reading within bounds -> accepted
        self.current_time = self.t0 + timedelta(seconds=1)
        obs_valid = self.app.ingest_reading(
            event_id="evt-curr-bound-ok",
            source_id=self.source_id,
            channel="current",
            value=22.5,
            unit="A",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.assertEqual(obs_valid.value, 22.5)
        self.assertEqual(obs_valid.profile_version, "1.1.0")

        # Ingest reading exceeding upper bound (45.0 A) -> rejected
        self.current_time = self.t0 + timedelta(seconds=2)
        with self.assertRaises(ValueError) as ctx_high:
            self.app.ingest_reading(
                event_id="evt-curr-bound-high",
                source_id=self.source_id,
                channel="current",
                value=45.0,
                unit="A",
                observed_at="2026-11-24T16:00:02Z",
                credential=self.cred,
            )
        self.assertIn("out of plausibility bounds", str(ctx_high.exception))

        # Twin state reflects last valid reading (22.5 A)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["current"].value, 22.5)

    def test_unbounded_current_profile_accepts_high_inrush_and_stall_current(self) -> None:
        """The default unbounded current profile accepts high inrush and motor stall currents."""
        self.current_time = self.t0 + timedelta(seconds=1)
        obs_high = self.app.ingest_reading(
            event_id="evt-curr-high",
            source_id=self.source_id,
            channel="current",
            value=95.0,
            unit="A",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.assertEqual(obs_high.value, 95.0)

        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["current"].value, 95.0)


if __name__ == "__main__":
    unittest.main()
