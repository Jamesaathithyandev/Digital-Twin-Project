"""Test-only in-memory repository for CVFKS candidate pools and compatibility decisions."""

from __future__ import annotations

import threading
from typing import Dict, List, Optional

from digital_twin.features.cvfks.domain import (
    CandidateDecisionRecord,
    CandidatePoolSnapshot,
)


class TestOnlyInMemoryCvfksRepository:
    """Thread-safe test-only storage for CVFKS candidate pool snapshots and traces."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.pools: Dict[str, CandidatePoolSnapshot] = {}
        self.decisions_by_pool: Dict[str, List[CandidateDecisionRecord]] = {}

    def save_pool(self, snapshot: CandidatePoolSnapshot) -> None:
        with self._lock:
            self.pools[snapshot.pool_id] = snapshot

    def save_decisions(self, decisions: List[CandidateDecisionRecord]) -> None:
        with self._lock:
            for d in decisions:
                self.decisions_by_pool.setdefault(d.pool_id, []).append(d)

    def get_pool(self, pool_id: str) -> Optional[CandidatePoolSnapshot]:
        with self._lock:
            return self.pools.get(pool_id)

    def list_decisions(self, pool_id: str) -> List[CandidateDecisionRecord]:
        with self._lock:
            return list(self.decisions_by_pool.get(pool_id, []))
