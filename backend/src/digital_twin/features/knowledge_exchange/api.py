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
from urllib.parse import unquote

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
        clean_path = (path or "").split("?")[0]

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

        return _json_response(404, {"error": "Not found"})
