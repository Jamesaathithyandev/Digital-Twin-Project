"""Context-Validated Federated Knowledge Sharing (CVFKS) gating and scoring service.

CDT Stage 09 (Document 006 FR-14, FR-18, Document 013 §5-7, Document 020 VT-09):
- Runs all 5 mandatory compatibility checks in deterministic application code prior to scoring:
  1. Component & machine support
  2. Measurement semantics
  3. Target evidence availability
  4. Mandatory operating scope
  5. Protocol and source constraints
- Prevents high relevance scores from overriding failed mandatory conditions.
- Evaluates S = wM * M + wF * F + wO * O + wE * E under versioned pilot weights.
- Persists shared candidate pool snapshots and per-candidate decision traces for D1/D2 parity.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from digital_twin.features.cvfks.domain import (
    CandidateDecisionRecord,
    CandidatePoolSnapshot,
    CvfksEvaluationResult,
    CvfksPolicy,
    RecipientContext,
)
from digital_twin.features.cvfks.repository import TestOnlyInMemoryCvfksRepository
from digital_twin.features.knowledge_exchange.domain import SharedCaseRecord

_TOKEN_RE = re.compile(r"[a-z0-9_]+")

_EQUIVALENT_MACHINE_CATEGORIES: Dict[str, Tuple[str, ...]] = {
    "induction_motor": ("induction_motor", "ac_induction_motor", "three_phase_motor"),
    "ac_induction_motor": ("induction_motor", "ac_induction_motor", "three_phase_motor"),
    "three_phase_motor": ("induction_motor", "ac_induction_motor", "three_phase_motor"),
}

_COMPATIBLE_REGIMES: Dict[str, Tuple[str, ...]] = {
    "nominal": ("nominal", "steady_state", "rated_load"),
    "steady_state": ("nominal", "steady_state", "rated_load"),
    "rated_load": ("nominal", "steady_state", "rated_load"),
    "light_load": ("light_load", "idle"),
    "heavy_load": ("heavy_load", "overload"),
    "transient": ("transient", "startup"),
}


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def _feature_channel_requirement(feature_name: str) -> str:
    low = feature_name.lower()
    if "vib" in low or "bearing" in low or "spectral" in low or "envelope" in low:
        return "vibration"
    if "temp" in low or "thermal" in low:
        return "temperature"
    if "curr" in low or "amp" in low:
        return "current"
    if "rpm" in low or "speed" in low:
        return "rpm"
    return low


class CvfksService:
    """In-process CVFKS compatibility validation, scoring, pool snapshot, and fallback service."""

    def __init__(
        self,
        repository: Optional[object] = None,
        policy: Optional[CvfksPolicy] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._repo = repository or TestOnlyInMemoryCvfksRepository()
        self._policy = policy or CvfksPolicy()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock

    def _now_iso(self) -> str:
        dt = self._clock()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    def record_candidate_pool(
        self,
        *,
        pool_id: str,
        job_id: Optional[str],
        tenant_id: str,
        machine_id: str,
        variant: str,
        candidate_pool: Sequence[SharedCaseRecord],
    ) -> CandidatePoolSnapshot:
        """Persist exact candidate pool refs for paired D1 vs D2 evaluation traceability."""
        refs = tuple(sorted((c.case_id, c.version) for c in candidate_pool))
        snap = CandidatePoolSnapshot(
            pool_id=pool_id,
            job_id=job_id,
            tenant_id=tenant_id,
            machine_id=machine_id,
            variant=variant,
            pool_hash=CandidatePoolSnapshot.compute_pool_hash(refs),
            candidate_refs=refs,
            policy_version=self._policy.policy_version,
            created_at=self._now_iso(),
        )
        self._repo.save_pool(snap)
        return snap

    def _run_mandatory_checks(
        self,
        candidate: SharedCaseRecord,
        recipient: RecipientContext,
    ) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
        """Execute all 5 Document 013 §5.1 mandatory compatibility checks."""
        failed: List[str] = []
        reasons: List[str] = []

        target_components = {c.lower() for c in recipient.component_inventory}
        target_channels = {c.lower() for c in recipient.available_channels}
        target_features = {f.lower() for f in recipient.available_features} | target_channels

        # 1. Component & machine support
        allowed_cats = _EQUIVALENT_MACHINE_CATEGORIES.get(
            recipient.machine_category.lower(), (recipient.machine_category.lower(),)
        )
        if not candidate.machine_category:
            failed.append("component_machine_support")
            reasons.append("Candidate source case missing required machine_category metadata.")
        elif candidate.machine_category.lower() not in allowed_cats:
            failed.append("component_machine_support")
            reasons.append(
                f"Incompatible machine category: source requires '{candidate.machine_category}', "
                f"target is '{recipient.machine_category}'."
            )

        missing_comps = [
            comp for comp in candidate.component_inventory if comp.lower() not in target_components
        ]
        if missing_comps:
            failed.append("component_machine_support")
            reasons.append(
                f"Required component absent or unknown on target machine: {', '.join(missing_comps)}."
            )

        # 2. Measurement semantics & 3. Target evidence availability
        # Check semantic compatibility first (e.g. aggregate vibration vs critical spectral feature)
        for feat in candidate.critical_features:
            f_low = feat.lower()
            req_chan = _feature_channel_requirement(f_low)
            if f_low not in target_features:
                if f_low in ("bearing_spectral_feature", "spectral_envelope") and "vibration" in target_channels:
                    failed.append("measurement_semantics")
                    reasons.append(
                        f"Aggregate vibration cannot supply required critical feature '{feat}'."
                    )
                else:
                    failed.append("target_evidence_availability")
                    reasons.append(
                        f"Required critical feature or measurement '{feat}' is unavailable or missing on target."
                    )
                # Also note if base channel itself has no observations
                if req_chan not in target_channels and "target_evidence_availability" not in failed:
                    failed.append("target_evidence_availability")
                    reasons.append(
                        f"Target channel '{req_chan}' has no valid observations in current window."
                    )

        for cap in candidate.sensor_capabilities:
            c_low = cap.lower()
            if c_low not in target_features:
                if c_low in ("bearing_spectral_feature", "spectral_envelope") and "vibration" in target_channels:
                    if "measurement_semantics" not in failed:
                        failed.append("measurement_semantics")
                        reasons.append(
                            f"Aggregate vibration cannot supply required sensor capability '{cap}'."
                        )
                elif "target_evidence_availability" not in failed:
                    failed.append("target_evidence_availability")
                    reasons.append(
                        f"Target lacks required valid measurement for sensor capability '{cap}'."
                    )

        # 4. Mandatory operating scope
        target_regime = (recipient.operating_regime or "").strip().lower()
        src_regime = (candidate.operating_regime or "").strip().lower()
        limits_low = (candidate.applicability_limits or "").lower()
        if not target_regime or target_regime == "unknown":
            failed.append("mandatory_operating_scope")
            reasons.append("Target operating regime is unknown; cannot verify hard operating constraints.")
        else:
            compat_set = _COMPATIBLE_REGIMES.get(src_regime, (src_regime,))
            if "exact_regime_only" in limits_low and target_regime != src_regime:
                failed.append("mandatory_operating_scope")
                reasons.append(
                    f"Out-of-scope operating mode: source limits to exact '{src_regime}', target is '{target_regime}'."
                )
            elif src_regime and target_regime not in compat_set:
                failed.append("mandatory_operating_scope")
                reasons.append(
                    f"Out-of-scope operating regime: source='{src_regime}', target='{target_regime}'."
                )

        # 5. Protocol & source constraints
        if not recipient.profile_valid:
            failed.append("protocol_source_constraints")
            reasons.append("Target compatibility configuration or profile is invalid.")
        if candidate.status != "published":
            failed.append("protocol_source_constraints")
            reasons.append(f"Shared case status is '{candidate.status}', not 'published'.")
        if not candidate.confirmed_cause or not candidate.machine_category:
            failed.append("protocol_source_constraints")
            reasons.append("Shared case lacks required protocol diagnosis schema fields.")
        if (
            not self._policy.allow_synthetic_cross_provenance
            and recipient.source_provenance == "physical"
            and candidate.source_provenance == "simulated"
        ):
            failed.append("protocol_source_constraints")
            reasons.append("Policy prohibits simulated precedent on physical target asset.")

        # Deduplicate while keeping order
        return tuple(dict.fromkeys(failed)), tuple(dict.fromkeys(reasons))

    def _score_components(
        self,
        candidate: SharedCaseRecord,
        recipient: RecipientContext,
    ) -> Tuple[float, float, float, float, float, float]:
        """Compute M, F, O, E in [0, 1], total S = wM*M + wF*F + wO*O + wE*E, and ordinary relevance."""
        p = self._policy
        # M: Machine & component compatibility
        target_comps = {c.lower() for c in recipient.component_inventory}
        src_comps = {c.lower() for c in candidate.component_inventory}
        comp_score = (
            len(src_comps & target_comps) / len(src_comps | target_comps)
            if (src_comps or target_comps)
            else 1.0
        )
        cat_score = 1.0 if candidate.machine_category.lower() == recipient.machine_category.lower() else 0.85
        m_score = round(0.5 * cat_score + 0.5 * comp_score, 4)

        # F: Fault-signature similarity (zero credit for missing optional data -> fixed denominator)
        q_tokens = _tokens(" ".join(list(recipient.symptoms) + list(recipient.available_features)))
        c_tokens = _tokens(f"{candidate.fault_signature} {candidate.confirmed_cause} {candidate.action}")
        denom = max(1, len(q_tokens))
        lex_rel = len(q_tokens & c_tokens) / denom
        # Map qualitative symptom alignment cleanly onto [0, 1] without inflating on missing signals
        if candidate.confirmed_cause.lower() in {t.lower() for t in recipient.symptoms}:
            f_raw = 0.90
        elif "overheating" == candidate.confirmed_cause and recipient.temperature_value and recipient.temperature_value >= 70.0:
            f_raw = 0.85
        elif "mechanical_overload" == candidate.confirmed_cause and recipient.current_value and recipient.current_value >= 11.5:
            f_raw = 0.85
        elif "motor_stall" == candidate.confirmed_cause and recipient.rpm_value is not None and recipient.rpm_value < 200.0:
            f_raw = 0.90
        elif candidate.confirmed_cause in ("bearing_degradation", "rotor_imbalance") and recipient.vibration_value and recipient.vibration_value >= 4.5:
            f_raw = 0.82
        else:
            f_raw = min(1.0, lex_rel * 1.5)
        f_score = round(max(0.0, min(1.0, f_raw)), 4)

        # O: Operating-condition agreement
        target_reg = (recipient.operating_regime or "").lower()
        src_reg = (candidate.operating_regime or "").lower()
        if src_reg == target_reg:
            o_score = 0.90
        else:
            o_score = 0.70

        # E: Source evidence quality rubric (action + documented outcome)
        has_action = bool(candidate.action.strip())
        has_outcome = bool(candidate.outcome_summary.strip())
        if has_action and has_outcome:
            e_score = 0.95
        elif has_action:
            e_score = 0.75
        else:
            e_score = 0.50

        total_s = round(p.w_m * m_score + p.w_f * f_score + p.w_o * o_score + p.w_e * e_score, 4)
        ord_rel = round(lex_rel + (0.15 if candidate.machine_category == recipient.machine_category else 0.0), 4)
        return total_s, m_score, f_score, o_score, e_score, ord_rel

    def evaluate_candidates(
        self,
        *,
        pool_id: str,
        job_id: Optional[str],
        recipient: RecipientContext,
        candidate_pool: Sequence[SharedCaseRecord],
    ) -> CvfksEvaluationResult:
        """Persist starting candidate pool and evaluate every candidate under CVFKS D2 rules."""
        snap = self.record_candidate_pool(
            pool_id=pool_id,
            job_id=job_id,
            tenant_id=recipient.tenant_id,
            machine_id=recipient.machine_id,
            variant="D2",
            candidate_pool=candidate_pool,
        )
        now_iso = self._now_iso()

        if not recipient.exchange_available:
            return CvfksEvaluationResult(
                pool_snapshot=snap,
                candidates_considered=0,
                admitted_cases=(),
                decisions=(),
                fallback_reason="Exchange unavailable; continuing with local evidence only.",
            )

        if not recipient.profile_valid:
            return CvfksEvaluationResult(
                pool_snapshot=snap,
                candidates_considered=len(candidate_pool),
                admitted_cases=(),
                decisions=(),
                fallback_reason="Compatibility configuration invalid; external D2 admission disabled.",
            )

        if not candidate_pool:
            return CvfksEvaluationResult(
                pool_snapshot=snap,
                candidates_considered=0,
                admitted_cases=(),
                decisions=(),
                fallback_reason="No authorized exchange candidates available; continuing with local evidence.",
            )

        eligible_scored: List[Tuple[float, float, SharedCaseRecord, float, float, float, float]] = []
        decision_records: List[CandidateDecisionRecord] = []

        for cand in candidate_pool:
            failed_checks, reasons = self._run_mandatory_checks(cand, recipient)
            if failed_checks:
                decision_records.append(
                    CandidateDecisionRecord(
                        decision_id=f"cvdec-{uuid.uuid4().hex[:12]}",
                        pool_id=pool_id,
                        job_id=job_id,
                        case_id=cand.case_id,
                        case_version=cand.version,
                        source_alias=cand.source_alias,
                        confirmed_cause=cand.confirmed_cause,
                        outcome="withheld_mandatory",
                        failed_checks=failed_checks,
                        reasons=reasons,
                        created_at=now_iso,
                    )
                )
                continue

            total_s, m_s, f_s, o_s, e_s, ord_rel = self._score_components(cand, recipient)
            eligible_scored.append((total_s, ord_rel, cand, m_s, f_s, o_s, e_s))

        # Sort eligible descending by S, then ordinary relevance, then stable case_id/version
        eligible_scored.sort(key=lambda item: (-item[0], -item[1], item[2].case_id, item[2].version))

        admitted_cases: List[SharedCaseRecord] = []
        admitted_slots = 0
        for total_s, ord_rel, cand, m_s, f_s, o_s, e_s in eligible_scored:
            if total_s < self._policy.admission_threshold:
                outcome = "below_threshold"
                reason_tuple = (
                    f"Compatibility score S={total_s:.2f} below pilot threshold {self._policy.admission_threshold:.2f}.",
                )
            elif admitted_slots >= self._policy.capacity:
                outcome = "omitted_capacity"
                reason_tuple = (
                    f"Score S={total_s:.2f} passed threshold but exceeded admission capacity ({self._policy.capacity}).",
                )
            else:
                outcome = "admitted"
                reason_tuple = (
                    f"Mandatory checks passed; S={total_s:.2f} (M={m_s:.2f}, F={f_s:.2f}, O={o_s:.2f}, E={e_s:.2f}).",
                )
                admitted_cases.append(cand)
                admitted_slots += 1

            decision_records.append(
                CandidateDecisionRecord(
                    decision_id=f"cvdec-{uuid.uuid4().hex[:12]}",
                    pool_id=pool_id,
                    job_id=job_id,
                    case_id=cand.case_id,
                    case_version=cand.version,
                    source_alias=cand.source_alias,
                    confirmed_cause=cand.confirmed_cause,
                    outcome=outcome,
                    reasons=reason_tuple,
                    score=total_s,
                    m_score=m_s,
                    f_score=f_s,
                    o_score=o_s,
                    e_score=e_s,
                    ordinary_relevance=ord_rel,
                    created_at=now_iso,
                )
            )

        self._repo.save_decisions(decision_records)
        fallback_reason = (
            None
            if admitted_cases
            else "All external exchange candidates were withheld by CVFKS checks or fell below threshold; continuing locally."
        )
        return CvfksEvaluationResult(
            pool_snapshot=snap,
            candidates_considered=len(candidate_pool),
            admitted_cases=tuple(admitted_cases),
            decisions=tuple(decision_records),
            fallback_reason=fallback_reason,
        )
