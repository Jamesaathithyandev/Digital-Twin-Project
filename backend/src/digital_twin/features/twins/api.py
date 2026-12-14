"""HTTP transport adapter for Digital Twin state routes.

CDT Stage 03 · Checkpoint 03I (Document 007 §5 & Document 032 §2.1).
Exposes GET /v1/machines/{id}/twin.
Standard library only; no external web framework dependencies.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler

from digital_twin.app.wiring import DigitalTwinApp


HTTP_STATUS_REASONS = {
    200: "OK",
    201: "Created",
    204: "No Content",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    422: "Unprocessable Entity",
    500: "Internal Server Error",
}

DEFAULT_CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept",
    "Access-Control-Max-Age": "86400",
}


class SanitizedWSGIRequestHandler(WSGIRequestHandler):
    """WSGI request handler that omits query strings from request line logs.

    Prevents leaking tokens or parameters accidentally placed in URLs/query strings into server logs.
    Supports optional log_stream attribute for capturing logs in tests.
    """

    log_stream: Optional[Any] = None

    def get_sanitized_requestline(self) -> str:
        """Strip query string from request line before logging."""
        line = self.requestline or ""
        parts = line.split(" ")
        if len(parts) == 3:
            method, full_path, protocol = parts
            clean_path = full_path.split("?")[0]
            return f"{method} {clean_path} {protocol}"
        return line.split("?")[0]

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        """Log request with query strings omitted."""
        if hasattr(code, "value"):
            code = code.value
        sanitized_line = self.get_sanitized_requestline()
        self.log_message('"%s" %s %s', sanitized_line, str(code), str(size))

    def log_message(self, format: str, *args: Any) -> None:
        """Log an arbitrary message, routing to log_stream if configured."""
        msg = "%s - - [%s] %s\n" % (
            self.address_string(),
            self.log_date_time_string(),
            format % args,
        )
        if self.log_stream is not None:
            self.log_stream.write(msg)
        else:
            import sys
            sys.stderr.write(msg)


@dataclass(frozen=True)
class HttpResponse:
    """Immutable HTTP response container."""

    status_code: int
    headers: Dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        """Decode response body as UTF-8 string."""
        return self.body.decode("utf-8")

    def json(self) -> Any:
        """Parse response body as JSON."""
        return json.loads(self.text)


class TwinHttpAdapter:
    """HTTP transport adapter for twin queries per Document 007 §5."""

    TWIN_ROUTE_PATTERN = re.compile(r"^/v1/machines/([^/]+)/twin/?$")
    HISTORY_ROUTE_PATTERN = re.compile(r"^/v1/machines/([^/]+)/telemetry/history/?$")

    def __init__(self, app: DigitalTwinApp) -> None:
        self.app = app

    def handle(
        self,
        method: str,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        """Dispatch and handle HTTP request."""
        clean_method = (method or "GET").upper()
        path_parts = (path or "").split("?", 1)
        clean_path = path_parts[0]
        query_params = parse_qs(path_parts[1]) if len(path_parts) > 1 else {}
        req_headers = {k.lower(): v for k, v in (headers or {}).items()}

        twin_match = self.TWIN_ROUTE_PATTERN.match(clean_path)
        history_match = self.HISTORY_ROUTE_PATTERN.match(clean_path)
        if not twin_match and not history_match:
            return HttpResponse(
                status_code=404,
                headers={
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Not found"}).encode("utf-8"),
            )

        if clean_method == "OPTIONS":
            return HttpResponse(
                status_code=204,
                headers={
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=b"",
            )

        if clean_method != "GET":
            return HttpResponse(
                status_code=405,
                headers={
                    "Content-Type": "application/json",
                    "Allow": "GET",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Method not allowed"}).encode("utf-8"),
            )

        if twin_match:
            return self._handle_get_twin(twin_match.group(1), req_headers)

        assert history_match is not None
        return self._handle_get_history(history_match.group(1), req_headers, query_params)

    def _handle_get_twin(
        self, machine_id: str, headers: Dict[str, str]
    ) -> HttpResponse:
        """Handle GET /v1/machines/{id}/twin.

        - Extracts session token from Authorization header.
        - Keeps token out of URLs, logs, and response bodies.
        - Sets Cache-Control: no-store on successful responses and masked denials.
        - Delegates to session-protected application method `get_twin_state`.
        - Returns identical 404 response for inaccessible or unknown machines.
        """
        auth_header = headers.get("authorization", "").strip()
        session_token: Optional[str] = None
        if auth_header:
            if auth_header.lower().startswith("bearer "):
                session_token = auth_header[7:].strip()
            else:
                session_token = auth_header

        # Delegate to application facade on the live scope per Checkpoint 04A
        twin_state = self.app.get_twin_state(
            machine_id=machine_id,
            session_token=session_token if session_token else None,
            run_scope="live",
        )

        # Inaccessible machines, unknown machines, and missing/invalid sessions
        # produce the exact same outward 404 response with Cache-Control: no-store.
        if twin_state is None:
            return HttpResponse(
                status_code=404,
                headers={
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Machine not found or access denied"}).encode("utf-8"),
            )

        issues = self.app.list_telemetry_quality_issues(
            machine_id=machine_id,
            session_token=session_token if session_token else None,
            run_scope="live",
            limit=10,
        ) or []

        # Format 200 OK response with channels, quality metadata, and Cache-Control: no-store
        channels_payload: Dict[str, Any] = {}
        for channel_name, snapshot in twin_state.channels.items():
            channels_payload[channel_name] = {
                "channel": snapshot.channel,
                "value": snapshot.value,
                "unit": snapshot.unit,
                "observed_at": snapshot.observed_at,
                "freshness": snapshot.freshness,
                "quality": snapshot.quality,
                "source_id": snapshot.source_id,
                "provenance": snapshot.provenance,
                "source_provenance": snapshot.provenance,
            }

        response_dict = {
            "machine_id": twin_state.machine_id,
            "channels": channels_payload,
            "quality_issues": [asdict(q) for q in issues],
        }

        return HttpResponse(
            status_code=200,
            headers={
                "Content-Type": "application/json",
                "Cache-Control": "no-store",
                **DEFAULT_CORS_HEADERS,
            },
            body=json.dumps(response_dict, indent=2).encode("utf-8"),
        )

    def _handle_get_history(
        self,
        machine_id: str,
        headers: Dict[str, str],
        query_params: Dict[str, List[str]],
    ) -> HttpResponse:
        """Handle GET /v1/machines/{id}/telemetry/history with masked 404 denial."""
        auth_header = headers.get("authorization", "").strip()
        session_token: Optional[str] = None
        if auth_header:
            if auth_header.lower().startswith("bearer "):
                session_token = auth_header[7:].strip()
            else:
                session_token = auth_header

        req_channel = query_params.get("channel", [None])[0]
        raw_limit = query_params.get("limit", ["60"])[0]
        try:
            parsed_limit = int(raw_limit)
        except (TypeError, ValueError):
            parsed_limit = 60

        history = self.app.get_telemetry_history(
            machine_id=machine_id,
            session_token=session_token if session_token else None,
            run_scope="live",
            channel=req_channel,
            limit=parsed_limit,
        )
        if history is None:
            return HttpResponse(
                status_code=404,
                headers={
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Machine not found or access denied"}).encode("utf-8"),
            )

        return HttpResponse(
            status_code=200,
            headers={
                "Content-Type": "application/json",
                "Cache-Control": "no-store",
                **DEFAULT_CORS_HEADERS,
            },
            body=json.dumps(history, indent=2).encode("utf-8"),
        )

    def __call__(
        self,
        environ: Dict[str, Any],
        start_response: Callable[[str, List[Tuple[str, str]]], Any],
    ) -> Iterable[bytes]:
        """WSGI entry point for standard-compliant HTTP server integration."""
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "")
        query = environ.get("QUERY_STRING", "")
        full_path = f"{path}?{query}" if query else path
        headers: Dict[str, str] = {}
        for key, value in environ.items():
            if key == "HTTP_AUTHORIZATION":
                headers["Authorization"] = value
            elif key.startswith("HTTP_"):
                header_name = key[5:].replace("_", "-").title()
                headers[header_name] = value

        response = self.handle(method, full_path, headers)
        status_text = f"{response.status_code} {HTTP_STATUS_REASONS.get(response.status_code, 'OK')}"
        response_headers = list(response.headers.items())
        response_headers.append(("Content-Length", str(len(response.body))))
        start_response(status_text, response_headers)
        return [response.body]
