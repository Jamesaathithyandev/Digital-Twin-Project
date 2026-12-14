"""Authorized machine simulation runner, two-call Qwen workflow, and role trace builder.

Connects fault/healthy scenario playback directly to a selected registered machine's
authorized application services, permitted channels, approved scoped manual library,
local Qwen runtime, and durable Investigation / Diagnosis storage.
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.error import URLError
from urllib.request import Request, urlopen

from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.anomaly_detection.rules import TemperatureThresholdRule
from digital_twin.features.diagnosis.agent_engine import (
    MAX_AGENT_HANDOFFS,
    _trace_step,
    apply_targeted_discriminant_evidence,
    list_role_contracts,
    plan_targeted_retrieval_followup,
)
from digital_twin.features.diagnosis.domain import (
    EvidenceLedgerEntry,
    Hypothesis,
    RawDiagnosisProposal,
    Recommendation,
)
from digital_twin.features.investigations.worker import (
    DeterministicDiagnosisOutput,
    PinnedDiagnosticContext,
)
from digital_twin.features.knowledge.domain import RetrievalQuery
from digital_twin.features.simulation.bearing import (
    BearingDegradationScenarioConfig,
    BearingDegradationScenarioGenerator,
)
from digital_twin.features.simulation.classroom import CHANNELS, DURATION, START, scenario_generators
from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
)
from digital_twin.features.simulation.imbalance import (
    RotorImbalanceScenarioConfig,
    RotorImbalanceScenarioGenerator,
)
from digital_twin.features.simulation.malfunction import (
    SensorMalfunctionScenarioConfig,
    SensorMalfunctionScenarioGenerator,
)
from digital_twin.features.simulation.overheating import (
    OverheatingScenarioConfig,
    OverheatingScenarioGenerator,
)
from digital_twin.features.simulation.overload import (
    MechanicalOverloadScenarioConfig,
    MechanicalOverloadScenarioGenerator,
)
from digital_twin.features.simulation.replay import ControlledReplayFixture, ReplayReading
from digital_twin.features.simulation.stall import (
    MotorStallScenarioConfig,
    MotorStallScenarioGenerator,
)


class IdempotencyConflictError(ValueError):
    """Raised when a simulation idempotency key is reused with different parameters."""


def _build_simulation_request_identity(
    *,
    machine_id: str,
    scenario: str,
    requested_run_id: Optional[str],
    seed: int,
    duration_seconds: float,
    reporting_interval_seconds: float,
) -> Tuple[Tuple[str, str], ...]:
    clean_run_id = (requested_run_id or "").strip()
    return (
        ("duration_seconds", f"{float(duration_seconds):.6f}"),
        ("machine_id", str(machine_id).strip()),
        ("reporting_interval_seconds", f"{float(reporting_interval_seconds):.6f}"),
        ("requested_run_id", clean_run_id),
        ("scenario", str(scenario).strip().lower()),
        ("seed", str(int(seed))),
    )

MODEL = "Qwen2.5-1.5B-Instruct · Q4_K_M"
MODEL_ENDPOINT = "http://127.0.0.1:18441/v1/chat/completions"
MACHINE = "machine-lathe-01"
TENANT = "org_motor_corp"
SESSION = "token-admin-motorcorp"
SCOPE = "classroom-replay"

# Legacy fallback passages used ONLY by standalone unit tests (run_roles without app).
PASSAGES = [
    (
        "Drive current and speed",
        "A stopped spindle drawing elevated current warrants review of the drive load and speed signal. Increased current with continued rotation can indicate excess load.",
        ("current", "rpm"),
    ),
    (
        "Vibration and bearing evidence",
        "Overall vibration can flag a change. Separating rotor imbalance from bearing wear requires additional frequency or inspection evidence.",
        ("vibration",),
    ),
    (
        "Missing measurements",
        "Check capture times and sensor continuity before interpreting a gap as a change in machine condition.",
        ("missing",),
    ),
]

ALL_TELEMETRY_CHANNELS: Tuple[str, ...] = ("rpm", "temperature", "vibration", "current", "pressure")

CHECKS = {
    "Review cooling and load records": "Compare temperature, speed, and current with the healthy reference before assigning a thermal cause.",
    "Review drive load and speed records": "Check whether elevated current coincides with falling or zero measured speed.",
    "Request a vibration spectrum": "Overall vibration alone cannot distinguish bearing wear from rotor imbalance.",
    "Check sensor reporting times": "Identify missing readings and verify sensor continuity before interpreting the gap.",
    "Inspect unloader valve and seals": "Check discharge manifold gauge, unloader valve seating, and shaft seal leakage.",
    "Continue monitoring": "Collect another complete window and compare it with the reviewed healthy reference.",
}

SCENARIO_SPECS: Dict[str, Dict[str, Any]] = {
    "normal": {
        "id": "normal",
        "label": "Healthy operation",
        "fault_code": "HEALTHY",
        "required_channels": ("temperature",),
        "primary_channel": "temperature",
        "summary": "Nominal operating behavior across all connected channels.",
    },
    "heat": {
        "id": "heat",
        "label": "Overheating fault",
        "fault_code": "FLT-001",
        "required_channels": ("temperature",),
        "primary_channel": "temperature",
        "summary": "Housing thermal rise while speed, vibration, and supply current remain nominal.",
    },
    "load": {
        "id": "load",
        "label": "Mechanical overload",
        "fault_code": "FLT-002",
        "required_channels": ("current", "temperature"),
        "primary_channel": "temperature",
        "summary": "Elevated supply current with secondary thermal rise and mild speed droop.",
    },
    "imbalance": {
        "id": "imbalance",
        "label": "Rotor imbalance",
        "fault_code": "FLT-003",
        "required_channels": ("vibration",),
        "primary_channel": "vibration",
        "summary": "Steady-speed aggregate RMS vibration rise without spectral decomposition.",
    },
    "bearing": {
        "id": "bearing",
        "label": "Bearing degradation",
        "fault_code": "FLT-004",
        "required_channels": ("vibration",),
        "primary_channel": "vibration",
        "summary": "Progressive aggregate RMS vibration elevation overlapping imbalance in RMS-only monitoring.",
    },
    "dropout": {
        "id": "dropout",
        "label": "Sensor dropout",
        "fault_code": "FLT-005",
        "required_channels": ("temperature",),
        "primary_channel": "temperature",
        "summary": "Intermittent 5-second temperature gap leaving 5/10 samples in the final window.",
    },
    "stall": {
        "id": "stall",
        "label": "Motor stall",
        "fault_code": "FLT-006",
        "required_channels": ("rpm", "current"),
        "primary_channel": "current",
        "summary": "Rotor lock dropping speed to 0 RPM while supply current spikes sharply.",
    },
    "pressure_drop": {
        "id": "pressure_drop",
        "label": "Discharge pressure drop / seal leak",
        "fault_code": "FLT-007",
        "required_channels": ("pressure", "rpm"),
        "primary_channel": "pressure",
        "summary": "Manifold discharge pressure drops below 6.0 bar under nominal rotational speed.",
    },
}

_OPTION_TO_CAUSE: Dict[str, str] = {
    "Possible overheating": "overheating",
    "Possible mechanical overload": "mechanical_overload",
    "Possible motor stall": "motor_stall",
    "Sensor dropout": "sensor_malfunction",
    "Possible discharge pressure loss": "pressure_drop",
    "No fault indicated by these checks": "healthy_nominal",
    "Insufficient evidence to identify a cause": "unresolved",
}


def describe_scenarios_for_channels(permitted_channels: Sequence[str]) -> List[Dict[str, Any]]:
    """Return all demo scenarios annotated with asset channel compatibility and explanations."""
    ch_set = {c.lower() for c in permitted_channels}
    out: List[Dict[str, Any]] = []
    for sid in ("normal", "heat", "load", "imbalance", "bearing", "dropout", "stall", "pressure_drop"):
        spec = SCENARIO_SPECS[sid]
        missing = [c for c in spec["required_channels"] if c not in ch_set]
        supported = len(missing) == 0
        reason: Optional[str] = None
        if not supported:
            joined = ", ".join(missing)
            avail = ", ".join(sorted(ch_set)) or "none"
            reason = (
                f"Unavailable on this asset: {spec['label']} requires {joined} channel(s), "
                f"but connected telemetry only permits [{avail}]."
            )
        out.append(
            {
                "id": sid,
                "label": spec["label"],
                "fault_code": spec["fault_code"],
                "required_channels": list(spec["required_channels"]),
                "supported": supported,
                "unavailable_reason": reason,
                "summary": spec["summary"],
            }
        )
    return out


def model_choice(task, evidence, options, references):
    """Constrained schema choice over local Qwen llama.cpp server (never receives answers)."""
    variants = []
    for option in options:
        keys = [key for key in references[option] if key in evidence]
        if not keys:
            continue
        variants.append(
            {
                "type": "object",
                "properties": {
                    "choice": {"type": "string", "enum": [option]},
                    "evidence": {"type": "string", "enum": keys},
                },
                "required": ["choice", "evidence"],
                "additionalProperties": False,
            }
        )
    schema = {"anyOf": variants}
    payload = {
        "model": "qwen-college",
        "temperature": 0,
        "seed": 42,
        "max_tokens": 160,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You assist an engineer reviewing a synthetic motor replay. "
                    "Select one supported option and its strongest evidence ID. "
                    "Compare the window with its starting reference. "
                    "A possible cause needs human verification."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({"task": task, "evidence": evidence, "options": options}),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "role_output", "schema": schema},
        },
    }
    req = Request(
        MODEL_ENDPOINT,
        json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=90) as response:
        reply = json.load(response)
    if reply.get("model") != "qwen-college":
        raise ValueError("Unexpected model")
    result = json.loads(reply["choices"][0]["message"]["content"])
    if (
        result["choice"] not in options
        or result["evidence"] not in references[result["choice"]]
        or result["evidence"] not in evidence
    ):
        raise ValueError("Invalid model response")
    return result


def _collect_signal_assessment(
    *,
    groups: Dict[str, List[Any]],
    initial: Dict[str, Optional[float]],
    permitted_channels: Tuple[str, ...],
    threshold: Any,
    baseline: Any,
    score: Any,
    expected_per_channel: int = 10,
) -> Dict[str, Any]:
    """Assemble unbiased signal-only ledger, options, checks, and references (shared path)."""
    ledger: Dict[str, str] = {}
    channel_metrics: Dict[str, Dict[str, Any]] = {}

    for channel in permitted_channels:
        group = groups.get(channel, [])
        if group:
            med_val = median([obs.value for obs in group])
            init_val = initial.get(channel)
            unit = group[0].unit
            init_str = f"{init_val:.2f} {unit}" if init_val is not None else "unavailable"
            ledger[channel] = (
                f"{len(group)}/{expected_per_channel} samples; start-of-run reference {init_str}; "
                f"window median {med_val:.2f} {unit}; latest {group[-1].value} {unit}."
            )
            channel_metrics[channel] = {
                "sample_count": len(group),
                "expected_samples": expected_per_channel,
                "unit": unit,
                "initial_median": round(init_val, 3) if init_val is not None else None,
                "window_median": round(med_val, 3),
                "latest_value": round(float(group[-1].value), 3),
            }
        else:
            ledger[channel] = f"0/{expected_per_channel} samples. No measurement available."
            channel_metrics[channel] = {
                "sample_count": 0,
                "expected_samples": expected_per_channel,
                "unit": "",
                "initial_median": initial.get(channel),
                "window_median": None,
                "latest_value": None,
            }

    if "temperature" in permitted_channels:
        rule_txt = f"Fixed 75 °C rule: {threshold.status}." if threshold is not None else "Fixed 75 °C rule: unscored."
        if baseline is not None:
            score_txt = f"{score.score:.2f}" if (score is not None and score.score is not None) else "unscored (insufficient evidence)"
            base_txt = f"Healthy baseline {baseline.median:.2f} °C ({baseline.baseline_id} v{baseline.version}). Robust deviation: {score_txt}."
        else:
            base_txt = "No approved temperature baseline configured for this machine; evaluated via fixed 75 °C rule and start-of-run reference."
        ledger["thermal_check"] = f"{rule_txt} {base_txt}"
    else:
        ledger["thermal_check"] = "Temperature telemetry not connected on this asset."

    def mid(chan: str) -> Optional[float]:
        grp = groups.get(chan, [])
        return median([o.value for o in grp]) if grp else None

    options: List[str] = []
    checks: List[str] = []
    symptoms: List[str] = []
    flagged_signals: List[str] = []

    if any(len(groups.get(ch, [])) < expected_per_channel for ch in permitted_channels):
        options.append("Sensor dropout")
        checks.append("Check sensor reporting times")
        symptoms.extend(["missing", "dropout", "continuity", "gap"])
        flagged_signals.append("sample_dropout")

    med_curr = mid("current")
    init_curr = initial.get("current")
    med_rpm = mid("rpm")
    if med_curr is not None and init_curr is not None and med_curr > init_curr * 1.25:
        if med_rpm is not None and med_rpm == 0:
            options.append("Possible motor stall")
            flagged_signals.append("motor_stall_signature")
            symptoms.extend(["stall", "zero", "locked"])
        else:
            options.append("Possible mechanical overload")
            flagged_signals.append("current_overload_signature")
            symptoms.extend(["overload", "torque"])
        checks.append("Review drive load and speed records")
        symptoms.extend(["current", "rpm"])

    med_vib = mid("vibration")
    if med_vib is not None and med_vib >= 4.5:
        options.append("Elevated vibration; cause unresolved")
        checks.append("Request a vibration spectrum")
        symptoms.extend(["vibration", "bearing", "imbalance", "rotor", "seal"])
        flagged_signals.append("vibration_rms_elevated")

    temp_is_alert = bool(threshold is not None and threshold.is_alert)
    if temp_is_alert:
        options.append("Possible overheating")
        checks.append("Review cooling and load records")
        symptoms.extend(["overheating", "temperature", "cooling", "airflow"])
        flagged_signals.append("temperature_above_threshold")

    med_press = mid("pressure")
    if med_press is not None and med_press < 6.0:
        options.append("Possible discharge pressure loss")
        checks.append("Inspect unloader valve and seals")
        symptoms.extend(["pressure", "bar", "unloader", "seal", "manifold"])
        flagged_signals.append("pressure_below_nominal")

    if not options:
        options.append("No fault indicated by these checks")
    options.append("Insufficient evidence to identify a cause")
    checks.append("Continue monitoring")

    # References map ONLY to actually available channel keys
    present_channels = [ch for ch in permitted_channels]
    dropout_channels = [ch for ch in permitted_channels if len(groups.get(ch, [])) < expected_per_channel]
    references: Dict[str, List[str]] = {
        "Sensor dropout": dropout_channels or present_channels[:1],
        "Possible motor stall": [c for c in ("rpm", "current") if c in present_channels],
        "Possible mechanical overload": [c for c in ("current", "rpm") if c in present_channels],
        "Elevated vibration; cause unresolved": [c for c in ("vibration",) if c in present_channels],
        "Possible overheating": [c for c in ("temperature", "thermal_check") if c in ledger],
        "Possible discharge pressure loss": [c for c in ("pressure", "rpm") if c in present_channels],
        "No fault indicated by these checks": [k for k in ("thermal_check", *present_channels) if k in ledger],
        "Insufficient evidence to identify a cause": list(present_channels),
        "Review cooling and load records": [k for k in ("thermal_check", "temperature") if k in ledger],
        "Review drive load and speed records": [k for k in ("current", "rpm", "temperature") if k in ledger],
        "Request a vibration spectrum": [c for c in ("vibration",) if c in present_channels],
        "Inspect unloader valve and seals": [c for c in ("pressure", "vibration", "rpm") if c in present_channels],
        "Check sensor reporting times": dropout_channels or present_channels[:1],
        "Continue monitoring": list(present_channels),
    }

    return {
        "ledger": ledger,
        "channel_metrics": channel_metrics,
        "options": options,
        "checks": checks,
        "symptoms": list(dict.fromkeys(symptoms or list(permitted_channels))),
        "references": references,
        "flagged_signals": flagged_signals,
        "mid": mid,
    }


@dataclass(frozen=True)
class LiveModelDiagnosisOutput(DeterministicDiagnosisOutput):
    """Diagnostic executor result carrying live Qwen proposal & role ledger."""

    raw_proposal: Optional[RawDiagnosisProposal] = None
    updated_context: Optional[PinnedDiagnosticContext] = None


class _QwenSimulationExecutor:
    """InvestigationWorker executor that invokes local Qwen separately for Diagnosis and Recommendation."""

    model_version = MODEL
    prompt_version = "classroom-roles-v2"
    retrieval_config_version = "v1.0-scoped"

    def __init__(
        self,
        app: Any,
        *,
        permitted_channels: Tuple[str, ...],
        initial_refs: Dict[str, Optional[float]],
        threshold_result: Any,
        model_fn: Callable[..., Dict[str, str]],
        trace_out: Dict[str, Any],
    ) -> None:
        self._app = app
        self._permitted_channels = permitted_channels
        self._initial_refs = initial_refs
        self._threshold_result = threshold_result
        self._model_fn = model_fn
        self._trace_out = trace_out

    def __call__(self, context: PinnedDiagnosticContext) -> LiveModelDiagnosisOutput:
        all_obs = list(context.pinned_observations) + list(context.companion_observations)
        groups: Dict[str, List[Any]] = defaultdict(list)
        for obs in all_obs:
            groups[obs.channel.lower()].append(obs)
        for ch in groups:
            groups[ch].sort(key=lambda o: o.observed_at)

        assess = _collect_signal_assessment(
            groups=groups,
            initial=self._initial_refs,
            permitted_channels=self._permitted_channels,
            threshold=self._threshold_result,
            baseline=context.baseline,
            score=context.temperature_score,
        )
        ledger_dict: Dict[str, str] = dict(assess["ledger"])
        options: List[str] = assess["options"]
        checks: List[str] = assess["checks"]
        references: Dict[str, List[str]] = assess["references"]

        # Build the canonical EvidenceLedgerEntry list matching Worker's validation step
        canonical_ledger = self._app.diagnosis.build_evidence_ledger(
            context, admitted_shared_cases=context.admitted_shared_cases
        )
        obs_by_chan_ev: Dict[str, str] = {}
        for entry in canonical_ledger:
            if entry.source_type == "observation":
                chan = entry.excerpt.split("=", 1)[0].strip().lower()
                if chan not in obs_by_chan_ev:
                    obs_by_chan_ev[chan] = entry.evidence_id
        anom_ev_id = next((e.evidence_id for e in canonical_ledger if e.source_type == "anomaly"), None)

        sources: Dict[str, str] = {}
        citations: Dict[str, Dict[str, Any]] = {}
        doc_key_to_entry: Dict[str, EvidenceLedgerEntry] = {}

        for index, pas in enumerate(context.retrieved_passages, 1):
            key = f"manual_{index}"
            ledger_dict[key] = pas.passage.text
            sources[key] = f"{pas.document_title} (v{pas.document_revision}) · {pas.passage.section_locator} · {pas.passage.heading}"
            matching_entry = next(
                (e for e in canonical_ledger if e.source_ref == pas.evidence_id), None
            )
            if matching_entry:
                doc_key_to_entry[key] = matching_entry
            citations[key] = {
                "key": key,
                "evidence_id": pas.evidence_id,
                "ledger_id": matching_entry.evidence_id if matching_entry else None,
                "revision_id": pas.passage.revision_id,
                "document_title": pas.document_title,
                "document_revision": pas.document_revision,
                "source_type": pas.source_type,
                "heading": pas.passage.heading,
                "section_locator": pas.passage.section_locator,
                "text": pas.passage.text,
                "retrieval_reason": getattr(pas, "retrieval_reason", ""),
            }
            for action in checks:
                if set(pas.passage.channel_tags).intersection(references[action]):
                    references[action].append(key)

        missing_evidence_notes: List[str] = []
        unavailable_channels = [ch for ch in ALL_TELEMETRY_CHANNELS if ch not in self._permitted_channels]
        for u_ch in unavailable_channels:
            missing_evidence_notes.append(f"Channel '{u_ch}' is not equipped on this machine.")
        if not context.retrieved_passages:
            missing_evidence_notes.append(
                "No approved manual or SOP matched this machine and symptom profile."
            )
        if context.baseline is None and "temperature" in self._permitted_channels:
            missing_evidence_notes.append(
                "No approved temperature baseline is configured for this asset; relied on fixed 75 °C threshold and start-of-run reference."
            )

        diag_task = (
            "Choose the best provisional description. A rising current alongside reduced speed suggests overload; "
            "zero speed under large current suggests stall. Falling discharge pressure under nominal speed suggests pressure loss. "
            "Missing samples support dropout. High vibration alone supports an unresolved vibration finding. "
            "Stable complete readings support no fault indicated."
        )
        rec_task = "Select the most relevant check for the hypothesis. Cite a relevant document or a measurement."

        self._trace_out["ledger_dict"] = dict(ledger_dict)
        self._trace_out["sources"] = sources
        self._trace_out["citations"] = citations
        self._trace_out["channel_metrics"] = assess["channel_metrics"]
        self._trace_out["flagged_signals"] = assess["flagged_signals"]
        self._trace_out["missing_evidence_notes"] = list(missing_evidence_notes)
        self._trace_out["canonical_ledger"] = canonical_ledger
        self._trace_out["retrieved_passages"] = context.retrieved_passages

        trace: List[Dict[str, Any]] = [
            _trace_step(
                1,
                "monitoring",
                "deterministic",
                received=f"Window {context.job.evidence_snapshot.start_time}..{context.job.evidence_snapshot.end_time}",
                action=f"Aggregated {len(all_obs)} valid {context.job.evidence_snapshot.source_provenance or 'simulated'} readings.",
                passed_onward=f"Permitted channels={list(self._permitted_channels)}, unavailable={unavailable_channels}",
                handoff_to="anomaly_detection",
            ),
            _trace_step(
                2,
                "anomaly_detection",
                "deterministic",
                received=f"Metrics across {list(self._permitted_channels)}",
                action=f"Flagged signals={assess['flagged_signals'] or ['nominal']}",
                passed_onward=ledger_dict.get("thermal_check", ""),
                handoff_to="knowledge_retrieval",
            ),
            _trace_step(
                3,
                "knowledge_retrieval",
                "deterministic_rag",
                received=f"Machine={context.job.machine_id}, symptoms={assess['symptoms'][:5]}",
                action=f"Pass-1 retrieved {len(context.retrieved_passages)} machine-scoped approved passage(s).",
                passed_onward=f"{len(context.retrieved_passages)} passage(s) with citation locators",
                handoff_to="root_cause_analysis",
            ),
        ]

        # Separate Qwen Call #1: Diagnosis
        diag_res = self._model_fn(diag_task, ledger_dict, options, references)
        self._trace_out["diagnosis_call"] = {
            "call_number": 1,
            "role": "diagnosis",
            "task": diag_task,
            "options": list(options),
            "result": diag_res,
            "citation": citations.get(diag_res["evidence"]),
        }

        mid = assess["mid"]
        med_temp = mid("temperature")
        choice = diag_res["choice"]

        def _map_key_to_ledger_id(key: str) -> Optional[str]:
            if key in doc_key_to_entry:
                return doc_key_to_entry[key].evidence_id
            if key == "thermal_check" and anom_ev_id:
                return anom_ev_id
            if key in obs_by_chan_ev:
                return obs_by_chan_ev[key]
            return next((e.evidence_id for e in canonical_ledger if e.source_type == "observation"), None)

        diag_ev_id = _map_key_to_ledger_id(diag_res["evidence"])
        all_doc_ev_ids = [e.evidence_id for e in canonical_ledger if e.source_type == "document_passage"]
        sup_diag_ids = tuple(
            dict.fromkeys([eid for eid in (diag_ev_id, anom_ev_id, *all_doc_ev_ids, *obs_by_chan_ev.values()) if eid])
        )[:4]

        hypotheses_list: List[Hypothesis] = []
        missing_measurements: List[str] = list(unavailable_channels)
        limitations_list = list(context.limitations) + list(missing_evidence_notes)

        if choice == "Elevated vibration; cause unresolved":
            if "bearing_spectral_feature" not in missing_measurements:
                missing_measurements.append("bearing_spectral_feature")
            lead_cause = "bearing_degradation" if (med_temp is not None and med_temp >= 67.5) else "rotor_imbalance"
            alt_cause = "rotor_imbalance" if lead_cause == "bearing_degradation" else "bearing_degradation"
            unc_level = "high"
            unc_reason = (
                "Aggregate RMS radial vibration is elevated, but bearing-specific frequency/spectral features "
                "are unavailable; both rotor imbalance and bearing degradation remain plausible."
            )
            hypotheses_list.append(
                Hypothesis(
                    hypothesis_id="hyp-1",
                    rank=1,
                    suspected_cause=lead_cause,
                    rationale=(
                        f"{choice}: {ledger_dict.get('vibration', '')} "
                        f"Selected primary evidence '{diag_res['evidence']}'."
                    ),
                    supporting_evidence_ids=sup_diag_ids,
                    missing_measurements=tuple(missing_measurements),
                    uncertainty=unc_level,
                    uncertainty_reason=unc_reason,
                )
            )
            hypotheses_list.append(
                Hypothesis(
                    hypothesis_id="hyp-2",
                    rank=2,
                    suspected_cause=alt_cause,
                    rationale=(
                        f"Competing mechanical fault ({alt_cause.replace('_', ' ')}) yields overlapping RMS vibration."
                    ),
                    supporting_evidence_ids=sup_diag_ids[:2],
                    missing_measurements=tuple(missing_measurements),
                    uncertainty="high",
                    uncertainty_reason="Spectrum or physical teardown required to disambiguate.",
                )
            )
            primary_cause = lead_cause
        else:
            primary_cause = _OPTION_TO_CAUSE.get(choice, "unresolved")
            if primary_cause == "unresolved":
                unc_level = "unresolved"
                unc_reason = "Insufficient distinct evidence in the pinned window to assign a root cause."
            elif not context.retrieved_passages or unavailable_channels:
                unc_level = "moderate"
                unc_reason = (
                    "Supported by telemetry signals, with moderate uncertainty because "
                    + (
                        "no approved manual matched"
                        if not context.retrieved_passages
                        else f"channel(s) {', '.join(unavailable_channels)} are unavailable on this asset"
                    )
                    + "."
                )
            else:
                unc_level = "moderate"
                unc_reason = f"Supported by telemetry observations and approved manual citation ({diag_res['evidence']})."

            hypotheses_list.append(
                Hypothesis(
                    hypothesis_id="hyp-1",
                    rank=1,
                    suspected_cause=primary_cause,
                    rationale=f"{choice}. Primary cited evidence: {diag_res['evidence']} ({sources.get(diag_res['evidence'], diag_res['evidence'])}).",
                    supporting_evidence_ids=sup_diag_ids,
                    missing_measurements=tuple(missing_measurements),
                    uncertainty=unc_level,
                    uncertainty_reason=unc_reason,
                )
            )

        eff_context = context
        handoff_count = 0
        stop_reason = "resolved_on_initial_pass"
        draft_proposal = RawDiagnosisProposal(
            hypotheses=tuple(hypotheses_list),
            recommendations=(),
            limitations=tuple(dict.fromkeys(limitations_list)),
            model_version=self.model_version,
            prompt_version=self.prompt_version,
            model_is_substitute=False,
        )
        followup = plan_targeted_retrieval_followup(
            proposal=draft_proposal,
            observed_channels=self._permitted_channels,
            passages_count=len(context.retrieved_passages),
            local_cases_count=len(context.retrieved_local_cases),
        )
        if followup is not None and handoff_count < MAX_AGENT_HANDOFFS and hasattr(self._app, "knowledge"):
            handoff_count += 1
            trace.append(
                _trace_step(
                    4,
                    "root_cause_analysis",
                    "llm_or_constrained_reasoner",
                    received=f"Qwen Call #1 over {len(canonical_ledger)} ledger entries",
                    action=(
                        f"Selected '{choice}' (uncertainty={hypotheses_list[0].uncertainty}). "
                        f"Handoff ({handoff_count}/{MAX_AGENT_HANDOFFS}) requested: {followup['reason']}"
                    ),
                    passed_onward=f"Targeted search={list(followup['symptoms'][:5])}",
                    handoff_to="knowledge_retrieval",
                )
            )
            handoff_count += 1
            factory_ids = ()
            if hasattr(self._app, "assets"):
                factory_ids = tuple(
                    self._app.assets.get_factory_ids_for_machine(
                        context.job.machine_id, tenant_id=context.job.tenant_id
                    )
                )
            ret2 = self._app.knowledge.retrieve_for_incident(
                RetrievalQuery(
                    tenant_id=context.job.tenant_id,
                    machine_id=context.job.machine_id,
                    target_incident_id=context.job.job_id,
                    observed_channels=self._permitted_channels,
                    symptoms=tuple(followup["symptoms"]),
                    equipment_tags=(context.job.machine_id, "motor"),
                    factory_ids=factory_ids,
                    max_passages=4,
                    max_local_cases=3,
                )
            )
            seen_p_ids = {p.passage.passage_id for p in context.retrieved_passages}
            seen_c_ids = {(c.case.case_id, c.case.version) for c in context.retrieved_local_cases}
            new_p = [p for p in ret2.passages if p.passage.passage_id not in seen_p_ids]
            new_c = [c for c in ret2.local_cases if (c.case.case_id, c.case.version) not in seen_c_ids]
            merged_p = tuple(list(context.retrieved_passages) + new_p)
            merged_c = tuple(list(context.retrieved_local_cases) + new_c)
            eff_context = PinnedDiagnosticContext(
                job=context.job,
                attempt=context.attempt,
                pinned_observations=context.pinned_observations,
                profile=context.profile,
                baseline=context.baseline,
                temperature_summary=context.temperature_summary,
                temperature_score=context.temperature_score,
                retrieved_passages=merged_p,
                retrieved_local_cases=merged_c,
                companion_observations=context.companion_observations,
                admitted_shared_cases=context.admitted_shared_cases,
                external_assessment=context.external_assessment,
                limitations=context.limitations,
            )
            canonical_ledger = self._app.diagnosis.build_evidence_ledger(
                eff_context, admitted_shared_cases=eff_context.admitted_shared_cases
            )
            for idx_p, pas in enumerate(eff_context.retrieved_passages, 1):
                key = f"manual_{idx_p}"
                ledger_dict[key] = pas.passage.text
                sources[key] = f"{pas.document_title} (v{pas.document_revision}) · {pas.passage.section_locator} · {pas.passage.heading}"
                matching_entry = next(
                    (e for e in canonical_ledger if e.source_ref == pas.evidence_id), None
                )
                if matching_entry:
                    doc_key_to_entry[key] = matching_entry
                citations[key] = {
                    "key": key,
                    "evidence_id": pas.evidence_id,
                    "ledger_id": matching_entry.evidence_id if matching_entry else None,
                    "revision_id": pas.passage.revision_id,
                    "document_title": pas.document_title,
                    "document_revision": pas.document_revision,
                    "source_type": pas.source_type,
                    "heading": pas.passage.heading,
                    "section_locator": pas.passage.section_locator,
                    "text": pas.passage.text,
                    "retrieval_reason": getattr(pas, "retrieval_reason", ""),
                }
                for action in checks:
                    if key not in references[action] and set(pas.passage.channel_tags).intersection(references[action]):
                        references[action].append(key)
            self._trace_out["ledger_dict"] = dict(ledger_dict)
            self._trace_out["sources"] = sources
            self._trace_out["citations"] = citations
            self._trace_out["canonical_ledger"] = canonical_ledger
            self._trace_out["retrieved_passages"] = eff_context.retrieved_passages

            trace.append(
                _trace_step(
                    5,
                    "knowledge_retrieval",
                    "deterministic_rag",
                    received=f"Targeted followup ({followup['focus']})",
                    action=f"Pass-2 discovered {len(new_p)} additional passage(s) and {len(new_c)} local case(s).",
                    passed_onward=f"{len(merged_p)} total passages",
                    handoff_to="root_cause_analysis",
                )
            )
            draft_proposal, stop_reason = apply_targeted_discriminant_evidence(
                proposal=draft_proposal,
                passages=merged_p,
                local_cases=merged_c,
                shared_cases=eff_context.admitted_shared_cases,
                ledger=canonical_ledger,
            )
            if stop_reason == "resolved_on_initial_pass" and (new_p or new_c):
                stop_reason = "enriched_via_targeted_retrieval"
            hypotheses_list = list(draft_proposal.hypotheses)
            if hypotheses_list:
                primary_cause = hypotheses_list[0].suspected_cause
            limitations_list = list(dict.fromkeys(list(limitations_list) + list(draft_proposal.limitations)))
            trace.append(
                _trace_step(
                    6,
                    "root_cause_analysis",
                    "llm_or_constrained_reasoner",
                    received=f"Refined Pass-2 evidence ledger ({len(canonical_ledger)} entries)",
                    action=f"Finalized '{primary_cause}' (uncertainty={hypotheses_list[0].uncertainty if hypotheses_list else 'unresolved'}; stop_reason={stop_reason}).",
                    passed_onward=f"Leading={primary_cause}, stop_reason={stop_reason}",
                    handoff_to="recommendation",
                )
            )
        else:
            trace.append(
                _trace_step(
                    4,
                    "root_cause_analysis",
                    "llm_or_constrained_reasoner",
                    received=f"Qwen Call #1 over {len(canonical_ledger)} ledger entries",
                    action=f"Selected '{choice}' ({primary_cause}) without requiring extra handoff.",
                    passed_onward=f"Leading={primary_cause}, uncertainty={hypotheses_list[0].uncertainty}",
                    handoff_to="recommendation",
                )
            )

        # Separate Qwen Call #2: Recommendation
        rec_evidence_input = {**ledger_dict, "hypothesis": diag_res["choice"]}
        rec_res = self._model_fn(rec_task, rec_evidence_input, checks, references)
        rec_purpose = CHECKS.get(rec_res["choice"], "Verify asset subsystem before maintenance action.")
        self._trace_out["recommendation_call"] = {
            "call_number": 2,
            "role": "recommendation",
            "task": rec_task,
            "checks": list(checks),
            "result": {**rec_res, "purpose": rec_purpose},
            "citation": citations.get(rec_res["evidence"]),
        }

        rec_ev_id = _map_key_to_ledger_id(rec_res["evidence"])
        all_doc_ev_ids = [e.evidence_id for e in canonical_ledger if e.source_type == "document_passage"]
        sup_rec_ids = tuple(
            dict.fromkeys([eid for eid in (rec_ev_id, *all_doc_ev_ids, diag_ev_id) if eid])
        )[:3]

        rec_obj = (
            draft_proposal.recommendations[0]
            if stop_reason in ("conflicting_evidence_abstention", "resolved_via_targeted_retrieval")
            and draft_proposal.recommendations
            else Recommendation(
                recommendation_id="rec-1",
                action=rec_res["choice"],
                purpose=rec_purpose,
                priority="immediate" if primary_cause in ("motor_stall", "overheating", "mechanical_overload") else "scheduled",
                supporting_evidence_ids=sup_rec_ids,
            )
        )
        trace.append(
            _trace_step(
                len(trace) + 1,
                "recommendation",
                "llm_or_advisory_rule",
                received=f"Qwen Call #2 cited {rec_res['evidence']}",
                action=f"Generated cited advisory action (human-review gated): {rec_obj.action}",
                passed_onward=rec_obj.action,
                handoff_to="report_and_chat",
            )
        )
        trace.append(
            _trace_step(
                len(trace) + 1,
                "report_and_chat",
                "grounded_synthesis",
                received="Validated diagnosis, citations, and bounded multi-agent trace",
                action="Packaged run record for engineer review, grounded chat, and report export.",
                passed_onward="Ready for engineer decision",
                handoff_to="engineer_decision",
            )
        )
        self._trace_out["agent_trace"] = list(trace)
        self._trace_out["stop_reason"] = stop_reason
        self._trace_out["handoff_count"] = handoff_count

        proposal = RawDiagnosisProposal(
            hypotheses=tuple(hypotheses_list),
            recommendations=(rec_obj,),
            limitations=tuple(dict.fromkeys(limitations_list)),
            model_version=self.model_version,
            prompt_version=self.prompt_version,
            model_is_substitute=False,
            agent_trace=tuple(trace),
            stop_reason=stop_reason,
        )

        # Map output.evidence_refs_used to source_refs matching InvestigationWorker expectations
        ev_to_src = {e.evidence_id: e.source_ref for e in canonical_ledger}
        used_source_refs = tuple(
            dict.fromkeys(ev_to_src[eid] for eid in (sup_diag_ids + rec_obj.supporting_evidence_ids) if eid in ev_to_src)
        )

        return LiveModelDiagnosisOutput(
            suspected_cause=primary_cause,
            summary=f"{choice}. Recommended check: {rec_obj.action}.",
            uncertainty=hypotheses_list[0].uncertainty,
            uncertainty_reason=hypotheses_list[0].uncertainty_reason,
            evidence_refs_used=used_source_refs,
            limitations=tuple(dict.fromkeys(limitations_list)),
            model_is_substitute=False,
            raw_proposal=proposal,
            updated_context=eff_context,
        )


def _generate_machine_stream(
    *,
    scenario: str,
    start_time: str,
    source_id: str,
    machine_id: str,
    permitted_channels: Tuple[str, ...],
    base_rpm: float,
    base_temp: float,
    base_vib: float,
    base_curr: float,
    base_press: float = 6.9,
    seed: int = 42,
    duration_seconds: float = float(DURATION),
    reporting_interval_seconds: float = 1.0,
) -> List[ReplayReading]:
    """Generate deterministic scenario stream calibrated to machine baseline and filtered by permitted channels."""
    duration = float(duration_seconds)
    interval = float(reporting_interval_seconds)
    onset = 10.0 if duration >= 15.0 else round(duration * 0.4, 2)

    if scenario in ("normal", "pressure_drop"):
        gen_out = HealthyMotorGenerator(
            HealthyGeneratorConfig(
                start_time=start_time,
                duration_seconds=duration,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    elif scenario == "heat":
        rise = max(25.0, 86.0 - base_temp)
        gen_out = OverheatingScenarioGenerator(
            OverheatingScenarioConfig(
                start_time=start_time,
                duration_seconds=duration,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset,
                temperature_rise=rise,
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    elif scenario == "load":
        gen_out = MechanicalOverloadScenarioGenerator(
            MechanicalOverloadScenarioConfig(
                start_time=start_time,
                duration_seconds=duration,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset,
                current_rise=max(4.5, round(base_curr * 0.55, 2)),
                temperature_rise=max(18.0, 81.0 - base_temp),
                rpm_drop=min(120.0, round(base_rpm * 0.06, 1)),
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    elif scenario == "imbalance":
        vib_rise = max(4.2, round(7.4 - base_vib, 2))
        gen_out = RotorImbalanceScenarioGenerator(
            RotorImbalanceScenarioConfig(
                start_time=start_time,
                duration_seconds=duration,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset,
                vibration_rise=vib_rise,
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    elif scenario == "bearing":
        vib_rise = max(4.2, round(7.4 - base_vib, 2))
        gen_out = BearingDegradationScenarioGenerator(
            BearingDegradationScenarioConfig(
                start_time=start_time,
                duration_seconds=duration,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset,
                vibration_rise=vib_rise,
                temperature_rise=0.0,
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    elif scenario == "dropout":
        drop_ch = "temperature" if "temperature" in permitted_channels else permitted_channels[0]
        gen_out = SensorMalfunctionScenarioGenerator(
            SensorMalfunctionScenarioConfig(
                start_time=start_time,
                duration_seconds=duration,
                dropout_channel=drop_ch,
                dropout_start_seconds=10.0,
                dropout_end_seconds=15.0,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    elif scenario == "stall":
        gen_out = MotorStallScenarioGenerator(
            MotorStallScenarioConfig(
                start_time=start_time,
                duration_seconds=duration,
                reporting_interval_seconds=interval,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset,
                stall_current=max(48.0, round(base_curr * 4.5, 1)),
                base_rpm=base_rpm,
                base_temperature=base_temp,
                base_vibration=base_vib,
                base_current=base_curr,
            )
        ).generate()
    else:
        raise ValueError(f"Unknown scenario '{scenario}'")

    stream = gen_out[0] if isinstance(gen_out, tuple) else gen_out
    allowed = {c.lower() for c in permitted_channels}
    filtered = [r for r in stream if r.channel.lower() in allowed]
    if "pressure" in allowed:
        start_dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
        seen_times = sorted({r.observed_at for r in stream})
        for idx, obs_ts in enumerate(seen_times):
            sec = (datetime.fromisoformat(obs_ts.replace("Z", "+00:00")) - start_dt).total_seconds()
            if scenario == "pressure_drop" and sec >= onset:
                p_val = max(4.2, round(base_press - min(2.0, (sec - onset + 1.0) * 0.28), 3))
            else:
                wiggle = ((idx + int(seed)) % 3 - 1) * 0.04
                p_val = round(base_press + wiggle, 3)
            filtered.append(
                ReplayReading(
                    event_id=f"sim-press-{idx + 1}",
                    source_id=source_id,
                    channel="pressure",
                    value=p_val,
                    unit="bar",
                    observed_at=obs_ts,
                    machine_id=machine_id,
                )
            )
    return filtered


def run_authorized_machine_simulation(
    app: Any,
    *,
    machine_id: str,
    scenario: str,
    session_token: str,
    run_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    retry_failed: bool = False,
    seed: int = 42,
    duration_seconds: Optional[float] = None,
    reporting_interval_seconds: float = 1.0,
    model_fn: Optional[Callable[..., Dict[str, str]]] = None,
) -> Optional[Dict[str, Any]]:
    """Run an authorized, isolated simulation for a selected machine and save a real investigation."""
    if not session_token:
        return None
    try:
        session = app.identity.resolve_session(session_token)
    except Exception:
        return None

    machine = app.assets.get_machine(machine_id)
    if machine is None or not app.identity.has_active_membership(session.user_id, machine.tenant_id):
        return None

    if not (
        app.identity.can_review_investigation(session.user_id, machine.tenant_id)
        or app.identity.can_author_knowledge(session.user_id, machine.tenant_id)
    ):
        raise PermissionError("Running simulations and creating investigations requires engineer permissions")

    bindings = app.assets.get_bindings_for_machine(machine.machine_id)
    binding = next((b for b in bindings if b.source_type == "simulated"), None) or (
        bindings[0] if bindings else None
    )
    if binding is None:
        raise ValueError(f"Machine '{machine_id}' has no telemetry source binding for simulation.")

    eff_scenario = (scenario or "").strip().lower()
    if duration_seconds is None:
        eff_duration = float(DURATION)
    else:
        eff_duration = float(duration_seconds)
    eff_interval = float(reporting_interval_seconds)
    if eff_duration <= 0 or eff_interval <= 0:
        raise ValueError("duration_seconds and reporting_interval_seconds must be positive.")

    permitted_channels = tuple(c.lower() for c in binding.permitted_channels)
    scenarios_catalog = describe_scenarios_for_channels(permitted_channels)

    # Resolve factory metadata if machine is mapped on a floor
    factory_ids = app.assets.get_factory_ids_for_machine(machine.machine_id, tenant_id=machine.tenant_id)
    primary_factory_name = ""
    if factory_ids:
        fac = app.assets.get_factory(factory_ids[0])
        if fac:
            primary_factory_name = fac.display_name

    # Compute idempotency key and canonical request identity BEFORE scenario/stream checks
    requested_run_id = (run_id or "").strip() or None
    stable_run_id = requested_run_id or f"run-{uuid.uuid4().hex[:10]}"
    idem_key = (idempotency_key or f"sim-{stable_run_id}").strip()
    incoming_sim_req = _build_simulation_request_identity(
        machine_id=machine.machine_id,
        scenario=eff_scenario,
        requested_run_id=requested_run_id,
        seed=int(seed),
        duration_seconds=eff_duration,
        reporting_interval_seconds=eff_interval,
    )

    existing_job = app.investigations._repo.get_by_idempotency_key(machine.tenant_id, idem_key)
    reused_existing = False
    if existing_job is not None:
        stored_inputs = app.investigations._repo.get_idempotency_request(machine.tenant_id, idem_key)
        stored_sim_req = (
            dict(stored_inputs.simulation_request)
            if (stored_inputs is not None and stored_inputs.simulation_request is not None)
            else None
        )
        if (
            existing_job.machine_id != machine.machine_id
            or stored_sim_req is None
            or stored_sim_req != dict(incoming_sim_req)
        ):
            raise IdempotencyConflictError(
                f"Conflicting idempotency key '{idem_key}': already bound to a different simulation request."
            )
        reused_existing = True
        eff_scenario = stored_sim_req["scenario"]

    scenario = eff_scenario
    if scenario not in SCENARIO_SPECS:
        raise ValueError(f"Unknown simulation scenario '{scenario}'.")
    scenario_meta = next(item for item in scenarios_catalog if item["id"] == scenario)
    if not scenario_meta["supported"]:
        raise ValueError(scenario_meta["unavailable_reason"] or f"Scenario '{scenario}' unavailable.")

    if reused_existing and existing_job is not None:
        run_scope = existing_job.evidence_snapshot.run_scope
        stable_run_id = run_scope[4:] if run_scope.startswith("sim-") else run_scope
        all_scope_obs = sorted(
            [
                o
                for o in app.telemetry.get_observations()
                if o.machine_id == machine.machine_id and o.run_scope == run_scope
            ],
            key=lambda o: (o.observed_at, o.channel),
        )
        start_dt = datetime.fromisoformat(existing_job.evidence_snapshot.start_time.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(existing_job.evidence_snapshot.end_time.replace("Z", "+00:00"))
        win_start = start_dt
        win_end = end_dt
        cutoff = existing_job.evidence_snapshot.cutoff_time
        window = app.build_evidence_window(
            machine_id=machine.machine_id,
            start_time=existing_job.evidence_snapshot.start_time,
            end_time=existing_job.evidence_snapshot.end_time,
            cutoff_time=cutoff,
            session_token=session_token,
            run_scope=run_scope,
            channel=existing_job.evidence_snapshot.channel,
        )
        initial_refs: Dict[str, Optional[float]] = {}
        pre_cutoff_dt = win_start - timedelta(seconds=4)
        for ch in permitted_channels:
            pre_vals = [
                o.value
                for o in all_scope_obs
                if o.channel.lower() == ch
                and datetime.fromisoformat(o.observed_at.replace("Z", "+00:00")) < pre_cutoff_dt
            ]
            initial_refs[ch] = median(pre_vals) if pre_vals else None
        active_baseline = None
        if existing_job.evidence_snapshot.baseline_id and existing_job.evidence_snapshot.baseline_version:
            active_baseline = app.baselines.get_candidate(
                existing_job.evidence_snapshot.baseline_id,
                existing_job.evidence_snapshot.baseline_version,
            )
        temp_threshold = None
        temp_summary = None
        temp_score = None
        if "temperature" in permitted_channels:
            temp_win = app.build_evidence_window(
                machine_id=machine.machine_id,
                start_time=existing_job.evidence_snapshot.start_time,
                end_time=existing_job.evidence_snapshot.end_time,
                cutoff_time=cutoff,
                session_token=session_token,
                run_scope=run_scope,
                channel="temperature",
            )
            temp_summary = app.extract_temperature_features(temp_win, session_token=session_token)
            temp_threshold = app.evaluate_temperature_threshold(
                temp_win, TemperatureThresholdRule(threshold_celsius=75.0), session_token=session_token
            )
            if active_baseline is not None and temp_summary is not None:
                temp_score = app.score_temperature_window(
                    temp_summary,
                    active_baseline,
                    operating_regime=active_baseline.operating_regime,
                    profile_version=temp_win.profile_version or active_baseline.profile_version,
                    scale_floor=active_baseline.scale_floor,
                    session_token=session_token,
                )
        job = existing_job
        if job.status in ("failed", "timed_out") and retry_failed:
            job = app.retry_investigation_job(job.job_id, session_token=session_token) or job
    else:
        # Fresh isolated simulation run
        run_scope = f"sim-{stable_run_id}"
        live_twin = app.get_twin_state(machine.machine_id, session_token=session_token, run_scope="live")
        chans = live_twin.channels if live_twin else {}

        def _nominal(chan: str, default_val: float, hi: float) -> float:
            snap = chans.get(chan)
            if snap and snap.value is not None and snap.value <= hi:
                return float(snap.value)
            return default_val

        base_rpm = _nominal("rpm", 1750.0, 5000.0)
        base_temp = _nominal("temperature", 62.5, 69.5)
        base_vib = _nominal("vibration", 2.5, 4.1)
        base_curr = _nominal("current", 9.4, 12.0)
        base_press = _nominal("pressure", 6.9, 8.5)

        now_clock = app.clock() if hasattr(app, "clock") else datetime.now(timezone.utc)
        if now_clock.tzinfo is None:
            now_clock = now_clock.replace(tzinfo=timezone.utc)
        sim_end_dt = now_clock.replace(microsecond=0)
        sim_start_dt = sim_end_dt - timedelta(seconds=eff_duration)
        start_iso = sim_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        generated = _generate_machine_stream(
            scenario=scenario,
            start_time=start_iso,
            source_id=binding.source_id,
            machine_id=machine.machine_id,
            permitted_channels=permitted_channels,
            base_rpm=base_rpm,
            base_temp=base_temp,
            base_vib=base_vib,
            base_curr=base_curr,
            base_press=base_press,
            seed=int(seed),
            duration_seconds=eff_duration,
            reporting_interval_seconds=eff_interval,
        )

        stored_obs: List[Any] = []
        with app._atomic():
            for seq, reading in enumerate(generated, 1):
                unique_evt = f"sim-{stable_run_id}-{seq:04d}-{reading.channel.lower()}"
                obs, _ = app.telemetry.record_reading(
                    event_id=unique_evt,
                    source_id=binding.source_id,
                    channel=reading.channel,
                    value=reading.value,
                    unit=reading.unit,
                    observed_at=reading.observed_at,
                    machine_id=machine.machine_id,
                    run_scope=run_scope,
                )
                app.twins.project_observation(obs)
                stored_obs.append(obs)

        all_scope_obs = sorted(stored_obs, key=lambda o: (o.observed_at, o.channel))
        win_end = sim_end_dt
        win_start = win_end - timedelta(seconds=10)
        after_clock = app.clock() if hasattr(app, "clock") else datetime.now(timezone.utc)
        if after_clock.tzinfo is None:
            after_clock = after_clock.replace(tzinfo=timezone.utc)
        cutoff = (after_clock + timedelta(milliseconds=50)).isoformat()

        primary_channel = scenario_meta["required_channels"][0]
        if primary_channel not in permitted_channels:
            primary_channel = permitted_channels[0]
        if scenario_meta["id"] in ("heat", "load", "normal", "dropout") and "temperature" in permitted_channels:
            primary_channel = "temperature"
        elif scenario_meta["id"] in ("imbalance", "bearing") and "vibration" in permitted_channels:
            primary_channel = "vibration"
        elif scenario_meta["id"] == "stall" and "current" in permitted_channels:
            primary_channel = "current"
        elif scenario_meta["id"] == "pressure_drop" and "pressure" in permitted_channels:
            primary_channel = "pressure"

        window = app.build_evidence_window(
            machine_id=machine.machine_id,
            start_time=win_start.isoformat(),
            end_time=win_end.isoformat(),
            cutoff_time=cutoff,
            session_token=session_token,
            run_scope=run_scope,
            channel=primary_channel,
        )

        initial_refs = {}
        pre_cutoff_dt = win_start - timedelta(seconds=4)
        for ch in permitted_channels:
            pre_vals = [
                o.value
                for o in all_scope_obs
                if o.channel.lower() == ch
                and datetime.fromisoformat(o.observed_at.replace("Z", "+00:00")) < pre_cutoff_dt
            ]
            initial_refs[ch] = median(pre_vals) if pre_vals else None

        temp_summary = None
        temp_threshold = None
        temp_score = None
        active_baseline = None
        if "temperature" in permitted_channels:
            temp_win = app.build_evidence_window(
                machine_id=machine.machine_id,
                start_time=win_start.isoformat(),
                end_time=win_end.isoformat(),
                cutoff_time=cutoff,
                session_token=session_token,
                run_scope=run_scope,
                channel="temperature",
            )
            temp_summary = app.extract_temperature_features(temp_win, session_token=session_token)
            temp_threshold = app.evaluate_temperature_threshold(
                temp_win, TemperatureThresholdRule(threshold_celsius=75.0), session_token=session_token
            )
            prof_ver = temp_win.profile_version or "1.0.0"
            active_baseline = app.baselines.get_active_baseline(
                machine.machine_id, "nominal", "temperature", prof_ver
            )
            if active_baseline is not None and temp_summary is not None:
                temp_score = app.score_temperature_window(
                    temp_summary,
                    active_baseline,
                    operating_regime=active_baseline.operating_regime,
                    profile_version=prof_ver,
                    scale_floor=active_baseline.scale_floor,
                    session_token=session_token,
                )

        attach_baseline_id = (
            active_baseline.baseline_id
            if (active_baseline is not None and primary_channel == "temperature")
            else None
        )
        attach_baseline_ver = (
            active_baseline.version
            if (active_baseline is not None and primary_channel == "temperature")
            else None
        )
        job = app.create_investigation_job(
            window=window,
            session_token=session_token,
            idempotency_key=idem_key,
            baseline_id=attach_baseline_id,
            baseline_version=attach_baseline_ver,
            variant="C",
            simulation_request=incoming_sim_req,
        )

    # Execute worker on this job if still queued (or build response if already completed on replay)
    trace_out: Dict[str, Any] = {}
    chosen_model_fn = model_fn or model_choice
    if job.status in ("queued",):
        executor = _QwenSimulationExecutor(
            app,
            permitted_channels=permitted_channels,
            initial_refs=initial_refs,
            threshold_result=temp_threshold,
            model_fn=chosen_model_fn,
            trace_out=trace_out,
        )
        worker = app.create_investigation_worker(executor=executor, worker_id="qwen-live-worker")
        outcome = worker.run_next(tenant_id=machine.tenant_id, job_id=job.job_id)
        job = outcome.job or app.get_investigation_job(job.job_id, session_token=session_token)

    explanation = app.get_investigation_explanation(job.job_id, session_token=session_token)

    # Build Role 1 Monitoring + Role 2 Anomaly + Role 3 Retrieval views cleanly even if Qwen failed or replayed
    win_groups: Dict[str, List[Any]] = defaultdict(list)
    for obs in all_scope_obs:
        obs_dt = datetime.fromisoformat(obs.observed_at.replace("Z", "+00:00"))
        if win_start <= obs_dt < win_end:
            win_groups[obs.channel.lower()].append(obs)

    fallback_assess = _collect_signal_assessment(
        groups=win_groups,
        initial=initial_refs,
        permitted_channels=permitted_channels,
        threshold=temp_threshold,
        baseline=active_baseline,
        score=temp_score,
    )

    if not trace_out:
        # Populate retrieval directly so Role 3 is always inspectable even when retrying/completed/failed
        ret_res = app.knowledge.retrieve_for_incident(
            RetrievalQuery(
                tenant_id=machine.tenant_id,
                machine_id=machine.machine_id,
                target_incident_id=job.job_id,
                operating_regime=active_baseline.operating_regime if active_baseline else "nominal",
                observed_channels=permitted_channels,
                unavailable_channels=tuple(c for c in ALL_TELEMETRY_CHANNELS if c not in permitted_channels),
                symptoms=tuple(fallback_assess["symptoms"]),
                equipment_tags=(machine.machine_id, "motor"),
                factory_ids=factory_ids,
            )
        )
        sources = {}
        citations = {}
        ledger_with_docs = dict(fallback_assess["ledger"])
        for index, pas in enumerate(ret_res.passages, 1):
            key = f"manual_{index}"
            ledger_with_docs[key] = pas.passage.text
            sources[key] = f"{pas.document_title} (v{pas.document_revision}) · {pas.passage.section_locator} · {pas.passage.heading}"
            citations[key] = {
                "key": key,
                "evidence_id": pas.evidence_id,
                "revision_id": pas.passage.revision_id,
                "document_title": pas.document_title,
                "document_revision": pas.document_revision,
                "source_type": pas.source_type,
                "heading": pas.passage.heading,
                "section_locator": pas.passage.section_locator,
                "text": pas.passage.text,
                "retrieval_reason": getattr(pas, "retrieval_reason", ""),
            }
        trace_out["ledger_dict"] = ledger_with_docs
        trace_out["sources"] = sources
        trace_out["citations"] = citations
        trace_out["channel_metrics"] = fallback_assess["channel_metrics"]
        trace_out["flagged_signals"] = fallback_assess["flagged_signals"]
        trace_out["retrieved_passages"] = ret_res.passages

    diagnosis_call = trace_out.get("diagnosis_call")
    recommendation_call = trace_out.get("recommendation_call")
    finding_dict = (
        explanation.get("original_finding")
        if (explanation and explanation.get("status") not in ("failed", "timed_out", "queued", "running"))
        else None
    )
    model_available = finding_dict is not None and bool(finding_dict.get("hypotheses")) or (
        diagnosis_call is not None and job.status not in ("failed", "timed_out", "queued", "running")
    )
    error_message: Optional[str] = None
    if not model_available:
        attempts = (explanation or {}).get("attempts") or []
        last_err = (attempts[-1].get("failure_reason") if attempts else None) or getattr(job, "last_error", None)
        error_message = (
            f"The local Qwen model did not return a verified answer ({last_err or 'model service unavailable'}). "
            "Monitoring, anomaly detection, and scoped manual retrieval succeeded and are saved on investigation "
            f"{job.job_id}. Check http://127.0.0.1:18441 and retry."
        )

    # Serialized chronological chart series for UI synchronization
    readings_payload = [
        {
            "event_id": o.event_id,
            "source_id": o.source_id,
            "channel": o.channel,
            "value": o.value,
            "unit": o.unit,
            "observed_at": o.observed_at,
            "run_scope": o.run_scope,
            "provenance": o.provenance,
            "evidence_id": f"obs:{o.source_id}:{o.event_id}",
        }
        for o in all_scope_obs
    ]

    diag_role_payload: Optional[Dict[str, Any]] = None
    rec_role_payload: Optional[Dict[str, Any]] = None
    if diagnosis_call is not None:
        diag_role_payload = {
            **diagnosis_call["result"],
            "citation": diagnosis_call.get("citation"),
            "task": diagnosis_call["task"],
            "options": diagnosis_call["options"],
            "finding": finding_dict,
        }
    elif finding_dict is not None and finding_dict.get("hypotheses"):
        h0 = finding_dict["hypotheses"][0]
        diag_role_payload = {
            "choice": h0.get("rationale", h0.get("suspected_cause", "")),
            "evidence": (h0.get("supporting_evidence_ids") or [""])[0],
            "finding": finding_dict,
        }

    if recommendation_call is not None:
        rec_role_payload = {
            **recommendation_call["result"],
            "citation": recommendation_call.get("citation"),
            "task": recommendation_call["task"],
            "checks": recommendation_call["checks"],
        }
    elif finding_dict is not None and finding_dict.get("recommendations"):
        r0 = finding_dict["recommendations"][0]
        rec_role_payload = {
            "choice": r0.get("action", ""),
            "purpose": r0.get("purpose", ""),
            "evidence": (r0.get("supporting_evidence_ids") or [""])[0],
        }

    retrieved_list = [
        {
            "evidence_id": p.evidence_id,
            "revision_id": p.passage.revision_id,
            "passage_id": p.passage.passage_id,
            "document_title": p.document_title,
            "document_revision": p.document_revision,
            "heading": p.passage.heading,
            "section_locator": p.passage.section_locator,
            "text": p.passage.text,
            "score": p.score,
        }
        for p in trace_out.get("retrieved_passages", ())
    ]

    coverage_val = (
        round(temp_summary.coverage, 3)
        if temp_summary is not None
        else round(
            min(
                (len(win_groups.get(ch, [])) / 10.0) for ch in permitted_channels
            )
            if permitted_channels
            else 0.0,
            3,
        )
    )

    missing_notes = list(trace_out.get("missing_evidence_notes", ()))
    if not retrieved_list and not any("manual" in n.lower() for n in missing_notes):
        missing_notes.append("No approved manual or SOP matched this machine and symptom profile.")

    return {
        "run_id": stable_run_id,
        "run_scope": run_scope,
        "idempotent_replay": reused_existing,
        "idempotency_key": idem_key,
        "job_id": job.job_id,
        "job_status": job.status,
        "machine": {
            "machine_id": machine.machine_id,
            "display_name": machine.display_name,
            "factory_ids": list(factory_ids),
            "factory_name": primary_factory_name,
            "source_id": binding.source_id,
            "source_type": binding.source_type,
            "permitted_channels": list(permitted_channels),
        },
        "scenario": scenario_meta,
        "scenarios": scenarios_catalog,
        "samples": len(all_scope_obs),
        "coverage": coverage_val,
        "observed": list(permitted_channels),
        "unavailable_channels": [c for c in ALL_TELEMETRY_CHANNELS if c not in permitted_channels],
        "window": [win_start.isoformat(), win_end.isoformat()],
        "readings": readings_payload,
        "ledger": trace_out.get("ledger_dict", fallback_assess["ledger"]),
        "sources": trace_out.get("sources", {}),
        "citations": trace_out.get("citations", {}),
        "model": MODEL,
        "model_is_substitute": False,
        "model_available": model_available,
        "role_contracts": list_role_contracts(),
        "agent_trace": (
            list(finding_dict.get("agent_trace", ()))
            if finding_dict and finding_dict.get("agent_trace")
            else list(trace_out.get("agent_trace", ()))
        ),
        "stop_reason": (
            finding_dict.get("stop_reason")
            if finding_dict and finding_dict.get("stop_reason")
            else trace_out.get("stop_reason", "")
        ),
        "handoff_count": int(trace_out.get("handoff_count", 0)),
        "max_handoffs": MAX_AGENT_HANDOFFS,
        "diagnosis": diag_role_payload,
        "recommendation": rec_role_payload,
        "error": error_message,
        "limitations": (
            list(finding_dict.get("limitations", ()))
            if finding_dict
            else missing_notes
        ),
        "roles": {
            "monitoring": {
                "status": "completed",
                "total_samples": len(all_scope_obs),
                "window_coverage": coverage_val,
                "permitted_channels": list(permitted_channels),
                "unavailable_channels": [c for c in ALL_TELEMETRY_CHANNELS if c not in permitted_channels],
                "channels": trace_out.get("channel_metrics", fallback_assess["channel_metrics"]),
                "sample_evidence_ids": [
                    f"obs:{o.source_id}:{o.event_id}"
                    for o in all_scope_obs
                    if win_start <= datetime.fromisoformat(o.observed_at.replace("Z", "+00:00")) < win_end
                ][:8],
            },
            "anomaly_detection": {
                "status": "completed",
                "fixed_threshold_celsius": 75.0,
                "threshold_status": temp_threshold.status if temp_threshold else "not_applicable",
                "baseline_id": active_baseline.baseline_id if active_baseline else None,
                "baseline_version": active_baseline.version if active_baseline else None,
                "baseline_median_celsius": round(active_baseline.median, 2) if active_baseline else None,
                "baseline_score": round(temp_score.score, 2) if (temp_score and temp_score.score is not None) else None,
                "baseline_status": (
                    temp_score.status
                    if temp_score is not None
                    else ("not_configured" if "temperature" in permitted_channels else "not_applicable")
                ),
                "flagged_signals": trace_out.get("flagged_signals", fallback_assess["flagged_signals"]),
                "summary": trace_out.get("ledger_dict", {}).get("thermal_check", ""),
            },
            "retrieval": {
                "status": "completed" if retrieved_list else "empty",
                "scope_note": f"Searched only approved manuals/SOPs applicable to {machine.display_name}.",
                "passages": retrieved_list,
                "local_cases_count": len(finding_dict.get("evidence_ledger", [])) if finding_dict else 0,
            },
            "diagnosis": {
                "status": "completed" if model_available and diag_role_payload else "unavailable",
                "call_number": 1,
                "model": MODEL,
                "selected_choice": diag_role_payload.get("choice") if diag_role_payload else None,
                "cited_evidence": diag_role_payload.get("evidence") if diag_role_payload else None,
                "citation": diag_role_payload.get("citation") if diag_role_payload else None,
                "uncertainty": finding_dict["hypotheses"][0]["uncertainty"] if (finding_dict and finding_dict.get("hypotheses")) else None,
                "uncertainty_reason": finding_dict["hypotheses"][0]["uncertainty_reason"] if (finding_dict and finding_dict.get("hypotheses")) else None,
                "hypotheses": finding_dict.get("hypotheses", []) if finding_dict else [],
                "missing_notes": missing_notes,
                "error": error_message if not model_available else None,
            },
            "recommendation": {
                "status": "completed" if model_available and rec_role_payload else "unavailable",
                "call_number": 2,
                "model": MODEL,
                "selected_choice": rec_role_payload.get("choice") if rec_role_payload else None,
                "purpose": rec_role_payload.get("purpose") if rec_role_payload else None,
                "cited_evidence": rec_role_payload.get("evidence") if rec_role_payload else None,
                "citation": rec_role_payload.get("citation") if rec_role_payload else None,
                "recommendations": finding_dict.get("recommendations", []) if finding_dict else [],
                "error": error_message if not model_available else None,
            },
        },
        "model_calls": [
            dc for dc in (diagnosis_call, recommendation_call) if dc is not None
        ],
    }


def _seed_detached_app():
    from digital_twin.app.wiring import DigitalTwinApp

    app = DigitalTwinApp()
    app.register_organization(TENANT, "Motor Corp Demo")
    app.register_user("admin-01", "admin@motorcorp.com", "Admin 01", credentials="pw-detached")
    app.add_user_to_organization(
        "admin-01", TENANT, role="organization_admin", capabilities=("engineer", "publisher")
    )
    tok = app.sign_in("admin-01", "pw-detached").session_token
    app.register_machine(MACHINE, TENANT, "Lathe Motor #1", session_token=tok)
    app.bind_source(
        "sensor-sim-01",
        MACHINE,
        source_type="simulated",
        permitted_channels=CHANNELS,
        session_token=tok,
        credential="cred-secret-01",
    )
    windows = []
    for i, med in enumerate((62.4, 63.0, 63.6), 1):
        windows.append(
            CandidateWindowRecord(
                window_id=f"w-demo-{i}",
                episode_id=f"e-demo-{i}",
                machine_id=MACHINE,
                operating_regime="nominal",
                channel="temperature",
                profile_version="1.0.0",
                health_status="healthy",
                review_status="reviewed",
                summary=TemperatureWindowSummary(
                    status="sufficient",
                    machine_id=MACHINE,
                    run_scope=f"replay-fit-{i}",
                    channel="temperature",
                    window_bounds=(f"2026-12-01T10:0{i}:00Z", f"2026-12-01T10:0{i}:10Z"),
                    expected_slot_count=10,
                    valid_slot_count=10,
                    coverage=1.0,
                    median_celsius=med,
                    selected_readings_count=10,
                ),
            )
        )
    app.fit_temperature_baseline_candidate(
        windows=windows,
        machine_id=MACHINE,
        operating_regime="nominal",
        baseline_id="BASE-LATHE-01",
        version="1.0.0",
        session_token=tok,
        save=True,
    )
    app.review_baseline_candidate(
        "BASE-LATHE-01", "1.0.0", decision="approved", rationale="Demo baseline", session_token=tok
    )
    app.activate_baseline("BASE-LATHE-01", "1.0.0", session_token=tok)

    doc_rev = app.register_document_revision(
        document_id="doc-lathe-manual",
        tenant_id=TENANT,
        title="CNC Lathe Main Motor Maintenance Manual",
        revision="1.0",
        revision_id="rev-lathe-manual-1",
        approve=False,
        session_token=tok,
    )
    app.add_document_passage(
        revision_id=doc_rev.revision_id,
        heading="Cooling Shroud and Thermal Protection",
        section_locator="§4.2",
        text="Sustained motor housing overheating above 70 C under nominal supply current and stable RPM indicates obstructed cooling shroud intake louvers.",
        channel_tags=("temperature",),
        passage_id="pas-cooling-01",
        session_token=tok,
    )
    for index, (heading, body, tags) in enumerate(PASSAGES):
        app.add_document_passage(
            revision_id=doc_rev.revision_id,
            heading=heading,
            section_locator=f"Demo note {index + 1}",
            text=body,
            channel_tags=tags,
            passage_id=f"demo-note-{index}",
            session_token=tok,
        )
    app.approve_document_revision(doc_rev.revision_id, session_token=tok)
    return app, tok


def run_roles(scenario: str) -> Dict[str, Any]:
    """Detached compatibility entry point preserving unit-test contract when no app is supplied."""
    generator = scenario_generators()[scenario]
    app, tok = _seed_detached_app()
    observations = ControlledReplayFixture(app).replay_stream(
        generator.generate(), SCOPE, "cred-secret-01"
    )
    end = datetime.fromisoformat(START) + timedelta(seconds=DURATION)
    start = end - timedelta(seconds=10)
    cutoff = datetime.now(timezone.utc).isoformat()
    window = app.build_evidence_window(
        MACHINE,
        start.isoformat(),
        end.isoformat(),
        cutoff,
        session_token=tok,
        run_scope=SCOPE,
        channel="temperature",
    )
    summary = app.extract_temperature_features(window, session_token=tok)
    threshold = app.evaluate_temperature_threshold(
        window, TemperatureThresholdRule(threshold_celsius=75), tok
    )
    baseline = app.baselines.get_active_baseline(MACHINE, "nominal", "temperature", "1.0.0")
    score = app.score_temperature_window(
        summary,
        baseline,
        operating_regime="nominal",
        profile_version="1.0.0",
        scale_floor=baseline.scale_floor,
        session_token=tok,
    )
    groups: Dict[str, List[Any]] = defaultdict(list)
    for obs in observations:
        if start <= datetime.fromisoformat(obs.observed_at) < end:
            groups[obs.channel].append(obs)
    initial: Dict[str, Optional[float]] = {
        channel: median(
            [
                o.value
                for o in observations
                if o.channel == channel
                and datetime.fromisoformat(o.observed_at) < start - timedelta(seconds=4)
            ]
        )
        for channel in CHANNELS
    }
    assess = _collect_signal_assessment(
        groups=groups,
        initial=initial,
        permitted_channels=CHANNELS,
        threshold=threshold,
        baseline=baseline,
        score=score,
    )
    ledger = assess["ledger"]
    options = assess["options"]
    checks = assess["checks"]
    references = assess["references"]

    ret = app.knowledge.retrieve_for_incident(
        RetrievalQuery(
            tenant_id=TENANT,
            machine_id=MACHINE,
            symptoms=tuple(assess["symptoms"]),
            observed_channels=tuple(k for k in CHANNELS if groups[k]),
            max_passages=2,
        )
    )
    sources: Dict[str, str] = {}
    for index, item in enumerate(ret.passages, 1):
        key = f"manual_{index}"
        ledger[key] = item.passage.text
        sources[key] = f"{item.document_title} · {item.passage.section_locator} · {item.passage.heading}"
    for key, item in zip(sources, ret.passages):
        for action in checks:
            if set(item.passage.channel_tags).intersection(references[action]):
                references[action].append(key)

    report: Dict[str, Any] = {
        "samples": len(observations),
        "coverage": summary.coverage,
        "observed": list(CHANNELS),
        "ledger": ledger,
        "sources": sources,
        "model": MODEL,
        "diagnosis": None,
        "recommendation": None,
        "window": [start.isoformat(), end.isoformat()],
        "error": None,
    }
    try:
        diagnosis = model_choice(
            "Choose the best provisional description. A rising current alongside reduced speed suggests overload; zero speed under large current suggests stall. Missing samples support dropout. High vibration alone supports an unresolved vibration finding. Stable complete readings support no fault indicated.",
            ledger,
            options,
            references,
        )
        report["diagnosis"] = diagnosis
        advice = model_choice(
            "Select the most relevant check for the hypothesis. Cite a relevant document or a measurement.",
            {**ledger, "hypothesis": diagnosis["choice"]},
            checks,
            references,
        )
        report["recommendation"] = {**advice, "purpose": CHECKS[advice["choice"]]}
    except (OSError, ValueError, KeyError, IndexError, TypeError, URLError):
        report["error"] = "The local model did not return a verified answer. Check the model service and rerun."
    return report
