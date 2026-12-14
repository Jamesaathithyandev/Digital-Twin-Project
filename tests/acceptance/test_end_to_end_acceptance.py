"""Stage 12 Clean-Setup End-to-End Release Acceptance Test (VT-01..VT-13).

Runs from a clean PostgreSQL schema reset -> ordered migrations 001..007 -> HTTP telemetry replay ->
anomaly detection -> investigation -> System C cited finding -> engineer confirm/correct/outcome ->
minimized knowledge exchange publish & withdrawal -> paired D1/D2 common-pool comparison ->
full process restart persistence check.
"""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timedelta, timezone

import psycopg

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.config import load_database_config
from digital_twin.app.db import PostgresDatabase
from digital_twin.app.migrations import apply_migrations
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.simulation.overheating import (
    OverheatingScenarioConfig,
    OverheatingScenarioGenerator,
)


def _reset_test_schema(dsn: str) -> None:
    if "_test" not in dsn:
        raise RuntimeError(f"Refusing to reset non-test database: {dsn}")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")


class TestEndToEndReleaseAcceptance(unittest.TestCase):
    """Full-stack clean-setup acceptance rehearsal over PostgreSQL 18.6 & HTTP adapter."""

    def test_clean_setup_full_lifecycle_and_restart_persistence(self) -> None:
        cfg = load_database_config(use_test_db=True)
        _reset_test_schema(cfg.database_url)
        db = PostgresDatabase(cfg.database_url)
        try:
            applied = apply_migrations(db)
            self.assertGreaterEqual(len(applied), 9)
            self.assertIn("009_manual_applicability.sql", applied)
        finally:
            db.close()

        clock_dt = datetime(2026, 12, 13, 18, 0, 0, tzinfo=timezone.utc)
        app = DigitalTwinApp.from_database_url(cfg.database_url, clock=lambda: clock_dt)
        http = DigitalTwinHttpApp(app)
        try:
            # 1. Organizations, roles, and RBAC separation
            app.register_organization("org_alpha", "Alpha Mfg")
            app.register_organization("org_beta", "Beta Precision")
            app.register_organization("org_aggr", "Aggr Plant")

            app.register_user("eng-a", "enga@alpha.com", "Engineer Alpha", credentials="pw-ea")
            app.register_user("pub-a", "puba@alpha.com", "Publisher Alpha", credentials="pw-pa")
            app.register_user("view-a", "viewa@alpha.com", "Viewer Alpha", credentials="pw-va")
            app.register_user("eng-b", "engb@beta.com", "Engineer Beta", credentials="pw-eb")
            app.register_user("eng-g", "engg@aggr.com", "Engineer Aggr", credentials="pw-eg")

            app.add_user_to_organization("eng-a", "org_alpha", role="maintenance_engineer")
            app.add_user_to_organization("pub-a", "org_alpha", role="organization_admin", capabilities=("engineer", "publisher"))
            app.add_user_to_organization("view-a", "org_alpha", role="member", capabilities=("inspect_machine",))
            app.add_user_to_organization("eng-b", "org_beta", role="organization_admin", capabilities=("engineer", "publisher"))
            app.add_user_to_organization("eng-g", "org_aggr", role="organization_admin", capabilities=("engineer",))

            tok_eng_a = app.sign_in("eng-a", "pw-ea").session_token
            tok_pub_a = app.sign_in("pub-a", "pw-pa").session_token
            tok_view_a = app.sign_in("view-a", "pw-va").session_token
            tok_b = app.sign_in("eng-b", "pw-eb").session_token
            tok_g = app.sign_in("eng-g", "pw-eg").session_token

            # 2. Machines, bindings, approved manual & approved active baseline
            app.register_machine("m-alpha-1", "org_alpha", "Alpha Lathe #1", session_token=tok_pub_a)
            app.bind_source("src-alpha-1", "m-alpha-1", permitted_channels=("rpm", "temperature", "vibration", "current"), credential="cred-alpha", session_token=tok_pub_a)

            app.register_machine("m-beta-1", "org_beta", "Beta Spindle #1", session_token=tok_b)
            app.bind_source("src-beta-1", "m-beta-1", permitted_channels=("vibration", "temperature"), credential="cred-beta", session_token=tok_b)

            app.register_machine("m-aggr-1", "org_aggr", "Aggr Fan #1", session_token=tok_g)
            app.bind_source("src-aggr-1", "m-aggr-1", permitted_channels=("vibration",), credential="cred-aggr", session_token=tok_g)

            train_wins = [
                CandidateWindowRecord(
                    window_id=f"acc-w-{i}",
                    episode_id=f"acc-e-{i}",
                    machine_id="m-alpha-1",
                    operating_regime="nominal",
                    channel="temperature",
                    profile_version="1.0.0",
                    health_status="healthy",
                    review_status="reviewed",
                    summary=TemperatureWindowSummary(
                        status="sufficient",
                        machine_id="m-alpha-1",
                        run_scope=f"acc-train-{i}",
                        channel="temperature",
                        window_bounds=(f"2026-12-10T0{i}:00:00Z", f"2026-12-10T0{i}:00:10Z"),
                        expected_slot_count=10,
                        valid_slot_count=10,
                        coverage=1.0,
                        median_celsius=62.5,
                        selected_readings_count=10,
                    ),
                )
                for i in (1, 2, 3)
            ]
            app.fit_temperature_baseline_candidate(
                windows=train_wins,
                machine_id="m-alpha-1",
                operating_regime="nominal",
                baseline_id="BASE-ACC-1",
                version="1.0.0",
                session_token=tok_pub_a,
                save=True,
            )
            app.review_baseline_candidate("BASE-ACC-1", "1.0.0", decision="approved", rationale="Acceptance baseline", session_token=tok_pub_a)
            app.activate_baseline("BASE-ACC-1", "1.0.0", session_token=tok_pub_a)

            doc = app.register_document_revision("doc-acc", "org_alpha", "Alpha Manual", "1.0", revision_id="rev-acc-1", approve=False, session_token=tok_pub_a)
            app.add_document_passage(
                revision_id=doc.revision_id,
                heading="Thermal Inspection",
                section_locator="§2.1",
                text="Temperature rise above baseline with normal current indicates obstructed cooling louvers.",
                channel_tags=("temperature",),
                passage_id="pas-acc-1",
                session_token=tok_pub_a,
            )
            app.approve_document_revision(doc.revision_id, session_token=tok_pub_a)

            # 3. Agreed replay scenario ingested via HTTP POST /v1/telemetry (live) & replay scope separation
            ep_readings = OverheatingScenarioGenerator(
                OverheatingScenarioConfig(
                    start_time="2026-12-13T17:59:35Z",
                    duration_seconds=25.0,
                    onset_seconds=10.0,
                    temperature_rise=19.0,
                    source_id="src-alpha-1",
                    machine_id="m-alpha-1",
                )
            ).generate()
            for r in ep_readings:
                resp = http.handle(
                    "POST",
                    "/v1/telemetry",
                    headers={"Authorization": "Bearer cred-alpha"},
                    body=json.dumps(
                        {
                            "event_id": r.event_id,
                            "source_id": r.source_id,
                            "machine_id": r.machine_id,
                            "channel": r.channel,
                            "value": r.value,
                            "unit": r.unit,
                            "observed_at": r.observed_at,
                            "run_scope": "live",
                        }
                    ).encode("utf-8"),
                )
                self.assertEqual(resp.status_code, 201)

            # Separate replay observation must not pollute live twin state
            app.ingest_reading("replay-only-1", "src-alpha-1", "temperature", 95.0, "°C", "2026-12-13T17:59:59Z", run_scope="replay-isolated", credential="cred-alpha")
            live_twin = json.loads(http.handle("GET", "/v1/machines/m-alpha-1/twin", headers={"Authorization": f"Bearer {tok_eng_a}"}).body.decode("utf-8"))
            self.assertLess(live_twin["channels"]["temperature"]["value"], 90.0)

            # 4. Anomaly detection -> Investigation -> System C Finding -> Cited Evidence -> Review + Outcome
            score_res = app.score_live_temperature_window(
                machine_id="m-alpha-1",
                start_time="2026-12-13T17:59:50Z",
                end_time="2026-12-13T18:00:00Z",
                cutoff_time="2026-12-13T18:00:05Z",
                session_token=tok_eng_a,
            )
            self.assertEqual(score_res.status, "scored")
            self.assertGreater(score_res.score, 5.0)

            win_a = app.build_evidence_window(
                "m-alpha-1", "2026-12-13T17:59:50Z", "2026-12-13T18:00:00Z", "2026-12-13T18:00:05Z",
                session_token=tok_eng_a, channel="temperature",
            )
            job_a = app.create_investigation_job(
                win_a, session_token=tok_eng_a, idempotency_key="acc-job-alpha-1",
                baseline_id="BASE-ACC-1", baseline_version="1.0.0", variant="C",
            )
            out_a = app.create_investigation_worker(worker_id="acc-worker").run_next(job_id=job_a.job_id)
            self.assertEqual(out_a.status, "completed")

            expl_a = json.loads(http.handle("GET", f"/v1/investigations/{job_a.job_id}", headers={"Authorization": f"Bearer {tok_eng_a}"}).body.decode("utf-8"))
            self.assertEqual(expl_a["original_finding"]["leading_cause"], "overheating")

            # Viewer 403 denied -> Engineer confirms & logs outcome
            resp_403 = http.handle(
                "POST",
                f"/v1/investigations/{job_a.job_id}/reviews",
                headers={"Authorization": f"Bearer {tok_view_a}"},
                body=json.dumps({"decision": "confirmed", "rationale": "Viewer disallowed"}).encode("utf-8"),
            )
            self.assertEqual(resp_403.status_code, 403)

            app.submit_investigation_review(
                job_a.job_id,
                decision="corrected",
                corrected_cause="bearing_degradation",
                rationale="Vibration envelope confirmed inner race defect after teardown.",
                fault_signature="Elevated vibration bearing race defect requiring spectral envelope confirmation",
                session_token=tok_eng_a,
            )
            app.record_intervention_outcome(
                job_a.job_id,
                intervention_taken="Replaced drive-end bearing assembly",
                observed_result="Thermal and vibration normalized",
                resolved_fault=True,
                session_token=tok_eng_a,
            )
            case_id = f"lcase-{job_a.job_id}"

            # 5. Controlled Exchange Publish (Digest-bound) + Cross-tenant D1/D2 Comparison
            prev = app.create_publication_preview(
                case_id,
                audience_scope="all_participants",
                override_critical_features=("bearing_spectral_feature",),
                session_token=tok_pub_a,
            )
            pub = app.approve_and_publish_case(prev.preview_id, expected_digest=prev.preview_digest, session_token=tok_pub_a)
            self.assertEqual(pub.status, "published")

            # Seed identical high-RMS vibration incidents on Beta (with spectral) and Aggr (aggregate only)
            app.configure_machine_context_profile("m-beta-1", available_features=("vibration", "temperature", "bearing_spectral_feature"), operating_regime="nominal")
            app.configure_machine_context_profile("m-aggr-1", available_features=("vibration",), operating_regime="nominal")
            for s in range(5):
                ts = f"2026-12-13T17:59:5{s}Z"
                app.ingest_reading(f"b-acc-t-{s}", "src-beta-1", "temperature", 64.0, "°C", ts, credential="cred-beta")
                app.ingest_reading(f"b-acc-{s}", "src-beta-1", "vibration", 6.8, "m/s²", ts, credential="cred-beta")
                app.ingest_reading(f"g-acc-{s}", "src-aggr-1", "vibration", 6.8, "m/s²", ts, credential="cred-aggr")

            win_b = app.build_evidence_window("m-beta-1", "2026-12-13T17:59:50Z", "2026-12-13T18:00:00Z", "2026-12-13T18:00:05Z", session_token=tok_b, channel="vibration")
            win_g = app.build_evidence_window("m-aggr-1", "2026-12-13T17:59:50Z", "2026-12-13T18:00:00Z", "2026-12-13T18:00:05Z", session_token=tok_g, channel="vibration")
            j_b_d2 = app.create_investigation_job(win_b, session_token=tok_b, variant="D2")
            j_g_d1 = app.create_investigation_job(win_g, session_token=tok_g, variant="D1")
            j_g_d2 = app.create_investigation_job(win_g, session_token=tok_g, variant="D2")
            worker = app.create_investigation_worker()
            while worker.run_next().status != "idle":
                pass

            d_b_d2 = app.get_structured_diagnosis(j_b_d2.job_id, session_token=tok_b)
            d_g_d1 = app.get_structured_diagnosis(j_g_d1.job_id, session_token=tok_g)
            d_g_d2 = app.get_structured_diagnosis(j_g_d2.job_id, session_token=tok_g)
            self.assertEqual(d_b_d2.leading_cause, "bearing_degradation")
            self.assertEqual(d_g_d1.external_assessment["pool_hash"], d_g_d2.external_assessment["pool_hash"])
            self.assertEqual(d_g_d1.leading_cause, "bearing_degradation")
            self.assertEqual(d_g_d2.leading_cause, "rotor_imbalance")
            self.assertIn("measurement_semantics", d_g_d2.external_assessment["decisions"][0]["failed_checks"])

            # Withdraw published case cleanly
            app.withdraw_shared_case(pub.case_id, pub.version, reason="End-to-end withdrawal verification", session_token=tok_pub_a)
            pool_id_b = d_b_d2.external_assessment["pool_id"]
        finally:
            app.close()

        # 6. Full restart persistence verification on fresh app instance
        app2 = DigitalTwinApp.from_database_url(cfg.database_url, clock=lambda: clock_dt)
        try:
            self.assertEqual(app2.get_twin_state("m-alpha-1", session_token=tok_eng_a).channels["temperature"].provenance, "simulated")
            persisted_expl = app2.get_investigation_explanation(job_a.job_id, session_token=tok_eng_a)
            self.assertEqual(persisted_expl["original_finding"]["leading_cause"], "overheating")
            self.assertEqual(persisted_expl["human_review"]["current_decision"], "corrected")
            self.assertEqual(len(persisted_expl["human_review"]["outcomes"]), 1)
            self.assertEqual(app2.resolve_citation(pub.evidence_id, session_token=tok_b).status, "withdrawn")
            self.assertEqual(app2.get_cvfks_decision_trace(pool_id_b, session_token=tok_b)["decisions"][0]["outcome"], "admitted")
        finally:
            app2.close()


if __name__ == "__main__":
    unittest.main()
