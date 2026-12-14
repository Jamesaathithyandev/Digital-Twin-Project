"""Domain models and versioned policy for CVFKS compatibility checks & scoring.

CDT Stage 09 (Document 006 FR-14, FR-18, Document 013 §5-6, Document 020 VT-09):
- Explicit pre-diagnosis RecipientContext capturing target machine category, components,
  sensor capabilities, available diagnostic features, operating regime, and channel values.
- Persisted CandidatePoolSnapshot guarantees identical starting pools for D1 & D2 comparison.
- Separate CandidateDecisionRecord captures mandatory check failures, unknown critical data,
  and weighted (wM, wF, wO, wE) compatibility scoring outcomes.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class CvfksPolicy:
    """Versioned compatibility & scoring policy (equal-weight pilot reference per Doc 013 §5.2)."""

    policy_version: str = "cvfks-pilot-v1"
    w_m: float = 0.25
    w_f: float = 0.25
    w_o: float = 0.25
    w_e: float = 0.25
    admission_threshold: float = 0.70
    capacity: int = 2
    temp_tolerance_c: float = 20.0
    vib_tolerance_ms2: float = 5.0
    current_tolerance_a: float = 8.0
    rpm_tolerance: float = 600.0
    allow_synthetic_cross_provenance: bool = True

    def __post_init__(self) -> None:
        total = round(self.w_m + self.w_f + self.w_o + self.w_e, 6)
        if abs(total - 1.0) > 1e-4:
            raise ValueError(f"CVFKS policy weights must sum to 1.0, got {total}")


@dataclass(frozen=True)
class RecipientContext:
    """Pre-diagnosis recipient context built strictly from target telemetry & asset records."""

    machine_id: str
    tenant_id: str
    machine_category: str = "induction_motor"
    component_inventory: Tuple[str, ...] = ("stator", "rotor", "bearing")
    available_channels: Tuple[str, ...] = ()
    available_features: Tuple[str, ...] = ()
    operating_regime: Optional[str] = "nominal"
    source_provenance: str = "simulated"
    rpm_value: Optional[float] = None
    temperature_value: Optional[float] = None
    vibration_value: Optional[float] = None
    current_value: Optional[float] = None
    symptoms: Tuple[str, ...] = ()
    exchange_available: bool = True
    profile_valid: bool = True


@dataclass(frozen=True)
class CandidatePoolSnapshot:
    """Immutable snapshot of starting exchange candidates shared cleanly by D1 & D2."""

    pool_id: str
    job_id: Optional[str]
    tenant_id: str
    machine_id: str
    variant: str
    pool_hash: str
    candidate_refs: Tuple[Tuple[str, str], ...]
    policy_version: str
    created_at: str

    @staticmethod
    def compute_pool_hash(candidate_refs: Tuple[Tuple[str, str], ...]) -> str:
        canonical = json.dumps(sorted(list(candidate_refs)), separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()


@dataclass(frozen=True)
class CandidateDecisionRecord:
    """Detailed compatibility & scoring verdict for one shared candidate case under CVFKS."""

    decision_id: str
    pool_id: str
    job_id: Optional[str]
    case_id: str
    case_version: str
    source_alias: str
    confirmed_cause: str
    outcome: str  # "admitted", "withheld_mandatory", "below_threshold", "omitted_capacity"
    failed_checks: Tuple[str, ...] = field(default_factory=tuple)
    reasons: Tuple[str, ...] = field(default_factory=tuple)
    score: Optional[float] = None
    m_score: Optional[float] = None
    f_score: Optional[float] = None
    o_score: Optional[float] = None
    e_score: Optional[float] = None
    ordinary_relevance: float = 0.0
    created_at: str = ""


@dataclass(frozen=True)
class CvfksEvaluationResult:
    """Complete D2 CVFKS admission result, trace, and local fallback summary."""

    pool_snapshot: CandidatePoolSnapshot
    candidates_considered: int
    admitted_cases: Tuple[object, ...]  # Tuple[SharedCaseRecord, ...]
    decisions: Tuple[CandidateDecisionRecord, ...]
    fallback_reason: Optional[str] = None

    def to_external_assessment_dict(self) -> Dict[str, object]:
        admitted_count = sum(1 for d in self.decisions if d.outcome == "admitted")
        withheld_count = len(self.decisions) - admitted_count
        return {
            "mode": "D2_cvfks",
            "pool_id": self.pool_snapshot.pool_id,
            "pool_hash": self.pool_snapshot.pool_hash,
            "policy_version": self.pool_snapshot.policy_version,
            "candidates_considered": self.candidates_considered,
            "admitted_count": admitted_count,
            "withheld_count": withheld_count,
            "decisions": [
                {
                    "case_id": d.case_id,
                    "case_version": d.case_version,
                    "source_alias": d.source_alias,
                    "confirmed_cause": d.confirmed_cause,
                    "status": d.outcome,
                    "failed_checks": list(d.failed_checks),
                    "reasons": list(d.reasons),
                    "reason": "; ".join(d.reasons) if d.reasons else None,
                    "score": d.score,
                    "components": {
                        "M": d.m_score,
                        "F": d.f_score,
                        "O": d.o_score,
                        "E": d.e_score,
                    }
                    if d.score is not None
                    else None,
                }
                for d in self.decisions
            ],
            "fallback_reason": self.fallback_reason,
        }
