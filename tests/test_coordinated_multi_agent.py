"""Tests for Checkpoint U4a: 6-Role Coordinated Multi-Agent Engine & Consequential Handoffs."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.diagnosis.agent_engine import (
    MAX_AGENT_HANDOFFS,
    list_role_contracts,
)


class TestCoordinatedMultiAgentWorkflow(unittest.TestCase):
    """Verify formal 6-role contracts, bounded handoffs, and identical-readings evidence sensitivity."""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.now)
        self.http = DigitalTwinHttpApp(self.app)
        self.org = "org_u4a"
        self.app.register_organization(self.org, "U4a Plant")
        self.app.register_user("eng-1", "eng@u4a.local", "Engineer One", credentials="pw")
        self.app.add_user_to_organization(
            "eng-1", self.org, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.tok = self.app.sign_in("eng-1", "pw").session_token

        self.machine = "machine-pump-vib"
        self.app.register_machine(self.machine, self.org, "Pump Vib #1", session_token=self.tok)
        self.app.bind_source(
            "sensor-vib-01",
            self.machine,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "pressure"),
            session_token=self.tok,
            credential="cred-vib-01",
        )
        # Ingest ONE identical telemetry window with elevated vibration (7.1 m/s^2) and normal temp/RPM
        for sec in range(8):
            ts = f"2026-12-14T09:59:5{sec}Z"
            self.app.ingest_reading(
                event_id=f"ev-vib-{sec}",
                source_id="sensor-vib-01",
                channel="vibration",
                value=7.1,
                unit="m/s²",
                observed_at=ts,
                credential="cred-vib-01",
            )
            self.app.ingest_reading(
                event_id=f"ev-temp-{sec}",
                source_id="sensor-vib-01",
                channel="temperature",
                value=64.0,
                unit="°C",
                observed_at=ts,
                credential="cred-vib-01",
            )
            self.app.ingest_reading(
                event_id=f"ev-rpm-{sec}",
                source_id="sensor-vib-01",
                channel="rpm",
                value=1760.0,
                unit="RPM",
                observed_at=ts,
                credential="cred-vib-01",
            )

    def _run_ident_vib_job(self, idem: str) -> dict:
        win = self.app.build_evidence_window(
            machine_id=self.machine,
            start_time="2026-12-14T09:59:50Z",
            end_time="2026-12-14T10:00:00Z",
            cutoff_time="2026-12-14T10:00:00Z",
            run_scope="live",
            channel="vibration",
            session_token=self.tok,
        )
        job = self.app.create_investigation_job(
            window=win,
            session_token=self.tok,
            idempotency_key=idem,
            variant="C",
        )
        self.app.create_investigation_worker().run_next(job_id=job.job_id)
        return self.app.get_investigation_explanation(job.job_id, session_token=self.tok)

    def test_role_contracts_cover_all_six_diagram_agents(self) -> None:
        contracts = {c["role"]: c for c in list_role_contracts()}
        self.assertEqual(
            set(contracts.keys()),
            {
                "monitoring",
                "anomaly_detection",
                "knowledge_retrieval",
                "root_cause_analysis",
                "recommendation",
                "report_and_chat",
            },
        )
        self.assertEqual(contracts["monitoring"]["mode"], "deterministic")
        self.assertEqual(contracts["anomaly_detection"]["mode"], "deterministic")
        self.assertFalse(contracts["monitoring"]["human_review_required"])
        self.assertTrue(contracts["root_cause_analysis"]["human_review_required"])
        self.assertTrue(contracts["recommendation"]["human_review_required"])
        for c in contracts.values():
            self.assertTrue(c["trigger"])
            self.assertTrue(c["failure_behavior"])
            self.assertTrue(c["handoff"])
            self.assertGreater(len(c["permitted_tools"]), 0)

    def test_consequential_handoff_changes_or_abstains_on_identical_sensor_readings(self) -> None:
        # 1. With ZERO discriminating SOP/logs (only identical sensor readings):
        # Pass-2 retrieval returns nothing -> preserves high uncertainty & missing spectral feature.
        exp_none = self._run_ident_vib_job("idem-vib-none")
        orig_none = exp_none["original_finding"]
        self.assertEqual(orig_none["stop_reason"], "targeted_evidence_unavailable_preserved_uncertainty")
        self.assertEqual(orig_none["uncertainty"], "high")
        self.assertEqual(orig_none["leading_cause"], "rotor_imbalance")
        roles_seen = [s["role"] for s in orig_none["agent_trace"]]
        self.assertEqual(roles_seen.count("knowledge_retrieval"), 2)
        self.assertEqual(roles_seen.count("root_cause_analysis"), 2)
        self.assertLessEqual(roles_seen.count("knowledge_retrieval"), MAX_AGENT_HANDOFFS)

        # 2. Add ONE approved machine-scoped maintenance log diagnosing outer race bearing spalling
        # using IDENTICAL sensor readings -> Pass-2 retrieval resolves ambiguity cleanly!
        rev_b = self.app.register_document_revision(
            document_id="doc-bearing-log",
            tenant_id=self.org,
            title="Pump Vib Maintenance Log",
            source_type="maintenance_log",
            revision="1.0",
            applicable_machine_ids=(self.machine,),
            approve=False,
            session_token=self.tok,
        )
        self.app.add_document_passage(
            revision_id=rev_b.revision_id,
            heading="Drive-End Bearing Inspection",
            section_locator="Log #2026-B1",
            text="Prior inspection confirmed outer race spalling and raceway pitting on Pump Vib #1 drive-end ball bearing.",
            channel_tags=("vibration",),
            session_token=self.tok,
        )
        self.app.approve_document_revision(rev_b.revision_id, session_token=self.tok)

        exp_bearing = self._run_ident_vib_job("idem-vib-bearing")
        orig_b = exp_bearing["original_finding"]
        self.assertEqual(orig_b["stop_reason"], "resolved_via_targeted_retrieval")
        self.assertEqual(orig_b["leading_cause"], "bearing_degradation")
        self.assertEqual(orig_b["uncertainty"], "moderate")
        # Alternative hypothesis explicitly lists discriminating doc evidence as conflicting
        self.assertEqual(orig_b["hypotheses"][1]["suspected_cause"], "rotor_imbalance")
        self.assertGreater(len(orig_b["hypotheses"][1]["conflicting_evidence_ids"]), 0)

        # 3. Add a SECOND conflicting incident report pointing solely to rotor trim-balance weights
        # on the SAME machine & SAME sensor readings -> honest unresolved abstention!
        rev_i = self.app.register_document_revision(
            document_id="doc-imbalance-inc",
            tenant_id=self.org,
            title="Pump Rotor Trim Balance Report",
            source_type="incident_report",
            revision="1.0",
            applicable_machine_ids=(self.machine,),
            approve=False,
            session_token=self.tok,
        )
        self.app.add_document_passage(
            revision_id=rev_i.revision_id,
            heading="1X Unbalance Balance Weight Finding",
            section_locator="INC #2026-R2",
            text="Rotor trim balance counterweight slipped causing 1X rotational unbalance on this impeller.",
            channel_tags=("vibration",),
            session_token=self.tok,
        )
        self.app.approve_document_revision(rev_i.revision_id, session_token=self.tok)

        exp_conflict = self._run_ident_vib_job("idem-vib-conflict")
        orig_c = exp_conflict["original_finding"]
        self.assertEqual(orig_c["stop_reason"], "conflicting_evidence_abstention")
        self.assertEqual(orig_c["status"], "unresolved")
        self.assertIsNone(orig_c["leading_cause"])
        self.assertEqual(orig_c["uncertainty"], "unresolved")
        self.assertGreaterEqual(len(orig_c["hypotheses"][0]["conflicting_evidence_ids"]), 2)

    def test_pressure_drop_simulation_and_multi_agent_qwen_trace(self) -> None:
        # Mock Qwen to avoid external dependency; ensure pressure_drop works on pressure-capable machine
        def sim_qwen(task, evidence, options, references):
            serialized = json.dumps({"task": task, "evidence": evidence, "options": options}).lower()
            self.assertNotIn("flt-007", serialized)
            if "hypothesis" not in evidence:
                choice = (
                    "Possible discharge pressure loss"
                    if "Possible discharge pressure loss" in options
                    else options[0]
                )
            else:
                choice = (
                    "Inspect unloader valve and seals"
                    if "Inspect unloader valve and seals" in options
                    else options[0]
                )
            refs = [k for k in references[choice] if k in evidence]
            return {"choice": choice, "evidence": refs[0]}

        with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=sim_qwen):
            resp = self.http.handle(
                "POST",
                f"/v1/machines/{self.machine}/simulations",
                headers={"Authorization": f"Bearer {self.tok}", "Content-Type": "application/json"},
                body=json.dumps({"scenario": "pressure_drop", "run_id": "run-press-01"}).encode("utf-8"),
            )
        self.assertEqual(resp.status_code, 201)
        data = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(data["diagnosis"]["choice"], "Possible discharge pressure loss")
        self.assertGreaterEqual(len(data["agent_trace"]), 6)
        self.assertIn("role_contracts", data)
        self.assertEqual(len(data["role_contracts"]), 6)
        inv = json.loads(
            self.http.handle(
                "GET",
                f"/v1/investigations/{data['job_id']}",
                headers={"Authorization": f"Bearer {self.tok}"},
            ).body.decode("utf-8")
        )
        self.assertEqual(inv["original_finding"]["leading_cause"], "pressure_drop")
        self.assertGreaterEqual(len(inv["original_finding"]["agent_trace"]), 6)


if __name__ == "__main__":
    unittest.main()
