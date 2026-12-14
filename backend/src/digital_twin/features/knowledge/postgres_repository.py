"""PostgreSQL repository implementation for tenant-scoped local knowledge retrieval."""

from __future__ import annotations

import json
from typing import Any, List, Optional, Tuple

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.knowledge.domain import (
    DocumentPassage,
    DocumentRevision,
    IndexRevision,
    LocalCaseRecord,
)


def _str_tuple(raw: Any) -> Tuple[str, ...]:
    items = raw if isinstance(raw, list) else json.loads(raw)
    return tuple(str(x) for x in items)


class PostgresKnowledgeRepository:
    """PostgreSQL-backed repository for documents, passages, local cases, and index manifests."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def save_revision(self, rev: DocumentRevision) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO document_revisions (
                    revision_id, document_id, tenant_id, title, source_type, revision,
                    equipment_tags_json, applicable_factory_ids_json, applicable_machine_ids_json,
                    source_filename, supersedes_revision_id,
                    status, approved_by, approved_at, retired_at, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (revision_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    source_type = EXCLUDED.source_type,
                    equipment_tags_json = EXCLUDED.equipment_tags_json,
                    applicable_factory_ids_json = EXCLUDED.applicable_factory_ids_json,
                    applicable_machine_ids_json = EXCLUDED.applicable_machine_ids_json,
                    source_filename = EXCLUDED.source_filename,
                    supersedes_revision_id = EXCLUDED.supersedes_revision_id,
                    status = EXCLUDED.status,
                    approved_by = EXCLUDED.approved_by,
                    approved_at = EXCLUDED.approved_at,
                    retired_at = EXCLUDED.retired_at
                """,
                (
                    rev.revision_id,
                    rev.document_id,
                    rev.tenant_id,
                    rev.title,
                    rev.source_type,
                    rev.revision,
                    json.dumps(list(rev.equipment_tags)),
                    json.dumps(list(rev.applicable_factory_ids)),
                    json.dumps(list(rev.applicable_machine_ids)),
                    rev.source_filename,
                    rev.supersedes_revision_id,
                    rev.status,
                    rev.approved_by,
                    rev.approved_at,
                    rev.retired_at,
                    rev.created_at,
                ),
            )

    def get_revision(self, revision_id: str) -> Optional[DocumentRevision]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT revision_id, document_id, tenant_id, title, source_type, revision,
                       equipment_tags_json, applicable_factory_ids_json, applicable_machine_ids_json,
                       source_filename, supersedes_revision_id,
                       status, approved_by, approved_at, retired_at, created_at
                FROM document_revisions WHERE revision_id = %s
                """,
                (revision_id,),
            ).fetchone()
        if row is None:
            return None
        return DocumentRevision(
            revision_id=row[0],
            document_id=row[1],
            tenant_id=row[2],
            title=row[3],
            source_type=row[4],
            revision=row[5],
            equipment_tags=_str_tuple(row[6]),
            applicable_factory_ids=_str_tuple(row[7]),
            applicable_machine_ids=_str_tuple(row[8]),
            source_filename=row[9] or "",
            supersedes_revision_id=row[10],
            status=row[11],
            approved_by=row[12],
            approved_at=row[13],
            retired_at=row[14],
            created_at=row[15],
        )

    def list_revisions(self, tenant_id: Optional[str] = None) -> List[DocumentRevision]:
        with self._db.transaction() as conn:
            if tenant_id is not None:
                rows = conn.execute(
                    """
                    SELECT revision_id, document_id, tenant_id, title, source_type, revision,
                           equipment_tags_json, applicable_factory_ids_json, applicable_machine_ids_json,
                           source_filename, supersedes_revision_id,
                           status, approved_by, approved_at, retired_at, created_at
                    FROM document_revisions WHERE tenant_id = %s ORDER BY revision_id ASC
                    """,
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT revision_id, document_id, tenant_id, title, source_type, revision,
                           equipment_tags_json, applicable_factory_ids_json, applicable_machine_ids_json,
                           source_filename, supersedes_revision_id,
                           status, approved_by, approved_at, retired_at, created_at
                    FROM document_revisions ORDER BY revision_id ASC
                    """
                ).fetchall()
        return [
            DocumentRevision(
                revision_id=r[0],
                document_id=r[1],
                tenant_id=r[2],
                title=r[3],
                source_type=r[4],
                revision=r[5],
                equipment_tags=_str_tuple(r[6]),
                applicable_factory_ids=_str_tuple(r[7]),
                applicable_machine_ids=_str_tuple(r[8]),
                source_filename=r[9] or "",
                supersedes_revision_id=r[10],
                status=r[11],
                approved_by=r[12],
                approved_at=r[13],
                retired_at=r[14],
                created_at=r[15],
            )
            for r in rows
        ]

    def delete_passages_for_revision(self, revision_id: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM document_passages WHERE revision_id = %s", (revision_id,))

    def save_passage(self, passage: DocumentPassage) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO document_passages (
                    passage_id, document_id, revision_id, tenant_id, heading, section_locator,
                    text, component_tags_json, channel_tags_json, content_hash, token_count
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
                ON CONFLICT (passage_id) DO NOTHING
                """,
                (
                    passage.passage_id,
                    passage.document_id,
                    passage.revision_id,
                    passage.tenant_id,
                    passage.heading,
                    passage.section_locator,
                    passage.text,
                    json.dumps(list(passage.component_tags)),
                    json.dumps(list(passage.channel_tags)),
                    passage.content_hash,
                    passage.token_count,
                ),
            )

    def get_passage(self, passage_id: str) -> Optional[DocumentPassage]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT passage_id, document_id, revision_id, tenant_id, heading, section_locator,
                       text, component_tags_json, channel_tags_json, content_hash, token_count
                FROM document_passages WHERE passage_id = %s
                """,
                (passage_id,),
            ).fetchone()
        if row is None:
            return None
        return DocumentPassage(
            passage_id=row[0],
            document_id=row[1],
            revision_id=row[2],
            tenant_id=row[3],
            heading=row[4],
            section_locator=row[5],
            text=row[6],
            component_tags=_str_tuple(row[7]),
            channel_tags=_str_tuple(row[8]),
            content_hash=row[9],
            token_count=int(row[10]),
        )

    def list_passages(
        self, tenant_id: Optional[str] = None, revision_id: Optional[str] = None
    ) -> List[DocumentPassage]:
        clauses: List[str] = []
        params: List[Any] = []
        if tenant_id is not None:
            clauses.append("tenant_id = %s")
            params.append(tenant_id)
        if revision_id is not None:
            clauses.append("revision_id = %s")
            params.append(revision_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._db.transaction() as conn:
            rows = conn.execute(
                f"""
                SELECT passage_id, document_id, revision_id, tenant_id, heading, section_locator,
                       text, component_tags_json, channel_tags_json, content_hash, token_count
                FROM document_passages {where_sql}
                ORDER BY document_id ASC, passage_id ASC
                """,
                tuple(params),
            ).fetchall()
        return [
            DocumentPassage(
                passage_id=r[0],
                document_id=r[1],
                revision_id=r[2],
                tenant_id=r[3],
                heading=r[4],
                section_locator=r[5],
                text=r[6],
                component_tags=_str_tuple(r[7]),
                channel_tags=_str_tuple(r[8]),
                content_hash=r[9],
                token_count=int(r[10]),
            )
            for r in rows
        ]

    def save_local_case(self, case: LocalCaseRecord) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO local_cases (
                    case_id, version, tenant_id, machine_id, source_incident_id,
                    source_provenance, operating_regime, machine_category,
                    component_inventory_json, sensor_capabilities_json, observed_features_json,
                    fault_signature, confirmed_cause, intervention, observed_outcome,
                    evidence_refs_json, applicability_limits, status, validated_by,
                    validated_at, retired_at, replay_family_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (case_id, version) DO UPDATE SET
                    confirmed_cause = EXCLUDED.confirmed_cause,
                    intervention = EXCLUDED.intervention,
                    observed_outcome = EXCLUDED.observed_outcome,
                    status = EXCLUDED.status,
                    validated_by = EXCLUDED.validated_by,
                    validated_at = EXCLUDED.validated_at,
                    retired_at = EXCLUDED.retired_at
                """,
                (
                    case.case_id,
                    case.version,
                    case.tenant_id,
                    case.machine_id,
                    case.source_incident_id,
                    case.source_provenance,
                    case.operating_regime,
                    case.machine_category,
                    json.dumps(list(case.component_inventory)),
                    json.dumps(list(case.sensor_capabilities)),
                    json.dumps(list(case.observed_features)),
                    case.fault_signature,
                    case.confirmed_cause,
                    case.intervention,
                    case.observed_outcome,
                    json.dumps(list(case.evidence_refs)),
                    case.applicability_limits,
                    case.status,
                    case.validated_by,
                    case.validated_at,
                    case.retired_at,
                    case.replay_family_id,
                ),
            )

    def get_local_case(self, case_id: str, version: str) -> Optional[LocalCaseRecord]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT case_id, version, tenant_id, machine_id, source_incident_id,
                       source_provenance, operating_regime, machine_category,
                       component_inventory_json, sensor_capabilities_json, observed_features_json,
                       fault_signature, confirmed_cause, intervention, observed_outcome,
                       evidence_refs_json, applicability_limits, status, validated_by,
                       validated_at, retired_at, replay_family_id
                FROM local_cases WHERE case_id = %s AND version = %s
                """,
                (case_id, version),
            ).fetchone()
        if row is None:
            return None
        return LocalCaseRecord(
            case_id=row[0],
            version=row[1],
            tenant_id=row[2],
            machine_id=row[3],
            source_incident_id=row[4],
            source_provenance=row[5],
            operating_regime=row[6],
            machine_category=row[7],
            component_inventory=_str_tuple(row[8]),
            sensor_capabilities=_str_tuple(row[9]),
            observed_features=_str_tuple(row[10]),
            fault_signature=row[11],
            confirmed_cause=row[12],
            intervention=row[13],
            observed_outcome=row[14],
            evidence_refs=_str_tuple(row[15]),
            applicability_limits=row[16],
            status=row[17],
            validated_by=row[18],
            validated_at=row[19],
            retired_at=row[20],
            replay_family_id=row[21],
        )

    def list_local_cases(self, tenant_id: Optional[str] = None) -> List[LocalCaseRecord]:
        with self._db.transaction() as conn:
            if tenant_id is not None:
                rows = conn.execute(
                    """
                    SELECT case_id, version, tenant_id, machine_id, source_incident_id,
                           source_provenance, operating_regime, machine_category,
                           component_inventory_json, sensor_capabilities_json, observed_features_json,
                           fault_signature, confirmed_cause, intervention, observed_outcome,
                           evidence_refs_json, applicability_limits, status, validated_by,
                           validated_at, retired_at, replay_family_id
                    FROM local_cases WHERE tenant_id = %s ORDER BY case_id ASC, version ASC
                    """,
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT case_id, version, tenant_id, machine_id, source_incident_id,
                           source_provenance, operating_regime, machine_category,
                           component_inventory_json, sensor_capabilities_json, observed_features_json,
                           fault_signature, confirmed_cause, intervention, observed_outcome,
                           evidence_refs_json, applicability_limits, status, validated_by,
                           validated_at, retired_at, replay_family_id
                    FROM local_cases ORDER BY case_id ASC, version ASC
                    """
                ).fetchall()
        return [
            LocalCaseRecord(
                case_id=r[0],
                version=r[1],
                tenant_id=r[2],
                machine_id=r[3],
                source_incident_id=r[4],
                source_provenance=r[5],
                operating_regime=r[6],
                machine_category=r[7],
                component_inventory=_str_tuple(r[8]),
                sensor_capabilities=_str_tuple(r[9]),
                observed_features=_str_tuple(r[10]),
                fault_signature=r[11],
                confirmed_cause=r[12],
                intervention=r[13],
                observed_outcome=r[14],
                evidence_refs=_str_tuple(r[15]),
                applicability_limits=r[16],
                status=r[17],
                validated_by=r[18],
                validated_at=r[19],
                retired_at=r[20],
                replay_family_id=r[21],
            )
            for r in rows
        ]

    def save_index_revision(self, idx: IndexRevision) -> None:
        case_keys_json = json.dumps([[c[0], c[1]] for c in idx.case_keys])
        with self._db.transaction() as conn:
            if idx.is_active:
                conn.execute(
                    "UPDATE knowledge_index_revisions SET is_active = FALSE WHERE tenant_id = %s AND is_active = TRUE",
                    (idx.tenant_id,),
                )
            conn.execute(
                """
                INSERT INTO knowledge_index_revisions (
                    index_revision_id, tenant_id, revision_ids_json, case_keys_json,
                    ranking_config, is_active, created_at
                )
                VALUES (%s, %s, %s::jsonb, %s::jsonb, %s, %s, %s)
                ON CONFLICT (index_revision_id) DO UPDATE SET
                    is_active = EXCLUDED.is_active
                """,
                (
                    idx.index_revision_id,
                    idx.tenant_id,
                    json.dumps(list(idx.revision_ids)),
                    case_keys_json,
                    idx.ranking_config,
                    idx.is_active,
                    idx.created_at,
                ),
            )

    def get_active_index_revision(self, tenant_id: str) -> Optional[IndexRevision]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT index_revision_id, tenant_id, revision_ids_json, case_keys_json,
                       ranking_config, is_active, created_at
                FROM knowledge_index_revisions
                WHERE tenant_id = %s AND is_active = TRUE
                ORDER BY created_at DESC, index_revision_id DESC
                LIMIT 1
                """,
                (tenant_id,),
            ).fetchone()
        if row is None:
            return None
        ck_raw = row[3] if isinstance(row[3], list) else json.loads(row[3])
        return IndexRevision(
            index_revision_id=row[0],
            tenant_id=row[1],
            revision_ids=_str_tuple(row[2]),
            case_keys=tuple((str(c[0]), str(c[1])) for c in ck_raw),
            ranking_config=row[4],
            is_active=bool(row[5]),
            created_at=row[6],
        )
