"""End-to-end research evaluation runner implementing CDT-DOC-016 comparisons.

Executes:
- Strict label-isolation audit before any diagnostic or retrieval run.
- System A (fixed temperature threshold rule) and System B/ML (frozen robust score + two-window
  episode confirmation policy) anomaly detection evaluation over independent episodes (NFR-06).
- Matched paired C, D1, and D2 diagnostic runs starting from verified identical candidate pools.
- Paired 2x2 tables, useful & harmful reversal counts, transfer coverage, mismatch rejection,
  traceability audit (NFR-08), exact two-sided McNemar test, and clustered bootstrap CIs.
- Loopback HTTP NFR-05 ingestion-to-twin-presentation latency distribution benchmark.
"""

from __future__ import annotations

import csv
import json
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from wsgiref.simple_server import make_server

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_SRC = str(_REPO_ROOT / "backend" / "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import (
    TemperatureWindowSummary,
    extract_temperature_window_features,
)
from digital_twin.features.anomaly_detection.policies import (
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.rules import TemperatureThresholdRule
from digital_twin.features.anomaly_detection.scoring import score_temperature_window
from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    generate_healthy_stream,
)
from digital_twin.features.telemetry.service import DEFAULT_SIMULATED_TEMPERATURE_PROFILE
from digital_twin.features.twins.api import SanitizedWSGIRequestHandler
from digital_twin.features.twins.service import parse_iso_timestamp
from evaluation.runners.cohort_builder import (
    EvaluationEpisodeSpec,
    build_split_cohort,
    write_evaluator_labels,
)
from evaluation.runners.stats import compute_paired_contrast

FORBIDDEN_LABEL_STRINGS = (
    "flt-001",
    "flt-002",
    "flt-003",
    "flt-004",
    "flt-005",
    "flt-006",
    "held_out_label:",
    "ground_truth_label:",
    "evaluator_answer:",
)


def verify_label_isolation(specs: Sequence[EvaluationEpisodeSpec]) -> Dict[str, Any]:
    """Ensure evaluator labels and fault codes never appear in diagnostic or telemetry inputs."""
    leaks: List[str] = []
    for ep in specs:
        for txt in (ep.episode_id, ep.run_scope, ep.replay_family_id):
            low = txt.lower()
            if any(tok in low for tok in ("flt-00", "held_out_label", "ground_truth", "evaluator_answer")):
                leaks.append(f"Leak in metadata '{txt}' of {ep.episode_id}")
        for r in ep.readings:
            low_ev = str(r["event_id"]).lower()
            if any(tok in low_ev for tok in FORBIDDEN_LABEL_STRINGS):
                leaks.append(f"Leak in reading event_id '{r['event_id']}' of {ep.episode_id}")
    if leaks:
        raise RuntimeError(f"Label isolation audit failed: {leaks[:5]}")
    return {
        "status": "passed",
        "episodes_audited": len(specs),
        "violations": 0,
    }


def _load_protocol() -> Dict[str, Any]:
    p = _REPO_ROOT / "evaluation" / "protocols" / "pilot_protocol_v1.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _setup_eval_platform(protocol: Dict[str, Any]) -> Tuple[DigitalTwinApp, Dict[str, str], Dict[str, str]]:
    """Provision clean organizations, healthy baselines, approved manuals, and curated exchange cases."""
    now_dt = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
    app = DigitalTwinApp(clock=lambda: now_dt)

    tokens: Dict[str, str] = {}
    creds: Dict[str, str] = {}
    tenants = ("org_eval_alpha", "org_eval_beta", "org_eval_gamma", "org_eval_hub")
    for tid in tenants:
        app.register_organization(tid, f"Eval {tid}")
        uid = f"u-{tid}"
        app.register_user(uid, f"{uid}@ex.com", f"User {tid}", credentials="pw-eval")
        app.add_user_to_organization(
            uid, tid, role="organization_admin", capabilities=("engineer", "publisher")
        )
        tokens[tid] = app.sign_in(uid, "pw-eval", ttl_seconds=86400).session_token

        for idx in (1, 2):
            m_id = f"{tid}-motor-{idx}"
            s_id = f"{tid}-src-{idx}"
            cred = f"cred-{s_id}"
            creds[s_id] = cred
            app.register_machine(m_id, tid, f"{tid} Motor {idx}", session_token=tokens[tid])
            app.bind_source(
                s_id,
                m_id,
                source_type="simulated",
                permitted_channels=("rpm", "temperature", "vibration", "current"),
                credential=cred,
                session_token=tokens[tid],
            )
            # Fit healthy temperature baseline strictly from isolated pre-eval healthy training windows
            train_wins: List[CandidateWindowRecord] = []
            for w_i, med in enumerate((61.8, 62.1, 62.4), 1):
                train_wins.append(
                    CandidateWindowRecord(
                        window_id=f"w-tr-{m_id}-{w_i}",
                        episode_id=f"ep-tr-health-{w_i}",
                        machine_id=m_id,
                        operating_regime="nominal",
                        channel="temperature",
                        profile_version="1.0.0",
                        health_status="healthy",
                        review_status="reviewed",
                        summary=TemperatureWindowSummary(
                            status="sufficient",
                            machine_id=m_id,
                            run_scope=f"train-health-{m_id}-{w_i}",
                            channel="temperature",
                            window_bounds=(f"2026-12-01T0{w_i}:00:00Z", f"2026-12-01T0{w_i}:00:10Z"),
                            expected_slot_count=10,
                            valid_slot_count=10,
                            coverage=1.0,
                            median_celsius=med,
                            selected_readings_count=10,
                        ),
                    )
                )
            base_id = f"BASE-{m_id}"
            app.fit_temperature_baseline_candidate(
                windows=train_wins,
                machine_id=m_id,
                operating_regime="nominal",
                baseline_id=base_id,
                version="1.0.0",
                session_token=tokens[tid],
                save=True,
            )
            app.review_baseline_candidate(
                base_id,
                "1.0.0",
                decision="approved",
                rationale="Approved frozen evaluation baseline from healthy training data",
                session_token=tokens[tid],
            )
            app.activate_baseline(base_id, "1.0.0", session_token=tokens[tid])

    # Tenant local maintenance manual passages
        rev = app.register_document_revision(
            document_id=f"doc-{tid}-manual",
            tenant_id=tid,
            title=f"{tid} Motor Diagnostics Guide",
            revision="1.0",
            revision_id=f"rev-{tid}-1",
            approve=False,
            session_token=tokens[tid],
        )
        for p_idx, (heading, txt, chans) in enumerate(
            (
                (
                    "Thermal Overheating",
                    "Sustained housing temperature elevation above 70 C at normal supply current points to cooling obstruction.",
                    ("temperature",),
                ),
                (
                    "Mechanical Overload & Stall",
                    "High motor supply current combined with thermal rise or near-zero RPM indicates mechanical overload or motor stall.",
                    ("current", "rpm"),
                ),
                (
                    "Vibration Spectrum & Balance",
                    "Radial vibration RMS above 4.5 m/s² requires spectral envelope inspection to distinguish bearing degradation from rotor imbalance.",
                    ("vibration",),
                ),
            ),
            start=1,
        ):
            app.add_document_passage(
                revision_id=rev.revision_id,
                heading=heading,
                section_locator=f"§{p_idx}.1",
                text=txt,
                channel_tags=chans,
                passage_id=f"pas-{tid}-{p_idx}",
                session_token=tokens[tid],
            )
        app.approve_document_revision(rev.revision_id, session_token=tokens[tid])

    return app, tokens, creds


def _publish_exchange_precedents(
    app: DigitalTwinApp,
    tokens: Dict[str, str],
    creds: Dict[str, str],
    *,
    mode: str,
) -> List[Tuple[str, str]]:
    """Publish curated historical shared precedents on org_eval_hub cleanly (returning case/ver refs)."""
    # First clear any prior published cases from org_eval_hub so pool matches requested mode cleanly
    hub = "org_eval_hub"
    tok_hub = tokens[hub]
    for existing in app.exchange._repo.list_cases(status="published", owner_tenant_id=hub):
        app.withdraw_shared_case(
            existing.case_id, existing.version, reason="Evaluation fixture reset", session_token=tok_hub
        )

    if mode == "empty_pool":
        return []

    created: List[Tuple[str, str]] = []
    specs = (
        ("hub-bearing", "vibration", 7.1, "bearing_degradation", "Elevated radial vibration with outer race spectral peak under nominal steady load", ("vibration", "bearing_spectral_feature"), "Replaced drive-end ball bearing", "Vibration dropped to nominal 1.4 m/s²", "nominal"),
    )
    if mode == "normal":
        specs = specs + (
            ("hub-imbalance", "vibration", 6.6, "rotor_imbalance", "Elevated 1X rotational unbalance vibration under nominal steady load", ("vibration", "rotor_order_1x"), "Trim-balanced motor rotor assembly", "Vibration dropped below 1.8 m/s²", "nominal"),
        )
    elif mode == "misleading":
        # Add misleading heavy-load vs nominal precedents for temperature/current too
        specs = specs + (
            ("hub-overload", "temperature", 76.5, "mechanical_overload", "Sustained temperature elevation with shaft load under nominal steady speed", ("temperature", "current"), "Adjusted coupling tension under nominal load", "Reduced housing temperature", "nominal"),
            ("hub-overheat", "current", 13.8, "overheating", "Elevated supply current alongside housing thermal heating", ("temperature", "current"), "Cleared blocked fan louver", "Current returned to nominal", "nominal"),
        )

    base_t = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
    for idx, (tag, ch, val, cause, sig, crit_feats, act, out_sum, reg) in enumerate(specs, start=1):
        t0 = base_t + timedelta(hours=idx)
        unit = "m/s²" if ch == "vibration" else ("°C" if ch == "temperature" else "A")
        for sec in range(5):
            app.ingest_reading(
                event_id=f"hub-ev-{tag}-{sec}",
                source_id="org_eval_hub-src-1",
                channel=ch,
                value=val,
                unit=unit,
                observed_at=(t0 + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                run_scope=f"hub-case-{tag}",
                credential=creds["org_eval_hub-src-1"],
            )
        win = app.build_evidence_window(
            "org_eval_hub-motor-1",
            t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            (t0 + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            datetime(2026, 12, 12, 13, 0, 0, tzinfo=timezone.utc).isoformat(),
            session_token=tok_hub,
            run_scope=f"hub-case-{tag}",
            channel=ch,
        )
        hub_seq = getattr(app, "_eval_hub_seq", 0) + 1
        app._eval_hub_seq = hub_seq
        j = app.create_investigation_job(
            win,
            session_token=tok_hub,
            idempotency_key=f"hub-idem-{mode}-{tag}-{hub_seq}",
            variant="C",
            job_id=f"hub-job-{hub_seq:04d}-{tag}",
        )
        app.create_investigation_worker().run_next(job_id=j.job_id)
        rev = app.submit_investigation_review(
            j.job_id,
            decision="corrected",
            corrected_cause=cause,
            rationale=f"Approved exchange precedent for {cause}",
            fault_signature=sig,
            operating_regime=reg,
            replay_family_id=f"hub-source-fam-{idx}",
            session_token=tok_hub,
        )
        app.record_intervention_outcome(
            j.job_id,
            intervention_taken=act,
            observed_result=out_sum,
            resolved_fault=True,
            session_token=tok_hub,
        )
        prev = app.create_publication_preview(
            rev.promoted_local_case_id,
            audience_scope="all_participants",
            override_critical_features=crit_feats,
            session_token=tok_hub,
        )
        pub = app.approve_and_publish_case(
            prev.preview_id, expected_digest=prev.preview_digest, session_token=tok_hub
        )
        created.append((pub.case_id, pub.version))
    return created


def _evaluate_anomaly_detectors(
    app: DigitalTwinApp,
    specs: Sequence[EvaluationEpisodeSpec],
    labels: Dict[str, Dict[str, Any]],
    protocol: Dict[str, Any],
    tokens: Dict[str, str],
) -> Dict[str, Any]:
    """Score System A (fixed rule) and frozen ML System B/ML detector on identical telemetry streams."""
    det_cfg = protocol["anomaly_detector"]
    sys_a_rule = TemperatureThresholdRule(threshold_celsius=det_cfg["system_a_fixed_threshold_c"])
    sys_b_policy = TemperatureThresholdPolicy(threshold=det_cfg["alert_threshold"])
    consec_required = 2

    def _run_detector(use_ml: bool) -> Dict[str, Any]:
        tp = fp = fn = 0
        healthy_fp = 0
        healthy_hours = 0.0
        delays: List[float] = []
        quality_alerts_detected = 0
        flt005_total = 0

        for ep in specs:
            lbl = labels[ep.episode_id]
            obs_list = [
                o for o in app.telemetry.get_observations()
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

            # Slide 10s windows every 5s across episode duration
            confirmed_at: Optional[datetime] = None
            consec_alert = 0
            quality_drop_seen = False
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
                    quality_drop_seen = True
                    consec_alert = 0
                    continue

                if use_ml:
                    sc = score_temperature_window(
                        summ,
                        baseline,
                        "nominal",
                        "1.0.0",
                        scale_floor=det_cfg["scale_floor"],
                    )
                    cls_res = sys_b_policy.classify(sc)
                    is_alert = (
                        cls_res.is_above_threshold
                        and sc.direction == "above"
                    )
                    if is_alert:
                        consec_alert += 1
                    else:
                        consec_alert = 0
                    if consec_alert >= consec_required and confirmed_at is None:
                        confirmed_at = w1
                else:
                    if summ.median_celsius is not None and summ.median_celsius >= sys_a_rule.threshold_celsius:
                        if confirmed_at is None:
                            confirmed_at = w1

            if lbl["is_healthy"]:
                if confirmed_at is not None:
                    fp += 1
                    healthy_fp += 1
            elif lbl["fault_id"] == "FLT-005":
                flt005_total += 1
                if quality_drop_seen:
                    quality_alerts_detected += 1
            elif lbl["fault_id"] in ("FLT-001", "FLT-002"):
                # Temperature-signature mechanical/thermal fault episodes evaluated for thermal detector
                onset_dt = parse_iso_timestamp(lbl["onset_time"])
                end_dt = parse_iso_timestamp(lbl["fault_end_time"]) + timedelta(
                    seconds=det_cfg["episode_match_tolerance_seconds"]
                )
                if confirmed_at is not None and onset_dt <= confirmed_at <= end_dt:
                    tp += 1
                    delays.append((confirmed_at - onset_dt).total_seconds())
                else:
                    fn += 1

        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) else 0.0
        return {
            "tp_thermal_faults": tp,
            "fp": fp,
            "fn_thermal_faults": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "healthy_false_alerts": healthy_fp,
            "healthy_fp_per_hour": round(healthy_fp / max(1e-6, healthy_hours), 4),
            "median_confirmation_delay_seconds": round(sorted(delays)[len(delays) // 2], 2) if delays else None,
            "flt005_sensor_quality_episodes": flt005_total,
            "flt005_quality_dropouts_detected": quality_alerts_detected,
        }

    return {
        "system_a_threshold_only": _run_detector(use_ml=False),
        "system_b_ml_two_window": _run_detector(use_ml=True),
    }


def _benchmark_nfr05_latency(protocol: Dict[str, Any]) -> Dict[str, Any]:
    """Measure real loopback HTTP ingestion-to-twin latency across 60 samples (Document 006 NFR-05)."""
    app, tokens, creds = _setup_eval_platform(protocol)
    http = DigitalTwinHttpApp(app)
    server = make_server("127.0.0.1", 0, http, handler_class=SanitizedWSGIRequestHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    latencies_ms: List[float] = []
    try:
        tok = tokens["org_eval_alpha"]
        cred = creds["org_eval_alpha-src-1"]
        for i in range(60):
            ts = (datetime(2026, 12, 13, 18, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=i)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            payload = json.dumps(
                {
                    "event_id": f"nfr05-lat-{i}",
                    "source_id": "org_eval_alpha-src-1",
                    "machine_id": "org_eval_alpha-motor-1",
                    "channel": "temperature",
                    "value": 63.0 + (i % 4) * 0.1,
                    "unit": "°C",
                    "observed_at": ts,
                }
            ).encode("utf-8")
            t0 = time.perf_counter()
            req_post = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/telemetry",
                data=payload,
                headers={"Authorization": f"Bearer {cred}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_post, timeout=5.0) as r1:
                assert r1.status == 201
            req_get = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/machines/org_eval_alpha-motor-1/twin",
                headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"},
                method="GET",
            )
            with urllib.request.urlopen(req_get, timeout=5.0) as r2:
                twin_data = json.loads(r2.read().decode("utf-8"))
                assert twin_data["channels"]["temperature"]["value"] is not None
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    finally:
        server.shutdown()
        server.server_close()

    latencies_ms.sort()
    p50 = latencies_ms[len(latencies_ms) // 2]
    p95 = latencies_ms[int(0.95 * (len(latencies_ms) - 1))]
    within_3s = sum(1 for x in latencies_ms if x <= 3000.0) / len(latencies_ms)
    return {
        "sample_count": len(latencies_ms),
        "environment": "Local loopback HTTP WSGI server on Windows + in-memory app state",
        "median_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "max_ms": round(latencies_ms[-1], 3),
        "share_within_3s_target": round(within_3s, 4),
        "nfr05_passed": p95 <= 3000.0 and within_3s == 1.0,
    }


def run_split_evaluation(split: str) -> Dict[str, Any]:
    """Run complete reproducible evaluation for 'dev' or 'held_out' cohort and return raw summary."""
    protocol = _load_protocol()
    specs, labels = build_split_cohort(split)
    label_path = write_evaluator_labels(split, labels)
    iso_audit = verify_label_isolation(specs)

    app, tokens, creds = _setup_eval_platform(protocol)
    app.set_clock(lambda: datetime(2026, 12, 12, 12, 10, 0, tzinfo=timezone.utc))

    # Ingest split observations stamping receipt time at each simulated observation timestamp
    orig_tel_clock = app.telemetry._clock
    try:
        for ep in specs:
            s_cred = creds[ep.source_id]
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
                    credential=s_cred,
                )
    finally:
        app.telemetry.set_clock(orig_tel_clock)

    # Anomaly detection A vs B evaluation across fault & healthy episodes
    anomaly_summary = _evaluate_anomaly_detectors(app, specs, labels, protocol, tokens)

    # Paired C, D1, D2 evaluation over fault episodes
    fault_eps = [ep for ep in specs if ep.subgroup != "healthy"]
    run_rows: List[Dict[str, Any]] = []
    pool_parity_verified = 0
    total_generated_diag = 0
    traceable_diag = 0
    technical_failures = 0

    for ep in fault_eps:
        lbl = labels[ep.episode_id]
        tok = tokens[ep.tenant_id]
        app.configure_machine_context_profile(
            ep.machine_id,
            machine_category=ep.recipient_profile["machine_category"],
            component_inventory=ep.recipient_profile["component_inventory"],
            available_features=ep.recipient_profile["available_features"],
            operating_regime=ep.recipient_profile["operating_regime"],
            profile_valid=ep.recipient_profile["profile_valid"],
        )
        # Switch curated hub pool mode to match experimental stratum cleanly
        _publish_exchange_precedents(app, tokens, creds, mode=ep.pool_filter_mode)

        win = app.build_evidence_window(
            ep.machine_id,
            ep.window_start,
            ep.window_end,
            ep.window_cutoff,
            session_token=tok,
            run_scope=ep.run_scope,
            channel=ep.primary_channel,
        )
        base_id = f"BASE-{ep.machine_id}"
        row: Dict[str, Any] = {
            "episode_id": ep.episode_id,
            "replay_family_id": ep.replay_family_id,
            "fault_id": lbl["fault_id"],
            "expected_cause": lbl["expected_cause"],
            "subgroup": ep.subgroup,
            "has_sparse_local_history": ep.has_sparse_local_history,
        }

        d1_pool_hash: Optional[str] = None
        d2_pool_hash: Optional[str] = None
        use_base = ep.primary_channel == "temperature" and len(win.references) > 0
        for variant in ("C", "D1", "D2"):
            job = app.create_investigation_job(
                win,
                session_token=tok,
                idempotency_key=f"eval-{ep.episode_id}-{variant}",
                baseline_id=base_id if use_base else None,
                baseline_version="1.0.0" if use_base else None,
                variant=variant,
                job_id=f"eval-job-{ep.episode_id}-{variant}",
            )
            t0 = time.perf_counter()
            out = app.create_investigation_worker(worker_id=f"eval-worker-{variant}").run_next(
                job_id=job.job_id
            )
            lat_ms = (time.perf_counter() - t0) * 1000.0
            if out.status != "completed":
                technical_failures += 1
                row[variant] = {
                    "job_id": job.job_id,
                    "status": out.status,
                    "predicted_cause": None,
                    "correct": False,
                    "unresolved": False,
                    "admitted_count": 0,
                    "withheld_count": 0,
                    "latency_ms": round(lat_ms, 2),
                }
                continue

            diag = app.get_structured_diagnosis(job.job_id, session_token=tok)
            if diag.status == "generated":
                total_generated_diag += 1
                if (
                    diag.evidence_ledger
                    and diag.citation_audit.get("total_cited", 0) > 0
                    and not diag.citation_audit.get("invalid_refs")
                ):
                    traceable_diag += 1

            pred = diag.leading_cause
            is_correct = pred is not None and pred in lbl["accepted_aliases"]
            ext = diag.external_assessment or {}
            if variant == "D1":
                d1_pool_hash = ext.get("pool_hash")
            elif variant == "D2":
                d2_pool_hash = ext.get("pool_hash")

            row[variant] = {
                "job_id": job.job_id,
                "status": diag.status,
                "predicted_cause": pred,
                "uncertainty": diag.uncertainty,
                "correct": is_correct,
                "unresolved": diag.status == "unresolved" or pred is None,
                "admitted_count": ext.get("admitted_count", 0),
                "withheld_count": ext.get("withheld_count", 0),
                "pool_hash": ext.get("pool_hash"),
                "fallback_reason": ext.get("fallback_reason"),
                "latency_ms": round(lat_ms, 2),
            }

        if d1_pool_hash is not None and d1_pool_hash == d2_pool_hash:
            pool_parity_verified += 1
        row["pool_parity_verified"] = d1_pool_hash is not None and d1_pool_hash == d2_pool_hash
        run_rows.append(row)

    seed = protocol["statistics"]["bootstrap_seed"]
    resamples = protocol["statistics"]["bootstrap_resamples"]
    contrasts = {
        "C_vs_D2": compute_paired_contrast(run_rows, "C", "D2", seed=seed, resamples=resamples),
        "C_vs_D1": compute_paired_contrast(run_rows, "C", "D1", seed=seed, resamples=resamples),
        "D1_vs_D2": compute_paired_contrast(run_rows, "D1", "D2", seed=seed, resamples=resamples),
    }
    misleading_rows = [r for r in run_rows if r["subgroup"] == "misleading_near_match"]
    compatible_rows = [r for r in run_rows if r["subgroup"] == "compatible_precedent"]

    variant_metrics: Dict[str, Any] = {}
    for v in ("C", "D1", "D2"):
        n_v = len(run_rows)
        corr = sum(1 for r in run_rows if r[v]["correct"])
        unres = sum(1 for r in run_rows if r[v]["unresolved"])
        adm_eps = sum(1 for r in run_rows if r[v]["admitted_count"] > 0)
        wh_eps = sum(1 for r in run_rows if r[v]["withheld_count"] > 0)
        variant_metrics[v] = {
            "episodes": n_v,
            "correct": corr,
            "accuracy": round(corr / n_v, 4) if n_v else 0.0,
            "unresolved": unres,
            "transfer_coverage": round(adm_eps / n_v, 4) if n_v else 0.0,
            "withholding_episodes": wh_eps,
        }

    per_fault: Dict[str, Dict[str, int]] = {}
    for r in run_rows:
        f = r["fault_id"]
        bucket = per_fault.setdefault(f, {"n": 0, "C_correct": 0, "D1_correct": 0, "D2_correct": 0})
        bucket["n"] += 1
        bucket["C_correct"] += int(r["C"]["correct"])
        bucket["D1_correct"] += int(r["D1"]["correct"])
        bucket["D2_correct"] += int(r["D2"]["correct"])

    return {
        "protocol_version": protocol["protocol_version"],
        "model": protocol["model"],
        "split": split,
        "label_file_gitignored": str(label_path.relative_to(_REPO_ROOT)),
        "label_isolation_audit": iso_audit,
        "fault_episodes": len(fault_eps),
        "healthy_episodes": sum(1 for ep in specs if ep.subgroup == "healthy"),
        "scheduled_primary_diagnostic_runs": len(fault_eps) * 3,
        "technical_failures": technical_failures,
        "pool_parity_verified_pairs": pool_parity_verified,
        "traceability_nfr08": {
            "generated_diagnoses": total_generated_diag,
            "traceable_diagnoses": traceable_diag,
            "traceability_rate": round(traceable_diag / max(1, total_generated_diag), 4),
        },
        "anomaly_detection_nfr06": anomaly_summary,
        "variant_summary": variant_metrics,
        "paired_contrasts": contrasts,
        "subgroup_analyses": {
            "misleading_near_match_C_vs_D1": compute_paired_contrast(
                misleading_rows, "C", "D1", seed=seed, resamples=resamples
            ),
            "misleading_near_match_C_vs_D2": compute_paired_contrast(
                misleading_rows, "C", "D2", seed=seed, resamples=resamples
            ),
            "compatible_precedent_C_vs_D2": compute_paired_contrast(
                compatible_rows, "C", "D2", seed=seed, resamples=resamples
            ),
        },
        "per_fault_accuracy": per_fault,
        "episodes": run_rows,
    }


def save_results_artifacts(
    dev_summary: Dict[str, Any],
    held_summary: Dict[str, Any],
    latency_summary: Dict[str, Any],
) -> Dict[str, Path]:
    """Write reproducible JSON and CSV result artifacts under `evaluation/results/`."""
    res_dir = _REPO_ROOT / "evaluation" / "results"
    res_dir.mkdir(parents=True, exist_ok=True)

    dev_path = res_dir / "pilot_dev_results.json"
    held_path = res_dir / "held_out_results.json"
    lat_path = res_dir / "nfr05_latency_results.json"
    csv_path = res_dir / "held_out_runs.csv"

    dev_path.write_text(json.dumps(dev_summary, indent=2), encoding="utf-8")
    held_path.write_text(json.dumps(held_summary, indent=2), encoding="utf-8")
    lat_path.write_text(json.dumps(latency_summary, indent=2), encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "episode_id",
                "replay_family_id",
                "fault_id",
                "subgroup",
                "expected_cause",
                "pool_parity",
                "C_pred",
                "C_correct",
                "D1_pred",
                "D1_correct",
                "D1_admitted",
                "D2_pred",
                "D2_correct",
                "D2_admitted",
                "D2_withheld",
            ]
        )
        for r in held_summary["episodes"]:
            writer.writerow(
                [
                    r["episode_id"],
                    r["replay_family_id"],
                    r["fault_id"],
                    r["subgroup"],
                    r["expected_cause"],
                    r["pool_parity_verified"],
                    r["C"]["predicted_cause"],
                    r["C"]["correct"],
                    r["D1"]["predicted_cause"],
                    r["D1"]["correct"],
                    r["D1"]["admitted_count"],
                    r["D2"]["predicted_cause"],
                    r["D2"]["correct"],
                    r["D2"]["admitted_count"],
                    r["D2"]["withheld_count"],
                ]
            )
    return {
        "pilot_dev": dev_path,
        "held_out": held_path,
        "held_out_csv": csv_path,
        "latency": lat_path,
    }
