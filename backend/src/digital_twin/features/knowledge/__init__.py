"""Tenant-scoped local knowledge retrieval feature package.

CDT Stage 06 · Checkpoint 06C (Document 006 FR-07-08, FR-10, Document 011 §§2-6, Document 032 Stage 06).
"""

from digital_twin.features.knowledge.domain import (
    DocumentPassage,
    DocumentRevision,
    IndexRevision,
    LocalCaseRecord,
    LocalRetrievalResult,
    ResolvedCitation,
    RetrievalQuery,
    RetrievedLocalCase,
    RetrievedPassage,
)
from digital_twin.features.knowledge.extraction import (
    ExtractedSection,
    UnreadableDocumentError,
    extract_document_sections,
)
from digital_twin.features.knowledge.repository import TestOnlyInMemoryKnowledgeRepository
from digital_twin.features.knowledge.service import KnowledgeService

__all__ = [
    "DocumentPassage",
    "DocumentRevision",
    "ExtractedSection",
    "IndexRevision",
    "KnowledgeService",
    "LocalCaseRecord",
    "LocalRetrievalResult",
    "ResolvedCitation",
    "RetrievalQuery",
    "RetrievedLocalCase",
    "RetrievedPassage",
    "TestOnlyInMemoryKnowledgeRepository",
    "UnreadableDocumentError",
    "extract_document_sections",
]
