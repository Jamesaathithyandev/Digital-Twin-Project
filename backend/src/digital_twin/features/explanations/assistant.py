"""Grounded machine Q&A assistant ('Ask about this machine').

Answers questions strictly from the selected machine's authorized records:
- Live & recent twin telemetry snapshots (provenance, quality, freshness)
- Investigation findings, recommendations, and evidence ledgers
- Scoped approved manuals, SOPs, incident reports, and maintenance logs
- Append-only engineer reviews & intervention outcomes

Cites exact verifiable references and explicitly declares insufficient records when
the machine's history and manuals cannot support an answer.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import URLError
from urllib.request import Request, urlopen

from digital_twin.features.identity.service import AuthenticationError
from digital_twin.features.knowledge.domain import RetrievalQuery
from digital_twin.features.simulation.role_demo import MODEL_ENDPOINT


def _tokenize_question(text: str) -> Tuple[str, ...]:
    tokens = re.findall(r"[a-z0-9_]{3,}", (text or "").lower())
    stop = {
        "why",
        "was",
        "this",
        "that",
        "the",
        "for",
        "and",
        "with",
        "what",
        "which",
        "where",
        "when",
        "did",
        "have",
        "from",
        "about",
        "after",
        "last",
        "support",
        "supports",
        "happened",
        "machine",
        "asset",
        "pump",
        "lathe",
        "motor",
        "compressor",
        "please",
        "show",
        "tell",
    }
    return tuple(dict.fromkeys(t for t in tokens if t not in stop))


def _optional_qwen_polish(
    question: str,
    facts: Dict[str, str],
    draft_answer: str,
    endpoint: str = MODEL_ENDPOINT,
) -> Optional[Dict[str, Any]]:
    """Use constrained JSON synthesis on local Qwen strictly bounded to verified facts."""
    if not facts:
        return None
    fact_keys = list(facts.keys())
    schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "cited_fact_ids": {
                "type": "array",
                "items": {"type": "string", "enum": fact_keys},
            },
        },
        "required": ["summary", "cited_fact_ids"],
        "additionalProperties": False,
    }
    payload = {
        "model": "qwen-college",
        "temperature": 0,
        "seed": 42,
        "max_tokens": 220,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You answer maintenance engineers using ONLY the provided factual records. "
                    "Never invent readings, SOPs, or repairs. Keep cited_fact_ids strictly from the supplied keys."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": question,
                        "verified_facts": facts,
                        "draft_grounded_answer": draft_answer,
                    }
                ),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "assistant_reply", "schema": schema},
        },
    }
    req = Request(
        endpoint,
        json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=20) as resp:
        raw = json.load(resp)
    content = json.loads(raw["choices"][0]["message"]["content"])
    cited = [k for k in content.get("cited_fact_ids", []) if k in facts]
    if not cited or not str(content.get("summary", "")).strip():
        return None
    return {"summary": str(content["summary"]).strip(), "cited_fact_ids": cited}


def ask_machine_question(
    app: Any,
    machine_id: str,
    question: str,
    *,
    session_token: Optional[str],
    job_id: Optional[str] = None,
    use_model: bool = False,
    model_fn: Optional[Callable[[str, Dict[str, str], str], Optional[Dict[str, Any]]]] = None,
) -> Optional[Dict[str, Any]]:
    """Answer an engineer's question grounded strictly in authorized machine records."""
    if not session_token:
        return None
    try:
        session = app.identity.resolve_session(session_token)
    except AuthenticationError:
        return None

    machine = app.assets.get_machine(machine_id)
    if machine is None:
        return None
    if not app.identity.can_inspect_machine(session.user_id, machine.tenant_id):
        return None

    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("question is required and cannot be empty")

    selected_expl: Optional[Dict[str, Any]] = None
    if job_id:
        job = app.get_investigation_job(job_id, session_token=session_token)
        if job is None:
            return None
        if job.machine_id != machine_id:
            raise ValueError(f"Investigation '{job_id}' does not belong to machine '{machine_id}'")
        selected_expl = app.get_investigation_explanation(job_id, session_token=session_token)

    all_jobs = app.list_investigations_for_machine(machine_id, session_token=session_token) or []
    all_expls: List[Dict[str, Any]] = []
    for j in all_jobs:
        if selected_expl and j.job_id == selected_expl["job_id"]:
            all_expls.append(selected_expl)
        else:
            ex = app.get_investigation_explanation(j.job_id, session_token=session_token)
            if ex is not None:
                all_expls.append(ex)
    if selected_expl is None and all_expls:
        selected_expl = all_expls[-1]

    bindings = app.assets.get_bindings_for_machine(machine_id)
    binding = bindings[0] if bindings else None
    permitted_channels = tuple(c.lower() for c in binding.permitted_channels) if binding else ()
    live_twin = app.get_twin_state(machine_id, session_token=session_token, run_scope="live")
    factory_ids = tuple(app.assets.get_factory_ids_for_machine(machine_id, tenant_id=machine.tenant_id))

    q_lower = clean_q.lower()
    q_tokens = _tokenize_question(clean_q)

    # Scoped document & validated local case lookup strictly matching machine + question terms
    ret = app.knowledge.retrieve_for_incident(
        RetrievalQuery(
            tenant_id=machine.tenant_id,
            machine_id=machine_id,
            operating_regime="nominal",
            observed_channels=permitted_channels or ("temperature",),
            symptoms=q_tokens or permitted_channels or ("temperature",),
            equipment_tags=(machine_id, "motor"),
            factory_ids=factory_ids,
            max_passages=4,
            max_local_cases=3,
        )
    )

    citations: List[Dict[str, Any]] = []
    facts_by_id: Dict[str, str] = {}
    seen_refs = set()

    def _add_citation(
        *,
        source_ref: str,
        source_type: str,
        title: str,
        excerpt: str,
        version: Optional[str] = None,
        locator: Optional[str] = None,
    ) -> str:
        if source_ref in seen_refs:
            for existing in citations:
                if existing["source_ref"] == source_ref:
                    return existing["citation_id"]
        seen_refs.add(source_ref)
        cid = f"cit-{len(citations) + 1}"
        citations.append(
            {
                "citation_id": cid,
                "source_ref": source_ref,
                "source_type": source_type,
                "title": title,
                "version": version,
                "locator": locator,
                "excerpt": excerpt,
            }
        )
        facts_by_id[cid] = f"[{title}] {excerpt}"
        return cid

    # Collect authorized telemetry, investigation, document, and intervention records
    answer_parts: List[str] = []
    insufficient = False
    limitations: List[str] = []

    is_flag_q = any(w in q_lower for w in ("flag", "flagged", "alert", "anomal", "cause", "why", "diagnos", "status"))
    is_sop_q = any(w in q_lower for w in ("sop", "manual", "document", "procedure", "support", "guide", "log", "report"))
    is_outcome_q = any(
        w in q_lower for w in ("intervention", "outcome", "happened", "repair", "fixed", "action taken", "after the last")
    )

    # Check if user asked specifically about an unequipped sensor channel
    asked_missing_channels = [
        ch
        for ch in ("current", "pressure", "vibration", "temperature", "rpm")
        if ch in q_lower and ch not in permitted_channels
    ]
    if asked_missing_channels:
        insufficient = True
        missing_str = ", ".join(asked_missing_channels)
        answer_parts.append(
            f"{machine.display_name} does not equip {missing_str} sensing "
            f"(permitted channels: {', '.join(permitted_channels) or 'none'})."
        )
        limitations.append(f"Requested channel(s) {missing_str} are unequipped on {machine.machine_id}.")

    if is_flag_q:
        if selected_expl and selected_expl.get("original_finding"):
            fnd = selected_expl["original_finding"]
            lead = fnd.get("leading_cause") or "unresolved"
            unc = fnd.get("uncertainty") or "unknown"
            reason = fnd.get("uncertainty_reason") or ""
            hyps = fnd.get("hypotheses") or []
            rat = hyps[0].get("rationale") if hyps else reason
            cited_refs: List[str] = []
            for entry in fnd.get("evidence_ledger") or []:
                if entry.get("source_type") in ("anomaly", "observation") and len(cited_refs) < 3:
                    cid = _add_citation(
                        source_ref=str(entry["source_ref"]),
                        source_type=str(entry["source_type"]),
                        title=str(entry.get("title") or "Telemetry reading"),
                        version=entry.get("version"),
                        locator=entry.get("locator"),
                        excerpt=str(entry.get("excerpt") or ""),
                    )
                    cited_refs.append(cid)
            if fnd.get("status") == "generated" and lead != "healthy_nominal":
                answer_parts.append(
                    f"{machine.display_name} was flagged on investigation {selected_expl['job_id']} "
                    f"with leading cause '{lead.replace('_', ' ')}' (uncertainty: {unc}). "
                    f"Evidence summary: {rat} [{', '.join(cited_refs)}]"
                )
            elif lead == "healthy_nominal":
                answer_parts.append(
                    f"Latest investigation {selected_expl['job_id']} for {machine.display_name} evaluated readings as nominal "
                    f"(no active fault flag). [{', '.join(cited_refs)}]"
                )
            else:
                answer_parts.append(
                    f"Investigation {selected_expl['job_id']} remained '{lead}' ({unc} uncertainty): {reason} "
                    f"[{', '.join(cited_refs)}]"
                )
        elif live_twin and live_twin.channels:
            live_bits = []
            for ch, snap in sorted(live_twin.channels.items()):
                if snap.value is not None:
                    cid = _add_citation(
                        source_ref=f"twin:{machine_id}:{ch}",
                        source_type="observation",
                        title=f"Live twin {ch} snapshot",
                        locator=snap.observed_at,
                        excerpt=f"{ch}={snap.value} {snap.unit} ({snap.provenance}, freshness={snap.freshness})",
                    )
                    live_bits.append(f"{ch}={snap.value} {snap.unit} ({cid})")
            if live_bits:
                answer_parts.append(
                    f"No fault investigation has been flagged for {machine.display_name}; live twin records show: "
                    + ", ".join(live_bits)
                    + "."
                )
            else:
                insufficient = True
                answer_parts.append(
                    f"{machine.display_name} has no telemetry readings or investigation flags recorded yet."
                )
        else:
            insufficient = True
            answer_parts.append(
                f"No investigation flags or live telemetry records are available for {machine.display_name}."
            )

    if is_sop_q:
        doc_entries = []
        if selected_expl and selected_expl.get("original_finding"):
            doc_entries = [
                e
                for e in (selected_expl["original_finding"].get("evidence_ledger") or [])
                if e.get("source_type") == "document_passage"
            ]
        doc_cids: List[str] = []
        doc_lines: List[str] = []
        for d in doc_entries:
            cid = _add_citation(
                source_ref=str(d["source_ref"]),
                source_type="document_passage",
                title=str(d.get("title") or "Approved manual"),
                version=d.get("version"),
                locator=d.get("locator"),
                excerpt=str(d.get("excerpt") or ""),
            )
            doc_cids.append(cid)
            doc_lines.append(
                f"{d.get('title')} (v{d.get('version') or '-'}, {d.get('locator') or '-'}) [{cid}]: \"{d.get('excerpt')}\""
            )
        if not doc_lines and ret.passages:
            for pas in ret.passages[:2]:
                cid = _add_citation(
                    source_ref=pas.evidence_id,
                    source_type="document_passage",
                    title=pas.document_title,
                    version=pas.document_revision,
                    locator=f"{pas.passage.section_locator} · {pas.passage.heading}",
                    excerpt=pas.passage.text,
                )
                doc_cids.append(cid)
                why = f" ({pas.retrieval_reason})" if getattr(pas, "retrieval_reason", "") else ""
                doc_lines.append(
                    f"{pas.document_title} (v{pas.document_revision}, {pas.passage.section_locator}){why} [{cid}]: \"{pas.passage.text}\""
                )
        if doc_lines:
            answer_parts.append("Supporting authorized machine documentation: " + " | ".join(doc_lines))
        else:
            insufficient = True
            answer_parts.append(
                f"No approved manual, SOP, incident report, or maintenance log assigned to {machine.display_name} matches this question."
            )
            limitations.append(f"No approved scoped documentation returned for machine '{machine_id}'.")

    if is_outcome_q:
        collected_outcomes: List[Tuple[str, Dict[str, Any]]] = []
        for ex in reversed(all_expls):
            hr = ex.get("human_review") or {}
            for out in reversed(hr.get("outcomes") or []):
                collected_outcomes.append((ex["job_id"], out))
        if collected_outcomes:
            out_lines: List[str] = []
            for j_id, out in collected_outcomes[:2]:
                cid = _add_citation(
                    source_ref=f"outcome:{j_id}:{out['outcome_id']}",
                    source_type="intervention_outcome",
                    title=f"Outcome on {j_id}",
                    locator=out.get("recorded_at"),
                    excerpt=(
                        f"Intervention '{out.get('intervention_taken')}' -> "
                        f"Observed result: {out.get('observed_result')} (Resolved={out.get('resolved_fault')})"
                    ),
                )
                out_lines.append(
                    f"After intervention \"{out.get('intervention_taken')}\" on {out.get('recorded_at')} [{cid}], "
                    f"observed result was \"{out.get('observed_result')}\" (fault resolved: {out.get('resolved_fault')})."
                )
            answer_parts.append(" ".join(out_lines))
        else:
            insufficient = True
            answer_parts.append(
                f"No maintenance intervention or post-repair outcome has been recorded yet in authorized records for {machine.display_name}."
            )
            limitations.append("Zero intervention outcomes stored for this machine.")

    # Fallback general query across authorized machine records
    if not answer_parts:
        # Check if any retrieved passage or live snapshot actually matches keywords in the question
        matched_passages = [
            p
            for p in ret.passages
            if q_tokens and any(tok in f"{p.document_title} {p.passage.heading} {p.passage.text}".lower() for tok in q_tokens)
        ]
        if matched_passages:
            top = matched_passages[0]
            cid = _add_citation(
                source_ref=top.evidence_id,
                source_type="document_passage",
                title=top.document_title,
                version=top.document_revision,
                locator=f"{top.passage.section_locator} · {top.passage.heading}",
                excerpt=top.passage.text,
            )
            answer_parts.append(
                f"Found relevant record in {top.document_title} (v{top.document_revision}, {top.passage.section_locator}) [{cid}]: {top.passage.text}"
            )
        elif selected_expl and selected_expl.get("original_finding") and q_tokens and any(
            tok in json.dumps(selected_expl["original_finding"]).lower() for tok in q_tokens
        ):
            fnd = selected_expl["original_finding"]
            cid = _add_citation(
                source_ref=f"inv:{selected_expl['job_id']}",
                source_type="investigation",
                title=f"Investigation {selected_expl['job_id']}",
                locator=fnd.get("created_at"),
                excerpt=f"Cause={fnd.get('leading_cause') or 'unresolved'} ({fnd.get('uncertainty')} uncertainty)",
            )
            answer_parts.append(
                f"Authorized investigation {selected_expl['job_id']} [{cid}] records leading cause '{fnd.get('leading_cause') or 'unresolved'}'."
            )
        else:
            insufficient = True
            answer_parts.append(
                f"Authorized records for {machine.display_name} cannot answer \"{clean_q}\". "
                f"Stored records currently cover telemetry ({', '.join(permitted_channels) or 'none'}), "
                f"{len(all_expls)} investigation(s), and {len(ret.passages)} matched approved document passage(s)."
            )
            limitations.append("Question fell outside information present in machine's authorized records.")

    draft_answer = " ".join(answer_parts)
    synthesized_by = "grounded_extractive"
    model_error: Optional[str] = None

    if use_model and not insufficient and facts_by_id:
        try:
            chosen_fn = model_fn or (lambda q, f, d: _optional_qwen_polish(q, f, d))
            polished = chosen_fn(clean_q, facts_by_id, draft_answer)
            if polished and polished.get("summary"):
                draft_answer = polished["summary"]
                synthesized_by = "local_qwen"
        except (OSError, ValueError, KeyError, TypeError, URLError) as exc:
            model_error = str(exc)

    return {
        "machine_id": machine.machine_id,
        "machine_name": machine.display_name,
        "job_id": selected_expl["job_id"] if selected_expl else None,
        "question": clean_q,
        "answer": draft_answer,
        "insufficient_records": insufficient,
        "grounded": bool(citations) and not insufficient,
        "synthesized_by": synthesized_by,
        "model_error": model_error,
        "citations": citations,
        "limitations": list(dict.fromkeys(limitations)),
    }
