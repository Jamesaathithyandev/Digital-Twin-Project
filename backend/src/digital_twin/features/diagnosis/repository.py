"""Test-only in-memory repository for structured diagnosis findings.

WARNING: Non-persistent storage for unit testing only.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from digital_twin.features.diagnosis.domain import StructuredDiagnosis


class TestOnlyInMemoryDiagnosisRepository:
    """In-memory store for structured diagnostic findings."""

    def __init__(self) -> None:
        self.findings_by_job: Dict[str, StructuredDiagnosis] = {}
        self.findings_by_id: Dict[str, StructuredDiagnosis] = {}

    def save(self, finding: StructuredDiagnosis) -> None:
        if finding.job_id in self.findings_by_job:
            raise ValueError(f"Diagnosis already recorded for job '{finding.job_id}'")
        self.findings_by_job[finding.job_id] = finding
        self.findings_by_id[finding.diagnosis_id] = finding

    def get_by_job(self, job_id: str) -> Optional[StructuredDiagnosis]:
        return self.findings_by_job.get(job_id)

    def get_by_id(self, diagnosis_id: str) -> Optional[StructuredDiagnosis]:
        return self.findings_by_id.get(diagnosis_id)

    def list_by_tenant(self, tenant_id: str) -> List[StructuredDiagnosis]:
        items = [f for f in self.findings_by_job.values() if f.tenant_id == tenant_id]
        items.sort(key=lambda f: (f.created_at, f.diagnosis_id))
        return items
