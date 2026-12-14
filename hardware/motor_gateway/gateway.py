"""Physical telemetry gateway translating motor rig sensor frames to POST /v1/telemetry.

CDT Stage 10 (Document 006 FR-02..04, FR-16, Document 014 §§3-7):
- Keeps source credentials out of logs and persisted configuration.
- Translates raw sensor summaries into versioned telemetry payloads with stable event IDs
  that persist across retries and preserve valid zero values (stopped motor 0.0 RPM / 0.0 A).
- Exposes explicit missing/clipped/fault quality handling without fabricating values.
- Maintains a bounded ring buffer on connectivity interruption, tracks dropped items, and
  safely retries delivery so the backend deduplicates retried event IDs cleanly.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, Optional, Tuple


@dataclass(frozen=True)
class PhysicalGatewayConfig:
    """Versioned gateway profile configuration matching CDT-DOC-014 §4."""

    source_id: str
    machine_id: str
    telemetry_url: str = "http://127.0.0.1:8000/v1/telemetry"
    firmware_revision: str = "gw-fw-v1.0.0"
    profile_version: str = "1.0.0"
    reporting_interval_seconds: float = 1.0
    clock_basis: str = "gateway_utc"  # "source_ntp" or "gateway_utc"
    run_scope: str = "live"
    max_buffer_size: int = 100
    available_features: Tuple[str, ...] = ("rpm", "temperature", "vibration", "current")
    unavailable_features: Tuple[str, ...] = ("bearing_spectral_feature",)
    credential_env_var: str = "DIGITAL_TWIN_SOURCE_CREDENTIAL"


@dataclass(frozen=True)
class RawSensorFrame:
    """Single sensor channel summary acquired from physical controller/ADC."""

    sequence_no: int
    channel: str
    raw_value: Optional[float]
    raw_unit: str
    observed_at: str
    quality: str = "valid"  # "valid", "missing", "clipped", "sensor_fault"
    aggregation_span_seconds: float = 1.0


@dataclass(frozen=True)
class BufferedTelemetryEvent:
    """Normalized POST /v1/telemetry envelope held cleanly in bounded retry queue."""

    event_id: str
    payload: Dict[str, Any]
    attempts: int = 0


@dataclass(frozen=True)
class GatewayFlushReport:
    """Diagnostic summary of one gateway transmission cycle."""

    sent_ok: int
    retried_pending: int
    dropped_overflow: int
    rejected_quality: int
    last_error: Optional[str] = None


class PhysicalTelemetryGateway:
    """Hardware-to-backend adapter implementing CDT-DOC-014 buffering, quality, and retries."""

    def __init__(
        self,
        config: PhysicalGatewayConfig,
        *,
        credential: Optional[str] = None,
        transport: Optional[Callable[[str, Dict[str, str], bytes], Tuple[int, bytes]]] = None,
    ) -> None:
        self.config = config
        self._credential = credential or os.environ.get(config.credential_env_var) or ""
        if not self._credential:
            raise ValueError(
                f"Physical gateway credential must be provisioned via '{config.credential_env_var}' or runtime injection"
            )
        self._buffer: Deque[BufferedTelemetryEvent] = deque()
        self._transport = transport or self._default_http_post
        self.dropped_overflow_count: int = 0
        self.rejected_quality_count: int = 0
        self.sent_ok_count: int = 0

    def __repr__(self) -> str:
        # Secrets are never exposed in repr/logs (Doc 014 §4 & NFR-02)
        return (
            f"PhysicalTelemetryGateway(source_id={self.config.source_id!r}, "
            f"machine_id={self.config.machine_id!r}, firmware={self.config.firmware_revision!r}, "
            f"buffered={len(self._buffer)})"
        )

    @property
    def buffered_count(self) -> int:
        return len(self._buffer)

    @staticmethod
    def _default_http_post(url: str, headers: Dict[str, str], body: bytes) -> Tuple[int, bytes]:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def build_event_id(self, frame: RawSensorFrame) -> str:
        """Stable per-reading identity surviving gateway reconnects/retries."""
        clean_fw = self.config.firmware_revision.replace(" ", "_")
        return f"phys-{self.config.source_id}-{clean_fw}-{frame.channel.lower()}-{frame.sequence_no}"

    def acquire_frame(self, frame: RawSensorFrame) -> Optional[BufferedTelemetryEvent]:
        """Validate sensor frame quality and enqueue valid reading into bounded FIFO buffer."""
        if frame.quality != "valid" or frame.raw_value is None:
            self.rejected_quality_count += 1
            return None

        payload: Dict[str, Any] = {
            "event_id": self.build_event_id(frame),
            "source_id": self.config.source_id,
            "machine_id": self.config.machine_id,
            "channel": frame.channel.lower(),
            "value": float(frame.raw_value),
            "unit": frame.raw_unit,
            "observed_at": frame.observed_at,
            "run_scope": self.config.run_scope,
            "quality": frame.quality,
            "clock_basis": self.config.clock_basis,
            "firmware_revision": self.config.firmware_revision,
            "profile_version": self.config.profile_version,
            "aggregation_span_seconds": frame.aggregation_span_seconds,
        }
        item = BufferedTelemetryEvent(event_id=payload["event_id"], payload=payload)
        if len(self._buffer) >= self.config.max_buffer_size:
            self._buffer.popleft()
            self.dropped_overflow_count += 1
        self._buffer.append(item)
        return item

    def flush(self, *, simulate_partial_ack_drop: bool = False) -> GatewayFlushReport:
        """Attempt transmission of buffered events while retaining unacknowledged events cleanly."""
        sent_this_cycle = 0
        last_err: Optional[str] = None
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {self._credential}",
        }

        while self._buffer:
            head = self._buffer[0]
            body = json.dumps(head.payload).encode("utf-8")
            try:
                status_code, resp_body = self._transport(self.config.telemetry_url, headers, body)
            except Exception as exc:
                last_err = str(exc) or "Transport disconnected"
                self._buffer[0] = BufferedTelemetryEvent(
                    event_id=head.event_id, payload=head.payload, attempts=head.attempts + 1
                )
                break

            if 200 <= status_code < 300:
                if simulate_partial_ack_drop:
                    # Simulate dropped HTTP response after backend write -> leave head queued once for retry test!
                    self._buffer[0] = BufferedTelemetryEvent(
                        event_id=head.event_id, payload=head.payload, attempts=head.attempts + 1
                    )
                    last_err = "Simulated ACK timeout after server commit"
                    break
                self._buffer.popleft()
                sent_this_cycle += 1
                self.sent_ok_count += 1
            elif status_code in (400, 403, 404, 422):
                # Non-retryable contract or authorization failure: pop and record failure
                self._buffer.popleft()
                self.rejected_quality_count += 1
                last_err = f"HTTP {status_code}: {resp_body.decode('utf-8', errors='replace')}"
            else:
                last_err = f"HTTP {status_code}"
                self._buffer[0] = BufferedTelemetryEvent(
                    event_id=head.event_id, payload=head.payload, attempts=head.attempts + 1
                )
                break

        return GatewayFlushReport(
            sent_ok=sent_this_cycle,
            retried_pending=len(self._buffer),
            dropped_overflow=self.dropped_overflow_count,
            rejected_quality=self.rejected_quality_count,
            last_error=last_err,
        )
