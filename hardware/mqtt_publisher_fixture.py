"""Reproducible MQTT development publisher fixture matching the ESP32 wire contract.

Explicitly labelled as a software development publisher fixture (never an energized physical sensor trial).
Supports versioned payloads (schema_version='1.0'), per-device credentials, temperature/vibration/
pressure/current/rpm channels, quality flags, bounded offline buffering, and retry deduplication.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, List, Optional, Tuple

import paho.mqtt.client as mqtt  # type: ignore[import-untyped]


@dataclass(frozen=True)
class MqttReadingSpec:
    """Single deterministic fixture sample targeting a registered source and channel."""

    sequence_no: int
    channel: str
    value: Optional[float]
    unit: str
    observed_at: str
    quality: str = "valid"


class DevelopmentMqttPublisher:
    """Buffered MQTT publisher mirroring the ESP32 firmware contract over local Mosquitto."""

    def __init__(
        self,
        *,
        broker_host: str = "127.0.0.1",
        broker_port: int = 1883,
        source_id: str = "esp32-bench-01",
        machine_id: str = "machine-esp32-bench-01",
        credential: str = "",
        firmware_revision: str = "dev-fixture-v1.0",
        max_buffer: int = 64,
        run_scope: str = "live",
    ) -> None:
        self.broker_host = broker_host
        self.broker_port = int(broker_port)
        self.source_id = source_id
        self.machine_id = machine_id
        self._credential = credential or os.environ.get("DIGITAL_TWIN_SOURCE_CREDENTIAL", "")
        self.firmware_revision = firmware_revision
        self.run_scope = run_scope
        self.buffer: Deque[Tuple[str, Dict[str, Any]]] = deque(maxlen=max_buffer)
        self.dropped_overflow = 0
        self.published_ok = 0

    def enqueue(self, spec: MqttReadingSpec) -> str:
        """Build a versioned MQTT event and hold in bounded reconnect ring buffer."""
        event_id = f"mqtt-{self.source_id}-{self.firmware_revision}-{spec.channel.lower()}-{spec.sequence_no:04d}"
        topic = f"digital-twin/v1/telemetry/{self.source_id}/{spec.channel.lower()}"
        payload: Dict[str, Any] = {
            "schema_version": "1.0",
            "fixture_mode": "development_mqtt_publisher",
            "event_id": event_id,
            "source_id": self.source_id,
            "machine_id": self.machine_id,
            "channel": spec.channel.lower(),
            "value": spec.value,
            "unit": spec.unit,
            "observed_at": spec.observed_at,
            "quality": spec.quality,
            "run_scope": self.run_scope,
            "firmware_revision": self.firmware_revision,
            "profile_version": "1.0.0",
            "credential": self._credential,
        }
        if len(self.buffer) >= (self.buffer.maxlen or 64):
            self.buffer.popleft()
            self.dropped_overflow += 1
        self.buffer.append((topic, payload))
        return event_id

    def flush(self, *, client_id: str = "dev-mqtt-fixture-pub", duplicate_first: bool = False) -> int:
        """Publish all buffered events to local Mosquitto broker with QoS 1."""
        cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        cli.connect(self.broker_host, self.broker_port, keepalive=15)
        cli.loop_start()
        sent = 0
        try:
            first_duplicate_done = False
            while self.buffer:
                topic, payload = self.buffer[0]
                raw = json.dumps(payload).encode("utf-8")
                info = cli.publish(topic, raw, qos=1)
                info.wait_for_publish(timeout=5.0)
                if duplicate_first and not first_duplicate_done:
                    # Replay exact event_id cleanly to exercise server deduplication
                    first_duplicate_done = True
                    dup = cli.publish(topic, raw, qos=1)
                    dup.wait_for_publish(timeout=5.0)
                self.buffer.popleft()
                sent += 1
                self.published_ok += 1
        finally:
            time.sleep(0.1)
            cli.loop_stop()
            cli.disconnect()
        return sent


def build_default_fixture_stream(
    *,
    start_time: Optional[datetime] = None,
    include_quality_fault: bool = False,
) -> List[MqttReadingSpec]:
    """Generate deterministic 5-channel development readings (temp, vibration, pressure, current, rpm)."""
    t0 = (start_time or datetime.now(timezone.utc)).replace(microsecond=0)
    rows: List[MqttReadingSpec] = []
    channels = (
        ("rpm", 1748.0, "RPM"),
        ("temperature", 64.5, "°C"),
        ("vibration", 2.6, "m/s²"),
        ("pressure", 6.9, "bar"),
        ("current", 9.3, "A"),
    )
    seq = 1
    for step in range(3):
        ts = (t0 - timedelta(seconds=2 - step)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for ch, base_val, unit in channels:
            rows.append(
                MqttReadingSpec(
                    sequence_no=seq,
                    channel=ch,
                    value=round(base_val + step * 0.2, 2),
                    unit=unit,
                    observed_at=ts,
                    quality="valid",
                )
            )
            seq += 1
    if include_quality_fault:
        ts_fault = (t0 + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(
            MqttReadingSpec(
                sequence_no=seq,
                channel="pressure",
                value=None,
                unit="bar",
                observed_at=ts_fault,
                quality="sensor_fault",
            )
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproducible MQTT development telemetry publisher fixture")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--source-id", default="esp32-bench-01")
    parser.add_argument("--machine-id", default="machine-esp32-bench-01")
    parser.add_argument("--credential", default=os.environ.get("DIGITAL_TWIN_SOURCE_CREDENTIAL", "cred-esp32-bench-01"))
    parser.add_argument("--include-quality-fault", action="store_true")
    parser.add_argument("--duplicate-first", action="store_true")
    args = parser.parse_args()

    pub = DevelopmentMqttPublisher(
        broker_host=args.host,
        broker_port=args.port,
        source_id=args.source_id,
        machine_id=args.machine_id,
        credential=args.credential,
    )
    for spec in build_default_fixture_stream(include_quality_fault=args.include_quality_fault):
        pub.enqueue(spec)
    sent = pub.flush(duplicate_first=args.duplicate_first)
    print(f"[DEVELOPMENT MQTT FIXTURE] Published {sent} readings to {args.host}:{args.port} for {args.machine_id}")


if __name__ == "__main__":
    main()
