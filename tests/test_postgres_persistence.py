"""PostgreSQL Persistence Verification Suite.

Closes the open PostgreSQL persistence gap tracked in STATUS.md:
- Verifies clean database initialization and repeatable/idempotent ordered migrations.
- Verifies full restart retention across independent application instances for all Stage 01-06 records.
- Verifies secrets hygiene: user passwords, session tokens, and source credentials are never stored in plaintext.
- Verifies tenant isolation enforced through PostgreSQL repositories.
- Verifies real concurrent worker job claiming (SELECT ... FOR UPDATE SKIP LOCKED) without double execution.
- Verifies real concurrent idempotency creation races on PostgreSQL UNIQUE (tenant_id, idempotency_key).
- Verifies atomic multi-record transactions and full rollback on failure (ingest+twin, bind+credential).
"""

from __future__ import annotations

import concurrent.futures
import unittest
from datetime import datetime, timezone
from typing import List

import psycopg

from digital_twin.app.config import load_database_config
from digital_twin.app.db import PostgresDatabase
from digital_twin.app.migrations import apply_migrations, list_applied_migrations
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.assets.service import FactoryZone


def _reset_test_schema(dsn: str) -> None:
    """Reset public schema on the dedicated local test database ONLY."""
    if "_test" not in dsn:
        raise RuntimeError(f"Refusing to reset non-test database: {dsn}")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")


class TestPostgresPersistence(unittest.TestCase):
    """Real PostgreSQL 18 integration tests using dedicated local test DB."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_database_config(use_test_db=True)
        cls.db = PostgresDatabase(cls.cfg.database_url)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "db") and cls.db is not None:
            cls.db.close()

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        _reset_test_schema(self.cfg.database_url)
        applied = apply_migrations(self.db)
        self.assertGreaterEqual(len(applied), 4)
        self.app = DigitalTwinApp.from_database_url(
            self.cfg.database_url, clock=lambda: self.current_time
        )

    def tearDown(self) -> None:
        if hasattr(self, "app") and self.app is not None:
            self.app.close()

    def _seed_baseline(
        self,
        app: DigitalTwinApp,
        machine_id: str,
        baseline_id: str,
        version: str,
        token: str,
        profile_version: str = "1.0.0",
        activate: bool = True,
    ) -> None:
        windows: List[CandidateWindowRecord] = []
        for i, med in enumerate((62.5, 63.0, 63.5), 1):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=machine_id,
                run_scope=f"replay-pg-{version}-{i}",
                channel="temperature",
                window_bounds=(f"2026-12-13T11:0{i}:00Z", f"2026-12-13T11:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=med,
                selected_readings_count=10,
            )
            windows.append(
                CandidateWindowRecord(
                    window_id=f"w-pg-{version}-{i}",
                    episode_id=f"e-pg-{version}-{i}",
                    machine_id=machine_id,
                    operating_regime="nominal",
                    channel="temperature",
                    profile_version=profile_version,
                    health_status="healthy",
                    review_status="reviewed",
                    summary=summary,
                )
            )
        app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=machine_id,
            operating_regime="nominal",
            channel="temperature",
            profile_version=profile_version,
            baseline_id=baseline_id,
            version=version,
            session_token=token,
            save=True,
        )
        app.review_baseline_candidate(
            baseline_id=baseline_id,
            version=version,
            decision="approved",
            rationale=f"Approved {baseline_id} v{version}",
            session_token=token,
        )
        if activate:
            app.activate_baseline(baseline_id, version, session_token=token)

    def test_repeatable_migrations_and_in_memory_adapters_remain_test_only(self) -> None:
        """Applying migrations twice is idempotent; Postgres app uses zero TestOnlyInMemory* repos."""
        self.assertEqual(apply_migrations(self.db), [])
        applied = list_applied_migrations(self.db)
        self.assertIn("001_identity_and_assets.sql", applied)
        self.assertIn("002_telemetry_and_twins.sql", applied)
        self.assertIn("003_anomaly_and_baselines.sql", applied)
        self.assertIn("004_investigations_and_knowledge.sql", applied)
        self.assertIn("005_diagnosis_and_case_review.sql", applied)
        self.assertIn("006_knowledge_exchange.sql", applied)
        self.assertIn("007_cvfks_and_evaluation.sql", applied)

        for attr_name, service in (
            ("identity", self.app.identity),
            ("assets", self.app.assets),
            ("telemetry", self.app.telemetry),
            ("twins", self.app.twins),
            ("investigations", self.app.investigations),
            ("knowledge", self.app.knowledge),
            ("diagnosis", self.app.diagnosis),
            ("case_review", self.app.case_review),
            ("exchange", self.app.exchange),
            ("cvfks", self.app.cvfks),
        ):
            repo_cls_name = type(service._repo).__name__
            self.assertNotIn("TestOnly", repo_cls_name, f"{attr_name} unexpectedly uses {repo_cls_name}")
            self.assertTrue(repo_cls_name.startswith("Postgres"))
        self.assertNotIn("TestOnly", type(self.app.baselines).__name__)

    def test_restart_retention_secrets_hygiene_and_tenant_isolation(self) -> None:
        """All Stage 01-06 domain data survives full app restart while secrets stay hashed in DB."""
        org_a = "org-pg-alpha"
        org_b = "org-pg-beta"
        self.app.register_organization(org_a, "PG Alpha")
        self.app.register_organization(org_b, "PG Beta")

        self.app.register_user("pg-admin-a", "pga@example.com", "Alpha Admin")
        self.app.register_user("pg-admin-b", "pgb@example.com", "Beta Admin")
        raw_pw_a = "VerySecretPassphrase!987"
        raw_pw_b = "BetaSecretPassphrase!456"
        self.app.set_user_credentials("pg-admin-a", raw_pw_a)
        self.app.set_user_credentials("pg-admin-b", raw_pw_b)
        self.app.add_user_to_organization(
            "pg-admin-a", org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.add_user_to_organization("pg-admin-b", org_b, role="organization_admin")

        sess_a = self.app.sign_in("pg-admin-a", raw_pw_a)
        sess_b = self.app.sign_in("pg-admin-b", raw_pw_b)
        tok_a = sess_a.session_token
        tok_b = sess_b.session_token

        machine_a = "pg-motor-01"
        machine_b = "pg-motor-02"
        self.app.register_machine(machine_a, org_a, "PG Primary Motor", session_token=tok_a)
        self.app.register_machine(machine_b, org_b, "PG Foreign Motor", session_token=tok_b)

        raw_src_cred = "raw-device-secret-token-01"
        self.app.bind_source(
            source_id="pg-src-01",
            machine_id=machine_a,
            permitted_channels=("temperature", "rpm"),
            credential=raw_src_cred,
            session_token=tok_a,
        )

        # Verify raw secrets are NOT stored anywhere in SQL tables
        with self.db.transaction() as conn:
            cred_rows = conn.execute("SELECT credential_hash FROM user_credentials").fetchall()
            sess_rows = conn.execute("SELECT session_token_hash FROM user_sessions").fetchall()
            src_rows = conn.execute("SELECT credential_hash FROM source_credentials").fetchall()
        self.assertTrue(all(raw_pw_a not in r[0] and raw_pw_b not in r[0] for r in cred_rows))
        self.assertTrue(all(tok_a not in r[0] and tok_b not in r[0] for r in sess_rows))
        self.assertTrue(all(raw_src_cred not in r[0] for r in src_rows))

        # Ingest live telemetry (including late older observation) and replay observation
        for s in range(9):
            self.current_time = datetime(2026, 12, 13, 12, 0, s, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"pg-evt-{s}",
                source_id="pg-src-01",
                channel="temperature",
                value=74.0,
                unit="°C",
                observed_at=f"2026-12-13T12:00:0{s}Z",
                credential=raw_src_cred,
            )
        # Replay scope observation (must stay isolated from live twin)
        self.app.ingest_reading(
            event_id="pg-replay-1",
            source_id="pg-src-01",
            channel="temperature",
            value=99.0,
            unit="°C",
            observed_at="2026-12-13T12:00:50Z",
            run_scope="replay-eval-1",
            credential=raw_src_cred,
        )

        # Seed & transition baselines: 1.0.0 active -> retired when 2.0.0 activates
        self._seed_baseline(self.app, machine_a, "BASE-PG", "1.0.0", tok_a, activate=True)
        self._seed_baseline(self.app, machine_a, "BASE-PG", "2.0.0", tok_a, activate=True)

        # Seed local approved knowledge & run job through worker
        rev = self.app.register_document_revision(
            document_id="doc-pg-1",
            tenant_id=org_a,
            title="PG Motor Cooling Manual",
            revision="1.0",
            revision_id="rev-pg-1",
            approve=False,
            session_token=tok_a,
        )
        self.app.add_document_passage(
            revision_id=rev.revision_id,
            heading="Cooling Check",
            section_locator="§1.1",
            text="Overheating motor temperature check against airflow blockage.",
            channel_tags=("temperature",),
            passage_id="pas-pg-1",
            session_token=tok_a,
        )
        self.app.approve_document_revision(rev.revision_id, session_token=tok_a)

        self.current_time = datetime(2026, 12, 13, 12, 0, 10, tzinfo=timezone.utc)
        win = self.app.build_evidence_window(
            machine_id=machine_a,
            start_time="2026-12-13T12:00:00Z",
            end_time="2026-12-13T12:00:10Z",
            cutoff_time="2026-12-13T12:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=tok_a,
        )
        job = self.app.create_investigation_job(
            window=win,
            session_token=tok_a,
            idempotency_key="pg-restart-job-1",
            baseline_id="BASE-PG",
            baseline_version="2.0.0",
            variant="C",
        )
        outcome = self.app.create_investigation_worker(worker_id="pg-w1").run_next()
        self.assertEqual(outcome.status, "completed")
        self.app.submit_investigation_review(
            job_id=job.job_id,
            decision="confirmed",
            rationale="Verified overheating in PG persistence test",
            session_token=tok_a,
        )
        outcome_obj = self.app.record_intervention_outcome(
            job_id=job.job_id,
            intervention_taken="Cleaned motor cooling intake",
            observed_result="Temperature returned to nominal 63 C",
            resolved_fault=True,
            session_token=tok_a,
        )
        prev = self.app.create_publication_preview(
            f"lcase-{job.job_id}",
            audience_scope="all_participants",
            session_token=tok_a,
        )
        pg_pub = self.app.approve_and_publish_case(
            prev.preview_id,
            expected_digest=prev.preview_digest,
            session_token=tok_a,
        )

        # Stage 09: Run D2 on Org B machine against Org A's published case and verify Postgres trace survives restart
        self.app.register_machine("pg-motor-b", org_b, "PG Beta Motor", session_token=tok_b)
        self.app.bind_source(
            "pg-src-b", "pg-motor-b", permitted_channels=("temperature",), credential="cred-pg-b", session_token=tok_b
        )
        for s in range(6):
            self.app.ingest_reading(
                event_id=f"pg-b-{s}",
                source_id="pg-src-b",
                channel="temperature",
                value=77.5,
                unit="°C",
                observed_at=f"2026-12-13T12:00:0{s}Z",
                credential="cred-pg-b",
            )
        win_b_pg = self.app.build_evidence_window(
            "pg-motor-b",
            "2026-12-13T12:00:00Z",
            "2026-12-13T12:00:10Z",
            "2026-12-13T12:00:15Z",
            session_token=tok_b,
            channel="temperature",
        )
        job_d2_pg = self.app.create_investigation_job(win_b_pg, session_token=tok_b, variant="D2")
        self.app.create_investigation_worker().run_next(job_id=job_d2_pg.job_id)
        d2_diag_pre = self.app.get_structured_diagnosis(job_d2_pg.job_id, session_token=tok_b)
        d2_pool_id = d2_diag_pre.external_assessment["pool_id"]

        # === SIMULATE FULL PROCESS RESTART ===
        self.app.close()
        del self.app
        app2 = DigitalTwinApp.from_database_url(
            self.cfg.database_url, clock=lambda: datetime(2026, 12, 13, 12, 0, 11, tzinfo=timezone.utc)
        )
        try:
            # 1. Existing session token resolves; new sign-in works with hashed credentials
            self.assertEqual(app2.resolve_session(tok_a).user_id, "pg-admin-a")
            sess_a2 = app2.sign_in("pg-admin-a", raw_pw_a)
            self.assertEqual(sess_a2.user_id, "pg-admin-a")

            # 2. Tenant isolation survives restart
            self.assertEqual([m.machine_id for m in app2.list_machines(tok_a)], [machine_a])
            self.assertEqual([m.machine_id for m in app2.list_machines(tok_b)], [machine_b, "pg-motor-b"])
            self.assertIsNone(app2.get_twin_state(machine_a, session_token=tok_b))

            # 3. Live & replay twin state survive restart
            live_twin = app2.get_twin_state(machine_a, session_token=tok_a, run_scope="live")
            replay_twin = app2.get_twin_state(machine_a, session_token=tok_a, run_scope="replay-eval-1")
            self.assertEqual(live_twin.channels["temperature"].value, 74.0)
            self.assertEqual(replay_twin.channels["temperature"].value, 99.0)

            # 4. Active and retired baselines + activation history survive restart
            active_b = app2.get_active_baseline(machine_a, "nominal", session_token=tok_a)
            retired_b = app2.get_baseline_version("BASE-PG", "1.0.0", session_token=tok_a)
            self.assertEqual(active_b.version, "2.0.0")
            self.assertEqual(retired_b.status, "retired")

            # 5. Idempotent job, frozen snapshot, attempt history, usable result, and knowledge survive restart
            retried_job = app2.create_investigation_job(
                window=win,
                session_token=tok_a,
                idempotency_key="pg-restart-job-1",
                baseline_id="BASE-PG",
                baseline_version="2.0.0",
                variant="C",
            )
            self.assertEqual(retried_job.job_id, job.job_id)
            self.assertEqual(retried_job.status, "reviewed_confirmed")
            self.assertEqual(retried_job.evidence_snapshot.observations_count, 9)

            persisted_res = app2.get_investigation_result(job.job_id, session_token=tok_a)
            self.assertIsNotNone(persisted_res)
            self.assertEqual(persisted_res.suspected_cause, "overheating")
            self.assertIn("doc:rev-pg-1:pas-pg-1", persisted_res.evidence_refs_used)
            self.assertIsNone(app2.get_investigation_result(job.job_id, session_token=tok_b))
            self.assertEqual(
                app2.resolve_citation("doc:rev-pg-1:pas-pg-1", session_token=tok_b).status,
                "denied",
            )

            # 6. Stage 07 structured diagnosis, review history, intervention outcomes & promoted case survive restart
            persisted_diag = app2.get_structured_diagnosis(job.job_id, session_token=tok_a)
            self.assertIsNotNone(persisted_diag)
            self.assertEqual(persisted_diag.leading_cause, "overheating")
            self.assertIsNone(app2.get_structured_diagnosis(job.job_id, session_token=tok_b))

            expl = app2.get_investigation_explanation(job.job_id, session_token=tok_a)
            self.assertEqual(len(expl["human_review"]["reviews"]), 1)
            self.assertEqual(expl["human_review"]["reviews"][0]["decision"], "confirmed")
            self.assertEqual(len(expl["human_review"]["outcomes"]), 1)
            self.assertTrue(expl["human_review"]["outcomes"][0]["resolved_fault"])
            self.assertIsNone(app2.get_investigation_explanation(job.job_id, session_token=tok_b))

            local_res = app2.search_local_knowledge(
                machine_a,
                symptoms=("overheating", "temperature"),
                target_incident_id="job-future-distinct",
                session_token=tok_a,
            )
            self.assertEqual(len(local_res.local_cases), 1)
            self.assertEqual(local_res.local_cases[0].case.version, "2.0")

            # 7. Stage 08 published shared case & Stage 09 CVFKS decision trace survive restart
            pg_trace = app2.get_cvfks_decision_trace(d2_pool_id, session_token=tok_b)
            self.assertIsNotNone(pg_trace)
            self.assertEqual(pg_trace["decisions"][0]["outcome"], "admitted")
            self.assertIsNone(app2.get_cvfks_decision_trace(d2_pool_id, session_token=tok_a))

            self.assertEqual(
                app2.resolve_citation(pg_pub.evidence_id, session_token=tok_b).status,
                "accessible",
            )
            app2.withdraw_shared_case(
                pg_pub.case_id, pg_pub.version, reason="Post-restart withdrawal test", session_token=tok_a
            )
            self.assertEqual(
                app2.resolve_citation(pg_pub.evidence_id, session_token=tok_b).status,
                "withdrawn",
            )
        finally:
            app2.close()

    def test_concurrent_postgres_worker_claiming_and_idempotency_races(self) -> None:
        """Concurrent worker threads claim distinct jobs without duplicates; idempotency races create 1 job."""
        org_a = "org-race"
        self.app.register_organization(org_a, "Race Org")
        self.app.register_user("u-race", "race@example.com", "Race Admin", credentials="pw")
        self.app.add_user_to_organization("u-race", org_a, role="organization_admin")
        tok = self.app.sign_in("u-race", "pw").session_token
        m_id = "motor-race-01"
        self.app.register_machine(m_id, org_a, "Race Motor", session_token=tok)
        self.app.bind_source("src-race", m_id, permitted_channels=("temperature",), credential="cred-r", session_token=tok)

        for s in range(9):
            self.current_time = datetime(2026, 12, 13, 12, 0, s, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"r-{s}",
                source_id="src-race",
                channel="temperature",
                value=64.0,
                unit="°C",
                observed_at=f"2026-12-13T12:00:0{s}Z",
                credential="cred-r",
            )
        win = self.app.build_evidence_window(
            machine_id=m_id,
            start_time="2026-12-13T12:00:00Z",
            end_time="2026-12-13T12:00:10Z",
            cutoff_time="2026-12-13T12:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=tok,
        )

        # 1. Concurrent idempotent job creation race on SAME key
        def create_raced_job(_idx: int):
            thread_app = DigitalTwinApp.from_database_url(self.cfg.database_url, clock=lambda: self.current_time)
            try:
                return thread_app.create_investigation_job(
                    window=win, session_token=tok, idempotency_key="race-key-01"
                )
            finally:
                thread_app.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            race_jobs = list(pool.map(create_raced_job, range(4)))

        job_ids = {j.job_id for j in race_jobs}
        self.assertEqual(len(job_ids), 1)
        self.assertEqual(len(self.app.investigations.list_jobs(org_a)), 1)

        # Create 3 additional distinct jobs (4 total queued)
        for idx in range(2, 5):
            self.app.create_investigation_job(window=win, session_token=tok, idempotency_key=f"race-key-0{idx}")

        # 2. Concurrent worker claiming across 4 threads (SKIP LOCKED)
        def run_worker_thread(idx: int):
            w_app = DigitalTwinApp.from_database_url(self.cfg.database_url, clock=lambda: self.current_time)
            try:
                worker = w_app.create_investigation_worker(worker_id=f"pg-concurrent-worker-{idx}")
                claimed_jobs = []
                while True:
                    out = worker.run_next(lease_seconds=30.0)
                    if out.status == "idle":
                        break
                    claimed_jobs.append(out.job.job_id)
                return claimed_jobs
            finally:
                w_app.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            per_worker = list(pool.map(run_worker_thread, range(4)))

        all_claimed = [jid for sub in per_worker for jid in sub]
        self.assertEqual(len(all_claimed), 4)
        self.assertEqual(len(set(all_claimed)), 4)

    def test_atomic_multi_record_rollback_on_failure(self) -> None:
        """Multi-table writes roll back completely when any step raises mid-transaction."""
        org_a = "org-atomic"
        self.app.register_organization(org_a, "Atomic Org")
        self.app.register_user("u-atom", "atom@example.com", "Atomic Admin", credentials="pw")
        self.app.add_user_to_organization("u-atom", org_a, role="organization_admin")
        tok = self.app.sign_in("u-atom", "pw").session_token
        m_id = "motor-atom-01"
        self.app.register_machine(m_id, org_a, "Atomic Motor", session_token=tok)
        self.app.bind_source("src-atom", m_id, permitted_channels=("temperature",), credential="cred-atom", session_token=tok)

        # Inject simulated twin projection failure inside ingest_reading
        orig_project = self.app.twins.project_observation

        def failing_project(_obs):
            raise RuntimeError("Simulated crash before twin projection commit")

        self.app.twins.project_observation = failing_project
        try:
            with self.assertRaises(RuntimeError):
                self.app.ingest_reading(
                    event_id="evt-rollback-1",
                    source_id="src-atom",
                    channel="temperature",
                    value=65.0,
                    unit="°C",
                    observed_at="2026-12-13T12:00:00Z",
                    credential="cred-atom",
                )
        finally:
            self.app.twins.project_observation = orig_project

        # Both telemetry_observations AND twin_channel_snapshots must be empty (rolled back atomically!)
        self.assertEqual(len(self.app.telemetry.get_observations()), 0)
        self.assertIsNone(self.app.twins.get_twin_state(m_id, "live"))

        # Inject simulated failure during bind_source credential creation -> source_bindings must roll back!
        orig_reg_cred = self.app.identity.register_source_credential

        def failing_cred(*_args, **_kwargs):
            raise RuntimeError("Simulated credential insert failure")

        self.app.identity.register_source_credential = failing_cred
        try:
            with self.assertRaises(RuntimeError):
                self.app.bind_source(
                    source_id="src-atom-rollback",
                    machine_id=m_id,
                    credential="cred-atom-rollback",
                    session_token=tok,
                )
        finally:
            self.app.identity.register_source_credential = orig_reg_cred

        self.assertIsNone(self.app.assets.get_binding("src-atom-rollback"))

    def test_factory_floor_and_history_retention_across_restarts(self) -> None:
        """Verify migration 008 persists factories, zones, equipment, and chronological history across restarts."""
        org_a = "org-fac-pg"
        self.app.register_organization(org_a, "PG Factories Org")
        self.app.register_user("u-fac", "fac@example.com", "Factory Admin", credentials="pw")
        self.app.add_user_to_organization("u-fac", org_a, role="organization_admin")
        tok = self.app.sign_in("u-fac", "pw").session_token

        self.app.register_machine("m-pg-lathe", org_a, "PG Lathe Motor", session_token=tok)
        self.app.bind_source(
            "src-pg-lathe",
            "m-pg-lathe",
            permitted_channels=("rpm", "temperature"),
            credential="cred-pg-lathe",
            session_token=tok,
        )
        self.app.ingest_reading(
            event_id="evt-pg-h1",
            source_id="src-pg-lathe",
            channel="rpm",
            value=1690.0,
            unit="RPM",
            observed_at="2026-12-13T11:50:00Z",
            credential="cred-pg-lathe",
        )
        self.app.ingest_reading(
            event_id="evt-pg-h2",
            source_id="src-pg-lathe",
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-12-13T11:55:00Z",
            credential="cred-pg-lathe",
        )
        self.app.register_factory(
            "fac-pg-01",
            org_a,
            "PG Plant 1",
            plant_type="machining",
            zones=(FactoryZone("z1", "Spindle Zone", "machining", 1.0, 1.0, 4.0, 3.0),),
            session_token=tok,
        )
        self.app.register_floor_equipment(
            "eq-pg-01",
            "fac-pg-01",
            "Lathe Twin",
            "cnc_lathe",
            "z1",
            pos_x=2.0,
            pos_y=2.0,
            twin_machine_id="m-pg-lathe",
            is_illustrative=False,
            session_token=tok,
        )

        # Simulate backend restart with a fresh DigitalTwinApp bound to the same database
        self.app.close()
        restarted = DigitalTwinApp.from_database_url(
            self.cfg.database_url, clock=lambda: self.current_time
        )
        try:
            factories = restarted.list_factories(session_token=tok)
            self.assertIsNotNone(factories)
            self.assertEqual([f.factory_id for f, _, _ in factories], ["fac-pg-01"])

            floor = restarted.get_factory_floor("fac-pg-01", session_token=tok)
            self.assertIsNotNone(floor)
            fac, eq_list = floor
            self.assertEqual(fac.zones[0].name, "Spindle Zone")
            self.assertEqual(len(eq_list), 1)
            self.assertEqual(eq_list[0].supported_channels, ("rpm", "temperature"))

            history = restarted.get_telemetry_history("m-pg-lathe", session_token=tok)
            self.assertIsNotNone(history)
            self.assertEqual([p["value"] for p in history["channels"]["rpm"]], [1690.0, 1750.0])
        finally:
            restarted.close()

    def test_scoped_manuals_and_new_revisions_persist_across_restart(self) -> None:
        org_a = "org-pg-man"
        self.app.register_organization(org_a, "PG Manuals Org")
        self.app.register_user("u-man", "man@example.com", "Manual Admin", credentials="pw-man")
        self.app.add_user_to_organization(
            "u-man", org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        tok = self.app.sign_in("u-man", "pw-man").session_token
        self.app.register_machine("m-pg-pump", org_a, "PG Pump #1", session_token=tok)
        self.app.register_machine("m-pg-lathe2", org_a, "PG Lathe #2", session_token=tok)

        rev1 = self.app.register_document_revision(
            document_id="doc-pg-pump-sop",
            tenant_id=org_a,
            title="PG Pump Cavitation SOP",
            revision="1.0",
            applicable_machine_ids=("m-pg-pump",),
            source_filename="pump.pdf",
            approve=False,
            session_token=tok,
        )
        self.app.add_document_passage(
            revision_id=rev1.revision_id,
            heading="Suction Check",
            section_locator="Page 1 · §2.1",
            text="Check pump suction strainer and bearing housing vibration cavitation.",
            channel_tags=("vibration",),
            session_token=tok,
        )
        self.app.approve_document_revision(rev1.revision_id, session_token=tok)
        rev2 = self.app.create_manual_revision(
            source_revision_id=rev1.revision_id,
            passages=[
                {
                    "heading": "Updated Cavitation & Flush",
                    "section_locator": "Page 1 · §2.1",
                    "text": "Flush clogged glycol suction strainer before restarting m-pg-pump.",
                    "channel_tags": ["temperature", "vibration"],
                }
            ],
            session_token=tok,
        )
        self.app.approve_document_revision(rev2.revision_id, session_token=tok)

        self.app.close()
        restarted = DigitalTwinApp.from_database_url(
            self.cfg.database_url, clock=lambda: self.current_time
        )
        try:
            pump_ret = restarted.search_local_knowledge(
                machine_id="m-pg-pump",
                symptoms=("cavitation", "strainer", "vibration"),
                observed_channels=("vibration",),
                session_token=tok,
            )
            self.assertEqual([p.document_revision for p in pump_ret.passages], ["2.0"])
            self.assertEqual(pump_ret.passages[0].passage.section_locator, "Page 1 · §2.1")

            # Sibling machine in same org cannot retrieve pump-exclusive manual after restart
            lathe_ret = restarted.search_local_knowledge(
                machine_id="m-pg-lathe2",
                symptoms=("cavitation", "strainer", "vibration"),
                observed_channels=("vibration",),
                session_token=tok,
            )
            self.assertEqual(len(lathe_ret.passages), 0)
        finally:
            restarted.close()

    def test_college_launcher_restart_preserves_uploaded_manual_simulation_review_and_publication(
        self,
    ) -> None:
        """Prove create_seeded_app(--postgres) preserves uploaded SOP, run, review, and shared case across restarts."""
        import json
        from unittest.mock import patch
        from digital_twin.run_local_server import create_seeded_app

        # Reset test schema for clean boot via create_seeded_app
        self.app.close()
        _reset_test_schema(self.cfg.database_url)

        http1 = create_seeded_app(use_postgres=True, database_url=self.cfg.database_url)
        tok = "token-admin-motorcorp"
        headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
        try:
            # 1. Upload & approve distinctive pump SOP via HTTP
            create_man = http1.handle(
                "POST",
                "/v1/manuals",
                headers=headers,
                body=json.dumps(
                    {
                        "title": "Restart Continuity Pump Thermal SOP",
                        "applicable_factory_ids": ["factory-utilities-west"],
                        "applicable_machine_ids": ["machine-pump-drive-01"],
                        "sections": [
                            {
                                "heading": "Impeller Bypass Check",
                                "section_locator": "Page 1 · §8.1",
                                "text": "Pump housing overheating above 75 C indicates bypass solenoid stuck closed.",
                                "channel_tags": ["temperature"],
                            }
                        ],
                    }
                ).encode("utf-8"),
            )
            self.assertEqual(create_man.status_code, 201)
            man = json.loads(create_man.body.decode("utf-8"))["manual"]
            http1.handle("POST", f"/v1/manuals/revisions/{man['revision_id']}/approve", headers=headers)

            # 2. Run fault simulation on machine-pump-drive-01 using mocked Qwen response
            def mock_qwen(task, ev, opt, ref):
                if "hypothesis" not in ev:
                    c = "Possible overheating" if "Possible overheating" in opt else opt[0]
                else:
                    c = "Review cooling and load records" if "Review cooling and load records" in opt else opt[0]
                refs = [k for k in ref[c] if k in ev]
                return {"choice": c, "evidence": "manual_1" if "manual_1" in refs else refs[0]}

            with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=mock_qwen):
                sim_resp = http1.handle(
                    "POST",
                    "/v1/machines/machine-pump-drive-01/simulations",
                    headers=headers,
                    body=json.dumps({"scenario": "heat", "run_id": "run-restart-01"}).encode("utf-8"),
                )
            self.assertEqual(sim_resp.status_code, 201)
            sim_data = json.loads(sim_resp.body.decode("utf-8"))
            saved_job_id = sim_data["job_id"]
            saved_ev_id = sim_data["roles"]["retrieval"]["passages"][0]["evidence_id"]

            # 3. Review as engineer, record outcome, preview & approve publication
            self.assertEqual(
                http1.handle(
                    "POST",
                    f"/v1/investigations/{saved_job_id}/reviews",
                    headers=headers,
                    body=json.dumps({"decision": "confirmed", "rationale": "Verified stuck solenoid"}).encode("utf-8"),
                ).status_code,
                201,
            )
            self.assertEqual(
                http1.handle(
                    "POST",
                    f"/v1/investigations/{saved_job_id}/outcomes",
                    headers=headers,
                    body=json.dumps(
                        {
                            "intervention_taken": "Freed bypass solenoid",
                            "observed_result": "Cooled to 67 C",
                            "resolved_fault": True,
                        }
                    ).encode("utf-8"),
                ).status_code,
                201,
            )
            lcases = json.loads(http1.handle("GET", "/v1/local-cases", headers=headers).body.decode("utf-8"))["local_cases"]
            pump_case = max(
                [c for c in lcases if c["source_incident_id"] == saved_job_id],
                key=lambda c: c["version"],
            )
            prev_resp = http1.handle(
                "POST",
                f"/v1/cases/{pump_case['case_id']}/publication-previews",
                headers=headers,
                body=json.dumps({"version": pump_case["version"], "audience_scope": "all_participants"}).encode("utf-8"),
            )
            prev = json.loads(prev_resp.body.decode("utf-8"))["preview"]
            pub_resp = http1.handle(
                "POST",
                f"/v1/cases/{pump_case['case_id']}/publications",
                headers=headers,
                body=json.dumps(
                    {
                        "preview_id": prev["preview_id"],
                        "preview_digest": prev["preview_digest"],
                        "source_alias": "West Skid",
                    }
                ).encode("utf-8"),
            )
            self.assertEqual(pub_resp.status_code, 201)
            pub = json.loads(pub_resp.body.decode("utf-8"))["publication"]
        finally:
            http1.app.close()

        # 4. Restart via create_seeded_app against the SAME PostgreSQL database
        http2 = create_seeded_app(use_postgres=True, database_url=self.cfg.database_url)
        try:
            # Verify manual still exists with same revision_id and section
            mans = json.loads(http2.handle("GET", "/v1/manuals", headers=headers).body.decode("utf-8"))["manuals"]
            self.assertTrue(any(m["revision_id"] == man["revision_id"] and m["revision"] == "1.0" for m in mans))

            # Verify exact same investigation ID opens with doc citation & review history intact
            inv_resp = http2.handle("GET", f"/v1/investigations/{saved_job_id}", headers=headers)
            self.assertEqual(inv_resp.status_code, 200)
            inv = json.loads(inv_resp.body.decode("utf-8"))
            self.assertEqual(inv["job_id"], saved_job_id)
            self.assertEqual(inv["human_review"]["current_decision"], "confirmed")
            ledger_refs = [e["source_ref"] for e in inv["original_finding"]["evidence_ledger"]]
            self.assertIn(saved_ev_id, ledger_refs)

            # Verify citation still returns revision 1.0 & locator
            cit = json.loads(http2.handle("GET", f"/v1/evidence/{saved_ev_id}", headers=headers).body.decode("utf-8"))
            self.assertEqual(cit["version"], "1.0")
            self.assertIn("Page 1", cit["locator"])

            # Verify published shared case retains the exact same ID & version
            pubs = json.loads(http2.handle("GET", "/v1/publications", headers=headers).body.decode("utf-8"))["publications"]
            self.assertTrue(any(p["case_id"] == pub["case_id"] and p["version"] == pub["version"] for p in pubs))

            # 5. Conflicting idempotency retry after PostgreSQL restart returns 409; identical returns 200
            def norm_qwen(task, ev, opt, ref):
                c = "No fault indicated by these checks" if "No fault indicated by these checks" in opt else opt[0]
                refs = [k for k in ref[c] if k in ev]
                return {"choice": c, "evidence": refs[0]}

            with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=norm_qwen):
                r_norm = http2.handle(
                    "POST",
                    "/v1/machines/machine-lathe-01/simulations",
                    headers=headers,
                    body=json.dumps({"scenario": "normal", "idempotency_key": "pg-idem-norm-1"}).encode("utf-8"),
                )
            self.assertEqual(r_norm.status_code, 201)
            norm_data = json.loads(r_norm.body.decode("utf-8"))

            # Offline-model failure also persists request identity cleanly across restart for identical retry
            with patch(
                "digital_twin.features.simulation.role_demo.model_choice",
                side_effect=OSError("Offline before restart"),
            ):
                r_off = http2.handle(
                    "POST",
                    "/v1/machines/machine-lathe-01/simulations",
                    headers=headers,
                    body=json.dumps({"scenario": "heat", "idempotency_key": "pg-idem-off-1"}).encode("utf-8"),
                )
            self.assertEqual(r_off.status_code, 201)
            off_job_id = json.loads(r_off.body.decode("utf-8"))["job_id"]
        finally:
            http2.app.close()

        # Second restart checks PostgreSQL-persisted simulation request identities
        http3 = create_seeded_app(use_postgres=True, database_url=self.cfg.database_url)
        try:
            r_same = http3.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=headers,
                body=json.dumps({"scenario": "normal", "idempotency_key": "pg-idem-norm-1"}).encode("utf-8"),
            )
            self.assertEqual(r_same.status_code, 200)
            same_data = json.loads(r_same.body.decode("utf-8"))
            self.assertEqual(same_data["run_id"], norm_data["run_id"])
            self.assertEqual(same_data["job_id"], norm_data["job_id"])
            self.assertEqual(same_data["scenario"]["id"], "normal")

            r_conflict = http3.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=headers,
                body=json.dumps({"scenario": "heat", "idempotency_key": "pg-idem-norm-1"}).encode("utf-8"),
            )
            self.assertEqual(r_conflict.status_code, 409)

            # Conflicting offline recovery rejects with 409; identical heat recovery completes on same job_id
            r_off_bad = http3.handle(
                "POST",
                "/v1/machines/machine-lathe-01/simulations",
                headers=headers,
                body=json.dumps({"scenario": "bearing", "idempotency_key": "pg-idem-off-1", "retry_failed": True}).encode("utf-8"),
            )
            self.assertEqual(r_off_bad.status_code, 409)

            def heat_qwen(task, ev, opt, ref):
                c = "Possible overheating" if "Possible overheating" in opt else opt[0]
                refs = [k for k in ref[c] if k in ev]
                return {"choice": c, "evidence": refs[0]}

            with patch("digital_twin.features.simulation.role_demo.model_choice", side_effect=heat_qwen):
                r_off_ok = http3.handle(
                    "POST",
                    "/v1/machines/machine-lathe-01/simulations",
                    headers=headers,
                    body=json.dumps({"scenario": "heat", "idempotency_key": "pg-idem-off-1", "retry_failed": True}).encode("utf-8"),
                )
            self.assertEqual(r_off_ok.status_code, 200)
            ok_data = json.loads(r_off_ok.body.decode("utf-8"))
            self.assertEqual(ok_data["job_id"], off_job_id)
            self.assertEqual(ok_data["scenario"]["id"], "heat")
            self.assertTrue(ok_data["model_available"])
        finally:
            http3.app.close()


if __name__ == "__main__":
    unittest.main()
