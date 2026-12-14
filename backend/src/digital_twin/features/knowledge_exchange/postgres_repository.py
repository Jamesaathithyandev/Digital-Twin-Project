"""PostgreSQL repository implementation for Controlled Knowledge Exchange."""

from __future__ import annotations

import json
from typing import List, Optional, Tuple

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.knowledge_exchange.domain import (
    MinimizedSharedPayload,
    SharedCasePreview,
    SharedCaseRecord,
)


def _payload_from_json(raw: object) -> MinimizedSharedPayload:
    data = json.loads(raw) if isinstance(raw, str) else dict(raw)  # type: ignore[arg-type]
    return MinimizedSharedPayload(
        machine_category=data["machine_category"],
        component_inventory=tuple(data.get("component_inventory", ())),
        sensor_capabilities=tuple(data.get("sensor_capabilities", ())),
        critical_features=tuple(data.get("critical_features", ())),
        operating_regime=data["operating_regime"],
        source_provenance=data["source_provenance"],
        fault_signature=data["fault_signature"],
        confirmed_cause=data["confirmed_cause"],
        action=data.get("action", ""),
        outcome_summary=data.get("outcome_summary", ""),
        applicability_limits=data.get("applicability_limits", ""),
        replay_family_id=data.get("replay_family_id"),
    )


def _row_to_shared_case(row: Tuple) -> SharedCaseRecord:
    comp_inv = json.loads(row[7]) if isinstance(row[7], str) else row[7]
    sens_caps = json.loads(row[8]) if isinstance(row[8], str) else row[8]
    crit_feats = json.loads(row[9]) if isinstance(row[9], str) else row[9]
    allowed_tenants = json.loads(row[19]) if isinstance(row[19], str) else row[19]
    return SharedCaseRecord(
        case_id=row[0],
        version=row[1],
        source_case_id=row[2],
        source_case_version=row[3],
        owner_tenant_id=row[4],
        source_alias=row[5],
        machine_category=row[6],
        component_inventory=tuple(comp_inv or ()),
        sensor_capabilities=tuple(sens_caps or ()),
        critical_features=tuple(crit_feats or ()),
        operating_regime=row[10],
        source_provenance=row[11],
        fault_signature=row[12],
        confirmed_cause=row[13],
        action=row[14],
        outcome_summary=row[15],
        applicability_limits=row[16],
        status=row[17],
        audience_scope=row[18],
        allowed_tenant_ids=tuple(allowed_tenants or ()),
        preview_id=row[20],
        preview_digest=row[21],
        published_by=row[22],
        published_at=row[23],
        supersedes_version=row[24],
        withdrawn_by=row[25],
        withdrawn_at=row[26],
        withdrawal_reason=row[27],
        replay_family_id=row[28],
    )


_SHARED_CASE_COLS = (
    "case_id, version, source_case_id, source_case_version, owner_tenant_id, source_alias, "
    "machine_category, component_inventory_json, sensor_capabilities_json, critical_features_json, "
    "operating_regime, source_provenance, fault_signature, confirmed_cause, action, outcome_summary, "
    "applicability_limits, status, audience_scope, allowed_tenant_ids_json, preview_id, "
    "preview_digest, published_by, published_at, supersedes_version, withdrawn_by, withdrawn_at, "
    "withdrawal_reason, replay_family_id"
)


class PostgresExchangeRepository:
    """PostgreSQL storage adapter for exchange previews, immutable shared cases, and withdrawals."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def save_preview(self, preview: SharedCasePreview) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO shared_case_previews (
                    preview_id, source_case_id, source_case_version, owner_tenant_id,
                    preview_digest, sanitized_payload_json, excluded_fields_json,
                    audience_scope, allowed_tenant_ids_json, created_by, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s, %s)
                ON CONFLICT (preview_id) DO NOTHING
                """,
                (
                    preview.preview_id,
                    preview.source_case_id,
                    preview.source_case_version,
                    preview.owner_tenant_id,
                    preview.preview_digest,
                    json.dumps(preview.payload.to_canonical_dict()),
                    json.dumps(list(preview.excluded_fields)),
                    preview.audience_scope,
                    json.dumps(list(preview.allowed_tenant_ids)),
                    preview.created_by,
                    preview.created_at,
                ),
            )

    def get_preview(self, preview_id: str) -> Optional[SharedCasePreview]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT preview_id, source_case_id, source_case_version, owner_tenant_id,
                       preview_digest, sanitized_payload_json, excluded_fields_json,
                       audience_scope, allowed_tenant_ids_json, created_by, created_at
                FROM shared_case_previews
                WHERE preview_id = %s
                """,
                (preview_id,),
            ).fetchone()
        if row is None:
            return None
        excl = json.loads(row[6]) if isinstance(row[6], str) else row[6]
        allowed = json.loads(row[8]) if isinstance(row[8], str) else row[8]
        return SharedCasePreview(
            preview_id=row[0],
            source_case_id=row[1],
            source_case_version=row[2],
            owner_tenant_id=row[3],
            preview_digest=row[4],
            payload=_payload_from_json(row[5]),
            excluded_fields=tuple(excl or ()),
            audience_scope=row[7],
            allowed_tenant_ids=tuple(allowed or ()),
            created_by=row[9],
            created_at=row[10],
        )

    def get_by_preview_digest(
        self, owner_tenant_id: str, source_case_id: str, source_case_version: str, digest: str
    ) -> Optional[SharedCaseRecord]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"""
                SELECT {_SHARED_CASE_COLS}
                FROM shared_cases
                WHERE owner_tenant_id = %s
                  AND source_case_id = %s
                  AND source_case_version = %s
                  AND preview_digest = %s
                """,
                (owner_tenant_id, source_case_id, source_case_version, digest),
            ).fetchone()
        return _row_to_shared_case(row) if row is not None else None

    def publish_case_version(
        self, record: SharedCaseRecord, supersedes_version: Optional[str] = None
    ) -> SharedCaseRecord:
        with self._db.transaction() as conn:
            existing = conn.execute(
                f"""
                SELECT {_SHARED_CASE_COLS}
                FROM shared_cases
                WHERE owner_tenant_id = %s
                  AND source_case_id = %s
                  AND source_case_version = %s
                  AND preview_digest = %s
                FOR UPDATE
                """,
                (
                    record.owner_tenant_id,
                    record.source_case_id,
                    record.source_case_version,
                    record.preview_digest,
                ),
            ).fetchone()
            if existing is not None:
                return _row_to_shared_case(existing)

            if supersedes_version:
                conn.execute(
                    """
                    UPDATE shared_cases
                    SET status = 'superseded'
                    WHERE case_id = %s AND version = %s AND status = 'published'
                    """,
                    (record.case_id, supersedes_version),
                )

            conn.execute(
                """
                INSERT INTO shared_cases (
                    case_id, version, source_case_id, source_case_version, owner_tenant_id,
                    source_alias, machine_category, component_inventory_json,
                    sensor_capabilities_json, critical_features_json, operating_regime,
                    source_provenance, fault_signature, confirmed_cause, action, outcome_summary,
                    applicability_limits, status, audience_scope, allowed_tenant_ids_json,
                    preview_id, preview_digest, published_by, published_at,
                    supersedes_version, replay_family_id
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    record.case_id,
                    record.version,
                    record.source_case_id,
                    record.source_case_version,
                    record.owner_tenant_id,
                    record.source_alias,
                    record.machine_category,
                    json.dumps(list(record.component_inventory)),
                    json.dumps(list(record.sensor_capabilities)),
                    json.dumps(list(record.critical_features)),
                    record.operating_regime,
                    record.source_provenance,
                    record.fault_signature,
                    record.confirmed_cause,
                    record.action,
                    record.outcome_summary,
                    record.applicability_limits,
                    record.status,
                    record.audience_scope,
                    json.dumps(list(record.allowed_tenant_ids)),
                    record.preview_id,
                    record.preview_digest,
                    record.published_by,
                    record.published_at,
                    record.supersedes_version,
                    record.replay_family_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO exchange_state (state_key, index_version, updated_at)
                VALUES ('global', 2, %s)
                ON CONFLICT (state_key) DO UPDATE SET
                    index_version = exchange_state.index_version + 1,
                    updated_at = EXCLUDED.updated_at
                """,
                (record.published_at,),
            )
            return record

    def withdraw_case(
        self, case_id: str, version: str, actor_id: str, reason: str, withdrawn_at: str
    ) -> Optional[SharedCaseRecord]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_SHARED_CASE_COLS} FROM shared_cases WHERE case_id = %s AND version = %s FOR UPDATE",
                (case_id, version),
            ).fetchone()
            if row is None:
                return None
            rec = _row_to_shared_case(row)
            if rec.status == "withdrawn":
                return rec
            conn.execute(
                """
                UPDATE shared_cases
                SET status = 'withdrawn',
                    withdrawn_by = %s,
                    withdrawn_at = %s,
                    withdrawal_reason = %s
                WHERE case_id = %s AND version = %s
                """,
                (actor_id, withdrawn_at, reason, case_id, version),
            )
            conn.execute(
                """
                INSERT INTO exchange_state (state_key, index_version, updated_at)
                VALUES ('global', 2, %s)
                ON CONFLICT (state_key) DO UPDATE SET
                    index_version = exchange_state.index_version + 1,
                    updated_at = EXCLUDED.updated_at
                """,
                (withdrawn_at,),
            )
            updated = conn.execute(
                f"SELECT {_SHARED_CASE_COLS} FROM shared_cases WHERE case_id = %s AND version = %s",
                (case_id, version),
            ).fetchone()
            return _row_to_shared_case(updated) if updated is not None else None

    def get_case_version(self, case_id: str, version: str) -> Optional[SharedCaseRecord]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_SHARED_CASE_COLS} FROM shared_cases WHERE case_id = %s AND version = %s",
                (case_id, version),
            ).fetchone()
        return _row_to_shared_case(row) if row is not None else None

    def list_cases(
        self,
        *,
        status: Optional[str] = None,
        owner_tenant_id: Optional[str] = None,
        source_case_id: Optional[str] = None,
    ) -> List[SharedCaseRecord]:
        clauses: List[str] = []
        params: List[object] = []
        if status is not None:
            clauses.append("status = %s")
            params.append(status)
        if owner_tenant_id is not None:
            clauses.append("owner_tenant_id = %s")
            params.append(owner_tenant_id)
        if source_case_id is not None:
            clauses.append("source_case_id = %s")
            params.append(source_case_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db.transaction() as conn:
            rows = conn.execute(
                f"SELECT {_SHARED_CASE_COLS} FROM shared_cases {where_sql} ORDER BY published_at ASC, case_id ASC, version ASC",
                tuple(params),
            ).fetchall()
        return [_row_to_shared_case(r) for r in rows]
