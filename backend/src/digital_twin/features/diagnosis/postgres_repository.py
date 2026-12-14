"""PostgreSQL repository implementation for structured System C diagnosis findings."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

import psycopg

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.diagnosis.domain import (
    EvidenceLedgerEntry,
    Hypothesis,
    Recommendation,
    StructuredDiagnosis,
)


def _ledger_to_json(entries: Tuple[EvidenceLedgerEntry, ...]) -> str:
    return json.dumps(
        [
            {
                "evidence_id": e.evidence_id,
                "source_type": e.source_type,
                "source_ref": e.source_ref,
                "title": e.title,
                "provenance": e.provenance,
                "version": e.version,
                "locator": e.locator,
                "excerpt": e.excerpt,
            }
            for e in entries
        ]
    )


def _json_to_ledger(raw: Any) -> Tuple[EvidenceLedgerEntry, ...]:
    items = raw if isinstance(raw, list) else json.loads(raw)
    return tuple(
        EvidenceLedgerEntry(
            evidence_id=d["evidence_id"],
            source_type=d["source_type"],
            source_ref=d["source_ref"],
            title=d["title"],
            provenance=d["provenance"],
            version=d.get("version"),
            locator=d.get("locator"),
            excerpt=d.get("excerpt", ""),
        )
        for d in items
    )


def _hyps_to_json(hyps: Tuple[Hypothesis, ...]) -> str:
    return json.dumps(
        [
            {
                "hypothesis_id": h.hypothesis_id,
                "rank": h.rank,
                "suspected_cause": h.suspected_cause,
                "rationale": h.rationale,
                "supporting_evidence_ids": list(h.supporting_evidence_ids),
                "conflicting_evidence_ids": list(h.conflicting_evidence_ids),
                "missing_measurements": list(h.missing_measurements),
                "uncertainty": h.uncertainty,
                "uncertainty_reason": h.uncertainty_reason,
                "citation_validation_status": h.citation_validation_status,
            }
            for h in hyps
        ]
    )


def _json_to_hyps(raw: Any) -> Tuple[Hypothesis, ...]:
    items = raw if isinstance(raw, list) else json.loads(raw)
    return tuple(
        Hypothesis(
            hypothesis_id=d["hypothesis_id"],
            rank=int(d["rank"]),
            suspected_cause=d["suspected_cause"],
            rationale=d["rationale"],
            supporting_evidence_ids=tuple(d.get("supporting_evidence_ids", ())),
            conflicting_evidence_ids=tuple(d.get("conflicting_evidence_ids", ())),
            missing_measurements=tuple(d.get("missing_measurements", ())),
            uncertainty=d["uncertainty"],
            uncertainty_reason=d.get("uncertainty_reason", ""),
            citation_validation_status=d.get("citation_validation_status", "valid"),
        )
        for d in items
    )


def _recs_to_json(recs: Tuple[Recommendation, ...]) -> str:
    return json.dumps(
        [
            {
                "recommendation_id": r.recommendation_id,
                "action": r.action,
                "purpose": r.purpose,
                "priority": r.priority,
                "prerequisites": list(r.prerequisites),
                "supporting_evidence_ids": list(r.supporting_evidence_ids),
                "approval_status": r.approval_status,
                "citation_validation_status": r.citation_validation_status,
            }
            for r in recs
        ]
    )


def _json_to_recs(raw: Any) -> Tuple[Recommendation, ...]:
    items = raw if isinstance(raw, list) else json.loads(raw)
    return tuple(
        Recommendation(
            recommendation_id=d["recommendation_id"],
            action=d["action"],
            purpose=d["purpose"],
            priority=d.get("priority", "advisory_inspection"),
            prerequisites=tuple(d.get("prerequisites", ())),
            supporting_evidence_ids=tuple(d.get("supporting_evidence_ids", ())),
            approval_status=d.get("approval_status", "advisory"),
            citation_validation_status=d.get("citation_validation_status", "valid"),
        )
        for d in items
    )


_COLS = (
    "diagnosis_id, job_id, result_id, tenant_id, machine_id, attempt_id, variant, "
    "status, leading_cause, uncertainty, uncertainty_reason, hypotheses_json, "
    "recommendations_json, evidence_ledger_json, limitations_json, citation_audit_json, "
    "model_version, prompt_version, model_is_substitute, created_at, external_assessment_json, "
    "agent_trace_json, stop_reason"
)


def _row_to_finding(row: Tuple[Any, ...]) -> StructuredDiagnosis:
    lims = row[14] if isinstance(row[14], list) else json.loads(row[14])
    audit = row[15] if isinstance(row[15], dict) else json.loads(row[15])
    ext_raw = row[20]
    ext_val = (
        ext_raw
        if isinstance(ext_raw, dict)
        else (json.loads(ext_raw) if isinstance(ext_raw, str) else None)
    )
    trace_raw = row[21] if len(row) > 21 else []
    trace_list = trace_raw if isinstance(trace_raw, list) else json.loads(trace_raw or "[]")
    stop_reason = str(row[22]) if len(row) > 22 and row[22] is not None else ""
    return StructuredDiagnosis(
        diagnosis_id=row[0],
        job_id=row[1],
        result_id=row[2],
        tenant_id=row[3],
        machine_id=row[4],
        attempt_id=row[5],
        variant=row[6],
        status=row[7],
        leading_cause=row[8],
        uncertainty=row[9],
        uncertainty_reason=row[10],
        hypotheses=_json_to_hyps(row[11]),
        recommendations=_json_to_recs(row[12]),
        evidence_ledger=_json_to_ledger(row[13]),
        limitations=tuple(str(x) for x in lims),
        citation_audit=dict(audit),
        model_version=row[16],
        prompt_version=row[17],
        model_is_substitute=bool(row[18]),
        created_at=row[19],
        external_assessment=ext_val,
        agent_trace=tuple(dict(item) for item in trace_list),
        stop_reason=stop_reason,
    )


class PostgresDiagnosisRepository:
    """PostgreSQL-backed repository for structured diagnosis findings."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def save(self, finding: StructuredDiagnosis) -> None:
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO diagnosis_findings (
                            diagnosis_id, job_id, result_id, tenant_id, machine_id, attempt_id,
                            variant, status, leading_cause, uncertainty, uncertainty_reason,
                            hypotheses_json, recommendations_json, evidence_ledger_json,
                            limitations_json, citation_audit_json, model_version, prompt_version,
                            model_is_substitute, created_at, external_assessment_json,
                            agent_trace_json, stop_reason
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                        """,
                        (
                            finding.diagnosis_id,
                            finding.job_id,
                            finding.result_id,
                            finding.tenant_id,
                            finding.machine_id,
                            finding.attempt_id,
                            finding.variant,
                            finding.status,
                            finding.leading_cause,
                            finding.uncertainty,
                            finding.uncertainty_reason,
                            _hyps_to_json(finding.hypotheses),
                            _recs_to_json(finding.recommendations),
                            _ledger_to_json(finding.evidence_ledger),
                            json.dumps(list(finding.limitations)),
                            json.dumps(finding.citation_audit),
                            finding.model_version,
                            finding.prompt_version,
                            finding.model_is_substitute,
                            finding.created_at,
                            json.dumps(finding.external_assessment) if finding.external_assessment is not None else None,
                            json.dumps(list(finding.agent_trace)),
                            finding.stop_reason,
                        ),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError(f"Diagnosis already recorded for job '{finding.job_id}'") from exc

    def get_by_job(self, job_id: str) -> Optional[StructuredDiagnosis]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_COLS} FROM diagnosis_findings WHERE job_id = %s",
                (job_id,),
            ).fetchone()
        return _row_to_finding(row) if row is not None else None

    def get_by_id(self, diagnosis_id: str) -> Optional[StructuredDiagnosis]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_COLS} FROM diagnosis_findings WHERE diagnosis_id = %s",
                (diagnosis_id,),
            ).fetchone()
        return _row_to_finding(row) if row is not None else None

    def list_by_tenant(self, tenant_id: str) -> List[StructuredDiagnosis]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                f"SELECT {_COLS} FROM diagnosis_findings WHERE tenant_id = %s ORDER BY created_at ASC, diagnosis_id ASC",
                (tenant_id,),
            ).fetchall()
        return [_row_to_finding(r) for r in rows]
