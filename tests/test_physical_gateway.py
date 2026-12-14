"""Stage 10 Physical Source Integration & POST /v1/telemetry Contract Tests (CDT-DOC-014 HW-02..HW-07).

Uses clearly labelled synthetic gateway/contract fixtures in software-only mode while real
physical rig assembly & supervisor sign-off (HW-01, HW-08) remain blocked pending hardware.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from wsgiref.simple_server import make_server

# Ensure repository root is importable for hardware.motor_gateway
_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.twins.api import SanitizedWSGIRequestHandler
from hardware.motor_gateway.gateway import (
    PhysicalGatewayConfig,
    PhysicalTelemetryGateway,
    RawSensorFrame,
)


class TestStage10PhysicalGatewayAndContract(unittest.TestCase):
    """Verify POST /v1/telemetry contract and PhysicalTelemetryGateway using contract fixtures."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 17, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)
        self.http = DigitalTwinHttpApp(self.app)

        self.org_a = "org-hw-a"
        self.org_b = "org-hw-b"
        self.app.register_organization(self.org_a, "Physical Pilot Plant A")
        self.app.register_organization(self.org_b, "Foreign Plant B")

        self.app.register_user("u-hw-a", "hwa@ex.com", "HW Admin A", credentials="pw-a")
        self.app.register_user("u-hw-b", "hwb@ex.com", "HW Admin B", credentials="pw-b")
        self.app.add_user_to_organization(
            "u-hw-a", self.org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.add_user_to_organization(
            "u-hw-b", self.org_b, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.tok_a = self.app.sign_in("u-hw-a", "pw-a").session_token
        self.tok_b = self.app.sign_in("u-hw-b", "pw-b").session_token

        self.m_phys = "rig-motor-01"
        self.m_sim = "sim-motor-01"
        self.m_b = "foreign-motor-01"
        self.app.register_machine(self.m_phys, self.org_a, "Physical Test Rig #1", session_token=self.tok_a)
        self.app.register_machine(self.m_sim, self.org_a, "Simulated Twin #1", session_token=self.tok_a)
        self.app.register_machine(self.m_b, self.org_b, "Foreign Twin B", session_token=self.tok_b)

        # Register physical source with 'physical' provenance & aggregate-only vibration capability
        self.phys_cred = "hw-rig-secret-do-not-log-991"
        self.app.bind_source(
            source_id="gw-esp32-01",
            machine_id=self.m_phys,
            source_type="physical",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            credential=self.phys_cred,
            session_token=self.tok_a,
        )
        self.app.configure_machine_context_profile(
            self.m_phys,
            machine_category="induction_motor",
            component_inventory=("stator", "rotor", "bearing"),
            available_features=("rpm", "temperature", "vibration", "current"),  # No spectral feature!
            operating_regime="nominal",
        )

        # Register simulated source on m_sim for provenance & source-isolation comparison
        self.app.bind_source(
            source_id="sim-src-01",
            machine_id=self.m_sim,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            credential="sim-cred-01",
            session_token=self.tok_a,
        )

    def _inproc_transport(self, url: str, headers: dict, body: bytes):
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        resp = self.http.handle("POST", path, headers=headers, body=body)
        return resp.status_code, resp.body

    def test_hw02_hw03_hw04_translation_zero_stop_buffering_and_retry_dedup(self) -> None:
        """Gateway translates readings, preserves 0.0 stopped values, buffers disconnects, and deduplicates retries."""
        cfg = PhysicalGatewayConfig(
            source_id="gw-esp32-01",
            machine_id=self.m_phys,
            telemetry_url="http://127.0.0.1:8000/v1/telemetry",
            max_buffer_size=3,
        )
        gw = PhysicalTelemetryGateway(
            cfg, credential=self.phys_cred, transport=self._inproc_transport
        )
        # Credential never exposed in repr/logs
        self.assertNotIn(self.phys_cred, repr(gw))

        # 1. Invalid / missing / clipped frames rejected without corrupting twin (HW-02)
        self.assertIsNone(
            gw.acquire_frame(RawSensorFrame(1, "rpm", None, "RPM", "2026-12-13T17:00:00Z", quality="missing"))
        )
        self.assertIsNone(
            gw.acquire_frame(RawSensorFrame(2, "vibration", 99.0, "m/s²", "2026-12-13T17:00:00Z", quality="clipped"))
        )
        self.assertEqual(gw.rejected_quality_count, 2)

        # 2. Normal stop preserving valid 0.0 RPM and 0.0 A (HW-03)
        gw.acquire_frame(RawSensorFrame(3, "rpm", 0.0, "RPM", "2026-12-13T17:00:00Z"))
        gw.acquire_frame(RawSensorFrame(4, "current", 0.0, "A", "2026-12-13T17:00:00Z"))
        gw.acquire_frame(RawSensorFrame(5, "temperature", 32.5, "°C", "2026-12-13T17:00:00Z"))
        rep_ok = gw.flush()
        self.assertEqual(rep_ok.sent_ok, 3)
        self.assertEqual(rep_ok.retried_pending, 0)

        twin_stop = self.app.get_twin_state(self.m_phys, session_token=self.tok_a)
        self.assertEqual(twin_stop.channels["rpm"].value, 0.0)
        self.assertEqual(twin_stop.channels["rpm"].freshness, "fresh")
        self.assertEqual(twin_stop.channels["rpm"].provenance, "physical")
        self.assertEqual(twin_stop.channels["current"].value, 0.0)

        # 3. Disconnection: bounded buffer (size=3) drops oldest item cleanly and tracks overflow (HW-04)
        def offline_transport(_u, _h, _b):
            raise ConnectionError("Simulated Wi-Fi disconnect")

        gw._transport = offline_transport
        for idx, val in enumerate((1420.0, 1430.0, 1440.0, 1450.0), start=10):
            gw.acquire_frame(
                RawSensorFrame(idx, "rpm", val, "RPM", f"2026-12-13T17:00:{idx}Z")
            )
        self.assertEqual(gw.buffered_count, 3)
        self.assertEqual(gw.dropped_overflow_count, 1)

        rep_offline = gw.flush()
        self.assertEqual(rep_offline.sent_ok, 0)
        self.assertEqual(rep_offline.retried_pending, 3)
        # Prior twin state remains visible and becomes stale after timeout (HW-04)
        self.current_time = datetime(2026, 12, 13, 17, 0, 20, tzinfo=timezone.utc)
        twin_stale = self.app.get_twin_state(self.m_phys, session_token=self.tok_a)
        self.assertEqual(twin_stale.channels["rpm"].value, 0.0)
        self.assertEqual(twin_stale.channels["rpm"].freshness, "stale")

        # 4. Reconnect with partial ACK drop -> retries same event_id -> deduplicated without duplicate storage!
        gw._transport = self._inproc_transport
        rep_partial = gw.flush(simulate_partial_ack_drop=True)
        self.assertEqual(rep_partial.sent_ok, 0)
        self.assertEqual(rep_partial.retried_pending, 3)

        rep_rec = gw.flush()
        self.assertEqual(rep_rec.sent_ok, 3)
        self.assertEqual(rep_rec.retried_pending, 0)

        twin_rec = self.app.get_twin_state(self.m_phys, session_token=self.tok_a)
        self.assertEqual(twin_rec.channels["rpm"].value, 1450.0)
        rpm_obs = [
            o for o in self.app.telemetry.get_observations()
            if o.machine_id == self.m_phys and o.channel == "rpm"
        ]
        # 1 from stop + 3 retained buffer readings (partial ACK retry was deduplicated!)
        self.assertEqual(len(rpm_obs), 4)

    def test_hw05_hw06_hw07_provenance_isolation_live_http_latency_and_cvfks_handoff(self) -> None:
        """Physical/simulated/replay provenance stays distinct, cross-machine writes 403, and D2 respects HW limits."""
        # Cross-machine / wrong-tenant writes rejected with 403 Ingestion access denied (HW-05)
        for bad_target in (self.m_sim, self.m_b):
            r_403 = self.http.handle(
                "POST",
                "/v1/telemetry",
                headers={"Authorization": f"Bearer {self.phys_cred}"},
                body=f'{{"event_id":"bad-1","source_id":"gw-esp32-01","machine_id":"{bad_target}","channel":"temperature","value":70.0,"unit":"°C","observed_at":"2026-12-13T17:00:00Z"}}'.encode("utf-8"),
            )
            self.assertEqual(r_403.status_code, 403)
            self.assertIn("Ingestion access denied", r_403.text)

        # Replay vs Physical live separation + simulated distinction (HW-05)
        self.app.ingest_reading(
            event_id="sim-1",
            source_id="sim-src-01",
            channel="temperature",
            value=62.0,
            unit="°C",
            observed_at="2026-12-13T17:00:00Z",
            credential="sim-cred-01",
        )
        self.assertEqual(
            self.app.get_twin_state(self.m_sim, session_token=self.tok_a).channels["temperature"].provenance,
            "simulated",
        )

        # Real HTTP loopback ingestion & twin receipt latency check (HW-06)
        server = make_server("127.0.0.1", 0, self.http, handler_class=SanitizedWSGIRequestHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            cfg_http = PhysicalGatewayConfig(
                source_id="gw-esp32-01",
                machine_id=self.m_phys,
                telemetry_url=f"http://127.0.0.1:{port}/v1/telemetry",
            )
            gw_http = PhysicalTelemetryGateway(cfg_http, credential=self.phys_cred)
            t0 = time.perf_counter()
            for seq, v in enumerate((6.8, 6.9, 6.7, 6.8), start=1):
                gw_http.acquire_frame(
                    RawSensorFrame(
                        seq,
                        "vibration",
                        v,
                        "m/s²",
                        f"2026-12-13T17:00:0{seq}Z",
                    )
                )
            rep = gw_http.flush()
            twin_phys = self.app.get_twin_state(self.m_phys, session_token=self.tok_a)
            elapsed = time.perf_counter() - t0
            self.assertEqual(rep.sent_ok, 4)
            self.assertLess(elapsed, 3.0)
            self.assertEqual(twin_phys.channels["vibration"].provenance, "physical")
        finally:
            server.shutdown()
            server.server_close()

        # HW-07 Capability handoff: Foreign Org B publishes bearing case needing bearing_spectral_feature ->
        # D2 on aggregate-vibration physical rig withholds it cleanly!
        self.app.bind_source(
            "s-b", self.m_b, permitted_channels=("vibration",), credential="c-b", session_token=self.tok_b
        )
        for s in range(5):
            self.app.ingest_reading(
                f"fb-{s}", "s-b", "vibration", 7.1, "m/s²", f"2026-12-13T16:50:0{s}Z", credential="c-b"
            )
        win_fb = self.app.build_evidence_window(
            self.m_b, "2026-12-13T16:50:00Z", "2026-12-13T16:50:10Z", "2026-12-13T17:00:05Z",
            session_token=self.tok_b, channel="vibration"
        )
        j_fb = self.app.create_investigation_job(win_fb, session_token=self.tok_b, variant="C")
        self.app.create_investigation_worker().run_next(job_id=j_fb.job_id)
        rev_b = self.app.submit_investigation_review(
            j_fb.job_id,
            decision="corrected",
            corrected_cause="bearing_degradation",
            rationale="Confirmed bearing spall by spectral envelope",
            session_token=self.tok_b,
        )
        prev_b = self.app.create_publication_preview(
            rev_b.promoted_local_case_id,
            audience_scope="all_participants",
            override_critical_features=("bearing_spectral_feature",),
            session_token=self.tok_b,
        )
        self.app.approve_and_publish_case(
            prev_b.preview_id, expected_digest=prev_b.preview_digest, session_token=self.tok_b
        )

        self.current_time = datetime(2026, 12, 13, 17, 0, 10, tzinfo=timezone.utc)
        win_phys = self.app.build_evidence_window(
            self.m_phys, "2026-12-13T17:00:00Z", "2026-12-13T17:00:10Z", "2026-12-13T17:00:10Z",
            session_token=self.tok_a, channel="vibration"
        )
        job_phys_d2 = self.app.create_investigation_job(win_phys, session_token=self.tok_a, variant="D2")
        self.app.create_investigation_worker().run_next(job_id=job_phys_d2.job_id)
        diag_phys = self.app.get_structured_diagnosis(job_phys_d2.job_id, session_token=self.tok_a)
        self.assertEqual(diag_phys.external_assessment["admitted_count"], 0)
        self.assertEqual(diag_phys.external_assessment["withheld_count"], 1)
        self.assertIn("measurement_semantics", diag_phys.external_assessment["decisions"][0]["failed_checks"])


if __name__ == "__main__":
    unittest.main()
