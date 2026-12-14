"""Explainable maintenance report builder & Markdown/HTML exporter.

Assembles verifiable maintenance reports strictly from persisted investigation jobs,
telemetry evidence ledgers, resolved citations, append-only engineer reviews, and
recorded intervention outcomes.
"""

from __future__ import annotations

import html
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def build_maintenance_report(
    app: Any,
    job_id: str,
    *,
    session_token: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Build a complete verified maintenance report dictionary for an authorized job."""
    expl = app.get_investigation_explanation(job_id, session_token=session_token)
    if expl is None:
        return None
    job = app.get_investigation_job(job_id, session_token=session_token)
    if job is None:
        return None
    machine = app.get_machine(job.machine_id, session_token=session_token)
    if machine is None:
        return None

    bindings = app.assets.get_bindings_for_machine(machine.machine_id)
    binding = bindings[0] if bindings else None
    permitted_channels = list(binding.permitted_channels) if binding else [job.evidence_snapshot.channel]
    all_known = ("rpm", "temperature", "vibration", "current", "pressure")
    unavailable_channels = [c for c in all_known if c not in {ch.lower() for ch in permitted_channels}]

    factory_ids = list(app.assets.get_factory_ids_for_machine(machine.machine_id, tenant_id=machine.tenant_id))
    factory_names: List[str] = []
    for fid in factory_ids:
        fac = app.assets.get_factory(fid)
        if fac is not None:
            factory_names.append(fac.display_name)

    run_scope = expl["context"]["run_scope"]
    twin = app.get_twin_state(machine.machine_id, session_token=session_token, run_scope=run_scope)
    live_twin = app.get_twin_state(machine.machine_id, session_token=session_token, run_scope="live")

    finding = expl.get("original_finding") or {}
    human_review = expl.get("human_review") or {}
    ledger = finding.get("evidence_ledger") or []

    # Group saved observation readings from evidence ledger & live/run twin snapshots
    readings: List[Dict[str, Any]] = []
    for entry in ledger:
        if entry.get("source_type") == "observation":
            readings.append(
                {
                    "evidence_id": entry.get("evidence_id"),
                    "source_ref": entry.get("source_ref"),
                    "title": entry.get("title"),
                    "provenance": entry.get("provenance"),
                    "observed_at": entry.get("locator"),
                    "summary": entry.get("excerpt"),
                }
            )

    twin_channels: Dict[str, Any] = {}
    if twin and twin.channels:
        for ch, snap in twin.channels.items():
            twin_channels[ch] = {
                "value": snap.value,
                "unit": snap.unit,
                "observed_at": snap.observed_at,
                "provenance": snap.provenance,
                "freshness": snap.freshness,
                "quality": getattr(snap, "quality", "valid"),
            }
    elif live_twin and live_twin.channels:
        for ch, snap in live_twin.channels.items():
            twin_channels[ch] = {
                "value": snap.value,
                "unit": snap.unit,
                "observed_at": snap.observed_at,
                "provenance": snap.provenance,
                "freshness": snap.freshness,
                "quality": getattr(snap, "quality", "valid"),
            }

    # Resolve citations directly against authorized knowledge/exchange stores
    resolved_citations: List[Dict[str, Any]] = []
    for entry in ledger:
        src_ref = str(entry.get("source_ref") or "")
        src_type = str(entry.get("source_type") or "")
        if src_type in ("document_passage", "local_case", "shared_case") and src_ref:
            res = app.resolve_citation(
                src_ref, session_token=session_token, machine_id=machine.machine_id
            )
            resolved_citations.append(
                {
                    "evidence_id": entry.get("evidence_id"),
                    "source_ref": src_ref,
                    "source_type": src_type,
                    "title": entry.get("title") or res.title,
                    "version": res.version or entry.get("version"),
                    "locator": res.locator or entry.get("locator"),
                    "excerpt": res.content or entry.get("excerpt"),
                    "lifecycle_status": res.status,
                    "limitation": res.limitation,
                }
            )
        else:
            resolved_citations.append(
                {
                    "evidence_id": entry.get("evidence_id"),
                    "source_ref": src_ref,
                    "source_type": src_type,
                    "title": entry.get("title"),
                    "version": entry.get("version"),
                    "locator": entry.get("locator"),
                    "excerpt": entry.get("excerpt"),
                    "lifecycle_status": "accessible",
                    "limitation": None,
                }
            )

    # Assemble strictly chronological timeline from persisted job, attempt, finding, review, outcome events
    timeline: List[Dict[str, Any]] = []
    ctx = expl.get("context") or {}
    timeline.append(
        {
            "timestamp": ctx.get("window_start") or job.created_at,
            "stage": "telemetry_window",
            "label": "Evidence window opened",
            "detail": f"Run scope '{run_scope}' covering {ctx.get('observations_count', 0)} pinned {ctx.get('channel')} readings.",
        }
    )
    timeline.append(
        {
            "timestamp": job.created_at,
            "stage": "investigation_queued",
            "label": "Investigation job created",
            "detail": f"Job {job.job_id} created (variant {job.variant}).",
        }
    )
    for att in expl.get("attempts") or []:
        timeline.append(
            {
                "timestamp": att.get("completed_at") or att.get("started_at") or job.created_at,
                "stage": f"attempt_{att.get('status')}",
                "label": f"Execution attempt #{att.get('attempt_number')} ({att.get('status')})",
                "detail": f"Model={att.get('model_version')}, prompt={att.get('prompt_version')}.",
            }
        )
    if finding.get("created_at"):
        timeline.append(
            {
                "timestamp": finding.get("created_at"),
                "stage": "ai_diagnosis",
                "label": f"AI Diagnosis: {finding.get('leading_cause') or 'unresolved'}",
                "detail": f"Uncertainty={finding.get('uncertainty')}; stop_reason={finding.get('stop_reason') or 'standard'}.",
            }
        )
    for rev in human_review.get("reviews") or []:
        timeline.append(
            {
                "timestamp": rev.get("reviewed_at"),
                "stage": f"engineer_review_{rev.get('decision')}",
                "label": f"Engineer Review: {rev.get('decision')}",
                "detail": f"Cause={rev.get('final_cause') or 'unresolved'} by {rev.get('reviewer_user_id')} — {rev.get('rationale')}",
            }
        )
    for out in human_review.get("outcomes") or []:
        timeline.append(
            {
                "timestamp": out.get("recorded_at"),
                "stage": "intervention_outcome",
                "label": "Maintenance intervention & outcome recorded",
                "detail": f"Action: {out.get('intervention_taken')} | Result: {out.get('observed_result')}",
            }
        )
    timeline.sort(key=lambda item: str(item.get("timestamp") or ""))

    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "report_metadata": {
            "report_id": f"rpt-{job.job_id}",
            "job_id": job.job_id,
            "tenant_id": job.tenant_id,
            "variant": job.variant,
            "job_status": job.status,
            "source_provenance": ctx.get("source_provenance"),
            "generated_at": now_iso,
        },
        "machine": {
            "machine_id": machine.machine_id,
            "display_name": machine.display_name,
            "factory_ids": factory_ids,
            "factory_names": factory_names,
            "source_id": binding.source_id if binding else None,
            "source_type": binding.source_type if binding else None,
            "permitted_channels": permitted_channels,
            "unavailable_channels": unavailable_channels,
            "channel_snapshots": twin_channels,
        },
        "timeline": timeline,
        "readings": readings,
        "finding": {
            "diagnosis_id": finding.get("diagnosis_id"),
            "status": finding.get("status"),
            "leading_cause": finding.get("leading_cause"),
            "uncertainty": finding.get("uncertainty"),
            "uncertainty_reason": finding.get("uncertainty_reason"),
            "hypotheses": finding.get("hypotheses") or [],
            "recommendations": finding.get("recommendations") or [],
            "limitations": finding.get("limitations") or [],
            "model_version": finding.get("model_version"),
            "prompt_version": finding.get("prompt_version"),
            "model_is_substitute": finding.get("model_is_substitute", True),
            "stop_reason": finding.get("stop_reason", ""),
            "agent_trace": finding.get("agent_trace") or [],
        },
        "citations": resolved_citations,
        "external_case_assessment": expl.get("external_case_assessment"),
        "engineer_decision": {
            "current_decision": human_review.get("current_decision", "pending_review"),
            "final_cause": human_review.get("final_cause"),
            "reviews": list(human_review.get("reviews") or []),
            "validated_local_case_id": human_review.get("validated_local_case_id"),
            "validated_local_case_version": human_review.get("validated_local_case_version"),
        },
        "intervention_and_outcome": {
            "outcomes": list(human_review.get("outcomes") or []),
        },
    }


def render_maintenance_report_markdown(report: Dict[str, Any]) -> str:
    """Format a verified maintenance report dictionary as clean Markdown."""
    meta = report["report_metadata"]
    m = report["machine"]
    f = report["finding"]
    eng = report["engineer_decision"]
    outcomes = report["intervention_and_outcome"]["outcomes"]

    lines: List[str] = [
        f"# Maintenance Investigation Report · {m['display_name']}",
        "",
        f"- **Job ID:** `{meta['job_id']}`",
        f"- **Status:** {meta['job_status']} (Engineer Decision: **{eng['current_decision']}**)",
        f"- **Machine ID:** `{m['machine_id']}` ({', '.join(m['factory_names']) or 'Unassigned site'})",
        f"- **Telemetry Provenance:** {meta.get('source_provenance') or m.get('source_type') or 'unknown'}",
        f"- **Generated At:** {meta['generated_at']}",
        "",
        "## 1. Machine & Measured Channels",
        f"- **Equipped Channels:** {', '.join(m['permitted_channels']) or 'None'}",
        f"- **Unavailable Channels:** {', '.join(m['unavailable_channels']) or 'None'}",
        "",
        "## 2. Diagnostic Finding (AI Advisory)",
        f"- **Suspected Leading Cause:** {f.get('leading_cause') or 'Unresolved'}",
        f"- **Uncertainty:** {f.get('uncertainty')} — {f.get('uncertainty_reason')}",
        f"- **Stop Reason:** {f.get('stop_reason') or 'standard'}",
        "",
        "### Hypotheses",
    ]
    for hyp in f.get("hypotheses", []):
        lines.append(
            f"- **Rank {hyp.get('rank')}: {hyp.get('suspected_cause')}** ({hyp.get('uncertainty')}) — {hyp.get('rationale')}"
        )
    lines.extend(["", "### Recommended Next Checks"])
    for rec in f.get("recommendations", []):
        lines.append(f"- [{rec.get('priority', 'advisory').upper()}] {rec.get('action')} — _{rec.get('purpose')}_")

    lines.extend(["", "## 3. Telemetry Readings in Evidence Window"])
    for r in report.get("readings", [])[:15]:
        lines.append(f"- `{r.get('evidence_id')}` [{r.get('observed_at')}]: {r.get('summary')} ({r.get('provenance')})")

    lines.extend(["", "## 4. Verified Citations"])
    for c in report.get("citations", []):
        if c.get("source_type") in ("document_passage", "local_case", "shared_case", "anomaly"):
            lines.append(
                f"- `{c.get('evidence_id')}` ({c.get('source_type')}, v{c.get('version') or '-'}, {c.get('lifecycle_status')}): "
                f"**{c.get('title')}** [{c.get('locator')}] — {c.get('excerpt')}"
            )

    lines.extend(["", "## 5. Timeline"])
    for ev in report.get("timeline", []):
        lines.append(f"- `{ev.get('timestamp')}` · **{ev.get('label')}**: {ev.get('detail')}")

    lines.extend(["", "## 6. Engineer Decision & Interventions"])
    if not eng["reviews"]:
        lines.append("- Pending engineer sign-off.")
    else:
        for rev in eng["reviews"]:
            lines.append(
                f"- **{rev.get('decision').upper()}** ({rev.get('reviewed_at')}, {rev.get('reviewer_user_id')}): "
                f"Final cause = `{rev.get('final_cause')}` — {rev.get('rationale')}"
            )
    if eng.get("validated_local_case_id"):
        lines.append(
            f"- Validated local case: `{eng['validated_local_case_id']}` v{eng['validated_local_case_version']}"
        )
    if not outcomes:
        lines.append("- No intervention outcomes recorded yet.")
    else:
        for out in outcomes:
            lines.append(
                f"- Intervention ({out.get('recorded_at')}): **{out.get('intervention_taken')}** -> "
                f"{out.get('observed_result')} (Resolved: {out.get('resolved_fault')})"
            )

    return "\n".join(lines) + "\n"


def render_maintenance_report_html(report: Dict[str, Any]) -> str:
    """Render a self-contained printable HTML maintenance report."""
    esc = html.escape
    meta = report["report_metadata"]
    m = report["machine"]
    f = report["finding"]
    eng = report["engineer_decision"]
    outcomes = report["intervention_and_outcome"]["outcomes"]

    timeline_rows = "".join(
        f"<tr><td><code>{esc(str(t.get('timestamp') or ''))}</code></td>"
        f"<td><strong>{esc(str(t.get('label') or ''))}</strong></td>"
        f"<td>{esc(str(t.get('detail') or ''))}</td></tr>"
        for t in report.get("timeline", [])
    )
    reading_rows = "".join(
        f"<tr><td><code>{esc(str(r.get('evidence_id') or ''))}</code></td>"
        f"<td>{esc(str(r.get('observed_at') or ''))}</td>"
        f"<td>{esc(str(r.get('summary') or ''))}</td>"
        f"<td>{esc(str(r.get('provenance') or ''))}</td></tr>"
        for r in report.get("readings", [])[:15]
    )
    cit_rows = "".join(
        f"<li><code>{esc(str(c.get('evidence_id') or ''))}</code> "
        f"[<strong>{esc(str(c.get('source_type') or ''))}</strong> v{esc(str(c.get('version') or '-'))}, "
        f"{esc(str(c.get('lifecycle_status') or ''))}] "
        f"<strong>{esc(str(c.get('title') or ''))}</strong> "
        f"({esc(str(c.get('locator') or ''))}): {esc(str(c.get('excerpt') or ''))}</li>"
        for c in report.get("citations", [])
        if c.get("source_type") in ("document_passage", "local_case", "shared_case", "anomaly")
    )
    review_items = "".join(
        f"<li><strong>{esc(str(rv.get('decision') or '').upper())}</strong> "
        f"by {esc(str(rv.get('reviewer_user_id') or ''))} at {esc(str(rv.get('reviewed_at') or ''))}: "
        f"Cause = <code>{esc(str(rv.get('final_cause') or 'unresolved'))}</code> — {esc(str(rv.get('rationale') or ''))}</li>"
        for rv in eng.get("reviews", [])
    ) or "<li>Pending engineer review.</li>"
    outcome_items = "".join(
        f"<li><strong>{esc(str(o.get('intervention_taken') or ''))}</strong> -> "
        f"{esc(str(o.get('observed_result') or ''))} "
        f"(Fault resolved: {esc(str(o.get('resolved_fault')))}, recorded {esc(str(o.get('recorded_at') or ''))})</li>"
        for o in outcomes
    ) or "<li>No physical intervention outcome recorded yet.</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Maintenance Report · {esc(m['display_name'])} ({esc(meta['job_id'])})</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; margin: 24px; color: #111827; line-height: 1.5; }}
  h1, h2 {{ color: #0f172a; border-bottom: 1px solid #cbd5e1; padding-bottom: 4px; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(2, minmax(220px, 1fr)); gap: 8px; background: #f8fafc; padding: 12px; border: 1px solid #cbd5e1; border-radius: 6px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0 18px; font-size: 0.9rem; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; }}
  th {{ background: #f1f5f9; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.8rem; background: #e2e8f0; }}
  @media print {{ body {{ margin: 10mm; }} button.no-print {{ display: none; }} }}
</style>
</head>
<body>
<button class="no-print" onclick="window.print()">Print / Save PDF</button>
<h1>Maintenance Report · {esc(m['display_name'])}</h1>
<div class="meta-grid">
  <div><strong>Investigation ID:</strong> <code>{esc(meta['job_id'])}</code></div>
  <div><strong>Machine ID:</strong> <code>{esc(m['machine_id'])}</code></div>
  <div><strong>Site / Factory:</strong> {esc(', '.join(m['factory_names']) or 'Unassigned')}</div>
  <div><strong>Telemetry Provenance:</strong> {esc(str(meta.get('source_provenance') or 'unknown'))}</div>
  <div><strong>Status:</strong> {esc(meta['job_status'])} | <strong>Decision:</strong> {esc(eng['current_decision'])}</div>
  <div><strong>Generated At:</strong> {esc(meta['generated_at'])}</div>
</div>
<h2>1. Diagnostic Finding (AI Advisory)</h2>
<p><strong>Suspected Cause:</strong> <span class="badge">{esc(str(f.get('leading_cause') or 'unresolved'))}</span>
&nbsp; <strong>Uncertainty:</strong> {esc(str(f.get('uncertainty')))} — {esc(str(f.get('uncertainty_reason')))}</p>
<p><strong>Stop Reason:</strong> <code>{esc(str(f.get('stop_reason') or 'standard'))}</code> &nbsp;|&nbsp;
<strong>Model:</strong> {esc(str(f.get('model_version') or '-'))}</p>
<h2>2. Verified Citations</h2>
<ul>{cit_rows or '<li>Telemetry observations only; no approved SOP citation attached.</li>'}</ul>
<h2>3. Evidence Readings</h2>
<table><thead><tr><th>Ref</th><th>Observed At</th><th>Summary</th><th>Provenance</th></tr></thead><tbody>{reading_rows}</tbody></table>
<h2>4. Chronological Timeline</h2>
<table><thead><tr><th>Timestamp</th><th>Event</th><th>Details</th></tr></thead><tbody>{timeline_rows}</tbody></table>
<h2>5. Engineer Review &amp; Decision</h2>
<ul>{review_items}</ul>
<h2>6. Intervention &amp; Observed Outcome</h2>
<ul>{outcome_items}</ul>
</body>
</html>
"""
