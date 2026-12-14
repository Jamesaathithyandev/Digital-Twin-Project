"""HTTP adapter for grounded assistant Q&A, maintenance reports, and agent contracts.

Routes:
- POST /v1/assistant/ask
- GET  /v1/investigations/{id}/report
- GET  /v1/agents/contracts
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, Dict, Optional
from urllib.parse import parse_qs, unquote

from digital_twin.features.diagnosis.agent_engine import MAX_AGENT_HANDOFFS, list_role_contracts
from digital_twin.features.explanations.assistant import ask_machine_question
from digital_twin.features.explanations.reports import (
    build_maintenance_report,
    render_maintenance_report_html,
    render_maintenance_report_markdown,
)
from digital_twin.features.identity.service import AuthenticationError
from digital_twin.features.twins.api import DEFAULT_CORS_HEADERS, HttpResponse

if TYPE_CHECKING:
    from digital_twin.app.wiring import DigitalTwinApp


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


class ExplanationsHttpAdapter:
    """HTTP router for grounded machine chat, reports, and role contracts."""

    REPORT_RE = re.compile(r"^/v1/investigations/([^/]+)/report/?$")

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
        if not token:
            return _json_response(401, {"error": "Authentication required"})
        try:
            self.app.identity.resolve_session(token)
        except AuthenticationError:
            return _json_response(401, {"error": "Invalid or expired session"})

        # 1. GET /v1/agents/contracts
        if clean_path in ("/v1/agents/contracts", "/v1/agents/contracts/"):
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            return _json_response(
                200,
                {
                    "role_contracts": list_role_contracts(),
                    "max_handoffs": MAX_AGENT_HANDOFFS,
                },
            )

        # 2. POST /v1/assistant/ask
        if clean_path in ("/v1/assistant/ask", "/v1/assistant/ask/"):
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            machine_id = str(payload.get("machine_id") or "").strip()
            question = str(payload.get("question") or "").strip()
            job_id = str(payload.get("job_id") or "").strip() or None
            use_model = bool(payload.get("use_model", False))
            if not machine_id or not question:
                return _json_response(400, {"error": "machine_id and question are required"})

            try:
                ans = ask_machine_question(
                    self.app,
                    machine_id,
                    question,
                    session_token=token,
                    job_id=job_id,
                    use_model=use_model,
                )
            except PermissionError:
                return _json_response(403, {"error": "Machine inspection permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})
            if ans is None:
                return _json_response(404, {"error": "Machine not found or access denied"})
            return _json_response(200, ans)

        # 3. GET /v1/investigations/{id}/report
        m_rep = self.REPORT_RE.match(clean_path)
        if m_rep:
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            job_id = unquote(m_rep.group(1))
            fmt = (qs.get("format", ["json"])[0] or "json").strip().lower()
            try:
                report = build_maintenance_report(self.app, job_id, session_token=token)
            except PermissionError:
                return _json_response(403, {"error": "Investigation inspection permission denied"})
            if report is None:
                return _json_response(404, {"error": "Investigation not found or access denied"})
            if fmt == "md":
                md_text = render_maintenance_report_markdown(report)
                return HttpResponse(
                    status_code=200,
                    headers={
                        "Content-Type": "text/markdown; charset=utf-8",
                        "Content-Disposition": f'attachment; filename="maintenance-report-{job_id}.md"',
                        "Cache-Control": "no-store",
                        **DEFAULT_CORS_HEADERS,
                    },
                    body=md_text.encode("utf-8"),
                )
            if fmt == "html":
                html_text = render_maintenance_report_html(report)
                return HttpResponse(
                    status_code=200,
                    headers={
                        "Content-Type": "text/html; charset=utf-8",
                        "Cache-Control": "no-store",
                        **DEFAULT_CORS_HEADERS,
                    },
                    body=html_text.encode("utf-8"),
                )
            if fmt != "json":
                return _json_response(400, {"error": "Unsupported format; expected json, md, or html"})
            return _json_response(200, report)

        return _json_response(404, {"error": "Not found"})
