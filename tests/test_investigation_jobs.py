"""Tests for Diagnostic Investigation Job Creation.

CDT Stage 06 · Checkpoint 06A:
- Creates a queued investigation job from an authorized, stored evidence window.
- Verifies caller session and permission to inspect the machine before accessing evidence or job storage.
- Derives tenant and machine ownership from stored records.
- Saves an immutable snapshot of evidence references, window bounds and cutoff, source and run scope,
  and baseline and configuration versions used where applicable.
- An identical retry returns the same logical job.
- A conflicting retry with the same idempotency key is rejected without changing the original job.
- Snapshot remains stable after later telemetry arrives.
- Enforces test-only in-memory repository conventions.
- Rejects invalid evidence (fabricated references, out-of-bounds observations, post-cutoff references,
  unverified baselines, unverified configuration versions, conflicting metadata) before writing job
  or idempotency entries.
- Derives provenance and profile metadata from backend-verified stored records.
- Enforces authorization strictly before evidence access.
- Derives configuration version from verified evidence and rejects disagreeing supplied versions.
- Leaves configuration version unset for empty or mixed-profile evidence.
- Requires supplied baseline to match verified evidence profile and have prior approval and activation.
- Allows compatible retired baseline versions for historical jobs.
- Regressions for registered but mismatched configuration, same-machine and same-channel baseline
  with mismatched profile, and unreviewed baseline.
"""

from __future__ import annotations

import dataclasses
import unittest
from datetime import datetime, timezone
from typing import List, Optional

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.telemetry.service import DEFAULT_SIMULATED_TEMPERATURE_PROFILE
from digital_twin.features.twins.service import EvidenceWindow, ObservationReference


class TestInvestigationJobCreation(unittest.TestCase):
    """Test suite for Checkpoint 06A investigation job creation."""

    def setUp(self) -> None:
        self.current_time = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.current_time)

        # Organizations
        self.org_a = "org-motor-corp"
        self.org_b = "org-foreign-corp"
        self.app.register_organization(self.org_a, "MotorCorp")
        self.app.register_organization(self.org_b, "ForeignCorp")

        # Users & credentials
        self.user_a = "admin-motorcorp"
        self.user_b = "admin-foreign"
        self.app.register_user(self.user_a, "admin@motorcorp.com", "Admin MotorCorp")
        self.app.register_user(self.user_b, "admin@foreign.com", "Admin Foreign")
        self.app.set_user_credentials(self.user_a, "secret-a")
        self.app.set_user_credentials(self.user_b, "secret-b")
        self.app.add_user_to_organization(self.user_a, self.org_a, role="organization_admin")
        self.app.add_user_to_organization(self.user_b, self.org_b, role="organization_admin")

        # Sign-in sessions
        self.session_a = self.app.sign_in(self.user_a, "secret-a")
        self.session_b = self.app.sign_in(self.user_b, "secret-b")
        self.token_a = self.session_a.session_token
        self.token_b = self.session_b.session_token

        # Machine in Org A
        self.machine_id = "machine-motor-01"
        self.app.register_machine(
            self.machine_id, self.org_a, "Primary Motor", session_token=self.token_a
        )
        self.source_id = "source-temp-01"
        self.cred_token = "cred-temp-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            permitted_channels=["temperature"],
            credential=self.cred_token,
            session_token=self.token_a,
        )

        # Foreign machine in Org B
        self.machine_foreign = "machine-foreign-01"
        self.app.register_machine(
            self.machine_foreign, self.org_b, "Foreign Motor", session_token=self.token_b
        )

        # Stored reviewed and activated baselines for testing verification
        self._create_and_save_baseline("BASE-TEMP-01", "1.0.0", activate=True)
        self._create_and_save_baseline("BASE-01", "1.0.0", activate=True)
        self._create_and_save_baseline("BASE-STABLE-01", "1.0.0", activate=True)
        self._create_and_save_baseline(
            "BASE-FOREIGN-01", "1.0.0", machine_id=self.machine_foreign, token=self.token_b, activate=True
        )
        self._create_and_save_baseline("BASE-RPM-01", "1.0.0", channel="rpm", activate=True)

    def _create_and_save_baseline(
        self,
        baseline_id: str,
        version: str = "1.0.0",
        channel: str = "temperature",
        profile_version: str = "1.0.0",
        machine_id: Optional[str] = None,
        token: Optional[str] = None,
        review: bool = True,
        activate: bool = True,
    ) -> None:
        target_machine = machine_id or self.machine_id
        session_token = token or self.token_a
        windows: List[CandidateWindowRecord] = []
        for i in range(1, 4):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=target_machine,
                run_scope=f"replay-train-ep{i}",
                channel=channel,
                window_bounds=(f"2026-11-25T09:0{i}:00Z", f"2026-11-25T09:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=63.0 + i * 0.1,
                selected_readings_count=10,
            )
            record = CandidateWindowRecord(
                window_id=f"win-{baseline_id}-{i}",
                episode_id=f"ep-{baseline_id}-{i}",
                machine_id=target_machine,
                operating_regime="nominal",
                channel=channel,
                profile_version=profile_version,
                health_status="healthy",
                review_status="reviewed",
                summary=summary,
            )
            windows.append(record)

        self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=target_machine,
            operating_regime="nominal",
            channel=channel,
            profile_version=profile_version,
            baseline_id=baseline_id,
            version=version,
            session_token=session_token,
            save=True,
        )
        if review:
            self.app.review_baseline_candidate(
                baseline_id=baseline_id,
                version=version,
                decision="approved",
                rationale=f"Approved baseline {baseline_id} v{version} for investigation tests",
                session_token=session_token,
            )
        if review and activate:
            self.app.activate_baseline(
                baseline_id=baseline_id,
                version=version,
                session_token=session_token,
            )

    def _ingest_live_reading(self, observed_at: str, value: float, event_id: str) -> None:
        self.app.ingest_reading(
            event_id=event_id,
            source_id=self.source_id,
            machine_id=self.machine_id,
            channel="temperature",
            value=value,
            unit="°C",
            observed_at=observed_at,
            credential=self.cred_token,
        )

    def test_authorized_job_creation(self) -> None:
        """Authorized caller creates a queued investigation job with an immutable evidence snapshot."""
        # 1. Ingest telemetry readings within window
        for s in range(5):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, tzinfo=timezone.utc)
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z",
                value=63.0 + s * 0.5,
                event_id=f"evt-job-auth-{s}",
            )

        # 2. Build evidence window
        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:12Z"
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(window)
        self.assertEqual(window.observations_count, 5)

        # 3. Create investigation job
        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)
        job = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key="idemp-auth-01",
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
            configuration_version="1.0.0",
            variant="C",
        )

        # 4. Assertions on the created job
        self.assertIsNotNone(job)
        self.assertTrue(job.job_id.startswith("job-"))
        self.assertEqual(job.status, "queued")
        self.assertTrue(job.is_queued)
        self.assertEqual(job.tenant_id, self.org_a)
        self.assertEqual(job.machine_id, self.machine_id)
        self.assertEqual(job.created_at, "2026-11-25T10:00:15+00:00")
        self.assertEqual(job.idempotency_key, "idemp-auth-01")
        self.assertEqual(job.variant, "C")
        self.assertEqual(job.created_by_user_id, self.user_a)

        # Snapshot assertions
        snap = job.evidence_snapshot
        self.assertIsNotNone(snap)
        self.assertEqual(snap.machine_id, self.machine_id)
        self.assertEqual(snap.run_scope, "live")
        self.assertEqual(snap.start_time, start_time)
        self.assertEqual(snap.end_time, end_time)
        self.assertEqual(snap.cutoff_time, cutoff_time)
        self.assertEqual(snap.channel, "temperature")
        self.assertEqual(snap.source_provenance, "simulated")
        self.assertEqual(snap.profile_version, "1.0.0")
        self.assertEqual(snap.baseline_id, "BASE-TEMP-01")
        self.assertEqual(snap.baseline_version, "1.0.0")
        self.assertEqual(snap.configuration_version, "1.0.0")
        self.assertEqual(snap.observations_count, 5)
        self.assertEqual(
            snap.event_ids,
            ("evt-job-auth-0", "evt-job-auth-1", "evt-job-auth-2", "evt-job-auth-3", "evt-job-auth-4"),
        )

        # 5. Retrieve job via get_investigation_job
        retrieved = self.app.get_investigation_job(job.job_id, session_token=self.token_a)
        self.assertEqual(retrieved, job)

    def test_cross_tenant_denial(self) -> None:
        """Cross-tenant or unauthenticated callers return None before accessing evidence or job storage."""
        # Ingest reading
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-ct-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        # 1. Foreign caller (token_b from Org B) -> returns None
        foreign_job = self.app.create_investigation_job(
            window=window,
            session_token=self.token_b,
            idempotency_key="idemp-foreign-01",
        )
        self.assertIsNone(foreign_job)

        # 2. Omitted token -> returns None
        no_token_job = self.app.create_investigation_job(
            window=window,
            session_token=None,
            idempotency_key="idemp-no-token",
        )
        self.assertIsNone(no_token_job)

        # 3. Invalid or expired token -> returns None
        invalid_token_job = self.app.create_investigation_job(
            window=window,
            session_token="invalid-token-xyz",
            idempotency_key="idemp-invalid",
        )
        self.assertIsNone(invalid_token_job)

        # 4. Unknown machine window -> returns None
        unknown_machine_window = EvidenceWindow(
            machine_id="unknown-machine-999",
            run_scope="live",
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
        )
        unknown_job = self.app.create_investigation_job(
            window=unknown_machine_window,
            session_token=self.token_a,
            idempotency_key="idemp-unknown",
        )
        self.assertIsNone(unknown_job)

        # 5. Verify that job storage contains ZERO records
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)

        # 6. Verify cross-tenant retrieval denial on an existing job
        authorized_job = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key="idemp-valid",
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
        )
        self.assertIsNotNone(authorized_job)

        foreign_retrieval = self.app.get_investigation_job(
            authorized_job.job_id, session_token=self.token_b
        )
        self.assertIsNone(foreign_retrieval)

    def test_identical_retry_returns_same_logical_job(self) -> None:
        """An identical retry using the same idempotency key returns the exact same logical job."""
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-retry-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        idempotency_key = "idemp-key-repeatable"
        job1 = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key=idempotency_key,
            baseline_id="BASE-01",
            baseline_version="1.0.0",
            variant="C",
        )
        self.assertIsNotNone(job1)

        # Advance clock to prove created_at timestamp and job_id are strictly preserved
        self.current_time = datetime(2026, 11, 25, 10, 5, 0, tzinfo=timezone.utc)
        job2 = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key=idempotency_key,
            baseline_id="BASE-01",
            baseline_version="1.0.0",
            variant="C",
        )

        self.assertEqual(job1, job2)
        self.assertEqual(job1.job_id, job2.job_id)
        self.assertEqual(job1.created_at, job2.created_at)
        # Exactly one job in repository
        self.assertEqual(len(self.app.investigations._repo.jobs), 1)

    def test_conflicting_retry_rejected_without_changing_original_job(self) -> None:
        """A retry using the same idempotency key with conflicting inputs is rejected without altering original job."""
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-conflict-0")
        self._ingest_live_reading("2026-11-25T10:00:06Z", 63.5, "evt-conflict-1")
        window1 = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        idempotency_key = "idemp-key-conflict"
        original_job = self.app.create_investigation_job(
            window=window1,
            session_token=self.token_a,
            idempotency_key=idempotency_key,
            baseline_id="BASE-01",
            baseline_version="1.0.0",
            variant="C",
        )
        self.assertIsNotNone(original_job)

        # Create conflicting window (different bounds)
        window2 = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:05Z",
            end_time="2026-11-25T10:00:15Z",
            cutoff_time="2026-11-25T10:00:15Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        # Retry with different window
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window2,
                session_token=self.token_a,
                idempotency_key=idempotency_key,
                baseline_id="BASE-01",
                baseline_version="1.0.0",
                variant="C",
            )
        self.assertIn("Conflicting payload", str(ctx.exception))
        self.assertIn(idempotency_key, str(ctx.exception))

        # Retry with different baseline_id (using real approved baseline BASE-TEMP-01)
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window1,
                session_token=self.token_a,
                idempotency_key=idempotency_key,
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
                variant="C",
            )
        self.assertIn("Conflicting payload", str(ctx.exception))

        # Retry with different variant
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window1,
                session_token=self.token_a,
                idempotency_key=idempotency_key,
                baseline_id="BASE-01",
                baseline_version="1.0.0",
                variant="D1",
            )
        self.assertIn("Conflicting payload", str(ctx.exception))

        # Verify that original job in storage is completely unchanged
        stored_job = self.app.get_investigation_job(original_job.job_id, session_token=self.token_a)
        self.assertEqual(stored_job, original_job)
        self.assertEqual(stored_job.evidence_snapshot.start_time, "2026-11-25T10:00:00Z")
        self.assertEqual(stored_job.evidence_snapshot.baseline_id, "BASE-01")
        self.assertEqual(stored_job.variant, "C")
        self.assertEqual(len(self.app.investigations._repo.jobs), 1)

    def test_snapshot_stability_after_later_telemetry_arrives(self) -> None:
        """Evidence snapshot remains completely stable and immutable when subsequent telemetry arrives."""
        # 1. Ingest initial 3 observations
        for s in range(3):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, tzinfo=timezone.utc)
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z",
                value=63.0,
                event_id=f"evt-snap-init-{s}",
            )

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:05Z"
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertEqual(window.observations_count, 3)

        # 2. Create investigation job
        job = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key="idemp-snap-stability",
            baseline_id="BASE-STABLE-01",
            baseline_version="1.0.0",
        )
        self.assertIsNotNone(job)
        initial_snap = job.evidence_snapshot
        self.assertEqual(initial_snap.observations_count, 3)
        self.assertEqual(
            initial_snap.event_ids,
            ("evt-snap-init-0", "evt-snap-init-1", "evt-snap-init-2"),
        )

        # 3. New telemetry arrives after job creation (later timestamps, and within window bounds after cutoff)
        self.current_time = datetime(2026, 11, 25, 10, 0, 8, tzinfo=timezone.utc)
        self._ingest_live_reading(
            observed_at="2026-11-25T10:00:06Z",
            value=85.0,  # High fault reading
            event_id="evt-snap-late-after-cutoff",
        )
        self.current_time = datetime(2026, 11, 25, 10, 0, 20, tzinfo=timezone.utc)
        self._ingest_live_reading(
            observed_at="2026-11-25T10:00:18Z",
            value=90.0,
            event_id="evt-snap-future-reading",
        )

        # Telemetry history now has 5 observations
        self.assertEqual(len(self.app.telemetry.get_observations()), 5)

        # 4. Verify that the job's stored snapshot has NOT mutated or absorbed new telemetry
        stored_job = self.app.get_investigation_job(job.job_id, session_token=self.token_a)
        self.assertIsNotNone(stored_job)
        snap_after = stored_job.evidence_snapshot

        self.assertEqual(snap_after.observations_count, 3)
        self.assertEqual(
            snap_after.event_ids,
            ("evt-snap-init-0", "evt-snap-init-1", "evt-snap-init-2"),
        )
        self.assertNotIn("evt-snap-late-after-cutoff", snap_after.event_ids)
        self.assertNotIn("evt-snap-future-reading", snap_after.event_ids)
        self.assertEqual(snap_after, initial_snap)

    def test_invalid_evidence_rejected_without_job_or_idempotency_entry(self) -> None:
        """Invalid evidence is rejected before writing a job or an idempotency entry."""
        # 1. Ingest telemetry readings within window
        for s in range(5):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, tzinfo=timezone.utc)
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z",
                value=63.0 + s * 0.5,
                event_id=f"evt-inv-{s}",
            )

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:12Z"
        valid_window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(valid_window)
        self.assertEqual(valid_window.observations_count, 5)

        # Ensure repository is empty before invalid attempts
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 1: Fabricated observation reference
        fabricated_refs = list(valid_window.references)
        fabricated_refs.append(
            ObservationReference(
                source_id=self.source_id,
                run_scope="live",
                event_id="evt-fabricated-fake",
                provenance="simulated",
                profile_version="1.0.0",
            )
        )
        fake_ref_window = dataclasses.replace(valid_window, references=tuple(fabricated_refs))
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=fake_ref_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-1",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("Invalid evidence: window references do not match", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 2: Out-of-bounds observation reference (manually included observation outside window)
        self.current_time = datetime(2026, 11, 25, 10, 0, 20, tzinfo=timezone.utc)
        self._ingest_live_reading("2026-11-25T10:00:20Z", 65.0, "evt-outside-window")
        out_bounds_refs = list(valid_window.references)
        out_bounds_refs.append(
            ObservationReference(
                source_id=self.source_id,
                run_scope="live",
                event_id="evt-outside-window",
                provenance="simulated",
                profile_version="1.0.0",
            )
        )
        out_bounds_window = dataclasses.replace(valid_window, references=tuple(out_bounds_refs))
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=out_bounds_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-2",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("Invalid evidence: window references do not match", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 3: Reference received after cutoff time
        self.current_time = datetime(2026, 11, 25, 10, 0, 15, tzinfo=timezone.utc)
        self._ingest_live_reading("2026-11-25T10:00:06Z", 66.0, "evt-late-receipt")
        late_refs = list(valid_window.references)
        late_refs.append(
            ObservationReference(
                source_id=self.source_id,
                run_scope="live",
                event_id="evt-late-receipt",
                provenance="simulated",
                profile_version="1.0.0",
            )
        )
        late_window = dataclasses.replace(valid_window, references=tuple(late_refs))
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=late_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-3",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("Invalid evidence: window references do not match", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 4: Inverted time bounds (start_time >= end_time)
        inverted_window = dataclasses.replace(
            valid_window,
            start_time="2026-11-25T10:00:10Z",
            end_time="2026-11-25T10:00:00Z",
        )
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=inverted_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-4",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("Invalid evidence window time bounds", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 5: Unverified baseline ID/version
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=valid_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-5",
                baseline_id="BASE-UNKNOWN-XYZ",
                baseline_version="1.0.0",
            )
        self.assertIn("Unverified baseline: record 'BASE-UNKNOWN-XYZ' version '1.0.0' not found", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 6: Baseline belonging to another machine
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=valid_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-6",
                baseline_id="BASE-FOREIGN-01",
                baseline_version="1.0.0",
            )
        self.assertIn("belongs to machine 'machine-foreign-01', not 'machine-motor-01'", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 7: Baseline for a different channel
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=valid_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-7",
                baseline_id="BASE-RPM-01",
                baseline_version="1.0.0",
            )
        self.assertIn("is for channel 'rpm', not 'temperature'", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 8: Disagreeing / unverified configuration version
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=valid_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-8",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
                configuration_version="9.9.9",
            )
        self.assertIn("Mismatched configuration version: supplied '9.9.9' disagrees with verified evidence configuration version '1.0.0'", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 9: Conflicting provenance supplied by caller
        conflicting_prov_window = dataclasses.replace(valid_window, source_provenance="hardware")
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=conflicting_prov_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-9",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("conflicts with stored observation provenance", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # Check 10: Conflicting profile version supplied by caller
        conflicting_prof_window = dataclasses.replace(valid_window, profile_version="2.0.0")
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=conflicting_prof_window,
                session_token=self.token_a,
                idempotency_key="idemp-inv-10",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("conflicts with stored observation profile_version", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

    def test_metadata_derived_from_stored_records(self) -> None:
        """Provenance, profile version, and configuration version are derived from stored records."""
        # 1. Ingest telemetry
        for s in range(3):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, tzinfo=timezone.utc)
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z",
                value=64.0,
                event_id=f"evt-meta-{s}",
            )

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:05Z"
        cutoff_time = "2026-11-25T10:00:05Z"
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        # Even if window metadata fields were None, the backend derives them from stored observations
        window_with_none_meta = dataclasses.replace(
            window,
            source_provenance=None,
            profile_version=None,
        )

        job = self.app.create_investigation_job(
            window=window_with_none_meta,
            session_token=self.token_a,
            idempotency_key="idemp-derived-meta-1",
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
            configuration_version=None,
        )

        self.assertIsNotNone(job)
        snap = job.evidence_snapshot
        self.assertEqual(snap.source_provenance, "simulated")
        self.assertEqual(snap.profile_version, "1.0.0")
        self.assertEqual(snap.configuration_version, "1.0.0")
        self.assertEqual(snap.baseline_id, "BASE-TEMP-01")
        self.assertEqual(snap.baseline_version, "1.0.0")
        self.assertEqual(snap.observations_count, 3)

    def test_authorization_before_evidence_access(self) -> None:
        """Enforces caller authorization strictly before accessing telemetry evidence or job storage."""
        # 1. Ingest telemetry
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-auth-check-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(window)

        # Set up spy on get_observations
        call_count = 0
        original_get_observations = self.app.telemetry.get_observations

        def spy_get_observations(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return original_get_observations(*args, **kwargs)

        self.app.telemetry.get_observations = spy_get_observations

        # 1. Omitted token -> returns None without calling get_observations
        res1 = self.app.create_investigation_job(
            window=window,
            session_token=None,
            idempotency_key="idemp-no-token",
        )
        self.assertIsNone(res1)
        self.assertEqual(call_count, 0)
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # 2. Invalid session token -> returns None without calling get_observations
        res2 = self.app.create_investigation_job(
            window=window,
            session_token="non-existent-token",
            idempotency_key="idemp-bad-token",
        )
        self.assertIsNone(res2)
        self.assertEqual(call_count, 0)
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # 3. Foreign organization caller -> returns None without calling get_observations
        res3 = self.app.create_investigation_job(
            window=window,
            session_token=self.token_b,
            idempotency_key="idemp-foreign-token",
        )
        self.assertIsNone(res3)
        self.assertEqual(call_count, 0)
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # 4. Unknown machine window -> returns None without calling get_observations
        unknown_machine_window = dataclasses.replace(window, machine_id="unknown-machine-999")
        res4 = self.app.create_investigation_job(
            window=unknown_machine_window,
            session_token=self.token_a,
            idempotency_key="idemp-unknown-machine",
        )
        self.assertIsNone(res4)
        self.assertEqual(call_count, 0)
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

        # 5. Finally, authorized call -> accesses telemetry and creates job
        res5 = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key="idemp-auth-verified",
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
        )
        self.assertIsNotNone(res5)
        self.assertEqual(call_count, 1)  # Called exactly once during backend verification
        self.assertEqual(len(self.app.investigations._repo.jobs), 1)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 1)

    def test_registered_but_mismatched_configuration_rejected(self) -> None:
        """A supplied configuration version that is genuinely registered on the machine but disagrees with evidence is rejected."""
        # 1. Ingest telemetry under default profile version 1.0.0
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-reg-cfg-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(window)
        self.assertEqual(window.profile_version, "1.0.0")

        # 2. Register a genuinely valid profile version 2.0.0 on this machine
        profile_v2 = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="2.0.0",
            expected_reporting_interval_seconds=2.0,
        )
        self.app.telemetry.register_channel_profile(profile_v2, machine_id=self.machine_id)
        # Verify it is registered on machine
        self.assertIsNotNone(
            self.app.telemetry.get_channel_profile("temperature", machine_id=self.machine_id, version="2.0.0")
        )

        # 3. Attempt to create job supplying configuration_version="2.0.0" when evidence is from "1.0.0"
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window,
                session_token=self.token_a,
                idempotency_key="idemp-mismatch-cfg",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
                configuration_version="2.0.0",
            )
        self.assertIn(
            "Mismatched configuration version: supplied '2.0.0' disagrees with verified evidence configuration version '1.0.0'",
            str(ctx.exception),
        )

        # Storage and idempotency mapping must be completely unchanged
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

    def test_same_machine_and_channel_baseline_with_mismatched_profile_rejected(self) -> None:
        """A baseline for the same machine and channel but with a mismatched profile is rejected."""
        # 1. Ingest telemetry under profile version 1.0.0
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-prof-mismatch-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(window)
        self.assertEqual(window.profile_version, "1.0.0")

        # 2. Register profile version 2.0.0 and fit/review/activate baseline with profile_version="2.0.0"
        profile_v2 = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="2.0.0",
            expected_reporting_interval_seconds=2.0,
        )
        self.app.telemetry.register_channel_profile(profile_v2, machine_id=self.machine_id)
        self._create_and_save_baseline(
            baseline_id="BASE-MISMATCH-PROF-01",
            version="1.0.0",
            channel="temperature",
            profile_version="2.0.0",
            activate=True,
        )

        # Baseline exists, belongs to same machine and channel, and is active
        stored_base = self.app.baselines.get_candidate("BASE-MISMATCH-PROF-01", "1.0.0")
        self.assertIsNotNone(stored_base)
        self.assertEqual(stored_base.machine_id, self.machine_id)
        self.assertEqual(stored_base.channel, "temperature")
        self.assertEqual(stored_base.profile_version, "2.0.0")
        self.assertEqual(stored_base.status, "active")

        # 3. Create job specifying this baseline against 1.0.0 evidence window
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window,
                session_token=self.token_a,
                idempotency_key="idemp-mismatch-prof",
                baseline_id="BASE-MISMATCH-PROF-01",
                baseline_version="1.0.0",
            )
        self.assertIn(
            "Mismatched baseline profile: baseline profile version '2.0.0' does not match verified evidence profile version '1.0.0'",
            str(ctx.exception),
        )

        # Storage and idempotency mapping must remain completely unchanged
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

    def test_unreviewed_baseline_rejected(self) -> None:
        """An unreviewed baseline candidate cannot be used to create an investigation job."""
        # 1. Ingest telemetry
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-unreviewed-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        # 2. Fit and save baseline candidate WITHOUT review or activation
        self._create_and_save_baseline(
            baseline_id="BASE-UNREVIEWED-CANDIDATE",
            version="1.0.0",
            review=False,
            activate=False,
        )
        stored_base = self.app.baselines.get_candidate("BASE-UNREVIEWED-CANDIDATE", "1.0.0")
        self.assertIsNotNone(stored_base)
        self.assertEqual(stored_base.review_status, "unreviewed")
        self.assertEqual(stored_base.status, "candidate")

        # 3. Attempt to create job with unreviewed baseline
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window,
                session_token=self.token_a,
                idempotency_key="idemp-unreviewed",
                baseline_id="BASE-UNREVIEWED-CANDIDATE",
                baseline_version="1.0.0",
            )
        self.assertIn(
            "Unapproved baseline: baseline 'BASE-UNREVIEWED-CANDIDATE' version '1.0.0' has not been approved",
            str(ctx.exception),
        )

        # Storage and idempotency mapping must remain completely unchanged
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

    def test_approved_but_unactivated_baseline_rejected(self) -> None:
        """A baseline that was approved but never activated cannot be used to create an investigation job."""
        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-approved-unact-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        # Fit, save, and review baseline, but DO NOT activate
        self._create_and_save_baseline(
            baseline_id="BASE-APPROVED-NOT-ACTIVATED",
            version="1.0.0",
            review=True,
            activate=False,
        )
        stored_base = self.app.baselines.get_candidate("BASE-APPROVED-NOT-ACTIVATED", "1.0.0")
        self.assertIsNotNone(stored_base)
        self.assertEqual(stored_base.review_status, "approved")
        self.assertEqual(stored_base.status, "approved")
        self.assertIsNone(stored_base.activated_at)

        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window,
                session_token=self.token_a,
                idempotency_key="idemp-approved-unactivated",
                baseline_id="BASE-APPROVED-NOT-ACTIVATED",
                baseline_version="1.0.0",
            )
        self.assertIn("has not been activated", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)
        self.assertEqual(len(self.app.investigations._repo.by_idempotency_key), 0)

    def test_compatible_retired_baseline_allowed_for_historical_jobs(self) -> None:
        """A previously activated baseline that is now retired is allowed for historical jobs if its profile matches."""
        # BASE-01 was activated and then retired when BASE-STABLE-01 was activated
        base_01 = self.app.baselines.get_candidate("BASE-01", "1.0.0")
        self.assertIsNotNone(base_01)
        self.assertEqual(base_01.status, "retired")
        self.assertEqual(base_01.review_status, "approved")
        self.assertIsNotNone(base_01.activated_at)
        self.assertEqual(base_01.profile_version, "1.0.0")

        self._ingest_live_reading("2026-11-25T10:00:00Z", 63.0, "evt-hist-0")
        window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T10:00:00Z",
            end_time="2026-11-25T10:00:10Z",
            cutoff_time="2026-11-25T10:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )

        job = self.app.create_investigation_job(
            window=window,
            session_token=self.token_a,
            idempotency_key="idemp-historical-retired",
            baseline_id="BASE-01",
            baseline_version="1.0.0",
        )
        self.assertIsNotNone(job)
        self.assertEqual(job.evidence_snapshot.baseline_id, "BASE-01")
        self.assertEqual(job.evidence_snapshot.baseline_version, "1.0.0")
        self.assertEqual(job.evidence_snapshot.configuration_version, "1.0.0")

    def test_empty_or_mixed_profile_evidence_leaves_configuration_version_unset(self) -> None:
        """Empty or mixed-profile evidence leaves configuration_version unset, and rejects supplied versions."""
        # Case A: Empty evidence window (0 observations)
        empty_window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T11:00:00Z",
            end_time="2026-11-25T11:00:10Z",
            cutoff_time="2026-11-25T11:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(empty_window)
        self.assertEqual(empty_window.observations_count, 0)
        self.assertIsNone(empty_window.profile_version)

        # Supplying configuration_version on empty evidence is rejected
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=empty_window,
                session_token=self.token_a,
                idempotency_key="idemp-empty-supplied-cfg",
                configuration_version="1.0.0",
            )
        self.assertIn("disagrees with evidence (evidence is empty or mixed-profile)", str(ctx.exception))
        self.assertEqual(len(self.app.investigations._repo.jobs), 0)

        # Unset configuration_version on empty evidence succeeds and leaves configuration_version unset
        empty_job = self.app.create_investigation_job(
            window=empty_window,
            session_token=self.token_a,
            idempotency_key="idemp-empty-unset-cfg",
            configuration_version=None,
        )
        self.assertIsNotNone(empty_job)
        self.assertIsNone(empty_job.evidence_snapshot.configuration_version)
        self.assertIsNone(empty_job.evidence_snapshot.profile_version)

        # Case B: Mixed-profile evidence window
        # Ingest reading 1 under default 1.0.0
        self._ingest_live_reading("2026-11-25T12:00:00Z", 63.0, "evt-mixed-prof-1")
        # Register and ingest reading 2 under 2.0.0
        profile_v2 = dataclasses.replace(
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            version="2.0.0",
            expected_reporting_interval_seconds=2.0,
        )
        self.app.telemetry.register_channel_profile(profile_v2, machine_id=self.machine_id)
        self._ingest_live_reading("2026-11-25T12:00:02Z", 64.0, "evt-mixed-prof-2")

        mixed_window = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time="2026-11-25T12:00:00Z",
            end_time="2026-11-25T12:00:10Z",
            cutoff_time="2026-11-25T12:00:10Z",
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(mixed_window)
        self.assertEqual(mixed_window.observations_count, 2)
        # Because readings have differing profile versions ("1.0.0" and "2.0.0"), window profile_version is None
        self.assertIsNone(mixed_window.profile_version)

        # Supplying configuration_version on mixed evidence is rejected
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=mixed_window,
                session_token=self.token_a,
                idempotency_key="idemp-mixed-supplied-cfg",
                configuration_version="1.0.0",
            )
        self.assertIn("disagrees with evidence (evidence is empty or mixed-profile)", str(ctx.exception))

        # Unset configuration_version on mixed evidence succeeds and leaves configuration_version unset
        mixed_job = self.app.create_investigation_job(
            window=mixed_window,
            session_token=self.token_a,
            idempotency_key="idemp-mixed-unset-cfg",
            configuration_version=None,
        )
        self.assertIsNotNone(mixed_job)
        self.assertIsNone(mixed_job.evidence_snapshot.configuration_version)
        self.assertIsNone(mixed_job.evidence_snapshot.profile_version)

    def test_identical_retry_succeeds_after_new_eligible_reading_arrives_before_cutoff(self) -> None:
        """Identical retry before/after cutoff returns original job even when another eligible reading arrives before cutoff."""
        # 1. Ingest two initial readings received before cutoff (10:00:12Z)
        for s in range(2):
            self.current_time = datetime(2026, 11, 25, 10, 0, s, tzinfo=timezone.utc)
            self._ingest_live_reading(
                observed_at=f"2026-11-25T10:00:0{s}Z",
                value=63.0 + s * 0.2,
                event_id=f"evt-cutoff-race-{s}",
            )

        start_time = "2026-11-25T10:00:00Z"
        end_time = "2026-11-25T10:00:10Z"
        cutoff_time = "2026-11-25T10:00:12Z"
        window1 = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertIsNotNone(window1)
        self.assertEqual(window1.observations_count, 2)

        # 2. Create original job at 10:00:05Z (before cutoff)
        self.current_time = datetime(2026, 11, 25, 10, 0, 5, tzinfo=timezone.utc)
        idempotency_key = "idemp-pre-cutoff-retry"
        job1 = self.app.create_investigation_job(
            window=window1,
            session_token=self.token_a,
            idempotency_key=idempotency_key,
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
            configuration_version=None,
            variant="C",
        )
        self.assertIsNotNone(job1)
        self.assertEqual(job1.created_at, "2026-11-25T10:00:05+00:00")
        self.assertEqual(
            job1.evidence_snapshot.event_ids,
            ("evt-cutoff-race-0", "evt-cutoff-race-1"),
        )

        # 3. Another eligible reading arrives at 10:00:08Z (observed_at=10:00:07Z, received_at <= cutoff_time)
        self.current_time = datetime(2026, 11, 25, 10, 0, 8, tzinfo=timezone.utc)
        self._ingest_live_reading(
            observed_at="2026-11-25T10:00:07Z",
            value=64.0,
            event_id="evt-cutoff-race-2",
        )

        # Confirm rebuilding now includes all 3 readings
        window2 = self.app.build_evidence_window(
            machine_id=self.machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            run_scope="live",
            channel="temperature",
            session_token=self.token_a,
        )
        self.assertEqual(window2.observations_count, 3)

        # Spy on telemetry.get_observations to verify retry checks idempotency before rebuilding evidence
        obs_calls = 0
        orig_get_obs = self.app.telemetry.get_observations

        def spy_get_obs(*args, **kwargs):
            nonlocal obs_calls
            obs_calls += 1
            return orig_get_obs(*args, **kwargs)

        self.app.telemetry.get_observations = spy_get_obs

        # 4. Identical retry at 10:00:09Z returns original job, creation timestamp, and frozen 2-reading snapshot
        self.current_time = datetime(2026, 11, 25, 10, 0, 9, tzinfo=timezone.utc)
        job_retry = self.app.create_investigation_job(
            window=window1,
            session_token=self.token_a,
            idempotency_key=idempotency_key,
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
            configuration_version=None,
            variant="C",
        )
        self.assertEqual(obs_calls, 0)
        self.assertEqual(job_retry, job1)
        self.assertEqual(job_retry.job_id, job1.job_id)
        self.assertEqual(job_retry.created_at, "2026-11-25T10:00:05+00:00")
        self.assertEqual(
            job_retry.evidence_snapshot.event_ids,
            ("evt-cutoff-race-0", "evt-cutoff-race-1"),
        )
        self.assertEqual(len(self.app.investigations._repo.jobs), 1)

        # 5. Changed inputs under same key (rebuilt window2 with 3 readings, or changed version/variant) are rejected
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window2,
                session_token=self.token_a,
                idempotency_key=idempotency_key,
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
                configuration_version=None,
                variant="C",
            )
        self.assertIn("Conflicting payload", str(ctx.exception))
        self.assertEqual(obs_calls, 0)

        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window1,
                session_token=self.token_a,
                idempotency_key=idempotency_key,
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
                configuration_version="1.0.0",
                variant="C",
            )
        self.assertIn("Conflicting payload", str(ctx.exception))

        # 6. A new idempotency key still runs full evidence validation:
        # Stale 2-reading window1 is rejected against current 3-reading telemetry before cutoff
        with self.assertRaises(ValueError) as ctx:
            self.app.create_investigation_job(
                window=window1,
                session_token=self.token_a,
                idempotency_key="idemp-new-job-stale-window",
                baseline_id="BASE-TEMP-01",
                baseline_version="1.0.0",
            )
        self.assertIn("Invalid evidence: window references do not match", str(ctx.exception))
        self.assertEqual(obs_calls, 1)

        # Current 3-reading window2 with new key passes full validation and creates second job
        job_new = self.app.create_investigation_job(
            window=window2,
            session_token=self.token_a,
            idempotency_key="idemp-new-job-current-window",
            baseline_id="BASE-TEMP-01",
            baseline_version="1.0.0",
        )
        self.assertEqual(obs_calls, 2)
        self.assertIsNotNone(job_new)
        self.assertNotEqual(job_new.job_id, job1.job_id)
        self.assertEqual(job_new.evidence_snapshot.observations_count, 3)

        # 7. Original job remains intact
        stored_job1 = self.app.get_investigation_job(job1.job_id, session_token=self.token_a)
        self.assertEqual(stored_job1, job1)



if __name__ == "__main__":
    unittest.main()
