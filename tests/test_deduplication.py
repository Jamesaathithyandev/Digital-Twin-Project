"""Focused regression test for Checkpoint 01D: Duplicate delivery handling.

Verifies:
- Sending the exact same RPM event twice returns the original observation.
- Original receipt timestamp is preserved on the second call.
- Telemetry history contains exactly one stored observation.
- Twin projection runs only once (verified via projection_count).
- Conflicting payload with the same identifier is rejected.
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


class TestDuplicateDelivery(unittest.TestCase):
    """Verifies safe repeat delivery of identical telemetry events."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.machine_id = "motor-dedup-01"
        self.tenant_id = "tenant-beta"
        self.source_id = "sim-source-dedup-01"

        # Authorize test admin for tenant-beta and establish session
        self.admin_user = "admin-dedup-test"
        self.admin_pass = "pass-admin-dedup-01"
        self.app.register_organization(self.tenant_id, "Beta Tenant")
        self.app.register_user(
            self.admin_user, "admin@beta.test", "Beta Admin", credentials=self.admin_pass
        )
        self.app.add_user_to_organization(
            self.admin_user, self.tenant_id, role="organization_admin"
        )
        self.admin_session = self.app.sign_in(self.admin_user, self.admin_pass)

        self.app.register_machine(
            machine_id=self.machine_id,
            tenant_id=self.tenant_id,
            display_name="Deduplication Test Motor",
            session_token=self.admin_session.session_token,
        )
        self.credential = "cred-sim-dedup-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.admin_session.session_token,
            credential=self.credential,
        )

    def test_identical_event_retry_returns_original_and_projects_once(self) -> None:
        event_id = "evt-rpm-dup-001"
        observed_at = "2026-11-24T16:15:00Z"
        rpm_value = 1800.0
        unit = "RPM"

        # 1. First ingestion
        obs1 = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=rpm_value,
            unit=unit,
            observed_at=observed_at,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        self.assertEqual(obs1.event_id, event_id)
        self.assertEqual(obs1.value, rpm_value)
        self.assertEqual(self.app.twins.projection_count, 1)
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)

        # Ensure measurable wall-clock time difference for receipt timestamp
        time.sleep(0.01)

        # 2. Second ingestion: exact same event
        obs2 = self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=rpm_value,
            unit=unit,
            observed_at=observed_at,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        # Assert: returns the original accepted observation including original receipt timestamp
        self.assertEqual(obs2.event_id, obs1.event_id)
        self.assertEqual(obs2.received_at, obs1.received_at)
        self.assertEqual(obs2.value, obs1.value)
        self.assertEqual(obs2.observed_at, obs1.observed_at)
        self.assertEqual(obs2.provenance, obs1.provenance)

        # Assert: telemetry history contains exactly one stored observation
        stored_observations = self.app.telemetry.get_observations()
        self.assertEqual(
            len(stored_observations),
            1,
            f"Expected exactly 1 stored observation, got {len(stored_observations)}",
        )

        # Assert: twin projection ran only once (not re-executed on duplicate)
        self.assertEqual(
            self.app.twins.projection_count,
            1,
            f"Expected twin projection count to be 1, got {self.app.twins.projection_count}",
        )

        # Assert: twin state is valid
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertIsNotNone(twin)
        self.assertEqual(twin.channels["rpm"].value, rpm_value)

    def test_conflicting_payload_same_event_id_raises_error(self) -> None:
        event_id = "evt-rpm-conflict-001"
        observed_at = "2026-11-24T16:20:00Z"

        # First ingestion
        self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at=observed_at,
            machine_id=self.machine_id,
            credential=self.credential,
        )

        # Second ingestion with conflicting value
        with self.assertRaises(ValueError) as ctx:
            self.app.ingest_reading(
                event_id=event_id,
                source_id=self.source_id,
                channel="rpm",
                value=1950.0,  # Conflicting value
                unit="RPM",
                observed_at=observed_at,
                machine_id=self.machine_id,
                credential=self.credential,
            )
        self.assertIn("Conflicting payload", str(ctx.exception))

        # Original observation and twin state remain intact
        self.assertEqual(len(self.app.telemetry.get_observations()), 1)
        self.assertEqual(self.app.twins.projection_count, 1)
        twin = self.app.get_twin_state(
            self.machine_id, session_token=self.admin_session.session_token
        )
        self.assertEqual(twin.channels["rpm"].value, 1750.0)


if __name__ == "__main__":
    unittest.main()
