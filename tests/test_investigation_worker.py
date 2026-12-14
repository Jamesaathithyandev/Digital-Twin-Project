"""Tests for Investigation Worker Boundary, Job Claiming, Attempt Tracking, Timeouts, and Retry Safety.

CDT Stage 06 · Checkpoint 06B (Document 006 FR-17-18, Document 009 §§1, 6-7, Document 032 Stage 06):
- Worker claims queued job cleanly with attempt tracking and lease window.
- Single usable result per logical job enforced via current-attempt fence.
- Expired lease allows second worker to claim attempt 2 and rejects stale attempt 1 commits.
- Diagnostic timeout marks attempt timed_out, supports bounded retry, and leaves live telemetry
  ingestion, twin reads, and evidence windows completely usable.
- Exhausting retries marks job failed while preserving attempts and frozen snapshot, and permits
  explicit authorized retry without losing prior attempts.
- Pinned snapshot isolation prevents post-cutoff or later observations from entering worker inputs.
- Cross-tenant and unauthenticated callers receive None on attempts, results, and retry operations.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from typing import List

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.investigations.worker import (
    DeterministicDiagnosisOutput,
    DeterministicSubstituteExecutor,
    PinnedDiagnosticContext,
)


class TestInvestigationWorkerBoundary(unittest.TestCase):
    """Focused suite for Checkpoint 06B worker claiming, timeouts, retries, and boundary isolation."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 13, 10, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)

        # Organizations & users
        self.org_a = "org-motor-corp"
        self.org_b = "org-foreign-corp"
        self.app.register_organization(self.org_a, "MotorCorp")
        self.app.register_organization(self.org_b, "ForeignCorp")

        self.user_a = "admin-motor"
        self.user_b = "admin-foreign"
        self.app.register_user(self.user_a, "admin@motor.example", "Motor Admin")
        self.app.register_user(self.user_b, "admin@foreign.example", "Foreign Admin")
        self.app.set_user_credentials(self.user_a, "pass-a")
        self.app.set_user_credentials(self.user_b, "pass-b")
        self.app.add_user_to_organization(self.user_a, self.org_a, role="organization_admin")
        self.app.add_user_to_organization(self.user_b, self.org_b, role="organization_admin")

        self.token_a = self.app.sign_in(self.user_a, "pass-a").session_token
        self.token_b = self.app.sign_in(self.user_b, "pass-b").session_token

        self.machine_id = "machine-motor-01"
        self.app.register_machine(
            self.machine_id, self.org_a, "Primary Motor", session_token=self.token_a
        )
        self.source_id = "source-sim-01"
        self.cred = "cred-sim-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            permitted_channels=["rpm", "temperature", "vibration", "current"],
            credential=self.cred,
            session_token=self.token_a,
        )

        # Approved and activated healthy baseline around 63.0 C (MAD ~ 0.6 C, floor 0.5)
        self.baseline_id = "BASE-TEMP-06B"
        self.baseline_version = "1.0.0"
        training_windows: List[CandidateWindowRecord] = []
        for i, med in enumerate((62.4, 63.0, 63.6), 1):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=self.machine_id,
                run_scope=f"replay-train-{i}",
                channel="temperature",
                window_bounds=(f"2026-12-13T09:0{i}:00Z", f"2026-12-13T09:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=med,
                selected_readings_count=10,
            )
            training_windows.append(
                CandidateWindowRecord(
                    window_id=f"win-06b-{i}",
                    episode_id=f"ep-06b-{i}",
                    machine_id=self.machine_id,
                    operating_regime="nominal",
                    channel="temperature",
                    profile_version="1.0.0",
                    health_status="healthy",
                    review_status="reviewed",
                    summary=summary,
                )
            )
        self.app.fit_temperature_baseline_candidate(
            windows=training_windows,
            machine_id=self.machine_id,
            operating_regime="nominal",
            channel="temperature",
            profile_version="1.0.0",
            baseline_id=self.baseline_id,
            version=self.baseline_version,
            session_token=self.token_a,
            save=True,
        )
        self.app.review_baseline_candidate(
            self.baseline_id,
            self.baseline_version,
            decision="approved",
            rationale="Approved 06B baseline",
            session_token=self.token_a,
        )
        self.app.activate_baseline(
            self.baseline_id, self.baseline_version, session_token=self.token_a
        )

    def _ingest_hot_window_and_create_job(self, idempotency_key: str = "job-06b-1"):
        for s in range(9):
            self.current_time = datetime(2026, 12, 13, 10, 0, s, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"evt-{idempotency_key}-{s}",
                source_id=self.source_id,
                machine_id=self.machine_id,
                channel="temperature",
                value=72.0 + s * 0.2,
                unit="°C",
                observed_at=f"2026-12-13T10:00:0{s}Z",
                credential=self.cred,
            )

        self.current_time = datetime(2026, 12, 13, 10, 0, 12, tzinfo=timezone.utc)
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-12-13T10:00:00Z",
            end_time="2026-12-13T10:00:10Z",
            cutoff_time="2026-12-13T10:00:12Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        return self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key=idempotency_key,
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            variant="C",
        )

    def test_worker_claims_and_commits_one_usable_result(self) -> None:
        """Worker claims a queued job, tracks attempt 1, and commits one usable deterministic result."""
        job = self._ingest_hot_window_and_create_job("key-clean")
        worker = self.app.create_investigation_worker(worker_id="worker-a")

        outcome = worker.run_next(lease_seconds=30.0)
        self.assertEqual(outcome.status, "completed")
        self.assertIsNotNone(outcome.job)
        self.assertIsNotNone(outcome.attempt)
        self.assertIsNotNone(outcome.result)

        self.assertEqual(outcome.job.status, "awaiting_review")
        self.assertTrue(outcome.job.has_usable_result)
        self.assertEqual(outcome.job.attempt_count, 1)
        self.assertEqual(outcome.job.usable_result_id, outcome.result.result_id)

        self.assertEqual(outcome.attempt.attempt_number, 1)
        self.assertEqual(outcome.attempt.status, "completed")
        self.assertEqual(outcome.attempt.worker_id, "worker-a")

        self.assertEqual(outcome.result.suspected_cause, "overheating")
        self.assertTrue(outcome.result.model_is_substitute)
        self.assertEqual(outcome.result.attempt_id, outcome.attempt.attempt_id)

        # Second claim on queue yields idle (no duplicate execution)
        idle_outcome = worker.run_next(lease_seconds=30.0)
        self.assertEqual(idle_outcome.status, "idle")

        # Duplicate commit attempt on completed job is rejected cleanly
        with self.assertRaises(ValueError):
            self.app.investigations.commit_result(
                attempt_id=outcome.attempt.attempt_id,
                suspected_cause="duplicate",
                summary="Should never overwrite",
            )

        # Authorized queries see 1 attempt and 1 usable result
        attempts = self.app.list_investigation_attempts(job.job_id, session_token=self.token_a)
        self.assertEqual(len(attempts), 1)
        result = self.app.get_investigation_result(job.job_id, session_token=self.token_a)
        self.assertEqual(result, outcome.result)

    def test_timeout_retry_produces_one_usable_result_and_leaves_twin_usable(self) -> None:
        """A diagnostic timeout records the failed attempt, keeps twin/telemetry usable, and retry stores one result."""
        job = self._ingest_hot_window_and_create_job("key-timeout")

        calls = 0
        fallback = DeterministicSubstituteExecutor()

        def flaky_executor(ctx: PinnedDiagnosticContext) -> DeterministicDiagnosisOutput:
            nonlocal calls
            calls += 1
            if calls == 1:
                # While worker hangs/times out, live telemetry and twin display must stay 100% usable!
                self.app.ingest_reading(
                    event_id="evt-during-timeout-rpm",
                    source_id=self.source_id,
                    machine_id=self.machine_id,
                    channel="rpm",
                    value=1755.0,
                    unit="RPM",
                    observed_at="2026-12-13T10:00:12Z",
                    credential=self.cred,
                )
                twin = self.app.get_twin_state(self.machine_id, session_token=self.token_a)
                self.assertIsNotNone(twin)
                self.assertEqual(twin.channels["rpm"].value, 1755.0)
                raise TimeoutError("Simulated model request timeout")
            return fallback(ctx)

        worker = self.app.create_investigation_worker(executor=flaky_executor, worker_id="worker-flaky")

        # Attempt 1 times out
        outcome1 = worker.run_next(lease_seconds=30.0)
        self.assertEqual(outcome1.status, "timed_out")
        self.assertEqual(outcome1.attempt.attempt_number, 1)
        self.assertEqual(outcome1.attempt.status, "timed_out")
        self.assertEqual(outcome1.attempt.error_code, "timeout")
        # Bounded retry returns job to queued status
        self.assertEqual(outcome1.job.status, "queued")
        self.assertFalse(outcome1.job.has_usable_result)

        # Twin remains completely readable & new telemetry still ingests after timeout
        self.current_time = datetime(2026, 12, 13, 10, 0, 14, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-after-timeout-temp",
            source_id=self.source_id,
            machine_id=self.machine_id,
            channel="temperature",
            value=80.0,
            unit="°C",
            observed_at="2026-12-13T10:00:14Z",
            credential=self.cred,
        )
        twin_after = self.app.get_twin_state(self.machine_id, session_token=self.token_a)
        self.assertIsNotNone(twin_after)
        self.assertEqual(twin_after.channels["temperature"].value, 80.0)
        self.assertEqual(twin_after.channels["temperature"].freshness, "fresh")

        # Attempt 2 succeeds on retry and stores exactly ONE usable result for the logical job
        outcome2 = worker.run_next(lease_seconds=30.0)
        self.assertEqual(outcome2.status, "completed")
        self.assertEqual(outcome2.attempt.attempt_number, 2)
        self.assertEqual(outcome2.attempt.status, "completed")
        self.assertEqual(outcome2.job.status, "awaiting_review")
        self.assertTrue(outcome2.job.has_usable_result)

        # Only 1 result in storage for the job, and 2 historical attempts
        attempts = self.app.list_investigation_attempts(job.job_id, session_token=self.token_a)
        self.assertEqual([a.status for a in attempts], ["timed_out", "completed"])
        self.assertEqual([a.attempt_number for a in attempts], [1, 2])
        self.assertEqual(len(self.app.investigations._repo.results), 1)

        # Verify late telemetry ingested during timeout did NOT enter the pinned snapshot or evidence
        self.assertEqual(outcome2.result.evidence_refs_used, tuple(f"obs:{self.source_id}:evt-key-timeout-{s}" for s in range(9)))

    def test_concurrent_claim_lease_expiry_and_fencing_rejects_stale_commit(self) -> None:
        """Only the current active attempt can commit; expired-lease stale workers are fenced out."""
        job = self._ingest_hot_window_and_create_job("key-lease")

        # Worker 1 claims attempt 1 with a 10-second lease
        claimed1 = self.app.investigations.claim_next_job(worker_id="worker-1", lease_seconds=10.0)
        self.assertIsNotNone(claimed1)
        job1, att1 = claimed1
        self.assertEqual(att1.attempt_number, 1)

        # Worker 2 cannot claim while lease is still active (+5s)
        self.current_time = self.current_time + timedelta(seconds=5)
        self.assertIsNone(
            self.app.investigations.claim_next_job(worker_id="worker-2", lease_seconds=10.0)
        )

        # Advance past Worker 1's lease (+6s -> total +11s >= 10s lease)
        self.current_time = self.current_time + timedelta(seconds=6)
        claimed2 = self.app.investigations.claim_next_job(worker_id="worker-2", lease_seconds=30.0)
        self.assertIsNotNone(claimed2)
        job2, att2 = claimed2
        self.assertEqual(job2.job_id, job.job_id)
        self.assertEqual(att2.attempt_number, 2)
        self.assertEqual(att2.worker_id, "worker-2")

        # Attempt 1 is now recorded as lease_expired
        attempts = self.app.list_investigation_attempts(job.job_id, session_token=self.token_a)
        self.assertEqual([a.status for a in attempts], ["lease_expired", "running"])

        # Stale Worker 1 wakes up and tries to commit -> fenced out!
        with self.assertRaises(ValueError) as ctx:
            self.app.investigations.commit_result(
                attempt_id=att1.attempt_id,
                suspected_cause="stale_worker_guess",
                summary="Stale result should be rejected",
            )
        self.assertIn("Stale attempt", str(ctx.exception))
        self.assertIsNone(self.app.get_investigation_result(job.job_id, session_token=self.token_a))

        # Worker 2 commits cleanly
        _, _, result2 = self.app.investigations.commit_result(
            attempt_id=att2.attempt_id,
            suspected_cause="overheating",
            summary="Authoritative attempt 2 diagnosis",
        )
        self.assertEqual(result2.attempt_id, att2.attempt_id)

        # Even if Worker 1 tries again after completion, rejected cleanly without overwriting result2
        with self.assertRaises(ValueError):
            self.app.investigations.commit_result(
                attempt_id=att1.attempt_id,
                suspected_cause="too_late",
                summary="Must never overwrite",
            )
        self.assertEqual(self.app.get_investigation_result(job.job_id, session_token=self.token_a), result2)

    def test_retry_exhaustion_and_authorized_requeue_preserve_history(self) -> None:
        """Exhausted retries leave job failed with evidence accessible; manual retry preserves attempts."""
        job = self._ingest_hot_window_and_create_job("key-exhaust")

        fail_count = 0
        fallback = DeterministicSubstituteExecutor()

        def failing_twice(ctx: PinnedDiagnosticContext) -> DeterministicDiagnosisOutput:
            nonlocal fail_count
            fail_count += 1
            if fail_count <= 2:
                raise RuntimeError(f"Transient provider failure #{fail_count}")
            return fallback(ctx)

        worker = self.app.create_investigation_worker(executor=failing_twice, worker_id="worker-retry")

        # Attempt 1 fails -> still queued
        o1 = worker.run_next()
        self.assertEqual(o1.status, "failed")
        self.assertEqual(o1.job.status, "queued")

        # Attempt 2 fails -> max_attempts=2 exhausted -> job status becomes failed
        o2 = worker.run_next()
        self.assertEqual(o2.status, "failed")
        self.assertEqual(o2.job.status, "failed")
        self.assertIsNone(o2.job.usable_result_id)

        # Worker is now idle because failed job is not automatically re-claimed
        self.assertEqual(worker.run_next().status, "idle")

        # Foreign caller cannot view attempts, results, or retry the job
        self.assertIsNone(self.app.list_investigation_attempts(job.job_id, session_token=self.token_b))
        self.assertIsNone(self.app.get_investigation_result(job.job_id, session_token=self.token_b))
        self.assertIsNone(self.app.retry_investigation_job(job.job_id, session_token=self.token_b))

        # Authorized admin triggers explicit retry
        requeued = self.app.retry_investigation_job(job.job_id, session_token=self.token_a)
        self.assertIsNotNone(requeued)
        self.assertEqual(requeued.status, "queued")
        self.assertEqual(requeued.max_attempts, 3)

        # Attempt 3 succeeds and stores single usable result while preserving all 3 attempts
        o3 = worker.run_next()
        self.assertEqual(o3.status, "completed")
        self.assertEqual(o3.job.status, "awaiting_review")

        attempts = self.app.list_investigation_attempts(job.job_id, session_token=self.token_a)
        self.assertEqual([a.attempt_number for a in attempts], [1, 2, 3])
        self.assertEqual([a.status for a in attempts], ["failed", "failed", "completed"])

        # Cannot retry a job once it has a usable result
        with self.assertRaises(ValueError):
            self.app.retry_investigation_job(job.job_id, session_token=self.token_a)

    def test_pinned_snapshot_isolation_excludes_post_cutoff_telemetry_from_worker(self) -> None:
        """Worker builds diagnostic context strictly from the frozen snapshot, ignoring later readings."""
        # Create window with ONLY 10 healthy readings around 63.0 C before cutoff
        for s in range(10):
            self.current_time = datetime(2026, 12, 13, 10, 0, s, tzinfo=timezone.utc)
            self.app.ingest_reading(
                event_id=f"evt-healthy-pin-{s}",
                source_id=self.source_id,
                machine_id=self.machine_id,
                channel="temperature",
                value=63.0,
                unit="°C",
                observed_at=f"2026-12-13T10:00:0{s}Z",
                credential=self.cred,
            )

        self.current_time = datetime(2026, 12, 13, 10, 0, 10, tzinfo=timezone.utc)
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-12-13T10:00:00Z",
            end_time="2026-12-13T10:00:10Z",
            cutoff_time="2026-12-13T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        job = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key="key-pin-iso",
            baseline_id=self.baseline_id,
            baseline_version=self.baseline_version,
            variant="C",
        )

        # Severe post-cutoff reading arrives within window bounds after cutoff
        self.current_time = datetime(2026, 12, 13, 10, 0, 15, tzinfo=timezone.utc)
        self.app.ingest_reading(
            event_id="evt-post-cutoff-spike",
            source_id=self.source_id,
            machine_id=self.machine_id,
            channel="temperature",
            value=99.0,
            unit="°C",
            observed_at="2026-12-13T10:00:09Z",
            credential=self.cred,
        )

        observed_ids_in_worker: List[str] = []
        base_exec = DeterministicSubstituteExecutor()

        def capturing_exec(ctx: PinnedDiagnosticContext) -> DeterministicDiagnosisOutput:
            observed_ids_in_worker.extend(o.event_id for o in ctx.pinned_observations)
            return base_exec(ctx)

        worker = self.app.create_investigation_worker(executor=capturing_exec)
        outcome = worker.run_next()
        self.assertEqual(outcome.status, "completed")
        self.assertEqual(len(observed_ids_in_worker), 10)
        self.assertNotIn("evt-post-cutoff-spike", observed_ids_in_worker)
        # Because pinned observations are all 63.0 C (matching baseline median 63.0), NOT overheating
        self.assertNotEqual(outcome.result.suspected_cause, "overheating")


if __name__ == "__main__":
    unittest.main()
