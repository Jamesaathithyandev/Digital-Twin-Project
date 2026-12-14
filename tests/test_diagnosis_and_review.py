"""Tests for Stage 07 System C Diagnosis, Citation Validation, Explanations, Engineer Review, and HTTP API.

CDT Stage 07 (Document 006 FR-07-10, Document 009 §§3-4, Document 012 §§2-4, 6, Document 020 VT-05 & VT-06):
- Well-supported System C diagnosis with multi-layer explanation, evidence ledger, and advisory recommendations.
- Insufficient/missing-feature ambiguity handling (explicit unresolved status and aggregate vibration disclosure).
- Strict citation validation catching fabricated and inaccessible citations and downgrading/withholding claims.
- Distinct engineer review outcomes ('confirmed', 'corrected', 'unresolved') preserving immutable AI finding
  and append-only review history + subsequent intervention/outcome recording.
- RBAC separation: organization_admin without 'engineer' capability denied review writes (PermissionError / HTTP 403),
  foreign tenant denied with masked None / HTTP 404.
- Validated local experience retrieval for a later distinct incident (excluded on unresolved or same incident),
  while leaving healthy active baselines unmodified.
- HTTP transport adapter endpoints with Cache-Control: no-store.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from typing import List

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.diagnosis.domain import (
    Hypothesis,
    RawDiagnosisProposal,
    Recommendation,
)
from digital_twin.features.investigations.worker import (
    DeterministicDiagnosisOutput,
    PinnedDiagnosticContext,
)


class _ProposalOutput(DeterministicDiagnosisOutput):
    """Wrapper attaching a custom RawDiagnosisProposal to DeterministicDiagnosisOutput."""

    def __init__(self, base: DeterministicDiagnosisOutput, raw_proposal: RawDiagnosisProposal):
        super().__init__(
            suspected_cause=base.suspected_cause,
            summary=base.summary,
            uncertainty=base.uncertainty,
            uncertainty_reason=base.uncertainty_reason,
            evidence_refs_used=base.evidence_refs_used,
            limitations=base.limitations,
            model_is_substitute=base.model_is_substitute,
        )
        object.__setattr__(self, "raw_proposal", raw_proposal)


class TestStage07DiagnosisAndEngineerReview(unittest.TestCase):
    """Focused test suite for Stage 07 System C diagnosis, citations, explanations, and review."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 14, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)
        self.http = DigitalTwinHttpApp(self.app)

        # Tenants
        self.org_a = "org-stage07-a"
        self.org_b = "org-stage07-b"
        self.app.register_organization(self.org_a, "Org A")
        self.app.register_organization(self.org_b, "Org B")

        # Users: Admin (no engineer cap), Engineer A, Foreign Admin B
        self.admin_a = "u-admin-a"
        self.eng_a = "u-eng-a"
        self.foreign_b = "u-admin-b"
        self.app.register_user(self.admin_a, "admin-a@ex.com", "Admin A", credentials="pw-admin-a")
        self.app.register_user(self.eng_a, "eng-a@ex.com", "Engineer A", credentials="pw-eng-a")
        self.app.register_user(self.foreign_b, "b@ex.com", "Foreign B", credentials="pw-b")

        self.app.add_user_to_organization(self.admin_a, self.org_a, role="organization_admin")
        self.app.add_user_to_organization(self.eng_a, self.org_a, role="maintenance_engineer")
        self.app.add_user_to_organization(
            self.foreign_b, self.org_b, role="organization_admin", capabilities=("engineer",)
        )

        self.tok_admin_a = self.app.sign_in(self.admin_a, "pw-admin-a").session_token
        self.tok_eng_a = self.app.sign_in(self.eng_a, "pw-eng-a").session_token
        self.tok_b = self.app.sign_in(self.foreign_b, "pw-b").session_token

        # Assets
        self.machine_a = "motor-07-a"
        self.machine_a2 = "motor-07-a2"
        self.app.register_machine(self.machine_a, self.org_a, "Motor 07 A", session_token=self.tok_admin_a)
        self.app.register_machine(self.machine_a2, self.org_a, "Motor 07 A2", session_token=self.tok_admin_a)
        self.source_a = "src-07-a"
        self.cred_a = "cred-07-a"
        self.app.bind_source(
            self.source_a,
            self.machine_a,
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            credential=self.cred_a,
            session_token=self.tok_admin_a,
        )

        # Healthy baseline around 63 C
        windows: List[CandidateWindowRecord] = []
        for i, med in enumerate((62.4, 63.0, 63.6), 1):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=self.machine_a,
                run_scope=f"replay-b07-{i}",
                channel="temperature",
                window_bounds=(f"2026-12-13T13:0{i}:00Z", f"2026-12-13T13:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=med,
                selected_readings_count=10,
            )
            windows.append(
                CandidateWindowRecord(
                    window_id=f"w-07-{i}",
                    episode_id=f"e-07-{i}",
                    machine_id=self.machine_a,
                    operating_regime="nominal",
                    channel="temperature",
                    profile_version="1.0.0",
                    health_status="healthy",
                    review_status="reviewed",
                    summary=summary,
                )
            )
        self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=self.machine_a,
            operating_regime="nominal",
            baseline_id="BASE-07",
            version="1.0.0",
            session_token=self.tok_admin_a,
            save=True,
        )
        self.app.review_baseline_candidate(
            "BASE-07", "1.0.0", decision="approved", rationale="Valid", session_token=self.tok_admin_a
        )
        self.app.activate_baseline("BASE-07", "1.0.0", session_token=self.tok_admin_a)

        # Approved Org A maintenance manual
        rev = self.app.register_document_revision(
            document_id="doc-07-manual",
            tenant_id=self.org_a,
            title="Industrial Motor Fault Guide",
            revision="1.0",
            revision_id="rev-07-1",
            approve=False,
            session_token=self.tok_admin_a,
        )
        self.app.add_document_passage(
            revision_id=rev.revision_id,
            heading="Cooling and Thermal Protection",
            section_locator="§5.1",
            text="Overheating above 70 C with normal current suggests cooling fan or vent obstruction.",
            channel_tags=("temperature",),
            passage_id="pas-07-1",
            session_token=self.tok_admin_a,
        )
        self.app.approve_document_revision(rev.revision_id, session_token=self.tok_admin_a)

    def _create_hot_job(self, tag: str = "hot1", start_sec_base: int = 0):
        base_dt = datetime(2026, 12, 13, 14, 1, start_sec_base, tzinfo=timezone.utc)
        for s in range(9):
            ts = base_dt.replace(second=start_sec_base + s).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.current_time = base_dt.replace(second=start_sec_base + s)
            self.app.ingest_reading(
                event_id=f"evt-{tag}-{s}",
                source_id=self.source_a,
                channel="temperature",
                value=76.0,
                unit="°C",
                observed_at=ts,
                credential=self.cred_a,
            )
        end_ts = base_dt.replace(second=start_sec_base + 10).strftime("%Y-%m-%dT%H:%M:%SZ")
        start_ts = base_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.current_time = base_dt.replace(second=start_sec_base + 11)
        win = self.app.build_evidence_window(
            machine_id=self.machine_a,
            start_time=start_ts,
            end_time=end_ts,
            cutoff_time=end_ts,
            run_scope="live",
            channel="temperature",
            session_token=self.tok_eng_a,
        )
        return self.app.create_investigation_job(
            window=win,
            session_token=self.tok_eng_a,
            idempotency_key=f"idemp-{tag}",
            baseline_id="BASE-07",
            baseline_version="1.0.0",
            variant="C",
        )

    def test_supported_system_c_diagnosis_and_citation_validation(self) -> None:
        """System C produces structured findings, valid ledger citations, and catches fabricated citations (VT-05)."""
        # 1. Valid supported overheating fault
        job = self._create_hot_job("supported", start_sec_base=0)
        worker = self.app.create_investigation_worker(worker_id="w-07-c")
        out = worker.run_next()
        self.assertEqual(out.status, "completed")

        diag = self.app.get_structured_diagnosis(job.job_id, session_token=self.tok_eng_a)
        self.assertIsNotNone(diag)
        self.assertEqual(diag.status, "generated")
        self.assertEqual(diag.leading_cause, "overheating")
        self.assertTrue(diag.model_is_substitute)
        self.assertEqual(diag.citation_audit["invalid_refs"], [])
        self.assertGreaterEqual(len(diag.hypotheses), 2)
        self.assertEqual(diag.hypotheses[0].citation_validation_status, "valid")
        self.assertGreaterEqual(len(diag.recommendations), 1)
        self.assertEqual(diag.recommendations[0].approval_status, "advisory")
        # Evidence ledger preserves distinct source types (observation, anomaly, document_passage)
        ledger_types = {e.source_type for e in diag.evidence_ledger}
        self.assertTrue({"observation", "anomaly", "document_passage"}.issubset(ledger_types))

        # 2. Fabricated & inaccessible citation rejection (VT-05)
        job_bad_cit = self._create_hot_job("badcit", start_sec_base=20)

        def fabricating_exec(ctx: PinnedDiagnosticContext) -> DeterministicDiagnosisOutput:
            proposal = RawDiagnosisProposal(
                hypotheses=(
                    Hypothesis(
                        hypothesis_id="hyp-fabricated",
                        rank=1,
                        suspected_cause="bearing_degradation",
                        rationale="Claimed from invented and foreign refs",
                        supporting_evidence_ids=("ev-fabricated-999", "ev-foreign-secret"),
                        uncertainty="low",
                    ),
                ),
                recommendations=(
                    Recommendation(
                        recommendation_id="rec-fabricated",
                        action="Replace bearing blindly",
                        purpose="Unverified claim",
                        supporting_evidence_ids=("ev-fabricated-999",),
                    ),
                ),
            )
            base = DeterministicDiagnosisOutput(
                suspected_cause="bearing_degradation",
                summary="Fabricated output",
                evidence_refs_used=(),
            )
            return _ProposalOutput(base, proposal)

        bad_worker = self.app.create_investigation_worker(executor=fabricating_exec, worker_id="w-bad-cit")
        out_bad = bad_worker.run_next(job_id=job_bad_cit.job_id)
        self.assertEqual(out_bad.status, "completed")

        bad_diag = self.app.get_structured_diagnosis(job_bad_cit.job_id, session_token=self.tok_eng_a)
        self.assertEqual(bad_diag.status, "unresolved")
        self.assertIsNone(bad_diag.leading_cause)
        self.assertEqual(bad_diag.hypotheses[0].citation_validation_status, "withheld_invalid_citation")
        self.assertEqual(bad_diag.recommendations[0].citation_validation_status, "withheld_invalid_citation")
        self.assertIn("ev-fabricated-999", bad_diag.citation_audit["invalid_refs"])
        self.assertIn("ev-foreign-secret", bad_diag.citation_audit["invalid_refs"])
        self.assertIn("hyp-fabricated", bad_diag.citation_audit["downgraded_claims"])

    def test_insufficient_and_ambiguous_evidence_outputs(self) -> None:
        """Empty window yields explicit unresolved output; aggregate vibration discloses missing spectral feature."""
        # Empty evidence window -> unresolved
        empty_win = self.app.build_evidence_window(
            machine_id=self.machine_a,
            start_time="2026-12-13T14:04:00Z",
            end_time="2026-12-13T14:04:10Z",
            cutoff_time="2026-12-13T14:04:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.tok_eng_a,
        )
        job_empty = self.app.create_investigation_job(
            window=empty_win,
            session_token=self.tok_eng_a,
            idempotency_key="idemp-empty-07",
            variant="C",
        )
        out_empty = self.app.create_investigation_worker().run_next(job_id=job_empty.job_id)
        self.assertEqual(out_empty.status, "completed")
        diag_empty = self.app.get_structured_diagnosis(job_empty.job_id, session_token=self.tok_eng_a)
        self.assertEqual(diag_empty.status, "unresolved")
        self.assertIsNone(diag_empty.leading_cause)
        self.assertEqual(diag_empty.uncertainty, "unresolved")

        # Elevated aggregate RMS vibration -> high uncertainty & discloses missing bearing_spectral_feature
        for s in range(5):
            self.app.ingest_reading(
                event_id=f"vib-07-{s}",
                source_id=self.source_a,
                channel="vibration",
                value=6.8,
                unit="m/s²",
                observed_at=f"2026-12-13T14:05:0{s}Z",
                credential=self.cred_a,
            )
        self.current_time = datetime(2026, 12, 13, 14, 5, 10, tzinfo=timezone.utc)
        vib_win = self.app.build_evidence_window(
            machine_id=self.machine_a,
            start_time="2026-12-13T14:05:00Z",
            end_time="2026-12-13T14:05:10Z",
            cutoff_time="2026-12-13T14:05:10Z",
            run_scope="live",
            channel="vibration",
            session_token=self.tok_eng_a,
        )
        job_vib = self.app.create_investigation_job(
            window=vib_win,
            session_token=self.tok_eng_a,
            idempotency_key="idemp-vib-07",
            variant="C",
        )
        out_vib = self.app.create_investigation_worker().run_next(job_id=job_vib.job_id)
        self.assertEqual(out_vib.status, "completed")
        diag_vib = self.app.get_structured_diagnosis(job_vib.job_id, session_token=self.tok_eng_a)
        self.assertEqual(diag_vib.uncertainty, "high")
        self.assertIn("bearing_spectral_feature", diag_vib.hypotheses[0].missing_measurements)
        self.assertEqual(
            {h.suspected_cause for h in diag_vib.hypotheses},
            {"bearing_degradation", "rotor_imbalance"},
        )

    def test_engineer_review_outcomes_history_rbac_and_validated_local_experience(self) -> None:
        """Confirm, correct, and unresolved outcomes preserve original finding & control local retrieval (VT-06)."""
        job = self._create_hot_job("review-flow", start_sec_base=0)
        self.app.create_investigation_worker().run_next(job_id=job.job_id)
        orig_diag = self.app.get_structured_diagnosis(job.job_id, session_token=self.tok_eng_a)

        # 1. RBAC checks:
        # Org admin WITHOUT 'engineer' capability cannot review (PermissionError)
        with self.assertRaises(PermissionError):
            self.app.submit_investigation_review(
                job_id=job.job_id,
                decision="confirmed",
                rationale="Trying without engineer cap",
                session_token=self.tok_admin_a,
            )
        # Foreign caller receives None (masked)
        self.assertIsNone(
            self.app.submit_investigation_review(
                job_id=job.job_id,
                decision="confirmed",
                rationale="Foreign attempt",
                session_token=self.tok_b,
            )
        )

        # 2. Engineer confirms finding -> validates local experience case v1.0
        rev1 = self.app.submit_investigation_review(
            job_id=job.job_id,
            decision="confirmed",
            rationale="Confirmed cooling intake blocked during inspection.",
            session_token=self.tok_eng_a,
            fault_signature="Blocked inlet caused housing overheating temperature rise",
        )
        self.assertIsNotNone(rev1)
        self.assertEqual(rev1.decision, "confirmed")
        self.assertEqual(rev1.final_cause, "overheating")
        self.assertEqual(rev1.promoted_local_case_version, "1.0")

        # Validated experience is retrievable for a LATER distinct incident, NOT same incident
        self.assertEqual(
            [
                c.case.case_id
                for c in self.app.search_local_knowledge(
                    self.machine_a,
                    symptoms=("overheating", "temperature"),
                    target_incident_id=job.job_id,
                    session_token=self.tok_eng_a,
                ).local_cases
            ],
            [],
        )
        later_cases = self.app.search_local_knowledge(
            self.machine_a2,
            symptoms=("overheating", "temperature"),
            target_incident_id="job-future-distinct",
            session_token=self.tok_eng_a,
        ).local_cases
        self.assertEqual(len(later_cases), 1)
        self.assertEqual(later_cases[0].case.confirmed_cause, "overheating")

        # 3. Record intervention outcome -> creates validated v2.0 with intervention & outcome
        outcome1 = self.app.record_intervention_outcome(
            job_id=job.job_id,
            intervention_taken="Cleared stator shroud intake screen and restarted fan",
            observed_result="Temperature stabilized at 63.1 C for 30 minutes",
            resolved_fault=True,
            session_token=self.tok_eng_a,
        )
        self.assertIsNotNone(outcome1)
        review_view = self.app.get_investigation_explanation(
            job.job_id, session_token=self.tok_eng_a
        )["human_review"]
        self.assertEqual(review_view["validated_local_case_id"], rev1.promoted_local_case_id)
        self.assertEqual(review_view["validated_local_case_version"], "2.0")
        self.assertEqual(review_view["reviews"][0]["promoted_local_case_version"], "1.0")
        later_after_out = self.app.search_local_knowledge(
            self.machine_a2,
            symptoms=("overheating", "temperature"),
            target_incident_id="job-future-distinct",
            session_token=self.tok_eng_a,
        ).local_cases
        self.assertEqual(later_after_out[0].case.version, "2.0")
        self.assertIn("stator shroud", later_after_out[0].case.intervention)

        # 4. Follow-up review: engineer corrects diagnosis to mechanical_overload -> creates v3.0
        rev2 = self.app.submit_investigation_review(
            job_id=job.job_id,
            decision="corrected",
            corrected_cause="mechanical_overload",
            rationale="Torque log showed shaft coupling drag caused the thermal rise.",
            session_token=self.tok_eng_a,
            fault_signature="Overheating secondary to shaft mechanical overload",
        )
        self.assertEqual(rev2.decision, "corrected")
        self.assertEqual(rev2.final_cause, "mechanical_overload")
        self.assertEqual(rev2.promoted_local_case_version, "3.0")

        # 5. Follow-up review: marks another job unresolved -> excluded from local retrieval!
        job_unres = self._create_hot_job("unres", start_sec_base=20)
        self.app.create_investigation_worker().run_next(job_id=job_unres.job_id)
        rev_unres = self.app.submit_investigation_review(
            job_id=job_unres.job_id,
            decision="unresolved",
            rationale="Thermocouple detached mid-run; root cause unconfirmed.",
            session_token=self.tok_eng_a,
        )
        self.assertEqual(rev_unres.decision, "unresolved")
        self.assertIsNone(rev_unres.final_cause)
        self.assertIsNone(rev_unres.promoted_local_case_id)

        all_later_cases = self.app.search_local_knowledge(
            self.machine_a2,
            symptoms=("overheating", "mechanical_overload", "temperature"),
            target_incident_id="job-future-distinct-2",
            session_token=self.tok_eng_a,
        ).local_cases
        # Unresolved job never entered local retrieval; only job's v3.0 validated case exists
        self.assertEqual([(c.case.source_incident_id, c.case.confirmed_cause) for c in all_later_cases], [(job.job_id, "mechanical_overload")])

        # 6. Original AI finding and full review history remain completely intact
        expl = self.app.get_investigation_explanation(job.job_id, session_token=self.tok_eng_a)
        self.assertEqual(expl["original_finding"]["leading_cause"], orig_diag.leading_cause)
        self.assertEqual([r["decision"] for r in expl["human_review"]["reviews"]], ["confirmed", "corrected"])
        self.assertEqual(len(expl["human_review"]["outcomes"]), 1)

        # 7. Fault findings & reviews never modify healthy baseline
        active_base = self.app.get_active_baseline(self.machine_a, "nominal", session_token=self.tok_admin_a)
        self.assertEqual(active_base.baseline_id, "BASE-07")
        self.assertEqual(active_base.version, "1.0.0")

    def test_http_investigation_review_and_evidence_endpoints(self) -> None:
        """HTTP adapter serves explanations, enforces RBAC/tenant isolation, and sets no-store."""
        job = self._create_hot_job("http-07", start_sec_base=0)
        self.app.create_investigation_worker().run_next(job_id=job.job_id)

        headers_eng = {"Authorization": f"Bearer {self.tok_eng_a}"}
        headers_admin = {"Authorization": f"Bearer {self.tok_admin_a}"}
        headers_foreign = {"Authorization": f"Bearer {self.tok_b}"}

        # 1. GET machine investigations & GET explanation detail
        r_list = self.http.handle("GET", f"/v1/machines/{self.machine_a}/investigations", headers=headers_eng)
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(r_list.headers.get("Cache-Control"), "no-store")
        self.assertEqual(len(r_list.json()["investigations"]), 1)

        r_detail = self.http.handle("GET", f"/v1/investigations/{job.job_id}", headers=headers_eng)
        self.assertEqual(r_detail.status_code, 200)
        self.assertEqual(r_detail.json()["original_finding"]["leading_cause"], "overheating")

        # 2. Foreign access gets masked 404
        r_for = self.http.handle("GET", f"/v1/investigations/{job.job_id}", headers=headers_foreign)
        self.assertEqual(r_for.status_code, 404)

        # 3. Admin lacking engineer cap gets 403 on POST review; engineer succeeds with 201
        review_body = json.dumps({"decision": "confirmed", "rationale": "Verified in lab"}).encode("utf-8")
        r_adm_rev = self.http.handle(
            "POST", f"/v1/investigations/{job.job_id}/reviews", headers=headers_admin, body=review_body
        )
        self.assertEqual(r_adm_rev.status_code, 403)

        r_eng_rev = self.http.handle(
            "POST", f"/v1/investigations/{job.job_id}/reviews", headers=headers_eng, body=review_body
        )
        self.assertEqual(r_eng_rev.status_code, 201)
        self.assertEqual(r_eng_rev.json()["review"]["decision"], "confirmed")

        # 4. POST outcome succeeds with 201
        out_body = json.dumps({
            "intervention_taken": "Cleaned cooling grille",
            "observed_result": "Normalized temperature",
            "resolved_fault": True,
        }).encode("utf-8")
        r_eng_out = self.http.handle(
            "POST", f"/v1/investigations/{job.job_id}/outcomes", headers=headers_eng, body=out_body
        )
        self.assertEqual(r_eng_out.status_code, 201)
        self.assertEqual(len(r_eng_out.json()["investigation"]["human_review"]["outcomes"]), 1)

        # 5. Evidence resolution endpoint honors tenant boundary
        r_ev_ok = self.http.handle("GET", "/v1/evidence/doc:rev-07-1:pas-07-1", headers=headers_eng)
        self.assertEqual(r_ev_ok.status_code, 200)
        r_ev_for = self.http.handle("GET", "/v1/evidence/doc:rev-07-1:pas-07-1", headers=headers_foreign)
        self.assertEqual(r_ev_for.status_code, 404)


if __name__ == "__main__":
    unittest.main()
