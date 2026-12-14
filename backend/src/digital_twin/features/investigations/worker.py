"""Investigation background worker boundary and deterministic execution runner.

CDT Stage 06 · Checkpoint 06B (Document 009 §§1, 6-7 and Document 032 Stage 06).
Executes claimed investigation jobs from their pinned immutable evidence snapshots while
keeping live telemetry ingestion, twin projection, and twin queries completely isolated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple

from digital_twin.features.anomaly_detection.baselines import BaselineCandidate
from digital_twin.features.anomaly_detection.features import (
    TemperatureWindowSummary,
    extract_temperature_window_features,
)
from digital_twin.features.anomaly_detection.scoring import (
    TemperatureScoreResult,
    score_temperature_window,
)
from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationJob,
    InvestigationResult,
)
from digital_twin.features.knowledge.domain import (
    RetrievalQuery,
    RetrievedLocalCase,
    RetrievedPassage,
)
from digital_twin.features.telemetry.service import (
    DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
    ChannelProfile,
    Observation,
)
from digital_twin.features.twins.service import EvidenceWindow, parse_iso_timestamp

if TYPE_CHECKING:
    from digital_twin.app.wiring import DigitalTwinApp


@dataclass(frozen=True)
class PinnedDiagnosticContext:
    """Scoped, immutable diagnostic inputs built solely from a job's frozen snapshot."""

    job: InvestigationJob
    attempt: InvestigationAttempt
    pinned_observations: Tuple[Observation, ...]
    profile: Optional[ChannelProfile]
    baseline: Optional[BaselineCandidate]
    temperature_summary: Optional[TemperatureWindowSummary] = None
    temperature_score: Optional[TemperatureScoreResult] = None
    retrieved_passages: Tuple[RetrievedPassage, ...] = field(default_factory=tuple)
    retrieved_local_cases: Tuple[RetrievedLocalCase, ...] = field(default_factory=tuple)
    admitted_shared_cases: Tuple[Any, ...] = field(default_factory=tuple)
    companion_observations: Tuple[Observation, ...] = field(default_factory=tuple)
    external_assessment: Optional[Dict[str, Any]] = None
    limitations: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DeterministicDiagnosisOutput:
    """Structured diagnostic output produced by a diagnostic executor."""

    suspected_cause: str
    summary: str
    uncertainty: str = "moderate"
    uncertainty_reason: str = ""
    evidence_refs_used: Tuple[str, ...] = field(default_factory=tuple)
    limitations: Tuple[str, ...] = field(default_factory=tuple)
    model_is_substitute: bool = True


@dataclass(frozen=True)
class WorkerRunOutcome:
    """Outcome of running one worker execution cycle."""

    status: str  # "idle", "completed", "timed_out", "failed", "stale_commit_rejected"
    job: Optional[InvestigationJob] = None
    attempt: Optional[InvestigationAttempt] = None
    result: Optional[InvestigationResult] = None
    error: Optional[str] = None


class DeterministicSubstituteExecutor:
    """Test-only deterministic model substitute validating worker, attempt, and evidence contracts."""

    model_version = "deterministic-substitute-v1"
    prompt_version = "v1.0"
    retrieval_config_version = "v1.0"

    def __call__(self, context: PinnedDiagnosticContext) -> DeterministicDiagnosisOutput:
        snap = context.job.evidence_snapshot
        refs: List[str] = [f"obs:{ref.source_id}:{ref.event_id}" for ref in snap.references]
        for passage in context.retrieved_passages:
            refs.append(passage.evidence_id)
        for lcase in context.retrieved_local_cases:
            refs.append(lcase.evidence_id)
        limitations = list(context.limitations)

        if snap.observations_count == 0:
            limitations.append("Pinned evidence window contains zero observations")
            return DeterministicDiagnosisOutput(
                suspected_cause="unresolved",
                summary="Insufficient telemetry observations in pinned window to propose a fault cause.",
                uncertainty="unresolved",
                uncertainty_reason="No valid observations present within pinned window bounds and cutoff.",
                evidence_refs_used=tuple(refs),
                limitations=tuple(limitations),
                model_is_substitute=True,
            )

        score_res = context.temperature_score
        if score_res is not None and score_res.status == "scored" and score_res.score is not None:
            if score_res.score >= 3.0 and score_res.direction == "above":
                case_note = (
                    f" Precedent local case {context.retrieved_local_cases[0].case.case_id} matches."
                    if context.retrieved_local_cases
                    else ""
                )
                return DeterministicDiagnosisOutput(
                    suspected_cause="overheating",
                    summary=(
                        f"Elevated {snap.channel} deviation detected (normalized score "
                        f"{score_res.score:.2f} above baseline {snap.baseline_id} v{snap.baseline_version})."
                        f"{case_note}"
                    ),
                    uncertainty="moderate",
                    uncertainty_reason=(
                        "Single-channel thermal elevation observed; physical inspection recommended before confirmation."
                    ),
                    evidence_refs_used=tuple(refs),
                    limitations=tuple(limitations),
                    model_is_substitute=True,
                )

        if score_res is not None and score_res.status == "unscored":
            limitations.append(
                score_res.reason or "Pinned temperature window could not be scored against baseline"
            )

        return DeterministicDiagnosisOutput(
            suspected_cause="inconclusive_thermal_variation",
            summary=(
                f"Evaluated {snap.observations_count} pinned {snap.channel} observations "
                f"without a confirmed high-deviation fault signature."
            ),
            uncertainty="high",
            uncertainty_reason="Available local observations do not isolate a single mechanical fault mode.",
            evidence_refs_used=tuple(refs),
            limitations=tuple(limitations),
            model_is_substitute=True,
        )


class InvestigationWorker:
    """In-process / multi-process worker boundary executing queued investigation jobs safely."""

    def __init__(
        self,
        app: DigitalTwinApp,
        executor: Optional[Callable[[PinnedDiagnosticContext], DeterministicDiagnosisOutput]] = None,
        worker_id: str = "worker-local-01",
        reasoner: Optional[Any] = None,
    ) -> None:
        self._app = app
        self._executor = executor or DeterministicSubstituteExecutor()
        self._worker_id = worker_id
        self._reasoner = reasoner

    def build_pinned_context(
        self,
        job: InvestigationJob,
        attempt: InvestigationAttempt,
    ) -> PinnedDiagnosticContext:
        """Assemble immutable diagnostic context strictly from pinned job snapshot records."""
        snap = job.evidence_snapshot
        pinned_keys = {ref.identity for ref in snap.references}
        all_obs = self._app.telemetry.get_observations()
        pinned_obs = [o for o in all_obs if (o.source_id, o.run_scope, o.event_id) in pinned_keys]

        start_dt = parse_iso_timestamp(snap.start_time)
        end_dt = parse_iso_timestamp(snap.end_time)
        cutoff_dt = parse_iso_timestamp(snap.cutoff_time)
        companion_obs: List[Observation] = []
        for o in all_obs:
            if (
                o.machine_id == snap.machine_id
                and o.run_scope == snap.run_scope
                and o.channel.lower() != snap.channel.lower()
                and (o.source_id, o.run_scope, o.event_id) not in pinned_keys
            ):
                try:
                    obs_dt = parse_iso_timestamp(o.observed_at)
                    rec_dt = parse_iso_timestamp(o.received_at)
                except Exception:
                    continue
                if start_dt <= obs_dt < end_dt and rec_dt <= cutoff_dt:
                    companion_obs.append(o)

        profile: Optional[ChannelProfile] = None
        if snap.configuration_version or snap.profile_version:
            ver = snap.configuration_version or snap.profile_version
            profile = self._app.telemetry.get_channel_profile(
                snap.channel, machine_id=snap.machine_id, version=ver
            )
        if profile is None and snap.channel == "temperature":
            profile = DEFAULT_SIMULATED_TEMPERATURE_PROFILE

        baseline: Optional[BaselineCandidate] = None
        if snap.baseline_id and snap.baseline_version:
            baseline = self._app.baselines.get_candidate(snap.baseline_id, snap.baseline_version)

        limitations: List[str] = []
        temp_summary: Optional[TemperatureWindowSummary] = None
        temp_score: Optional[TemperatureScoreResult] = None

        if snap.channel.lower() == "temperature":
            window = EvidenceWindow(
                machine_id=snap.machine_id,
                run_scope=snap.run_scope,
                start_time=snap.start_time,
                end_time=snap.end_time,
                cutoff_time=snap.cutoff_time,
                references=snap.references,
                source_provenance=snap.source_provenance,
                profile_version=snap.profile_version,
                channel=snap.channel,
            )
            eff_profile = profile or DEFAULT_SIMULATED_TEMPERATURE_PROFILE
            temp_summary = extract_temperature_window_features(
                window=window,
                observations=pinned_obs,
                profile=eff_profile,
            )
            if baseline is not None and temp_summary is not None:
                temp_score = score_temperature_window(
                    summary=temp_summary,
                    baseline=baseline,
                    operating_regime=baseline.operating_regime,
                    profile_version=snap.profile_version or snap.configuration_version,
                    scale_floor=baseline.scale_floor,
                )
            elif baseline is None:
                limitations.append("No pinned baseline attached to investigation snapshot")

        retrieved_passages: Tuple[RetrievedPassage, ...] = ()
        retrieved_local_cases: Tuple[RetrievedLocalCase, ...] = ()
        admitted_shared_cases: Tuple[Any, ...] = ()
        external_assessment: Optional[Dict[str, Any]] = None
        if job.variant in ("B", "C", "D1", "D2"):
            symptoms: List[str] = [snap.channel]
            if (
                temp_score is not None
                and temp_score.status == "scored"
                and temp_score.score is not None
                and temp_score.score >= 3.0
                and temp_score.direction == "above"
            ):
                symptoms.extend(["overheating", "elevated", "temperature"])

            if pinned_obs or companion_obs:
                obs_by_chan: Dict[str, List[float]] = {}
                for obs_item in (pinned_obs + companion_obs):
                    obs_by_chan.setdefault(obs_item.channel.lower(), []).append(float(obs_item.value))
                for ch_name, ch_vals in obs_by_chan.items():
                    ch_med = sorted(ch_vals)[len(ch_vals) // 2]
                    if ch_name == "temperature" and ch_med >= 70.0:
                        symptoms.extend(["overheating", "elevated", "temperature", "cooling", "airflow"])
                    elif ch_name == "vibration" and ch_med >= 4.5:
                        symptoms.extend(["vibration", "elevated", "bearing", "imbalance", "rotor", "seal"])
                    elif ch_name == "current" and ch_med >= 11.5:
                        symptoms.extend(["current", "elevated", "overload", "load", "torque"])
                    elif ch_name == "rpm" and ch_med < 100.0:
                        symptoms.extend(["rpm", "stall", "zero", "speed", "locked"])
                if any(len(vals) < 10 for vals in obs_by_chan.values()):
                    symptoms.extend(["missing", "dropout", "continuity", "gap"])
                symptoms = list(dict.fromkeys(symptoms))

            all_known_channels = {"rpm", "temperature", "vibration", "current", "pressure"}
            observed_channels = {o.channel.lower() for o in (pinned_obs + companion_obs)} or {
                snap.channel.lower()
            }
            unavailable_channels = sorted(all_known_channels - observed_channels)

            factory_ids = self._app.assets.get_factory_ids_for_machine(
                snap.machine_id, tenant_id=job.tenant_id
            )
            query = RetrievalQuery(
                tenant_id=job.tenant_id,
                machine_id=snap.machine_id,
                target_incident_id=job.job_id,
                operating_regime=baseline.operating_regime if baseline else "nominal",
                observed_channels=tuple(sorted(observed_channels)),
                unavailable_channels=tuple(unavailable_channels),
                symptoms=tuple(symptoms),
                equipment_tags=(snap.machine_id, "motor"),
                factory_ids=factory_ids,
            )
            ret = self._app.knowledge.retrieve_for_incident(query)
            retrieved_passages = ret.passages
            retrieved_local_cases = ret.local_cases

            if job.variant == "D1" and hasattr(self._app, "exchange") and self._app.exchange is not None:
                if not getattr(self._app, "_exchange_available", True):
                    external_assessment = {
                        "mode": "D1_ordinary_exchange",
                        "pool_id": None,
                        "pool_hash": None,
                        "candidates_considered": 0,
                        "admitted_count": 0,
                        "withheld_count": 0,
                        "decisions": [],
                        "fallback_reason": "Exchange unavailable; continuing with local evidence only.",
                    }
                else:
                    pool_id, cand_pool = self._app.exchange.build_authorized_candidate_pool(
                        recipient_tenant_id=job.tenant_id,
                        target_incident_id=job.job_id,
                    )
                    pool_snap = None
                    if hasattr(self._app, "cvfks") and self._app.cvfks is not None:
                        pool_snap = self._app.cvfks.record_candidate_pool(
                            pool_id=pool_id,
                            job_id=job.job_id,
                            tenant_id=job.tenant_id,
                            machine_id=snap.machine_id,
                            variant="D1",
                            candidate_pool=cand_pool,
                        )
                    d1_res = self._app.exchange.rank_ordinary_d1(
                        pool_id=pool_id,
                        candidate_pool=cand_pool,
                        symptoms=symptoms,
                        machine_category="induction_motor",
                        operating_regime=baseline.operating_regime if baseline else "nominal",
                    )
                    admitted_shared_cases = d1_res.admitted_cases
                    external_assessment = {
                        "mode": "D1_ordinary_exchange",
                        "pool_id": d1_res.pool_id,
                        "pool_hash": pool_snap.pool_hash if pool_snap else None,
                        "candidates_considered": d1_res.candidates_considered,
                        "admitted_count": len(d1_res.admitted_cases),
                        "withheld_count": 0,
                        "decisions": list(d1_res.scores),
                        "fallback_reason": d1_res.fallback_reason,
                    }
            elif (
                job.variant == "D2"
                and hasattr(self._app, "exchange")
                and self._app.exchange is not None
                and hasattr(self._app, "cvfks")
                and self._app.cvfks is not None
            ):
                from digital_twin.features.cvfks.domain import RecipientContext

                pool_id, cand_pool = self._app.exchange.build_authorized_candidate_pool(
                    recipient_tenant_id=job.tenant_id,
                    target_incident_id=job.job_id,
                )
                ctx_cfg = getattr(self._app, "_machine_context_profiles", {}).get(snap.machine_id, {})
                chans_present: Dict[str, float] = {}
                for obs in list(pinned_obs) + list(companion_obs):
                    chans_present[obs.channel.lower()] = float(obs.value)
                avail_feats = tuple(ctx_cfg.get("available_features") or ())
                if not avail_feats:
                    avail_feats = tuple(sorted(observed_channels))
                recipient = RecipientContext(
                    machine_id=snap.machine_id,
                    tenant_id=job.tenant_id,
                    machine_category=str(ctx_cfg.get("machine_category", "induction_motor")),
                    component_inventory=tuple(
                        ctx_cfg.get("component_inventory") or ("stator", "rotor", "bearing")
                    ),
                    available_channels=tuple(sorted(observed_channels)),
                    available_features=avail_feats,
                    operating_regime=str(
                        ctx_cfg.get(
                            "operating_regime",
                            baseline.operating_regime if baseline else "nominal",
                        )
                    ),
                    source_provenance=snap.source_provenance or "simulated",
                    rpm_value=chans_present.get("rpm"),
                    temperature_value=chans_present.get("temperature"),
                    vibration_value=chans_present.get("vibration"),
                    current_value=chans_present.get("current"),
                    symptoms=tuple(symptoms),
                    exchange_available=getattr(self._app, "_exchange_available", True),
                    profile_valid=bool(ctx_cfg.get("profile_valid", True)),
                )
                cv_res = self._app.cvfks.evaluate_candidates(
                    pool_id=pool_id,
                    job_id=job.job_id,
                    recipient=recipient,
                    candidate_pool=cand_pool,
                )
                admitted_shared_cases = cv_res.admitted_cases
                external_assessment = cv_res.to_external_assessment_dict()

        return PinnedDiagnosticContext(
            job=job,
            attempt=attempt,
            pinned_observations=tuple(pinned_obs),
            profile=profile,
            baseline=baseline,
            temperature_summary=temp_summary,
            temperature_score=temp_score,
            retrieved_passages=retrieved_passages,
            retrieved_local_cases=retrieved_local_cases,
            admitted_shared_cases=admitted_shared_cases,
            companion_observations=tuple(companion_obs),
            external_assessment=external_assessment,
            limitations=tuple(limitations),
        )

    def run_next(
        self,
        lease_seconds: float = 30.0,
        tenant_id: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> WorkerRunOutcome:
        """Claim and execute the next claimable investigation job."""
        model_version = getattr(
            self._reasoner,
            "model_version",
            getattr(self._executor, "model_version", "deterministic-system-c-v1"),
        )
        prompt_version = getattr(
            self._reasoner,
            "prompt_version",
            getattr(self._executor, "prompt_version", "system-c-prompt-v1"),
        )
        retrieval_version = getattr(self._executor, "retrieval_config_version", "v1.0")

        claimed = self._app.investigations.claim_next_job(
            worker_id=self._worker_id,
            lease_seconds=lease_seconds,
            model_version=model_version,
            prompt_version=prompt_version,
            retrieval_config_version=retrieval_version,
            tenant_id=tenant_id,
            job_id=job_id,
        )
        if claimed is None:
            return WorkerRunOutcome(status="idle")

        job, attempt = claimed
        try:
            context = self.build_pinned_context(job, attempt)
            output = self._executor(context)
        except TimeoutError as exc:
            updated_job, updated_attempt = self._app.investigations.fail_attempt(
                attempt_id=attempt.attempt_id,
                failure_reason=str(exc) or "Diagnostic execution timed out",
                error_code="timeout",
                is_timeout=True,
                retryable=True,
            )
            return WorkerRunOutcome(
                status="timed_out",
                job=updated_job,
                attempt=updated_attempt,
                error=updated_attempt.failure_reason,
            )
        except Exception as exc:
            updated_job, updated_attempt = self._app.investigations.fail_attempt(
                attempt_id=attempt.attempt_id,
                failure_reason=str(exc) or "Diagnostic execution failed",
                error_code="execution_error",
                is_timeout=False,
                retryable=True,
            )
            return WorkerRunOutcome(
                status="failed",
                job=updated_job,
                attempt=updated_attempt,
                error=updated_attempt.failure_reason,
            )

        try:
            eff_context = getattr(output, "updated_context", None) or context
            eff_suspected = output.suspected_cause
            eff_summary = output.summary
            eff_uncertainty = output.uncertainty
            eff_unc_reason = output.uncertainty_reason
            eff_refs = list(output.evidence_refs_used)
            eff_limitations = list(output.limitations)

            eff_substitute = output.model_is_substitute
            with self._app._atomic():
                proposal = getattr(output, "raw_proposal", None)
                if (
                    proposal is None
                    and hasattr(self._app, "diagnosis")
                    and self._app.diagnosis is not None
                    and type(self._executor) is DeterministicSubstituteExecutor
                ):
                    from digital_twin.features.diagnosis.agent_engine import (
                        coordinate_diagnosis_workflow,
                    )

                    eff_context, proposal, _trace, stop_reason = coordinate_diagnosis_workflow(
                        app=self._app,
                        context=eff_context,
                        reasoner=self._reasoner or self._app.diagnosis._reasoner,
                        admitted_shared_cases=eff_context.admitted_shared_cases,
                    )
                    if self._reasoner is not None and not getattr(
                        self._reasoner, "is_substitute", False
                    ):
                        eff_substitute = False
                    if (
                        self._reasoner is not None
                        or stop_reason
                        in (
                            "resolved_via_targeted_retrieval",
                            "conflicting_evidence_abstention",
                            "enriched_via_targeted_retrieval",
                        )
                    ) and proposal.hypotheses:
                        lead_h = proposal.hypotheses[0]
                        eff_suspected = lead_h.suspected_cause
                        eff_summary = lead_h.rationale
                        eff_uncertainty = lead_h.uncertainty
                        eff_unc_reason = lead_h.uncertainty_reason
                        eff_limitations = list(
                            dict.fromkeys(eff_limitations + list(proposal.limitations))
                        )
                        for rp in eff_context.retrieved_passages:
                            if rp.evidence_id not in eff_refs:
                                eff_refs.append(rp.evidence_id)
                        for lc in eff_context.retrieved_local_cases:
                            if lc.evidence_id not in eff_refs:
                                eff_refs.append(lc.evidence_id)

                # Revalidate current eligibility of any referenced local knowledge before committing
                eligible_refs: List[str] = []
                limitations_list = list(eff_limitations)
                for ref in eff_refs:
                    if ref.startswith("doc:") or ref.startswith("lcase:"):
                        resolved = self._app.knowledge.resolve_citation(job.tenant_id, ref)
                        if resolved.status == "accessible":
                            eligible_refs.append(ref)
                        else:
                            limitations_list.append(
                                f"Excluded {ref} at commit due to lifecycle status '{resolved.status}'"
                            )
                    else:
                        eligible_refs.append(ref)

                updated_job, updated_attempt, result = self._app.investigations.commit_result(
                    attempt_id=attempt.attempt_id,
                    suspected_cause=eff_suspected,
                    summary=eff_summary,
                    uncertainty=eff_uncertainty,
                    uncertainty_reason=eff_unc_reason,
                    evidence_refs_used=tuple(eligible_refs),
                    limitations=tuple(limitations_list),
                    model_is_substitute=eff_substitute,
                )

                if hasattr(self._app, "diagnosis") and self._app.diagnosis is not None:
                    from digital_twin.features.diagnosis.domain import (
                        Hypothesis,
                        RawDiagnosisProposal,
                        Recommendation,
                    )

                    ledger = self._app.diagnosis.build_evidence_ledger(
                        eff_context,
                        admitted_shared_cases=eff_context.admitted_shared_cases,
                    )
                    if proposal is None:
                        ref_to_ev = {entry.source_ref: entry.evidence_id for entry in ledger}
                        mapped_ids = tuple(
                            ref_to_ev.get(ref, ref) for ref in eff_refs
                        )
                        proposal = RawDiagnosisProposal(
                            hypotheses=(
                                Hypothesis(
                                    hypothesis_id="hyp-1",
                                    rank=1,
                                    suspected_cause=eff_suspected,
                                    rationale=eff_summary,
                                    supporting_evidence_ids=mapped_ids,
                                    uncertainty=eff_uncertainty,
                                    uncertainty_reason=eff_unc_reason,
                                ),
                            ),
                            recommendations=(
                                Recommendation(
                                    recommendation_id="rec-1",
                                    action="Inspect highlighted machine subsystem and review telemetry ledger.",
                                    purpose="Confirm diagnostic hypothesis prior to repair",
                                    supporting_evidence_ids=mapped_ids,
                                ),
                            ),
                            limitations=tuple(limitations_list),
                            model_version=attempt.model_version,
                            prompt_version=attempt.prompt_version,
                            model_is_substitute=output.model_is_substitute,
                        )

                    def _ext_resolver(tenant_id: str, source_ref: str) -> bool:
                        if not hasattr(self._app, "exchange") or self._app.exchange is None:
                            return False
                        res = self._app.exchange.resolve_shared_citation(tenant_id, source_ref)
                        return res.status == "accessible"

                    self._app.diagnosis.validate_and_record(
                        context=eff_context,
                        result_id=result.result_id,
                        proposal=proposal,
                        ledger=ledger,
                        admitted_shared_cases=eff_context.admitted_shared_cases,
                        external_resolver=_ext_resolver,
                        external_assessment=eff_context.external_assessment,
                    )

            return WorkerRunOutcome(
                status="completed",
                job=updated_job,
                attempt=updated_attempt,
                result=result,
            )
        except ValueError as exc:
            # Stale attempt or already committed by another attempt
            current_job = self._app.investigations.get_job(job.job_id)
            return WorkerRunOutcome(
                status="stale_commit_rejected",
                job=current_job,
                attempt=self._app.investigations._repo.get_attempt(attempt.attempt_id),
                error=str(exc),
            )
