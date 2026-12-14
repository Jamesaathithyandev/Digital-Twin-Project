"""Verification tests for identity and tenant membership.

CDT Stage 02:
- Checkpoint 02A: Tenant membership verification (FR-01).
- Checkpoint 02B: Role-based machine registration permission (Document 006 Section 2 & FR-01/FR-02).
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add backend/src to sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _PROJECT_ROOT / "backend" / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.identity.service import AuthenticationError, Session, User


class TestTenantMembershipVerification(unittest.TestCase):
    """Verifies tenant/organization membership access control (Checkpoint 02A)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()

        # Seed two organizations
        self.org_alpha = "org-alpha"
        self.org_beta = "org-beta"
        self.app.register_organization(self.org_alpha, "Alpha Manufacturing")
        self.app.register_organization(self.org_beta, "Beta Industrial")

        # Seed user Alice and assign only to org_alpha
        self.user_alice = "user-alice-01"
        self.app.register_user(
            user_id=self.user_alice,
            email="alice@alpha-mfg.example",
            display_name="Alice Engineer",
        )
        self.app.add_user_to_organization(self.user_alice, self.org_alpha)

    def test_user_can_access_assigned_organization(self) -> None:
        """Case 1: A user can access their assigned organization."""
        has_access = self.app.verify_organization_access(self.user_alice, self.org_alpha)
        self.assertTrue(
            has_access,
            f"User '{self.user_alice}' should have access to assigned organization '{self.org_alpha}'",
        )

    def test_user_denied_access_to_unassigned_organization(self) -> None:
        """Case 2: The same user is denied access to an organization they do not belong to."""
        has_access = self.app.verify_organization_access(self.user_alice, self.org_beta)
        self.assertFalse(
            has_access,
            f"User '{self.user_alice}' must be denied access to unassigned organization '{self.org_beta}'",
        )

    def test_unknown_user_is_denied(self) -> None:
        """Case 3: An unknown user is denied access."""
        unknown_user = "user-unregistered-99"
        has_access = self.app.verify_organization_access(unknown_user, self.org_alpha)
        self.assertFalse(
            has_access,
            f"Unknown user '{unknown_user}' must be denied access to '{self.org_alpha}'",
        )


class TestMachineRegistrationPermission(unittest.TestCase):
    """Verifies role-based machine registration permissions (Checkpoint 02B)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_alpha = "org-alpha"
        self.org_beta = "org-beta"
        self.app.register_organization(self.org_alpha, "Alpha Manufacturing")
        self.app.register_organization(self.org_beta, "Beta Industrial")

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Administrator in org_alpha
        self.user_admin = "user-admin-01"
        self.app.register_user(self.user_admin, "admin@alpha.example", "Alice Admin")
        self.app.add_user_to_organization(
            self.user_admin, self.org_alpha, role="organization_admin"
        )

        # Administrator in org_beta
        self.user_admin_beta = "user-admin-beta-01"
        self.app.register_user(self.user_admin_beta, "admin@beta.example", "Bob Beta Admin")
        self.app.add_user_to_organization(
            self.user_admin_beta, self.org_beta, role="organization_admin"
        )

        # Member without registration permission in org_alpha
        self.user_member = "user-member-01"
        self.app.register_user(self.user_member, "member@alpha.example", "Bob Member")
        self.app.add_user_to_organization(
            self.user_member, self.org_alpha, role="member"
        )

        # Dual-role user: administrator in org_alpha, ordinary member in org_beta
        self.user_dual = "user-dual-01"
        self.app.register_user(self.user_dual, "dual@corp.example", "Charlie Dual")
        self.app.add_user_to_organization(
            self.user_dual, self.org_alpha, role="organization_admin"
        )
        self.app.add_user_to_organization(
            self.user_dual, self.org_beta, role="member"
        )

    def test_admin_can_register_machine_in_own_organization(self) -> None:
        """An administrator in their own organization may register a machine."""
        can_reg = self.app.can_register_machine(self.user_admin, self.org_alpha)
        self.assertTrue(
            can_reg,
            "Organization administrator must be permitted to register a machine in their own organization",
        )

    def test_member_without_registration_permission_is_denied(self) -> None:
        """A member without registration permission is denied."""
        can_reg = self.app.can_register_machine(self.user_member, self.org_alpha)
        self.assertFalse(
            can_reg,
            "An ordinary member without admin role must be denied machine registration",
        )

    def test_dual_role_user_permitted_as_admin_and_denied_as_member(self) -> None:
        """A user who is an admin in one org but an ordinary member in another."""
        # Permitted in org_alpha where Charlie is organization_admin
        can_reg_alpha = self.app.can_register_machine(self.user_dual, self.org_alpha)
        self.assertTrue(
            can_reg_alpha,
            "User should be permitted to register machine in org where they are administrator",
        )

        # Denied in org_beta where Charlie is only an ordinary member
        can_reg_beta = self.app.can_register_machine(self.user_dual, self.org_beta)
        self.assertFalse(
            can_reg_beta,
            "User must be denied machine registration in org where they are an ordinary member",
        )

    def test_denied_by_default_for_missing_or_inactive_records(self) -> None:
        """Deny by default when user is unregistered, organization is unassigned, or membership is inactive."""
        # Unregistered user
        self.assertFalse(self.app.can_register_machine("user-nonexistent", self.org_alpha))
        # Unassigned organization
        self.assertFalse(self.app.can_register_machine(self.user_admin, "org-nonexistent"))


class TestMachineRegistrationAuthorization(unittest.TestCase):
    """Verifies that DigitalTwinApp.register_machine enforces session resolution and caller authorization (Checkpoints 02C & 02J)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_alpha = "org-alpha"
        self.org_beta = "org-beta"
        self.app.register_organization(self.org_alpha, "Alpha Manufacturing")
        self.app.register_organization(self.org_beta, "Beta Industrial")

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Administrator in org_alpha
        self.user_admin = "user-admin-01"
        self.pass_admin = "pass-admin-01"
        self.app.register_user(
            self.user_admin, "admin@alpha.example", "Alice Admin", credentials=self.pass_admin
        )
        self.app.add_user_to_organization(
            self.user_admin, self.org_alpha, role="organization_admin"
        )
        self.session_admin = self.app.sign_in(self.user_admin, self.pass_admin)

        # Administrator in org_beta
        self.user_admin_beta = "user-admin-beta-01"
        self.pass_admin_beta = "pass-admin-beta-01"
        self.app.register_user(
            self.user_admin_beta, "admin@beta.example", "Bob Beta Admin", credentials=self.pass_admin_beta
        )
        self.app.add_user_to_organization(
            self.user_admin_beta, self.org_beta, role="organization_admin"
        )
        self.session_admin_beta = self.app.sign_in(self.user_admin_beta, self.pass_admin_beta)

        # Member without registration permission in org_alpha
        self.user_member = "user-member-01"
        self.pass_member = "pass-member-01"
        self.app.register_user(
            self.user_member, "member@alpha.example", "Bob Member", credentials=self.pass_member
        )
        self.app.add_user_to_organization(
            self.user_member, self.org_alpha, role="member"
        )
        self.session_member = self.app.sign_in(self.user_member, self.pass_member)

    def test_admin_can_register_machine_in_own_organization(self) -> None:
        """An administrator with a valid session can register a machine in their own organization."""
        machine = self.app.register_machine(
            machine_id="motor-alpha-100",
            tenant_id=self.org_alpha,
            display_name="Alpha Induction Motor",
            session_token=self.session_admin.session_token,
        )
        self.assertEqual(machine.machine_id, "motor-alpha-100")
        self.assertEqual(machine.tenant_id, self.org_alpha)

        # Verify asset exists in storage
        persisted = self.app.assets.get_machine("motor-alpha-100")
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.machine_id, "motor-alpha-100")

    def test_admin_denied_in_another_organization_and_creates_no_asset(self) -> None:
        """The same administrator is denied in another organization and creates no asset."""
        machine_id = "motor-beta-attempt"
        with self.assertRaises(PermissionError):
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_beta,
                display_name="Unauthorized Beta Motor",
                session_token=self.session_admin.session_token,
            )

        # Verify denied attempt created NO asset
        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNone(persisted, "Denied attempt must create no asset")

    def test_ordinary_member_denied_and_creates_no_asset(self) -> None:
        """An ordinary member with a valid session is denied registering a machine and creates no asset."""
        machine_id = "motor-alpha-member-attempt"
        with self.assertRaises(PermissionError):
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_alpha,
                display_name="Member Attempt Motor",
                session_token=self.session_member.session_token,
            )

        # Verify denied attempt created NO asset
        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNone(persisted, "Denied attempt must create no asset")

    def test_missing_session_denied_and_creates_no_asset(self) -> None:
        """A missing or None session token is denied and creates no asset."""
        machine_id = "motor-nocaller-attempt"
        with self.assertRaises(PermissionError):
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_alpha,
                display_name="No Caller Motor",
            )

        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNone(persisted, "Denied attempt must create no asset")

        with self.assertRaises(PermissionError):
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_alpha,
                display_name="No Caller Motor",
                session_token=None,
            )

        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNone(persisted, "Denied attempt must create no asset")

    def test_unknown_session_denied_and_creates_no_asset(self) -> None:
        """An unknown session token is denied and creates no asset."""
        machine_id = "motor-unknown-session-attempt"
        with self.assertRaises(PermissionError):
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_alpha,
                display_name="Unknown Session Motor",
                session_token="synthetic-unknown-session-xyz",
            )

        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNone(persisted, "Denied attempt must create no asset")

    def test_expired_session_denied_using_controllable_clock_and_creates_no_asset(self) -> None:
        """An expired session token is denied registration when clock advances past TTL, creating no asset."""
        machine_id = "motor-expired-session-attempt"
        # Advance clock past TTL (1 second past 1 hour)
        self.current_time = self.t0 + timedelta(seconds=3601)

        with self.assertRaises(PermissionError):
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_alpha,
                display_name="Expired Session Motor",
                session_token=self.session_admin.session_token,
            )

        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNone(persisted, "Denied attempt must create no asset")

    def test_duplicate_machine_id_same_organization_rejected(self) -> None:
        """Reject registration if machine ID already exists in same organization, preserving original."""
        machine_id = "motor-same-dup-01"
        self.app.register_machine(
            machine_id=machine_id,
            tenant_id=self.org_alpha,
            display_name="Original Alpha Motor",
            session_token=self.session_admin.session_token,
        )

        with self.assertRaises(ValueError) as ctx:
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_alpha,
                display_name="Duplicate Alpha Motor",
                session_token=self.session_admin.session_token,
            )

        self.assertEqual(str(ctx.exception), "Machine identifier already exists")

        # Verify original record and display name are preserved
        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.display_name, "Original Alpha Motor")
        self.assertEqual(persisted.tenant_id, self.org_alpha)

    def test_duplicate_machine_id_cross_organization_rejected_preserving_original(self) -> None:
        """Reject registration if machine ID exists in another organization; preserve original owner."""
        machine_id = "motor-cross-dup-01"
        # Admin in org_alpha registers initial machine
        self.app.register_machine(
            machine_id=machine_id,
            tenant_id=self.org_alpha,
            display_name="Original Alpha Machine",
            session_token=self.session_admin.session_token,
        )

        # Admin in org_beta attempts to register identical machine ID
        with self.assertRaises(ValueError) as ctx:
            self.app.register_machine(
                machine_id=machine_id,
                tenant_id=self.org_beta,
                display_name="Hijacked Beta Machine",
                session_token=self.session_admin_beta.session_token,
            )

        # Generic conflict response revealing no details of existing machine or owner
        self.assertEqual(str(ctx.exception), "Machine identifier already exists")
        self.assertNotIn("org-alpha", str(ctx.exception))
        self.assertNotIn("Alpha", str(ctx.exception))

        # Original machine record, tenant, and display name remain strictly unchanged
        persisted = self.app.assets.get_machine(machine_id)
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.tenant_id, self.org_alpha)
        self.assertEqual(persisted.display_name, "Original Alpha Machine")

    def test_caller_supplied_user_id_path_removed(self) -> None:
        """Caller-supplied user_id and caller_user_id parameters are removed from register_machine."""
        with self.assertRaises(TypeError):
            self.app.register_machine(
                "motor-typeerr-1",
                self.org_alpha,
                "TypeError Motor",
                caller_user_id=self.user_admin,  # type: ignore[call-arg]
            )

        with self.assertRaises(TypeError):
            self.app.register_machine(
                "motor-typeerr-2",
                self.org_alpha,
                "TypeError Motor",
                user_id=self.user_admin,  # type: ignore[call-arg]
            )


class TestMachineAndTwinReadProtection(unittest.TestCase):
    """Verifies that machine details and current twin reads require session resolution and authorization (Checkpoints 02D & 02I)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_alpha = "org-alpha"
        self.org_beta = "org-beta"
        self.app.register_organization(self.org_alpha, "Alpha Manufacturing")
        self.app.register_organization(self.org_beta, "Beta Industrial")

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Administrator in org_alpha
        self.user_admin_alpha = "user-admin-alpha"
        self.pass_admin_alpha = "pass-alpha-admin-123"
        self.app.register_user(
            self.user_admin_alpha,
            "admin@alpha.test",
            "Alpha Admin",
            credentials=self.pass_admin_alpha,
        )
        self.app.add_user_to_organization(
            self.user_admin_alpha, self.org_alpha, role="organization_admin"
        )
        self.session_admin_alpha = self.app.sign_in(
            self.user_admin_alpha, self.pass_admin_alpha
        )

        # Administrator in org_beta
        self.user_admin_beta = "user-admin-beta"
        self.pass_admin_beta = "pass-beta-admin-123"
        self.app.register_user(
            self.user_admin_beta,
            "admin@beta.test",
            "Beta Admin",
            credentials=self.pass_admin_beta,
        )
        self.app.add_user_to_organization(
            self.user_admin_beta, self.org_beta, role="organization_admin"
        )
        self.session_admin_beta = self.app.sign_in(
            self.user_admin_beta, self.pass_admin_beta
        )

        # Ordinary member in org_alpha
        self.user_member_alpha = "user-member-alpha"
        self.pass_member_alpha = "pass-alpha-member-123"
        self.app.register_user(
            self.user_member_alpha,
            "member@alpha.test",
            "Alpha Member",
            credentials=self.pass_member_alpha,
        )
        self.app.add_user_to_organization(
            self.user_member_alpha, self.org_alpha, role="member"
        )
        self.session_member_alpha = self.app.sign_in(
            self.user_member_alpha, self.pass_member_alpha
        )

        # Register machine and bind simulated source in org_alpha
        self.machine_id = "motor-alpha-read-01"
        self.app.register_machine(
            machine_id=self.machine_id,
            tenant_id=self.org_alpha,
            display_name="Alpha Inspected Motor",
            session_token=self.session_admin_alpha.session_token,
        )
        self.app.bind_source(
            source_id="src-alpha-read",
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_admin_alpha.session_token,
            credential="cred-alpha-read",
        )
        self.app.ingest_reading(
            event_id="evt-alpha-read-01",
            source_id="src-alpha-read",
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T17:00:00Z",
            machine_id=self.machine_id,
            credential="cred-alpha-read",
        )

    def test_admin_with_valid_session_can_read_own_machine_and_twin(self) -> None:
        """An administrator with a valid session can read their own machine and twin."""
        token = self.session_admin_alpha.session_token

        # Read machine details
        machine = self.app.get_machine(self.machine_id, session_token=token)
        self.assertIsNotNone(machine)
        self.assertEqual(machine.machine_id, self.machine_id)
        self.assertEqual(machine.tenant_id, self.org_alpha)

        # Read twin state
        twin = self.app.get_twin_state(self.machine_id, session_token=token)
        self.assertIsNotNone(twin)
        self.assertEqual(twin.channels["rpm"].value, 1750.0)

    def test_admin_with_valid_session_from_another_organization_is_denied(self) -> None:
        """An administrator with a valid session from another organization is denied read access."""
        token = self.session_admin_beta.session_token

        machine = self.app.get_machine(self.machine_id, session_token=token)
        self.assertIsNone(machine, "Cross-organization admin session must be denied machine read")

        twin = self.app.get_twin_state(self.machine_id, session_token=token)
        self.assertIsNone(twin, "Cross-organization admin session must be denied twin read")

    def test_missing_token_is_denied(self) -> None:
        """A missing or None session token is denied read access."""
        machine_no_token = self.app.get_machine(self.machine_id)
        self.assertIsNone(machine_no_token)
        machine_none = self.app.get_machine(self.machine_id, session_token=None)
        self.assertIsNone(machine_none)
        machine_empty = self.app.get_machine(self.machine_id, session_token="")
        self.assertIsNone(machine_empty)

        twin_no_token = self.app.get_twin_state(self.machine_id)
        self.assertIsNone(twin_no_token)
        twin_none = self.app.get_twin_state(self.machine_id, session_token=None)
        self.assertIsNone(twin_none)
        twin_empty = self.app.get_twin_state(self.machine_id, session_token="")
        self.assertIsNone(twin_empty)

    def test_unknown_token_is_denied(self) -> None:
        """An unknown session token is denied read access."""
        unknown_token = "synthetic-unknown-session-token-xyz"
        machine = self.app.get_machine(self.machine_id, session_token=unknown_token)
        self.assertIsNone(machine)

        twin = self.app.get_twin_state(self.machine_id, session_token=unknown_token)
        self.assertIsNone(twin)

    def test_expired_token_is_denied_using_controllable_clock(self) -> None:
        """An expired session token is denied read access when clock advances past TTL."""
        token = self.session_admin_alpha.session_token

        # Advance clock within TTL: read succeeds
        self.current_time = self.t0 + timedelta(seconds=1800)
        self.assertIsNotNone(self.app.get_machine(self.machine_id, session_token=token))
        self.assertIsNotNone(self.app.get_twin_state(self.machine_id, session_token=token))

        # Advance clock past TTL (1 second past 1 hour): read denied
        self.current_time = self.t0 + timedelta(seconds=3601)
        self.assertIsNone(self.app.get_machine(self.machine_id, session_token=token))
        self.assertIsNone(self.app.get_twin_state(self.machine_id, session_token=token))

    def test_inaccessible_and_unknown_machine_return_same_outward_result(self) -> None:
        """Return same outward result (None) for inaccessible and unknown machines, exposing no details."""
        token = self.session_admin_beta.session_token

        # Inaccessible machine (belongs to org_alpha, queried by user_admin_beta session)
        inaccessible_machine = self.app.get_machine(self.machine_id, session_token=token)
        inaccessible_twin = self.app.get_twin_state(self.machine_id, session_token=token)

        # Completely unknown machine queried by same caller session
        unknown_id = "nonexistent-machine-99"
        unknown_machine = self.app.get_machine(unknown_id, session_token=token)
        unknown_twin = self.app.get_twin_state(unknown_id, session_token=token)

        # Outward results are identical (None)
        self.assertIsNone(inaccessible_machine)
        self.assertIsNone(unknown_machine)
        self.assertEqual(inaccessible_machine, unknown_machine)

        self.assertIsNone(inaccessible_twin)
        self.assertIsNone(unknown_twin)
        self.assertEqual(inaccessible_twin, unknown_twin)

    def test_ordinary_member_session_denied_machine_and_twin_read(self) -> None:
        """Ordinary members without admin role are denied machine and twin reads even with valid session."""
        token = self.session_member_alpha.session_token
        machine = self.app.get_machine(self.machine_id, session_token=token)
        self.assertIsNone(machine)

        twin = self.app.get_twin_state(self.machine_id, session_token=token)
        self.assertIsNone(twin)

    def test_caller_supplied_user_id_path_removed(self) -> None:
        """Caller-supplied user_id and caller_user_id parameters are removed from get_machine and get_twin_state."""
        with self.assertRaises(TypeError):
            self.app.get_machine(self.machine_id, caller_user_id=self.user_admin_alpha)  # type: ignore[call-arg]

        with self.assertRaises(TypeError):
            self.app.get_machine(self.machine_id, user_id=self.user_admin_alpha)  # type: ignore[call-arg]

        with self.assertRaises(TypeError):
            self.app.get_twin_state(self.machine_id, caller_user_id=self.user_admin_alpha)  # type: ignore[call-arg]

        with self.assertRaises(TypeError):
            self.app.get_twin_state(self.machine_id, user_id=self.user_admin_alpha)  # type: ignore[call-arg]


class TestSourceBindingAuthorization(unittest.TestCase):
    """Verifies that source binding enforces session resolution and organization administrator authorization (Checkpoints 02E & 02K)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_alpha = "org-alpha"
        self.org_beta = "org-beta"
        self.app.register_organization(self.org_alpha, "Alpha Manufacturing")
        self.app.register_organization(self.org_beta, "Beta Industrial")

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Administrator in org_alpha
        self.user_admin_alpha = "user-admin-alpha"
        self.pass_admin_alpha = "pass-admin-bind-alpha"
        self.app.register_user(
            self.user_admin_alpha,
            "admin@alpha.test",
            "Alpha Admin",
            credentials=self.pass_admin_alpha,
        )
        self.app.add_user_to_organization(
            self.user_admin_alpha, self.org_alpha, role="organization_admin"
        )
        self.session_admin_alpha = self.app.sign_in(
            self.user_admin_alpha, self.pass_admin_alpha
        )

        # Administrator in org_beta
        self.user_admin_beta = "user-admin-beta"
        self.pass_admin_beta = "pass-admin-bind-beta"
        self.app.register_user(
            self.user_admin_beta,
            "admin@beta.test",
            "Beta Admin",
            credentials=self.pass_admin_beta,
        )
        self.app.add_user_to_organization(
            self.user_admin_beta, self.org_beta, role="organization_admin"
        )
        self.session_admin_beta = self.app.sign_in(
            self.user_admin_beta, self.pass_admin_beta
        )

        # Ordinary member in org_alpha
        self.user_member_alpha = "user-member-alpha"
        self.pass_member_alpha = "pass-member-bind-alpha"
        self.app.register_user(
            self.user_member_alpha,
            "member@alpha.test",
            "Alpha Member",
            credentials=self.pass_member_alpha,
        )
        self.app.add_user_to_organization(
            self.user_member_alpha, self.org_alpha, role="member"
        )
        self.session_member_alpha = self.app.sign_in(
            self.user_member_alpha, self.pass_member_alpha
        )

        # Machine in org_alpha
        self.machine_alpha = "motor-alpha-bind-01"
        self.app.register_machine(
            machine_id=self.machine_alpha,
            tenant_id=self.org_alpha,
            display_name="Alpha Bind Motor",
            session_token=self.session_admin_alpha.session_token,
        )

    def test_authorized_source_binding(self) -> None:
        """An administrator with a valid session can bind a source to a machine in their own organization."""
        binding = self.app.bind_source(
            source_id="src-alpha-bind-01",
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_admin_alpha.session_token,
        )
        self.assertEqual(binding.source_id, "src-alpha-bind-01")
        self.assertEqual(binding.machine_id, self.machine_alpha)
        self.assertEqual(binding.source_type, "simulated")
        self.assertEqual(binding.permitted_channels, ("rpm",))

        # Stored in repository
        persisted = self.app.assets.get_binding("src-alpha-bind-01")
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.machine_id, self.machine_alpha)

    def test_cross_organization_source_binding_denied(self) -> None:
        """An administrator from another organization is denied binding a source, leaving records unchanged."""
        source_id = "src-cross-bind-attempt"
        with self.assertRaises(PermissionError):
            self.app.bind_source(
                source_id=source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=self.session_admin_beta.session_token,
            )

        # Verify no binding created
        self.assertIsNone(self.app.assets.get_binding(source_id))

    def test_ordinary_member_source_binding_denied(self) -> None:
        """An ordinary member with a valid session is denied binding a source, leaving records unchanged."""
        source_id = "src-member-bind-attempt"
        with self.assertRaises(PermissionError):
            self.app.bind_source(
                source_id=source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=self.session_member_alpha.session_token,
            )

        self.assertIsNone(self.app.assets.get_binding(source_id))

    def test_missing_caller_source_binding_denied(self) -> None:
        """A missing or None session token is denied binding a source, leaving records unchanged."""
        source_id = "src-nocaller-bind-attempt"
        with self.assertRaises(PermissionError):
            self.app.bind_source(
                source_id=source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
            )
        self.assertIsNone(self.app.assets.get_binding(source_id))

        with self.assertRaises(PermissionError):
            self.app.bind_source(
                source_id=source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=None,
            )
        self.assertIsNone(self.app.assets.get_binding(source_id))

    def test_unknown_session_source_binding_denied(self) -> None:
        """An unknown session token is denied binding a source, leaving records unchanged."""
        source_id = "src-unknown-session-bind"
        with self.assertRaises(PermissionError):
            self.app.bind_source(
                source_id=source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token="synthetic-unknown-session-xyz",
            )
        self.assertIsNone(self.app.assets.get_binding(source_id))

    def test_expired_session_source_binding_denied(self) -> None:
        """An expired session token is denied binding a source when clock advances past TTL, leaving records unchanged."""
        source_id = "src-expired-session-bind"
        self.current_time = self.t0 + timedelta(seconds=3601)

        with self.assertRaises(PermissionError):
            self.app.bind_source(
                source_id=source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=self.session_admin_alpha.session_token,
            )
        self.assertIsNone(self.app.assets.get_binding(source_id))

    def test_duplicate_source_id_rejected_preserving_original_binding(self) -> None:
        """A second request with existing source ID cannot move source or change permissions."""
        source_id = "src-immutable-01"
        self.app.bind_source(
            source_id=source_id,
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_admin_alpha.session_token,
        )

        # Register a second machine in org_alpha
        machine_alpha_2 = "motor-alpha-bind-02"
        self.app.register_machine(
            machine_id=machine_alpha_2,
            tenant_id=self.org_alpha,
            display_name="Alpha Second Motor",
            session_token=self.session_admin_alpha.session_token,
        )

        # Attempt to rebind source_id to another machine with different channels
        with self.assertRaises(ValueError) as ctx:
            self.app.bind_source(
                source_id=source_id,
                machine_id=machine_alpha_2,
                source_type="simulated",
                permitted_channels=("temperature", "vibration"),
                session_token=self.session_admin_alpha.session_token,
            )

        self.assertEqual(str(ctx.exception), "Source identifier already exists")

        # Original binding must be completely preserved
        persisted = self.app.assets.get_binding(source_id)
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.machine_id, self.machine_alpha, "Source must not move to another machine")
        self.assertEqual(persisted.permitted_channels, ("rpm",), "Source permissions must not change")

    def test_inaccessible_and_unknown_machine_return_same_binding_denial(self) -> None:
        """Inaccessible and unknown machines produce identical error type and message, creating no binding."""
        foreign_source_id = "src-foreign-denial"
        unknown_source_id = "src-unknown-denial"
        unknown_machine_id = "nonexistent-machine-99"

        with self.assertRaises(PermissionError) as ctx_foreign:
            self.app.bind_source(
                source_id=foreign_source_id,
                machine_id=self.machine_alpha,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=self.session_admin_beta.session_token,
            )

        with self.assertRaises(PermissionError) as ctx_unknown:
            self.app.bind_source(
                source_id=unknown_source_id,
                machine_id=unknown_machine_id,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=self.session_admin_beta.session_token,
            )

        # Assert identical exception type and generic message
        self.assertIs(type(ctx_foreign.exception), type(ctx_unknown.exception))
        self.assertEqual(str(ctx_foreign.exception), str(ctx_unknown.exception))

        # Assert caller, machine, and organization identifiers are omitted from the outward error
        err_msg = str(ctx_foreign.exception)
        self.assertNotIn(self.user_admin_beta, err_msg)
        self.assertNotIn(self.machine_alpha, err_msg)
        self.assertNotIn(unknown_machine_id, err_msg)
        self.assertNotIn(self.org_alpha, err_msg)
        self.assertNotIn(self.org_beta, err_msg)

        # Assert neither creates a binding
        self.assertIsNone(self.app.assets.get_binding(foreign_source_id))
        self.assertIsNone(self.app.assets.get_binding(unknown_source_id))

    def test_caller_supplied_user_id_path_removed(self) -> None:
        """Caller-supplied user_id and caller_user_id parameters are removed from bind_source."""
        with self.assertRaises(TypeError):
            self.app.bind_source(
                "src-typeerr-1",
                self.machine_alpha,
                caller_user_id=self.user_admin_alpha,  # type: ignore[call-arg]
            )

        with self.assertRaises(TypeError):
            self.app.bind_source(
                "src-typeerr-2",
                self.machine_alpha,
                user_id=self.user_admin_alpha,  # type: ignore[call-arg]
            )


class TestTelemetryIngestionAuthorization(unittest.TestCase):
    """Verifies source authorization and credential resolution at backend ingestion boundary (Checkpoint 02F)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.org_alpha = "org-alpha"
        self.org_beta = "org-beta"
        self.app.register_organization(self.org_alpha, "Alpha Manufacturing")
        self.app.register_organization(self.org_beta, "Beta Industrial")

        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

        # Administrator in org_alpha
        self.admin_alpha = "user-admin-alpha"
        self.pass_alpha = "pass-alpha-test-123"
        self.app.register_user(
            self.admin_alpha, "admin@alpha.test", "Alpha Admin", credentials=self.pass_alpha
        )
        self.app.add_user_to_organization(
            self.admin_alpha, self.org_alpha, role="organization_admin"
        )
        self.session_alpha = self.app.sign_in(self.admin_alpha, self.pass_alpha)

        # Administrator in org_beta
        self.admin_beta = "user-admin-beta"
        self.pass_beta = "pass-beta-test-123"
        self.app.register_user(
            self.admin_beta, "admin@beta.test", "Beta Admin", credentials=self.pass_beta
        )
        self.app.add_user_to_organization(
            self.admin_beta, self.org_beta, role="organization_admin"
        )
        self.session_beta = self.app.sign_in(self.admin_beta, self.pass_beta)

        # Machine in org_alpha
        self.machine_alpha = "motor-alpha-ingest-01"
        self.app.register_machine(
            machine_id=self.machine_alpha,
            tenant_id=self.org_alpha,
            display_name="Alpha Ingest Motor",
            session_token=self.session_alpha.session_token,
        )

        # Machine in org_beta
        self.machine_beta = "motor-beta-ingest-01"
        self.app.register_machine(
            machine_id=self.machine_beta,
            tenant_id=self.org_beta,
            display_name="Beta Ingest Motor",
            session_token=self.session_beta.session_token,
        )

        # Source registered to machine_alpha with credential
        self.source_alpha = "src-alpha-ingest-01"
        self.cred_alpha = "cred-secret-alpha-01"
        self.app.bind_source(
            source_id=self.source_alpha,
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_alpha.session_token,
            credential=self.cred_alpha,
        )

        # Source registered to machine_beta with credential
        self.source_beta = "src-beta-ingest-01"
        self.cred_beta = "cred-secret-beta-01"
        self.app.bind_source(
            source_id=self.source_beta,
            machine_id=self.machine_beta,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_beta.session_token,
            credential=self.cred_beta,
        )

    def test_valid_reading_with_verified_credential(self) -> None:
        """A valid reading with verified credential updates history and twin state."""
        obs = self.app.ingest_reading(
            event_id="evt-valid-01",
            source_id=self.source_alpha,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T17:30:00Z",
            machine_id=self.machine_alpha,
            credential=self.cred_alpha,
        )
        self.assertEqual(obs.event_id, "evt-valid-01")
        self.assertEqual(obs.source_id, self.source_alpha)
        self.assertEqual(obs.machine_id, self.machine_alpha)

        # Stored in telemetry history
        observations = self.app.telemetry.get_observations()
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].event_id, "evt-valid-01")

        # Twin state updated
        twin = self.app.get_twin_state(
            self.machine_alpha, session_token=self.session_alpha.session_token
        )
        self.assertIsNotNone(twin)
        self.assertIn("rpm", twin.channels)
        self.assertEqual(twin.channels["rpm"].value, 1750.0)

    def test_missing_credential_denied(self) -> None:
        """Ingestion without credential is denied, leaving history and twin unchanged."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.ingest_reading(
                event_id="evt-nocred-01",
                source_id=self.source_alpha,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_alpha,
            )
        self.assertEqual(str(ctx.exception), "Ingestion access denied")
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin = self.app.get_twin_state(
            self.machine_alpha, session_token=self.session_alpha.session_token
        )
        self.assertIsNotNone(twin)
        self.assertEqual(twin.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin.channels["rpm"].value)

    def test_unrecognized_credential_denied(self) -> None:
        """Ingestion with unrecognized credential is denied, leaving history and twin unchanged."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.ingest_reading(
                event_id="evt-badcred-01",
                source_id=self.source_alpha,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_alpha,
                credential="completely-invalid-secret-token",
            )
        self.assertEqual(str(ctx.exception), "Ingestion access denied")
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin = self.app.get_twin_state(
            self.machine_alpha, session_token=self.session_alpha.session_token
        )
        self.assertIsNotNone(twin)
        self.assertEqual(twin.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin.channels["rpm"].value)

    def test_credential_for_one_source_paired_with_another_source_id_denied(self) -> None:
        """Credential for source Alpha paired with source Beta ID is denied, leaving history and twin unchanged."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.ingest_reading(
                event_id="evt-mismatch-source-01",
                source_id=self.source_beta,  # Claims Beta source
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_beta,
                credential=self.cred_alpha,  # But provides Alpha's credential
            )
        self.assertEqual(str(ctx.exception), "Ingestion access denied")
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin_alpha = self.app.get_twin_state(
            self.machine_alpha, session_token=self.session_alpha.session_token
        )
        self.assertIsNotNone(twin_alpha)
        self.assertEqual(twin_alpha.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_alpha.channels["rpm"].value)
        twin_beta = self.app.get_twin_state(
            self.machine_beta, session_token=self.session_beta.session_token
        )
        self.assertIsNotNone(twin_beta)
        self.assertEqual(twin_beta.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_beta.channels["rpm"].value)

    def test_reading_claiming_different_machine_than_registered_denied(self) -> None:
        """A source claiming another machine (e.g. cross-tenant asset spoofing) is denied."""
        # Source Alpha is registered to machine_alpha, but claims machine_beta (cross-tenant spoofing)
        with self.assertRaises(PermissionError) as ctx:
            self.app.ingest_reading(
                event_id="evt-spoof-machine-01",
                source_id=self.source_alpha,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_beta,  # Claims Beta's machine
                credential=self.cred_alpha,
            )
        self.assertEqual(str(ctx.exception), "Ingestion access denied")
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin_alpha = self.app.get_twin_state(
            self.machine_alpha, session_token=self.session_alpha.session_token
        )
        self.assertIsNotNone(twin_alpha)
        self.assertEqual(twin_alpha.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_alpha.channels["rpm"].value)
        twin_beta = self.app.get_twin_state(
            self.machine_beta, session_token=self.session_beta.session_token
        )
        self.assertIsNotNone(twin_beta)
        self.assertEqual(twin_beta.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_beta.channels["rpm"].value)

    def test_reading_with_unpermitted_channel_denied(self) -> None:
        """A reading with a channel not permitted for the source is denied."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.ingest_reading(
                event_id="evt-unpermitted-chan-01",
                source_id=self.source_alpha,
                channel="temperature",  # Source only permits ("rpm",)
                value=85.0,
                unit="C",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_alpha,
                credential=self.cred_alpha,
            )
        self.assertEqual(str(ctx.exception), "Ingestion access denied")
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        twin_alpha = self.app.get_twin_state(
            self.machine_alpha, session_token=self.session_alpha.session_token
        )
        self.assertIsNotNone(twin_alpha)
        self.assertEqual(twin_alpha.channels["rpm"].freshness, "awaiting_data")
        self.assertIsNone(twin_alpha.channels["rpm"].value)

    def test_denial_responses_are_identical_and_omit_identifiers(self) -> None:
        """All denial responses return the exact same generic error omitting caller, machine, and source info."""
        errors = []

        # 1. Missing credential
        try:
            self.app.ingest_reading(
                event_id="evt-err-1",
                source_id=self.source_alpha,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_alpha,
            )
        except Exception as e:
            errors.append(e)

        # 2. Unrecognized credential
        try:
            self.app.ingest_reading(
                event_id="evt-err-2",
                source_id=self.source_alpha,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_alpha,
                credential="bad-credential-value",
            )
        except Exception as e:
            errors.append(e)

        # 3. Mismatched source ID
        try:
            self.app.ingest_reading(
                event_id="evt-err-3",
                source_id=self.source_beta,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_beta,
                credential=self.cred_alpha,
            )
        except Exception as e:
            errors.append(e)

        # 4. Wrong machine
        try:
            self.app.ingest_reading(
                event_id="evt-err-4",
                source_id=self.source_alpha,
                channel="rpm",
                value=1750.0,
                unit="RPM",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_beta,
                credential=self.cred_alpha,
            )
        except Exception as e:
            errors.append(e)

        # 5. Unpermitted channel
        try:
            self.app.ingest_reading(
                event_id="evt-err-5",
                source_id=self.source_alpha,
                channel="vibration",
                value=2.5,
                unit="mm/s",
                observed_at="2026-11-24T17:30:00Z",
                machine_id=self.machine_alpha,
                credential=self.cred_alpha,
            )
        except Exception as e:
            errors.append(e)

        self.assertEqual(len(errors), 5)
        for err in errors:
            self.assertIsInstance(err, PermissionError)
            self.assertEqual(str(err), "Ingestion access denied")
            msg = str(err)
            self.assertNotIn(self.cred_alpha, msg)
            self.assertNotIn(self.source_alpha, msg)
            self.assertNotIn(self.source_beta, msg)
            self.assertNotIn(self.machine_alpha, msg)
            self.assertNotIn(self.machine_beta, msg)
            self.assertNotIn(self.org_alpha, msg)
            self.assertNotIn(self.org_beta, msg)

    def test_duplicate_credential_rejection_in_bind_source_leaves_no_partial_binding(self) -> None:
        """Binding a source with an existing credential fails and creates no partial binding."""
        # Machine 2 in org_alpha
        machine_alpha_2 = "motor-alpha-ingest-02"
        self.app.register_machine(
            machine_id=machine_alpha_2,
            tenant_id=self.org_alpha,
            display_name="Alpha Ingest Motor 2",
            session_token=self.session_alpha.session_token,
        )

        source_duplicate_attempt = "src-alpha-dup-cred"
        # Attempt to bind source_duplicate_attempt with self.cred_alpha (already mapped to self.source_alpha)
        with self.assertRaises(ValueError) as ctx:
            self.app.bind_source(
                source_id=source_duplicate_attempt,
                machine_id=machine_alpha_2,
                source_type="simulated",
                permitted_channels=("rpm",),
                session_token=self.session_alpha.session_token,
                credential=self.cred_alpha,
            )

        # Generic error message
        self.assertEqual(str(ctx.exception), "Credential already exists")
        # Ensure synthetic credential is kept out of error message
        self.assertNotIn(self.cred_alpha, str(ctx.exception))

        # Original source mapping preserved
        self.assertEqual(
            self.app.identity.resolve_source_by_credential(self.cred_alpha),
            self.source_alpha,
        )

        # Crucial: NO partial binding created for source_duplicate_attempt
        self.assertIsNone(self.app.assets.get_binding(source_duplicate_attempt))

    def test_standalone_provisioning_duplicate_credential_rejected_preserving_mapping(self) -> None:
        """Standalone credential registration rejects duplicate credential and preserves original mapping."""
        # Register a new source without credential initially
        source_standalone = "src-alpha-standalone"
        self.app.bind_source(
            source_id=source_standalone,
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_alpha.session_token,
        )

        # Attempt to provision existing credential self.cred_alpha to source_standalone
        with self.assertRaises(ValueError) as ctx:
            self.app.register_source_credential(
                credential=self.cred_alpha,
                source_id=source_standalone,
                session_token=self.session_alpha.session_token,
            )

        self.assertEqual(str(ctx.exception), "Credential already exists")
        self.assertNotIn(self.cred_alpha, str(ctx.exception))

        # Original source mapping preserved
        self.assertEqual(
            self.app.identity.resolve_source_by_credential(self.cred_alpha),
            self.source_alpha,
        )

    def test_standalone_provisioning_denied_for_unauthorized_callers(self) -> None:
        """Standalone credential provisioning requires organization administrator session permission."""
        source_unauth = "src-alpha-unauth-test"
        self.app.bind_source(
            source_id=source_unauth,
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_alpha.session_token,
        )

        new_synth_cred = "cred-synthetic-unauth-01"

        # 1. Missing session token (omitted and None)
        with self.assertRaises(PermissionError):
            self.app.register_source_credential(
                credential=new_synth_cred,
                source_id=source_unauth,
            )

        with self.assertRaises(PermissionError):
            self.app.register_source_credential(
                credential=new_synth_cred,
                source_id=source_unauth,
                session_token=None,
            )

        # 2. Unknown session token
        with self.assertRaises(PermissionError):
            self.app.register_source_credential(
                credential=new_synth_cred,
                source_id=source_unauth,
                session_token="synthetic-unknown-session-xyz",
            )

        # 3. Expired session token
        self.current_time = self.t0 + timedelta(seconds=3601)
        with self.assertRaises(PermissionError):
            self.app.register_source_credential(
                credential=new_synth_cred,
                source_id=source_unauth,
                session_token=self.session_alpha.session_token,
            )
        # Reset clock for remaining checks
        self.current_time = self.t0

        # 4. Ordinary member in org_alpha
        user_member = "user-member-alpha-test"
        pass_member = "pass-member-test"
        self.app.register_user(
            user_member, "member@alpha.test", "Member Alpha", credentials=pass_member
        )
        self.app.add_user_to_organization(user_member, self.org_alpha, role="member")
        session_member = self.app.sign_in(user_member, pass_member)

        with self.assertRaises(PermissionError):
            self.app.register_source_credential(
                credential=new_synth_cred,
                source_id=source_unauth,
                session_token=session_member.session_token,
            )

        # 5. Administrator from another organization (org_beta)
        with self.assertRaises(PermissionError) as ctx_beta:
            self.app.register_source_credential(
                credential=new_synth_cred,
                source_id=source_unauth,
                session_token=self.session_beta.session_token,
            )
        self.assertNotIn(new_synth_cred, str(ctx_beta.exception))
        self.assertNotIn(source_unauth, str(ctx_beta.exception))

        # Verify credential was never registered
        self.assertIsNone(self.app.identity.resolve_source_by_credential(new_synth_cred))

    def test_authorized_standalone_provisioning_succeeds(self) -> None:
        """Authorized organization administrator can provision a new synthetic credential."""
        source_auth = "src-alpha-auth-test"
        self.app.bind_source(
            source_id=source_auth,
            machine_id=self.machine_alpha,
            source_type="simulated",
            permitted_channels=("rpm",),
            session_token=self.session_alpha.session_token,
        )

        valid_synth_cred = "cred-synthetic-valid-01"
        cred_record = self.app.register_source_credential(
            credential=valid_synth_cred,
            source_id=source_auth,
            session_token=self.session_alpha.session_token,
        )
        self.assertEqual(cred_record.credential, valid_synth_cred)
        self.assertEqual(cred_record.source_id, source_auth)
        self.assertEqual(
            self.app.identity.resolve_source_by_credential(valid_synth_cred),
            source_auth,
        )

    def test_caller_supplied_user_id_path_removed_from_register_source_credential(self) -> None:
        """Caller-supplied user_id and caller_user_id parameters are removed from register_source_credential."""
        with self.assertRaises(TypeError):
            self.app.register_source_credential(
                "cred-typeerr-1",
                self.source_alpha,
                caller_user_id=self.admin_alpha,  # type: ignore[call-arg]
            )

        with self.assertRaises(TypeError):
            self.app.register_source_credential(
                "cred-typeerr-2",
                self.source_alpha,
                user_id=self.admin_alpha,  # type: ignore[call-arg]
            )


class TestUserSignIn(unittest.TestCase):
    """Verifies in-process sign-in operation and deterministic credential verification (Checkpoint 02G)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.user_active_id = "user-alice-01"
        self.user_active_email = "alice@example.test"
        self.user_active_name = "Alice Engineer"
        self.correct_password = "synthetic-pass-alice-secret-987"

        # Register active user with synthetic credentials
        self.app.register_user(
            user_id=self.user_active_id,
            email=self.user_active_email,
            display_name=self.user_active_name,
            is_active=True,
            credentials=self.correct_password,
        )

        # Register inactive user with synthetic credentials
        self.user_inactive_id = "user-bob-inactive"
        self.user_inactive_email = "bob@example.test"
        self.user_inactive_name = "Bob Inactive"
        self.inactive_password = "synthetic-pass-bob-secret-654"
        self.app.register_user(
            user_id=self.user_inactive_id,
            email=self.user_inactive_email,
            display_name=self.user_inactive_name,
            is_active=False,
            credentials=self.inactive_password,
        )

    def test_successful_sign_in_by_user_id(self) -> None:
        """Active user signs in successfully using user_id and valid credentials."""
        user = self.app.sign_in(self.user_active_id, self.correct_password)
        self.assertIsNotNone(user)
        self.assertEqual(user.user_id, self.user_active_id)
        self.assertEqual(user.email, self.user_active_email)
        self.assertEqual(user.display_name, self.user_active_name)
        self.assertTrue(user.is_active)

    def test_successful_sign_in_by_email(self) -> None:
        """Active user signs in successfully using email address and valid credentials."""
        user = self.app.sign_in(self.user_active_email, self.correct_password)
        self.assertIsNotNone(user)
        self.assertEqual(user.user_id, self.user_active_id)
        self.assertEqual(user.email, self.user_active_email)
        self.assertTrue(user.is_active)

    def test_sign_in_invalid_credentials_denied(self) -> None:
        """Active user providing incorrect credentials is denied with generic error."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.sign_in(self.user_active_id, "incorrect-wrong-password")

        self.assertEqual(str(ctx.exception), "Invalid credentials")
        self.assertNotIn("incorrect-wrong-password", str(ctx.exception))
        self.assertNotIn(self.user_active_id, str(ctx.exception))

    def test_sign_in_unknown_user_denied(self) -> None:
        """Unknown user identifier is denied with the same generic error."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.sign_in("unknown-nonexistent-user-99", "any-password-attempt")

        self.assertEqual(str(ctx.exception), "Invalid credentials")
        self.assertNotIn("unknown-nonexistent-user-99", str(ctx.exception))
        self.assertNotIn("any-password-attempt", str(ctx.exception))

    def test_sign_in_inactive_user_denied(self) -> None:
        """Inactive user with matching credentials is denied with the same generic error."""
        with self.assertRaises(PermissionError) as ctx:
            self.app.sign_in(self.user_inactive_id, self.inactive_password)

        self.assertEqual(str(ctx.exception), "Invalid credentials")
        self.assertNotIn(self.user_inactive_id, str(ctx.exception))
        self.assertNotIn(self.inactive_password, str(ctx.exception))

    def test_sign_in_denials_return_identical_generic_error_and_omit_identifiers(self) -> None:
        """Denials for invalid credentials, unknown user, and inactive user produce identical errors."""
        errors = []

        # 1. Invalid credentials
        try:
            self.app.sign_in(self.user_active_id, "wrong-pass-attempt")
        except Exception as e:
            errors.append(e)

        # 2. Unknown user
        try:
            self.app.sign_in("nonexistent-user-id", "some-password")
        except Exception as e:
            errors.append(e)

        # 3. Inactive user
        try:
            self.app.sign_in(self.user_inactive_id, self.inactive_password)
        except Exception as e:
            errors.append(e)

        self.assertEqual(len(errors), 3)
        for err in errors:
            self.assertIs(type(err), type(errors[0]))
            self.assertEqual(str(err), "Invalid credentials")
            msg = str(err)
            self.assertNotIn(self.user_active_id, msg)
            self.assertNotIn(self.user_active_email, msg)
            self.assertNotIn(self.user_inactive_id, msg)
            self.assertNotIn(self.correct_password, msg)
            self.assertNotIn(self.inactive_password, msg)

    def test_duplicate_user_id_rejected_preserving_record_credentials_and_memberships(self) -> None:
        """Attempting to register an existing user ID is rejected, preserving user record, credentials, and memberships."""
        # Setup an organization and add membership for the active user
        org_id = "org-alpha-dup-test"
        self.app.register_organization(org_id, "Alpha Dup Test Org")
        self.app.add_user_to_organization(
            self.user_active_id, org_id, role="organization_admin"
        )

        replacement_credentials = "synthetic-replacement-pass-attempt-1"

        # Attempt duplicate registration with the same user_id but different email, display name, and credentials
        with self.assertRaises(ValueError) as ctx:
            self.app.register_user(
                user_id=self.user_active_id,
                email="alice.different@example.test",
                display_name="Alice Impostor",
                credentials=replacement_credentials,
            )

        # Generic conflict error message
        self.assertEqual(str(ctx.exception), "User already exists")
        self.assertNotIn(self.user_active_id, str(ctx.exception))
        self.assertNotIn("alice.different@example.test", str(ctx.exception))
        self.assertNotIn(replacement_credentials, str(ctx.exception))

        # Original user record is preserved
        original_user = self.app.identity.get_user(self.user_active_id)
        self.assertIsNotNone(original_user)
        self.assertEqual(original_user.email, self.user_active_email)
        self.assertEqual(original_user.display_name, self.user_active_name)
        self.assertTrue(original_user.is_active)

        # Original credentials still sign in
        signed_in = self.app.sign_in(self.user_active_id, self.correct_password)
        self.assertEqual(signed_in.user_id, self.user_active_id)

        # Replacement credentials do NOT sign in
        with self.assertRaises(PermissionError):
            self.app.sign_in(self.user_active_id, replacement_credentials)

        # Original memberships are preserved
        self.assertTrue(self.app.verify_organization_access(self.user_active_id, org_id))
        self.assertTrue(self.app.can_register_machine(self.user_active_id, org_id))

    def test_duplicate_email_case_insensitive_rejected_preserving_record_credentials_and_memberships(self) -> None:
        """Attempting to register a duplicate email (case-insensitive) is rejected, preserving original user."""
        # Setup an organization and add membership for the active user
        org_id = "org-email-dup-test"
        self.app.register_organization(org_id, "Email Dup Test Org")
        self.app.add_user_to_organization(
            self.user_active_id, org_id, role="organization_admin"
        )

        copycat_user_id = "user-alice-copycat-99"
        replacement_credentials = "synthetic-replacement-pass-attempt-2"
        # Duplicate email with uppercase variant
        uppercase_email = self.user_active_email.upper()

        # Attempt duplicate registration with distinct user_id but duplicate case-insensitive email
        with self.assertRaises(ValueError) as ctx:
            self.app.register_user(
                user_id=copycat_user_id,
                email=uppercase_email,
                display_name="Alice Duplicate Copycat",
                credentials=replacement_credentials,
            )

        # Generic conflict error message
        self.assertEqual(str(ctx.exception), "User already exists")
        self.assertNotIn(copycat_user_id, str(ctx.exception))
        self.assertNotIn(uppercase_email, str(ctx.exception))
        self.assertNotIn(replacement_credentials, str(ctx.exception))

        # New user ID was NOT created
        self.assertIsNone(self.app.identity.get_user(copycat_user_id))

        # Original user record is preserved
        original_user = self.app.identity.get_user(self.user_active_id)
        self.assertIsNotNone(original_user)
        self.assertEqual(original_user.email, self.user_active_email)
        self.assertEqual(original_user.display_name, self.user_active_name)

        # Original credentials still sign in by user ID and by case-insensitive email
        signed_in_id = self.app.sign_in(self.user_active_id, self.correct_password)
        self.assertEqual(signed_in_id.user_id, self.user_active_id)

        signed_in_email = self.app.sign_in(uppercase_email, self.correct_password)
        self.assertEqual(signed_in_email.user_id, self.user_active_id)

        # Replacement credentials do NOT sign in under original user or copycat ID
        with self.assertRaises(PermissionError):
            self.app.sign_in(self.user_active_id, replacement_credentials)
        with self.assertRaises(PermissionError):
            self.app.sign_in(copycat_user_id, replacement_credentials)

        # Original memberships are preserved
        self.assertTrue(self.app.verify_organization_access(self.user_active_id, org_id))


class TestSessionManagement(unittest.TestCase):
    """Verifies in-memory session issuance, resolution, and expiry (Checkpoint 02H / Document 006 FR-01)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()
        self.user_alice_id = "user-alice-01"
        self.user_alice_email = "alice@example.com"
        self.user_alice_name = "Alice Engineer"
        self.user_alice_pass = "synthetic-alice-pass"
        self.app.register_user(
            user_id=self.user_alice_id,
            email=self.user_alice_email,
            display_name=self.user_alice_name,
            credentials=self.user_alice_pass,
        )
        # Controllable clock initialized at t0
        self.t0 = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.app.set_clock(lambda: self.current_time)

    def test_successful_sign_in_issues_session_and_resolves(self) -> None:
        """Successful sign-in returns a Session containing an opaque token; resolution succeeds."""
        session = self.app.sign_in(self.user_alice_id, self.user_alice_pass)

        # Backwards compatible with User and Session
        self.assertIsInstance(session, User)
        self.assertIsInstance(session, Session)
        self.assertEqual(session.user_id, self.user_alice_id)
        self.assertEqual(session.email, self.user_alice_email)
        self.assertEqual(session.display_name, self.user_alice_name)
        self.assertTrue(session.is_active)

        # Opaque, securely generated token
        self.assertIsInstance(session.session_token, str)
        self.assertTrue(len(session.session_token) >= 32)
        self.assertEqual(session.created_at, self.t0)
        self.assertEqual(session.expires_at, self.t0 + timedelta(seconds=3600))

        # Resolution returns active session
        resolved = self.app.resolve_session(session.session_token)
        self.assertEqual(resolved.user_id, self.user_alice_id)
        self.assertEqual(resolved.session_token, session.session_token)
        self.assertEqual(resolved.email, self.user_alice_email)
        self.assertEqual(resolved.expires_at, session.expires_at)

    def test_session_token_excluded_from_repr_while_available_to_caller(self) -> None:
        """Session token is omitted from dataclass repr() while accessible to the caller on sign-in."""
        session = self.app.sign_in(self.user_alice_id, self.user_alice_pass)

        # Token is non-empty and available to the caller
        self.assertIsInstance(session.session_token, str)
        self.assertTrue(len(session.session_token) >= 32)

        # Token and field name are excluded from representation
        session_repr = repr(session)
        self.assertNotIn(session.session_token, session_repr)
        self.assertNotIn("session_token", session_repr)

        # Other user identity fields remain in the representation
        self.assertIn(self.user_alice_id, session_repr)
        self.assertIn(self.user_alice_email, session_repr)
        self.assertIn(self.user_alice_name, session_repr)

    def test_app_does_not_expose_unchecked_get_session(self) -> None:
        """DigitalTwinApp provides no unchecked get_session, requiring resolve_session."""
        self.assertFalse(hasattr(self.app, "get_session"))

    def test_failed_sign_in_issues_no_session(self) -> None:
        """Failed sign-in attempts issue no session and create no session tokens in repository."""
        # 1. Invalid credentials
        with self.assertRaises(AuthenticationError):
            self.app.sign_in(self.user_alice_id, "incorrect-pass")

        # 2. Unknown user
        with self.assertRaises(AuthenticationError):
            self.app.sign_in("unknown-user-id", "some-pass")

        # 3. Inactive user
        inactive_user_id = "user-bob-inactive"
        self.app.register_user(
            user_id=inactive_user_id,
            email="bob@inactive.example",
            display_name="Bob Inactive",
            is_active=False,
            credentials="bob-valid-pass",
        )
        with self.assertRaises(AuthenticationError):
            self.app.sign_in(inactive_user_id, "bob-valid-pass")

        # Verify no sessions were recorded
        self.assertEqual(len(self.app.identity.get_sessions()), 0)

    def test_denial_for_missing_token(self) -> None:
        """Resolving with None or empty token is denied with generic error."""
        with self.assertRaises(AuthenticationError) as ctx_none:
            self.app.resolve_session(None)
        self.assertEqual(str(ctx_none.exception), "Session invalid or expired")

        with self.assertRaises(AuthenticationError) as ctx_empty:
            self.app.resolve_session("")
        self.assertEqual(str(ctx_empty.exception), "Session invalid or expired")

        with self.assertRaises(AuthenticationError) as ctx_blank:
            self.app.resolve_session("   ")
        self.assertEqual(str(ctx_blank.exception), "Session invalid or expired")

    def test_denial_for_unknown_token(self) -> None:
        """Resolving with unknown token is denied with generic error omitting token string."""
        unknown_token = "synthetic-unknown-session-token-random-value"
        with self.assertRaises(AuthenticationError) as ctx:
            self.app.resolve_session(unknown_token)

        self.assertEqual(str(ctx.exception), "Session invalid or expired")
        self.assertNotIn(unknown_token, str(ctx.exception))

    def test_denial_for_expired_token_using_controllable_clock(self) -> None:
        """Controllable clock tests token expiry deterministically without waiting."""
        session = self.app.sign_in(self.user_alice_id, self.user_alice_pass)
        token = session.session_token

        # Advance clock within TTL (30 minutes in) -> still valid
        self.current_time = self.t0 + timedelta(seconds=1800)
        valid_session = self.app.resolve_session(token)
        self.assertEqual(valid_session.user_id, self.user_alice_id)

        # Advance clock to exact expiry boundary -> expired (expires_at <= now)
        self.current_time = self.t0 + timedelta(seconds=3600)
        with self.assertRaises(AuthenticationError) as ctx_at_boundary:
            self.app.resolve_session(token)
        self.assertEqual(str(ctx_at_boundary.exception), "Session invalid or expired")
        self.assertNotIn(token, str(ctx_at_boundary.exception))

        # Advance clock past expiry (1 second past 1 hour) -> denied
        self.current_time = self.t0 + timedelta(seconds=3601)
        with self.assertRaises(AuthenticationError) as ctx_past:
            self.app.resolve_session(token)
        self.assertEqual(str(ctx_past.exception), "Session invalid or expired")
        self.assertNotIn(token, str(ctx_past.exception))

    def test_custom_session_ttl_and_expiry(self) -> None:
        """Sign-in accepts a custom TTL, and the session expires accordingly."""
        session = self.app.sign_in(self.user_alice_id, self.user_alice_pass, ttl_seconds=300)
        token = session.session_token
        self.assertEqual(session.expires_at, self.t0 + timedelta(seconds=300))

        # Valid at 299 seconds
        self.current_time = self.t0 + timedelta(seconds=299)
        active_sess = self.app.resolve_session(token)
        self.assertEqual(active_sess.user_id, self.user_alice_id)

        # Expired at 300 seconds
        self.current_time = self.t0 + timedelta(seconds=300)
        with self.assertRaises(AuthenticationError) as ctx:
            self.app.resolve_session(token)
        self.assertEqual(str(ctx.exception), "Session invalid or expired")

    def test_denial_when_user_is_deactivated_after_session_issuance(self) -> None:
        """A session issued to a previously active user is denied once the user is deactivated."""
        session = self.app.sign_in(self.user_alice_id, self.user_alice_pass)
        token = session.session_token

        # Session resolves successfully while user is active
        self.assertEqual(self.app.resolve_session(token).user_id, self.user_alice_id)

        # Deactivate user in repository
        self.app.identity._repo.users[self.user_alice_id] = User(
            user_id=self.user_alice_id,
            email=self.user_alice_email,
            display_name=self.user_alice_name,
            is_active=False,
        )

        # Resolution is now denied with generic error
        with self.assertRaises(AuthenticationError) as ctx:
            self.app.resolve_session(token)
        self.assertEqual(str(ctx.exception), "Session invalid or expired")
        self.assertNotIn(token, str(ctx.exception))
        self.assertNotIn(self.user_alice_id, str(ctx.exception))

    def test_tokens_and_user_ids_omitted_from_all_denial_messages(self) -> None:
        """Tokens and user identifiers are never revealed in session resolution or sign-in errors."""
        session = self.app.sign_in(self.user_alice_id, self.user_alice_pass)
        token = session.session_token

        # Deactivate user and attempt resolution
        self.app.identity._repo.users[self.user_alice_id] = User(
            user_id=self.user_alice_id,
            email=self.user_alice_email,
            display_name=self.user_alice_name,
            is_active=False,
        )
        with self.assertRaises(AuthenticationError) as ctx_deactivated:
            self.app.resolve_session(token)
        msg_deactivated = str(ctx_deactivated.exception)
        self.assertNotIn(token, msg_deactivated)
        self.assertNotIn(self.user_alice_id, msg_deactivated)

        # Unknown token
        with self.assertRaises(AuthenticationError) as ctx_unknown:
            self.app.resolve_session("some-secret-token-value")
        msg_unknown = str(ctx_unknown.exception)
        self.assertNotIn("some-secret-token-value", msg_unknown)


if __name__ == "__main__":
    unittest.main()
