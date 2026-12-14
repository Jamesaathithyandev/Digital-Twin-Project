"""HTTP transport adapter for Controlled Knowledge Exchange endpoints.

CDT Stage 08 (Document 007 §5 & Document 013 §§2-4):
- GET  /v1/local-cases
- GET  /v1/publications
- POST /v1/cases/{id}/publication-previews
- POST /v1/cases/{id}/publications
- POST /v1/publications/{id}/withdrawals
Enforces session auth, publisher RBAC checks (403 on unauthorized publisher),
digest verification (400), and Cache-Control: no-store.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, unquote

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.twins.api import DEFAULT_CORS_HEADERS, HttpResponse


def _json_response(status_code: int, payload: Any, extra_headers: Optional[Dict[str, str]] = None) -> HttpResponse:
    headers = {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
        **DEFAULT_CORS_HEADERS,
    }
    if extra_headers:
        headers.update(extra_headers)
    return HttpResponse(
        status_code=status_code,
        headers=headers,
        body=json.dumps(payload).encode("utf-8"),
    )


def _extract_token(headers: Optional[Dict[str, str]]) -> Optional[str]:
    req_headers = {k.lower(): v for k, v in (headers or {}).items()}
    auth = req_headers.get("authorization")
    if not auth or not auth.strip():
        return None
    raw = auth.strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip() or None
    return raw


class ExchangeHttpAdapter:
    """HTTP transport adapter for sharing previews, approvals, withdrawals, and exchange listing."""

    PREVIEWS_RE = re.compile(r"^/v1/cases/([^/]+)/publication-previews/?$")
    CASE_PUBS_RE = re.compile(r"^/v1/cases/([^/]+)/publications/?$")
    WITHDRAW_RE = re.compile(r"^/v1/publications/([^/]+)/withdrawals/?$")

    def __init__(self, app: DigitalTwinApp) -> None:
        self.app = app

    def handle(
        self,
        method: str,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        clean_method = (method or "GET").upper()
        raw_path = path or ""
        clean_path, _, query_str = raw_path.partition("?")
        qs = parse_qs(query_str)

        if clean_method == "OPTIONS":
            return HttpResponse(
                status_code=204,
                headers={"Cache-Control": "no-store", **DEFAULT_CORS_HEADERS},
                body=b"",
            )

        token = _extract_token(headers)

        # GET /v1/local-cases
        if clean_path in ("/v1/local-cases", "/v1/local-cases/"):
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            cases = self.app.list_validated_local_cases(session_token=token)
            if cases is None:
                return _json_response(401, {"error": "Authentication required"})
            return _json_response(200, {"local_cases": [asdict(c) for c in cases]})

        # GET /v1/publications
        if clean_path in ("/v1/publications", "/v1/publications/"):
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            pubs = self.app.list_shared_cases(session_token=token)
            if pubs is None:
                return _json_response(401, {"error": "Authentication required"})
            return _json_response(200, {"publications": [asdict(p) for p in pubs]})

        # POST /v1/cases/{id}/publication-previews
        m_prev = self.PREVIEWS_RE.match(clean_path)
        if m_prev:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            case_id = unquote(m_prev.group(1))
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            try:
                preview = self.app.create_publication_preview(
                    case_id=case_id,
                    version=payload.get("version"),
                    audience_scope=str(payload.get("audience_scope", "all_participants")),
                    allowed_tenant_ids=tuple(payload.get("allowed_tenant_ids") or ()),
                    internal_notes=payload.get("internal_notes"),
                    override_action=payload.get("action"),
                    override_outcome_summary=payload.get("outcome_summary"),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Case publication permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})

            if preview is None:
                return _json_response(404, {"error": "Case not found or access denied"})
            return _json_response(201, {"preview": asdict(preview)})

        # POST /v1/cases/{id}/publications
        m_pub = self.CASE_PUBS_RE.match(clean_path)
        if m_pub:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            try:
                rec = self.app.approve_and_publish_case(
                    preview_id=str(payload.get("preview_id", "")),
                    expected_digest=str(payload.get("preview_digest", "")),
                    source_alias=payload.get("source_alias"),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Case publication permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})

            if rec is None:
                return _json_response(404, {"error": "Preview not found or access denied"})
            return _json_response(201, {"publication": asdict(rec)})

        # POST /v1/publications/{id}/withdrawals
        m_wd = self.WITHDRAW_RE.match(clean_path)
        if m_wd:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            case_id = unquote(m_wd.group(1))
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            version = str(payload.get("version", "")).strip()
            reason = str(payload.get("reason", "Owner withdrawal")).strip()
            if not version:
                return _json_response(400, {"error": "version is required"})

            try:
                rec = self.app.withdraw_shared_case(
                    case_id=case_id,
                    version=version,
                    reason=reason,
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Case withdrawal permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})

            if rec is None:
                return _json_response(404, {"error": "Publication not found or access denied"})
            return _json_response(200, {"publication": asdict(rec)})

        # GET /v1/exchange/examples?machine_id=...
        if clean_path in ("/v1/exchange/examples", "/v1/exchange/examples/"):
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            if not token:
                return _json_response(401, {"error": "Authentication required"})
            machine_id = (qs.get("machine_id", [""])[0] or "").strip()
            if not machine_id:
                return _json_response(400, {"error": "machine_id query parameter is required"})
            machine = self.app.get_machine(machine_id, session_token=token)
            if machine is None:
                return _json_response(404, {"error": "Machine not found or access denied"})

            from digital_twin.features.cvfks.domain import RecipientContext, explain_cvfks_decision_plainly

            bindings = self.app.assets.get_bindings_for_machine(machine_id)
            binding = bindings[0] if bindings else None
            twin = self.app.get_twin_state(machine_id, session_token=token, run_scope="live")
            chans = tuple(c.lower() for c in binding.permitted_channels) if binding else ()
            ctx_cfg = getattr(self.app, "_machine_context_profiles", {}).get(machine_id, {})
            avail_feats = tuple(ctx_cfg.get("available_features") or ()) or chans
            live_ch = twin.channels if twin else {}
            recipient = RecipientContext(
                machine_id=machine_id,
                tenant_id=machine.tenant_id,
                machine_category=str(ctx_cfg.get("machine_category", "induction_motor")),
                component_inventory=tuple(ctx_cfg.get("component_inventory") or ("stator", "rotor", "bearing")),
                available_channels=chans,
                available_features=avail_feats,
                operating_regime=str(ctx_cfg.get("operating_regime", "nominal")),
                source_provenance=binding.source_type if binding else "simulated",
                rpm_value=live_ch["rpm"].value if "rpm" in live_ch and live_ch["rpm"].value is not None else 1750.0,
                temperature_value=live_ch["temperature"].value if "temperature" in live_ch and live_ch["temperature"].value is not None else 64.0,
                vibration_value=live_ch["vibration"].value if "vibration" in live_ch and live_ch["vibration"].value is not None else 2.6,
                current_value=live_ch["current"].value if "current" in live_ch and live_ch["current"].value is not None else None,
                symptoms=chans,
                exchange_available=getattr(self.app, "_exchange_available", True),
                profile_valid=bool(ctx_cfg.get("profile_valid", True)),
            )
            pool_id, cand_pool = self.app.exchange.build_authorized_candidate_pool(
                recipient_tenant_id=machine.tenant_id,
                target_incident_id=f"preview-check-{machine_id}",
            )
            by_key = {(c.case_id, c.version): c for c in cand_pool}
            if hasattr(self.app, "cvfks") and self.app.cvfks is not None:
                from digital_twin.features.cvfks.domain import CandidateDecisionRecord
                # Evaluate candidate decisions read-only without mutating investigation tables
                helped = []
                withheld = []
                for cand in cand_pool:
                    failed, reasons = self.app.cvfks._run_mandatory_checks(cand, recipient)
                    if failed:
                        dec = CandidateDecisionRecord(
                            decision_id="preview-withheld",
                            pool_id=pool_id,
                            job_id=None,
                            case_id=cand.case_id,
                            case_version=cand.version,
                            source_alias=cand.source_alias,
                            confirmed_cause=cand.confirmed_cause,
                            outcome="withheld_mandatory",
                            failed_checks=failed,
                            reasons=reasons,
                        )
                    else:
                        total_s, m_s, f_s, o_s, e_s, ord_rel = self.app.cvfks._score_components(cand, recipient)
                        outcome = "admitted" if total_s >= self.app.cvfks._policy.admission_threshold else "below_threshold"
                        dec = CandidateDecisionRecord(
                            decision_id="preview-scored",
                            pool_id=pool_id,
                            job_id=None,
                            case_id=cand.case_id,
                            case_version=cand.version,
                            source_alias=cand.source_alias,
                            confirmed_cause=cand.confirmed_cause,
                            outcome=outcome,
                            reasons=(f"Compatibility score {total_s:.2f}",),
                            score=total_s,
                            m_score=m_s,
                            f_score=f_s,
                            o_score=o_s,
                            e_score=e_s,
                            ordinary_relevance=ord_rel,
                        )
                    item = {
                        "case_id": cand.case_id,
                        "version": cand.version,
                        "source_alias": cand.source_alias,
                        "confirmed_cause": cand.confirmed_cause,
                        "fault_signature": cand.fault_signature,
                        "critical_features": list(cand.critical_features),
                        "action": cand.action,
                        "outcome_summary": cand.outcome_summary,
                        "status": dec.outcome,
                        "failed_checks": list(dec.failed_checks),
                        "reasons": list(dec.reasons),
                        "plain_reason": explain_cvfks_decision_plainly(dec),
                        "score": dec.score,
                    }
                    if dec.outcome == "admitted":
                        helped.append(item)
                    else:
                        withheld.append(item)
                return _json_response(
                    200,
                    {
                        "machine_id": machine_id,
                        "machine_name": machine.display_name,
                        "available_features": list(avail_feats),
                        "helped_examples": helped,
                        "withheld_examples": withheld,
                        "total_authorized_candidates": len(by_key),
                    },
                )
            return _json_response(
                200,
                {
                    "machine_id": machine_id,
                    "machine_name": machine.display_name,
                    "available_features": list(avail_feats),
                    "helped_examples": [],
                    "withheld_examples": [],
                    "total_authorized_candidates": 0,
                },
            )

        return _json_response(404, {"error": "Not found"})
