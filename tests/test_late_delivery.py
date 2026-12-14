"""Focused regression test for Checkpoint 01E: Late delivery and observation ordering.

Verifies:
- A newer observation ingested first establishes the twin current state.
- A valid older observation with a different event ID is preserved in telemetry history.
- The twin current state continues to show the newer reading.
- Timestamp comparisons use parsed datetime rather than naive string comparison.
- Equal observation times adhere to Document 008 §3.1 tie-breaker rules:
  prefer earlier persisted receipt, using event ID as stable final tie-breaker.
"""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

# Add backend/src to sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _PROJECT_ROOT / "backend" / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.telemetry.service import Observation
from digital_twin.features.twins.service import ChannelSnapshot, TwinService, parse_iso_timestamp


class TestLateDeliveryAndObservationOrdering(unittest.TestCase):
    """Verifies observation ordering, late delivery retention, and tie-breaking."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.machine_id = "motor-order-01"
        self.tenant_id = "tenant-gamma"
        self.source_id = "sim-source-order-01"

        # Authorize test admin for tenant-gamma and establish session
        self.admin_user = "admin-order-test"
        self.admin_pass = "pass-admin-late-01"
        self.app.register_organization(self.tenant_id, "Gamma Tenant")
        self.app.register_user(
            self.admin_user, "admin@gamma.test", "Gamma Admin", credentials=self.admin_pass
        )
        self.app.add_user_to_organization(
            self.admin_user, self.tenant_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in(self.admin_user, self.admin_pass)

        self.app.register_machine(
            machine_id=self.machine_id,
            tenant_id=self.tenant_id,
            display_name="Order Test Motor",
            session_token=self.admin_session.session_token,
        )
        self.credential = "cred-sim-late-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.admin_session.session_token,
            credential=self.credential,
        )

    def test_newer_reading_then_late_reading_preserves_history_and_newer_state(self) -> None:
        """Newer reading ingested first; late older reading enters history without replacing twin state."""
        newer_event_id = "evt-rpm-new-100"
        newer_time = "2026-11-24T16:30:00Z"
        newer_rpm = 1850.0

        older_event_id = "evt-rpm-old-101"
        older_time = "2026-11-24T16:10:00Z"  # 20 minutes earlier
        older_rpm = 1720.0

        # 1. Ingest newer reading first
        obs_newer = self.app.ingest_reading(
            event_id=newer_event_id,
            source_id=self.source_id,
            channel="rpm",
            value=newer_rpm,
            unit="RPM",
            observed_at=newer_time,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        twin_after_newer = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_after_newer)
        self.assertEqual(twin_after_newer.channels["rpm"].value, newer_rpm)
        self.assertEqual(twin_after_newer.channels["rpm"].observed_at, newer_time)

        # 2. Ingest older valid reading with different event ID
        obs_older = self.app.ingest_reading(
            event_id=older_event_id,
            source_id=self.source_id,
            channel="rpm",
            value=older_rpm,
            unit="RPM",
            observed_at=older_time,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        # 3. Verify telemetry history contains both stored observations
        all_obs = self.app.telemetry.get_observations()
        self.assertEqual(len(all_obs), 2, "Both observations must appear in telemetry history")
        self.assertEqual([o.event_id for o in all_obs], [newer_event_id, older_event_id])

        # 4. Verify twin current state still shows the newer reading
        twin_final = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin_final)
        current_rpm = twin_final.channels["rpm"]
        self.assertEqual(current_rpm.value, newer_rpm, "Twin must retain the newer reading value")
        self.assertEqual(current_rpm.observed_at, newer_time, "Twin must retain the newer observation time")
        self.assertEqual(current_rpm.event_id, newer_event_id)

    def test_parsed_timestamp_comparison_handles_different_iso_formats(self) -> None:
        """Parsed comparison correctly handles equivalent and offset ISO 8601 strings."""
        # 16:30:00 UTC vs 16:30:01 UTC with fractional seconds
        t1_str = "2026-11-24T16:30:00Z"
        t2_str = "2026-11-24T16:30:00.500000+00:00"

        dt1 = parse_iso_timestamp(t1_str)
        dt2 = parse_iso_timestamp(t2_str)
        self.assertGreater(dt2, dt1)

        # Ingest t2 first, then t1 (t1 is older despite string comparison traps)
        app = DigitalTwinApp()
        app.register_organization("tenant-fmt", "Format Tenant")
        admin_fmt_pass = "pass-fmt-01"
        app.register_user("admin-fmt", "admin@fmt.test", "Format Admin", credentials=admin_fmt_pass)
        app.add_user_to_organization("admin-fmt", "tenant-fmt", role="organization_admin")
        session_fmt = app.sign_in("admin-fmt", admin_fmt_pass)
        app.register_machine(
            "motor-fmt", "tenant-fmt", "Format Test", session_token=session_fmt.session_token
        )
        app.bind_source(
            "src-fmt", "motor-fmt", "simulated", ("rpm",), session_token=session_fmt.session_token, credential="cred-fmt"
        )

        app.ingest_reading("evt-fmt-2", "src-fmt", "rpm", 1880.0, "RPM", t2_str, "motor-fmt", credential="cred-fmt")
        app.ingest_reading("evt-fmt-1", "src-fmt", "rpm", 1700.0, "RPM", t1_str, "motor-fmt", credential="cred-fmt")

        twin = app.get_twin_state("motor-fmt", session_token=session_fmt.session_token)
        self.assertIsNotNone(twin)
        self.assertEqual(twin.channels["rpm"].value, 1880.0)
        self.assertEqual(len(app.telemetry.get_observations()), 2)

    def test_equal_observation_times_prefers_earlier_persisted_receipt(self) -> None:
        """Document 008 §3.1: equal observation times prefer earlier persisted receipt."""
        equal_observed_time = "2026-11-24T17:00:00Z"
        first_event_id = "evt-equal-first"
        second_event_id = "evt-equal-second"

        # Ingest first reading
        self.app.ingest_reading(
            event_id=first_event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1800.0,
            unit="RPM",
            observed_at=equal_observed_time,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        time.sleep(0.01)

        # Ingest second reading with identical observation time, different event ID and value
        self.app.ingest_reading(
            event_id=second_event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1825.0,
            unit="RPM",
            observed_at=equal_observed_time,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        # Both exist in telemetry history
        all_obs = self.app.telemetry.get_observations()
        self.assertEqual(len(all_obs), 2)

        # Twin must prefer the earlier persisted receipt (first reading)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertEqual(twin.channels["rpm"].value, 1800.0)
        self.assertEqual(twin.channels["rpm"].event_id, first_event_id)

    def test_equal_observation_and_receipt_times_uses_event_id_tie_breaker(self) -> None:
        """Document 008 §3.1: stable final tie-breaker on event ID when observation and receipt times match."""
        snap = ChannelSnapshot(
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T17:00:00Z",
            source_id="src-1",
            provenance="simulated",
            event_id="evt-m",
            received_at="2026-11-24T17:00:01Z",
        )

        # Incoming with lower event ID should win
        incoming_smaller = Observation(
            event_id="evt-a",
            source_id="src-1",
            machine_id="m-1",
            channel="rpm",
            value=1760.0,
            unit="RPM",
            observed_at="2026-11-24T17:00:00Z",
            received_at="2026-11-24T17:00:01Z",
            provenance="simulated",
        )
        self.assertTrue(TwinService._should_update_snapshot(snap, incoming_smaller))

        # Incoming with larger event ID should not win
        incoming_larger = Observation(
            event_id="evt-z",
            source_id="src-1",
            machine_id="m-1",
            channel="rpm",
            value=1770.0,
            unit="RPM",
            observed_at="2026-11-24T17:00:00Z",
            received_at="2026-11-24T17:00:01Z",
            provenance="simulated",
        )
        self.assertFalse(TwinService._should_update_snapshot(snap, incoming_larger))


if __name__ == "__main__":
    unittest.main()
