"""Focused test suite for Stage 08 Controlled Knowledge Exchange & D1.

Covers Document 006 FR-11..13, FR-17..18, NFR-01, NFR-03, Document 013 §§2-4, and Document 020 VT-07..08.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary


class TestStage08KnowledgeExchange(unittest.TestCase):
    """Verify minimized sharing previews, digest-bound approval, audience controls, withdrawal, and D1."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 15, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)
        self.http = DigitalTwinHttpApp(self.app)

        self.org_a = "org-ex-a"
        self.org_b = "org-ex-b"
        self.org_c = "org-ex-c"
        self.app.register_organization(self.org_a, "Exchange Org A")
        self.app.register_organization(self.org_b, "Exchange Org B")
        self.app.register_organization(self.org_c, "Exchange Org C")

        # Engineer A (no publisher capability) vs Publisher A (has engineer + publisher) vs Foreign B
        self.eng_a = "u-ex-eng-a"
        self.pub_a = "u-ex-pub-a"
        self.eng_b = "u-ex-eng-b"
        self.eng_c = "u-ex-eng-c"
        self.app.register_user(self.eng_a, "enga@ex.com", "Engineer A", credentials="pw-ea")
        self.app.register_user(self.pub_a, "puba@ex.com", "Publisher A", credentials="pw-pa")
        self.app.register_user(self.eng_b, "engb@ex.com", "Engineer B", credentials="pw-eb")
        self.app.register_user(self.eng_c, "engc@ex.com", "Engineer C", credentials="pw-ec")

        self.app.add_user_to_organization(self.eng_a, self.org_a, role="maintenance_engineer")
        self.app.add_user_to_organization(
            self.pub_a, self.org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.add_user_to_organization(
            self.eng_b, self.org_b, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.add_user_to_organization(
            self.eng_c, self.org_c, role="organization_admin", capabilities=("engineer",)
        )

        self.tok_eng_a = self.app.sign_in(self.eng_a, "pw-ea").session_token
        self.tok_pub_a = self.app.sign_in(self.pub_a, "pw-pa").session_token
        self.tok_b = self.app.sign_in(self.eng_b, "pw-eb").session_token
        self.tok_c = self.app.sign_in(self.eng_c, "pw-ec").session_token

        # Setup Org A machine + overheating baseline + investigation -> confirmed local case
        self.m_a = "motor-ex-a1"
        self.app.register_machine(self.m_a, self.org_a, "Org A Motor 1", session_token=self.tok_pub_a)
        self.app.bind_source(
            "src-ex-a1",
            self.m_a,
            permitted_channels=("temperature", "vibration", "current", "rpm"),
            credential="cred-ex-a1",
            session_token=self.tok_pub_a,
        )

        self.m_b = "motor-ex-b1"
        self.app.register_machine(self.m_b, self.org_b, "Org B Motor 1", session_token=self.tok_b)
        self.app.bind_source(
            "src-ex-b1",
            self.m_b,
            permitted_channels=("temperature", "vibration", "current", "rpm"),
            credential="cred-ex-b1",
            session_token=self.tok_b,
        )

        # Promote a validated local case in Org A through genuine investigation + review flow
        for s in range(6):
            self.app.ingest_reading(
                event_id=f"ex-a-hot-{s}",
                source_id="src-ex-a1",
                channel="temperature",
                value=77.0,
                unit="°C",
                observed_at=f"2026-12-13T15:00:0{s}Z",
                credential="cred-ex-a1",
            )
        self.current_time = datetime(2026, 12, 13, 15, 0, 10, tzinfo=timezone.utc)
        win_a = self.app.build_evidence_window(
            self.m_a,
            "2026-12-13T15:00:00Z",
            "2026-12-13T15:00:10Z",
            "2026-12-13T15:00:10Z",
            session_token=self.tok_eng_a,
            channel="temperature",
        )
        job_a = self.app.create_investigation_job(
            win_a,
            session_token=self.tok_eng_a,
            idempotency_key="ex-job-a1",
            variant="C",
            job_id="job-ex-a1",
        )
        self.app.create_investigation_worker().run_next(job_id=job_a.job_id)
        rev = self.app.submit_investigation_review(
            job_id=job_a.job_id,
            decision="confirmed",
            rationale="Confirmed cooling intake dust clog on motor-ex-a1 in org-ex-a.",
            session_token=self.tok_eng_a,
            fault_signature=(
                f"Overheating signature on {self.m_a} in {self.org_a} with private ref obs:src-ex-a1:ex-a-hot-0"
            ),
            replay_family_id="fam-cool-a",
        )
        self.app.record_intervention_outcome(
            job_id=job_a.job_id,
            intervention_taken=f"Cleaned stator intake screen on {self.m_a}",
            observed_result="Housing stabilized at 63.0 C",
            resolved_fault=True,
            session_token=self.tok_eng_a,
        )
        self.local_case_id = rev.promoted_local_case_id

    def test_preview_minimization_digest_binding_rbac_and_idempotency(self) -> None:
        """Allowlist strips tenant/machine IDs, digest binding enforces review, and non-publishers are denied (VT-07)."""
        # 1. Engineer WITHOUT publisher capability gets PermissionError
        with self.assertRaises(PermissionError):
            self.app.create_publication_preview(
                self.local_case_id,
                session_token=self.tok_eng_a,
            )
        # Foreign caller gets masked None
        self.assertIsNone(
            self.app.create_publication_preview(
                self.local_case_id,
                session_token=self.tok_b,
            )
        )

        # 2. Authorized publisher generates preview -> private IDs & internal notes are stripped/redacted
        preview = self.app.create_publication_preview(
            self.local_case_id,
            audience_scope="allowlist",
            allowed_tenant_ids=(self.org_b,),
            internal_notes="Internal shift note: technician John blamed operator",
            reviewer_display="Engineer A",
            session_token=self.tok_pub_a,
        )
        self.assertIsNotNone(preview)
        serialized = json.dumps(preview.payload.to_canonical_dict())
        self.assertNotIn(self.org_a, serialized)
        self.assertNotIn(self.m_a, serialized)
        self.assertNotIn("obs:src-ex-a1", serialized)
        self.assertNotIn("Internal shift note", serialized)
        self.assertIn("excluded:internal_notes", preview.excluded_fields)

        # 3. Digest mismatch rejected cleanly without creating a publication
        with self.assertRaises(ValueError):
            self.app.approve_and_publish_case(
                preview.preview_id,
                expected_digest="0" * 64,
                session_token=self.tok_pub_a,
            )
        self.assertEqual(len(self.app.exchange._repo.list_cases()), 0)

        # 4. Non-publisher cannot approve preview either
        with self.assertRaises(PermissionError):
            self.app.approve_and_publish_case(
                preview.preview_id,
                expected_digest=preview.preview_digest,
                session_token=self.tok_eng_a,
            )

        # 5. Valid digest publishes immutable v1.0; duplicate approval is idempotent
        pub1 = self.app.approve_and_publish_case(
            preview.preview_id,
            expected_digest=preview.preview_digest,
            session_token=self.tok_pub_a,
        )
        pub_dup = self.app.approve_and_publish_case(
            preview.preview_id,
            expected_digest=preview.preview_digest,
            session_token=self.tok_pub_a,
        )
        self.assertEqual((pub1.case_id, pub1.version), (pub_dup.case_id, pub_dup.version))
        self.assertEqual(pub1.version, "1.0")
        self.assertEqual(pub1.status, "published")

        # 6. Audience restriction: Org B can see & resolve it; Org C (not in allowlist) is denied
        self.assertEqual(
            self.app.resolve_citation(pub1.evidence_id, session_token=self.tok_b).status,
            "accessible",
        )
        self.assertEqual(
            self.app.resolve_citation(pub1.evidence_id, session_token=self.tok_c).status,
            "denied",
        )

        # 7. Publishing updated action creates immutable v2.0 & marks v1.0 superseded (permitted historical ref!)
        prev2 = self.app.create_publication_preview(
            self.local_case_id,
            audience_scope="all_participants",
            override_action="Replace clogged cooling shroud gasket and clean intake louvers",
            session_token=self.tok_pub_a,
        )
        pub2 = self.app.approve_and_publish_case(
            prev2.preview_id,
            expected_digest=prev2.preview_digest,
            session_token=self.tok_pub_a,
        )
        self.assertEqual(pub2.version, "2.0")
        self.assertEqual(pub2.supersedes_version, "1.0")
        v1_now = self.app.exchange._repo.get_case_version(pub1.case_id, "1.0")
        self.assertEqual(v1_now.status, "superseded")
        # Superseded v1.0 resolves as 'retired' historical metadata for permitted recipient, denied for Org C
        self.assertEqual(
            self.app.resolve_citation(pub1.evidence_id, session_token=self.tok_b).status,
            "retired",
        )
        self.assertEqual(
            self.app.resolve_citation(pub1.evidence_id, session_token=self.tok_c).status,
            "denied",
        )

    def test_withdrawal_warm_cache_exclusion_and_ordinary_d1_ranking(self) -> None:
        """D1 uses authorized published cases; withdrawal stops use even with stale warm cache (VT-08)."""
        # Publish all_participants overheating case from Org A
        preview = self.app.create_publication_preview(
            self.local_case_id,
            audience_scope="all_participants",
            session_token=self.tok_pub_a,
        )
        pub = self.app.approve_and_publish_case(
            preview.preview_id,
            expected_digest=preview.preview_digest,
            session_token=self.tok_pub_a,
        )

        # Warm the candidate cache on Org B first
        pool_id_1, warm_pool = self.app.exchange.build_authorized_candidate_pool(self.org_b)
        self.assertEqual(len(warm_pool), 1)

        # Org B runs D1 investigation on overheating motor -> cites Org A's published exchange case!
        for s in range(6):
            self.app.ingest_reading(
                event_id=f"ex-b-hot-{s}",
                source_id="src-ex-b1",
                channel="temperature",
                value=78.5,
                unit="°C",
                observed_at=f"2026-12-13T15:01:0{s}Z",
                credential="cred-ex-b1",
            )
        self.current_time = datetime(2026, 12, 13, 15, 1, 10, tzinfo=timezone.utc)
        win_b1 = self.app.build_evidence_window(
            self.m_b,
            "2026-12-13T15:01:00Z",
            "2026-12-13T15:01:10Z",
            "2026-12-13T15:01:10Z",
            session_token=self.tok_b,
            channel="temperature",
        )
        job_d1_active = self.app.create_investigation_job(
            win_b1, session_token=self.tok_b, idempotency_key="d1-active-1", variant="D1"
        )
        self.app.create_investigation_worker().run_next(job_id=job_d1_active.job_id)
        diag_active = self.app.get_structured_diagnosis(job_d1_active.job_id, session_token=self.tok_b)
        self.assertTrue(any(e.source_type == "shared_case" for e in diag_active.evidence_ledger))
        self.assertEqual(diag_active.external_assessment["mode"], "D1_ordinary_exchange")
        self.assertEqual(diag_active.external_assessment["admitted_count"], 1)

        # Withdraw publication while deliberately leaving the exchange warm cache stale (VT-08!)
        wd = self.app.withdraw_shared_case(
            pub.case_id,
            pub.version,
            reason="Superseded by corrected inspection bulletin",
            session_token=self.tok_pub_a,
            leave_warm_cache_stale_for_test=True,
        )
        self.assertEqual(wd.status, "withdrawn")
        self.assertEqual(
            self.app.resolve_citation(pub.evidence_id, session_token=self.tok_b).status,
            "withdrawn",
        )

        # Authoritative revalidation must exclude the withdrawn case despite stale warm cache
        _, pool_after_wd = self.app.exchange.build_authorized_candidate_pool(self.org_b)
        self.assertEqual(len(pool_after_wd), 0)

        job_d1_after = self.app.create_investigation_job(
            win_b1, session_token=self.tok_b, idempotency_key="d1-after-wd", variant="D1"
        )
        self.app.create_investigation_worker().run_next(job_id=job_d1_after.job_id)
        diag_after = self.app.get_structured_diagnosis(job_d1_after.job_id, session_token=self.tok_b)
        self.assertFalse(any(e.source_type == "shared_case" for e in diag_after.evidence_ledger))
        self.assertEqual(diag_after.external_assessment["admitted_count"], 0)

    def test_http_exchange_endpoints_and_security(self) -> None:
        """HTTP exchange adapter enforces publisher RBAC, digest checks, withdrawal, and no-store."""
        resp_local = self.http.handle(
            "GET", "/v1/local-cases", headers={"Authorization": f"Bearer {self.tok_pub_a}"}
        )
        self.assertEqual(resp_local.status_code, 200)
        self.assertEqual(resp_local.headers.get("Cache-Control"), "no-store")
        local_items = json.loads(resp_local.body.decode("utf-8"))["local_cases"]
        self.assertEqual(len(local_items), 1)

        # Non-publisher gets 403
        resp_403 = self.http.handle(
            "POST",
            f"/v1/cases/{self.local_case_id}/publication-previews",
            headers={"Authorization": f"Bearer {self.tok_eng_a}"},
            body=json.dumps({"audience_scope": "all_participants"}).encode("utf-8"),
        )
        self.assertEqual(resp_403.status_code, 403)

        # Publisher generates preview via HTTP
        resp_prev = self.http.handle(
            "POST",
            f"/v1/cases/{self.local_case_id}/publication-previews",
            headers={"Authorization": f"Bearer {self.tok_pub_a}"},
            body=json.dumps({"audience_scope": "all_participants"}).encode("utf-8"),
        )
        self.assertEqual(resp_prev.status_code, 201)
        prev = json.loads(resp_prev.body.decode("utf-8"))["preview"]

        # Approve with wrong digest -> 400
        resp_bad = self.http.handle(
            "POST",
            f"/v1/cases/{self.local_case_id}/publications",
            headers={"Authorization": f"Bearer {self.tok_pub_a}"},
            body=json.dumps({"preview_id": prev["preview_id"], "preview_digest": "bad"}).encode("utf-8"),
        )
        self.assertEqual(resp_bad.status_code, 400)

        # Approve with exact digest -> 201
        resp_pub = self.http.handle(
            "POST",
            f"/v1/cases/{self.local_case_id}/publications",
            headers={"Authorization": f"Bearer {self.tok_pub_a}"},
            body=json.dumps(
                {"preview_id": prev["preview_id"], "preview_digest": prev["preview_digest"]}
            ).encode("utf-8"),
        )
        self.assertEqual(resp_pub.status_code, 201)
        pub = json.loads(resp_pub.body.decode("utf-8"))["publication"]

        # Withdraw via HTTP -> 200
        resp_wd = self.http.handle(
            "POST",
            f"/v1/publications/{pub['case_id']}/withdrawals",
            headers={"Authorization": f"Bearer {self.tok_pub_a}"},
            body=json.dumps({"version": pub["version"], "reason": "Retracted via HTTP"}).encode("utf-8"),
        )
        self.assertEqual(resp_wd.status_code, 200)
        self.assertEqual(json.loads(resp_wd.body.decode("utf-8"))["publication"]["status"], "withdrawn")


if __name__ == "__main__":
    unittest.main()
