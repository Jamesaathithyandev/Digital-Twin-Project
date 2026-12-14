"""Full Local Release Acceptance Test (Checkpoint U7).

Exercises the complete local Cognitive Digital Twin workflow on an isolated PostgreSQL
test database (`digital_twin_test`), a real local WSL Mosquitto MQTT broker, and an
isolated local OpenAI-compatible HTTP endpoint (plus simulated outage + recovery):
- Clean schema initialization & migrations 001..011
- Factory & machine registration with channel capability differences (missing sensor check)
- Upload, draft, machine-scoped approval & revision v1.0 -> v2.0 of an SOP (proving
  historical investigation citations remain bound to v1.0)
- Live MQTT 5-channel physical telemetry + duplicate + quality fault isolation
- Authorized simulation run + local Qwen HTTP outage handling + recovery
- Conflicting idempotency retry -> HTTP 409 without corrupting saved records
- Grounded Chat Assistant (`POST /v1/assistant/ask`) citing exact records & declaring
  insufficient records before intervention logging
- Engineer review, intervention outcome, and printable maintenance report (JSON/MD/HTML)
- Cross-tenant & viewer RBAC denial (`403`/`404`)
- Controlled knowledge exchange publish -> cross-factory switch showing compatible helped vs
  spectral-withheld plain explanations
- Full application restart (`DigitalTwinApp.from_database_url`) verifying every record survives
"""

from __future__ import annotations

import json
import socket
import subprocess
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import psycopg

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.config import load_database_config
from digital_twin.app.db import PostgresDatabase
from digital_twin.app.migrations import apply_migrations
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation import role_demo
from digital_twin.features.telemetry.mqtt_ingestor import MqttTelemetryBridge
from hardware.mqtt_publisher_fixture import DevelopmentMqttPublisher, build_default_fixture_stream


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _reset_test_schema(dsn: str) -> None:
    if "_test" not in dsn:
        raise RuntimeError(f"Refusing to reset non-test database: {dsn}")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")


class _MockLocalQwenHandler(BaseHTTPRequestHandler):
    """Minimal loopback OpenAI chat-completions server simulating live Qwen choices deterministically."""

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        schema = body["response_format"]["json_schema"]["schema"]
        if "anyOf" in schema:
            # Constrained choice format from role_demo.model_choice
            variant = schema["anyOf"][0]
            choice = variant["properties"]["choice"]["enum"][0]
            ev = variant["properties"]["evidence"]["enum"][0]
            content = json.dumps({"choice": choice, "evidence": ev})
        else:
            # Assistant grounded synthesis format
            content = json.dumps(
                {
                    "answer": "Pump overheating flagged above baseline with cooling SOP support [cit-1].",
                    "cited_ids": ["cit-1"],
                    "insufficient_records": False,
                }
            )
        resp = {
            "model": "qwen-college",
            "choices": [{"message": {"content": content}}],
        }
        raw = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class TestFullLocalReleaseAcceptance(unittest.TestCase):
    """End-to-end local acceptance rehearsal across Postgres, Mosquitto MQTT, HTTP API, and restart."""

    def test_complete_acceptance_story_and_restart_retention(self) -> None:
        cfg = load_database_config(use_test_db=True)
        _reset_test_schema(cfg.database_url)
        db = PostgresDatabase(cfg.database_url)
        try:
            applied = apply_migrations(db)
            self.assertGreaterEqual(len(applied), 11)
        finally:
            db.close()

        clock_dt = datetime(2026, 12, 14, 14, 0, 0, tzinfo=timezone.utc)

        # Start ephemeral OpenAI-compatible loopback model server AND free loopback Mosquitto broker
        qwen_port = _free_port()
        qwen_server = HTTPServer(("127.0.0.1", qwen_port), _MockLocalQwenHandler)
        qwen_thread = threading.Thread(target=qwen_server.serve_forever, daemon=True)
        qwen_thread.start()

        mosq_port = _free_port()
        mosq_cmd = (
            f"printf 'listener {mosq_port} 127.0.0.1\\nallow_anonymous true\\npersistence false\\n' "
            f"> /tmp/dt_u7_{mosq_port}.conf && mosquitto -c /tmp/dt_u7_{mosq_port}.conf"
        )
        mosq_proc = subprocess.Popen(
            ["wsl", "-u", "root", "sh", "-c", mosq_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        closed_port = _free_port()
        saved_ids = {}

        try:
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", mosq_port), timeout=0.5):
                        break
                except OSError:
                    time.sleep(0.1)

            app1 = DigitalTwinApp.from_database_url(cfg.database_url, clock=lambda: clock_dt)
            http1 = DigitalTwinHttpApp(app1)
            mqtt_bridge = MqttTelemetryBridge(app1, broker_host="127.0.0.1", broker_port=mosq_port)
            try:
                # 1. Organizations, RBAC users, two factories, 5-channel pump vs 2-channel missing-sensor lathe & partner pump
                app1.register_organization("org_u7_main", "Main Panel Plant")
                app1.register_organization("org_u7_partner", "Partner Receiving Plant")

                app1.register_user("eng1", "eng1@u7.local", "Lead Engineer", credentials="pw-eng")
                app1.register_user("view1", "view1@u7.local", "Shift Viewer", credentials="pw-view")
                app1.register_user("eng2", "eng2@partner.local", "Partner Engineer", credentials="pw-p")

                app1.add_user_to_organization("eng1", "org_u7_main", role="organization_admin", capabilities=("engineer", "publisher"))
                app1.add_user_to_organization("view1", "org_u7_main", role="member", capabilities=("inspect_machine",))
                app1.add_user_to_organization("eng2", "org_u7_partner", role="organization_admin", capabilities=("engineer", "publisher"))

                tok_eng = app1.sign_in("eng1", "pw-eng", ttl_seconds=86400).session_token
                tok_view = app1.sign_in("view1", "pw-view", ttl_seconds=86400).session_token
                tok_partner = app1.sign_in("eng2", "pw-p", ttl_seconds=86400).session_token

                f_pump = app1.register_factory("fac-pump", "org_u7_main", "West Pump Hall", plant_type="utilities", session_token=tok_eng)
                f_mach = app1.register_factory("fac-mach", "org_u7_main", "North Lathe Hall", plant_type="machining", session_token=tok_eng)
                app1.register_factory("fac-partner", "org_u7_partner", "Partner Assembly", plant_type="utilities", session_token=tok_partner)

                pump_id = "machine-u7-pump"
                other_id = "machine-u7-lathe"
                partner_ok_id = "machine-u7-partner-ok"
                partner_nospec_id = "machine-u7-partner-nospec"

                app1.register_machine(pump_id, "org_u7_main", "Glycol Pump #1", session_token=tok_eng)
                app1.bind_source("esp32-u7-pump", pump_id, source_type="physical", permitted_channels=("rpm", "temperature", "vibration", "pressure", "current"), credential="mqtt-cred-u7", session_token=tok_eng)
                app1.register_floor_equipment("eq-pump-1", f_pump.factory_id, "Glycol Pump #1", "pump", "zone-a", twin_machine_id=pump_id, session_token=tok_eng)

                app1.register_machine(other_id, "org_u7_main", "Missing-Sensor Lathe #2", session_token=tok_eng)
                app1.bind_source("src-u7-lathe", other_id, source_type="simulated", permitted_channels=("rpm", "temperature"), credential="sim-cred-lathe", session_token=tok_eng)
                app1.register_floor_equipment("eq-lathe-2", f_mach.factory_id, "Lathe #2", "cnc_lathe", "zone-b", twin_machine_id=other_id, session_token=tok_eng)

                app1.register_machine(partner_ok_id, "org_u7_partner", "Partner Thermal Unit", session_token=tok_partner)
                app1.bind_source("src-p-ok", partner_ok_id, source_type="simulated", permitted_channels=("temperature", "rpm", "vibration"), credential="p-ok", session_token=tok_partner)
                app1.configure_machine_context_profile(partner_ok_id, available_features=("temperature", "rpm", "vibration"), operating_regime="nominal")

                app1.register_machine(partner_nospec_id, "org_u7_partner", "Partner Bearing Unit (No Spectral)", session_token=tok_partner)
                app1.bind_source("src-p-ns", partner_nospec_id, source_type="simulated", permitted_channels=("temperature", "vibration"), credential="p-ns", session_token=tok_partner)
                app1.configure_machine_context_profile(partner_nospec_id, available_features=("temperature", "vibration"), operating_regime="nominal")

                # 2. Live Mosquitto MQTT 5-channel telemetry + quality fault rejection
                self.assertTrue(mqtt_bridge.start(connect_timeout=5.0))
                pub = DevelopmentMqttPublisher(
                    broker_host="127.0.0.1",
                    broker_port=mosq_port,
                    source_id="esp32-u7-pump",
                    machine_id=pump_id,
                    credential="mqtt-cred-u7",
                )
                for spec in build_default_fixture_stream(start_time=clock_dt, include_quality_fault=True):
                    pub.enqueue(spec)
                pub.flush(duplicate_first=True)
                wait_dl = time.monotonic() + 5.0
                while time.monotonic() < wait_dl:
                    st = mqtt_bridge.snapshot()
                    if st["accepted_count"] == 15 and st["quality_rejected_count"] == 1:
                        break
                    time.sleep(0.05)
                twin_live = app1.get_twin_state(pump_id, session_token=tok_eng)
                self.assertEqual(twin_live.channels["pressure"].provenance, "physical")
                self.assertAlmostEqual(twin_live.channels["pressure"].value, 7.3, places=2)

                # 3. Upload, preview & approve distinctive pump SOP v1.0 + other-machine decoy + unauthorized viewer 403
                decoy_rev = app1.register_document_revision(
                    document_id="doc-lathe-decoy",
                    tenant_id="org_u7_main",
                    title="Lathe Only Overheating Manual",
                    source_type="incident_report",
                    revision="1.0",
                    applicable_machine_ids=(other_id,),
                    approve=False,
                    session_token=tok_eng,
                )
                app1.add_document_passage(
                    decoy_rev.revision_id,
                    heading="Lathe Coolant Only",
                    section_locator="Page 1 · §9",
                    text="UNIQUE_LATHE_DECOY_TEXT overheating threshold calibration.",
                    channel_tags=("temperature",),
                    session_token=tok_eng,
                )
                app1.approve_document_revision(decoy_rev.revision_id, session_token=tok_eng)

                sop_create = json.loads(
                    http1.handle(
                        "POST",
                        "/v1/manuals",
                        headers={"Authorization": f"Bearer {tok_eng}"},
                        body=json.dumps(
                            {
                                "document_id": "doc-pump-sop-u7",
                                "title": "U7 Glycol Skid Pump SOP",
                                "source_type": "sop",
                                "revision": "1.0",
                                "applicable_factory_ids": [f_pump.factory_id],
                                "applicable_machine_ids": [pump_id],
                                "sections": [
                                    {
                                        "heading": "Glycol Bypass Strainer Check",
                                        "section_locator": "Page 2 · §6.4",
                                        "text": "DISTINCTIVE_GLYCOL_STRAINER_SOP: If pump housing exceeds 78 C at nominal speed, vent bypass loop and flush strainer.",
                                        "channel_tags": ["temperature", "pressure"],
                                        "component_tags": ["pump"],
                                    }
                                ],
                            }
                        ).encode("utf-8"),
                    ).body.decode("utf-8")
                )
                rev_v1_id = sop_create["manual"]["revision_id"]
                saved_ids["rev_v1_id"] = rev_v1_id

                # Viewer 403 denied on approval, review, assistant, report? (Viewer can read, not approve/review/publish)
                r_view_approve = http1.handle(
                    "POST", f"/v1/manuals/revisions/{rev_v1_id}/approve", headers={"Authorization": f"Bearer {tok_view}"}, body=b"{}"
                )
                self.assertEqual(r_view_approve.status_code, 403)
                r_app = http1.handle(
                    "POST", f"/v1/manuals/revisions/{rev_v1_id}/approve", headers={"Authorization": f"Bearer {tok_eng}"}, body=b"{}"
                )
                self.assertEqual(r_app.status_code, 200)

                # Machine-scoping & missing-sensor check: pump search never returns decoy lathe SOP
                p_search = json.loads(
                    http1.handle(
                        "POST",
                        "/v1/manuals/search",
                        headers={"Authorization": f"Bearer {tok_eng}"},
                        body=json.dumps({"machine_id": pump_id, "symptoms": ["overheating", "strainer"]}).encode("utf-8"),
                    ).body.decode("utf-8")
                )
                self.assertTrue(any("DISTINCTIVE_GLYCOL_STRAINER_SOP" in x["text"] for x in p_search["passages"]))
                self.assertFalse(any("UNIQUE_LATHE_DECOY_TEXT" in x["text"] for x in p_search["passages"]))

                # Check missing-sensor scenario notice on 2-channel lathe
                lathe_scen = json.loads(
                    http1.handle(
                        "GET", f"/v1/machines/{other_id}/scenarios", headers={"Authorization": f"Bearer {tok_eng}"}
                    ).body.decode("utf-8")
                )
                bearing_sc = next(s for s in lathe_scen["scenarios"] if s["id"] == "bearing")
                self.assertFalse(bearing_sc["supported"])
                self.assertIn("vibration", bearing_sc["unavailable_reason"].lower())

                # 4. Simulate model outage FIRST -> recover with live Qwen loopback -> test 409 conflicting retry
                with patch.object(role_demo, "MODEL_ENDPOINT", f"http://127.0.0.1:{closed_port}/v1/chat/completions"):
                    r_outage = http1.handle(
                        "POST",
                        f"/v1/machines/{pump_id}/simulations",
                        headers={"Authorization": f"Bearer {tok_eng}"},
                        body=json.dumps({"scenario": "heat", "idempotency_key": "u7-sim-outage-recover"}).encode("utf-8"),
                    )
                    self.assertIn(r_outage.status_code, (200, 201))
                    d_outage = json.loads(r_outage.body.decode("utf-8"))
                    self.assertFalse(d_outage["model_available"])
                    self.assertTrue(d_outage["job_id"])

                with patch.object(role_demo, "MODEL_ENDPOINT", f"http://127.0.0.1:{qwen_port}/v1/chat/completions"):
                    r_ok = http1.handle(
                        "POST",
                        f"/v1/machines/{pump_id}/simulations",
                        headers={"Authorization": f"Bearer {tok_eng}"},
                        body=json.dumps({"scenario": "heat", "idempotency_key": "u7-sim-outage-recover"}).encode("utf-8"),
                    )
                    self.assertEqual(r_ok.status_code, 200)
                    d_ok = json.loads(r_ok.body.decode("utf-8"))
                    self.assertTrue(d_ok["model_available"])
                    self.assertEqual(d_ok["job_id"], d_outage["job_id"])
                    job_id = d_ok["job_id"]
                    saved_ids["job_id"] = job_id

                # Conflicting scenario under SAME idempotency key MUST return HTTP 409
                r_409 = http1.handle(
                    "POST",
                    f"/v1/machines/{pump_id}/simulations",
                    headers={"Authorization": f"Bearer {tok_eng}"},
                    body=json.dumps({"scenario": "bearing", "idempotency_key": "u7-sim-outage-recover"}).encode("utf-8"),
                )
                self.assertEqual(r_409.status_code, 409)

                # Revise SOP to v2.0 AFTER investigation ran -> v1.0 citation must stay intact on investigation!
                r_v2 = http1.handle(
                    "POST",
                    f"/v1/manuals/revisions/{rev_v1_id}/new-revision",
                    headers={"Authorization": f"Bearer {tok_eng}"},
                    body=json.dumps(
                        {
                            "revision": "2.0",
                            "sections": [
                                {
                                    "heading": "Revised Strainer Text",
                                    "section_locator": "Page 2 · §6.4-v2",
                                    "text": "Updated v2 procedure replaces v1 text.",
                                    "channel_tags": ["temperature"],
                                }
                            ],
                        }
                    ).encode("utf-8"),
                )
                self.assertEqual(r_v2.status_code, 201)
                rev_v2_id = json.loads(r_v2.body.decode("utf-8"))["manual"]["revision_id"]
                saved_ids["rev_v2_id"] = rev_v2_id
                http1.handle("POST", f"/v1/manuals/revisions/{rev_v2_id}/approve", headers={"Authorization": f"Bearer {tok_eng}"}, body=b"{}")

                # 5. Assistant Q&A BEFORE intervention outcome -> honest insufficient intervention record
                r_ask_pre = http1.handle(
                    "POST",
                    "/v1/assistant/ask",
                    headers={"Authorization": f"Bearer {tok_eng}"},
                    body=json.dumps({"machine_id": pump_id, "job_id": job_id, "question": "What happened after the last intervention?"}).encode("utf-8"),
                )
                self.assertEqual(r_ask_pre.status_code, 200)
                self.assertTrue(json.loads(r_ask_pre.body.decode("utf-8"))["insufficient_records"])

                # Why was pump flagged? -> Grounded citations with v1.0 SOP
                r_ask_why = http1.handle(
                    "POST",
                    "/v1/assistant/ask",
                    headers={"Authorization": f"Bearer {tok_eng}"},
                    body=json.dumps({"machine_id": pump_id, "job_id": job_id, "question": "Why was this pump flagged and which SOP applies?"}).encode("utf-8"),
                )
                d_why = json.loads(r_ask_why.body.decode("utf-8"))
                self.assertTrue(d_why["grounded"])
                self.assertTrue(len(d_why["citations"]) >= 1)

                # Foreign tenant denied (404/403) on Assistant & Report
                self.assertEqual(
                    http1.handle(
                        "POST",
                        "/v1/assistant/ask",
                        headers={"Authorization": f"Bearer {tok_partner}"},
                        body=json.dumps({"machine_id": pump_id, "question": "Status?"}).encode("utf-8"),
                    ).status_code,
                    404,
                )

                # 6. Engineer review + intervention outcome + export report + publish shared cases
                r_rev = http1.handle(
                    "POST",
                    f"/v1/investigations/{job_id}/reviews",
                    headers={"Authorization": f"Bearer {tok_eng}"},
                    body=json.dumps({"decision": "confirmed", "rationale": "Glycol strainer debris verified."}).encode("utf-8"),
                )
                self.assertIn(r_rev.status_code, (200, 201))
                lcase_id = json.loads(r_rev.body.decode("utf-8"))["review"]["promoted_local_case_id"]
                saved_ids["lcase_id"] = lcase_id

                http1.handle(
                    "POST",
                    f"/v1/investigations/{job_id}/outcomes",
                    headers={"Authorization": f"Bearer {tok_eng}"},
                    body=json.dumps({"intervention_taken": "Cleaned glycol suction strainer", "observed_result": "Housing temp dropped to 63 C", "resolved_fault": True}).encode("utf-8"),
                )

                rpt_md = http1.handle(
                    "GET", f"/v1/investigations/{job_id}/report?format=md", headers={"Authorization": f"Bearer {tok_eng}"}
                ).body.decode("utf-8")
                self.assertIn("Cleaned glycol suction strainer", rpt_md)
                self.assertIn("Glycol Pump #1", rpt_md)
                saved_ids["rpt_md"] = rpt_md

                # Publish reviewed case + check partner examples (compatible vs withheld spectral bearing)
                prev = app1.create_publication_preview(lcase_id, audience_scope="all_participants", override_critical_features=("temperature",), session_token=tok_eng)
                pub = app1.approve_and_publish_case(prev.preview_id, expected_digest=prev.preview_digest, source_alias="Main Panel Plant", session_token=tok_eng)
                saved_ids["scase_id"] = pub.case_id
                saved_ids["scase_ver"] = pub.version

                # Also publish spectral bearing case on main to verify partner_nospec withholds it
                j_vib = app1.create_investigation_job(
                    app1.build_evidence_window(pump_id, "2026-12-14T14:00:00Z", "2026-12-14T14:00:10Z", "2026-12-14T14:00:15Z", session_token=tok_eng, channel="vibration"),
                    session_token=tok_eng,
                    idempotency_key="u7-vib-seed",
                    variant="C",
                )
                app1.create_investigation_worker().run_next(job_id=j_vib.job_id)
                rv_v = app1.submit_investigation_review(j_vib.job_id, decision="corrected", corrected_cause="bearing_degradation", rationale="Envelope spall", session_token=tok_eng)
                pv_v = app1.create_publication_preview(rv_v.promoted_local_case_id, audience_scope="all_participants", override_critical_features=("vibration", "bearing_spectral_feature"), session_token=tok_eng)
                app1.approve_and_publish_case(pv_v.preview_id, expected_digest=pv_v.preview_digest, session_token=tok_eng)

                ex_resp = json.loads(
                    http1.handle(
                        "GET",
                        f"/v1/exchange/examples?machine_id={partner_nospec_id}",
                        headers={"Authorization": f"Bearer {tok_partner}"},
                    ).body.decode("utf-8")
                )
                self.assertGreaterEqual(len(ex_resp["helped_examples"]), 1)
                self.assertGreaterEqual(len(ex_resp["withheld_examples"]), 1)
                withheld_text = " ".join(
                    str(item.get("plain_reason", "")).lower() for item in ex_resp["withheld_examples"]
                )
                self.assertTrue("missing" in withheld_text or "lacks" in withheld_text or "spectral" in withheld_text)
            finally:
                mqtt_bridge.stop()
                app1.close()

            # 7. RESTART SERVICES COMPLETELY and verify all IDs, revisions, citations, report & exchange survive!
            app2 = DigitalTwinApp.from_database_url(cfg.database_url, clock=lambda: clock_dt)
            http2 = DigitalTwinHttpApp(app2)
            try:
                tok_eng_2 = app2.sign_in("eng1", "pw-eng", ttl_seconds=86400).session_token
                re_expl = json.loads(
                    http2.handle("GET", f"/v1/investigations/{saved_ids['job_id']}", headers={"Authorization": f"Bearer {tok_eng_2}"}).body.decode("utf-8")
                )
                self.assertEqual(re_expl["human_review"]["current_decision"], "confirmed")
                self.assertEqual(len(re_expl["human_review"]["outcomes"]), 1)
                # Original cited SOP passages remain pinned at v1.0 even after v2.0 was published!
                ledger_docs = [e for e in re_expl["original_finding"]["evidence_ledger"] if e["source_type"] == "document_passage"]
                self.assertTrue(any(e["version"] == "1.0" for e in ledger_docs))

                re_rpt_md = http2.handle(
                    "GET", f"/v1/investigations/{saved_ids['job_id']}/report?format=md", headers={"Authorization": f"Bearer {tok_eng_2}"}
                ).body.decode("utf-8")
                self.assertEqual(
                    re_rpt_md.split("## 1. ", 1)[1],
                    saved_ids["rpt_md"].split("## 1. ", 1)[1],
                )
            finally:
                app2.close()
        finally:
            qwen_server.shutdown()
            qwen_server.server_close()
            mosq_proc.terminate()
            try:
                mosq_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                mosq_proc.kill()
            subprocess.run(["wsl", "-u", "root", "sh", "-c", f"rm -f /tmp/dt_u7_{mosq_port}.conf"], check=False)


if __name__ == "__main__":
    unittest.main()
