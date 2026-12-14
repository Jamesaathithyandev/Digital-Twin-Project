"""Focused test for Checkpoint 01C: First simulated RPM reading.

Verifies:
- Machine registration and simulated source binding
- Ingestion of a valid simulated RPM reading
- Twin current state reflects machine ID, RPM value, unit, observation time, and simulated provenance.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Ensure backend/src is in sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _PROJECT_ROOT / "backend" / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from digital_twin.app.wiring import DigitalTwinApp


class TestFirstSimulatedRpmReading(unittest.TestCase):
    """Verifies that a registered simulated RPM reading updates the twin state."""

    def test_simulated_rpm_observation_reaches_twin(self) -> None:
        app = DigitalTwinApp()

        # 1. Register test machine and bind simulated source
        machine_id = "motor-test-001"
        tenant_id = "tenant-alpha"
        source_id = "sim-source-rpm-01"
        observed_time = "2026-11-24T16:00:00Z"
        rpm_value = 1750.5
        unit = "RPM"

        # Authorize test admin for tenant-alpha and establish session
        admin_user = "admin-rpm-test"
        admin_pass = "pass-admin-rpm-01"
        app.register_organization(tenant_id, "Alpha Tenant")
        app.register_user(admin_user, "admin@alpha.test", "Alpha Admin", credentials=admin_pass)
        app.add_user_to_organization(admin_user, tenant_id, role="organization_admin")
        admin_session = app.sign_in(admin_user, admin_pass)

        machine = app.register_machine(
            machine_id=machine_id,
            tenant_id=tenant_id,
            display_name="Test Induction Motor",
            session_token=admin_session.session_token,
        )
        self.assertEqual(machine.machine_id, machine_id)
        self.assertEqual(machine.tenant_id, tenant_id)

        binding = app.bind_source(
            source_id=source_id,
            machine_id=machine_id,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=admin_session.session_token,
            credential="cred-sim-slice-01",
        )
        self.assertEqual(binding.source_id, source_id)
        self.assertEqual(binding.machine_id, machine_id)
        self.assertEqual(binding.source_type, "simulated")

        # 2. Ingest one valid RPM reading
        obs = app.ingest_reading(
            event_id="evt-rpm-101",
            source_id=source_id,
            channel="rpm",
            value=rpm_value,
            unit=unit,
            observed_at=observed_time,
            machine_id=machine_id,
            credential="cred-sim-slice-01",
        )
        self.assertEqual(obs.event_id, "evt-rpm-101")
        self.assertEqual(obs.provenance, "simulated")

        # 3. Read back from current twin state and verify required fields
        twin = app.get_twin_state(machine_id, session_token=admin_session.session_token)
        self.assertIsNotNone(twin, "Twin state must exist for registered machine")
        self.assertEqual(twin.machine_id, machine_id)

        # Check channel snapshot
        self.assertIn("rpm", twin.channels, "RPM channel must exist in twin")
        rpm_channel = twin.channels["rpm"]

        # Required verifications:
        # - machine ID
        # - RPM value and unit
        # - observation time
        # - simulated provenance
        self.assertEqual(twin.machine_id, machine_id)
        self.assertEqual(rpm_channel.value, 1750.5)
        self.assertEqual(rpm_channel.unit, "RPM")
        self.assertEqual(rpm_channel.observed_at, "2026-11-24T16:00:00Z")
        self.assertEqual(rpm_channel.provenance, "simulated")
        self.assertEqual(rpm_channel.source_id, source_id)


if __name__ == "__main__":
    unittest.main()
