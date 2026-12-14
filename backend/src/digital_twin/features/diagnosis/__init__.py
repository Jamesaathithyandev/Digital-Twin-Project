"""Structured diagnosis feature package."""

from digital_twin.features.diagnosis.agent_engine import (
    MAX_AGENT_HANDOFFS,
    ROLE_CONTRACTS,
    analyze_vibration_discriminants,
    coordinate_diagnosis_workflow,
    list_role_contracts,
)
from digital_twin.features.diagnosis.domain import (
    EvidenceLedgerEntry,
    Hypothesis,
    RawDiagnosisProposal,
    Recommendation,
    StructuredDiagnosis,
)
from digital_twin.features.diagnosis.repository import TestOnlyInMemoryDiagnosisRepository
from digital_twin.features.diagnosis.service import (
    DeterministicSystemCReasoner,
    DiagnosisService,
)

__all__ = [
    "DeterministicSystemCReasoner",
    "DiagnosisService",
    "EvidenceLedgerEntry",
    "Hypothesis",
    "MAX_AGENT_HANDOFFS",
    "ROLE_CONTRACTS",
    "RawDiagnosisProposal",
    "Recommendation",
    "StructuredDiagnosis",
    "TestOnlyInMemoryDiagnosisRepository",
    "analyze_vibration_discriminants",
    "coordinate_diagnosis_workflow",
    "list_role_contracts",
]
