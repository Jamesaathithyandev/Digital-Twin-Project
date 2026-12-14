"""HTTP transport adapter for Investigation, Review, Outcome, and Evidence routes.

CDT Stage 07 (Document 007 §5 & Document 012 §§3-4):
- GET  /v1/machines/{id}/investigations
- GET  /v1/investigations/{id}
- POST /v1/investigations/{id}/reviews
- POST /v1/investigations/{id}/outcomes
- GET  /v1/evidence/{id}
Enforces strict session Bearer authorization, Cache-Control: no-store, and masked
denials on foreign or nonexistent resources.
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


class InvestigationHttpAdapter:
    """HTTP transport adapter for investigation explanations, engineer reviews, and citations."""

    MACHINE_INVESTIGATIONS_RE = re.compile(r"^/v1/machines/([^/]+)/investigations/?$")
    INVESTIGATION_DETAIL_RE = re.compile(r"^/v1/investigations/([^/]+)/?$")
    INVESTIGATION_REVIEWS_RE = re.compile(r"^/v1/investigations/([^/]+)/reviews/?$")
    INVESTIGATION_OUTCOMES_RE = re.compile(r"^/v1/investigations/([^/]+)/outcomes/?$")
    EVIDENCE_RESOLVE_RE = re.compile(r"^/v1/evidence/(.+)$")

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

        # 1. GET /v1/machines/{id}/investigations
        m_list = self.MACHINE_INVESTIGATIONS_RE.match(clean_path)
        if m_list:
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            machine_id = unquote(m_list.group(1))
            jobs = self.app.list_investigations_for_machine(machine_id, session_token=token)
            if jobs is None:
                return _json_response(404, {"error": "Machine not found or access denied"})
            summaries = []
            for j in jobs:
                expl = self.app.get_investigation_explanation(j.job_id, session_token=token)
                summaries.append(expl)
            return _json_response(200, {"machine_id": machine_id, "investigations": summaries})

        # 2. GET /v1/investigations/{id}
        m_detail = self.INVESTIGATION_DETAIL_RE.match(clean_path)
        if m_detail:
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            job_id = unquote(m_detail.group(1))
            expl = self.app.get_investigation_explanation(job_id, session_token=token)
            if expl is None:
                return _json_response(404, {"error": "Investigation not found or access denied"})
            return _json_response(200, expl)

        # 3. POST /v1/investigations/{id}/reviews
        m_rev = self.INVESTIGATION_REVIEWS_RE.match(clean_path)
        if m_rev:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            job_id = unquote(m_rev.group(1))
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            try:
                review = self.app.submit_investigation_review(
                    job_id=job_id,
                    decision=str(payload.get("decision", "")),
                    rationale=str(payload.get("rationale", "")),
                    corrected_cause=payload.get("corrected_cause"),
                    supporting_evidence_ids=tuple(payload.get("supporting_evidence_ids") or ()),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Engineer review permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})

            if review is None:
                return _json_response(404, {"error": "Investigation not found or access denied"})

            updated_expl = self.app.get_investigation_explanation(job_id, session_token=token)
            return _json_response(201, {"review": asdict(review), "investigation": updated_expl})

        # 4. POST /v1/investigations/{id}/outcomes
        m_out = self.INVESTIGATION_OUTCOMES_RE.match(clean_path)
        if m_out:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            job_id = unquote(m_out.group(1))
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            try:
                outcome = self.app.record_intervention_outcome(
                    job_id=job_id,
                    intervention_taken=str(payload.get("intervention_taken", "")),
                    observed_result=str(payload.get("observed_result", "")),
                    resolved_fault=payload.get("resolved_fault"),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Engineer review permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})

            if outcome is None:
                return _json_response(404, {"error": "Investigation not found or access denied"})

            updated_expl = self.app.get_investigation_explanation(job_id, session_token=token)
            return _json_response(201, {"outcome": asdict(outcome), "investigation": updated_expl})

        # 5. GET /v1/evidence/{id}
        m_ev = self.EVIDENCE_RESOLVE_RE.match(clean_path)
        if m_ev:
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            evidence_id = unquote(m_ev.group(1))
            machine_id = qs.get("machine_id", [None])[0]
            resolved = self.app.resolve_citation(
                evidence_id, session_token=token, machine_id=machine_id
            )
            if resolved is None or resolved.status in ("denied", "not_found"):
                return _json_response(404, {"error": "Evidence not found or access denied"})
            return _json_response(200, asdict(resolved))

        return _json_response(404, {"error": "Not found"})
