"""Test-only in-memory storage for tenant-scoped document revisions, passages, and local cases.

CDT Stage 06 · Checkpoint 06C (Document 011 §§2-6 and Document 032 Stage 06).
WARNING: Non-persistent storage for test and checkpoint verification only.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from digital_twin.features.knowledge.domain import (
    DocumentPassage,
    DocumentRevision,
    IndexRevision,
    LocalCaseRecord,
)


class TestOnlyInMemoryKnowledgeRepository:
    """In-memory repository for local maintenance documents, passages, and local cases."""

    def __init__(self) -> None:
        # revision_id -> DocumentRevision
        self.revisions: Dict[str, DocumentRevision] = {}
        # passage_id -> DocumentPassage
        self.passages: Dict[str, DocumentPassage] = {}
        # (case_id, version) -> LocalCaseRecord
        self.local_cases: Dict[Tuple[str, str], LocalCaseRecord] = {}
        # index_revision_id -> IndexRevision
        self.index_revisions: Dict[str, IndexRevision] = {}

    def save_revision(self, rev: DocumentRevision) -> None:
        self.revisions[rev.revision_id] = rev

    def get_revision(self, revision_id: str) -> Optional[DocumentRevision]:
        return self.revisions.get(revision_id)

    def list_revisions(self, tenant_id: Optional[str] = None) -> List[DocumentRevision]:
        items = list(self.revisions.values())
        if tenant_id is not None:
            items = [r for r in items if r.tenant_id == tenant_id]
        items.sort(key=lambda r: r.revision_id)
        return items

    def save_passage(self, passage: DocumentPassage) -> None:
        self.passages[passage.passage_id] = passage

    def get_passage(self, passage_id: str) -> Optional[DocumentPassage]:
        return self.passages.get(passage_id)

    def list_passages(
        self, tenant_id: Optional[str] = None, revision_id: Optional[str] = None
    ) -> List[DocumentPassage]:
        items = list(self.passages.values())
        if tenant_id is not None:
            items = [p for p in items if p.tenant_id == tenant_id]
        if revision_id is not None:
            items = [p for p in items if p.revision_id == revision_id]
        items.sort(key=lambda p: (p.document_id, p.passage_id))
        return items

    def delete_passages_for_revision(self, revision_id: str) -> None:
        to_remove = [pid for pid, pas in self.passages.items() if pas.revision_id == revision_id]
        for pid in to_remove:
            del self.passages[pid]

    def save_local_case(self, case: LocalCaseRecord) -> None:
        self.local_cases[(case.case_id, case.version)] = case

    def get_local_case(self, case_id: str, version: str) -> Optional[LocalCaseRecord]:
        return self.local_cases.get((case_id, version))

    def list_local_cases(self, tenant_id: Optional[str] = None) -> List[LocalCaseRecord]:
        items = list(self.local_cases.values())
        if tenant_id is not None:
            items = [c for c in items if c.tenant_id == tenant_id]
        items.sort(key=lambda c: (c.case_id, c.version))
        return items

    def save_index_revision(self, idx: IndexRevision) -> None:
        if idx.is_active:
            for key, existing in list(self.index_revisions.items()):
                if existing.tenant_id == idx.tenant_id and existing.is_active:
                    from dataclasses import replace

                    self.index_revisions[key] = replace(existing, is_active=False)
        self.index_revisions[idx.index_revision_id] = idx

    def get_active_index_revision(self, tenant_id: str) -> Optional[IndexRevision]:
        active = [
            idx for idx in self.index_revisions.values() if idx.tenant_id == tenant_id and idx.is_active
        ]
        if not active:
            return None
        active.sort(key=lambda i: (i.created_at, i.index_revision_id))
        return active[-1]
