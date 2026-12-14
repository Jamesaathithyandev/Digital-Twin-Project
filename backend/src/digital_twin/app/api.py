"""Application HTTP API router and entry point.

CDT Stage 03 -> Stage 07+ (Document 007 §5 & Document 032 §2).
Standard library only; provides WSGI application for Digital Twin monolith.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.assets.api import AssetHttpAdapter
from digital_twin.features.explanations.api import ExplanationsHttpAdapter
from digital_twin.features.investigations.api import InvestigationHttpAdapter
from digital_twin.features.knowledge.api import KnowledgeHttpAdapter
from digital_twin.features.knowledge_exchange.api import ExchangeHttpAdapter
from digital_twin.features.simulation.api import SimulationHttpAdapter
from digital_twin.features.telemetry.api import TelemetryHttpAdapter
from digital_twin.features.twins.api import (
    DEFAULT_CORS_HEADERS,
    HTTP_STATUS_REASONS,
    HttpResponse,
    SanitizedWSGIRequestHandler,
    TwinHttpAdapter,
)


class DigitalTwinHttpApp:
    """Application-level HTTP router delegating to feature transport adapters."""

    def __init__(self, app: Optional[DigitalTwinApp] = None) -> None:
        self.app = app or DigitalTwinApp()
        self.twin_adapter = TwinHttpAdapter(self.app)
        self.asset_adapter = AssetHttpAdapter(self.app)
        self.investigation_adapter = InvestigationHttpAdapter(self.app)
        self.explanations_adapter = ExplanationsHttpAdapter(self.app)
        self.knowledge_adapter = KnowledgeHttpAdapter(self.app)
        self.exchange_adapter = ExchangeHttpAdapter(self.app)
        self.simulation_adapter = SimulationHttpAdapter(self.app)
        self.telemetry_adapter = TelemetryHttpAdapter(self.app)

    def handle(
        self,
        method: str,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        """Handle in-memory HTTP request directly."""
        clean_path = (path or "").split("?")[0]
        if clean_path.startswith("/v1/machines/") and (
            clean_path.rstrip("/").endswith("/scenarios")
            or clean_path.rstrip("/").endswith("/simulations")
        ):
            return self.simulation_adapter.handle(method, path, headers=headers, body=body)

        if (
            clean_path in ("/v1/machines", "/v1/machines/")
            or clean_path in ("/v1/factories", "/v1/factories/")
            or clean_path.startswith("/v1/factories/")
        ):
            return self.asset_adapter.handle(method, path, headers=headers, body=body)

        if clean_path.startswith("/v1/machines/") and (
            clean_path.rstrip("/").endswith("/twin")
            or clean_path.rstrip("/").endswith("/telemetry/history")
        ):
            return self.twin_adapter.handle(method, path, headers=headers, body=body)

        if clean_path.startswith("/v1/machines/") and (
            clean_path.rstrip("/").endswith("/scenarios")
            or clean_path.rstrip("/").endswith("/simulations")
        ):
            return self.simulation_adapter.handle(method, path, headers=headers, body=body)

        if (
            clean_path.startswith("/v1/assistant/")
            or clean_path.startswith("/v1/agents/")
            or (
                clean_path.startswith("/v1/investigations/")
                and clean_path.rstrip("/").endswith("/report")
            )
        ):
            return self.explanations_adapter.handle(method, path, headers=headers, body=body)

        if (
            (clean_path.startswith("/v1/machines/") and clean_path.rstrip("/").endswith("/investigations"))
            or clean_path.startswith("/v1/investigations")
            or clean_path.startswith("/v1/evidence/")
        ):
            return self.investigation_adapter.handle(method, path, headers=headers, body=body)

        if clean_path in ("/v1/telemetry", "/v1/telemetry/"):
            return self.telemetry_adapter.handle(method, path, headers=headers, body=body)

        if clean_path.startswith("/v1/machines/") and (
            clean_path.rstrip("/").endswith("/scenarios")
            or clean_path.rstrip("/").endswith("/simulations")
        ):
            return self.simulation_adapter.handle(method, path, headers=headers, body=body)

        if (
            clean_path.startswith("/v1/local-cases")
            or clean_path.startswith("/v1/publications")
            or clean_path.startswith("/v1/cases/")
            or clean_path.startswith("/v1/exchange/")
        ):
            return self.exchange_adapter.handle(method, path, headers=headers, body=body)

        if clean_path.startswith("/v1/manuals"):
            return self.knowledge_adapter.handle(method, path, headers=headers, body=body)

        return HttpResponse(
            status_code=404,
            headers={
                "Content-Type": "application/json",
                "Cache-Control": "no-store",
                **DEFAULT_CORS_HEADERS,
            },
            body=b'{"error": "Not found"}',
        )

    def __call__(
        self,
        environ: Dict[str, Any],
        start_response: Callable[[str, List[Tuple[str, str]]], Any],
    ) -> Iterable[bytes]:
        """WSGI entry point."""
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

        body: Optional[bytes] = None
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > 0 and "wsgi.input" in environ:
            body = environ["wsgi.input"].read(length)

        response = self.handle(method, full_path, headers, body=body)
        status_text = f"{response.status_code} {HTTP_STATUS_REASONS.get(response.status_code, 'OK')}"
        response_headers = list(response.headers.items())
        response_headers.append(("Content-Length", str(len(response.body))))
        start_response(status_text, response_headers)
        return [response.body]
