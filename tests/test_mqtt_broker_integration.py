"""Verification for pressure sensor support, quality flags, and real local Mosquitto MQTT ingestion."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.telemetry.mqtt_ingestor import MqttTelemetryBridge
from hardware.mqtt_publisher_fixture import DevelopmentMqttPublisher, build_default_fixture_stream


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestPressureQualityAndMqttBroker(unittest.TestCase):
    """Test pressure validation, non-valid quality audit, MQTT credential boundaries, and live Mosquitto."""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 14, 16, 15, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.now)
        self.http = DigitalTwinHttpApp(self.app)

        self.org_id = "org-mqtt-test"
        self.app.register_organization(self.org_id, "MQTT Test Plant")
        self.app.register_user("adm", "adm@mqtt.local", "Admin", credentials="pw")
        self.app.add_user_to_organization("adm", self.org_id, role="organization_admin")
        self.token = self.app.sign_in("adm", "pw").session_token

        self.machine_id = "machine-esp32-test-01"
        self.source_id = "esp32-test-01"
        self.cred = "esp32-secret-cred-do-not-expose"
        self.app.register_machine(self.machine_id, self.org_id, "ESP32 Bench Rig", session_token=self.token)
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="physical",
            permitted_channels=("temperature", "vibration", "pressure", "current", "rpm"),
            credential=self.cred,
            session_token=self.token,
        )

    def test_pressure_validation_and_quality_issue_audit_preserves_valid_twin(self) -> None:
        # Reject negative pressure or unsupported unit before persisting anything
        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id="p-neg",
                source_id=self.source_id,
                channel="pressure",
                value=-0.5,
                unit="bar",
                observed_at="2026-12-14T16:15:00Z",
                credential=self.cred,
            )
        with self.assertRaises(ValueError):
            self.app.ingest_reading(
                event_id="p-unit",
                source_id=self.source_id,
                channel="pressure",
                value=6.5,
                unit="volts",
                observed_at="2026-12-14T16:15:00Z",
                credential=self.cred,
            )

        # Ingest valid pressure frame cleanly
        obs = self.app.ingest_reading(
            event_id="p-ok-1",
            source_id=self.source_id,
            channel="pressure",
            value=7.2,
            unit="bar",
            observed_at="2026-12-14T16:15:00Z",
            credential=self.cred,
        )
        self.assertEqual(obs.channel, "pressure")
        self.assertEqual(obs.quality, "valid")

        # HTTP POST with clipped quality returns 422, records quality_issue, leaves twin=7.2 bar untouched
        r_clip = self.http.handle(
            "POST",
            "/v1/telemetry",
            headers={"Authorization": f"Bearer {self.cred}"},
            body=json.dumps(
                {
                    "event_id": "p-clip-2",
                    "source_id": self.source_id,
                    "machine_id": self.machine_id,
                    "channel": "pressure",
                    "value": 99.9,
                    "unit": "bar",
                    "observed_at": "2026-12-14T16:15:01Z",
                    "quality": "clipped",
                }
            ).encode("utf-8"),
        )
        self.assertEqual(r_clip.status_code, 422)
        self.assertEqual(r_clip.json()["quality_issue"]["quality"], "clipped")

        r_twin = self.http.handle(
            "GET",
            f"/v1/machines/{self.machine_id}/twin",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        self.assertEqual(r_twin.status_code, 200)
        twin_body = r_twin.json()
        self.assertEqual(twin_body["channels"]["pressure"]["value"], 7.2)
        self.assertEqual(len(twin_body["quality_issues"]), 1)
        self.assertEqual(twin_body["quality_issues"][0]["quality"], "clipped")

    def test_mqtt_bridge_auth_denial_and_secret_exclusion(self) -> None:
        bridge = MqttTelemetryBridge(self.app)
        bad_payload = json.dumps(
            {
                "schema_version": "1.0",
                "event_id": "bad-evt-1",
                "source_id": self.source_id,
                "machine_id": self.machine_id,
                "channel": "pressure",
                "value": 6.8,
                "unit": "bar",
                "observed_at": "2026-12-14T16:15:00Z",
                "credential": "wrong-secret-token-999",
            }
        ).encode("utf-8")
        out = bridge.process_message(f"digital-twin/v1/telemetry/{self.source_id}/pressure", bad_payload)
        self.assertEqual(out.status, "auth_denied")
        snap = bridge.snapshot()
        self.assertEqual(snap["auth_denied_count"], 1)
        self.assertNotIn("wrong-secret-token-999", json.dumps(snap))
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)

    def test_live_local_mosquitto_broker_five_channels_dedup_and_quality_fault(self) -> None:
        """Start real WSL Mosquitto on an isolated port, publish 5 channels + dup + fault, and verify twin."""
        port = _free_local_port()
        conf_cmd = (
            f"printf 'listener {port} 127.0.0.1\\nallow_anonymous true\\npersistence false\\n' "
            f"> /tmp/dt_mosq_{port}.conf && mosquitto -c /tmp/dt_mosq_{port}.conf"
        )
        broker_proc = subprocess.Popen(
            ["wsl", "-u", "root", "sh", "-c", conf_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        bridge = MqttTelemetryBridge(self.app, broker_host="127.0.0.1", broker_port=port)
        try:
            # Wait briefly until Mosquitto TCP port accepts connections
            deadline = time.monotonic() + 8.0
            ready = False
            while time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        ready = True
                        break
                except OSError:
                    time.sleep(0.1)
            self.assertTrue(ready, "Local WSL Mosquitto broker did not bind test port")
            self.assertTrue(bridge.start(connect_timeout=5.0))

            pub = DevelopmentMqttPublisher(
                broker_host="127.0.0.1",
                broker_port=port,
                source_id=self.source_id,
                machine_id=self.machine_id,
                credential=self.cred,
            )
            for spec in build_default_fixture_stream(start_time=self.now, include_quality_fault=True):
                pub.enqueue(spec)
            sent = pub.flush(duplicate_first=True)
            self.assertEqual(sent, 16)  # 3 steps * 5 channels + 1 sensor_fault

            wait_end = time.monotonic() + 5.0
            while time.monotonic() < wait_end:
                st = bridge.snapshot()
                if st["accepted_count"] == 15 and st["duplicate_count"] >= 1 and st["quality_rejected_count"] == 1:
                    break
                time.sleep(0.05)

            snap = bridge.snapshot()
            self.assertEqual(snap["accepted_count"], 15)
            self.assertGreaterEqual(snap["duplicate_count"], 1)
            self.assertEqual(snap["quality_rejected_count"], 1)

            twin = self.app.get_twin_state(self.machine_id, session_token=self.token)
            self.assertIsNotNone(twin)
            for ch in ("rpm", "temperature", "vibration", "pressure", "current"):
                self.assertIn(ch, twin.channels)
                self.assertEqual(twin.channels[ch].provenance, "physical")
                self.assertEqual(twin.channels[ch].freshness, "fresh")
            self.assertAlmostEqual(twin.channels["pressure"].value, 7.3, places=2)
            self.assertEqual(len(self.app.list_telemetry_quality_issues(self.machine_id, session_token=self.token)), 1)
        finally:
            bridge.stop()
            broker_proc.terminate()
            try:
                broker_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                broker_proc.kill()
            subprocess.run(["wsl", "-u", "root", "sh", "-c", f"rm -f /tmp/dt_mosq_{port}.conf"], check=False)


if __name__ == "__main__":
    unittest.main()
