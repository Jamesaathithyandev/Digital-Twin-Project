"""Tests for Checkpoint U4b: Grounded Assistant, Maintenance Reports, and CVFKS Plain Explanations."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp


class TestAssistantReportsAndExchange(unittest.TestCase):
    """Verify grounded machine chat, printable maintenance reports, and plain-language CVFKS cases."""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 14, 11, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.now)
        self.http = DigitalTwinHttpApp(self.app)

        self.org_a = "org_u4b_alpha"
        self.org_b = "org_u4b_partner"
        self.app.register_organization(self.org_a, "Alpha Machining")
        self.app.register_organization(self.org_b, "Partner Forging")

        self.app.register_user("eng-a", "eng@alpha.local", "Engineer Alpha", credentials="pw-a")
        self.app.add_user_to_organization(
            "eng-a", self.org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.register_user("eng-b", "eng@partner.local", "Engineer Partner", credentials="pw-b")
        self.app.add_user_to_organization(
            "eng-b", self.org_b, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.tok_a = self.app.sign_in("eng-a", "pw-a").session_token
        self.tok_b = self.app.sign_in("eng-b", "pw-b").session_token

        # 3-channel coolant pump (NO current channel)
        self.pump = "machine-pump-u4b"
        self.app.register_machine(self.pump, self.org_a, "Coolant Pump #1", session_token=self.tok_a)
        self.app.bind_source(
            "src-pump-u4b",
            self.pump,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration"),
            session_token=self.tok_a,
            credential="cred-pump-u4b",
        )
        # Other machine inside same tenant with exclusive manual (must NEVER leak to pump!)
        self.other = "machine-lathe-u4b"
        self.app.register_machine(self.other, self.org_a, "CNC Lathe #9", session_token=self.tok_a)
        self.app.bind_source(
            "src-lathe-u4b",
            self.other,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "current"),
            session_token=self.tok_a,
            credential="cred-lathe-u4b",
        )
        rev_other = self.app.register_document_revision(
            document_id="doc-other-only",
            tenant_id=self.org_a,
            title="Exclusive Lathe Chiller SOP",
            source_type="sop",
            revision="1.0",
            applicable_machine_ids=(self.other,),
            approve=False,
            session_token=self.tok_a,
        )
        self.app.add_document_passage(
            revision_id=rev_other.revision_id,
            heading="Secret Lathe Bearing Oil",
            section_locator="§9.9",
            text="Lathe-exclusive spindle oil sump SOP (LATHE_ONLY_TOKEN).",
            channel_tags=("temperature",),
            session_token=self.tok_a,
        )
        self.app.approve_document_revision(rev_other.revision_id, session_token=self.tok_a)

        # Pump-scoped approved SOP v1.0
        self.rev_pump_v1 = self.app.register_document_revision(
            document_id="doc-pump-sop",
            tenant_id=self.org_a,
            title="Glycol Skid Cooling SOP",
            source_type="sop",
            revision="1.0",
            applicable_machine_ids=(self.pump,),
            approve=False,
            session_token=self.tok_a,
        )
        self.app.add_document_passage(
            revision_id=self.rev_pump_v1.revision_id,
            heading="Bypass Valve & Plate Exchanger",
            section_locator="Page 1 · §3.2",
            text="If coolant pump housing reaches 82 C, flush plate exchanger and bleed glycol bypass valve.",
            channel_tags=("temperature",),
            session_token=self.tok_a,
        )
        self.app.approve_document_revision(self.rev_pump_v1.revision_id, session_token=self.tok_a)

        # Run overheating simulation on pump so an active flagged investigation & citations exist
        def pump_qwen(task, evidence, options, references):
            c = "Possible overheating" if "Possible overheating" in options else options[0]
            if "hypothesis" in evidence:
                c = "Review cooling and load records" if "Review cooling and load records" in options else options[0]
            refs = [k for k in references[c] if k in evidence]
            pref = "manual_1" if "manual_1" in refs else refs[0]
            return {"choice": c, "evidence": pref}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=pump_qwen):
            sim = self.http.handle(
                "POST",
                f"/v1/machines/{self.pump}/simulations",
                headers={"Authorization": f"Bearer {self.tok_a}", "Content-Type": "application/json"},
                body=json.dumps({"scenario": "heat", "run_id": "run-u4b-pump"}).encode("utf-8"),
            )
        self.assertEqual(sim.status_code, 201)
        self.job_id = json.loads(sim.body.decode("utf-8"))["job_id"]

    def _headers(self, tok: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}

    def test_grounded_assistant_cites_sources_enforces_scope_and_abstains_honestly(self) -> None:
        # 1. Why was this pump flagged?
        r_flag = self.http.handle(
            "POST",
            "/v1/assistant/ask",
            headers=self._headers(self.tok_a),
            body=json.dumps({"machine_id": self.pump, "question": "Why was this pump flagged?", "job_id": self.job_id}).encode("utf-8"),
        )
        self.assertEqual(r_flag.status_code, 200)
        flag_body = json.loads(r_flag.body.decode("utf-8"))
        self.assertTrue(flag_body["grounded"])
        self.assertFalse(flag_body["insufficient_records"])
        self.assertIn("overheating", flag_body["answer"].lower())
        self.assertGreater(len(flag_body["citations"]), 0)

        # 2. Which SOP supports that recommendation? (Must cite ONLY pump SOP, never LATHE_ONLY_TOKEN)
        r_sop = self.http.handle(
            "POST",
            "/v1/assistant/ask",
            headers=self._headers(self.tok_a),
            body=json.dumps({"machine_id": self.pump, "question": "Which SOP supports that recommendation?", "job_id": self.job_id}).encode("utf-8"),
        )
        self.assertEqual(r_sop.status_code, 200)
        sop_body = json.loads(r_sop.body.decode("utf-8"))
        self.assertTrue(sop_body["grounded"])
        self.assertIn("Glycol Skid Cooling SOP", sop_body["answer"])
        self.assertNotIn("LATHE_ONLY_TOKEN", json.dumps(sop_body))

        # 3. What happened after the last intervention? (Before any outcome recorded -> honest abstention!)
        r_out0 = self.http.handle(
            "POST",
            "/v1/assistant/ask",
            headers=self._headers(self.tok_a),
            body=json.dumps({"machine_id": self.pump, "question": "What happened after the last intervention?"}).encode("utf-8"),
        )
        self.assertEqual(r_out0.status_code, 200)
        out0 = json.loads(r_out0.body.decode("utf-8"))
        self.assertTrue(out0["insufficient_records"])
        self.assertIn("no maintenance intervention", out0["answer"].lower())

        # Record review + intervention outcome, then ask again -> cites actual outcome!
        self.app.submit_investigation_review(
            self.job_id,
            decision="confirmed",
            rationale="Confirmed glycol valve restriction",
            session_token=self.tok_a,
        )
        self.app.record_intervention_outcome(
            self.job_id,
            intervention_taken="Flushed glycol exchanger & bled bypass valve",
            observed_result="Housing returned to 65.1 C",
            resolved_fault=True,
            session_token=self.tok_a,
        )
        r_out1 = self.http.handle(
            "POST",
            "/v1/assistant/ask",
            headers=self._headers(self.tok_a),
            body=json.dumps({"machine_id": self.pump, "question": "What happened after the last intervention?"}).encode("utf-8"),
        )
        out1 = json.loads(r_out1.body.decode("utf-8"))
        self.assertTrue(out1["grounded"])
        self.assertFalse(out1["insufficient_records"])
        self.assertIn("65.1 c", out1["answer"].lower())

        # 4. Ask about unequipped channel ('current' on 3-channel pump) -> insufficient_records=True
        r_miss = self.http.handle(
            "POST",
            "/v1/assistant/ask",
            headers=self._headers(self.tok_a),
            body=json.dumps({"machine_id": self.pump, "question": "What is the motor supply current draw?"}).encode("utf-8"),
        )
        miss_body = json.loads(r_miss.body.decode("utf-8"))
        self.assertTrue(miss_body["insufficient_records"])

        # 5. Foreign tenant cannot ask assistant about Alpha's pump -> masked 404
        r_for = self.http.handle(
            "POST",
            "/v1/assistant/ask",
            headers=self._headers(self.tok_b),
            body=json.dumps({"machine_id": self.pump, "question": "Why was this pump flagged?"}).encode("utf-8"),
        )
        self.assertEqual(r_for.status_code, 404)

    def test_maintenance_report_exports_verified_records_and_survives_sop_revision(self) -> None:
        self.app.submit_investigation_review(
            self.job_id,
            decision="confirmed",
            rationale="Verified SOP cooling restriction",
            session_token=self.tok_a,
        )
        self.app.record_intervention_outcome(
            self.job_id,
            intervention_taken="Cleaned exchanger plates",
            observed_result="Temperature steady at 64.2 C",
            resolved_fault=True,
            session_token=self.tok_a,
        )
        # Revise pump SOP to v2.0 -> historical investigation report must STILL show v1.0 citation!
        rev_v2 = self.app.register_document_revision(
            document_id="doc-pump-sop",
            tenant_id=self.org_a,
            title="Glycol Skid Cooling SOP",
            source_type="sop",
            revision="2.0",
            applicable_machine_ids=(self.pump,),
            supersedes_revision_id=self.rev_pump_v1.revision_id,
            approve=False,
            session_token=self.tok_a,
        )
        self.app.add_document_passage(
            revision_id=rev_v2.revision_id,
            heading="Updated SOP",
            section_locator="Page 1 · §1.0",
            text="Revised v2 cooling threshold note.",
            channel_tags=("temperature",),
            session_token=self.tok_a,
        )
        self.app.approve_document_revision(rev_v2.revision_id, session_token=self.tok_a)

        r_json = self.http.handle(
            "GET",
            f"/v1/investigations/{self.job_id}/report?format=json",
            headers=self._headers(self.tok_a),
        )
        self.assertEqual(r_json.status_code, 200)
        rep = json.loads(r_json.body.decode("utf-8"))
        self.assertEqual(rep["machine"]["machine_id"], self.pump)
        self.assertEqual(rep["finding"]["leading_cause"], "overheating")
        self.assertEqual(rep["engineer_decision"]["current_decision"], "confirmed")
        self.assertEqual(rep["intervention_and_outcome"]["outcomes"][0]["intervention_taken"], "Cleaned exchanger plates")
        doc_cits = [c for c in rep["citations"] if c["source_type"] == "document_passage"]
        self.assertEqual(doc_cits[0]["version"], "1.0")
        self.assertGreaterEqual(len(rep["timeline"]), 5)

        r_md = self.http.handle(
            "GET",
            f"/v1/investigations/{self.job_id}/report?format=md",
            headers=self._headers(self.tok_a),
        )
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("Cleaned exchanger plates", r_md.body.decode("utf-8"))

        r_html = self.http.handle(
            "GET",
            f"/v1/investigations/{self.job_id}/report?format=html",
            headers=self._headers(self.tok_a),
        )
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("window.print()", r_html.body.decode("utf-8"))

        # Foreign caller denied
        self.assertEqual(
            self.http.handle(
                "GET",
                f"/v1/investigations/{self.job_id}/report",
                headers=self._headers(self.tok_b),
            ).status_code,
            404,
        )

    def test_plain_language_exchange_examples_helped_and_withheld(self) -> None:
        # Partner Org B publishes 1 compatible overheating case + 1 spectral bearing case
        m_b = "machine-b-01"
        self.app.register_machine(m_b, self.org_b, "Partner Motor B", session_token=self.tok_b)
        self.app.bind_source(
            "src-b-01",
            m_b,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration"),
            session_token=self.tok_b,
            credential="cred-b-01",
        )
        for idx, (tag, ch, val, cause, feat) in enumerate(
            (
                ("h", "temperature", 81.0, "overheating", ("temperature",)),
                ("v", "vibration", 7.3, "bearing_degradation", ("vibration", "bearing_spectral_feature")),
            )
        ):
            for s in range(5):
                self.app.ingest_reading(
                    event_id=f"ev-b-{tag}-{s}",
                    source_id="src-b-01",
                    channel=ch,
                    value=val,
                    unit="°C" if ch == "temperature" else "m/s²",
                    observed_at=f"2026-12-13T08:0{idx}:0{s}Z",
                    run_scope=f"scope-b-{tag}",
                    credential="cred-b-01",
                )
            w = self.app.build_evidence_window(
                m_b,
                f"2026-12-13T08:0{idx}:00Z",
                f"2026-12-13T08:0{idx}:10Z",
                "2026-12-14T11:00:00Z",
                run_scope=f"scope-b-{tag}",
                channel=ch,
                session_token=self.tok_b,
            )
            jb = self.app.create_investigation_job(
                w, session_token=self.tok_b, idempotency_key=f"b-idem-{tag}", variant="C"
            )
            self.app.create_investigation_worker().run_next(tenant_id=self.org_b, job_id=jb.job_id)
            self.app.submit_investigation_review(
                jb.job_id,
                decision="corrected",
                corrected_cause=cause,
                rationale=f"Confirmed {cause}",
                fault_signature=f"Signature for {cause}",
                operating_regime="nominal",
                machine_category="induction_motor",
                sensor_capabilities=("temperature", "vibration", "rpm"),
                observed_features=feat,
                session_token=self.tok_b,
            )
            self.app.record_intervention_outcome(
                jb.job_id,
                intervention_taken=f"Action {cause}",
                observed_result="Resolved",
                resolved_fault=True,
                session_token=self.tok_b,
            )
            lc = next(
                c
                for c in (self.app.list_validated_local_cases(session_token=self.tok_b) or [])
                if c.source_incident_id == jb.job_id
            )
            pv = self.app.create_publication_preview(
                lc.case_id,
                version=lc.version,
                audience_scope="all_participants",
                override_critical_features=feat,
                session_token=self.tok_b,
            )
            self.app.approve_and_publish_case(
                pv.preview_id,
                expected_digest=pv.preview_digest,
                source_alias=f"Partner-{tag}",
                session_token=self.tok_b,
            )

        r_ex = self.http.handle(
            "GET",
            f"/v1/exchange/examples?machine_id={self.pump}",
            headers=self._headers(self.tok_a),
        )
        self.assertEqual(r_ex.status_code, 200)
        ex = json.loads(r_ex.body.decode("utf-8"))
        self.assertGreaterEqual(len(ex["helped_examples"]), 1)
        self.assertGreaterEqual(len(ex["withheld_examples"]), 1)
        self.assertIn("compatible precedent", ex["helped_examples"][0]["plain_reason"].lower())
        self.assertIn("withheld to prevent misdiagnosis", ex["withheld_examples"][0]["plain_reason"].lower())

        r_contracts = self.http.handle("GET", "/v1/agents/contracts", headers=self._headers(self.tok_a))
        self.assertEqual(r_contracts.status_code, 200)
        self.assertEqual(len(json.loads(r_contracts.body.decode("utf-8"))["role_contracts"]), 6)


if __name__ == "__main__":
    unittest.main()
