"""Test-only in-memory repository for Controlled Knowledge Exchange with warm-cache simulation."""

from __future__ import annotations

import dataclasses
import threading
from typing import Dict, List, Optional, Tuple

from digital_twin.features.knowledge_exchange.domain import (
    SharedCasePreview,
    SharedCaseRecord,
)


class TestOnlyInMemoryExchangeRepository:
    """Thread-safe in-memory storage for shared previews, immutable versions, and warm cache tests."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.previews: Dict[str, SharedCasePreview] = {}
        self.cases: Dict[Tuple[str, str], SharedCaseRecord] = {}
        self.cases_by_preview: Dict[Tuple[str, str, str, str], Tuple[str, str]] = {}
        self.index_version: int = 1
        # Simulated warm retrieval cache (demonstrating VT-08 authoritative withdrawal filtering)
        self._warm_cache: Dict[str, Tuple[int, List[SharedCaseRecord]]] = {}

    def save_preview(self, preview: SharedCasePreview) -> None:
        with self._lock:
            self.previews[preview.preview_id] = preview

    def get_preview(self, preview_id: str) -> Optional[SharedCasePreview]:
        with self._lock:
            return self.previews.get(preview_id)

    def get_by_preview_digest(
        self, owner_tenant_id: str, source_case_id: str, source_case_version: str, digest: str
    ) -> Optional[SharedCaseRecord]:
        with self._lock:
            key = self.cases_by_preview.get((owner_tenant_id, source_case_id, source_case_version, digest))
            return self.cases.get(key) if key else None

    def publish_case_version(self, record: SharedCaseRecord, supersedes_version: Optional[str] = None) -> SharedCaseRecord:
        with self._lock:
            existing_key = (record.owner_tenant_id, record.source_case_id, record.source_case_version, record.preview_digest)
            if existing_key in self.cases_by_preview:
                return self.cases[self.cases_by_preview[existing_key]]

            if (record.case_id, record.version) in self.cases:
                raise ValueError(f"Immutable shared case {record.case_id} v{record.version} already exists")

            if supersedes_version and (record.case_id, supersedes_version) in self.cases:
                prior = self.cases[(record.case_id, supersedes_version)]
                if prior.status == "published":
                    self.cases[(record.case_id, supersedes_version)] = dataclasses.replace(
                        prior, status="superseded"
                    )

            self.cases[(record.case_id, record.version)] = record
            self.cases_by_preview[existing_key] = (record.case_id, record.version)
            self.index_version += 1
            self._warm_cache.clear()
            return record

    def withdraw_case(
        self, case_id: str, version: str, actor_id: str, reason: str, withdrawn_at: str
    ) -> Optional[SharedCaseRecord]:
        with self._lock:
            rec = self.cases.get((case_id, version))
            if rec is None:
                return None
            if rec.status == "withdrawn":
                return rec
            updated = dataclasses.replace(
                rec,
                status="withdrawn",
                withdrawn_by=actor_id,
                withdrawn_at=withdrawn_at,
                withdrawal_reason=reason,
            )
            self.cases[(case_id, version)] = updated
            self.index_version += 1
            # Notice: we intentionally keep warm cache entries dirty ONLY if test explicitly simulates a stale cache,
            # while standard withdrawal clears cache AND authoritative filter always checks self.cases!
            self._warm_cache.clear()
            return updated

    def get_case_version(self, case_id: str, version: str) -> Optional[SharedCaseRecord]:
        with self._lock:
            return self.cases.get((case_id, version))

    def list_cases(
        self,
        *,
        status: Optional[str] = None,
        owner_tenant_id: Optional[str] = None,
        source_case_id: Optional[str] = None,
    ) -> List[SharedCaseRecord]:
        with self._lock:
            items = list(self.cases.values())
            if status is not None:
                items = [c for c in items if c.status == status]
            if owner_tenant_id is not None:
                items = [c for c in items if c.owner_tenant_id == owner_tenant_id]
            if source_case_id is not None:
                items = [c for c in items if c.source_case_id == source_case_id]
            items.sort(key=lambda c: (c.published_at, c.case_id, c.version))
            return items

    def seed_warm_cache_for_test(self, cache_key: str, records: List[SharedCaseRecord]) -> None:
        """Populate stale warm cache entries directly to verify VT-08 authoritative revalidation."""
        with self._lock:
            self._warm_cache[cache_key] = (self.index_version, list(records))

    def get_warm_cache(self, cache_key: str) -> Optional[List[SharedCaseRecord]]:
        with self._lock:
            entry = self._warm_cache.get(cache_key)
            return list(entry[1]) if entry is not None else None
