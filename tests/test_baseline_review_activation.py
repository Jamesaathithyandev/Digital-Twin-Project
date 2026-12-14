"""Tests for Baseline Candidate Review, Activation, and Historical Versioning.

CDT Stage 05 · Checkpoint 05J (Document 008 §6 & Document 010 §5 & Document 032 Stage 05):
- Keeps candidate creation and storage together in the internal fitting workflow.
- Requires reviewed training records assembled by trusted project code.
- Enforces that every saved candidate starts unreviewed.
- Requires an authorized reviewer in the machine's owning organization to approve a candidate before activation.
- Records reviewer user ID, timestamp, and review rationale.
- Activates an approved candidate by baseline ID and version.
- Preserves training window and episode references permanently.
- Retains the previous version for historical review (transitioned to 'retired') without rewriting older records.
- Verifies:
    * Fitter-to-save-to-review-to-activate path preserves fitted statistics and training references.
    * Duplicate baseline version save is rejected.
    * Unreviewed candidate cannot activate (raises ValueError).
    * Rejected candidate cannot activate (raises ValueError).
    * Foreign caller cannot review or activate candidate (access denied / returns None).
    * Approved version activates cleanly and archives prior active version.
    * Older versions retain original statistical values, references, and timestamps without mutation.
    * Pre-approved test fixtures saved into storage start unreviewed and cannot bypass review.
- Preserves 05G–05I regression fixtures fixed.
- Stops before connecting active baseline to live telemetry or diagnostic jobs.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from typing import List, Sequence

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import (
    BaselineCandidate,
    CandidateWindowRecord,
)
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary


class TestBaselineReviewActivation(unittest.TestCase):
    """Unit and integration test suite for baseline review, activation, and versioning (Checkpoint 05J)."""

    def setUp(self) -> None:
        self.app = DigitalTwinApp()

        # Controllable clock initialized first
        self.current_time = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
        self.app.set_clock(lambda: self.current_time)

        # Organization A (owner) & Admin / Reviewer
        self.org_a = "org-alpha-corp"
        self.admin_a = "user-admin-alpha"
        self.app.register_organization(self.org_a, "Alpha Corp")
        self.app.register_user(self.admin_a, "admin@alpha.example", "Alpha Admin")
        self.app.set_user_credentials(self.admin_a, "pass-alpha")
        self.app.add_user_to_organization(self.admin_a, self.org_a, role="organization_admin")
        self.session_a = self.app.sign_in(self.admin_a, "pass-alpha")
        self.token_a = self.session_a.session_token

        # Organization B (foreign) & Admin
        self.org_b = "org-beta-corp"
        self.admin_b = "user-admin-beta"
        self.app.register_organization(self.org_b, "Beta Corp")
        self.app.register_user(self.admin_b, "admin@beta.example", "Beta Admin")
        self.app.set_user_credentials(self.admin_b, "pass-beta")
        self.app.add_user_to_organization(self.admin_b, self.org_b, role="organization_admin")
        self.session_b = self.app.sign_in(self.admin_b, "pass-beta")
        self.token_b = self.session_b.session_token

        # Machine registered under Organization A
        self.machine_id = "machine-motor-05j"
        self.app.register_machine(
            self.machine_id,
            self.org_a,
            "Monitored Induction Motor 05J",
            session_token=self.token_a,
        )

        # Baseline specifications
        self.baseline_id = "BASE-MOTOR-05J-TEMP"
        self.operating_regime = "nominal"
        self.channel = "temperature"
        self.profile_version = "1.0.0"

    def _create_reviewed_training_windows(
        self,
        medians: Sequence[float] = (62.30, 62.95, 63.70),
        tag: str = "v1",
    ) -> List[CandidateWindowRecord]:
        """Assemble reviewed healthy training records using trusted project structures."""
        windows: List[CandidateWindowRecord] = []
        for i, med in enumerate(medians, 1):
            summary = TemperatureWindowSummary(
                status="sufficient",
                machine_id=self.machine_id,
                run_scope=f"replay-train-{tag}-ep{i}",
                channel=self.channel,
                window_bounds=(f"2026-11-25T10:0{i}:00Z", f"2026-11-25T10:0{i}:10Z"),
                expected_slot_count=10,
                valid_slot_count=10,
                coverage=1.0,
                median_celsius=med,
                selected_readings_count=10,
            )
            record = CandidateWindowRecord(
                window_id=f"win-{tag}-{i}",
                episode_id=f"ep-{tag}-{i}",
                machine_id=self.machine_id,
                operating_regime=self.operating_regime,
                channel=self.channel,
                profile_version=self.profile_version,
                health_status="healthy",
                review_status="reviewed",
                summary=summary,
            )
            windows.append(record)
        return windows

    def _fit_and_save_candidate(
        self,
        version: str = "1.0.0",
        medians: Sequence[float] = (62.30, 62.95, 63.70),
        tag: str = "v1",
        session_token: str | None = None,
    ) -> BaselineCandidate | None:
        """Create and store a candidate via the internal fitting workflow."""
        token = session_token if session_token is not None else self.token_a
        windows = self._create_reviewed_training_windows(medians=medians, tag=tag)
        return self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            baseline_id=self.baseline_id,
            version=version,
            session_token=token,
            save=True,
        )

    def test_fitter_to_save_to_review_to_activate_preserves_statistics_and_references(self) -> None:
        """The complete internal fitter -> save -> review -> activate path preserves statistics and references."""
        # 1. Fit and save candidate via internal fitting workflow
        windows = self._create_reviewed_training_windows(medians=(62.30, 62.95, 63.70), tag="fit1")
        saved = self.app.fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            min_episodes=3,
            baseline_id=self.baseline_id,
            version="1.0.0",
            session_token=self.token_a,
            save=True,
        )

        self.assertIsNotNone(saved)
        self.assertEqual(saved.baseline_id, self.baseline_id)
        self.assertEqual(saved.version, "1.0.0")
        self.assertEqual(saved.status, "candidate")
        self.assertEqual(saved.review_status, "unreviewed")
        self.assertTrue(saved.is_candidate)
        self.assertFalse(saved.is_active)
        self.assertFalse(saved.is_approved)

        # Verify fitted statistics and training references
        self.assertEqual(saved.median, 62.95)
        self.assertAlmostEqual(saved.mad, 0.65, places=4)
        self.assertEqual(saved.scale_floor, 0.5)
        self.assertEqual(saved.training_window_ids, ("win-fit1-1", "win-fit1-2", "win-fit1-3"))
        self.assertEqual(saved.training_episode_ids, ("ep-fit1-1", "ep-fit1-2", "ep-fit1-3"))

        # 2. Authorized reviewer in the machine's organization approves candidate
        self.current_time = datetime(2026, 11, 25, 10, 30, 0, tzinfo=timezone.utc)
        rationale = "Candidate evaluated across 3 healthy development episodes with 0 false alerts and 12s confirmation delay."

        reviewed = self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="1.0.0",
            decision="approved",
            rationale=rationale,
            session_token=self.token_a,
        )

        self.assertIsNotNone(reviewed)
        self.assertEqual(reviewed.status, "approved")
        self.assertEqual(reviewed.review_status, "approved")
        self.assertTrue(reviewed.is_approved)
        self.assertFalse(reviewed.is_active)
        self.assertEqual(reviewed.reviewer_user_id, self.admin_a)
        self.assertEqual(reviewed.reviewed_at, "2026-11-25T10:30:00+00:00")
        self.assertEqual(reviewed.review_rationale, rationale)
        # Statistics and references remain identical on reviewed candidate
        self.assertEqual(reviewed.median, saved.median)
        self.assertEqual(reviewed.mad, saved.mad)
        self.assertEqual(reviewed.training_window_ids, saved.training_window_ids)
        self.assertEqual(reviewed.training_episode_ids, saved.training_episode_ids)

        # 3. Activate the approved candidate
        self.current_time = datetime(2026, 11, 25, 10, 45, 0, tzinfo=timezone.utc)
        activated = self.app.activate_baseline(
            baseline_id=self.baseline_id,
            version="1.0.0",
            session_token=self.token_a,
        )

        self.assertIsNotNone(activated)
        self.assertEqual(activated.status, "active")
        self.assertTrue(activated.is_active)
        self.assertEqual(activated.activated_by, self.admin_a)
        self.assertEqual(activated.activated_at, "2026-11-25T10:45:00+00:00")
        self.assertIsNone(activated.previous_version)

        # 4. Lookup active baseline and verify all fitted statistics and references are preserved
        active = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )

        self.assertIsNotNone(active)
        self.assertEqual(active.baseline_id, self.baseline_id)
        self.assertEqual(active.version, "1.0.0")
        self.assertEqual(active.status, "active")
        self.assertEqual(active.median, saved.median)
        self.assertEqual(active.mad, saved.mad)
        self.assertEqual(active.scale_floor, saved.scale_floor)
        self.assertEqual(active.training_window_ids, saved.training_window_ids)
        self.assertEqual(active.training_episode_ids, saved.training_episode_ids)
        self.assertEqual(active.reviewer_user_id, self.admin_a)
        self.assertEqual(active.review_rationale, rationale)

    def test_duplicate_baseline_version_rejected_by_internal_fitter(self) -> None:
        """Fitting and saving a duplicate baseline version is rejected with ValueError."""
        self._fit_and_save_candidate(version="1.0.0", tag="dup1")

        # Attempting to fit and save duplicate version "1.0.0" raises ValueError
        with self.assertRaises(ValueError) as ctx:
            self._fit_and_save_candidate(version="1.0.0", tag="dup2")
        self.assertIn("already exists", str(ctx.exception))

    def test_unreviewed_candidate_cannot_activate(self) -> None:
        """An unreviewed candidate cannot activate (raises ValueError)."""
        self._fit_and_save_candidate(version="1.0.0")

        with self.assertRaises(ValueError) as ctx:
            self.app.activate_baseline(
                baseline_id=self.baseline_id,
                version="1.0.0",
                session_token=self.token_a,
            )
        self.assertIn("Requires approval by an authorized reviewer", str(ctx.exception))

        # Active baseline remains None
        active = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNone(active)

    def test_rejected_candidate_cannot_activate(self) -> None:
        """A candidate rejected by a reviewer cannot activate (raises ValueError)."""
        self._fit_and_save_candidate(version="1.0.0")

        # Reviewer rejects candidate (45 minutes later, within session TTL)
        self.current_time = datetime(2026, 11, 25, 10, 45, 0, tzinfo=timezone.utc)
        rejected = self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="1.0.0",
            decision="rejected",
            rationale="Unexplained baseline variance during pilot startup.",
            session_token=self.token_a,
        )
        self.assertIsNotNone(rejected)
        self.assertEqual(rejected.status, "rejected")
        self.assertEqual(rejected.review_status, "rejected")
        self.assertTrue(rejected.is_rejected)

        # Attempting activation of rejected candidate raises ValueError
        with self.assertRaises(ValueError) as ctx:
            self.app.activate_baseline(
                baseline_id=self.baseline_id,
                version="1.0.0",
                session_token=self.token_a,
            )
        self.assertIn("Cannot activate rejected baseline", str(ctx.exception))

        # Active baseline remains None
        active = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNone(active)

    def test_foreign_caller_cannot_review_or_activate_candidate(self) -> None:
        """A foreign caller (from another organization) cannot review or activate a candidate."""
        self._fit_and_save_candidate(version="1.0.0")

        # Foreign caller attempts to review -> access denied (returns None)
        denied_review = self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="1.0.0",
            decision="approved",
            rationale="Unauthorized cross-tenant approval attempt",
            session_token=self.token_b,
        )
        self.assertIsNone(denied_review)

        # Candidate remains unreviewed
        stored = self.app.get_baseline_version(self.baseline_id, "1.0.0", session_token=self.token_a)
        self.assertIsNotNone(stored)
        self.assertEqual(stored.review_status, "unreviewed")

        # Now approve with authorized caller
        self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="1.0.0",
            decision="approved",
            rationale="Authorized approval",
            session_token=self.token_a,
        )

        # Foreign caller attempts to activate -> access denied (returns None)
        denied_activation = self.app.activate_baseline(
            baseline_id=self.baseline_id,
            version="1.0.0",
            session_token=self.token_b,
        )
        self.assertIsNone(denied_activation)

        # Baseline remains unactivated
        active = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNone(active)

    def test_approved_version_activates_cleanly_and_retains_previous_version_without_rewriting(self) -> None:
        """Activate approved version v1.0.0, then activate approved v2.0.0, retaining v1.0.0 intact."""
        # 1. Fit and store v1.0.0
        self._fit_and_save_candidate(
            version="1.0.0",
            medians=(62.30, 62.95, 63.70),
            tag="v1",
        )

        # Approve v1.0.0
        self.current_time = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
        self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="1.0.0",
            decision="approved",
            rationale="Initial baseline approved after pilot tuning.",
            session_token=self.token_a,
        )

        # Activate v1.0.0
        self.current_time = datetime(2026, 11, 25, 10, 15, 0, tzinfo=timezone.utc)
        v1_active = self.app.activate_baseline(
            baseline_id=self.baseline_id,
            version="1.0.0",
            session_token=self.token_a,
        )

        self.assertIsNotNone(v1_active)
        self.assertEqual(v1_active.status, "active")
        self.assertTrue(v1_active.is_active)
        self.assertEqual(v1_active.activated_by, self.admin_a)
        self.assertEqual(v1_active.activated_at, "2026-11-25T10:15:00+00:00")
        self.assertIsNone(v1_active.previous_version)
        self.assertEqual(v1_active.training_window_ids, ("win-v1-1", "win-v1-2", "win-v1-3"))
        self.assertEqual(v1_active.training_episode_ids, ("ep-v1-1", "ep-v1-2", "ep-v1-3"))

        # Verify active baseline lookup returns v1.0.0
        active_lookup = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(active_lookup)
        self.assertEqual(active_lookup.version, "1.0.0")
        self.assertEqual(active_lookup.median, 62.95)

        # 2. Fit and store v2.0.0 (updated reference fitted after seasonal ambient recalibration)
        self._fit_and_save_candidate(
            version="2.0.0",
            medians=(62.50, 63.20, 63.90),
            tag="v2",
        )

        # Approve v2.0.0
        self.current_time = datetime(2026, 11, 26, 9, 0, 0, tzinfo=timezone.utc)
        self.token_a = self.app.sign_in(self.admin_a, "pass-alpha").session_token
        self.app.review_baseline_candidate(
            baseline_id=self.baseline_id,
            version="2.0.0",
            decision="approved",
            rationale="Recalibrated baseline for winter season operation.",
            session_token=self.token_a,
        )

        # Activate v2.0.0
        self.current_time = datetime(2026, 11, 26, 9, 30, 0, tzinfo=timezone.utc)
        v2_active = self.app.activate_baseline(
            baseline_id=self.baseline_id,
            version="2.0.0",
            session_token=self.token_a,
        )

        self.assertIsNotNone(v2_active)
        self.assertEqual(v2_active.status, "active")
        self.assertEqual(v2_active.version, "2.0.0")
        self.assertEqual(v2_active.previous_version, "1.0.0")
        self.assertEqual(v2_active.activated_at, "2026-11-26T09:30:00+00:00")
        self.assertEqual(v2_active.training_window_ids, ("win-v2-1", "win-v2-2", "win-v2-3"))

        # Verify active lookup now returns v2.0.0
        new_active = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(new_active)
        self.assertEqual(new_active.version, "2.0.0")
        self.assertEqual(new_active.median, 63.20)
        self.assertAlmostEqual(new_active.mad, 0.70, places=4)

        # 3. Verify historical retention: v1.0.0 is retained intact as 'retired' without rewriting statistics
        v1_historical = self.app.get_baseline_version(self.baseline_id, "1.0.0", session_token=self.token_a)
        self.assertIsNotNone(v1_historical)
        self.assertEqual(v1_historical.version, "1.0.0")
        self.assertEqual(v1_historical.status, "retired")
        self.assertTrue(v1_historical.is_retired)
        # Original statistics remain completely untouched
        self.assertEqual(v1_historical.median, 62.95)
        self.assertAlmostEqual(v1_historical.mad, 0.65, places=4)
        self.assertEqual(v1_historical.training_window_ids, ("win-v1-1", "win-v1-2", "win-v1-3"))
        self.assertEqual(v1_historical.training_episode_ids, ("ep-v1-1", "ep-v1-2", "ep-v1-3"))
        self.assertEqual(v1_historical.activated_at, "2026-11-25T10:15:00+00:00")
        self.assertEqual(v1_historical.activated_by, self.admin_a)

        # 4. Verify history listing lists both records
        history = self.app.list_baseline_history(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNotNone(history)
        self.assertEqual(len(history), 2)
        versions = [b.version for b in history]
        self.assertIn("1.0.0", versions)
        self.assertIn("2.0.0", versions)

    def test_invalid_review_arguments_raise_value_error(self) -> None:
        """Invalid decision, empty rationale, or reviewing active baseline raises ValueError."""
        self._fit_and_save_candidate(version="1.0.0")

        # Invalid decision
        with self.assertRaises(ValueError) as ctx:
            self.app.review_baseline_candidate(
                self.baseline_id, "1.0.0", decision="maybe", rationale="Undecided", session_token=self.token_a
            )
        self.assertIn("Review decision must be 'approved' or 'rejected'", str(ctx.exception))

        # Empty rationale
        with self.assertRaises(ValueError) as ctx:
            self.app.review_baseline_candidate(
                self.baseline_id, "1.0.0", decision="approved", rationale="   ", session_token=self.token_a
            )
        self.assertIn("Review rationale must be a non-empty string", str(ctx.exception))

        # Approve and activate
        self.app.review_baseline_candidate(
            self.baseline_id, "1.0.0", decision="approved", rationale="Approved", session_token=self.token_a
        )
        self.app.activate_baseline(self.baseline_id, "1.0.0", session_token=self.token_a)

        # Attempting to review an active baseline raises ValueError
        with self.assertRaises(ValueError) as ctx:
            self.app.review_baseline_candidate(
                self.baseline_id, "1.0.0", decision="rejected", rationale="Too late", session_token=self.token_a
            )
        self.assertIn("Cannot review baseline in status 'active'", str(ctx.exception))

    def test_regression_preapproved_synthetic_fixture_cannot_become_active(self) -> None:
        """Regression test: synthetic fixtures inside test setup with pre-approved flags cannot become active.

        Enforces Document 008 §6 & Document 010 §5:
        Every newly saved candidate starts unreviewed.
        Only the authorized review operation may record approval and stamp reviewer metadata.
        """
        # Construct a synthetic test fixture attempting to carry pre-approved status
        fixture = BaselineCandidate(
            baseline_id="BASE-SYNTHETIC-PREAPPROVED",
            version="1.0.0",
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            channel=self.channel,
            profile_version=self.profile_version,
            feature_name="median_celsius",
            median=62.95,
            mad=0.65,
            training_window_ids=("win-1", "win-2", "win-3"),
            training_episode_ids=("ep-1", "ep-2", "ep-3"),
            window_count=3,
            episode_count=3,
            status="approved",
            review_status="approved",
            reviewer_user_id="spoofed-reviewer-bypass",
            reviewed_at="2026-11-25T10:00:00+00:00",
            review_rationale="Bypassing human review gate",
        )

        # Save synthetic fixture into test-only repository directly inside test setup
        saved = self.app.baselines.save_candidate(fixture)
        self.assertIsNotNone(saved)

        # Verify candidate was strictly sanitized to unreviewed initial state
        self.assertEqual(saved.status, "candidate")
        self.assertEqual(saved.review_status, "unreviewed")
        self.assertFalse(saved.is_approved)
        self.assertTrue(saved.is_candidate)
        self.assertIsNone(saved.reviewer_user_id)
        self.assertIsNone(saved.reviewed_at)
        self.assertIsNone(saved.review_rationale)

        # Attempting to activate immediately without authorized review operation MUST fail
        with self.assertRaises(ValueError) as ctx:
            self.app.activate_baseline(
                baseline_id="BASE-SYNTHETIC-PREAPPROVED",
                version="1.0.0",
                session_token=self.token_a,
            )
        self.assertIn("Requires approval by an authorized reviewer before activation", str(ctx.exception))

        # Active baseline remains None
        active = self.app.get_active_baseline(
            machine_id=self.machine_id,
            operating_regime=self.operating_regime,
            session_token=self.token_a,
        )
        self.assertIsNone(active)

        # Only after legitimate authorized review can it be approved and activated
        self.current_time = datetime(2026, 11, 25, 10, 30, 0, tzinfo=timezone.utc)
        legit_review = self.app.review_baseline_candidate(
            baseline_id="BASE-SYNTHETIC-PREAPPROVED",
            version="1.0.0",
            decision="approved",
            rationale="Legitimate authorized engineering review.",
            session_token=self.token_a,
        )
        self.assertIsNotNone(legit_review)
        self.assertEqual(legit_review.status, "approved")
        self.assertEqual(legit_review.reviewer_user_id, self.admin_a)
        self.assertEqual(legit_review.reviewed_at, "2026-11-25T10:30:00+00:00")

        # Now activation succeeds
        activated = self.app.activate_baseline(
            baseline_id="BASE-SYNTHETIC-PREAPPROVED",
            version="1.0.0",
            session_token=self.token_a,
        )
        self.assertIsNotNone(activated)
        self.assertEqual(activated.status, "active")
        self.assertTrue(activated.is_active)
        self.assertEqual(activated.activated_by, self.admin_a)


if __name__ == "__main__":
    unittest.main()
