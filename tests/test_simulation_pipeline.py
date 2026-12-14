"""Tests for machine-connected simulation, 5 inspectable roles, Qwen isolation, and durable investigations."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.assets.service import FactoryZone


class TestConnectedSimulationPipeline(unittest.TestCase):
    """Verify simulation uses authorized machine context, scoped SOPs, separate Qwen calls, and durable jobs."""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.now)
        self.http = DigitalTwinHttpApp(self.app)

        self.org_a = "org_motor"
        self.org_b = "org_other"
        self.app.register_organization(self.org_a, "Motor Corp")
        self.app.register_organization(self.org_b, "Other Corp")

        self.app.register_user("adm-a", "adm@motor.com", "Admin Motor", credentials="pw-adm")
        self.app.add_user_to_organization(
            "adm-a", self.org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.register_user("view-a", "view@motor.com", "Viewer Motor", credentials="pw-view")
        self.app.add_user_to_organization(
            "view-a", self.org_a, role="member", capabilities=("inspect_machine",)
        )
        self.app.register_user("adm-b", "adm@other.com", "Admin Other", credentials="pw-oth")
        self.app.add_user_to_organization(
            "adm-b", self.org_b, role="organization_admin", capabilities=("engineer", "publisher")
        )

        self.tok_admin = self.app.sign_in("adm-a", "pw-adm").session_token
        self.tok_viewer = self.app.sign_in("view-a", "pw-view").session_token
        self.tok_foreign = self.app.sign_in("adm-b", "pw-oth").session_token

        # Lathe supports all 4 channels + baseline
        self.app.register_machine("machine-lathe-01", self.org_a, "CNC Lathe #1", session_token=self.tok_admin)
        self.app.bind_source(
            "sensor-lathe-01",
            "machine-lathe-01",
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.tok_admin,
            credential="cred-lathe",
        )
        self.app.ingest_reading(
            event_id="evt-live-temp",
            source_id="sensor-lathe-01",
            channel="temperature",
            value=64.2,
            unit="°C",
            observed_at="2026-12-14T09:59:58Z",
            credential="cred-lathe",
        )

        base_wins = [
            CandidateWindowRecord(
                window_id=f"bw-{i}",
                episode_id=f"be-{i}",
                machine_id="machine-lathe-01",
                operating_regime="nominal",
                channel="temperature",
                profile_version="1.0.0",
                health_status="healthy",
                review_status="reviewed",
                summary=TemperatureWindowSummary(
                    status="sufficient",
                    machine_id="machine-lathe-01",
                    run_scope=f"fit-{i}",
                    channel="temperature",
                    window_bounds=(f"2026-12-01T10:0{i}:00Z", f"2026-12-01T10:0{i}:10Z"),
                    expected_slot_count=10,
                    valid_slot_count=10,
                    coverage=1.0,
                    median_celsius=62.5 + i * 0.3,
                    selected_readings_count=10,
                ),
            )
            for i in range(1, 4)
        ]
        self.app.fit_temperature_baseline_candidate(
            windows=base_wins,
            machine_id="machine-lathe-01",
            operating_regime="nominal",
            baseline_id="BASE-LATHE",
            version="1.0.0",
            session_token=self.tok_admin,
            save=True,
        )
        self.app.review_baseline_candidate(
            "BASE-LATHE", "1.0.0", decision="approved", rationale="OK", session_token=self.tok_admin
        )
        self.app.activate_baseline("BASE-LATHE", "1.0.0", session_token=self.tok_admin)

        # Pump has ONLY rpm, temperature, vibration (NO current, NO temperature baseline yet)
        self.app.register_machine(
            "machine-pump-drive-01", self.org_a, "Coolant Pump Drive #1", session_token=self.tok_admin
        )
        self.app.bind_source(
            "sensor-pump-01",
            "machine-pump-drive-01",
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration"),
            session_token=self.tok_admin,
            credential="cred-pump",
        )
        self.app.ingest_reading(
            event_id="evt-live-pump-temp",
            source_id="sensor-pump-01",
            channel="temperature",
            value=66.0,
            unit="°C",
            observed_at="2026-12-14T09:59:58Z",
            credential="cred-pump",
        )

        self.app.register_factory(
            "fac-north",
            self.org_a,
            "North Machining",
            zones=(FactoryZone("z-a", "Bay A", "machining", 1, 1, 4, 3),),
            session_token=self.tok_admin,
        )
        self.app.register_factory(
            "fac-west",
            self.org_a,
            "West Utilities",
            zones=(FactoryZone("z-b", "Skid B", "hydraulics", 1, 1, 4, 3),),
            session_token=self.tok_admin,
        )
        self.app.register_floor_equipment(
            "eq-lathe", "fac-north", "CNC Lathe #1", "cnc_lathe", "z-a", twin_machine_id="machine-lathe-01", session_token=self.tok_admin
        )
        self.app.register_floor_equipment(
            "eq-pump", "fac-west", "Coolant Pump #1", "pump", "z-b", twin_machine_id="machine-pump-drive-01", session_token=self.tok_admin
        )

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def test_pump_scenario_compatibility_permissions_and_live_twin_isolation(self) -> None:
        # Scenario catalog for pump shows load & stall unavailable due to missing current sensor
        cat_resp = self.http.handle(
            "GET",
            "/v1/machines/machine-pump-drive-01/scenarios",
            headers=self._headers(self.tok_viewer),
        )
        self.assertEqual(cat_resp.status_code, 200)
        cat = {s["id"]: s for s in json.loads(cat_resp.body.decode("utf-8"))["scenarios"]}
        self.assertTrue(cat["heat"]["supported"])
        self.assertTrue(cat["bearing"]["supported"])
        self.assertFalse(cat["load"]["supported"])
        self.assertFalse(cat["stall"]["supported"])
        self.assertIn("current", cat["load"]["unavailable_reason"].lower())

        # Running unsupported scenario is rejected cleanly
        bad_run = self.http.handle(
            "POST",
            "/v1/machines/machine-pump-drive-01/simulations",
            headers=self._headers(self.tok_admin),
            body=json.dumps({"scenario": "load"}).encode("utf-8"),
        )
        self.assertEqual(bad_run.status_code, 400)

        # Viewer lacks engineer permissions -> 403
        deny_view = self.http.handle(
            "POST",
            "/v1/machines/machine-pump-drive-01/simulations",
            headers=self._headers(self.tok_viewer),
            body=json.dumps({"scenario": "heat"}).encode("utf-8"),
        )
        self.assertEqual(deny_view.status_code, 403)

        # Foreign tenant -> masked 404
        deny_foreign = self.http.handle(
            "POST",
            "/v1/machines/machine-pump-drive-01/simulations",
            headers=self._headers(self.tok_foreign),
            body=json.dumps({"scenario": "heat"}).encode("utf-8"),
        )
        self.assertEqual(deny_foreign.status_code, 404)

    def test_newly_uploaded_sop_two_qwen_calls_idempotency_and_full_investigation_lifecycle(self) -> None:
        # Upload and approve a Pump-exclusive SOP + Lathe-exclusive manual
        lathe_rev = self.app.register_document_revision(
            document_id="doc-lathe",
            tenant_id=self.org_a,
            title="Lathe Spindle Shroud Manual",
            revision="1.0",
            applicable_machine_ids=("machine-lathe-01",),
            approve=False,
            session_token=self.tok_admin,
        )
        self.app.add_document_passage(
            revision_id=lathe_rev.revision_id,
            heading="Spindle Louvers",
            section_locator="§4.2",
            text="Overheating lathe spindle shroud check (lathe-only fixture text).",
            channel_tags=("temperature",),
            session_token=self.tok_admin,
        )
        self.app.approve_document_revision(lathe_rev.revision_id, session_token=self.tok_admin)

        pump_rev = self.app.register_document_revision(
            document_id="doc-pump-sop",
            tenant_id=self.org_a,
            title="Glycol Skid Cooling SOP",
            revision="1.0",
            applicable_factory_ids=("fac-west",),
            applicable_machine_ids=("machine-pump-drive-01",),
            approve=False,
            session_token=self.tok_admin,
        )
        pump_pas = self.app.add_document_passage(
            revision_id=pump_rev.revision_id,
            heading="Plate Exchanger Cooling Check",
            section_locator="Page 1 · §3.4",
            text=(
                "Sustained coolant pump motor overheating above 75 C indicates plate exchanger fouling "
                "or bypass valve thermal restriction."
            ),
            channel_tags=("temperature",),
            session_token=self.tok_admin,
        )
        self.app.approve_document_revision(pump_rev.revision_id, session_token=self.tok_admin)

        recorded_calls = []

        def fake_qwen(task, evidence, options, references):
            recorded_calls.append({"task": task, "evidence": dict(evidence), "options": list(options)})
            # Verify scenario identifier or ground-truth label never leaks into inputs!
            serialized = json.dumps({"task": task, "evidence": evidence, "options": options}).lower()
            self.assertNotIn("flt-001", serialized)
            self.assertNotIn("lathe-only fixture text", serialized)
            if "hypothesis" not in evidence:
                choice = "Possible overheating" if "Possible overheating" in options else options[0]
            else:
                choice = (
                    "Review cooling and load records"
                    if "Review cooling and load records" in options
                    else options[0]
                )
            refs = [k for k in references[choice] if k in evidence]
            # Prefer manual_1 when attached to this choice
            pref = "manual_1" if "manual_1" in refs else refs[0]
            return {"choice": choice, "evidence": pref}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=fake_qwen):
            sim_resp = self.http.handle(
                "POST",
                "/v1/machines/machine-pump-drive-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps(
                    {
                        "scenario": "heat",
                        "run_id": "run-pump-heat-01",
                        "idempotency_key": "idem-pump-heat-01",
                    }
                ).encode("utf-8"),
            )

        self.assertEqual(sim_resp.status_code, 201)
        data = json.loads(sim_resp.body.decode("utf-8"))
        self.assertEqual(data["run_id"], "run-pump-heat-01")
        self.assertEqual(data["run_scope"], "sim-run-pump-heat-01")
        self.assertFalse(data["model_is_substitute"])
        self.assertTrue(data["model_available"])
        self.assertEqual(len(recorded_calls), 2)
        self.assertNotIn("hypothesis", recorded_calls[0]["evidence"])
        self.assertEqual(recorded_calls[1]["evidence"]["hypothesis"], data["diagnosis"]["choice"])

        # Live twin snapshot must stay completely unaffected by simulated overheating!
        live_twin = self.app.get_twin_state("machine-pump-drive-01", session_token=self.tok_admin, run_scope="live")
        self.assertEqual(live_twin.channels["temperature"].value, 66.0)

        # Role 3 Retrieval found ONLY the pump-scoped SOP (not lathe manual)
        passages = data["roles"]["retrieval"]["passages"]
        self.assertEqual(len(passages), 1)
        self.assertIn("plate exchanger fouling", passages[0]["text"])
        self.assertEqual(passages[0]["document_revision"], "1.0")
        ev_id = passages[0]["evidence_id"]
        self.assertEqual(ev_id, f"doc:{pump_rev.revision_id}:{pump_pas.passage_id}")

        # Open citation endpoint -> returns exact full text and revision
        cit_resp = self.http.handle(
            "GET", f"/v1/evidence/{ev_id}", headers=self._headers(self.tok_viewer)
        )
        self.assertEqual(cit_resp.status_code, 200)
        cit_body = json.loads(cit_resp.body.decode("utf-8"))
        self.assertEqual(cit_body["version"], "1.0")
        self.assertIn("plate exchanger fouling", cit_body["content"])

        # Role 4 & 5 link cleanly to persisted InvestigationJob
        job_id = data["job_id"]
        inv_resp = self.http.handle(
            "GET", f"/v1/investigations/{job_id}", headers=self._headers(self.tok_admin)
        )
        self.assertEqual(inv_resp.status_code, 200)
        inv = json.loads(inv_resp.body.decode("utf-8"))
        self.assertEqual(inv["job_id"], job_id)
        self.assertEqual(inv["original_finding"]["model_version"], data["model"])
        self.assertFalse(inv["original_finding"]["model_is_substitute"])

        # Idempotent retry returns SAME job_id & run_id without invoking Qwen again or duplicating data
        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=AssertionError("should not rerun")):
            retry_resp = self.http.handle(
                "POST",
                "/v1/machines/machine-pump-drive-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps(
                    {
                        "scenario": "heat",
                        "run_id": "run-pump-heat-01",
                        "idempotency_key": "idem-pump-heat-01",
                    }
                ).encode("utf-8"),
            )
        self.assertEqual(retry_resp.status_code, 200)
        retry_body = json.loads(retry_resp.body.decode("utf-8"))
        self.assertTrue(retry_body["idempotent_replay"])
        self.assertEqual(retry_body["job_id"], job_id)

        # Engineer confirms review -> records outcome -> previews -> publishes -> withdraws
        rev_resp = self.http.handle(
            "POST",
            f"/v1/investigations/{job_id}/reviews",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {"decision": "confirmed", "rationale": "Confirmed plate exchanger fouling on skid"}
            ).encode("utf-8"),
        )
        self.assertEqual(rev_resp.status_code, 201)

        out_resp = self.http.handle(
            "POST",
            f"/v1/investigations/{job_id}/outcomes",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {
                    "intervention_taken": "Flushed plate heat exchanger",
                    "observed_result": "Housing returned to 66 C",
                    "resolved_fault": True,
                }
            ).encode("utf-8"),
        )
        self.assertEqual(out_resp.status_code, 201)

        lcases = json.loads(
            self.http.handle("GET", "/v1/local-cases", headers=self._headers(self.tok_admin)).body.decode("utf-8")
        )["local_cases"]
        self.assertGreaterEqual(len(lcases), 1)
        latest_lc = max(lcases, key=lambda c: c["version"])
        cid = latest_lc["case_id"]
        cver = latest_lc["version"]

        prev_resp = self.http.handle(
            "POST",
            f"/v1/cases/{cid}/publication-previews",
            headers=self._headers(self.tok_admin),
            body=json.dumps({"version": cver, "audience_scope": "all_participants"}).encode("utf-8"),
        )
        self.assertEqual(prev_resp.status_code, 201)
        preview = json.loads(prev_resp.body.decode("utf-8"))["preview"]

        pub_resp = self.http.handle(
            "POST",
            f"/v1/cases/{cid}/publications",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {
                    "preview_id": preview["preview_id"],
                    "preview_digest": preview["preview_digest"],
                    "source_alias": "Plant A",
                }
            ).encode("utf-8"),
        )
        self.assertEqual(pub_resp.status_code, 201)
        pub = json.loads(pub_resp.body.decode("utf-8"))["publication"]

        wd_resp = self.http.handle(
            "POST",
            f"/v1/publications/{pub['case_id']}/withdrawals",
            headers=self._headers(self.tok_admin),
            body=json.dumps({"version": pub["version"], "reason": "Verified cycle"}).encode("utf-8"),
        )
        self.assertEqual(wd_resp.status_code, 200)

    def test_ambiguous_vibration_and_unavailable_model_retry(self) -> None:
        # 1. Ambiguous vibration fault on pump exposes missing spectral feature and plausible alternatives
        def vib_qwen(task, evidence, options, references):
            choice = (
                "Elevated vibration; cause unresolved"
                if "Elevated vibration; cause unresolved" in options
                else options[0]
            )
            refs = [k for k in references[choice] if k in evidence]
            return {"choice": choice, "evidence": refs[0]}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=vib_qwen):
            vib_resp = self.http.handle(
                "POST",
                "/v1/machines/machine-pump-drive-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps({"scenario": "bearing", "run_id": "run-vib-01"}).encode("utf-8"),
            )
        self.assertEqual(vib_resp.status_code, 201)
        vib_body = json.loads(vib_resp.body.decode("utf-8"))
        self.assertEqual(vib_body["roles"]["diagnosis"]["uncertainty"], "high")
        hyps = vib_body["roles"]["diagnosis"]["hypotheses"]
        self.assertEqual(len(hyps), 2)
        self.assertIn("bearing_spectral_feature", hyps[0]["missing_measurements"])

        # 2. Unavailable model still completes Roles 1-3, records failed attempt on job_id, and succeeds on retry
        with patch(
            "digital_twin.features.simulation.role_demo.model_choice",
            side_effect=OSError("Connection refused"),
        ):
            off_resp = self.http.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps(
                    {
                        "scenario": "heat",
                        "run_id": "run-offline-01",
                        "idempotency_key": "idem-offline-01",
                    }
                ).encode("utf-8"),
            )
        self.assertEqual(off_resp.status_code, 201)
        off_body = json.loads(off_resp.body.decode("utf-8"))
        self.assertFalse(off_body["model_available"])
        self.assertIn(off_body["job_status"], ("queued", "failed"))
        self.assertEqual(off_body["roles"]["monitoring"]["status"], "completed")
        self.assertEqual(off_body["roles"]["anomaly_detection"]["status"], "completed")
        self.assertEqual(off_body["roles"]["diagnosis"]["status"], "unavailable")
        self.assertIsNone(off_body["diagnosis"])
        self.assertTrue(off_body["error"])
        failed_job_id = off_body["job_id"]

        # Retry the same idempotency_key with Qwen restored -> SAME job_id completes!
        def online_qwen(task, evidence, options, references):
            choice = "Possible overheating" if "Possible overheating" in options else options[0]
            refs = [k for k in references[choice] if k in evidence]
            return {"choice": choice, "evidence": refs[0]}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=online_qwen):
            resumed_resp = self.http.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps(
                    {
                        "scenario": "heat",
                        "run_id": "run-offline-01",
                        "idempotency_key": "idem-offline-01",
                        "retry_failed": True,
                    }
                ).encode("utf-8"),
            )
        self.assertEqual(resumed_resp.status_code, 200)
        resumed = json.loads(resumed_resp.body.decode("utf-8"))
        self.assertEqual(resumed["job_id"], failed_job_id)
        self.assertTrue(resumed["model_available"])
        self.assertEqual(resumed["job_status"], "awaiting_review")

    def test_conflicting_simulation_retries_return_409_and_identical_retries_keep_original_scenario(self) -> None:
        def healthy_qwen(task, evidence, options, references):
            c = "No fault indicated by these checks" if "No fault indicated by these checks" in options else options[0]
            refs = [k for k in references[c] if k in evidence]
            return {"choice": c, "evidence": refs[0]}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=healthy_qwen):
            r_norm = self.http.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps({"scenario": "normal", "idempotency_key": "idem-normal-01"}).encode("utf-8"),
            )
        self.assertEqual(r_norm.status_code, 201)
        norm_body = json.loads(r_norm.body.decode("utf-8"))
        self.assertEqual(norm_body["scenario"]["id"], "normal")

        # Identical retry returns 200 with original run_id, job_id, and scenario without re-running Qwen
        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=AssertionError("should not run")):
            r_idem = self.http.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=self._headers(self.tok_admin),
                body=json.dumps({"scenario": "normal", "idempotency_key": "idem-normal-01"}).encode("utf-8"),
            )
        self.assertEqual(r_idem.status_code, 200)
        idem_body = json.loads(r_idem.body.decode("utf-8"))
        self.assertEqual(idem_body["run_id"], norm_body["run_id"])
        self.assertEqual(idem_body["job_id"], norm_body["job_id"])
        self.assertEqual(idem_body["scenario"]["id"], "normal")

        # Conflicting scenario under the same idempotency_key MUST return 409 without mutating original job
        obs_before = len(self.app.telemetry.get_observations())
        r_conflict = self.http.handle(
            "POST",
            "/v1/machines/machine-lathe-01/simulations",
            headers=self._headers(self.tok_admin),
            body=json.dumps({"scenario": "heat", "idempotency_key": "idem-normal-01"}).encode("utf-8"),
        )
        self.assertEqual(r_conflict.status_code, 409)
        self.assertEqual(len(self.app.telemetry.get_observations()), obs_before)

        # Changing request parameters (seed / duration / machine) under same key also returns 409
        r_seed_conflict = self.http.handle(
            "POST",
            "/v1/machines/machine-lathe-01/simulations",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {"scenario": "normal", "seed": 99, "idempotency_key": "idem-normal-01"}
            ).encode("utf-8"),
        )
        self.assertEqual(r_seed_conflict.status_code, 409)

        r_mach_conflict = self.http.handle(
            "POST",
            "/v1/machines/machine-pump-drive-01/simulations",
            headers=self._headers(self.tok_admin),
            body=json.dumps({"scenario": "normal", "idempotency_key": "idem-normal-01"}).encode("utf-8"),
        )
        self.assertEqual(r_mach_conflict.status_code, 409)

        # Original job metadata remains completely unchanged
        inv_after = json.loads(
            self.http.handle("GET", f"/v1/investigations/{norm_body['job_id']}", headers=self._headers(self.tok_admin)).body.decode("utf-8")
        )
        self.assertEqual(inv_after["context"]["run_scope"], norm_body["run_scope"])
        self.assertEqual(inv_after["original_finding"]["leading_cause"], "healthy_nominal")


if __name__ == "__main__":
    unittest.main()
