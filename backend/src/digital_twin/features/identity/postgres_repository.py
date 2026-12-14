"""PostgreSQL repository implementation for identity, credentials, memberships, and sessions.

Uses salted PBKDF2-HMAC-SHA256 for user credentials and SHA-256 hashes for
sessions and source credentials so raw secrets are never persisted in SQL tables.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Optional, Tuple

import psycopg

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.identity.service import (
    Organization,
    Session,
    SourceCredential,
    TenantMembership,
    User,
)


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    salt = salt_hex or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        100_000,
    ).hex()
    return digest, salt


class PostgresIdentityRepository:
    """PostgreSQL-backed identity, session, and source credential repository."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def get_user(self, user_id: str) -> Optional[User]:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT user_id, email, display_name, is_active FROM users WHERE user_id = %s",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return User(user_id=row[0], email=row[1], display_name=row[2], is_active=bool(row[3]))

    def get_user_by_email(self, email: str) -> Optional[User]:
        norm = email.strip().lower()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT user_id, email, display_name, is_active FROM users WHERE LOWER(email) = %s",
                (norm,),
            ).fetchone()
        if row is None:
            return None
        return User(user_id=row[0], email=row[1], display_name=row[2], is_active=bool(row[3]))

    def save_user(self, user: User, credentials: Optional[str] = None) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, email, display_name, is_active)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    email = EXCLUDED.email,
                    display_name = EXCLUDED.display_name,
                    is_active = EXCLUDED.is_active
                """,
                (user.user_id, user.email, user.display_name, user.is_active),
            )
            if credentials is not None:
                self._upsert_credentials(conn, user.user_id, credentials)

    def _upsert_credentials(
        self, conn: psycopg.Connection, user_id: str, credentials: str
    ) -> None:
        digest, salt = _hash_password(credentials)
        conn.execute(
            """
            INSERT INTO user_credentials (user_id, credential_hash, salt)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                credential_hash = EXCLUDED.credential_hash,
                salt = EXCLUDED.salt,
                updated_at = NOW()
            """,
            (user_id, digest, salt),
        )

    def set_user_credentials(self, user_id: str, credentials: str) -> None:
        with self._db.transaction() as conn:
            self._upsert_credentials(conn, user_id, credentials)

    def verify_user_credentials(self, user_id: str, credentials: str) -> bool:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT credential_hash, salt FROM user_credentials WHERE user_id = %s",
                (user_id,),
            ).fetchone()
        if row is None:
            return False
        expected_hash, salt = row[0], row[1]
        candidate_hash, _ = _hash_password(credentials, salt_hex=salt)
        return hmac.compare_digest(expected_hash, candidate_hash)

    def save_organization(self, org: Organization) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO organizations (organization_id, display_name, is_active)
                VALUES (%s, %s, %s)
                ON CONFLICT (organization_id) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    is_active = EXCLUDED.is_active
                """,
                (org.organization_id, org.display_name, org.is_active),
            )

    def get_organization(self, organization_id: str) -> Optional[Organization]:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT organization_id, display_name, is_active FROM organizations WHERE organization_id = %s",
                (organization_id,),
            ).fetchone()
        if row is None:
            return None
        return Organization(
            organization_id=row[0], display_name=row[1], is_active=bool(row[2])
        )

    def save_membership(self, membership: TenantMembership) -> None:
        caps_json = json.dumps(list(membership.capabilities))
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO tenant_memberships (
                    user_id, organization_id, role, is_active, capabilities_json
                )
                VALUES (%s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (user_id, organization_id) DO UPDATE SET
                    role = EXCLUDED.role,
                    is_active = EXCLUDED.is_active,
                    capabilities_json = EXCLUDED.capabilities_json
                """,
                (
                    membership.user_id,
                    membership.organization_id,
                    membership.role,
                    membership.is_active,
                    caps_json,
                ),
            )

    def get_membership(
        self, user_id: str, organization_id: str
    ) -> Optional[TenantMembership]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT user_id, organization_id, role, is_active, capabilities_json
                FROM tenant_memberships
                WHERE user_id = %s AND organization_id = %s
                """,
                (user_id, organization_id),
            ).fetchone()
        if row is None:
            return None
        caps = row[4] if isinstance(row[4], list) else json.loads(row[4])
        return TenantMembership(
            user_id=row[0],
            organization_id=row[1],
            role=row[2],
            is_active=bool(row[3]),
            capabilities=tuple(str(c) for c in caps),
        )

    def list_accessible_organizations(self, user_id: str) -> Tuple[str, ...]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT m.organization_id
                FROM tenant_memberships m
                JOIN users u ON u.user_id = m.user_id
                JOIN organizations o ON o.organization_id = m.organization_id
                WHERE m.user_id = %s
                  AND m.is_active = TRUE
                  AND u.is_active = TRUE
                  AND o.is_active = TRUE
                ORDER BY m.organization_id ASC
                """,
                (user_id,),
            ).fetchall()
        return tuple(r[0] for r in rows)

    def save_session(self, session: Session) -> None:
        token_hash = _hash_token(session.session_token)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO user_sessions (
                    session_token_hash, user_id, email, display_name, is_active, created_at, expires_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_token_hash) DO UPDATE SET
                    is_active = EXCLUDED.is_active,
                    expires_at = EXCLUDED.expires_at
                """,
                (
                    token_hash,
                    session.user_id,
                    session.email,
                    session.display_name,
                    session.is_active,
                    session.created_at,
                    session.expires_at,
                ),
            )

    def get_session(self, session_token: str) -> Optional[Session]:
        token_hash = _hash_token(session_token)
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT user_id, email, display_name, is_active, created_at, expires_at
                FROM user_sessions
                WHERE session_token_hash = %s
                """,
                (token_hash,),
            ).fetchone()
        if row is None:
            return None
        return Session(
            user_id=row[0],
            email=row[1],
            display_name=row[2],
            is_active=bool(row[3]),
            session_token=session_token,
            created_at=row[4],
            expires_at=row[5],
        )

    def save_source_credential(self, cred: SourceCredential) -> None:
        cred_hash = _hash_token(cred.credential)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO source_credentials (credential_hash, source_id, is_active)
                VALUES (%s, %s, %s)
                ON CONFLICT (credential_hash) DO UPDATE SET
                    source_id = EXCLUDED.source_id,
                    is_active = EXCLUDED.is_active
                """,
                (cred_hash, cred.source_id, cred.is_active),
            )

    def get_source_credential(self, credential: str) -> Optional[SourceCredential]:
        cred_hash = _hash_token(credential)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT source_id, is_active FROM source_credentials WHERE credential_hash = %s",
                (cred_hash,),
            ).fetchone()
        if row is None:
            return None
        return SourceCredential(
            credential=credential, source_id=row[0], is_active=bool(row[1])
        )
