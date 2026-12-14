"""Live local Qwen2.5-1.5B evaluation runner and dev/held-out paper benchmark.

Produces honest empirical evidence separated cleanly from the archived Stage 11
DeterministicSystemCReasoner substitute benchmark (`evaluation/results/archive_pilot_v1/`):
- Splits dev (threshold tuning & uncertainty calibration) from held_out (frozen eval).
- Evaluates threshold (System A) and statistical (System B) anomaly detectors.
- Compares Single_Qwen vs Coordinated 6-role workflow (C_Coordinated) vs Ordinary Exchange
  (D1_Coordinated) vs CVFKS (D2_Coordinated) on matched episodes with pool parity.
- Tracks call counts, latency (median / p95 ms), unresolved rates, citation validity,
  claim-support rubric adherence, recommendation usefulness, and calibration curves.

Usage:
  PYTHONPATH=backend/src;. python -m evaluation.runners.qwen_eval --dry-run
  PYTHONPATH=backend/src;. python -m evaluation.runners.qwen_eval --split all
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_SRC = str(_REPO_ROOT / "backend" / "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from digital_twin.features.anomaly_detection.features import (
    extract_temperature_window_features,
)
from digital_twin.features.anomaly_detection.policies import (
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.rules import TemperatureThresholdRule
from digital_twin.features.anomaly_detection.scoring import score_temperature_window
from digital_twin.features.telemetry.service import DEFAULT_SIMULATED_TEMPERATURE_PROFILE
from digital_twin.features.diagnosis.domain import (
    EvidenceLedgerEntry,
    Hypothesis,
    RawDiagnosisProposal,
    Recommendation,
)
from digital_twin.features.investigations.worker import PinnedDiagnosticContext
from digital_twin.features.twins.service import parse_iso_timestamp

from evaluation.runners.cohort_builder import (
    EvaluationEpisodeSpec,
    build_split_cohort,
    write_evaluator_labels,
)
from evaluation.runners.runner import (
    _publish_exchange_precedents,
    _setup_eval_platform,
    compute_paired_contrast,
    verify_label_isolation,
)


CAUSE_ENUM: Tuple[str, ...] = (
    "overheating",
    "mechanical_overload",
    "rotor_imbalance",
    "bearing_degradation",
    "sensor_malfunction",
    "motor_stall",
    "unresolved",
)

UNCERTAINTY_ENUM: Tuple[str, ...] = (
    "low",
    "moderate",
    "high",
    "unresolved",
)

ACTION_ENUM: Tuple[str, ...] = (
    "inspect_cooling_and_airflow",
    "inspect_mechanical_load_and_coupling",
    "inspect_rotor_balance_and_alignment",
    "inspect_bearings_and_schedule_spectral_check",
    "inspect_sensor_wiring_and_calibration",
    "emergency_stop_and_inspect_locked_rotor",
    "collect_more_data_and_monitor",
)

ACTION_TEXT_MAP: Dict[str, str] = {
    "inspect_cooling_and_airflow": "Inspect cooling fan louvers, clear airflow obstructions, and verify stator thermal margin.",
    "inspect_mechanical_load_and_coupling": "Inspect driven mechanical load, shaft coupling torque, and current draw trend.",
    "inspect_rotor_balance_and_alignment": "Inspect rotor trim balance weights, shaft alignment, and 1X rotational runout.",
    "inspect_bearings_and_schedule_spectral_check": "Inspect drive-end bearing raceway and grease; schedule portable high-frequency envelope spectrum.",
    "inspect_sensor_wiring_and_calibration": "Inspect thermocouple/sensor wiring continuity, loop integrity, and sample timestamp coverage.",
    "emergency_stop_and_inspect_locked_rotor": "Execute safe shutdown/lockout and inspect for jammed shaft or locked-rotor stall.",
    "collect_more_data_and_monitor": "Hold maintenance intervention, maintain safe monitoring, and collect targeted missing evidence.",
}

RECOMMENDED_ACTION_BY_CAUSE: Dict[str, Tuple[str, ...]] = {
    "overheating": ("inspect_cooling_and_airflow", "inspect_mechanical_load_and_coupling"),
    "mechanical_overload": ("inspect_mechanical_load_and_coupling", "inspect_cooling_and_airflow"),
    "rotor_imbalance": ("inspect_rotor_balance_and_alignment", "inspect_bearings_and_schedule_spectral_check"),
    "bearing_degradation": ("inspect_bearings_and_schedule_spectral_check",),
    "sensor_malfunction": ("inspect_sensor_wiring_and_calibration", "collect_more_data_and_monitor"),
    "motor_stall": ("emergency_stop_and_inspect_locked_rotor", "inspect_mechanical_load_and_coupling"),
    "unresolved": ("collect_more_data_and_monitor", "inspect_bearings_and_schedule_spectral_check"),
}

QWEN_SYSTEM_PROMPT = (
    "Classify one induction-motor fault (or 'unresolved'), uncertainty ('low','moderate','high','unresolved'), "
    "strongest evidence_id, and matching recommended_action.\n"
    "Healthy nominal envelope: stator temp 60-66 C, vibration RMS 1.8-3.0 m/s2, speed ~1740-1760 RPM, current 8.8-10.0 A.\n"
    "Diagnostic guide:\n"
    "- overheating: temp >68 C at normal current (8.8-10.0 A).\n"
    "- mechanical_overload: current >11.5 A combined with thermal rise (>68 C).\n"
    "- motor_stall: near-zero RPM (<300) and very high current (>15 A).\n"
    "- sensor_malfunction: primary samples missing/depleted (<50% coverage) while other channels look normal.\n"
    "- rotor_imbalance or bearing_degradation: elevated vibration (>4.2 m/s2); WITHOUT an admitted compatible case or spectral discriminant, "
    "vibration RMS alone is ambiguous ('unresolved' or 'high' uncertainty). NEVER copy a cause from a CVFKS WITHHELD external case.\n"
    "- If an admitted shared_case directly matches the active symptom and is NOT withheld, align with its compatible cause.\n"
    "- Action map: overheating->inspect_cooling_and_airflow, mechanical_overload->inspect_mechanical_load_and_coupling, "
    "rotor_imbalance->inspect_rotor_balance_and_alignment, bearing_degradation->inspect_bearings_and_schedule_spectral_check, "
    "sensor_malfunction->inspect_sensor_wiring_and_calibration, motor_stall->emergency_stop_and_inspect_locked_rotor, unresolved->collect_more_data_and_monitor."
)


def load_qwen_protocol() -> Dict[str, Any]:
    path = _REPO_ROOT / "evaluation" / "protocols" / "qwen_eval_protocol_v1.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _summarize_channels_from_obs(
    observations: Iterable[Any],
    *,
    expected_slots: int = 10,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    by_ch: Dict[str, List[Any]] = defaultdict(list)
    for obs in observations:
        by_ch[str(obs.channel).lower()].append(obs)

    summaries: Dict[str, Dict[str, Any]] = {}
    rep_obs: Dict[str, Any] = {}
    for ch in sorted(by_ch.keys()):
        rows = sorted(by_ch[ch], key=lambda o: o.observed_at)
        vals = [float(o.value) for o in rows]
        mid_val = median(vals)
        summaries[ch] = {
            "count": len(vals),
            "expected_slots": expected_slots,
            "coverage": round(len(vals) / max(1, expected_slots), 2),
            "first": round(vals[0], 3),
            "median": round(mid_val, 3),
            "last": round(vals[-1], 3),
            "min": round(min(vals), 3),
            "max": round(max(vals), 3),
            "delta": round(vals[-1] - vals[0], 3),
            "unit": rows[0].unit,
        }
        rep_obs[ch] = rows[-1] if len(rows) == 1 else rows[len(rows) // 2]
    return summaries, rep_obs


def call_local_qwen_diagnostic(
    *,
    endpoint: str,
    model_alias: str,
    seed: int,
    temperature: float,
    max_tokens: int,
    prompt_text: str,
    allowed_evidence_ids: Sequence[str],
    allowed_causes: Optional[Sequence[str]] = None,
    timeout_s: float = 90.0,
) -> Tuple[Dict[str, Any], float]:
    """Call local Qwen llama-server with strict compact schema and measure wall latency (ms)."""
    ev_enum = list(dict.fromkeys(str(e) for e in allowed_evidence_ids if e))[:8]
    if not ev_enum:
        ev_enum = ["none"]
    cause_enum = list(dict.fromkeys(str(c) for c in (allowed_causes or CAUSE_ENUM)))
    if not cause_enum:
        cause_enum = list(CAUSE_ENUM)

    schema = {
        "type": "object",
        "properties": {
            "evidence_id": {"type": "string", "enum": ev_enum},
            "suspected_cause": {"type": "string", "enum": cause_enum},
            "uncertainty": {"type": "string", "enum": list(UNCERTAINTY_ENUM)},
            "recommended_action": {"type": "string", "enum": list(ACTION_ENUM)},
        },
        "required": [
            "evidence_id",
            "suspected_cause",
            "uncertainty",
            "recommended_action",
        ],
        "additionalProperties": False,
    }
    req_body = {
        "model": model_alias,
        "temperature": temperature,
        "seed": seed,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": QWEN_SYSTEM_PROMPT},
            {"role": "user", "content": prompt_text},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "maintenance_diag", "schema": schema},
        },
    }
    t0 = time.perf_counter()
    req = Request(
        endpoint,
        data=json.dumps(req_body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=timeout_s) as resp:
        raw = json.load(resp)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    parsed = json.loads(raw["choices"][0]["message"]["content"])
    return parsed, elapsed_ms


@dataclass
class QwenCallStats:
    """Thread-local call & latency accumulator per evaluation run."""

    calls: int = 0
    latencies_ms: List[float] = field(default_factory=list)
    last_raw: Optional[Dict[str, Any]] = None


class QwenCoordinatedReasoner:
    """Real Qwen2.5-1.5B reasoner plugging into `coordinate_diagnosis_workflow` via InvestigationWorker."""

    is_substitute = False

    def __init__(
        self,
        *,
        protocol: Dict[str, Any],
        variant_label: str,
        recipient_profile: Optional[Dict[str, Any]] = None,
        stats: Optional[QwenCallStats] = None,
    ) -> None:
        m_cfg = protocol["model_runtime"]
        self.endpoint = str(m_cfg["endpoint"])
        self.model_alias = str(m_cfg["model_alias"])
        self.model_version = str(m_cfg["model_family"])
        self.prompt_version = str(m_cfg["prompt_version"])
        self.temperature = float(m_cfg["temperature"])
        self.seed = int(m_cfg["seed"])
        self.max_tokens = int(m_cfg["max_tokens"])
        self.variant_label = variant_label
        self.recipient_profile = recipient_profile or {}
        self.stats = stats if stats is not None else QwenCallStats()

    def _build_compact_cards(
        self,
        context: PinnedDiagnosticContext,
        ledger: Tuple[EvidenceLedgerEntry, ...],
        admitted_shared_cases: Sequence[Any],
    ) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]], List[str]]:
        snap = context.job.evidence_snapshot
        all_obs = list(context.pinned_observations) + list(getattr(context, "companion_observations", ()))
        ch_stats, rep_obs = _summarize_channels_from_obs(all_obs)

        obs_id_by_ref = {
            e.source_ref: e.evidence_id for e in ledger if e.source_type == "observation"
        }
        cards: List[Dict[str, Any]] = []
        valid_ids: List[str] = []

        # Priority 1: Anomaly score card
        for e in ledger:
            if e.source_type == "anomaly":
                cards.append(
                    {
                        "id": e.evidence_id,
                        "type": "anomaly_score",
                        "text": f"{e.title}: {e.excerpt}",
                    }
                )
                valid_ids.append(e.evidence_id)

        # Priority 2: Primary sensor observation card + abnormal companion channels (skip nominal clutter)
        ordered_chans = ([snap.channel.lower()] if snap.channel.lower() in rep_obs else []) + [
            ch for ch in rep_obs if ch != snap.channel.lower()
        ]
        for ch in ordered_chans:
            obs = rep_obs[ch]
            ref = f"obs:{obs.source_id}:{obs.event_id}"
            ev_id = obs_id_by_ref.get(ref)
            if not ev_id:
                continue
            st = ch_stats[ch]
            is_primary = ch == snap.channel.lower()
            is_abnormal = (
                (ch == "temperature" and st["max"] >= 69.0)
                or (ch == "vibration" and st["max"] >= 4.2)
                or (ch == "current" and st["max"] >= 11.5)
                or (ch == "rpm" and st["min"] <= 350.0)
                or st["count"] < 5
            )
            if not is_primary and not is_abnormal:
                continue
            cards.append(
                {
                    "id": ev_id,
                    "type": "sensor_summary",
                    "channel": ch,
                    "text": (
                        f"{ch}: count={st['count']}/{st['expected_slots']} cov={st['coverage']}, "
                        f"med={st['median']} {st['unit']} (min={st['min']}, max={st['max']}, delta={st['delta']})"
                    ),
                }
            )
            valid_ids.append(ev_id)

        # Priority 3: Local validated cases and admitted shared precedents BEFORE generic manual fallback
        for e in ledger:
            if e.source_type == "local_case":
                cards.append(
                    {
                        "id": e.evidence_id,
                        "type": e.source_type,
                        "text": f"{e.title} ({e.locator}): {e.excerpt}",
                    }
                )
                valid_ids.append(e.evidence_id)

        for e in ledger:
            if e.source_type == "shared_case":
                cards.append(
                    {
                        "id": e.evidence_id,
                        "type": "shared_case_admitted",
                        "text": f"{e.title}: {e.excerpt}",
                    }
                )
                valid_ids.append(e.evidence_id)

        # Priority 4: Scoped document passages
        for e in ledger:
            if e.source_type == "document_passage":
                cards.append(
                    {
                        "id": e.evidence_id,
                        "type": e.source_type,
                        "text": f"{e.title} ({e.locator}): {e.excerpt}",
                    }
                )
                valid_ids.append(e.evidence_id)

        # CVFKS withheld notices + external compatibility reasoning for D2
        ext_ass = getattr(context, "external_assessment", None) or {}
        withheld_notes: List[Dict[str, Any]] = []
        for w in ext_ass.get("withheld_cases", ()):
            withheld_notes.append(
                {
                    "case_id": w.get("case_id"),
                    "reason_codes": list(w.get("reason_codes", ())),
                    "plain_reason": w.get("plain_explanation")
                    or "; ".join(str(x) for x in w.get("reason_codes", ())),
                }
            )
        if not valid_ids:
            valid_ids = [e.evidence_id for e in ledger[:4]] or ["none"]
        return ch_stats, cards, valid_ids

    def generate(
        self,
        context: PinnedDiagnosticContext,
        ledger: Tuple[EvidenceLedgerEntry, ...],
        *,
        extra_observations: Sequence[Any] = (),
        admitted_shared_cases: Sequence[Any] = (),
    ) -> RawDiagnosisProposal:
        snap = context.job.evidence_snapshot
        ch_stats, cards, valid_ids = self._build_compact_cards(
            context, ledger, admitted_shared_cases
        )
        ext_ass = getattr(context, "external_assessment", None) or {}
        withheld_list = [
            {
                "case": w.get("case_id"),
                "cause": w.get("confirmed_cause") or "unknown",
                "reasons": list(w.get("failed_checks") or w.get("reasons") or ()),
            }
            for w in ext_ass.get("decisions", ())
            if w.get("failed_checks") or str(w.get("outcome", "")).startswith("withheld")
        ]
        if not withheld_list:
            withheld_list = [
                {
                    "case": w.get("case_id"),
                    "cause": w.get("confirmed_cause") or "unknown",
                    "reasons": list(w.get("reason_codes", ())),
                }
                for w in ext_ass.get("withheld_cases", ())
            ]
        avail_feats = list(self.recipient_profile.get("available_features", ()))
        regime = str(self.recipient_profile.get("operating_regime") or "nominal")

        ch_lines = []
        flags: List[str] = []
        for ch in sorted(ch_stats.keys()):
            st = ch_stats[ch]
            tag = "nominal"
            if ch == "temperature" and st["max"] >= 69.0:
                tag = "HIGH_TEMP"
            elif ch == "vibration" and st["max"] >= 4.2:
                tag = "HIGH_VIB"
            elif ch == "current" and st["max"] >= 11.5:
                tag = "HIGH_CURRENT"
            elif ch == "rpm" and st["min"] <= 350.0:
                tag = "NEAR_ZERO_RPM"
            if st["count"] < 5:
                tag = "DEPLETED_COVERAGE"
            flags.append(f"{ch}={tag}")
            ch_lines.append(
                f"- {ch} [{tag}]: med={st['median']} {st['unit']} (range {st['min']}..{st['max']}, n={st['count']}/{st['expected_slots']})"
            )
        if not ch_lines:
            ch_lines = ["- none (0 readings in window -> DEPLETED_COVERAGE)"]
        if snap.observations_count == 0 and f"{snap.channel}=DEPLETED_COVERAGE" not in flags:
            flags.insert(0, f"{snap.channel}=ZERO_PRIMARY_READINGS")
        card_lines = [f"[{c['id']}] ({c['type']}): {c['text']}" for c in cards[:6]]
        withheld_lines = [
            f"- WITHHELD external {w['case']} (cause={w['cause']}): failed={','.join(str(r) for r in w['reasons'])}"
            for w in withheld_list
        ] or ["none"]

        # Deterministic Monitoring + Anomaly Detection candidate shortlisting
        cands: List[str] = []
        t_st = ch_stats.get("temperature", {})
        v_st = ch_stats.get("vibration", {})
        c_st = ch_stats.get("current", {})
        r_st = ch_stats.get("rpm", {})
        depleted = snap.observations_count < 5 or any(
            st.get("count", 10) < 5 for st in ch_stats.values()
        )
        if depleted:
            cands.extend(["sensor_malfunction", "unresolved"])
        if r_st.get("min", 2000.0) <= 350.0 and c_st.get("max", 0.0) >= 14.0:
            cands.extend(["motor_stall", "mechanical_overload"])
        if c_st.get("max", 0.0) >= 11.5:
            cands.extend(["mechanical_overload", "overheating"])
        elif t_st.get("max", 0.0) >= 69.0:
            cands.append("overheating")
        if v_st.get("max", 0.0) >= 4.2:
            cands.extend(["rotor_imbalance", "bearing_degradation"])
        for sc in admitted_shared_cases:
            sc_cause = str(getattr(sc, "proposed_cause", "") or "").strip()
            if sc_cause in CAUSE_ENUM:
                cands.append(sc_cause)
        cands.append("unresolved")
        allowed_cands = list(dict.fromkeys(cands))

        prompt_text = (
            f"Workflow={self.variant_label} | primary={snap.channel} (n={snap.observations_count}/10) | regime={regime}\n"
            f"AnomalyFlags: {', '.join(flags) or 'insufficient'}\n"
            f"CandidateCauses: {', '.join(allowed_cands)}\n"
            f"Channels:\n" + "\n".join(ch_lines) + "\n"
            f"Evidence:\n" + "\n".join(card_lines) + "\n"
            f"CVFKS_Withheld:\n" + "\n".join(withheld_lines)
        )
        valid_ids = [c["id"] for c in cards[:6]] or valid_ids[:6]
        res, elapsed_ms = call_local_qwen_diagnostic(
            endpoint=self.endpoint,
            model_alias=self.model_alias,
            seed=self.seed,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            prompt_text=prompt_text,
            allowed_evidence_ids=valid_ids,
            allowed_causes=allowed_cands,
        )
        self.stats.calls += 1
        self.stats.latencies_ms.append(elapsed_ms)
        self.stats.last_raw = res

        cause = res["suspected_cause"]
        unc = res["uncertainty"]
        p_ev = res["evidence_id"]
        act_key = res["recommended_action"]

        ev_refs = [p_ev] if p_ev in valid_ids else []

        missing: List[str] = []
        if (
            cause in ("bearing_degradation", "rotor_imbalance")
            and "bearing_spectral_feature" not in avail_feats
            and "rotor_order_1x" not in avail_feats
        ):
            missing.append("bearing_spectral_feature")
        if snap.observations_count < 5:
            missing.append(f"sufficient_{snap.channel}_samples")

        alt_cause = (
            "bearing_degradation"
            if cause == "rotor_imbalance"
            else ("rotor_imbalance" if cause == "bearing_degradation" else None)
        )
        hyps: List[Hypothesis] = [
            Hypothesis(
                hypothesis_id="hyp-1",
                rank=1,
                suspected_cause=cause,
                rationale=(
                    f"Local {self.model_alias} classified '{cause}' (uncertainty={unc}) "
                    f"grounded in {', '.join(ev_refs) or 'authorized evidence'}."
                ),
                supporting_evidence_ids=tuple(ev_refs),
                missing_measurements=tuple(missing),
                uncertainty=unc,
                uncertainty_reason=(
                    f"Model-selected uncertainty '{unc}' for {self.variant_label} across {len(cards)} authorized evidence cards."
                ),
            )
        ]
        if alt_cause is not None:
            hyps.append(
                Hypothesis(
                    hypothesis_id="hyp-2",
                    rank=2,
                    suspected_cause=alt_cause,
                    rationale=f"Alternative vibration candidate '{alt_cause}' not confirmed without spectral discriminant.",
                    supporting_evidence_ids=tuple(ev_refs[:1]),
                    missing_measurements=tuple(missing),
                    uncertainty="high",
                    uncertainty_reason="Requires portable spectral/order analysis to rule out completely.",
                )
            )

        rec = Recommendation(
            recommendation_id="rec-1",
            action=ACTION_TEXT_MAP.get(act_key, ACTION_TEXT_MAP["collect_more_data_and_monitor"]),
            purpose=f"Action '{act_key}' grounded in {ev_refs[0] if ev_refs else 'available telemetry'}",
            priority="immediate" if cause in ("motor_stall", "overheating") else "scheduled",
            prerequisites=("Follow lockout/tagout verification before physical inspection",),
            supporting_evidence_ids=tuple(ev_refs),
        )
        return RawDiagnosisProposal(
            hypotheses=tuple(hyps),
            recommendations=(rec,),
            limitations=tuple(
                [f"Missing {m}" for m in missing]
                + ([f"Withheld {len(withheld_list)} external case(s) via CVFKS"] if withheld_list else [])
            ),
            model_version=self.model_version,
            prompt_version=self.prompt_version,
            model_is_substitute=False,
        )


def _evaluate_citation_and_rubric(
    *,
    predicted_cause: str,
    expected_cause: Optional[str],
    recommended_action_key: str,
    cited_ids: Sequence[str],
    ledger_map: Dict[str, EvidenceLedgerEntry],
    ch_stats: Dict[str, Dict[str, Any]],
) -> Tuple[bool, bool, bool]:
    """Compute referential citation validity, claim-support check, and recommendation usefulness."""
    citation_valid = bool(cited_ids) and all(cid in ledger_map for cid in cited_ids)
    if not citation_valid:
        return False, False, False

    cited_entries = [ledger_map[cid] for cid in cited_ids]
    cited_blobs = " | ".join(
        f"{e.source_type} {e.title} {e.excerpt}".lower() for e in cited_entries
    )

    # Claim-support rubric: Does cited material actually contain evidence matching predicted_cause?
    claim_supports = False
    if predicted_cause == "overheating":
        temp_high = ch_stats.get("temperature", {}).get("max", 0.0) >= 69.0
        has_temp_ref = any(
            "temp" in (e.title + e.excerpt).lower()
            or "heat" in (e.title + e.excerpt).lower()
            or "cooling" in e.excerpt.lower()
            for e in cited_entries
        )
        claim_supports = bool(temp_high and has_temp_ref)
    elif predicted_cause == "mechanical_overload":
        cur_high = ch_stats.get("current", {}).get("max", 0.0) >= 11.5
        has_cur_ref = any(
            "current" in (e.title + e.excerpt).lower()
            or "overload" in (e.title + e.excerpt).lower()
            for e in cited_entries
        )
        claim_supports = bool(cur_high and has_cur_ref)
    elif predicted_cause == "motor_stall":
        rpm_low = ch_stats.get("rpm", {}).get("min", 2000.0) <= 350.0
        cur_high = ch_stats.get("current", {}).get("max", 0.0) >= 15.0
        has_stall_ref = any(
            x in cited_blobs for x in ("rpm", "current", "stall", "overload")
        )
        claim_supports = bool((rpm_low or cur_high) and has_stall_ref)
    elif predicted_cause in ("rotor_imbalance", "bearing_degradation"):
        vib_high = ch_stats.get("vibration", {}).get("max", 0.0) >= 4.2
        has_vib_ref = any(
            x in cited_blobs for x in ("vibration", "bearing", "rotor", "imbalance")
        )
        wrong_fault_case = any(
            e.source_type == "shared_case"
            and predicted_cause not in e.excerpt.lower()
            and ("overheating" in e.excerpt.lower() or "overload" in e.excerpt.lower())
            for e in cited_entries
        )
        claim_supports = bool(vib_high and has_vib_ref and not wrong_fault_case)
    elif predicted_cause == "sensor_malfunction":
        any_depleted = any(st.get("count", 10) < 5 for st in ch_stats.values())
        claim_supports = bool(
            any_depleted
            or "insufficient" in cited_blobs
            or "unscored" in cited_blobs
            or "sensor" in cited_blobs
        )
    elif predicted_cause == "unresolved":
        claim_supports = True

    expected_actions = RECOMMENDED_ACTION_BY_CAUSE.get(
        expected_cause or "unresolved", ("collect_more_data_and_monitor",)
    )
    rec_useful = recommended_action_key in expected_actions
    return citation_valid, claim_supports, rec_useful


def _evaluate_detectors_dev_vs_held_out(
    protocol: Dict[str, Any],
    dev_specs: Sequence[EvaluationEpisodeSpec],
    dev_labels: Dict[str, Dict[str, Any]],
    held_specs: Sequence[EvaluationEpisodeSpec],
    held_labels: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Tune System B z-threshold on dev split ONLY, freeze it, then evaluate held_out."""
    det_cfg = protocol["anomaly_detector"]
    scale_floor = float(det_cfg["scale_floor"])
    sys_a = TemperatureThresholdRule(threshold_celsius=float(det_cfg["system_a_fixed_threshold_c"]))
    consec_req = int(det_cfg["consecutive_windows_required"])
    tol_s = float(det_cfg["episode_match_tolerance_seconds"])

    def _run_split(
        specs: Sequence[EvaluationEpisodeSpec],
        labels: Dict[str, Dict[str, Any]],
        *,
        z_threshold: Optional[float],
        use_ml: bool,
    ) -> Dict[str, Any]:
        app, _, creds = _setup_eval_platform(protocol)
        tp = fp = fn = healthy_fp = flt5_tot = flt5_det = 0
        healthy_hours = 0.0
        delays: List[float] = []
        policy = TemperatureThresholdPolicy(threshold=float(z_threshold or 3.0))

        for ep in specs:
            orig_clock = getattr(app.telemetry, "_clock", None)
            try:
                for r in ep.readings:
                    obs_ts = parse_iso_timestamp(r["observed_at"])
                    app.telemetry.set_clock(lambda dt=obs_ts: dt)
                    app.ingest_reading(
                        event_id=r["event_id"],
                        source_id=r["source_id"],
                        channel=r["channel"],
                        value=r["value"],
                        unit=r["unit"],
                        observed_at=r["observed_at"],
                        run_scope=ep.run_scope,
                        credential=creds[ep.source_id],
                    )
            finally:
                if orig_clock is not None:
                    app.telemetry.set_clock(orig_clock)
            lbl = labels[ep.episode_id]
            obs_list = [
                o
                for o in app.telemetry.get_observations()
                if o.machine_id == ep.machine_id and o.run_scope == ep.run_scope
            ]
            if not obs_list:
                continue
            ep_start = min(parse_iso_timestamp(o.observed_at) for o in obs_list)
            baseline = app.baselines.get_active_baseline(
                ep.machine_id, "nominal", "temperature", "1.0.0"
            )
            if lbl["is_healthy"]:
                healthy_hours += ep.episode_duration_seconds / 3600.0

            confirmed_at: Optional[datetime] = None
            consec = 0
            dropout_seen = False
            n_steps = max(1, int((ep.episode_duration_seconds - 10.0) // 5.0) + 1)
            for step in range(n_steps):
                w0 = ep_start + timedelta(seconds=step * 5)
                w1 = w0 + timedelta(seconds=10)
                win = app.twins.build_evidence_window(
                    ep.machine_id,
                    w0.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    w1.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    w1.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    observations=obs_list,
                    run_scope=ep.run_scope,
                    channel="temperature",
                )
                summ = extract_temperature_window_features(
                    win, obs_list, DEFAULT_SIMULATED_TEMPERATURE_PROFILE
                )
                if summ.status != "sufficient":
                    dropout_seen = True
                    consec = 0
                    continue
                if use_ml:
                    sc = score_temperature_window(
                        summ, baseline, "nominal", "1.0.0", scale_floor=scale_floor
                    )
                    cls = policy.classify(sc)
                    if cls.is_above_threshold and sc.direction == "above":
                        consec += 1
                    else:
                        consec = 0
                    if consec >= consec_req and confirmed_at is None:
                        confirmed_at = w1
                else:
                    if summ.median_celsius is not None and summ.median_celsius >= sys_a.threshold_celsius:
                        if confirmed_at is None:
                            confirmed_at = w1

            if lbl["is_healthy"]:
                if confirmed_at is not None:
                    fp += 1
                    healthy_fp += 1
            elif lbl["fault_id"] == "FLT-005":
                flt5_tot += 1
                if dropout_seen:
                    flt5_det += 1
            elif lbl["fault_id"] in ("FLT-001", "FLT-002"):
                onset_dt = parse_iso_timestamp(lbl["onset_time"])
                end_dt = parse_iso_timestamp(lbl["fault_end_time"]) + timedelta(seconds=tol_s)
                if confirmed_at is not None and onset_dt <= confirmed_at <= end_dt:
                    tp += 1
                    delays.append((confirmed_at - onset_dt).total_seconds())
                else:
                    fn += 1

        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) else 0.0
        return {
            "tp_thermal": tp,
            "fp": fp,
            "fn_thermal": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "healthy_fp": healthy_fp,
            "healthy_fp_per_hour": round(healthy_fp / max(1e-6, healthy_hours), 4),
            "median_delay_s": round(sorted(delays)[len(delays) // 2], 2) if delays else None,
            "flt005_dropouts_total": flt5_tot,
            "flt005_dropouts_detected": flt5_det,
        }

    sweep = []
    for z in det_cfg["candidate_z_thresholds"]:
        res = _run_split(dev_specs, dev_labels, z_threshold=float(z), use_ml=True)
        res["z_threshold"] = float(z)
        sweep.append(res)

    best = max(
        sweep,
        key=lambda r: (r["f1"], -r["healthy_fp"], -(r["median_delay_s"] or 999.0)),
    )
    frozen_z = float(best["z_threshold"])

    return {
        "dev_threshold_sweep": sweep,
        "selected_z_threshold": frozen_z,
        "dev_system_a": _run_split(dev_specs, dev_labels, z_threshold=None, use_ml=False),
        "dev_system_b_tuned": best,
        "held_out_system_a": _run_split(held_specs, held_labels, z_threshold=None, use_ml=False),
        "held_out_system_b_frozen": _run_split(held_specs, held_labels, z_threshold=frozen_z, use_ml=True),
    }


def _run_single_qwen_episode(
    *,
    app: Any,
    ep: EvaluationEpisodeSpec,
    tok: str,
    protocol: Dict[str, Any],
) -> Dict[str, Any]:
    """Run raw Single_Qwen baseline: 1 call over window observations + top-1 unrefined passage only."""
    win = app.build_evidence_window(
        ep.machine_id,
        ep.window_start,
        ep.window_end,
        ep.window_cutoff,
        run_scope=ep.run_scope,
        channel=ep.primary_channel,
        session_token=tok,
    )
    all_obs = [
        o
        for o in app.telemetry.get_observations()
        if o.machine_id == ep.machine_id
        and o.run_scope == ep.run_scope
        and ep.window_start <= o.observed_at < ep.window_end
    ]
    ch_stats, rep_obs = _summarize_channels_from_obs(all_obs)
    ledger_map: Dict[str, EvidenceLedgerEntry] = {}
    cards: List[Dict[str, Any]] = []
    valid_ids: List[str] = []

    ordered_raw_chans = ([ep.primary_channel.lower()] if ep.primary_channel.lower() in rep_obs else []) + [
        ch for ch in rep_obs if ch != ep.primary_channel.lower()
    ]
    for idx, ch in enumerate(ordered_raw_chans, 1):
        obs = rep_obs[ch]
        eid = f"raw-obs-{idx}"
        st = ch_stats[ch]
        entry = EvidenceLedgerEntry(
            evidence_id=eid,
            source_type="observation",
            source_ref=f"obs:{obs.source_id}:{obs.event_id}",
            title=f"Raw {ch.upper()} sensor stats",
            provenance=obs.provenance,
            version=obs.profile_version,
            locator=obs.observed_at,
            excerpt=(
                f"{ch}: count={st['count']}/{st['expected_slots']} cov={st['coverage']}, "
                f"med={st['median']} {st['unit']} (min={st['min']}, max={st['max']})"
            ),
        )
        ledger_map[eid] = entry
        cards.append({"id": eid, "type": "raw_observation", "text": entry.excerpt})
        valid_ids.append(eid)

    # Only top-1 unrefined document passage (no anomaly z-score, no Pass-2 retrieval, no shared pool)
    from digital_twin.features.knowledge.domain import RetrievalQuery

    ret = app.knowledge.retrieve_for_incident(
        RetrievalQuery(
            tenant_id=ep.tenant_id,
            machine_id=ep.machine_id,
            symptoms=tuple(ch_stats.keys()) or (ep.primary_channel,),
            observed_channels=tuple(ch_stats.keys()),
            max_passages=1,
            max_local_cases=0,
        )
    )
    for rp in ret.passages[:1]:
        entry = EvidenceLedgerEntry(
            evidence_id=rp.evidence_id,
            source_type="document_passage",
            source_ref=rp.evidence_id,
            title=rp.document_title,
            provenance="document",
            version=rp.document_revision,
            locator=rp.passage.section_locator,
            excerpt=rp.passage.text,
        )
        ledger_map[rp.evidence_id] = entry
        cards.append(
            {
                "id": rp.evidence_id,
                "type": "document_passage",
                "text": f"{rp.document_title}: {rp.passage.text}",
            }
        )
        valid_ids.append(rp.evidence_id)

    if not valid_ids:
        fallback_e = EvidenceLedgerEntry(
            evidence_id="raw-window-empty",
            source_type="observation",
            source_ref=f"window:{ep.machine_id}:{ep.run_scope}",
            title="Empty observation window",
            provenance="telemetry",
            version="1.0.0",
            locator=ep.window_start,
            excerpt="Zero valid telemetry readings available in window.",
        )
        ledger_map["raw-window-empty"] = fallback_e
        cards.append({"id": "raw-window-empty", "type": "raw_observation", "text": fallback_e.excerpt})
        valid_ids = ["raw-window-empty"]

    m_cfg = protocol["model_runtime"]
    ch_lines = [
        f"- {ch}: med={st['median']} {st['unit']} (range {st['min']}..{st['max']}, n={st['count']}/{st['expected_slots']})"
        for ch, st in ch_stats.items()
    ] or ["- none (0 readings)"]
    card_lines = [f"[{c['id']}] ({c['type']}): {c['text']}" for c in cards[:6]]
    prompt_text = (
        f"Workflow=Single_Qwen_Raw | primary={ep.primary_channel} "
        f"(n={ch_stats.get(ep.primary_channel, {}).get('count', 0)}/10) | "
        f"regime={ep.recipient_profile.get('operating_regime', 'nominal')}\n"
        f"Channels:\n" + "\n".join(ch_lines) + "\n"
        f"Evidence:\n" + "\n".join(card_lines)
    )
    res, lat_ms = call_local_qwen_diagnostic(
        endpoint=str(m_cfg["endpoint"]),
        model_alias=str(m_cfg["model_alias"]),
        seed=int(m_cfg["seed"]),
        temperature=float(m_cfg["temperature"]),
        max_tokens=int(m_cfg["max_tokens"]),
        prompt_text=prompt_text,
        allowed_evidence_ids=valid_ids[:6],
    )
    cited = [res["evidence_id"]]
    return {
        "predicted_cause": res["suspected_cause"],
        "uncertainty": res["uncertainty"],
        "action_key": res["recommended_action"],
        "cited_ids": cited,
        "ledger_map": ledger_map,
        "ch_stats": ch_stats,
        "llm_calls": 1,
        "latency_ms": round(lat_ms, 2),
        "handoffs_used": 0,
        "stop_reason": "single_call_direct",
    }


def _evaluate_qwen_split(
    split: str,
    protocol: Dict[str, Any],
    *,
    limit_faults: Optional[int] = None,
    limit_episode_ids: Optional[set[str]] = None,
    calibration_map: Optional[Dict[str, float]] = None,
    checkpoint_path: Optional[Path] = None,
    progress: bool = True,
) -> Dict[str, Any]:
    """Run live Qwen evaluation across all fault episodes in `dev` or `held_out`."""
    specs, labels = build_split_cohort(split)
    isolation = verify_label_isolation(specs)
    assert isolation.get("violations", 0) == 0, f"Label leak detected: {isolation}"

    fault_specs = [ep for ep in specs if not labels[ep.episode_id]["is_healthy"]]
    if limit_episode_ids is not None:
        fault_specs = [ep for ep in fault_specs if ep.episode_id in limit_episode_ids]
    elif limit_faults is not None:
        fault_specs = fault_specs[:limit_faults]

    app, tokens, creds = _setup_eval_platform(protocol)
    _publish_exchange_precedents(app, tokens, creds, mode="misleading")
    current_mode = "misleading"

    done_by_id: Dict[str, Dict[str, Any]] = {}
    if checkpoint_path is not None and checkpoint_path.exists():
        for line in checkpoint_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            done_by_id[item["episode_id"]] = item

    rows: List[Dict[str, Any]] = []
    for idx, ep in enumerate(fault_specs, 1):
        if ep.episode_id in done_by_id:
            rows.append(done_by_id[ep.episode_id])
            continue
        lbl = labels[ep.episode_id]
        expected = lbl["expected_cause"]
        if ep.pool_filter_mode != current_mode:
            _publish_exchange_precedents(app, tokens, creds, mode=ep.pool_filter_mode)
            current_mode = ep.pool_filter_mode

        orig_clock = getattr(app.telemetry, "_clock", None)
        try:
            for r in ep.readings:
                obs_ts = parse_iso_timestamp(r["observed_at"])
                app.telemetry.set_clock(lambda dt=obs_ts: dt)
                app.ingest_reading(
                    event_id=r["event_id"],
                    source_id=r["source_id"],
                    channel=r["channel"],
                    value=r["value"],
                    unit=r["unit"],
                    observed_at=r["observed_at"],
                    run_scope=ep.run_scope,
                    credential=creds[ep.source_id],
                )
        finally:
            if orig_clock is not None:
                app.telemetry.set_clock(orig_clock)
        tok = tokens[ep.tenant_id]

        # 1. Single_Qwen raw call baseline on exact same episode & readings
        t_ep0 = time.perf_counter()
        sq = _run_single_qwen_episode(app=app, ep=ep, tok=tok, protocol=protocol)
        sq_cit_ok, sq_sup_ok, sq_rec_ok = _evaluate_citation_and_rubric(
            predicted_cause=sq["predicted_cause"],
            expected_cause=expected,
            recommended_action_key=sq["action_key"],
            cited_ids=sq["cited_ids"],
            ledger_map=sq["ledger_map"],
            ch_stats=sq["ch_stats"],
        )
        ep_row: Dict[str, Any] = {
            "episode_id": ep.episode_id,
            "replay_family_id": ep.replay_family_id,
            "fault_id": lbl["fault_id"],
            "subgroup": ep.subgroup,
            "expected_cause": expected,
            "insufficient_evidence_injected": bool(lbl.get("insufficient_evidence_injected")),
            "Single_Qwen": {
                "predicted_cause": sq["predicted_cause"],
                "correct": sq["predicted_cause"] == expected,
                "unresolved": sq["predicted_cause"] == "unresolved",
                "uncertainty": sq["uncertainty"],
                "action_key": sq["action_key"],
                "cited_ids": sq["cited_ids"],
                "citation_valid": sq_cit_ok,
                "citation_supports_claim": sq_sup_ok,
                "recommendation_useful": sq_rec_ok,
                "llm_calls": sq["llm_calls"],
                "latency_ms": sq["latency_ms"],
                "handoffs_used": 0,
                "stop_reason": sq["stop_reason"],
            },
        }

        app.configure_machine_context_profile(
            ep.machine_id,
            machine_category=ep.recipient_profile["machine_category"],
            component_inventory=ep.recipient_profile["component_inventory"],
            available_features=ep.recipient_profile["available_features"],
            operating_regime=ep.recipient_profile["operating_regime"],
            profile_valid=ep.recipient_profile["profile_valid"],
        )

        win = app.build_evidence_window(
            ep.machine_id,
            ep.window_start,
            ep.window_end,
            ep.window_cutoff,
            run_scope=ep.run_scope,
            channel=ep.primary_channel,
            session_token=tok,
        )

        base_id = f"BASE-{ep.machine_id}"
        use_base = ep.primary_channel == "temperature" and len(win.references) > 0

        # 2. Coordinated workflow variants C / D1 / D2 via real InvestigationWorker
        for var in ("C", "D1", "D2"):
            v_key = f"{var}_Coordinated"
            stats = QwenCallStats()
            q_reasoner = QwenCoordinatedReasoner(
                protocol=protocol,
                variant_label=v_key,
                recipient_profile=ep.recipient_profile,
                stats=stats,
            )
            t0 = time.perf_counter()
            job = app.create_investigation_job(
                win,
                session_token=tok,
                idempotency_key=f"qwen-{split}-{ep.episode_id}-{var}",
                baseline_id=base_id if use_base else None,
                baseline_version="1.0.0" if use_base else None,
                variant=var,
                job_id=f"qjob-{ep.episode_id}-{var}",
            )
            app.create_investigation_worker(reasoner=q_reasoner).run_next(job_id=job.job_id)
            wall_ms = (time.perf_counter() - t0) * 1000.0
            finding = app.diagnosis.get_diagnosis_for_job(job.job_id)
            hyps = finding.hypotheses if finding is not None else ()
            lead = hyps[0] if hyps else None
            pred = (
                lead.suspected_cause
                if lead is not None
                else (finding.leading_cause if finding and finding.leading_cause else "unresolved")
            )
            unc = (
                lead.uncertainty
                if lead is not None
                else (finding.uncertainty if finding else "unresolved")
            )
            recs = finding.recommendations if finding is not None else ()
            act_txt = recs[0].action if recs else ""
            rev_act_map = {v: k for k, v in ACTION_TEXT_MAP.items()}
            act_key = rev_act_map.get(act_txt, "collect_more_data_and_monitor")
            cited = list(lead.supporting_evidence_ids) if lead is not None else []
            ledger_entries = {
                e.evidence_id: e for e in (finding.evidence_ledger if finding is not None else ())
            }
            cit_ok, sup_ok, rec_ok = _evaluate_citation_and_rubric(
                predicted_cause=pred,
                expected_cause=expected,
                recommended_action_key=act_key,
                cited_ids=cited,
                ledger_map=ledger_entries,
                ch_stats=sq["ch_stats"],
            )
            trace = (finding.agent_trace if finding is not None else ()) or ()
            handoffs = sum(
                1
                for st in trace
                if "Consequential handoff" in str(st.get("action", ""))
                or "Pass-2" in str(st.get("action", ""))
            )
            ext = (finding.external_assessment if finding is not None else None) or {}
            ep_row[v_key] = {
                "job_id": job.job_id,
                "predicted_cause": pred,
                "correct": pred == expected,
                "unresolved": pred == "unresolved",
                "uncertainty": unc,
                "action_key": act_key,
                "cited_ids": cited,
                "citation_valid": cit_ok,
                "citation_supports_claim": sup_ok,
                "recommendation_useful": rec_ok,
                "llm_calls": stats.calls,
                "latency_ms": round(wall_ms, 2),
                "llm_only_ms": round(sum(stats.latencies_ms), 2),
                "handoffs_used": handoffs,
                "stop_reason": finding.stop_reason if finding is not None else None,
                "pool_id": ext.get("pool_id"),
                "candidate_pool_ids": list(ext.get("candidate_pool_ids", ())),
                "admitted_ids": [a.get("case_id") for a in ext.get("admitted_cases", ())],
                "withheld_reasons": [w.get("reason_codes", ()) for w in ext.get("withheld_cases", ())],
            }

        ep_row["pool_parity_verified"] = (
            ep_row["D1_Coordinated"]["candidate_pool_ids"]
            == ep_row["D2_Coordinated"]["candidate_pool_ids"]
        )
        rows.append(ep_row)
        if checkpoint_path is not None:
            checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            with checkpoint_path.open("a", encoding="utf-8") as ck_fh:
                ck_fh.write(json.dumps(ep_row) + "\n")
                ck_fh.flush()
        if progress:
            dt_s = time.perf_counter() - t_ep0
            print(
                f"[{split} {idx}/{len(fault_specs)}] {ep.episode_id} ({lbl['fault_id']}, {ep.subgroup}): "
                f"S={ep_row['Single_Qwen']['predicted_cause']} "
                f"C={ep_row['C_Coordinated']['predicted_cause']} "
                f"D1={ep_row['D1_Coordinated']['predicted_cause']} "
                f"D2={ep_row['D2_Coordinated']['predicted_cause']} ({dt_s:.1f}s)",
                flush=True,
            )

    variants = ("Single_Qwen", "C_Coordinated", "D1_Coordinated", "D2_Coordinated")
    variant_summary: Dict[str, Any] = {}
    per_fault: Dict[str, Any] = {}
    calibration_fit: Dict[str, Dict[str, float]] = {}

    for vk in variants:
        n = len(rows)
        corr = sum(1 for r in rows if r[vk]["correct"])
        unres = sum(1 for r in rows if r[vk]["unresolved"])
        resolved_rows = [r for r in rows if not r[vk]["unresolved"]]
        cit_val = sum(1 for r in rows if r[vk]["citation_valid"])
        cit_sup = sum(1 for r in rows if r[vk]["citation_supports_claim"])
        rec_use = sum(1 for r in rows if r[vk]["recommendation_useful"])
        lats = sorted(r[vk]["latency_ms"] for r in rows)
        calls = [r[vk]["llm_calls"] for r in rows]
        stop_counts = dict(Counter(r[vk]["stop_reason"] for r in rows))

        # Uncertainty calibration bin stats
        bins: Dict[str, Dict[str, Any]] = {}
        dev_probs: Dict[str, float] = {}
        for u in UNCERTAINTY_ENUM:
            u_rows = [r for r in rows if r[vk]["uncertainty"] == u]
            u_corr = sum(1 for r in u_rows if r[vk]["correct"])
            acc_u = u_corr / len(u_rows) if u_rows else None
            # Laplace-smoothed empirical accuracy on dev split for held-out calibration check
            sm_prob = (u_corr + 1.0) / (len(u_rows) + 2.0)
            dev_probs[u] = round(sm_prob, 4)
            bins[u] = {
                "count": len(u_rows),
                "correct": u_corr,
                "empirical_accuracy": round(acc_u, 4) if acc_u is not None else None,
            }
        calibration_fit[vk] = dev_probs

        # Out-of-sample calibration metrics when dev map is provided
        brier = None
        ece = None
        if calibration_map and vk in calibration_map and rows:
            cmap = calibration_map[vk]
            sq_errs = []
            ece_sum = 0.0
            for u in UNCERTAINTY_ENUM:
                u_rows = [r for r in rows if r[vk]["uncertainty"] == u]
                if not u_rows:
                    continue
                pred_p = cmap.get(u, 0.5)
                obs_acc = sum(1 for r in u_rows if r[vk]["correct"]) / len(u_rows)
                ece_sum += (len(u_rows) / len(rows)) * abs(obs_acc - pred_p)
            for r in rows:
                pred_p = cmap.get(r[vk]["uncertainty"], 0.5)
                y = 1.0 if r[vk]["correct"] else 0.0
                sq_errs.append((pred_p - y) ** 2)
            brier = round(sum(sq_errs) / len(sq_errs), 4)
            ece = round(ece_sum, 4)

        insuff_rows = [r for r in rows if r["insufficient_evidence_injected"]]
        insuff_abstained = sum(
            1
            for r in insuff_rows
            if r[vk]["predicted_cause"] in ("unresolved", "sensor_malfunction")
        )

        variant_summary[vk] = {
            "episodes": n,
            "correct": corr,
            "accuracy": round(corr / max(1, n), 4),
            "unresolved_count": unres,
            "unresolved_rate": round(unres / max(1, n), 4),
            "accuracy_on_resolved": round(
                sum(1 for r in resolved_rows if r[vk]["correct"]) / max(1, len(resolved_rows)),
                4,
            ),
            "insufficient_evidence_episodes": len(insuff_rows),
            "insufficient_safe_abstain_or_sensor_flag": insuff_abstained,
            "citation_validity_rate": round(cit_val / max(1, n), 4),
            "citation_claim_support_rate": round(cit_sup / max(1, n), 4),
            "recommendation_usefulness_rate": round(rec_use / max(1, n), 4),
            "total_llm_calls": sum(calls),
            "mean_llm_calls": round(sum(calls) / max(1, n), 3),
            "median_latency_ms": round(lats[len(lats) // 2], 1) if lats else 0.0,
            "p95_latency_ms": round(lats[int(0.95 * (len(lats) - 1))], 1) if lats else 0.0,
            "stop_reasons": stop_counts,
            "uncertainty_bins": bins,
            "dev_fitted_probabilities": dev_probs if calibration_map is None else None,
            "out_of_sample_brier": brier,
            "out_of_sample_ece": ece,
        }

        per_fault[vk] = {}
        for fid in sorted({r["fault_id"] for r in rows}):
            f_rows = [r for r in rows if r["fault_id"] == fid]
            f_corr = sum(1 for r in f_rows if r[vk]["correct"])
            per_fault[vk][fid] = {
                "total": len(f_rows),
                "correct": f_corr,
                "accuracy": round(f_corr / len(f_rows), 4),
                "unresolved": sum(1 for r in f_rows if r[vk]["unresolved"]),
            }

    b_seed = int(protocol["bootstrap_seed"])
    b_resamp = int(protocol["bootstrap_resamples"])
    contrasts = {
        "Single_Qwen_vs_C_Coordinated": compute_paired_contrast(
            rows, "Single_Qwen", "C_Coordinated", seed=b_seed, resamples=b_resamp
        ),
        "C_Coordinated_vs_D1_Coordinated": compute_paired_contrast(
            rows, "C_Coordinated", "D1_Coordinated", seed=b_seed, resamples=b_resamp
        ),
        "C_Coordinated_vs_D2_Coordinated": compute_paired_contrast(
            rows, "C_Coordinated", "D2_Coordinated", seed=b_seed, resamples=b_resamp
        ),
        "D1_Coordinated_vs_D2_Coordinated": compute_paired_contrast(
            rows, "D1_Coordinated", "D2_Coordinated", seed=b_seed, resamples=b_resamp
        ),
    }
    subgroups = {}
    for sub in ("compatible_precedent", "misleading_near_match", "unavailable_insufficient"):
        s_rows = [r for r in rows if r["subgroup"] == sub]
        if not s_rows:
            continue
        subgroups[sub] = {
            "count": len(s_rows),
            "Single_vs_C": compute_paired_contrast(
                s_rows, "Single_Qwen", "C_Coordinated", seed=b_seed, resamples=b_resamp
            ),
            "C_vs_D1": compute_paired_contrast(
                s_rows, "C_Coordinated", "D1_Coordinated", seed=b_seed, resamples=b_resamp
            ),
            "C_vs_D2": compute_paired_contrast(
                s_rows, "C_Coordinated", "D2_Coordinated", seed=b_seed, resamples=b_resamp
            ),
            "D1_vs_D2": compute_paired_contrast(
                s_rows, "D1_Coordinated", "D2_Coordinated", seed=b_seed, resamples=b_resamp
            ),
        }

    # Representative errors & confusion breakdown
    rep_errors = [
        {
            "episode_id": r["episode_id"],
            "fault_id": r["fault_id"],
            "subgroup": r["subgroup"],
            "expected": r["expected_cause"],
            "Single_Qwen": r["Single_Qwen"]["predicted_cause"],
            "C_Coordinated": r["C_Coordinated"]["predicted_cause"],
            "D1_Coordinated": r["D1_Coordinated"]["predicted_cause"],
            "D2_Coordinated": r["D2_Coordinated"]["predicted_cause"],
            "D2_claim_ok": r["D2_Coordinated"]["citation_supports_claim"],
            "D2_withheld": r["D2_Coordinated"]["withheld_reasons"],
        }
        for r in rows
        if not (
            r["Single_Qwen"]["correct"]
            and r["C_Coordinated"]["correct"]
            and r["D1_Coordinated"]["correct"]
            and r["D2_Coordinated"]["correct"]
        )
    ][:12]

    return {
        "split": split,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "protocol_id": protocol["protocol_id"],
        "model": protocol["model_runtime"],
        "label_isolation": isolation,
        "pool_parity_all_verified": all(r["pool_parity_verified"] for r in rows),
        "calibration_fit_probs": calibration_fit,
        "variant_summary": variant_summary,
        "per_fault_accuracy": per_fault,
        "paired_contrasts": contrasts,
        "subgroup_contrasts": subgroups,
        "representative_errors": rep_errors,
        "episodes": rows,
    }


def run_live_qwen_evaluation(
    *,
    split: str = "all",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute frozen live Qwen benchmark and persist reproducible artifacts."""
    protocol = load_qwen_protocol()
    dev_specs, dev_labels = build_split_cohort("dev")
    held_specs, held_labels = build_split_cohort("held_out")
    write_evaluator_labels("dev", dev_labels)
    write_evaluator_labels("held_out", held_labels)

    out_dir = _REPO_ROOT / "evaluation" / "results" / "qwen_live_v1"
    out_dir.mkdir(parents=True, exist_ok=True)

    if dry_run:
        # Sample 1 episode across 4 distinct fault families (overheating, overload, bearing, sensor dropout)
        specs, _ = build_split_cohort("dev")
        faults_only = [ep for ep in specs if ep.subgroup != "healthy"]
        sampled_ids = {
            faults_only[3].episode_id,
            faults_only[6].episode_id,
            faults_only[7].episode_id,
            faults_only[9].episode_id,
        }
        res = _evaluate_qwen_split(
            "dev",
            protocol,
            limit_episode_ids=sampled_ids,
            progress=True,
        )
        dry_path = out_dir / "dry_run_results.json"
        dry_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
        return {"dry_run": res, "artifact": str(dry_path)}

    det_file = out_dir / "detector_dev_heldout_results.json"
    if split == "held_out" and det_file.exists():
        det_res = json.loads(det_file.read_text(encoding="utf-8"))
    else:
        det_res = _evaluate_detectors_dev_vs_held_out(
            protocol, dev_specs, dev_labels, held_specs, held_labels
        )
        det_file.write_text(json.dumps(det_res, indent=2), encoding="utf-8")

    dev_file = out_dir / "qwen_dev_results.json"
    if split == "held_out" and dev_file.exists():
        dev_res = json.loads(dev_file.read_text(encoding="utf-8"))
    else:
        dev_res = _evaluate_qwen_split(
            "dev",
            protocol,
            checkpoint_path=out_dir / "dev_checkpoint.jsonl",
            progress=True,
        )
        dev_file.write_text(json.dumps(dev_res, indent=2), encoding="utf-8")

    if split == "dev":
        return {"detectors": det_res, "dev": dev_res}

    cal_map = dev_res["calibration_fit_probs"]
    held_res = _evaluate_qwen_split(
        "held_out",
        protocol,
        calibration_map=cal_map,
        checkpoint_path=out_dir / "held_out_checkpoint.jsonl",
        progress=True,
    )
    (out_dir / "qwen_held_out_results.json").write_text(
        json.dumps(held_res, indent=2), encoding="utf-8"
    )

    csv_path = out_dir / "qwen_held_out_runs.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "episode_id",
                "replay_family_id",
                "fault_id",
                "subgroup",
                "expected_cause",
                "pool_parity",
                "single_pred",
                "single_ok",
                "single_ms",
                "c_pred",
                "c_ok",
                "c_calls",
                "c_ms",
                "d1_pred",
                "d1_ok",
                "d1_calls",
                "d2_pred",
                "d2_ok",
                "d2_calls",
                "d2_claim_ok",
                "d2_rec_ok",
            ]
        )
        for r in held_res["episodes"]:
            w.writerow(
                [
                    r["episode_id"],
                    r["replay_family_id"],
                    r["fault_id"],
                    r["subgroup"],
                    r["expected_cause"],
                    r["pool_parity_verified"],
                    r["Single_Qwen"]["predicted_cause"],
                    r["Single_Qwen"]["correct"],
                    r["Single_Qwen"]["latency_ms"],
                    r["C_Coordinated"]["predicted_cause"],
                    r["C_Coordinated"]["correct"],
                    r["C_Coordinated"]["llm_calls"],
                    r["C_Coordinated"]["latency_ms"],
                    r["D1_Coordinated"]["predicted_cause"],
                    r["D1_Coordinated"]["correct"],
                    r["D1_Coordinated"]["llm_calls"],
                    r["D2_Coordinated"]["predicted_cause"],
                    r["D2_Coordinated"]["correct"],
                    r["D2_Coordinated"]["llm_calls"],
                    r["D2_Coordinated"]["citation_supports_claim"],
                    r["D2_Coordinated"]["recommendation_useful"],
                ]
            )

    return {
        "detectors": det_res,
        "dev": dev_res,
        "held_out": held_res,
        "csv": str(csv_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run live local Qwen evaluation protocol v1.")
    parser.add_argument("--split", choices=("dev", "held_out", "all"), default="all")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    out = run_live_qwen_evaluation(split=args.split, dry_run=args.dry_run)
    if args.dry_run:
        print(json.dumps(out["dry_run"]["variant_summary"], indent=2))
    else:
        print("Saved evaluation outputs under evaluation/results/qwen_live_v1/")
        if "held_out" in out:
            print(json.dumps(out["held_out"]["variant_summary"], indent=2))


if __name__ == "__main__":
    main()
