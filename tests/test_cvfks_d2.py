"""Focused verification suite for Stage 09 CVFKS compatibility checks & D2 vs D1 comparison.

Covers Document 006 FR-14, FR-18, Document 013 §§5-7, and Document 020 VT-09.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.cvfks.domain import CvfksPolicy, RecipientContext
from digital_twin.features.cvfks.service import CvfksService
from digital_twin.features.knowledge_exchange.domain import SharedCaseRecord


class TestStage09CvfksAndD2(unittest.TestCase):
    """Verify common D1/D2 pools, all 5 mandatory checks, weighted scoring, and fallbacks (VT-09)."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 16, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)

        self.org_src = "org-src-bearing"
        self.org_b = "org-compat-b"
        self.org_c = "org-aggr-c"
        for oid, name in (
            (self.org_src, "Source Bearing Plant"),
            (self.org_b, "Compatible Plant B"),
            (self.org_c, "Aggregate Plant C"),
        ):
            self.app.register_organization(oid, name)

        self.app.register_user("u-src", "src@ex.com", "Source Pub", credentials="pw")
        self.app.register_user("u-b", "b@ex.com", "Eng B", credentials="pw")
        self.app.register_user("u-c", "c@ex.com", "Eng C", credentials="pw")
        self.app.add_user_to_organization("u-src", self.org_src, role="organization_admin", capabilities=("engineer", "publisher"))
        self.app.add_user_to_organization("u-b", self.org_b, role="organization_admin", capabilities=("engineer",))
        self.app.add_user_to_organization("u-c", self.org_c, role="organization_admin", capabilities=("engineer",))

        self.tok_src = self.app.sign_in("u-src", "pw").session_token
        self.tok_b = self.app.sign_in("u-b", "pw").session_token
        self.tok_c = self.app.sign_in("u-c", "pw").session_token

        # Source machine publishes a validated bearing_degradation precedent requiring bearing_spectral_feature
        self.app.register_machine("m-src-1", self.org_src, "Source Motor", session_token=self.tok_src)
        self.app.bind_source(
            "s-src-1",
            "m-src-1",
            permitted_channels=("vibration", "temperature"),
            credential="c-src-1",
            session_token=self.tok_src,
        )
        for s in range(5):
            self.app.ingest_reading(
                event_id=f"src-v-{s}",
                source_id="s-src-1",
                channel="vibration",
                value=7.2,
                unit="m/s²",
                observed_at=f"2026-12-13T15:55:0{s}Z",
                credential="c-src-1",
            )
        win_src = self.app.build_evidence_window(
            "m-src-1",
            "2026-12-13T15:55:00Z",
            "2026-12-13T15:55:10Z",
            "2026-12-13T16:00:05Z",
            session_token=self.tok_src,
            channel="vibration",
        )
        job_src = self.app.create_investigation_job(win_src, session_token=self.tok_src, variant="C")
        self.app.create_investigation_worker().run_next(job_id=job_src.job_id)
        rev = self.app.submit_investigation_review(
            job_src.job_id,
            decision="corrected",
            corrected_cause="bearing_degradation",
            rationale="High-frequency envelope spectrum confirmed outer race bearing spall.",
            fault_signature="Elevated vibration with inner/outer race spectral peak under nominal steady load",
            operating_regime="nominal",
            session_token=self.tok_src,
        )
        self.app.record_intervention_outcome(
            job_src.job_id,
            intervention_taken="Replaced drive-end 6205 rolling bearing",
            observed_result="Vibration dropped to 1.4 m/s²",
            resolved_fault=True,
            session_token=self.tok_src,
        )
        # Ensure preview specifies critical spectral feature required by bearing precedent
        prev = self.app.create_publication_preview(
            rev.promoted_local_case_id,
            audience_scope="all_participants",
            override_critical_features=("bearing_spectral_feature",),
            session_token=self.tok_src,
        )
        self.bearing_pub = self.app.approve_and_publish_case(
            prev.preview_id,
            expected_digest=prev.preview_digest,
            session_token=self.tok_src,
        )

        # Recipient Motor B: COMPATIBLE (has bearing_spectral_feature & matching components)
        self.m_b = "motor-compat-b"
        self.app.register_machine(self.m_b, self.org_b, "Compatible Motor B", session_token=self.tok_b)
        self.app.bind_source("s-b", self.m_b, permitted_channels=("vibration",), credential="c-b", session_token=self.tok_b)
        self.app.configure_machine_context_profile(
            self.m_b,
            machine_category="induction_motor",
            component_inventory=("stator", "rotor", "bearing"),
            available_features=("vibration", "bearing_spectral_feature"),
            operating_regime="nominal",
        )
        for s in range(5):
            self.app.ingest_reading(
                event_id=f"b-v-{s}",
                source_id="s-b",
                channel="vibration",
                value=6.8,
                unit="m/s²",
                observed_at=f"2026-12-13T16:00:0{s}Z",
                credential="c-b",
            )

        # Recipient Motor C: MISLEADING NEAR-MATCH TARGET (aggregate RMS vibration only, lacks spectral feature)
        self.m_c = "motor-aggr-c"
        self.app.register_machine(self.m_c, self.org_c, "Aggregate Motor C", session_token=self.tok_c)
        self.app.bind_source("s-c", self.m_c, permitted_channels=("vibration",), credential="c-c", session_token=self.tok_c)
        self.app.configure_machine_context_profile(
            self.m_c,
            machine_category="induction_motor",
            component_inventory=("stator", "rotor", "bearing"),
            available_features=("vibration",),  # aggregate vibration ONLY!
            operating_regime="nominal",
        )
        for s in range(5):
            self.app.ingest_reading(
                event_id=f"c-v-{s}",
                source_id="s-c",
                channel="vibration",
                value=6.8,
                unit="m/s²",
                observed_at=f"2026-12-13T16:00:0{s}Z",
                credential="c-c",
            )

    def test_paired_d1_d2_compatible_vs_misleading_near_match_and_pool_parity(self) -> None:
        """D1 & D2 start from identical pool; D2 admits compatible precedent and withholds misleading near-match (VT-09)."""
        self.current_time = datetime(2026, 12, 13, 16, 0, 10, tzinfo=timezone.utc)

        # 1. Compatible Motor B -> D2 admits bearing precedent via high S score (wM=wF=wO=wE=0.25)
        win_b = self.app.build_evidence_window(
            self.m_b,
            "2026-12-13T16:00:00Z",
            "2026-12-13T16:00:10Z",
            "2026-12-13T16:00:10Z",
            session_token=self.tok_b,
            channel="vibration",
        )
        job_b_d1 = self.app.create_investigation_job(win_b, session_token=self.tok_b, variant="D1")
        job_b_d2 = self.app.create_investigation_job(win_b, session_token=self.tok_b, variant="D2")
        self.app.create_investigation_worker().run_next(job_id=job_b_d1.job_id)
        self.app.create_investigation_worker().run_next(job_id=job_b_d2.job_id)

        diag_b_d1 = self.app.get_structured_diagnosis(job_b_d1.job_id, session_token=self.tok_b)
        diag_b_d2 = self.app.get_structured_diagnosis(job_b_d2.job_id, session_token=self.tok_b)

        # Verify exact common starting pool hash between D1 and D2
        self.assertEqual(
            diag_b_d1.external_assessment["pool_hash"],
            diag_b_d2.external_assessment["pool_hash"],
        )
        self.assertEqual(diag_b_d2.external_assessment["admitted_count"], 1)
        self.assertEqual(diag_b_d2.external_assessment["decisions"][0]["status"], "admitted")
        self.assertGreaterEqual(diag_b_d2.external_assessment["decisions"][0]["score"], 0.70)
        self.assertEqual(diag_b_d2.leading_cause, "bearing_degradation")
        self.assertEqual(diag_b_d2.uncertainty, "moderate")
        self.assertTrue(any(e.source_type == "shared_case" for e in diag_b_d2.evidence_ledger))

        # 2. Aggregate-vibration Motor C -> D1 foolishly admits bearing precedent (harmful reversal!),
        # whereas D2 withholds before scoring & continues locally (rotor_imbalance, high uncertainty)!
        win_c = self.app.build_evidence_window(
            self.m_c,
            "2026-12-13T16:00:00Z",
            "2026-12-13T16:00:10Z",
            "2026-12-13T16:00:10Z",
            session_token=self.tok_c,
            channel="vibration",
        )
        job_c_d1 = self.app.create_investigation_job(win_c, session_token=self.tok_c, variant="D1")
        job_c_d2 = self.app.create_investigation_job(win_c, session_token=self.tok_c, variant="D2")
        self.app.create_investigation_worker().run_next(job_id=job_c_d1.job_id)
        self.app.create_investigation_worker().run_next(job_id=job_c_d2.job_id)

        diag_c_d1 = self.app.get_structured_diagnosis(job_c_d1.job_id, session_token=self.tok_c)
        diag_c_d2 = self.app.get_structured_diagnosis(job_c_d2.job_id, session_token=self.tok_c)

        # Common starting pool parity on Motor C as well
        self.assertEqual(
            diag_c_d1.external_assessment["pool_hash"],
            diag_c_d2.external_assessment["pool_hash"],
        )
        # D1 pulls misleading near-match and reverses local diagnosis to bearing_degradation
        self.assertEqual(diag_c_d1.external_assessment["admitted_count"], 1)
        self.assertEqual(diag_c_d1.leading_cause, "bearing_degradation")

        # D2 withholds before scoring with explicit Check 2 measurement_semantics reason and falls back locally
        self.assertEqual(diag_c_d2.external_assessment["admitted_count"], 0)
        self.assertEqual(diag_c_d2.external_assessment["withheld_count"], 1)
        dec_c = diag_c_d2.external_assessment["decisions"][0]
        self.assertEqual(dec_c["status"], "withheld_mandatory")
        self.assertIn("measurement_semantics", dec_c["failed_checks"])
        self.assertIn("bearing_spectral_feature", dec_c["reason"])
        self.assertIsNone(dec_c["score"])
        self.assertEqual(diag_c_d2.leading_cause, "rotor_imbalance")
        self.assertEqual(diag_c_d2.uncertainty, "high")
        self.assertIsNotNone(diag_c_d2.external_assessment["fallback_reason"])

        # Persisted decision trace inspection via DigitalTwinApp interface
        trace = self.app.get_cvfks_decision_trace(
            diag_c_d2.external_assessment["pool_id"], session_token=self.tok_c
        )
        self.assertIsNotNone(trace)
        self.assertEqual(trace["decisions"][0]["outcome"], "withheld_mandatory")
        # Foreign caller cannot read Motor C's CVFKS trace
        self.assertIsNone(
            self.app.get_cvfks_decision_trace(
                diag_c_d2.external_assessment["pool_id"], session_token=self.tok_b
            )
        )

    def test_mandatory_checks_scoring_capacity_threshold_and_outage_fallback(self) -> None:
        """All 5 mandatory checks, tie-break capacity limits, below-threshold separation, and outage fallback work cleanly."""
        svc = CvfksService(policy=CvfksPolicy(admission_threshold=0.75, capacity=1))
        base_kwargs = dict(
            source_case_id="lc-1",
            source_case_version="1.0",
            owner_tenant_id="org-x",
            source_alias="participant-x",
            machine_category="induction_motor",
            component_inventory=("stator", "rotor", "bearing"),
            sensor_capabilities=("vibration",),
            critical_features=("vibration",),
            operating_regime="nominal",
            source_provenance="simulated",
            fault_signature="Vibration fault under nominal load",
            confirmed_cause="rotor_imbalance",
            action="Rebalance rotor",
            outcome_summary="Vibration stabilized",
            applicability_limits="",
            status="published",
            audience_scope="all_participants",
            allowed_tenant_ids=(),
            preview_id="prev-1",
            preview_digest="d" * 64,
            published_by="pub",
            published_at="2026-12-13T15:00:00Z",
        )

        c_missing_comp = SharedCaseRecord(
            case_id="sc-comp",
            version="1.0",
            **{**base_kwargs, "component_inventory": ("stator", "tachometer_gear")},
        )
        c_scope_fail = SharedCaseRecord(
            case_id="sc-scope",
            version="1.0",
            **{**base_kwargs, "operating_regime": "heavy_load"},
        )
        c_low_score = SharedCaseRecord(
            case_id="sc-low",
            version="1.0",
            **{
                **base_kwargs,
                "confirmed_cause": "overheating",
                "fault_signature": "Unrelated thermal condition",
                "action": "",
                "outcome_summary": "",
            },
        )
        c_good_1 = SharedCaseRecord(case_id="sc-good-1", version="1.0", **base_kwargs)
        c_good_2 = SharedCaseRecord(case_id="sc-good-2", version="1.0", **base_kwargs)

        recipient = RecipientContext(
            machine_id="m-test",
            tenant_id="org-rec",
            machine_category="induction_motor",
            component_inventory=("stator", "rotor", "bearing"),
            available_channels=("vibration",),
            available_features=("vibration",),
            operating_regime="nominal",
            vibration_value=6.8,
            symptoms=("vibration", "rotor_imbalance"),
        )
        res = svc.evaluate_candidates(
            pool_id="pool-unit-1",
            job_id="job-unit-1",
            recipient=recipient,
            candidate_pool=(c_missing_comp, c_scope_fail, c_low_score, c_good_1, c_good_2),
        )
        by_id = {d.case_id: d for d in res.decisions}
        self.assertEqual(by_id["sc-comp"].outcome, "withheld_mandatory")
        self.assertIn("component_machine_support", by_id["sc-comp"].failed_checks)
        self.assertEqual(by_id["sc-scope"].outcome, "withheld_mandatory")
        self.assertIn("mandatory_operating_scope", by_id["sc-scope"].failed_checks)
        self.assertEqual(by_id["sc-low"].outcome, "below_threshold")
        self.assertEqual(by_id["sc-good-1"].outcome, "admitted")
        self.assertEqual(by_id["sc-good-2"].outcome, "omitted_capacity")

        # Outage fallback test through full DigitalTwinApp worker
        self.app.set_exchange_available(False)
        win_b = self.app.build_evidence_window(
            self.m_b,
            "2026-12-13T16:00:00Z",
            "2026-12-13T16:00:10Z",
            "2026-12-13T16:00:10Z",
            session_token=self.tok_b,
            channel="vibration",
        )
        job_outage = self.app.create_investigation_job(win_b, session_token=self.tok_b, variant="D2")
        out = self.app.create_investigation_worker().run_next(job_id=job_outage.job_id)
        self.assertEqual(out.status, "completed")
        diag_out = self.app.get_structured_diagnosis(job_outage.job_id, session_token=self.tok_b)
        self.assertEqual(diag_out.external_assessment["admitted_count"], 0)
        self.assertIn("Exchange unavailable", diag_out.external_assessment["fallback_reason"])


if __name__ == "__main__":
    unittest.main()
