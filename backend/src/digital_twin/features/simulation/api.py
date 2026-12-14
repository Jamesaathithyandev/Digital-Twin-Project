"""HTTP transport adapter for machine-connected fault simulation and scenario catalog routes."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional
from urllib.parse import unquote

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.identity.service import AuthenticationError
from digital_twin.features.simulation.role_demo import IdempotencyConflictError
from digital_twin.features.twins.api import DEFAULT_CORS_HEADERS, HttpResponse


def _extract_bearer_token(headers: Dict[str, str]) -> Optional[str]:
    auth_header = headers.get("authorization", "").strip()
    if not auth_header:
        return None
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return auth_header


def _json_response(
    status_code: int,
    payload: Dict[str, Any],
    extra_headers: Optional[Dict[str, str]] = None,
) -> HttpResponse:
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
        body=json.dumps(payload, indent=2).encode("utf-8"),
    )


class SimulationHttpAdapter:
    """HTTP adapter for authorized machine simulation runs and supported scenario listings."""

    SCENARIOS_RE = re.compile(r"^/v1/machines/([^/]+)/scenarios/?$")
    SIMULATIONS_RE = re.compile(r"^/v1/machines/([^/]+)/simulations/?$")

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
        req_headers = {k.lower(): v for k, v in (headers or {}).items()}
        if clean_method == "OPTIONS":
            return HttpResponse(
                status_code=204,
                headers={"Cache-Control": "no-store", **DEFAULT_CORS_HEADERS},
                body=b"",
            )

        token = _extract_bearer_token(req_headers)
        if not token:
            return _json_response(401, {"error": "Access denied"})
        try:
            self.app.identity.resolve_session(token)
        except AuthenticationError:
            return _json_response(401, {"error": "Access denied"})

        clean_path = (path or "").split("?")[0]

        m_scen = self.SCENARIOS_RE.match(clean_path)
        if m_scen:
            if clean_method != "GET":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            machine_id = unquote(m_scen.group(1))
            res = self.app.list_machine_scenarios(machine_id=machine_id, session_token=token)
            if res is None:
                return _json_response(404, {"error": "Machine not found or access denied"})
            return _json_response(200, res)

        m_sim = self.SIMULATIONS_RE.match(clean_path)
        if m_sim:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            machine_id = unquote(m_sim.group(1))
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})

            scenario = str(payload.get("scenario", "")).strip()
            if not scenario:
                return _json_response(400, {"error": "scenario is required"})

            raw_seed = payload.get("seed", 42)
            if isinstance(raw_seed, bool):
                return _json_response(400, {"error": "seed must be an integer"})
            try:
                seed = int(raw_seed)
            except (TypeError, ValueError):
                return _json_response(400, {"error": "seed must be an integer"})

            duration_seconds = payload.get("duration_seconds")
            if duration_seconds is not None:
                if isinstance(duration_seconds, bool):
                    return _json_response(400, {"error": "duration_seconds must be numeric"})
                try:
                    duration_seconds = float(duration_seconds)
                except (TypeError, ValueError):
                    return _json_response(400, {"error": "duration_seconds must be numeric"})

            raw_interval = payload.get("reporting_interval_seconds", 1.0)
            if isinstance(raw_interval, bool):
                return _json_response(400, {"error": "reporting_interval_seconds must be numeric"})
            try:
                reporting_interval_seconds = float(raw_interval)
            except (TypeError, ValueError):
                return _json_response(400, {"error": "reporting_interval_seconds must be numeric"})

            try:
                result = self.app.run_machine_simulation(
                    machine_id=machine_id,
                    scenario=scenario,
                    session_token=token,
                    run_id=payload.get("run_id"),
                    idempotency_key=payload.get("idempotency_key"),
                    retry_failed=bool(payload.get("retry_failed", False)),
                    seed=seed,
                    duration_seconds=duration_seconds,
                    reporting_interval_seconds=reporting_interval_seconds,
                )
            except IdempotencyConflictError as exc:
                return _json_response(409, {"error": str(exc)})
            except PermissionError as exc:
                return _json_response(403, {"error": str(exc) or "Permission denied"})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})

            if result is None:
                return _json_response(404, {"error": "Machine not found or access denied"})

            status_code = 200 if result.get("idempotent_replay") else 201
            return _json_response(status_code, result)

        return _json_response(404, {"error": "Not found"})
