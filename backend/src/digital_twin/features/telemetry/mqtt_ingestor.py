"""Local MQTT subscriber bridge routing device telemetry into DigitalTwinApp.ingest_reading.

Subscribes to versioned topic paths ``digital-twin/v1/telemetry/<source_id>/<channel>``,
enforces per-device credentials, quality flags, units, timestamps, and duplicate handling
strictly through ``app.ingest_reading(...)``, and never logs device secrets.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional

from digital_twin.features.telemetry.service import QualityRejectedError

try:
    import paho.mqtt.client as mqtt  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional runtime guard
    mqtt = None  # type: ignore[assignment]


DEFAULT_MQTT_TOPIC = "digital-twin/v1/telemetry/+/+"


@dataclass(frozen=True)
class MqttIngestOutcome:
    """Result of validating and ingesting one MQTT telemetry message."""

    status: str  # "accepted", "duplicate", "quality_rejected", "auth_denied", "invalid"
    topic: str
    source_id: str = ""
    machine_id: str = ""
    channel: str = ""
    event_id: str = ""
    reason: str = ""


class MqttTelemetryBridge:
    """Thread-safe MQTT subscriber feeding DigitalTwinApp validated telemetry ingestion."""

    def __init__(
        self,
        app: Any,
        *,
        broker_host: str = "127.0.0.1",
        broker_port: int = 1883,
        topic: str = DEFAULT_MQTT_TOPIC,
        client_id: str = "digital-twin-local-ingestor",
    ) -> None:
        self.app = app
        self.broker_host = broker_host
        self.broker_port = int(broker_port)
        self.topic = topic
        self.client_id = client_id

        self._lock = threading.Lock()
        self._client: Optional[Any] = None
        self._connected = threading.Event()
        self._running = False
        self.accepted_count = 0
        self.duplicate_count = 0
        self.quality_rejected_count = 0
        self.auth_denied_count = 0
        self.invalid_count = 0
        self.last_error: str = ""
        self.last_event_id: str = ""

    def snapshot(self) -> Dict[str, Any]:
        """Return safe telemetry bridge counters (zero credentials)."""
        with self._lock:
            return {
                "connected": self._connected.is_set(),
                "broker_host": self.broker_host,
                "broker_port": self.broker_port,
                "topic": self.topic,
                "accepted_count": self.accepted_count,
                "duplicate_count": self.duplicate_count,
                "quality_rejected_count": self.quality_rejected_count,
                "auth_denied_count": self.auth_denied_count,
                "invalid_count": self.invalid_count,
                "last_event_id": self.last_event_id,
                "last_error": self.last_error,
            }

    def process_message(self, topic: str, payload_bytes: bytes) -> MqttIngestOutcome:
        """Parse, authenticate, and ingest a single MQTT telemetry payload through DigitalTwinApp."""
        try:
            payload = json.loads((payload_bytes or b"").decode("utf-8"))
        except Exception:
            with self._lock:
                self.invalid_count += 1
                self.last_error = f"Malformed JSON payload on topic '{topic}'"
            return MqttIngestOutcome(status="invalid", topic=topic, reason="Malformed JSON payload")

        if not isinstance(payload, dict):
            with self._lock:
                self.invalid_count += 1
                self.last_error = "Payload must be a JSON object"
            return MqttIngestOutcome(status="invalid", topic=topic, reason="JSON object required")

        schema_ver = str(payload.get("schema_version") or "1.0").strip()
        if schema_ver != "1.0":
            with self._lock:
                self.invalid_count += 1
                self.last_error = f"Unsupported payload schema_version '{schema_ver}'"
            return MqttIngestOutcome(
                status="invalid",
                topic=topic,
                reason=f"Unsupported schema_version '{schema_ver}'",
            )

        topic_parts = [p for p in (topic or "").split("/") if p]
        topic_source = topic_parts[3] if len(topic_parts) >= 5 else ""
        topic_channel = topic_parts[4] if len(topic_parts) >= 5 else ""

        source_id = str(payload.get("source_id") or topic_source).strip()
        channel = str(payload.get("channel") or topic_channel).strip().lower()
        event_id = str(payload.get("event_id") or "").strip()
        credential = str(payload.get("credential") or "").strip()
        if not credential:
            with self._lock:
                self.auth_denied_count += 1
                self.last_error = "Ingestion access denied (missing device credential)"
            return MqttIngestOutcome(
                status="auth_denied",
                topic=topic,
                source_id=source_id,
                channel=channel,
                event_id=event_id,
                reason="Ingestion access denied",
            )

        if topic_source and topic_source != source_id:
            with self._lock:
                self.invalid_count += 1
                self.last_error = "Topic source mismatch"
            return MqttIngestOutcome(
                status="invalid",
                topic=topic,
                source_id=source_id,
                channel=channel,
                event_id=event_id,
                reason="Topic source mismatch",
            )

        if topic_channel and topic_channel.lower() != channel:
            with self._lock:
                self.invalid_count += 1
                self.last_error = "Topic channel mismatch"
            return MqttIngestOutcome(
                status="invalid",
                topic=topic,
                source_id=source_id,
                channel=channel,
                event_id=event_id,
                reason="Topic channel mismatch",
            )

        machine_id = payload.get("machine_id")
        run_scope = str(payload.get("run_scope") or "live").strip()
        quality = str(payload.get("quality") or "valid").strip().lower()

        prior_existing = None
        if quality == "valid" and source_id and event_id:
            prior_existing = self.app.telemetry._repo.get_by_key(source_id, run_scope, event_id)

        try:
            obs = self.app.ingest_reading(
                event_id=event_id,
                source_id=source_id,
                channel=channel,
                value=payload.get("value"),
                unit=str(payload.get("unit") or ""),
                observed_at=str(payload.get("observed_at") or ""),
                machine_id=machine_id,
                run_scope=run_scope,
                credential=credential,
                quality=quality,
            )
        except PermissionError:
            with self._lock:
                self.auth_denied_count += 1
                self.last_error = f"Ingestion access denied for source '{source_id}'"
            return MqttIngestOutcome(
                status="auth_denied",
                topic=topic,
                source_id=source_id,
                channel=channel,
                event_id=event_id,
                reason="Ingestion access denied",
            )
        except QualityRejectedError as exc:
            with self._lock:
                self.quality_rejected_count += 1
                self.last_error = str(exc)
            return MqttIngestOutcome(
                status="quality_rejected",
                topic=topic,
                source_id=source_id,
                machine_id=str(machine_id or (exc.issue.machine_id if exc.issue else "")),
                channel=channel,
                event_id=event_id,
                reason=str(exc),
            )
        except ValueError as exc:
            with self._lock:
                self.invalid_count += 1
                self.last_error = str(exc)
            return MqttIngestOutcome(
                status="invalid",
                topic=topic,
                source_id=source_id,
                channel=channel,
                event_id=event_id,
                reason=str(exc),
            )

        was_dup = prior_existing is not None
        with self._lock:
            self.last_event_id = obs.event_id
            if was_dup:
                self.duplicate_count += 1
            else:
                self.accepted_count += 1
        return MqttIngestOutcome(
            status="duplicate" if was_dup else "accepted",
            topic=topic,
            source_id=obs.source_id,
            machine_id=obs.machine_id,
            channel=obs.channel,
            event_id=obs.event_id,
        )

    def start(self, *, connect_timeout: float = 5.0) -> bool:
        """Connect to local MQTT broker and begin processing telemetry messages."""
        if mqtt is None:
            raise RuntimeError("paho-mqtt package is not installed")
        if self._running:
            return self._connected.is_set()

        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id)

        def on_connect(_cli: Any, _userdata: Any, _flags: Any, reason_code: Any, _props: Any = None) -> None:
            if getattr(reason_code, "value", reason_code) == 0:
                _cli.subscribe(self.topic, qos=1)
                self._connected.set()

        def on_disconnect(_cli: Any, _userdata: Any, _flags: Any, _reason_code: Any, _props: Any = None) -> None:
            self._connected.clear()

        def on_message(_cli: Any, _userdata: Any, msg: Any) -> None:
            self.process_message(getattr(msg, "topic", ""), getattr(msg, "payload", b""))

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        self._client = client
        self._running = True
        client.connect(self.broker_host, self.broker_port, keepalive=30)
        client.loop_start()
        deadline = time.monotonic() + connect_timeout
        while time.monotonic() < deadline and not self._connected.is_set():
            time.sleep(0.05)
        return self._connected.is_set()

    def stop(self) -> None:
        """Disconnect and stop the MQTT background network thread cleanly."""
        self._running = False
        if self._client is not None:
            try:
                self._client.loop_stop()
            except Exception:
                pass
            try:
                self._client.disconnect()
            except Exception:
                pass
            self._client = None
        self._connected.clear()
