"""Investigations and diagnosis feature package.

CDT Stage 06 (Document 009 §§3-4, 6-7 and Document 032 Stage 06).
"""

from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationEvidenceSnapshot,
    InvestigationJob,
    InvestigationJobRequestInputs,
    InvestigationResult,
)
from digital_twin.features.investigations.repository import (
    TestOnlyInMemoryInvestigationRepository,
)
from digital_twin.features.investigations.service import InvestigationService
from digital_twin.features.investigations.worker import (
    DeterministicDiagnosisOutput,
    DeterministicSubstituteExecutor,
    InvestigationWorker,
    PinnedDiagnosticContext,
    WorkerRunOutcome,
)

__all__ = [
    "DeterministicDiagnosisOutput",
    "DeterministicSubstituteExecutor",
    "InvestigationAttempt",
    "InvestigationEvidenceSnapshot",
    "InvestigationJob",
    "InvestigationJobRequestInputs",
    "InvestigationResult",
    "InvestigationService",
    "InvestigationWorker",
    "PinnedDiagnosticContext",
    "TestOnlyInMemoryInvestigationRepository",
    "WorkerRunOutcome",
]
