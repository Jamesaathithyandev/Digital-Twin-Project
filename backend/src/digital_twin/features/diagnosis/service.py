"""System C diagnostic reasoning, evidence ledger assembly, and strict citation validation.

CDT Stage 07 (Document 006 FR-07-08, NFR-08, Document 009 §§3-4, 7, Document 012 §§2-3, 6).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from digital_twin.features.diagnosis.domain import (
    EvidenceLedgerEntry,
    Hypothesis,
    RawDiagnosisProposal,
    Recommendation,
    StructuredDiagnosis,
)
from digital_twin.features.diagnosis.repository import TestOnlyInMemoryDiagnosisRepository
from digital_twin.features.investigations.worker import PinnedDiagnosticContext
from digital_twin.features.knowledge.service import KnowledgeService


class DeterministicSystemCReasoner:
    """Deterministic multi-fault System C reasoner operating over pinned evidence ledgers.

    Clearly labelled `model_is_substitute=True` for repeatable testing and verification
    prior to real LLM provider evaluation. Supports:
    - Multi-channel fault inference across overheating, mechanical_overload,
      rotor_imbalance, bearing_degradation, sensor_malfunction, and motor_stall.
    - Explicit ambiguity & missing-feature uncertainty disclosure (e.g., aggregate
      vibration without bearing spectral feature yields plausible alternatives and high
      uncertainty rather than guessing).
    - Insufficient/empty evidence yielding explicit 'unresolved' status.
    - Optional citation referencing to approved documents, local cases, and shared cases.
    """

    model_version = "deterministic-system-c-v1"
    prompt_version = "system-c-prompt-v1"
    model_is_substitute = True

    def generate(
        self,
        context: PinnedDiagnosticContext,
        ledger: Tuple[EvidenceLedgerEntry, ...],
        extra_observations: Sequence[Any] = (),
        admitted_shared_cases: Sequence[Any] = (),
    ) -> RawDiagnosisProposal:
        all_obs = list(context.pinned_observations) + list(extra_observations)
        obs_by_chan: Dict[str, List[float]] = {}
        for o in all_obs:
            obs_by_chan.setdefault(o.channel.lower(), []).append(float(o.value))

        obs_ids = [e.evidence_id for e in ledger if e.source_type == "observation"][:3]
        anom_ids = [e.evidence_id for e in ledger if e.source_type == "anomaly"]
        doc_ids = [e.evidence_id for e in ledger if e.source_type == "document_passage"][:2]
        lcase_ids = [e.evidence_id for e in ledger if e.source_type == "local_case"][:2]
        scase_ids = [e.evidence_id for e in ledger if e.source_type == "shared_case"][:2]

        base_refs = tuple(dict.fromkeys(obs_ids + anom_ids + doc_ids + lcase_ids + scase_ids))

        if not all_obs:
            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause="unresolved",
                        rationale="No valid telemetry observations exist in the pinned evidence window.",
                        supporting_evidence_ids=tuple(anom_ids),
                        missing_measurements=("temperature", "rpm", "vibration", "current"),
                        uncertainty="unresolved",
                        uncertainty_reason="Pinned window is empty; cannot support a causal claim.",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action="Verify telemetry source connectivity and sensor stream continuity before re-diagnosing.",
                        purpose="Restore required evidence coverage",
                        priority="immediate",
                        prerequisites=("Confirm source power and gateway link",),
                        supporting_evidence_ids=tuple(anom_ids or ("unresolved",)),
                    ),
                ),
                limitations=("Insufficient observations in evidence window",),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # Compute simple robust channel summaries for multi-signal reasoning
        med_temp = sorted(obs_by_chan["temperature"])[len(obs_by_chan["temperature"]) // 2] if "temperature" in obs_by_chan else None
        med_curr = sorted(obs_by_chan["current"])[len(obs_by_chan["current"]) // 2] if "current" in obs_by_chan else None
        med_rpm = sorted(obs_by_chan["rpm"])[len(obs_by_chan["rpm"]) // 2] if "rpm" in obs_by_chan else None
        med_vib = sorted(obs_by_chan["vibration"])[len(obs_by_chan["vibration"]) // 2] if "vibration" in obs_by_chan else None
        med_press = sorted(obs_by_chan["pressure"])[len(obs_by_chan["pressure"]) // 2] if "pressure" in obs_by_chan else None

        score_res = context.temperature_score
        temp_elevated = (
            score_res is not None
            and score_res.status == "scored"
            and score_res.score is not None
            and score_res.score >= 3.0
            and score_res.direction == "above"
        ) or (med_temp is not None and med_temp >= 70.0)

        # 0. Partial-coverage / Sensor dropout malfunction (FLT-005):
        # Primary window channel has sparse/dropped samples (< 6 readings) while sibling channels are healthy
        # and no severe physical anomaly is present in the remaining channels.
        snap_chan = context.job.evidence_snapshot.channel.lower()
        snap_count = len(obs_by_chan.get(snap_chan, []))
        sibling_healthy = any(
            ch != snap_chan and len(vals) >= 7 for ch, vals in obs_by_chan.items()
        )
        temp_elevated_check = (med_temp is not None and med_temp >= 70.0)
        vib_elevated_check = (med_vib is not None and med_vib >= 4.5)
        curr_elevated_check = (med_curr is not None and med_curr >= 11.5)
        stall_check = (med_rpm is not None and med_rpm < 200.0 and med_curr is not None and med_curr >= 12.0)
        if (
            0 < snap_count <= 5
            and sibling_healthy
            and not temp_elevated_check
            and not vib_elevated_check
            and not curr_elevated_check
            and not stall_check
        ):
            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause="sensor_malfunction",
                        rationale=(
                            f"Telemetry channel '{snap_chan}' recorded only {snap_count} valid readings "
                            "while companion channels remained continuous, indicating intermittent sensor/link dropout."
                        ),
                        supporting_evidence_ids=base_refs or tuple(obs_ids),
                        missing_measurements=(snap_chan,),
                        uncertainty="moderate",
                        uncertainty_reason=(
                            "Sparse channel coverage on primary stream alongside normal companion telemetry suggests instrumentation dropout."
                        ),
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action=f"Inspect {snap_chan} sensor wiring, transducer continuity, and gateway buffer logs.",
                        purpose="Restore missing telemetry channel continuity",
                        priority="scheduled",
                        prerequisites=("Verify sensor power and mounting connector",),
                        supporting_evidence_ids=base_refs or tuple(obs_ids),
                    ),
                ),
                limitations=(f"Dropped telemetry samples observed on '{snap_chan}' ({snap_count} samples received).",),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # 1. Motor stall: valid zero/near-zero RPM (< 200) paired with high current (> 12 A)
        if med_rpm is not None and med_rpm < 200.0 and med_curr is not None and med_curr >= 12.0:
            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause="motor_stall",
                        rationale=(
                            f"Near-zero rotational speed (median {med_rpm:.1f} RPM) concurrent with elevated "
                            f"supply current (median {med_curr:.1f} A) indicates locked rotor / motor stall."
                        ),
                        supporting_evidence_ids=base_refs,
                        uncertainty="low",
                        uncertainty_reason="Concurrent low RPM and high inrush/stall current directly support motor stall.",
                    ),
                    Hypothesis(
                        hypothesis_id="hyp-2",
                        rank=2,
                        suspected_cause="mechanical_overload",
                        rationale="Severe shaft overload could stall the rotor if torque exceeds breakdown torque.",
                        supporting_evidence_ids=base_refs[:2],
                        uncertainty="moderate",
                        uncertainty_reason="Check driven load coupling manually to separate jam from overload.",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action="De-energize motor safely via local isolation and inspect shaft/coupling for mechanical lock.",
                        purpose="Prevent winding thermal damage during locked-rotor state",
                        priority="immediate",
                        prerequisites=("Follow lockout/tagout procedure before shaft inspection",),
                        supporting_evidence_ids=base_refs,
                    ),
                ),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # 2. Mechanical overload: elevated current (>= 11.5 A) with running speed > 200 RPM (often paired with temperature)
        if med_curr is not None and med_curr >= 11.5 and (med_rpm is None or med_rpm >= 200.0):
            has_shared_overheat = any(
                getattr(sc, "confirmed_cause", "") == "overheating" for sc in admitted_shared_cases
            )
            has_shared_overload = any(
                getattr(sc, "confirmed_cause", "") == "mechanical_overload" for sc in admitted_shared_cases
            )
            if has_shared_overheat and not has_shared_overload and temp_elevated:
                lead_m, alt_m = "overheating", "mechanical_overload"
            else:
                lead_m, alt_m = "mechanical_overload", "overheating"
            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause=lead_m,
                        rationale=(
                            f"Elevated motor supply current (median {med_curr:.1f} A)"
                            + (f" with thermal rise ({med_temp:.1f} °C)" if med_temp is not None else "")
                            + f" points toward {lead_m.replace('_', ' ')}."
                        ),
                        supporting_evidence_ids=base_refs,
                        uncertainty="low" if (med_rpm is not None and lead_m == "mechanical_overload") else "moderate",
                        uncertainty_reason="Current elevation indicates load torque excess; verify mechanical drive.",
                    ),
                    Hypothesis(
                        hypothesis_id="hyp-2",
                        rank=2,
                        suspected_cause=alt_m,
                        rationale="Sustained thermal rise could alternatively stem from cooling obstruction.",
                        supporting_evidence_ids=tuple(obs_ids[:2] + anom_ids),
                        uncertainty="moderate",
                        uncertainty_reason="Check cooling airflow alongside shaft torque.",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action="Inspect driven load alignment, belt tension, and supply current draw under normal load.",
                        purpose="Verify mechanical overload source before winding overheating worsens",
                        priority="scheduled",
                        prerequisites=("Verify nominal operating load schedule",),
                        supporting_evidence_ids=base_refs,
                    ),
                ),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # 3. Elevated vibration: check if admitted shared/local case brings bearing spectral match vs ambiguous aggregate RMS!
        if med_vib is not None and med_vib >= 4.5:
            # Check if any admitted shared case gives high-confidence precedent vs aggregate uncertainty
            has_compatible_bearing_case = any(
                getattr(sc, "confirmed_cause", "") == "bearing_degradation"
                for sc in admitted_shared_cases
            )
            has_imbalance_case = any(
                getattr(sc, "confirmed_cause", "") == "rotor_imbalance"
                for sc in admitted_shared_cases
            )

            # Check if spectral/bearing-specific feature is unavailable on target
            missing_spec = ("bearing_spectral_feature",)
            if has_compatible_bearing_case and not has_imbalance_case:
                lead, alt = "bearing_degradation", "rotor_imbalance"
                unc, unc_reason = (
                    "moderate",
                    "Admitted compatible bearing precedent aligns with thermal + vibration rise.",
                )
            elif has_imbalance_case and not has_compatible_bearing_case:
                lead, alt = "rotor_imbalance", "bearing_degradation"
                unc, unc_reason = (
                    "moderate",
                    "Admitted rotor imbalance precedent aligns with steady-speed RMS vibration rise.",
                )
            else:
                # Aggregate RMS vibration alone without spectral bearing feature leaves both plausible
                lead = "bearing_degradation" if (med_temp is not None and med_temp >= 67.5) else "rotor_imbalance"
                alt = "rotor_imbalance" if lead == "bearing_degradation" else "bearing_degradation"
                unc = "high"
                unc_reason = (
                    "Aggregate RMS vibration is elevated, but bearing-specific frequency/envelope "
                    "features are unavailable on this twin; both bearing degradation and rotor imbalance remain plausible."
                )

            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause=lead,
                        rationale=(
                            f"Elevated radial RMS vibration (median {med_vib:.2f} m/s²) suggests mechanical "
                            f"degradation/asymmetry consistent with {lead.replace('_', ' ')}."
                        ),
                        supporting_evidence_ids=base_refs,
                        missing_measurements=missing_spec,
                        uncertainty=unc,
                        uncertainty_reason=unc_reason,
                    ),
                    Hypothesis(
                        hypothesis_id="hyp-2",
                        rank=2,
                        suspected_cause=alt,
                        rationale=(
                            f"Without high-frequency bearing spectral decomposition, {alt.replace('_', ' ')} "
                            "produces overlapping aggregate RMS vibration symptoms."
                        ),
                        supporting_evidence_ids=base_refs[:2],
                        missing_measurements=missing_spec,
                        uncertainty="high",
                        uncertainty_reason="Physical bearing inspection and rotor runout check needed to disambiguate.",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action="Perform physical shaft runout check, rotor balance inspection, and bearing acoustic check.",
                        purpose="Distinguish rotor imbalance from rolling-element bearing degradation",
                        priority="scheduled",
                        prerequisites=("Record cold-rest vibration baseline prior to disassembly",),
                        supporting_evidence_ids=base_refs,
                    ),
                ),
                limitations=("Bearing spectral frequency feature unavailable; RMS aggregate only.",),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # 4. Pure thermal elevation / Overheating
        if temp_elevated:
            has_shared_overload = any(
                getattr(sc, "confirmed_cause", "") == "mechanical_overload" for sc in admitted_shared_cases
            )
            has_shared_overheat = any(
                getattr(sc, "confirmed_cause", "") == "overheating" for sc in admitted_shared_cases
            )
            if has_shared_overload and not has_shared_overheat:
                lead_t, alt_t = "mechanical_overload", "overheating"
            else:
                lead_t, alt_t = "overheating", "mechanical_overload"
            lcase_note = (
                f" Consistent with validated local precedent {context.retrieved_local_cases[0].case.case_id}."
                if context.retrieved_local_cases
                else ""
            )
            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause=lead_t,
                        rationale=(
                            f"Sustained motor housing temperature elevation (median "
                            f"{med_temp:.1f} °C) exceeds healthy baseline threshold.{lcase_note}"
                        ),
                        supporting_evidence_ids=base_refs,
                        uncertainty="moderate",
                        uncertainty_reason="Temperature rise confirmed; cooling airflow vs ambient/load needs inspection.",
                    ),
                    Hypothesis(
                        hypothesis_id="hyp-2",
                        rank=2,
                        suspected_cause=alt_t,
                        rationale="Sustained high torque can cause secondary housing heating if current is elevated.",
                        supporting_evidence_ids=tuple(obs_ids[:2]),
                        conflicting_evidence_ids=(
                            tuple(obs_ids[-1:]) if (med_curr is not None and med_curr < 10.5) else ()
                        ),
                        missing_measurements=("current",) if "current" not in obs_by_chan else (),
                        uncertainty="high",
                        uncertainty_reason="No high current spike observed to confirm mechanical overload.",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action="Inspect motor cooling fan blades, stator fins, and ventilation louvers for obstruction.",
                        purpose="Restore heat dissipation efficiency",
                        priority="scheduled",
                        prerequisites=("Verify housing temperature with external thermometer",),
                        supporting_evidence_ids=base_refs,
                    ),
                ),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # 4b. Low discharge / manifold pressure
        if med_press is not None and med_press < 6.0:
            conflict_curr = tuple(obs_ids[-1:]) if (med_curr is not None and med_curr < 11.5) else ()
            return RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-1",
                        rank=1,
                        suspected_cause="pressure_drop",
                        rationale=(
                            f"Discharge manifold pressure dropped (median {med_press:.2f} bar) below nominal operating band "
                            "while compressor shaft remained driven."
                        ),
                        supporting_evidence_ids=base_refs,
                        missing_measurements=(),
                        uncertainty="moderate",
                        uncertainty_reason="Discharge pressure loss observed; unloader valve, suction filter, and downstream seal leakage should be verified.",
                    ),
                    Hypothesis(
                        hypothesis_id="hyp-2",
                        rank=2,
                        suspected_cause="mechanical_overload",
                        rationale="Motor drive bind could reduce compressor speed and header flow if current surged.",
                        supporting_evidence_ids=tuple(obs_ids[:1]),
                        conflicting_evidence_ids=conflict_curr,
                        missing_measurements=("current",) if "current" not in obs_by_chan else (),
                        uncertainty="high",
                        uncertainty_reason="Nominal motor current contradicts drive overload.",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-1",
                        action="Inspect unloader valve seating, suction intake filter, and manifold pressure gauge calibration.",
                        purpose="Locate pressure drop across compressor stage",
                        priority="scheduled",
                        prerequisites=("Relieve residual header pressure per lockout checklist",),
                        supporting_evidence_ids=base_refs,
                    ),
                ),
                model_version=self.model_version,
                prompt_version=self.prompt_version,
                model_is_substitute=True,
            )

        # 5. Low coverage / missing critical evidence / normal variation -> Unresolved / high uncertainty
        return RawDiagnosisProposal(
            hypotheses=(
                Hypothesis(
                    hypothesis_id="hyp-1",
                    rank=1,
                    suspected_cause="unresolved",
                    rationale=(
                        f"Evaluated {len(all_obs)} pinned observations across {sorted(obs_by_chan.keys())} "
                        "without a definitive fault signature."
                    ),
                    supporting_evidence_ids=base_refs or tuple(obs_ids),
                    missing_measurements=tuple(sorted({"rpm", "temperature", "vibration", "current"} - set(obs_by_chan.keys()))),
                    uncertainty="unresolved",
                    uncertainty_reason="Evidence does not cleanly isolate a fault; engineer review required.",
                ),
            ),
            recommendations=(
                Recommendation(
                    recommendation_id="rec-1",
                    action="Continue monitoring or expand observation window coverage before maintenance intervention.",
                    purpose="Gather sufficient telemetry evidence before acting",
                    priority="advisory_inspection",
                    prerequisites=("Confirm expected 1s reporting cadence across channels",),
                    supporting_evidence_ids=base_refs or tuple(obs_ids),
                ),
            ),
            limitations=context.limitations or ("No decisive multi-channel fault signature detected",),
            model_version=self.model_version,
            prompt_version=self.prompt_version,
            model_is_substitute=True,
        )


class DiagnosisService:
    """Service orchestrating evidence ledger construction, citation validation, and diagnosis storage."""

    def __init__(
        self,
        knowledge_service: KnowledgeService,
        repository: Optional[object] = None,
        reasoner: Optional[Any] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._knowledge = knowledge_service
        self._repo = repository or TestOnlyInMemoryDiagnosisRepository()
        self._reasoner = reasoner or DeterministicSystemCReasoner()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock

    def build_evidence_ledger(
        self,
        context: PinnedDiagnosticContext,
        admitted_shared_cases: Sequence[Any] = (),
    ) -> Tuple[EvidenceLedgerEntry, ...]:
        """Build an attempt-scoped evidence ledger retaining distinct types and provenance."""
        entries: List[EvidenceLedgerEntry] = []

        for idx, obs in enumerate(context.pinned_observations, 1):
            entries.append(
                EvidenceLedgerEntry(
                    evidence_id=f"ev-obs-{idx}",
                    source_type="observation",
                    source_ref=f"obs:{obs.source_id}:{obs.event_id}",
                    title=f"{obs.channel.upper()} observation ({obs.provenance})",
                    provenance=obs.provenance,
                    version=obs.profile_version,
                    locator=obs.observed_at,
                    excerpt=f"{obs.channel}={obs.value} {obs.unit} observed_at={obs.observed_at}",
                )
            )

        for idx, obs in enumerate(getattr(context, "companion_observations", ()), 1):
            entries.append(
                EvidenceLedgerEntry(
                    evidence_id=f"ev-comp-{idx}",
                    source_type="observation",
                    source_ref=f"obs:{obs.source_id}:{obs.event_id}",
                    title=f"Companion {obs.channel.upper()} observation ({obs.provenance})",
                    provenance=obs.provenance,
                    version=obs.profile_version,
                    locator=obs.observed_at,
                    excerpt=f"{obs.channel}={obs.value} {obs.unit} observed_at={obs.observed_at}",
                )
            )

        if context.temperature_score is not None:
            sc = context.temperature_score
            entries.append(
                EvidenceLedgerEntry(
                    evidence_id="ev-anom-temp-1",
                    source_type="anomaly",
                    source_ref=f"anom:{context.job.job_id}:temperature",
                    title="Temperature Baseline Score Assessment",
                    provenance="anomaly_detector",
                    version=sc.baseline_version,
                    locator=f"{sc.window_bounds[0]}..{sc.window_bounds[1]}",
                    excerpt=(
                        f"status={sc.status}, score={sc.score}, direction={sc.direction}, "
                        f"median={sc.median_celsius}, baseline_median={sc.baseline_median}, floor={sc.scale_floor}"
                    ),
                )
            )

        for idx, pas in enumerate(context.retrieved_passages, 1):
            entries.append(
                EvidenceLedgerEntry(
                    evidence_id=f"ev-doc-{idx}",
                    source_type="document_passage",
                    source_ref=pas.evidence_id,
                    title=f"{pas.document_title} — {pas.passage.heading}",
                    provenance="local_knowledge",
                    version=pas.document_revision,
                    locator=pas.passage.section_locator,
                    excerpt=pas.passage.text,
                )
            )

        for idx, lc in enumerate(context.retrieved_local_cases, 1):
            entries.append(
                EvidenceLedgerEntry(
                    evidence_id=f"ev-lcase-{idx}",
                    source_type="local_case",
                    source_ref=lc.evidence_id,
                    title=f"Validated Local Case {lc.case.case_id}",
                    provenance="local_knowledge",
                    version=lc.case.version,
                    locator=lc.case.machine_id,
                    excerpt=(
                        f"Cause: {lc.case.confirmed_cause}; "
                        f"Signature: {lc.case.fault_signature}; Outcome: {lc.case.observed_outcome}"
                    ),
                )
            )

        for idx, sc in enumerate(admitted_shared_cases, 1):
            entries.append(
                EvidenceLedgerEntry(
                    evidence_id=f"ev-scase-{idx}",
                    source_type="shared_case",
                    source_ref=f"scase:{sc.case_id}:{sc.version}",
                    title=f"Shared Exchange Case {sc.case_id}",
                    provenance=getattr(sc, "source_alias", "shared_exchange"),
                    version=sc.version,
                    locator=getattr(sc, "machine_category", "induction_motor"),
                    excerpt=(
                        f"Confirmed cause: {sc.confirmed_cause}; "
                        f"Signature: {getattr(sc, 'fault_signature', '')}; Action: {getattr(sc, 'action', '')}"
                    ),
                )
            )

        return tuple(entries)

    def _is_entry_currently_eligible(
        self, entry: EvidenceLedgerEntry, tenant_id: str, external_resolver: Optional[Callable[[str, str], bool]] = None
    ) -> bool:
        """Revalidate that ledger entry resolves under current tenant & publication lifecycle rules."""
        if entry.source_type in ("observation", "anomaly"):
            return True
        if entry.source_type in ("document_passage", "local_case"):
            resolved = self._knowledge.resolve_citation(tenant_id, entry.source_ref)
            return resolved.status == "accessible"
        if entry.source_type == "shared_case":
            if external_resolver is not None:
                return external_resolver(tenant_id, entry.source_ref)
            return True
        return False

    def validate_and_record(
        self,
        context: PinnedDiagnosticContext,
        result_id: str,
        proposal: Optional[RawDiagnosisProposal] = None,
        ledger: Optional[Tuple[EvidenceLedgerEntry, ...]] = None,
        admitted_shared_cases: Sequence[Any] = (),
        external_resolver: Optional[Callable[[str, str], bool]] = None,
        external_assessment: Optional[Dict[str, Any]] = None,
    ) -> StructuredDiagnosis:
        """Validate all hypothesis and recommendation citations and persist StructuredDiagnosis."""
        job = context.job
        eff_ledger = ledger if ledger is not None else self.build_evidence_ledger(
            context, admitted_shared_cases=admitted_shared_cases
        )
        eff_proposal = proposal or self._reasoner.generate(
            context,
            eff_ledger,
            extra_observations=getattr(context, "companion_observations", ()),
            admitted_shared_cases=admitted_shared_cases,
        )

        ledger_map: Dict[str, EvidenceLedgerEntry] = {e.evidence_id: e for e in eff_ledger}
        invalid_refs: List[str] = []
        downgraded_claims: List[str] = []
        limitations = list(context.limitations) + list(eff_proposal.limitations)
        total_cited = 0
        valid_cited = 0

        validated_hyps: List[Hypothesis] = []
        for h in eff_proposal.hypotheses:
            valid_sup: List[str] = []
            valid_conf: List[str] = []
            had_invalid = False

            for eid in h.supporting_evidence_ids:
                total_cited += 1
                entry = ledger_map.get(eid)
                if entry is not None and self._is_entry_currently_eligible(
                    entry, job.tenant_id, external_resolver=external_resolver
                ):
                    valid_sup.append(eid)
                    valid_cited += 1
                else:
                    invalid_refs.append(eid)
                    had_invalid = True

            for eid in h.conflicting_evidence_ids:
                total_cited += 1
                entry = ledger_map.get(eid)
                if entry is not None and self._is_entry_currently_eligible(
                    entry, job.tenant_id, external_resolver=external_resolver
                ):
                    valid_conf.append(eid)
                    valid_cited += 1
                else:
                    invalid_refs.append(eid)
                    had_invalid = True

            if had_invalid and not valid_sup:
                cit_status = "withheld_invalid_citation"
                downgraded_claims.append(h.hypothesis_id)
                limitations.append(
                    f"Hypothesis '{h.hypothesis_id}' withheld: cited evidence failed validation"
                )
                validated_hyps.append(
                    Hypothesis(
                        hypothesis_id=h.hypothesis_id,
                        rank=h.rank,
                        suspected_cause="unresolved",
                        rationale=f"Withheld unsupported claim ({h.suspected_cause}) due to invalid/inaccessible citations.",
                        supporting_evidence_ids=(),
                        conflicting_evidence_ids=tuple(valid_conf),
                        missing_measurements=h.missing_measurements,
                        uncertainty="unresolved",
                        uncertainty_reason="Original cited references were fabricated, inaccessible, or retired.",
                        citation_validation_status=cit_status,
                    )
                )
            elif had_invalid or (not valid_sup and h.suspected_cause != "unresolved"):
                cit_status = "downgraded_unsupported"
                downgraded_claims.append(h.hypothesis_id)
                limitations.append(
                    f"Hypothesis '{h.hypothesis_id}' downgraded: missing or invalid citation"
                )
                validated_hyps.append(
                    Hypothesis(
                        hypothesis_id=h.hypothesis_id,
                        rank=h.rank,
                        suspected_cause=h.suspected_cause,
                        rationale=h.rationale,
                        supporting_evidence_ids=tuple(valid_sup),
                        conflicting_evidence_ids=tuple(valid_conf),
                        missing_measurements=h.missing_measurements,
                        uncertainty="high" if h.uncertainty in ("low", "moderate") else h.uncertainty,
                        uncertainty_reason=(
                            h.uncertainty_reason + " [Downgraded: citation verification required]"
                        ).strip(),
                        citation_validation_status=cit_status,
                    )
                )
            else:
                validated_hyps.append(
                    Hypothesis(
                        hypothesis_id=h.hypothesis_id,
                        rank=h.rank,
                        suspected_cause=h.suspected_cause,
                        rationale=h.rationale,
                        supporting_evidence_ids=tuple(valid_sup),
                        conflicting_evidence_ids=tuple(valid_conf),
                        missing_measurements=h.missing_measurements,
                        uncertainty=h.uncertainty,
                        uncertainty_reason=h.uncertainty_reason,
                        citation_validation_status="valid",
                    )
                )

        validated_recs: List[Recommendation] = []
        for r in eff_proposal.recommendations:
            valid_rec_refs: List[str] = []
            had_invalid = False
            for eid in r.supporting_evidence_ids:
                total_cited += 1
                entry = ledger_map.get(eid)
                if entry is not None and self._is_entry_currently_eligible(
                    entry, job.tenant_id, external_resolver=external_resolver
                ):
                    valid_rec_refs.append(eid)
                    valid_cited += 1
                else:
                    invalid_refs.append(eid)
                    had_invalid = True

            if had_invalid and not valid_rec_refs:
                rec_status = "withheld_invalid_citation"
                downgraded_claims.append(r.recommendation_id)
            elif had_invalid or not valid_rec_refs:
                rec_status = "downgraded_unsupported"
                downgraded_claims.append(r.recommendation_id)
            else:
                rec_status = "valid"

            validated_recs.append(
                Recommendation(
                    recommendation_id=r.recommendation_id,
                    action=r.action,
                    purpose=r.purpose,
                    priority=r.priority,
                    prerequisites=r.prerequisites,
                    supporting_evidence_ids=tuple(valid_rec_refs),
                    approval_status="advisory",
                    citation_validation_status=rec_status,
                )
            )

        # Determine top valid leading cause
        sorted_hyps = sorted(validated_hyps, key=lambda item: item.rank)
        leading_hyp = sorted_hyps[0] if sorted_hyps else None
        if (
            leading_hyp is None
            or leading_hyp.suspected_cause == "unresolved"
            or leading_hyp.citation_validation_status == "withheld_invalid_citation"
        ):
            status = "unresolved"
            leading_cause = None
            overall_unc = "unresolved"
            overall_reason = (
                leading_hyp.uncertainty_reason
                if leading_hyp
                else "No supported hypothesis available"
            )
        else:
            status = "generated"
            leading_cause = leading_hyp.suspected_cause
            overall_unc = leading_hyp.uncertainty
            overall_reason = leading_hyp.uncertainty_reason

        now_dt = self._clock()
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)

        finding = StructuredDiagnosis(
            diagnosis_id=f"diag-{uuid.uuid4().hex[:12]}",
            job_id=job.job_id,
            result_id=result_id,
            tenant_id=job.tenant_id,
            machine_id=job.machine_id,
            attempt_id=context.attempt.attempt_id,
            variant=job.variant,
            status=status,
            leading_cause=leading_cause,
            uncertainty=overall_unc,
            uncertainty_reason=overall_reason,
            hypotheses=tuple(sorted_hyps),
            recommendations=tuple(validated_recs),
            evidence_ledger=eff_ledger,
            limitations=tuple(dict.fromkeys(limitations)),
            citation_audit={
                "total_cited": total_cited,
                "valid_cited": valid_cited,
                "invalid_refs": list(dict.fromkeys(invalid_refs)),
                "downgraded_claims": list(dict.fromkeys(downgraded_claims)),
            },
            model_version=eff_proposal.model_version,
            prompt_version=eff_proposal.prompt_version,
            model_is_substitute=eff_proposal.model_is_substitute,
            created_at=now_dt.isoformat(),
            external_assessment=external_assessment,
            agent_trace=tuple(eff_proposal.agent_trace),
            stop_reason=eff_proposal.stop_reason,
        )
        self._repo.save(finding)
        return finding

    def get_diagnosis_for_job(self, job_id: str) -> Optional[StructuredDiagnosis]:
        return self._repo.get_by_job(job_id)
