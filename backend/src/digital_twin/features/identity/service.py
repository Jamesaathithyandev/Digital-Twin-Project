"""Identity and tenant membership feature service.

CDT Stage 02 (Checkpoints 02A & 02B).
Includes TestOnlyInMemoryIdentityRepository for unit testing and repository protocol compatibility.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Optional, Tuple


@dataclass(frozen=True)
class User:
    """Registered platform user."""

    user_id: str
    email: str
    display_name: str
    is_active: bool = True


@dataclass(frozen=True)
class Organization:
    """Organization / tenant entity."""

    organization_id: str
    display_name: str
    is_active: bool = True


@dataclass(frozen=True)
class TenantMembership:
    """Membership record binding a user to an organization with assigned role and capabilities."""

    user_id: str
    organization_id: str
    role: str = "member"
    is_active: bool = True
    capabilities: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SourceCredential:
    """Credential binding an ingestion identity to a source ID.

    CDT Stage 02 / Checkpoint 02F.
    """

    credential: str
    source_id: str
    is_active: bool = True


class AuthenticationError(PermissionError):
    """Raised when user sign-in authentication fails.

    CDT Stage 02 / Checkpoint 02G & 02H.
    Subclasses PermissionError to maintain permission denial compatibility.
    """

    pass


@dataclass(frozen=True)
class Session(User):
    """Active user session issued upon successful sign-in.

    CDT Stage 02 / Checkpoint 02H.
    Subclasses User so session acts as a verified User identity while providing token/expiry.
    Session token is excluded from dataclass representation (repr=False) so it is
    never accidentally leaked in string representations, logs, or traces.
    """

    session_token: str = field(default="", repr=False)
    created_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None


class TestOnlyInMemoryIdentityRepository:
    """Test-only in-memory storage for users, organizations, and memberships.

    WARNING: Non-persistent storage for test and checkpoint verification only.
    """

    def __init__(self) -> None:
        self.users: Dict[str, User] = {}
        self.organizations: Dict[str, Organization] = {}
        # Key: (user_id, organization_id)
        self.memberships: Dict[Tuple[str, str], TenantMembership] = {}
        # Key: credential string
        self.source_credentials: Dict[str, SourceCredential] = {}
        # Key: user_id -> synthetic password / credential string
        self.user_credentials: Dict[str, str] = {}
        # Key: session_token -> Session
        self.sessions: Dict[str, Session] = {}

    def get_user(self, user_id: str) -> Optional[User]:
        return self.users.get(user_id)

    def get_user_by_email(self, email: str) -> Optional[User]:
        norm = email.strip().lower()
        for u in self.users.values():
            if u.email.strip().lower() == norm:
                return u
        return None

    def save_user(self, user: User, credentials: Optional[str] = None) -> None:
        self.users[user.user_id] = user
        if credentials is not None:
            self.user_credentials[user.user_id] = credentials

    def set_user_credentials(self, user_id: str, credentials: str) -> None:
        self.user_credentials[user_id] = credentials

    def verify_user_credentials(self, user_id: str, credentials: str) -> bool:
        expected = self.user_credentials.get(user_id)
        if expected is None:
            return False
        return expected == credentials

    def save_organization(self, org: Organization) -> None:
        self.organizations[org.organization_id] = org

    def get_organization(self, organization_id: str) -> Optional[Organization]:
        return self.organizations.get(organization_id)

    def save_membership(self, membership: TenantMembership) -> None:
        self.memberships[(membership.user_id, membership.organization_id)] = membership

    def get_membership(self, user_id: str, organization_id: str) -> Optional[TenantMembership]:
        return self.memberships.get((user_id, organization_id))

    def list_accessible_organizations(self, user_id: str) -> Tuple[str, ...]:
        user = self.users.get(user_id)
        if user is None or not user.is_active:
            return ()
        orgs: list[str] = []
        for (uid, oid), mem in self.memberships.items():
            if uid == user_id and mem.is_active:
                org = self.organizations.get(oid)
                if org is not None and org.is_active:
                    orgs.append(oid)
        orgs.sort()
        return tuple(orgs)

    def save_session(self, session: Session) -> None:
        self.sessions[session.session_token] = session

    def get_session(self, session_token: str) -> Optional[Session]:
        return self.sessions.get(session_token)

    def save_source_credential(self, cred: SourceCredential) -> None:
        self.source_credentials[cred.credential] = cred

    def get_source_credential(self, credential: str) -> Optional[SourceCredential]:
        return self.source_credentials.get(credential)


class TestOnlyDeterministicCredentialVerifier:
    """Deterministic test-only credential verifier for synthetic fixtures.

    CDT Stage 02 / Checkpoint 02G.
    """

    def __init__(self, repository: object) -> None:
        self._repo = repository

    def verify_credentials(self, user_id: str, credentials: str) -> bool:
        """Verify provided synthetic credentials against repository."""
        return self._repo.verify_user_credentials(user_id, credentials)


class IdentityService:
    """In-process interface for user identity, memberships, and role-based access."""

    def __init__(
        self,
        repository: Optional[object] = None,
        verifier: Optional[object] = None,
        clock: Optional[Callable[[], datetime]] = None,
        session_ttl_seconds: int = 3600,
    ) -> None:
        self._repo = repository or TestOnlyInMemoryIdentityRepository()
        self._verifier = verifier or TestOnlyDeterministicCredentialVerifier(self._repo)
        self._clock: Callable[[], datetime] = clock or (lambda: datetime.now(timezone.utc))
        self._session_ttl_seconds = session_ttl_seconds

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        """Set a controllable clock for testing expiry without waiting."""
        self._clock = clock

    def register_user(
        self,
        user_id: str,
        email: str,
        display_name: str,
        is_active: bool = True,
        credentials: Optional[str] = None,
    ) -> User:
        """Register a user in the identity store."""
        if self._repo.get_user(user_id) is not None:
            raise ValueError("User already exists")

        if self._repo.get_user_by_email(email) is not None:
            raise ValueError("User already exists")

        user = User(
            user_id=user_id,
            email=email,
            display_name=display_name,
            is_active=is_active,
        )
        self._repo.save_user(user, credentials=credentials)
        return user

    def set_user_credentials(self, user_id: str, credentials: str) -> None:
        """Set credentials for a registered user."""
        if self._repo.get_user(user_id) is None:
            raise ValueError(f"Cannot set credentials for unknown user: {user_id}")
        self._repo.set_user_credentials(user_id, credentials)

    def sign_in(
        self,
        user_id_or_email: str,
        credentials: str,
        ttl_seconds: Optional[int] = None,
    ) -> Session:
        """Authenticate an active user with verified credentials and issue a session."""
        user = self._repo.get_user(user_id_or_email)
        if user is None:
            user = self._repo.get_user_by_email(user_id_or_email)

        if user is None or not user.is_active:
            raise AuthenticationError("Invalid credentials")

        if not self._verifier.verify_credentials(user.user_id, credentials):
            raise AuthenticationError("Invalid credentials")

        now = self._clock()
        ttl = ttl_seconds if ttl_seconds is not None else self._session_ttl_seconds
        token = secrets.token_urlsafe(32)
        session = Session(
            user_id=user.user_id,
            email=user.email,
            display_name=user.display_name,
            is_active=user.is_active,
            session_token=token,
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
        self._repo.save_session(session)
        return session

    def resolve_session(self, session_token: Optional[str]) -> Session:
        """Resolve an active session by token."""
        if not session_token:
            raise AuthenticationError("Session invalid or expired")

        session = self._repo.get_session(session_token)
        if session is None:
            raise AuthenticationError("Session invalid or expired")

        now = self._clock()
        if session.expires_at is not None and session.expires_at <= now:
            raise AuthenticationError("Session invalid or expired")

        user = self._repo.get_user(session.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Session invalid or expired")

        return session

    def get_session(self, session_token: str) -> Optional[Session]:
        """Lookup stored session without expiration check (for inspection/testing)."""
        return self._repo.get_session(session_token)

    def get_sessions(self) -> Dict[str, Session]:
        """Return all active stored sessions (in-memory convenience)."""
        if hasattr(self._repo, "sessions"):
            return self._repo.sessions
        return {}

    def register_organization(
        self, organization_id: str, display_name: str, is_active: bool = True
    ) -> Organization:
        """Register an organization / tenant."""
        org = Organization(
            organization_id=organization_id,
            display_name=display_name,
            is_active=is_active,
        )
        self._repo.save_organization(org)
        return org

    def add_membership(
        self,
        user_id: str,
        organization_id: str,
        role: str = "member",
        is_active: bool = True,
        capabilities: Tuple[str, ...] = (),
    ) -> TenantMembership:
        """Assign a user to an organization with a specific role and optional capabilities."""
        if self._repo.get_user(user_id) is None:
            raise ValueError(f"Cannot add membership for unknown user: {user_id}")
        if self._repo.get_organization(organization_id) is None:
            raise ValueError(
                f"Cannot add membership for unknown organization: {organization_id}"
            )

        membership = TenantMembership(
            user_id=user_id,
            organization_id=organization_id,
            role=role,
            is_active=is_active,
            capabilities=tuple(sorted({c.strip().lower() for c in capabilities if c and c.strip()})),
        )
        self._repo.save_membership(membership)
        return membership

    def grant_capabilities(
        self, user_id: str, organization_id: str, capabilities: Tuple[str, ...]
    ) -> TenantMembership:
        """Grant explicit capabilities (e.g. 'engineer', 'publisher') on an active membership."""
        mem = self._repo.get_membership(user_id, organization_id)
        if mem is None:
            raise ValueError(f"Membership not found for user '{user_id}' in '{organization_id}'")
        merged = tuple(sorted(set(mem.capabilities) | {c.strip().lower() for c in capabilities if c and c.strip()}))
        updated = TenantMembership(
            user_id=mem.user_id,
            organization_id=mem.organization_id,
            role=mem.role,
            is_active=mem.is_active,
            capabilities=merged,
        )
        self._repo.save_membership(updated)
        return updated

    def get_user(self, user_id: str) -> Optional[User]:
        """Lookup user by ID."""
        return self._repo.get_user(user_id)

    def get_organization(self, organization_id: str) -> Optional[Organization]:
        """Lookup organization by ID."""
        return self._repo.get_organization(organization_id)

    def can_access_organization(self, user_id: str, organization_id: str) -> bool:
        """Verify whether a user belongs to and may access a requested organization."""
        user = self._repo.get_user(user_id)
        if user is None or not user.is_active:
            return False

        org = self._repo.get_organization(organization_id)
        if org is None or not org.is_active:
            return False

        membership = self._repo.get_membership(user_id, organization_id)
        if membership is None or not membership.is_active:
            return False

        return True

    def _active_membership(
        self, user_id: str, organization_id: str
    ) -> Optional[TenantMembership]:
        user = self._repo.get_user(user_id)
        if user is None or not user.is_active:
            return None
        org = self._repo.get_organization(organization_id)
        if org is None or not org.is_active:
            return None
        membership = self._repo.get_membership(user_id, organization_id)
        if membership is None or not membership.is_active:
            return None
        return membership

    def can_register_machine(self, user_id: str, organization_id: str) -> bool:
        """Check whether a user may register a machine in a requested organization per CDT-DOC-006."""
        membership = self._active_membership(user_id, organization_id)
        if membership is None:
            return False
        role_norm = membership.role.lower().replace(" ", "_")
        return role_norm in ("organization_admin", "organization_administrator")

    def can_inspect_machine(self, user_id: str, organization_id: str) -> bool:
        """Check whether user has permission to inspect machine condition and twin state."""
        membership = self._active_membership(user_id, organization_id)
        if membership is None:
            return False
        role_norm = membership.role.lower().replace(" ", "_")
        return role_norm in (
            "organization_admin",
            "organization_administrator",
            "maintenance_engineer",
            "engineer",
        ) or "inspect_machine" in membership.capabilities

    def can_review_investigation(self, user_id: str, organization_id: str) -> bool:
        """Check whether user has engineer authority to confirm/correct/leave unresolved per CDT-DOC-006 §2."""
        membership = self._active_membership(user_id, organization_id)
        if membership is None:
            return False
        role_norm = membership.role.lower().replace(" ", "_")
        if role_norm in ("maintenance_engineer", "engineer"):
            return True
        if role_norm in ("organization_admin", "organization_administrator"):
            return "engineer" in membership.capabilities
        return "engineer" in membership.capabilities

    def can_publish_case(self, user_id: str, organization_id: str) -> bool:
        """Check whether user has publisher authority per CDT-DOC-006 §2."""
        membership = self._active_membership(user_id, organization_id)
        if membership is None:
            return False
        role_norm = membership.role.lower().replace(" ", "_")
        if role_norm in ("authorized_publisher", "publisher"):
            return True
        return "publisher" in membership.capabilities

    def list_accessible_organizations(self, user_id: str) -> Tuple[str, ...]:
        """Return organization IDs for which the user has an active membership."""
        return self._repo.list_accessible_organizations(user_id)

    def has_active_membership(self, user_id: str, organization_id: str) -> bool:
        """True when user holds an active membership in the requested organization."""
        return self._active_membership(user_id, organization_id) is not None

    def can_author_knowledge(self, user_id: str, organization_id: str) -> bool:
        """True when user may upload, edit drafts, or create new manual/SOP revisions."""
        membership = self._active_membership(user_id, organization_id)
        if membership is None:
            return False
        role_norm = membership.role.lower().replace(" ", "_")
        return role_norm in (
            "organization_admin",
            "organization_administrator",
            "maintenance_engineer",
            "engineer",
            "authorized_publisher",
            "publisher",
        ) or any(
            cap in membership.capabilities
            for cap in ("author_knowledge", "engineer", "publisher")
        )

    def can_approve_knowledge(self, user_id: str, organization_id: str) -> bool:
        """True when user may approve or retire manual/SOP revisions for active retrieval."""
        membership = self._active_membership(user_id, organization_id)
        if membership is None:
            return False
        role_norm = membership.role.lower().replace(" ", "_")
        return role_norm in (
            "organization_admin",
            "organization_administrator",
            "authorized_publisher",
            "publisher",
        ) or any(cap in membership.capabilities for cap in ("approve_knowledge", "publisher"))

    def register_source_credential(
        self, credential: str, source_id: str, is_active: bool = True
    ) -> SourceCredential:
        """Register a credential mapped to a source identifier."""
        if self._repo.get_source_credential(credential) is not None:
            raise ValueError("Credential already exists")
        cred = SourceCredential(
            credential=credential, source_id=source_id, is_active=is_active
        )
        self._repo.save_source_credential(cred)
        return cred

    def get_source_credential(self, credential: str) -> Optional[SourceCredential]:
        """Lookup stored credential."""
        return self._repo.get_source_credential(credential)

    def resolve_source_by_credential(self, credential: Optional[str]) -> Optional[str]:
        """Resolve a verified source_id from an ingestion credential."""
        if not credential:
            return None
        cred = self._repo.get_source_credential(credential)
        if cred is None or not cred.is_active:
            return None
        return cred.source_id
