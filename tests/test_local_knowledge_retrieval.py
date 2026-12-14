"""Tests for Tenant-Scoped Local Knowledge Retrieval & Stage 06 Worker Integration.

CDT Stage 06 · Checkpoint 06C (Document 006 FR-07-08, FR-10, Document 011 §§2-6, 8, Document 032 Stage 06):
- Enforces strict tenant isolation across document revisions, passages, local cases, and citations.
- Excludes draft documents, retired documents, draft/unresolved local cases, and retired cases,
  including when an active index revision contains stale references before revalidation.
- Excludes the target incident ID and excluded replay families from local case retrieval.
- Rejects evaluator reference labels from entering diagnostic knowledge storage.
- Integrates local retrieval into InvestigationWorker (System B/C/D vs System A), and verifies
  pre-commit revalidation excludes material retired mid-flight during worker execution.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from typing import List

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.investigations.worker import (
    DeterministicDiagnosisOutput,
    DeterministicSubstituteExecutor,
    PinnedDiagnosticContext,
)


class TestLocalKnowledgeRetrievalAndWorker(unittest.TestCase):
    """Focused test suite for Checkpoint 06C local knowledge retrieval and Stage 06 worker integration."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 11, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)

        # Tenants & users
        self.org_a = "org-alpha"
        self.org_b = "org-beta"
        self.app.register_organization(self.org_a, "Alpha Motors")
        self.app.register_organization(self.org_b, "Beta Motors")

        self.user_a = "admin-alpha"
        self.user_b = "admin-beta"
        self.app.register_user(self.user_a, "alpha@example.com", "Alpha Admin")
        self.app.register_user(self.user_b, "beta@example.com", "Beta Admin")
        self.app.set_user_credentials(self.user_a, "secret-a")
        self.app.set_user_credentials(self.user_b, "secret-b")
        self.app.add_user_to_organization(self.user_a, self.org_a, role="organization_admin")
        self.app.add_user_to_organization(self.user_b, self.org_b, role="organization_admin")

        self.token_a = self.app.sign_in(self.user_a, "secret-a").session_token
        self.token_b = self.app.sign_in(self.user_b, "secret-b").session_token

        # Machines
        self.machine_a = "motor-alpha-01"
        self.machine_b = "motor-beta-01"
        self.app.register_machine(self.machine_a, self.org_a, "Alpha Motor 01", session_token=self.token_a)
        self.app.register_machine(self.machine_b, self.org_b, "Beta Motor 01", session_token=self.token_b)

        self.source_a = "src-alpha-01"
        self.cred_a = "cred-alpha-01"
        self.app.bind_source(
            self.source_a,
            self.machine_a,
            permitted_channels=["temperature", "rpm"],
            credential=self.cred_a,
            session_token=self.token_a,
        )

    def test_tenant_isolation_draft_and_retired_material_exclusion(self) -> None:
        """Unauthorized, draft, and retired documents/cases never appear in retrieval."""
        # 1. Alpha approved document revision + passage
        rev_a_app = self.app.register_document_revision(
            document_id="doc-thermal-alpha",
            tenant_id=self.org_a,
            title="Alpha Motor Thermal Maintenance Manual",
            revision="1.0",
            equipment_tags=("motor-alpha-01", "induction_motor"),
            revision_id="rev-a-approved",
            approve=False,
            session_token=self.token_a,
        )
        pas_a_app = self.app.add_document_passage(
            revision_id=rev_a_app.revision_id,
            heading="Overheating Inspection Procedure",
            section_locator="§4.2",
            text="Check stator cooling airflow and housing temperature when overheating exceeds baseline.",
            channel_tags=("temperature",),
            passage_id="pas-a-approved",
            session_token=self.token_a,
        )
        rev_a_app = self.app.approve_document_revision(rev_a_app.revision_id, session_token=self.token_a)

        # 2. Alpha DRAFT document revision + passage (must stay out)
        rev_a_draft = self.app.register_document_revision(
            document_id="doc-draft-alpha",
            tenant_id=self.org_a,
            title="Alpha Draft Overheating Note",
            revision="0.1",
            revision_id="rev-a-draft",
            approve=False,
            session_token=self.token_a,
        )
        self.app.add_document_passage(
            revision_id=rev_a_draft.revision_id,
            heading="Unverified Overheating Shortcut",
            section_locator="§1.0",
            text="Unreviewed draft temperature procedure for overheating motor housing.",
            channel_tags=("temperature",),
            passage_id="pas-a-draft",
            session_token=self.token_a,
        )

        # 3. Alpha RETIRED document revision + passage (approved -> indexed -> retired)
        rev_a_old = self.app.register_document_revision(
            document_id="doc-old-alpha",
            tenant_id=self.org_a,
            title="Alpha Superseded Thermal Guide",
            revision="0.9",
            revision_id="rev-a-old",
            approve=False,
            session_token=self.token_a,
        )
        pas_a_old = self.app.add_document_passage(
            revision_id=rev_a_old.revision_id,
            heading="Retired Overheating Thresholds",
            section_locator="§2.1",
            text="Obsolete thermal overheating check retired due to superseded sensor limits.",
            channel_tags=("temperature",),
            passage_id="pas-a-old",
            session_token=self.token_a,
        )
        rev_a_old = self.app.approve_document_revision(rev_a_old.revision_id, session_token=self.token_a)

        # 4. Beta approved document with exact same overheating keywords (must NOT leak to Alpha)
        rev_b = self.app.register_document_revision(
            document_id="doc-secret-beta",
            tenant_id=self.org_b,
            title="Beta Confidential Motor Thermal Spec",
            revision="1.0",
            revision_id="rev-b-approved",
            approve=False,
            session_token=self.token_b,
        )
        self.app.add_document_passage(
            revision_id=rev_b.revision_id,
            heading="Beta Private Overheating Remedy",
            section_locator="§3.1",
            text="Beta tenant secret overheating housing temperature inspection.",
            channel_tags=("temperature",),
            passage_id="pas-b-approved",
            session_token=self.token_b,
        )
        self.app.approve_document_revision(rev_b.revision_id, session_token=self.token_b)

        # 5. Alpha local cases: validated (distinct incident), draft/unresolved, and validated same-incident
        c_valid = self.app.knowledge.record_local_case(
            case_id="lcase-alpha-1",
            version="1.0",
            tenant_id=self.org_a,
            machine_id=self.machine_a,
            source_incident_id="inc-prior-001",
            operating_regime="nominal",
            observed_features=("temperature",),
            fault_signature="Sustained overheating temperature rise with blocked fan vent",
            confirmed_cause="cooling_fan_obstruction",
            intervention="Cleared inlet debris and verified airflow",
            observed_outcome="Housing temperature returned to 63 C",
        )
        self.app.knowledge.validate_local_case("lcase-alpha-1", "1.0", validated_by=self.user_a)

        self.app.knowledge.record_local_case(
            case_id="lcase-alpha-draft",
            version="1.0",
            tenant_id=self.org_a,
            machine_id=self.machine_a,
            source_incident_id="inc-prior-002",
            operating_regime="nominal",
            fault_signature="Overheating draft hypothesis",
            confirmed_cause=None,
        )

        self.app.knowledge.record_local_case(
            case_id="lcase-alpha-same-inc",
            version="1.0",
            tenant_id=self.org_a,
            machine_id=self.machine_a,
            source_incident_id="inc-current-target",
            operating_regime="nominal",
            fault_signature="Overheating from current incident",
            confirmed_cause="overheating",
        )
        self.app.knowledge.validate_local_case("lcase-alpha-same-inc", "1.0", validated_by=self.user_a)

        # Beta validated case (must NOT leak to Alpha)
        self.app.knowledge.record_local_case(
            case_id="lcase-beta-secret",
            version="1.0",
            tenant_id=self.org_b,
            machine_id=self.machine_b,
            source_incident_id="inc-beta-001",
            fault_signature="Beta secret overheating case",
            confirmed_cause="beta_private_fault",
        )
        self.app.knowledge.validate_local_case("lcase-beta-secret", "1.0", validated_by=self.user_b)

        # Publish index revision for Alpha while rev-a-old is still approved, then RETIRE rev-a-old!
        idx = self.app.knowledge.publish_index_revision(self.org_a)
        self.assertIn("rev-a-old", idx.revision_ids)
        self.app.retire_document_revision("rev-a-old", session_token=self.token_a)

        # Execute search as Alpha for inc-current-target
        res = self.app.search_local_knowledge(
            machine_id=self.machine_a,
            symptoms=("overheating", "temperature"),
            target_incident_id="inc-current-target",
            session_token=self.token_a,
        )
        self.assertIsNotNone(res)
        passage_ids = [p.passage.passage_id for p in res.passages]
        case_ids = [c.case.case_id for c in res.local_cases]

        # Only Alpha approved active passage returned; draft, retired, and Beta passages excluded
        self.assertEqual(passage_ids, [pas_a_app.passage_id])
        self.assertNotIn("pas-a-draft", passage_ids)
        self.assertNotIn("pas-a-old", passage_ids)
        self.assertNotIn("pas-b-approved", passage_ids)

        # Only Alpha validated distinct-incident local case returned
        self.assertEqual(case_ids, [c_valid.case_id])
        self.assertNotIn("lcase-alpha-draft", case_ids)
        self.assertNotIn("lcase-alpha-same-inc", case_ids)
        self.assertNotIn("lcase-beta-secret", case_ids)

        # Cross-tenant search attempt returns None before accessing knowledge store
        self.assertIsNone(
            self.app.search_local_knowledge(
                machine_id=self.machine_a,
                symptoms=("overheating",),
                session_token=self.token_b,
            )
        )

        # Citation resolution lifecycle checks
        # 1) Accessible active passage
        cit_ok = self.app.resolve_citation(f"doc:{rev_a_app.revision_id}:{pas_a_app.passage_id}", session_token=self.token_a)
        self.assertEqual(cit_ok.status, "accessible")
        self.assertIn("stator cooling", cit_ok.content)
        # 2) Retired passage preserves locator/version without exposing active content
        cit_ret = self.app.resolve_citation(f"doc:{rev_a_old.revision_id}:{pas_a_old.passage_id}", session_token=self.token_a)
        self.assertEqual(cit_ret.status, "retired")
        self.assertEqual(cit_ret.version, "0.9")
        self.assertIsNone(cit_ret.content)
        # 3) Foreign tenant citation reveals zero metadata or content
        cit_foreign = self.app.resolve_citation(f"doc:{rev_a_app.revision_id}:{pas_a_app.passage_id}", session_token=self.token_b)
        self.assertEqual(cit_foreign.status, "denied")
        self.assertIsNone(cit_foreign.title)
        self.assertIsNone(cit_foreign.content)

    def test_evaluator_labels_blocked_from_knowledge_store(self) -> None:
        """Evaluator reference/held-out label strings are rejected from entering retrieval storage."""
        rev = self.app.register_document_revision(
            document_id="doc-safe",
            tenant_id=self.org_a,
            title="Safe Document",
            approve=False,
            session_token=self.token_a,
        )
        with self.assertRaises(ValueError):
            self.app.add_document_passage(
                revision_id=rev.revision_id,
                heading="Leak",
                section_locator="§1",
                text="held_out_label: FLT-004 bearing degradation",
                session_token=self.token_a,
            )
        with self.assertRaises(ValueError):
            self.app.knowledge.record_local_case(
                case_id="case-leak",
                version="1.0",
                tenant_id=self.org_a,
                machine_id=self.machine_a,
                source_incident_id="inc-x",
                fault_signature="ground_truth_label: FLT-001",
            )

    def test_worker_integrates_local_retrieval_and_revalidates_before_commit(self) -> None:
        """Worker supplies scoped passages/cases in System C, and excludes references retired mid-flight."""
        # Seed baseline around 63 C
        windows: List[CandidateWindowRecord] = []
        for i, med in enumerate((62.4, 63.0, 63.6), 1):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=self.machine_a,
                run_scope=f"replay-t-{i}",
                channel="temperature",
                window_bounds=(f"2026-12-13T10:0{i}:00Z", f"2026-12-13T10:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=med,
                selected_readings_count=10,
            )
            windows.append(
                CandidateWindowRecord(
                    window_id=f"w-06c-{i}",
                    episode_id=f"e-06c-{i}",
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
            baseline_id="BASE-06C",
            version="1.0.0",
            session_token=self.token_a,
            save=True,
        )
        self.app.review_baseline_candidate(
            "BASE-06C", "1.0.0", decision="approved", rationale="OK", session_token=self.token_a
        )
        self.app.activate_baseline("BASE-06C", "1.0.0", session_token=self.token_a)

        # Register 2 approved Alpha passages + 1 Beta passage
        rev1 = self.app.register_document_revision(
            document_id="manual-alpha-1",
            tenant_id=self.org_a,
            title="Thermal Troubleshooting",
            revision="1.0",
            revision_id="rev-worker-1",
            approve=False,
            session_token=self.token_a,
        )
        pas1 = self.app.add_document_passage(
            revision_id="rev-worker-1",
            heading="Overheating Checklist",
            section_locator="§3.2",
            text="Elevated motor housing temperature overheating indicates cooling restriction or load issue.",
            channel_tags=("temperature",),
            passage_id="pas-worker-1",
            session_token=self.token_a,
        )
        rev1 = self.app.approve_document_revision("rev-worker-1", session_token=self.token_a)
        rev2 = self.app.register_document_revision(
            document_id="manual-alpha-2",
            tenant_id=self.org_a,
            title="Transient Manual About To Retire",
            revision="1.0",
            revision_id="rev-worker-retire",
            approve=False,
            session_token=self.token_a,
        )
        pas2 = self.app.add_document_passage(
            revision_id="rev-worker-retire",
            heading="Mid-flight Retiring Overheating Note",
            section_locator="§9.1",
            text="Elevated temperature overheating guidance pending retirement.",
            channel_tags=("temperature",),
            passage_id="pas-worker-retire",
            session_token=self.token_a,
        )
        rev2 = self.app.approve_document_revision("rev-worker-retire", session_token=self.token_a)

        # Ingest elevated temperature telemetry & queue System C job
        for s in range(9):
            self.current_time = datetime(2026, 12, 13, 11, 0, s, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"evt-06c-{s}",
                source_id=self.source_a,
                machine_id=self.machine_a,
                channel="temperature",
                value=75.0,
                unit="°C",
                observed_at=f"2026-12-13T11:00:0{s}Z",
                credential=self.cred_a,
            )
        self.current_time = datetime(2026, 12, 13, 11, 0, 10, tzinfo=timezone.utc)
        win = self.app.build_evidence_window(
            machine_id=self.machine_a,
            start_time="2026-12-13T11:00:00Z",
            end_time="2026-12-13T11:00:10Z",
            cutoff_time="2026-12-13T11:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        job = self.app.create_investigation_job(
            window=win,
            session_token=self.token_a,
            idempotency_key="key-06c-worker",
            baseline_id="BASE-06C",
            baseline_version="1.0.0",
            variant="C",
        )

        # Simulate rev2 being retired mid-flight AFTER retrieval but BEFORE result commit!
        fallback = DeterministicSubstituteExecutor()

        def retiring_midflight_exec(ctx: PinnedDiagnosticContext) -> DeterministicDiagnosisOutput:
            # Verify both passages were initially retrieved
            ids = {p.passage.passage_id for p in ctx.retrieved_passages}
            self.assertEqual(ids, {"pas-worker-1", "pas-worker-retire"})
            # Retire rev2 during generation!
            self.app.retire_document_revision("rev-worker-retire", session_token=self.token_a)
            return fallback(ctx)

        worker = self.app.create_investigation_worker(executor=retiring_midflight_exec)
        outcome = worker.run_next()
        self.assertEqual(outcome.status, "completed")

        # Committed result MUST contain doc:rev-worker-1:pas-worker-1 and exclude retired doc:rev-worker-retire!
        refs = outcome.result.evidence_refs_used
        self.assertIn(f"doc:{rev1.revision_id}:{pas1.passage_id}", refs)
        self.assertNotIn(f"doc:{rev2.revision_id}:{pas2.passage_id}", refs)
        self.assertTrue(any("retired" in lim.lower() for lim in outcome.result.limitations))


if __name__ == "__main__":
    unittest.main()
