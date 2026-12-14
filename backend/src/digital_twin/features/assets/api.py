"""HTTP transport adapter for Asset state routes.

CDT Stage 03 · Checkpoint 03K (Document 006 FR-01, Document 007 §5 & Document 032 §2.1).
Exposes GET /v1/machines as a read-only endpoint.
Standard library only; no external web framework dependencies.
"""

from __future__ import annotations

from dataclasses import asdict
import json
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.twins.api import (
    DEFAULT_CORS_HEADERS,
    HTTP_STATUS_REASONS,
    HttpResponse,
)


def _extract_bearer_token(headers: Dict[str, str]) -> Optional[str]:
    auth_header = headers.get("authorization", "").strip()
    if not auth_header:
        return None
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return auth_header


class AssetHttpAdapter:
    """HTTP transport adapter for machine, factory, and floor layout queries."""

    MACHINES_ROUTE_PATTERN = re.compile(r"^/v1/machines/?$")
    FACTORIES_ROUTE_PATTERN = re.compile(r"^/v1/factories/?$")
    FACTORY_DETAIL_ROUTE_PATTERN = re.compile(r"^/v1/factories/([^/]+)(?:/floor)?/?$")

    def __init__(self, app: DigitalTwinApp) -> None:
        self.app = app

    def handle(
        self,
        method: str,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        """Dispatch and handle HTTP request for machine and factory assets."""
        clean_method = (method or "GET").upper()
        clean_path = (path or "").split("?")[0]  # Strip query string if present
        req_headers = {k.lower(): v for k, v in (headers or {}).items()}

        is_machines = self.MACHINES_ROUTE_PATTERN.match(clean_path) is not None
        is_factories = self.FACTORIES_ROUTE_PATTERN.match(clean_path) is not None
        factory_match = self.FACTORY_DETAIL_ROUTE_PATTERN.match(clean_path)

        if not is_machines and not is_factories and factory_match is None:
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

        if is_machines:
            return self._handle_list_machines(req_headers)
        if is_factories:
            return self._handle_list_factories(req_headers)
        assert factory_match is not None
        return self._handle_get_factory(factory_match.group(1), req_headers)

    def _handle_list_machines(self, headers: Dict[str, str]) -> HttpResponse:
        """Handle GET /v1/machines.

        - Extracts session token from Authorization header.
        - Resolves caller from session token and filters allowed machines.
        - Returns machine IDs and display names in stable sorted order.
        - Uses generic denial with Cache-Control: no-store for invalid/missing/expired sessions.
        """
        auth_header = headers.get("authorization", "").strip()
        session_token: Optional[str] = None
        if auth_header:
            if auth_header.lower().startswith("bearer "):
                session_token = auth_header[7:].strip()
            else:
                session_token = auth_header

        # Delegate to application facade
        machines = self.app.list_machines(
            session_token=session_token if session_token else None
        )

        # Invalid, missing, or expired sessions produce generic denial with Cache-Control: no-store
        if machines is None:
            return HttpResponse(
                status_code=401,
                headers={
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Access denied"}).encode("utf-8"),
            )

        # Format 200 OK response with machine IDs and display names in stable order
        machines_payload = [
            {
                "machine_id": m.machine_id,
                "display_name": m.display_name,
            }
            for m in machines
        ]

        response_dict = {
            "machines": machines_payload,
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

    def _serialize_factory(
        self,
        factory: Any,
        *,
        equipment_count: Optional[int] = None,
        connected_twin_count: Optional[int] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "factory_id": factory.factory_id,
            "display_name": factory.display_name,
            "plant_type": factory.plant_type,
            "description": factory.description,
            "floor_columns": factory.floor_columns,
            "floor_rows": factory.floor_rows,
            "zones": [asdict(z) for z in factory.zones],
        }
        if equipment_count is not None:
            payload["equipment_count"] = equipment_count
        if connected_twin_count is not None:
            payload["connected_twin_count"] = connected_twin_count
        return payload

    def _handle_list_factories(self, headers: Dict[str, str]) -> HttpResponse:
        session_token = _extract_bearer_token(headers)
        factories = self.app.list_factories(session_token=session_token)
        if factories is None:
            return HttpResponse(
                status_code=401,
                headers={
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Access denied"}).encode("utf-8"),
            )

        return HttpResponse(
            status_code=200,
            headers={
                "Content-Type": "application/json",
                "Cache-Control": "no-store",
                **DEFAULT_CORS_HEADERS,
            },
            body=json.dumps(
                {
                    "factories": [
                        self._serialize_factory(
                            factory,
                            equipment_count=eq_count,
                            connected_twin_count=twin_count,
                        )
                        for factory, eq_count, twin_count in factories
                    ]
                },
                indent=2,
            ).encode("utf-8"),
        )

    def _handle_get_factory(
        self, factory_id: str, headers: Dict[str, str]
    ) -> HttpResponse:
        session_token = _extract_bearer_token(headers)
        result = self.app.get_factory_floor(factory_id, session_token=session_token)
        if result is None:
            return HttpResponse(
                status_code=404,
                headers={
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                    **DEFAULT_CORS_HEADERS,
                },
                body=json.dumps({"error": "Factory not found or access denied"}).encode("utf-8"),
            )

        factory, equipment = result
        connected_count = sum(
            1 for item in equipment if not item.is_illustrative and item.twin_machine_id is not None
        )
        return HttpResponse(
            status_code=200,
            headers={
                "Content-Type": "application/json",
                "Cache-Control": "no-store",
                **DEFAULT_CORS_HEADERS,
            },
            body=json.dumps(
                {
                    "factory": self._serialize_factory(
                        factory,
                        equipment_count=len(equipment),
                        connected_twin_count=connected_count,
                    ),
                    "equipment": [
                        {
                            "equipment_id": item.equipment_id,
                            "factory_id": item.factory_id,
                            "display_name": item.display_name,
                            "equipment_type": item.equipment_type,
                            "zone_id": item.zone_id,
                            "zone_label": item.zone_label,
                            "pos_x": item.pos_x,
                            "pos_y": item.pos_y,
                            "rotation_deg": item.rotation_deg,
                            "twin_machine_id": item.twin_machine_id,
                            "twin_role_note": item.twin_role_note,
                            "is_illustrative": item.is_illustrative,
                            "supported_channels": list(item.supported_channels),
                        }
                        for item in equipment
                    ],
                },
                indent=2,
            ).encode("utf-8"),
        )
