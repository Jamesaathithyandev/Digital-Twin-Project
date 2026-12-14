"""HTTP transport adapter for live and physical telemetry ingestion.

CDT Stage 10 (Document 007 §5 & Document 014 §4):
- Exposes POST /v1/telemetry accepting authenticated physical/simulated source readings
  (single reading JSON object or {"readings": [...]} batch).
- Resolves source credential strictly from Authorization: Bearer or X-Source-Credential header.
- Enforces generic 403 'Ingestion access denied' without leaking asset or secret details.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Dict, List, Optional

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.telemetry.service import QualityRejectedError
from digital_twin.features.twins.api import DEFAULT_CORS_HEADERS, HttpResponse


def _json_response(
    status_code: int, payload: Any, extra_headers: Optional[Dict[str, str]] = None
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
        body=json.dumps(payload).encode("utf-8"),
    )


def _extract_source_credential(headers: Optional[Dict[str, str]]) -> Optional[str]:
    req_headers = {k.lower(): v for k, v in (headers or {}).items()}
    explicit = req_headers.get("x-source-credential")
    if explicit and explicit.strip():
        return explicit.strip()
    auth = req_headers.get("authorization")
    if not auth or not auth.strip():
        return None
    raw = auth.strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip() or None
    return raw


class TelemetryHttpAdapter:
    """HTTP transport adapter handling POST /v1/telemetry."""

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
        if clean_method == "OPTIONS":
            return HttpResponse(
                status_code=204,
                headers={"Cache-Control": "no-store", **DEFAULT_CORS_HEADERS},
                body=b"",
            )
        if clean_method != "POST":
            return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})

        credential = _extract_source_credential(headers)
        if not credential:
            return _json_response(403, {"error": "Ingestion access denied"})

        try:
            payload = json.loads((body or b"{}").decode("utf-8"))
        except Exception:
            return _json_response(400, {"error": "Invalid JSON payload"})

        if not isinstance(payload, dict):
            return _json_response(400, {"error": "JSON object required"})

        items: List[Dict[str, Any]]
        if isinstance(payload.get("readings"), list):
            items = [r for r in payload["readings"] if isinstance(r, dict)]
            if len(items) != len(payload["readings"]) or not items:
                return _json_response(400, {"error": "Invalid readings batch"})
            is_batch = True
        else:
            items = [payload]
            is_batch = False

        ingested = []
        for item in items:
            try:
                obs = self.app.ingest_reading(
                    event_id=str(item.get("event_id", "")),
                    source_id=str(item.get("source_id", "")),
                    channel=str(item.get("channel", "")),
                    value=item.get("value"),
                    unit=str(item.get("unit", "")),
                    observed_at=str(item.get("observed_at", "")),
                    machine_id=item.get("machine_id"),
                    run_scope=str(item.get("run_scope", "live")),
                    credential=credential,
                    quality=str(item.get("quality", "valid")),
                )
            except PermissionError:
                return _json_response(403, {"error": "Ingestion access denied"})
            except QualityRejectedError as exc:
                return _json_response(
                    422,
                    {
                        "error": str(exc),
                        "quality_issue": asdict(exc.issue) if exc.issue is not None else None,
                    },
                )
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})
            ingested.append(
                {
                    "event_id": obs.event_id,
                    "source_id": obs.source_id,
                    "machine_id": obs.machine_id,
                    "channel": obs.channel,
                    "value": obs.value,
                    "unit": obs.unit,
                    "observed_at": obs.observed_at,
                    "received_at": obs.received_at,
                    "provenance": obs.provenance,
                    "run_scope": obs.run_scope,
                    "profile_version": obs.profile_version,
                }
            )

        if is_batch:
            return _json_response(201, {"accepted": len(ingested), "observations": ingested})
        return _json_response(201, ingested[0])
