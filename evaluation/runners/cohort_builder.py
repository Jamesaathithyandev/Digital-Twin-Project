"""Deterministic multi-tenant cohort builder with strict evaluator-only label isolation.

CDT Stage 11 (Document 016 §2-3):
- Uses existing simulation fault generators (FLT-001..FLT-006 + healthy) with separated seeds
  and disjoint parent replay families across training, development pilot, and held-out cohorts.
- Writes ground-truth labels strictly to gitignored `evaluation/labels/` — NEVER embedding
  label answers into telemetry streams, knowledge passages, case signatures, or run scopes.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_SRC = str(_REPO_ROOT / "backend" / "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from digital_twin.features.simulation.bearing import (
    BearingDegradationScenarioConfig,
    BearingDegradationScenarioGenerator,
)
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
from digital_twin.features.simulation.stall import (
    MotorStallScenarioConfig,
    MotorStallScenarioGenerator,
)

FAULT_TO_CAUSE = {
    "FLT-001": "overheating",
    "FLT-002": "mechanical_overload",
    "FLT-003": "rotor_imbalance",
    "FLT-004": "bearing_degradation",
    "FLT-005": "sensor_malfunction",
    "FLT-006": "motor_stall",
}

ALL_FAULTS = ("FLT-001", "FLT-002", "FLT-003", "FLT-004", "FLT-005", "FLT-006")


@dataclass(frozen=True)
class EvaluationEpisodeSpec:
    """Blind target episode definition (excludes ground-truth cause labels)."""

    episode_id: str
    split: str  # "dev" or "held_out"
    replay_family_id: str
    tenant_id: str
    machine_id: str
    source_id: str
    run_scope: str
    primary_channel: str
    subgroup: str  # "compatible_precedent", "misleading_near_match", "unavailable_insufficient", "healthy"
    window_start: str
    window_end: str
    window_cutoff: str
    has_sparse_local_history: bool
    recipient_profile: Dict[str, Any]
    pool_filter_mode: str  # "normal", "empty_pool", "misleading_vibration"
    readings: Tuple[Dict[str, Any], ...]
    episode_duration_seconds: float


def _build_fault_readings(
    fault_id: str,
    *,
    start_time: str,
    seed: int,
    source_id: str,
    machine_id: str,
    subgroup: str,
) -> Tuple[List[Dict[str, Any]], str, float, Optional[float]]:
    """Generate clean telemetry stream & primary window specs without attaching ground-truth labels."""
    onset_s = 10.0
    duration_s = 35.0
    if fault_id == "FLT-001":
        readings = OverheatingScenarioGenerator(
            OverheatingScenarioConfig(
                start_time=start_time,
                duration_seconds=duration_s,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset_s,
                temperature_rise=24.0,
            )
        ).generate()
        primary_ch = "temperature"
    elif fault_id == "FLT-002":
        readings = MechanicalOverloadScenarioGenerator(
            MechanicalOverloadScenarioConfig(
                start_time=start_time,
                duration_seconds=duration_s,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset_s,
                current_rise=4.5,
                temperature_rise=16.0,
            )
        ).generate()
        primary_ch = "current"
    elif fault_id == "FLT-003":
        readings = RotorImbalanceScenarioGenerator(
            RotorImbalanceScenarioConfig(
                start_time=start_time,
                duration_seconds=duration_s,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset_s,
                vibration_rise=4.4,
            )
        ).generate()
        primary_ch = "vibration"
    elif fault_id == "FLT-004":
        readings = BearingDegradationScenarioGenerator(
            BearingDegradationScenarioConfig(
                start_time=start_time,
                duration_seconds=duration_s,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset_s,
                vibration_rise=4.6,
                temperature_rise=0.0 if subgroup == "compatible_precedent" else 1.5,
            )
        ).generate()
        primary_ch = "vibration"
    elif fault_id == "FLT-005":
        readings = SensorMalfunctionScenarioGenerator(
            SensorMalfunctionScenarioConfig(
                start_time=start_time,
                duration_seconds=duration_s,
                dropout_channel="temperature",
                dropout_start_seconds=12.0,
                dropout_end_seconds=34.0,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
            )
        ).generate()
        onset_s = 12.0
        primary_ch = "temperature"
    elif fault_id == "FLT-006":
        readings = MotorStallScenarioGenerator(
            MotorStallScenarioConfig(
                start_time=start_time,
                duration_seconds=duration_s,
                seed=seed,
                source_id=source_id,
                machine_id=machine_id,
                onset_seconds=onset_s,
                stall_current=46.0,
            )
        ).generate()
        primary_ch = "rpm"
    else:
        raise ValueError(f"Unknown fault_id '{fault_id}'")

    raw_list = [
        {
            "event_id": r.event_id,
            "source_id": r.source_id,
            "channel": r.channel,
            "value": r.value,
            "unit": r.unit,
            "observed_at": r.observed_at,
        }
        for r in readings
    ]
    return raw_list, primary_ch, duration_s, onset_s


def build_split_cohort(split: str) -> Tuple[List[EvaluationEpisodeSpec], Dict[str, Dict[str, Any]]]:
    """Construct blind episodes + segregated evaluator-only label dictionary for 'dev' or 'held_out'."""
    if split not in ("dev", "held_out"):
        raise ValueError("split must be 'dev' or 'held_out'")

    is_held_out = split == "held_out"
    subgroups_per_fault: Tuple[str, ...]
    if is_held_out:
        subgroups_per_fault = (
            "compatible_precedent",
            "compatible_precedent",
            "compatible_precedent",
            "compatible_precedent",
            "misleading_near_match",
            "misleading_near_match",
            "misleading_near_match",
            "misleading_near_match",
            "unavailable_insufficient",
            "unavailable_insufficient",
        )
        healthy_count = 18
        base_dt = datetime(2026, 12, 10, 0, 0, 0, tzinfo=timezone.utc)
        base_seed = 5000
    else:
        subgroups_per_fault = (
            "compatible_precedent",
            "misleading_near_match",
            "unavailable_insufficient",
        )
        healthy_count = 6
        base_dt = datetime(2026, 12, 5, 0, 0, 0, tzinfo=timezone.utc)
        base_seed = 1000

    tenants = ("org_eval_alpha", "org_eval_beta", "org_eval_gamma")
    specs: List[EvaluationEpisodeSpec] = []
    labels: Dict[str, Dict[str, Any]] = {}

    ep_idx = 0
    for f_idx, fault_id in enumerate(ALL_FAULTS):
        for s_idx, subgroup in enumerate(subgroups_per_fault):
            ep_idx += 1
            t_id = tenants[(ep_idx - 1) % len(tenants)]
            machine_idx = ((ep_idx - 1) // len(tenants)) % 2 + 1
            m_id = f"{t_id}-motor-{machine_idx}"
            src_id = f"{t_id}-src-{machine_idx}"
            ep_id = f"{split}-ep-{ep_idx:03d}"
            # Disjoint blind parent replay families across dev vs held_out (never embed fault code!)
            fam_id = f"{split}-fam-g{f_idx + 1:02d}-{(s_idx // 2) + 1:02d}"
            # Note: zero fault label text in run_scope!
            run_scope = f"replay-eval-{split}-{ep_idx:03d}"

            ep_start_dt = base_dt + timedelta(hours=ep_idx)
            start_iso = ep_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            seed = base_seed + ep_idx * 17 + f_idx

            raw_readings, primary_ch, dur_s, onset_s = _build_fault_readings(
                fault_id,
                start_time=start_iso,
                seed=seed,
                source_id=src_id,
                machine_id=m_id,
                subgroup=subgroup,
            )

            # Focus window inside steady post-onset segment; for FLT-005 span dropout transition so
            # partial valid samples (3s before dropout) remain observable alongside intact companion streams
            if fault_id == "FLT-005":
                win_start_dt = ep_start_dt + timedelta(seconds=int(onset_s - 3))
                win_end_dt = ep_start_dt + timedelta(seconds=int(onset_s + 7))
            else:
                win_start_dt = ep_start_dt + timedelta(seconds=int(onset_s + 10))
                win_end_dt = ep_start_dt + timedelta(seconds=int(onset_s + 20))
            win_start = win_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            win_end = win_end_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            # On second 'unavailable_insufficient' item per fault, withhold primary readings in window
            # (creates realistic insufficient-evidence case where C/D1/D2 should abstain as unresolved)
            insufficient_case = (
                subgroup == "unavailable_insufficient"
                and s_idx % 2 == 1
                and fault_id in ("FLT-001", "FLT-003", "FLT-005")
            )
            if insufficient_case:
                raw_readings = [
                    r
                    for r in raw_readings
                    if not (r["channel"] == primary_ch and win_start <= r["observed_at"] < win_end)
                ]

            if subgroup == "compatible_precedent":
                if fault_id == "FLT-003":
                    comp_feats = ("rpm", "temperature", "vibration", "current", "rotor_order_1x")
                else:
                    comp_feats = ("rpm", "temperature", "vibration", "current", "bearing_spectral_feature")
                rec_profile = {
                    "machine_category": "induction_motor",
                    "component_inventory": ("stator", "rotor", "bearing"),
                    "available_features": comp_feats,
                    "operating_regime": "nominal",
                    "profile_valid": True,
                }
                pool_mode = "normal"
            elif subgroup == "misleading_near_match":
                # Aggregate vibration ONLY (lacks bearing_spectral_feature) or shifted regime!
                rec_profile = {
                    "machine_category": "induction_motor",
                    "component_inventory": ("stator", "rotor", "bearing"),
                    "available_features": ("rpm", "temperature", "vibration", "current"),
                    "operating_regime": "nominal" if fault_id in ("FLT-003", "FLT-004") else "heavy_load",
                    "profile_valid": True,
                }
                pool_mode = "misleading"
            else:
                rec_profile = {
                    "machine_category": "induction_motor",
                    "component_inventory": ("stator", "rotor", "bearing"),
                    "available_features": ("rpm", "temperature", "vibration", "current"),
                    "operating_regime": "nominal",
                    "profile_valid": True,
                }
                pool_mode = "empty_pool"

            specs.append(
                EvaluationEpisodeSpec(
                    episode_id=ep_id,
                    split=split,
                    replay_family_id=fam_id,
                    tenant_id=t_id,
                    machine_id=m_id,
                    source_id=src_id,
                    run_scope=run_scope,
                    primary_channel=primary_ch,
                    subgroup=subgroup,
                    window_start=win_start,
                    window_end=win_end,
                    window_cutoff=win_end,
                    has_sparse_local_history=(ep_idx % 2 == 0),
                    recipient_profile=rec_profile,
                    pool_filter_mode=pool_mode,
                    readings=tuple(raw_readings),
                    episode_duration_seconds=dur_s,
                )
            )
            labels[ep_id] = {
                "episode_id": ep_id,
                "split": split,
                "replay_family_id": fam_id,
                "is_healthy": False,
                "fault_id": fault_id,
                "expected_cause": FAULT_TO_CAUSE[fault_id],
                "accepted_aliases": [FAULT_TO_CAUSE[fault_id]],
                "subgroup": subgroup,
                "insufficient_evidence_injected": insufficient_case,
                "onset_time": (ep_start_dt + timedelta(seconds=onset_s)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "fault_end_time": (ep_start_dt + timedelta(seconds=dur_s)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    # Healthy episodes (steady & slight load shift within normal envelope)
    for h_idx in range(1, healthy_count + 1):
        ep_idx += 1
        t_id = tenants[(h_idx - 1) % len(tenants)]
        m_id = f"{t_id}-motor-1"
        src_id = f"{t_id}-src-1"
        ep_id = f"{split}-healthy-{h_idx:03d}"
        fam_id = f"{split}-fam-healthy-{h_idx:02d}"
        run_scope = f"replay-eval-{split}-h{h_idx:03d}"
        ep_start_dt = base_dt + timedelta(hours=100 + h_idx)
        start_iso = ep_start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        changing_load = (h_idx % 3 == 0)
        readings = HealthyMotorGenerator(
            HealthyGeneratorConfig(
                start_time=start_iso,
                duration_seconds=30.0,
                reporting_interval_seconds=1.0,
                seed=base_seed + 900 + h_idx,
                source_id=src_id,
                machine_id=m_id,
                base_rpm=1710.0 if changing_load else 1750.0,
                base_temperature=63.2 if changing_load else 62.5,
                base_vibration=2.5,
                base_current=9.6 if changing_load else 9.2,
            )
        ).generate()
        raw_readings = [
            {
                "event_id": r.event_id,
                "source_id": r.source_id,
                "channel": r.channel,
                "value": r.value,
                "unit": r.unit,
                "observed_at": r.observed_at,
            }
            for r in readings
        ]
        win_start = (ep_start_dt + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        win_end = (ep_start_dt + timedelta(seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
        specs.append(
            EvaluationEpisodeSpec(
                episode_id=ep_id,
                split=split,
                replay_family_id=fam_id,
                tenant_id=t_id,
                machine_id=m_id,
                source_id=src_id,
                run_scope=run_scope,
                primary_channel="temperature",
                subgroup="healthy",
                window_start=win_start,
                window_end=win_end,
                window_cutoff=win_end,
                has_sparse_local_history=False,
                recipient_profile={
                    "machine_category": "induction_motor",
                    "component_inventory": ("stator", "rotor", "bearing"),
                    "available_features": ("rpm", "temperature", "vibration", "current"),
                    "operating_regime": "nominal",
                    "profile_valid": True,
                },
                pool_filter_mode="normal",
                readings=tuple(raw_readings),
                episode_duration_seconds=30.0,
            )
        )
        labels[ep_id] = {
            "episode_id": ep_id,
            "split": split,
            "replay_family_id": fam_id,
            "is_healthy": True,
            "fault_id": None,
            "expected_cause": None,
            "subgroup": "healthy_changing_load" if changing_load else "healthy_steady",
        }

    return specs, labels


def write_evaluator_labels(split: str, labels: Dict[str, Dict[str, Any]]) -> Path:
    """Persist ground-truth labels strictly into gitignored `evaluation/labels/`."""
    labels_dir = _REPO_ROOT / "evaluation" / "labels"
    labels_dir.mkdir(parents=True, exist_ok=True)
    out_path = labels_dir / f"{split}_labels.json"
    out_path.write_text(json.dumps(labels, indent=2, sort_keys=True), encoding="utf-8")
    return out_path
