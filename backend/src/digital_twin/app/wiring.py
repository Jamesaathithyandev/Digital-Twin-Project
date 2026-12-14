"""Application wiring coordinating identity, assets, telemetry, and twin features.

CDT Stage 01 & Stage 02.
Standard library only; test-only in-memory storage.
"""

from __future__ import annotations

import dataclasses
from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from digital_twin.app.config import load_database_config
from digital_twin.app.db import PostgresDatabase
from digital_twin.app.migrations import apply_migrations

from digital_twin.features.anomaly_detection.baselines import (
    DEFAULT_MIN_INDEPENDENT_EPISODES,
    BaselineCandidate,
    CandidateWindowRecord,
    TestOnlyInMemoryBaselineRepository,
    fit_temperature_baseline_candidate,
)
from digital_twin.features.anomaly_detection.features import (
    DEFAULT_PILOT_MIN_COVERAGE,
    TemperatureWindowSummary,
    extract_temperature_window_features,
)
from digital_twin.features.anomaly_detection.policies import (
    PolicyDecision,
    TemperaturePolicyClassification,
    TemperatureThresholdPolicy,
)
from digital_twin.features.anomaly_detection.rules import (
    TemperatureThresholdRule,
    ThresholdEvaluationResult,
)
from digital_twin.features.anomaly_detection.scoring import (
    DEFAULT_SCALE_FLOOR,
    TemperatureScoreResult,
    score_temperature_window,
)
from digital_twin.features.assets.service import (
    AssetService,
    Factory,
    FactoryZone,
    FloorEquipment,
    Machine,
    SourceBinding,
    TestOnlyInMemoryAssetRepository,
)
from digital_twin.features.case_review.domain import EngineerReview, InterventionOutcome
from digital_twin.features.case_review.repository import TestOnlyInMemoryCaseReviewRepository
from digital_twin.features.case_review.service import CaseReviewService
from digital_twin.features.cvfks.domain import RecipientContext
from digital_twin.features.cvfks.repository import TestOnlyInMemoryCvfksRepository
from digital_twin.features.cvfks.service import CvfksService
from digital_twin.features.diagnosis.domain import StructuredDiagnosis
from digital_twin.features.diagnosis.repository import TestOnlyInMemoryDiagnosisRepository
from digital_twin.features.diagnosis.service import DiagnosisService
from digital_twin.features.explanations.service import assemble_investigation_explanation
from digital_twin.features.identity.service import (
    AuthenticationError,
    IdentityService,
    Organization,
    Session,
    SourceCredential,
    TenantMembership,
    TestOnlyInMemoryIdentityRepository,
    User,
)
from digital_twin.features.investigations.domain import (
    InvestigationAttempt,
    InvestigationEvidenceSnapshot,
    InvestigationJob,
    InvestigationJobRequestInputs,
    InvestigationResult,
)
from digital_twin.features.investigations.repository import (
    TestOnlyInMemoryInvestigationRepository,
)
from digital_twin.features.investigations.service import InvestigationService
from digital_twin.features.knowledge.domain import (
    DOCUMENT_TYPE_LABELS,
    DocumentPassage,
    DocumentRevision,
    IndexRevision,
    LocalCaseRecord,
    LocalRetrievalResult,
    ResolvedCitation,
    RetrievalQuery,
)
from digital_twin.features.knowledge.extraction import extract_document_sections
from digital_twin.features.knowledge.repository import TestOnlyInMemoryKnowledgeRepository
from digital_twin.features.knowledge.service import KnowledgeService
from digital_twin.features.knowledge_exchange.domain import SharedCasePreview, SharedCaseRecord
from digital_twin.features.knowledge_exchange.repository import TestOnlyInMemoryExchangeRepository
from digital_twin.features.knowledge_exchange.service import KnowledgeExchangeService
from digital_twin.features.telemetry.service import (
    DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
    VALID_TELEMETRY_QUALITIES,
    ChannelProfile,
    Observation,
    QualityRejectedError,
    TelemetryQualityIssue,
    TelemetryService,
    TestOnlyInMemoryTelemetryRepository,
    validate_iso_timestamp,
)
from digital_twin.features.twins.service import (
    ChannelSnapshot,
    EvidenceWindow,
    TestOnlyInMemoryTwinRepository,
    TwinService,
    TwinState,
    parse_iso_timestamp,
)


class DigitalTwinApp:
    """Modular monolith application service coordinating in-process features."""

    def __init__(
        self,
        asset_service: Optional[AssetService] = None,
        telemetry_service: Optional[TelemetryService] = None,
        twin_service: Optional[TwinService] = None,
        identity_service: Optional[IdentityService] = None,
        baseline_repo: Optional[TestOnlyInMemoryBaselineRepository] = None,
        investigation_service: Optional[InvestigationService] = None,
        investigation_repo: Optional[TestOnlyInMemoryInvestigationRepository] = None,
        knowledge_service: Optional[KnowledgeService] = None,
        knowledge_repo: Optional[TestOnlyInMemoryKnowledgeRepository] = None,
        diagnosis_service: Optional[DiagnosisService] = None,
        diagnosis_repo: Optional[TestOnlyInMemoryDiagnosisRepository] = None,
        case_review_service: Optional[CaseReviewService] = None,
        case_review_repo: Optional[TestOnlyInMemoryCaseReviewRepository] = None,
        exchange_service: Optional[KnowledgeExchangeService] = None,
        exchange_repo: Optional[TestOnlyInMemoryExchangeRepository] = None,
        cvfks_service: Optional[CvfksService] = None,
        cvfks_repo: Optional[TestOnlyInMemoryCvfksRepository] = None,
        db: Optional[PostgresDatabase] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._db: Optional[PostgresDatabase] = db
        self.clock: Callable[[], datetime] = clock or (lambda: datetime.now(timezone.utc))
        self.identity = identity_service or IdentityService(
            TestOnlyInMemoryIdentityRepository(),
            clock=clock,
        )
        self.assets = asset_service or AssetService(TestOnlyInMemoryAssetRepository())
        self.telemetry = telemetry_service or TelemetryService(
            self.assets, TestOnlyInMemoryTelemetryRepository(), clock=clock
        )
        self.twins = twin_service or TwinService(TestOnlyInMemoryTwinRepository())
        self.baselines = baseline_repo or TestOnlyInMemoryBaselineRepository()
        self.investigations = investigation_service or InvestigationService(
            self.assets,
            repository=investigation_repo or TestOnlyInMemoryInvestigationRepository(),
            clock=self.clock,
        )
        self.knowledge = knowledge_service or KnowledgeService(
            repository=knowledge_repo or TestOnlyInMemoryKnowledgeRepository(),
            clock=self.clock,
        )
        self.diagnosis = diagnosis_service or DiagnosisService(
            self.knowledge,
            repository=diagnosis_repo or TestOnlyInMemoryDiagnosisRepository(),
            clock=self.clock,
        )
        self.case_review = case_review_service or CaseReviewService(
            self.knowledge,
            repository=case_review_repo or TestOnlyInMemoryCaseReviewRepository(),
            clock=self.clock,
        )
        self.exchange = exchange_service or KnowledgeExchangeService(
            self.knowledge,
            repository=exchange_repo or TestOnlyInMemoryExchangeRepository(),
            clock=self.clock,
        )
        self.cvfks = cvfks_service or CvfksService(
            repository=cvfks_repo or TestOnlyInMemoryCvfksRepository(),
            clock=self.clock,
        )
        self._machine_context_profiles: Dict[str, Dict[str, object]] = {}
        self._exchange_available: bool = True

    def _atomic(self):
        """Return a PostgreSQL atomic transaction context when DB-backed, else no-op context."""
        if self._db is not None:
            return self._db.transaction()
        return nullcontext()

    def close(self) -> None:
        """Close underlying database connections if configured."""
        if self._db is not None:
            self._db.close()

    @classmethod
    def from_database_url(
        cls,
        database_url: Optional[str] = None,
        *,
        use_test_db: bool = False,
        apply_schema: bool = False,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> "DigitalTwinApp":
        """Construct a PostgreSQL-backed DigitalTwinApp instance.

        Keeps TestOnlyInMemory* repositories strictly for unit/in-memory testing.
        """
        from digital_twin.features.anomaly_detection.postgres_baseline_repository import (
            PostgresBaselineRepository,
        )
        from digital_twin.features.assets.postgres_repository import PostgresAssetRepository
        from digital_twin.features.case_review.postgres_repository import PostgresCaseReviewRepository
        from digital_twin.features.cvfks.postgres_repository import PostgresCvfksRepository
        from digital_twin.features.diagnosis.postgres_repository import PostgresDiagnosisRepository
        from digital_twin.features.identity.postgres_repository import PostgresIdentityRepository
        from digital_twin.features.investigations.postgres_repository import (
            PostgresInvestigationRepository,
        )
        from digital_twin.features.knowledge.postgres_repository import PostgresKnowledgeRepository
        from digital_twin.features.knowledge_exchange.postgres_repository import (
            PostgresExchangeRepository,
        )
        from digital_twin.features.telemetry.postgres_repository import PostgresTelemetryRepository
        from digital_twin.features.twins.postgres_repository import PostgresTwinRepository

        dsn = database_url or load_database_config(use_test_db=use_test_db).database_url
        db = PostgresDatabase(dsn)
        if apply_schema:
            apply_migrations(db)

        identity_repo = PostgresIdentityRepository(db)
        asset_repo = PostgresAssetRepository(db)
        telemetry_repo = PostgresTelemetryRepository(db)
        twin_repo = PostgresTwinRepository(db)
        baseline_repo = PostgresBaselineRepository(db)
        investigation_repo = PostgresInvestigationRepository(db)
        knowledge_repo = PostgresKnowledgeRepository(db)
        diagnosis_repo = PostgresDiagnosisRepository(db)
        case_review_repo = PostgresCaseReviewRepository(db)
        exchange_repo = PostgresExchangeRepository(db)
        cvfks_repo = PostgresCvfksRepository(db)

        effective_clock = clock or (lambda: datetime.now(timezone.utc))
        identity_svc = IdentityService(identity_repo, clock=effective_clock)
        asset_svc = AssetService(asset_repo)
        telemetry_svc = TelemetryService(asset_svc, telemetry_repo, clock=effective_clock)
        twin_svc = TwinService(twin_repo)
        investigation_svc = InvestigationService(
            asset_svc, repository=investigation_repo, clock=effective_clock
        )
        knowledge_svc = KnowledgeService(repository=knowledge_repo, clock=effective_clock)
        diagnosis_svc = DiagnosisService(
            knowledge_svc, repository=diagnosis_repo, clock=effective_clock
        )
        case_review_svc = CaseReviewService(
            knowledge_svc, repository=case_review_repo, clock=effective_clock
        )
        exchange_svc = KnowledgeExchangeService(
            knowledge_svc, repository=exchange_repo, clock=effective_clock
        )
        cvfks_svc = CvfksService(repository=cvfks_repo, clock=effective_clock)

        return cls(
            asset_service=asset_svc,
            telemetry_service=telemetry_svc,
            twin_service=twin_svc,
            identity_service=identity_svc,
            baseline_repo=baseline_repo,
            investigation_service=investigation_svc,
            knowledge_service=knowledge_svc,
            diagnosis_service=diagnosis_svc,
            case_review_service=case_review_svc,
            exchange_service=exchange_svc,
            cvfks_service=cvfks_svc,
            db=db,
            clock=effective_clock,
        )

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        """Set a controllable clock for testing expiry without waiting."""
        self.clock = clock
        self.identity.set_clock(clock)
        self.telemetry.set_clock(clock)
        self.investigations.set_clock(clock)
        self.knowledge.set_clock(clock)
        self.diagnosis.set_clock(clock)
        self.case_review.set_clock(clock)
        self.exchange.set_clock(clock)
        self.cvfks.set_clock(clock)

    def register_user(
        self,
        user_id: str,
        email: str,
        display_name: str,
        is_active: bool = True,
        credentials: Optional[str] = None,
    ) -> User:
        """Register a platform user."""
        return self.identity.register_user(
            user_id=user_id,
            email=email,
            display_name=display_name,
            is_active=is_active,
            credentials=credentials,
        )

    def set_user_credentials(self, user_id: str, credentials: str) -> None:
        """Set synthetic credentials for a user in test-only storage."""
        self.identity.set_user_credentials(user_id, credentials)

    def sign_in(
        self,
        user_id_or_email: str,
        credentials: str,
        ttl_seconds: Optional[int] = None,
    ) -> Session:
        """Authenticate an active user and return verified Session identity.

        CDT Stage 02 / Checkpoint 02G & 02H:
        Returns verified identity with in-memory session token only after credential
        verifier accepts credentials for an active user. Denies unknown, inactive, or
        invalid credentials with generic AuthenticationError('Invalid credentials').
        """
        return self.identity.sign_in(
            user_id_or_email, credentials, ttl_seconds=ttl_seconds
        )

    def resolve_session(self, session_token: Optional[str]) -> Session:
        """Resolve an active session by token.

        CDT Stage 02 / Checkpoint 02H:
        - Validates token is provided and recognized.
        - Checks session expiry against controllable clock.
        - Verifies user still exists and is active.
        - Raises generic AuthenticationError('Session invalid or expired') on denial.
        - Keeps tokens out of logs and error messages.
        """
        return self.identity.resolve_session(session_token)

    def register_organization(
        self, organization_id: str, display_name: str
    ) -> Organization:
        """Register an organization / tenant."""
        return self.identity.register_organization(organization_id, display_name)

    def add_user_to_organization(
        self,
        user_id: str,
        organization_id: str,
        role: str = "member",
        capabilities: Tuple[str, ...] = (),
    ) -> TenantMembership:
        """Assign a user to an organization with a specific role and optional capabilities."""
        return self.identity.add_membership(
            user_id, organization_id, role=role, capabilities=capabilities
        )

    def grant_user_capabilities(
        self, user_id: str, organization_id: str, capabilities: Tuple[str, ...]
    ) -> TenantMembership:
        """Grant explicit capabilities (e.g. 'engineer', 'publisher') on an active membership."""
        return self.identity.grant_capabilities(user_id, organization_id, capabilities)

    def verify_organization_access(self, user_id: str, organization_id: str) -> bool:
        """Check whether user is an authorized member of requested organization."""
        return self.identity.can_access_organization(user_id, organization_id)

    def can_register_machine(self, user_id: str, organization_id: str) -> bool:
        """Check whether user may register a machine in requested organization per CDT-DOC-006."""
        return self.identity.can_register_machine(user_id, organization_id)

    def can_inspect_machine(self, user_id: str, organization_id: str) -> bool:
        """Check whether user may inspect machine details and twin per CDT-DOC-006."""
        return self.identity.can_inspect_machine(user_id, organization_id)

    def get_machine(
        self,
        machine_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[Machine]:
        """Retrieve machine details if session caller is authorized for the owning organization.

        CDT Stage 02 / Checkpoint 02I:
        - Resolves caller identity from session token (caller-supplied user ID path removed).
        - Requires an active organization administrator for the owning organization.
        - Preserves identical outward result (None) for inaccessible machines, unknown machines,
          missing tokens, unknown tokens, and expired tokens, exposing zero details.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return machine

    def list_machines(
        self, session_token: Optional[str] = None
    ) -> Optional[List[Machine]]:
        """List machines that the session caller is authorized to inspect.

        CDT Stage 03 · Checkpoint 03K (Document 006 FR-01 & Document 032 Stage 03):
        - Resolves caller identity from session token.
        - Denies missing, unknown, or expired sessions with None, leaking zero asset details.
        - Filters machines using can_inspect_machine against each machine's owning organization.
        - Returns allowed machines sorted in stable alphabetical order by machine_id.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        all_machines = self.assets.list_machines()
        allowed = [
            m
            for m in all_machines
            if self.identity.can_inspect_machine(session.user_id, m.tenant_id)
        ]
        return sorted(allowed, key=lambda m: m.machine_id)

    def register_machine(
        self,
        machine_id: str,
        tenant_id: str,
        display_name: str,
        session_token: Optional[str] = None,
    ) -> Machine:
        """Register an asset within a tenant.

        CDT Stage 02 / Checkpoint 02J:
        Enforces Document 006 FR-01 and FR-02: requires a valid session token for an active
        organization administrator in the requested organization before writing anything.
        Derives caller identity from the verified session (caller-supplied user ID path removed).
        Denies missing, unknown, or expired sessions, ordinary members, and foreign organizations.
        Preserves duplicate machine ID checks.
        """
        if not session_token:
            raise PermissionError(
                "Missing caller session: machine registration requires an authorized administrator"
            )

        session = self.identity.resolve_session(session_token)

        if not self.can_register_machine(session.user_id, tenant_id):
            raise PermissionError(
                f"Caller is not authorized to register machines for organization '{tenant_id}'"
            )

        return self.assets.register_machine(machine_id, tenant_id, display_name)

    def register_factory(
        self,
        factory_id: str,
        tenant_id: str,
        display_name: str,
        *,
        plant_type: str = "general",
        description: str = "",
        floor_columns: int = 12,
        floor_rows: int = 8,
        zones: Sequence[FactoryZone] = (),
        session_token: Optional[str] = None,
    ) -> Factory:
        """Register a tenant-scoped factory layout for an authorized org administrator."""
        if not session_token:
            raise PermissionError(
                "Missing caller session: factory registration requires an authorized administrator"
            )
        session = self.identity.resolve_session(session_token)
        if not self.can_register_machine(session.user_id, tenant_id):
            raise PermissionError(
                f"Caller is not authorized to register factories for organization '{tenant_id}'"
            )
        return self.assets.register_factory(
            factory_id=factory_id,
            tenant_id=tenant_id,
            display_name=display_name,
            plant_type=plant_type,
            description=description,
            floor_columns=floor_columns,
            floor_rows=floor_rows,
            zones=zones,
        )

    def register_floor_equipment(
        self,
        equipment_id: str,
        factory_id: str,
        display_name: str,
        equipment_type: str,
        zone_id: str,
        *,
        zone_label: str = "",
        pos_x: float = 0.0,
        pos_y: float = 0.0,
        rotation_deg: int = 0,
        twin_machine_id: Optional[str] = None,
        twin_role_note: str = "",
        is_illustrative: bool = False,
        supported_channels: Tuple[str, ...] = (),
        session_token: Optional[str] = None,
    ) -> FloorEquipment:
        """Register floor equipment within a factory owned by an authorized org administrator."""
        if not session_token:
            raise PermissionError(
                "Missing caller session: floor equipment registration requires an administrator"
            )
        session = self.identity.resolve_session(session_token)
        factory = self.assets.get_factory(factory_id)
        if factory is None or not self.can_register_machine(session.user_id, factory.tenant_id):
            raise PermissionError("Factory not found or access denied")

        resolved_channels = supported_channels
        if twin_machine_id is not None and not resolved_channels:
            bindings = self.assets.get_bindings_for_machine(twin_machine_id)
            ordered: List[str] = []
            for binding in bindings:
                for ch in binding.permitted_channels:
                    norm = ch.lower()
                    if norm not in ordered:
                        ordered.append(norm)
            resolved_channels = tuple(ordered)

        return self.assets.register_floor_equipment(
            equipment_id=equipment_id,
            factory_id=factory_id,
            display_name=display_name,
            equipment_type=equipment_type,
            zone_id=zone_id,
            zone_label=zone_label,
            pos_x=pos_x,
            pos_y=pos_y,
            rotation_deg=rotation_deg,
            twin_machine_id=twin_machine_id,
            twin_role_note=twin_role_note,
            is_illustrative=is_illustrative,
            supported_channels=resolved_channels,
        )

    def list_factories(
        self, session_token: Optional[str] = None
    ) -> Optional[List[Tuple[Factory, int, int]]]:
        """List authorized factories with equipment and connected-twin counts."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        allowed: List[Tuple[Factory, int, int]] = []
        for factory in self.assets.list_factories():
            if not self.identity.can_inspect_machine(session.user_id, factory.tenant_id):
                continue
            items = self.assets.list_factory_equipment(factory.factory_id, tenant_id=factory.tenant_id)
            connected_count = sum(
                1 for item in items if not item.is_illustrative and item.twin_machine_id is not None
            )
            allowed.append((factory, len(items), connected_count))
        return allowed

    def get_factory_floor(
        self, factory_id: str, session_token: Optional[str] = None
    ) -> Optional[Tuple[Factory, List[FloorEquipment]]]:
        """Return one authorized factory and its tenant-scoped floor equipment layout."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        factory = self.assets.get_factory(factory_id)
        if factory is None:
            return None
        if not self.identity.can_inspect_machine(session.user_id, factory.tenant_id):
            return None

        equipment = self.assets.list_factory_equipment(factory.factory_id, tenant_id=factory.tenant_id)
        safe_equipment: List[FloorEquipment] = []
        for item in equipment:
            if item.twin_machine_id is not None:
                linked = self.assets.get_machine(item.twin_machine_id)
                if linked is None or linked.tenant_id != factory.tenant_id:
                    continue
            safe_equipment.append(item)
        return (factory, safe_equipment)

    def get_telemetry_history(
        self,
        machine_id: str,
        session_token: Optional[str] = None,
        *,
        run_scope: str = "live",
        channel: Optional[str] = None,
        limit: int = 60,
    ) -> Optional[Dict[str, Any]]:
        """Read chronological telemetry history for an authorized machine and live/replay scope."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None
        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        bindings = self.assets.get_bindings_for_machine(machine_id)
        supported_channels: List[str] = []
        for binding in bindings:
            for ch in binding.permitted_channels:
                norm = ch.lower()
                if norm not in supported_channels:
                    supported_channels.append(norm)

        scope = run_scope or "live"
        bounded_limit = max(1, min(int(limit), 240))
        norm_filter = channel.lower() if channel else None
        grouped: Dict[str, List[Dict[str, Any]]] = {}

        if norm_filter is not None:
            if norm_filter in supported_channels:
                obs_list = self.telemetry.list_machine_observations(
                    machine_id, run_scope=scope, channel=norm_filter, limit=bounded_limit
                )
                grouped[norm_filter] = [
                    {
                        "event_id": obs.event_id,
                        "value": obs.value,
                        "unit": obs.unit,
                        "observed_at": obs.observed_at,
                        "received_at": obs.received_at,
                        "provenance": obs.provenance,
                        "source_id": obs.source_id,
                        "quality": getattr(obs, "quality", "valid"),
                    }
                    for obs in obs_list
                ]
        else:
            for ch_name in supported_channels:
                obs_list = self.telemetry.list_machine_observations(
                    machine_id, run_scope=scope, channel=ch_name, limit=bounded_limit
                )
                grouped[ch_name] = [
                    {
                        "event_id": obs.event_id,
                        "value": obs.value,
                        "unit": obs.unit,
                        "observed_at": obs.observed_at,
                        "received_at": obs.received_at,
                        "provenance": obs.provenance,
                        "source_id": obs.source_id,
                        "quality": getattr(obs, "quality", "valid"),
                    }
                    for obs in obs_list
                ]

        return {
            "machine_id": machine_id,
            "run_scope": scope,
            "supported_channels": supported_channels,
            "channels": grouped,
        }

    def register_source_credential(
        self,
        credential: str,
        source_id: str,
        session_token: Optional[str] = None,
        *,
        is_active: bool = True,
    ) -> SourceCredential:
        """Register a test-only in-memory credential mapped to a source identifier.

        CDT Stage 02 / Checkpoint 02F & 02K:
        - Resolves caller from verified session token (caller-supplied user ID path removed).
        - Requires an authorized organization administrator for the source's registered machine.
        - Rejects missing, unknown, or expired sessions, unauthorized callers, or foreign admins.
        - Preserves generic denial ('PermissionError: Source not found or access denied').
        - Rejects duplicate credentials with generic conflict error, preserving original mapping.
        - Keeps credentials and machine details out of error messages.
        """
        if not session_token:
            raise PermissionError(
                "Missing caller session: credential provisioning requires an authorized administrator"
            )

        session = self.identity.resolve_session(session_token)

        binding = self.assets.get_binding(source_id)
        if binding is None:
            raise PermissionError("Source not found or access denied")

        machine = self.assets.get_machine(binding.machine_id)
        if machine is None or not self.identity.can_register_machine(
            session.user_id, machine.tenant_id
        ):
            raise PermissionError("Source not found or access denied")

        return self.identity.register_source_credential(
            credential=credential,
            source_id=source_id,
            is_active=is_active,
        )

    def bind_source(
        self,
        source_id: str,
        machine_id: str,
        source_type: str = "simulated",
        permitted_channels: Tuple[str, ...] = ("rpm",),
        session_token: Optional[str] = None,
        *,
        credential: Optional[str] = None,
    ) -> SourceBinding:
        """Bind a source identity to a registered machine.

        CDT Stage 02 / Checkpoint 02E, 02F & 02K:
        - Resolves caller from verified session token (caller-supplied user ID path removed).
        - Requires an authorized organization administrator for the machine's owning organization.
        - Denies missing, unknown, or expired sessions, ordinary members, and foreign administrators.
        - Preserves identical generic denial error ('PermissionError: Machine not found or access denied')
          for foreign machines and unknown machines, exposing no machine or organization details.
        - Preserves existing bindings and rejects duplicate source IDs with generic conflict error.
        - When provisioning a credential, validates credential first: rejects duplicate credentials
          with generic conflict error and leaves NO partial binding behind.
        """
        if not session_token:
            raise PermissionError(
                "Missing caller session: source binding requires an authorized administrator"
            )

        session = self.identity.resolve_session(session_token)

        machine = self.assets.get_machine(machine_id)
        if machine is None or not self.identity.can_register_machine(
            session.user_id, machine.tenant_id
        ):
            raise PermissionError("Machine not found or access denied")

        # Reject duplicate credential BEFORE creating the binding to prevent partial binding
        if (
            credential is not None
            and self.identity.get_source_credential(credential) is not None
        ):
            raise ValueError("Credential already exists")

        with self._atomic():
            binding = self.assets.bind_source(
                source_id, machine_id, source_type, permitted_channels
            )
            if credential is not None:
                self.identity.register_source_credential(credential, source_id)
        return binding

    def ingest_reading(
        self,
        event_id: str,
        source_id: str,
        channel: str,
        value: float,
        unit: str,
        observed_at: str,
        machine_id: Optional[str] = None,
        run_scope: str = "live",
        credential: Optional[str] = None,
        *,
        source_credential: Optional[str] = None,
        quality: str = "valid",
    ) -> Observation:
        """Ingest a reading: validates through telemetry and projects into twin if new.

        Receipt time is stamped strictly from the backend clock.
        CDT Stage 02 / Checkpoint 02F & Stage 03 / Checkpoint 03E:
        - Resolves source from a verified identity independent of reading payload.
        - Payload source_id alone grants no access; requires verified credential.
        - Verifies credential matches payload source_id.
        - Verifies source binding exists, matches registered machine, and channel is permitted.
        - Returns generic denial response ('PermissionError: Ingestion access denied').
        - Leaves telemetry history and twin state unchanged on denial.
        - Deduplicates identical events safely per Document 008 §3.1.
        - Records non-'valid' quality flags ('missing', 'clipped', 'sensor_fault') separately
          without polluting valid telemetry history or overwriting latest valid twin state.
        """
        cred = credential or source_credential
        authenticated_source = self.identity.resolve_source_by_credential(cred)
        if authenticated_source is None or authenticated_source != source_id:
            raise PermissionError("Ingestion access denied")

        binding = self.assets.get_binding(authenticated_source)
        if binding is None:
            raise PermissionError("Ingestion access denied")

        if machine_id is not None and machine_id != binding.machine_id:
            raise PermissionError("Ingestion access denied")

        norm_channel = channel.lower()
        if norm_channel not in binding.permitted_channels:
            raise PermissionError("Ingestion access denied")

        norm_quality = (quality or "valid").strip().lower()
        if norm_quality not in VALID_TELEMETRY_QUALITIES:
            raise ValueError(
                f"Unsupported telemetry quality '{quality}'. Allowed: {sorted(VALID_TELEMETRY_QUALITIES)}"
            )
        if norm_quality != "valid":
            try:
                validate_iso_timestamp(observed_at)
                obs_ts = observed_at
            except ValueError:
                obs_ts = self.telemetry._clock().isoformat()
            issue = self.telemetry.record_quality_issue(
                source_id=authenticated_source,
                machine_id=binding.machine_id,
                channel=norm_channel,
                quality=norm_quality,
                raw_value=value,
                unit=unit,
                observed_at=obs_ts,
                reason=f"Reading flagged '{norm_quality}' on channel '{norm_channel}' and excluded from valid twin state",
                run_scope=run_scope,
            )
            raise QualityRejectedError(
                f"Telemetry quality '{norm_quality}' flagged and excluded from twin state",
                issue=issue,
            )

        with self._atomic():
            observation, is_duplicate = self.telemetry.record_reading(
                event_id=event_id,
                source_id=authenticated_source,
                channel=channel,
                value=value,
                unit=unit,
                observed_at=observed_at,
                machine_id=machine_id,
                run_scope=run_scope,
                quality="valid",
            )
            if not is_duplicate:
                self.twins.project_observation(observation)
        return observation

    def list_telemetry_quality_issues(
        self,
        machine_id: str,
        session_token: Optional[str] = None,
        *,
        run_scope: str = "live",
        limit: int = 10,
    ) -> Optional[List[TelemetryQualityIssue]]:
        """List recent flagged telemetry quality issues for an authorized machine."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        machine = self.assets.get_machine(machine_id)
        if machine is None or not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None
        return self.telemetry.list_quality_issues(machine_id, run_scope=run_scope, limit=limit)

    def get_twin_state(
        self,
        machine_id: str,
        session_token: Optional[str] = None,
        run_scope: str = "live",
    ) -> Optional[TwinState]:
        """Read current twin state if session caller is authorized for the owning organization.

        CDT Stage 02 / Checkpoint 02I & Stage 03 / Checkpoint 03D & Stage 04 / Checkpoint 04A:
        - Resolves caller identity from session token (caller-supplied user ID path removed).
        - Requires an active organization administrator for the owning organization.
        - Preserves identical outward result (None) for inaccessible machines, unknown machines,
          missing tokens, unknown tokens, and expired tokens, exposing zero details.
        - Supports run_scope separation (defaulting to 'live'). Live and experimental/replay
          twin snapshots remain independently addressable per Document 008 §2.
        - Calculates live freshness from the last valid observation time and the applicable
          channel profile (expected reporting interval).
        - Simulator pilot limit of three reporting intervals: marks reading stale only once it
          is older than that limit (age_seconds > 3.0 * interval).
        - Stale readings keep their value and timestamp visible.
        - Registered channels that have never received a valid reading show as awaiting_data with value=None.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        scope = run_scope or "live"
        twin = self.twins.get_twin_state(machine_id, run_scope=scope)
        bindings = self.assets.get_bindings_for_machine(machine_id)

        now = self.clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        live_channels: Dict[str, ChannelSnapshot] = {}

        # 1. Populate channels registered through active source bindings
        for binding in bindings:
            for channel in binding.permitted_channels:
                norm_chan = channel.lower()
                snapshot = twin.channels.get(norm_chan) if twin else None
                profile = self.telemetry.get_channel_profile(norm_chan, machine_id=machine_id)
                if snapshot is not None and snapshot.observed_at:
                    interval = profile.expected_reporting_interval_seconds if profile else 1.0
                    freshness_limit = 3.0 * interval
                    obs_dt = parse_iso_timestamp(snapshot.observed_at)
                    age_seconds = (now - obs_dt).total_seconds()
                    freshness = "stale" if age_seconds > freshness_limit else "fresh"
                    live_channels[norm_chan] = ChannelSnapshot(
                        channel=snapshot.channel,
                        value=snapshot.value,
                        unit=snapshot.unit,
                        observed_at=snapshot.observed_at,
                        source_id=snapshot.source_id,
                        provenance=snapshot.provenance,
                        event_id=snapshot.event_id,
                        received_at=snapshot.received_at,
                        freshness=freshness,
                        quality=snapshot.quality,
                    )
                else:
                    canonical_unit = profile.canonical_unit if profile else ""
                    live_channels[norm_chan] = ChannelSnapshot(
                        channel=norm_chan,
                        value=None,
                        unit=canonical_unit,
                        observed_at="",
                        source_id=binding.source_id,
                        provenance=binding.source_type,
                        event_id="",
                        received_at="",
                        freshness="awaiting_data",
                        quality="awaiting_data",
                    )

        # 2. Include any projected channel in twin not already covered by bindings
        if twin:
            for ch_name, snap in twin.channels.items():
                if ch_name not in live_channels:
                    if snap.observed_at:
                        profile = self.telemetry.get_channel_profile(ch_name, machine_id=machine_id)
                        interval = profile.expected_reporting_interval_seconds if profile else 1.0
                        freshness_limit = 3.0 * interval
                        obs_dt = parse_iso_timestamp(snap.observed_at)
                        age_seconds = (now - obs_dt).total_seconds()
                        freshness = "stale" if age_seconds > freshness_limit else "fresh"
                        live_channels[ch_name] = ChannelSnapshot(
                            channel=snap.channel,
                            value=snap.value,
                            unit=snap.unit,
                            observed_at=snap.observed_at,
                            source_id=snap.source_id,
                            provenance=snap.provenance,
                            event_id=snap.event_id,
                            received_at=snap.received_at,
                            freshness=freshness,
                            quality=snap.quality,
                        )
                    else:
                        live_channels[ch_name] = snap

        return TwinState(machine_id=machine_id, run_scope=scope, channels=live_channels)

    def create_replay_fixture(self):
        """Create a controlled internal replay fixture bound to this application."""
        from digital_twin.features.simulation.replay import ControlledReplayFixture

        return ControlledReplayFixture(self)

    def build_evidence_window(
        self,
        machine_id: str,
        start_time: str,
        end_time: str,
        cutoff_time: str,
        session_token: Optional[str] = None,
        run_scope: str = "live",
        channel: str = "rpm",
    ) -> Optional[EvidenceWindow]:
        """Build an evidence window for one machine's observations if session caller is authorized.

        CDT Stage 03 · Checkpoint 03E (Document 008 §§2, 5):
        - Resolves caller from verified session token and enforces inspection permissions
          against the machine's stored owner before accessing telemetry history.
        - Denials (omitted token, unknown token, expired token, foreign admin, unauthorized member,
          or unknown machine) return None and never access telemetry history.
        - Uses generic denial without exposing machine, tenant, or token details.
        - On authorization, gathers observations from telemetry history and resolves applicable profile.
        - Delegates immutable window building to TwinService.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        # Telemetry history is accessed ONLY after session and permission verification
        observations = self.telemetry.get_observations()

        return self.twins.build_evidence_window(
            machine_id=machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=cutoff_time,
            observations=observations,
            run_scope=run_scope,
            channel=channel,
        )

    def evaluate_temperature_threshold(
        self,
        window: EvidenceWindow,
        rule: TemperatureThresholdRule,
        session_token: Optional[str] = None,
    ) -> Optional[ThresholdEvaluationResult]:
        """Apply a temperature threshold rule to the stored observations selected by an evidence window.

        CDT Stage 05 · Checkpoint 05A (Document 010 §4.1):
        - Requires a valid session and permission to inspect the window's registered machine before reading telemetry.
        - Denials (omitted token, invalid/expired session, unknown machine, unauthorized tenant)
          return None and never access telemetry history.
        - Gathers stored telemetry observations and delegates evaluation to the rule.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(window.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        observations = self.telemetry.get_observations()
        return rule.evaluate(window, observations)

    def extract_temperature_features(
        self,
        window: EvidenceWindow,
        session_token: Optional[str] = None,
        profile: Optional[ChannelProfile] = None,
        min_coverage: float = DEFAULT_PILOT_MIN_COVERAGE,
    ) -> Optional[TemperatureWindowSummary]:
        """Extract temperature features from an evidence window per Document 010 §3.

        CDT Stage 05 · Checkpoint 05B:
        - Requires a valid session and permission to inspect the window's registered machine before reading telemetry.
        - Denials (omitted token, invalid/expired session, unknown machine, unauthorized tenant)
          return None and never access telemetry history.
        - Resolves applicable channel profile (or defaults to temperature profile).
        - Gathers stored telemetry observations and delegates extraction to extract_temperature_window_features.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(window.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        if profile is None:
            if window.profile_version:
                profile = self.telemetry.get_channel_profile(
                    window.channel, machine_id=window.machine_id, version=window.profile_version
                )
            if profile is None:
                profile = self.telemetry.get_channel_profile(window.channel, machine_id=window.machine_id)
            if profile is None:
                profile = DEFAULT_SIMULATED_TEMPERATURE_PROFILE

        observations = self.telemetry.get_observations()
        return extract_temperature_window_features(
            window=window,
            observations=observations,
            profile=profile,
            min_coverage=min_coverage,
        )

    def fit_temperature_baseline_candidate(
        self,
        windows: Sequence[CandidateWindowRecord],
        machine_id: str,
        operating_regime: str,
        channel: str = "temperature",
        profile_version: str = "1.0.0",
        min_episodes: int = DEFAULT_MIN_INDEPENDENT_EPISODES,
        baseline_id: Optional[str] = None,
        version: str = "1.0.0",
        session_token: Optional[str] = None,
        save: bool = False,
    ) -> Optional[BaselineCandidate]:
        """Fit a versioned baseline candidate from reviewed healthy windows per Document 010 §§4.2 & 5.

        CDT Stage 05 · Checkpoint 05C & 05J:
        - Requires a valid session and machine inspection permission before fitting.
        - Denials return None.
        - Delegates fitting to fit_temperature_baseline_candidate.
        - When save=True, stores the newly fitted candidate in unreviewed state directly into repository.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        candidate = fit_temperature_baseline_candidate(
            windows=windows,
            machine_id=machine_id,
            operating_regime=operating_regime,
            channel=channel,
            profile_version=profile_version,
            min_episodes=min_episodes,
            baseline_id=baseline_id,
            version=version,
        )

        if save:
            return self.baselines.save_candidate(candidate)

        return candidate

    def score_temperature_window(
        self,
        summary: TemperatureWindowSummary,
        baseline: BaselineCandidate,
        operating_regime: Optional[str] = None,
        profile_version: Optional[str] = None,
        scale_floor: float = DEFAULT_SCALE_FLOOR,
        session_token: Optional[str] = None,
    ) -> Optional[TemperatureScoreResult]:
        """Score a temperature window summary against a baseline fixture per Document 010 §4.2.

        CDT Stage 05 · Checkpoint 05D:
        - Requires a valid session and machine inspection permission for summary.machine_id before scoring.
        - Denials (missing token, invalid session, unknown machine, unauthorized tenant) return None.
        - Delegates scoring to score_temperature_window.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(summary.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return score_temperature_window(
            summary=summary,
            baseline=baseline,
            operating_regime=operating_regime,
            profile_version=profile_version,
            scale_floor=scale_floor,
        )

    def score_live_temperature_window(
        self,
        machine_id: str,
        start_time: str,
        end_time: str,
        cutoff_time: Optional[str] = None,
        operating_regime: str = "nominal",
        profile_version: Optional[str] = None,
        min_coverage: float = DEFAULT_PILOT_MIN_COVERAGE,
        session_token: Optional[str] = None,
    ) -> Optional[TemperatureScoreResult]:
        """Score a live temperature window on-demand per Document 008 §§2, 5 & Document 010 §§4.2, 5.

        CDT Stage 05 · Checkpoint 05K:
        1. Resolves caller session and verifies machine inspection permission before reading baseline or telemetry data.
           Denials (missing/invalid/expired token, unknown machine, unauthorized tenant) return None immediately.
        2. Resolves target sensor profile version (from configured channel profile if not supplied).
        3. Looks up the approved active baseline for the machine, regime, channel, and profile version.
           If no active baseline exists, returns an explicit unscored TemperatureScoreResult.
        4. Builds the evidence window from stored 'live' observations using the provided time bounds and receipt cutoff.
           Observations in replay scopes are strictly excluded.
        5. Extracts temperature features using the applicable profile and minimum coverage.
        6. Scores the extracted summary against the active baseline using the baseline's recorded scale floor.
           If coverage is insufficient or evidence unusable, returns an explicit unscored TemperatureScoreResult.
        """
        # 1. Resolve session and verify inspection permission before reading baseline or telemetry data
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        # 2. Determine target channel and profile version
        channel = "temperature"
        if profile_version is not None and isinstance(profile_version, str) and profile_version.strip():
            target_profile_version = profile_version.strip()
        else:
            active_profile = self.telemetry.get_channel_profile(channel, machine_id=machine_id)
            if active_profile is None:
                active_profile = DEFAULT_SIMULATED_TEMPERATURE_PROFILE
            target_profile_version = active_profile.version

        window_bounds = (start_time, end_time)

        # Retrieve the sensor profile configuration for the requested target_profile_version
        profile = self.telemetry.get_channel_profile(
            channel, machine_id=machine_id, version=target_profile_version
        )
        if profile is None:
            return TemperatureScoreResult(
                status="unscored",
                window_bounds=window_bounds,
                machine_id=machine_id,
                channel=channel,
                operating_regime=operating_regime,
                profile_version=target_profile_version,
                baseline_id=None,
                baseline_version=None,
                reason=f"Sensor profile configuration for version '{target_profile_version}' is unavailable",
            )

        # 3. Resolve approved active baseline from storage using the same target_profile_version
        active_baseline = self.baselines.get_active_baseline(
            machine_id=machine_id,
            operating_regime=operating_regime,
            channel=channel,
            profile_version=target_profile_version,
        )

        if active_baseline is None:
            return TemperatureScoreResult(
                status="unscored",
                window_bounds=window_bounds,
                machine_id=machine_id,
                channel=channel,
                operating_regime=operating_regime,
                profile_version=target_profile_version,
                baseline_id=None,
                baseline_version=None,
                reason=(
                    f"No compatible active baseline found for machine '{machine_id}', "
                    f"operating regime '{operating_regime}', channel '{channel}', "
                    f"and profile version '{target_profile_version}'"
                ),
            )

        # 4. Build evidence window from stored 'live' observations using bounds and receipt cutoff
        effective_cutoff = cutoff_time if cutoff_time is not None else end_time
        observations = self.telemetry.get_observations()

        window = self.twins.build_evidence_window(
            machine_id=machine_id,
            start_time=start_time,
            end_time=end_time,
            cutoff_time=effective_cutoff,
            observations=observations,
            run_scope="live",
            channel=channel,
        )

        # 5. Extract temperature features from the evidence window
        summary = extract_temperature_window_features(
            window=window,
            observations=observations,
            profile=profile,
            min_coverage=min_coverage,
        )

        if summary is None:
            return TemperatureScoreResult(
                status="unscored",
                window_bounds=window_bounds,
                machine_id=machine_id,
                channel=channel,
                operating_regime=operating_regime,
                profile_version=target_profile_version,
                baseline_id=active_baseline.baseline_id,
                baseline_version=active_baseline.version,
                scale_floor=active_baseline.scale_floor,
                reason="Failed to extract temperature features from evidence window",
            )

        # 6. Reuse existing scorer, including the baseline's recorded scale floor
        return score_temperature_window(
            summary=summary,
            baseline=active_baseline,
            operating_regime=operating_regime,
            profile_version=target_profile_version,
            scale_floor=active_baseline.scale_floor,
        )

    def classify_temperature_score(
        self,
        score_result: TemperatureScoreResult,
        policy: TemperatureThresholdPolicy,
        session_token: Optional[str] = None,
    ) -> Optional[TemperaturePolicyClassification]:
        """Classify a temperature score result against a versioned policy per Document 010 §§4.2 & 4.4.

        CDT Stage 05 · Checkpoint 05E:
        - Requires a valid session and machine inspection permission for score_result.machine_id before evaluating.
        - Denials (missing token, invalid session, unknown machine, unauthorized tenant) return None.
        - Delegates classification to policy.classify(score_result).
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(score_result.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return policy.classify(score_result)

    def review_baseline_candidate(
        self,
        baseline_id: str,
        version: str,
        decision: str,
        rationale: str,
        session_token: Optional[str] = None,
    ) -> Optional[BaselineCandidate]:
        """Record an explicit human review decision on a stored baseline candidate.

        CDT Stage 05 · Checkpoint 05J (Document 008 §6 & Document 010 §5):
        - Requires an authorized reviewer in the machine's organization to approve it before activation.
        - Denials (missing token, invalid session, foreign caller, unknown machine) return None.
        - Decision must be 'approved' or 'rejected'.
        - Records reviewer_user_id, reviewed_at timestamp, and review_rationale.
        - Updates candidate review_status to 'approved' or 'rejected'.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        candidate = self.baselines.get_candidate(baseline_id, version)
        if candidate is None:
            return None

        machine = self.assets.get_machine(candidate.machine_id)
        if machine is None:
            return None

        # Verify authorized reviewer in machine's organization
        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        norm_decision = decision.strip().lower()
        if norm_decision not in ("approved", "rejected"):
            raise ValueError(f"Review decision must be 'approved' or 'rejected', got '{decision}'")
        if not rationale or not rationale.strip():
            raise ValueError("Review rationale must be a non-empty string")

        if candidate.status in ("active", "retired"):
            raise ValueError(f"Cannot review baseline in status '{candidate.status}'")

        reviewed_at = self.clock().isoformat()
        updated_status = "approved" if norm_decision == "approved" else "rejected"

        reviewed_candidate = dataclasses.replace(
            candidate,
            status=updated_status,
            review_status=norm_decision,
            reviewer_user_id=session.user_id,
            reviewed_at=reviewed_at,
            review_rationale=rationale.strip(),
        )
        return self.baselines.update_baseline(reviewed_candidate)

    def activate_baseline(
        self,
        baseline_id: str,
        version: str,
        session_token: Optional[str] = None,
    ) -> Optional[BaselineCandidate]:
        """Activate an approved baseline candidate for inference.

        CDT Stage 05 · Checkpoint 05J (Document 008 §6 & Document 010 §5):
        - Requires an authorized caller in the machine's organization.
        - Foreign callers return None.
        - Unreviewed or rejected candidates cannot activate (raises ValueError).
        - Preserves training window and episode references permanently.
        - Retains the previous version for historical review (status='retired') without rewriting older records.
        """
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        candidate = self.baselines.get_candidate(baseline_id, version)
        if candidate is None:
            return None

        machine = self.assets.get_machine(candidate.machine_id)
        if machine is None:
            return None

        # Verify authorized caller in machine's organization
        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        if candidate.review_status == "rejected":
            raise ValueError(
                f"Cannot activate rejected baseline '{baseline_id}' version '{version}'"
            )
        if candidate.review_status != "approved" or candidate.status != "approved":
            raise ValueError(
                f"Cannot activate unreviewed baseline '{baseline_id}' version '{version}'. "
                f"Requires approval by an authorized reviewer before activation."
            )

        activated_at = self.clock().isoformat()
        return self.baselines.activate_baseline(
            baseline_id=baseline_id,
            version=version,
            activated_by=session.user_id,
            activated_at=activated_at,
        )

    def get_active_baseline(
        self,
        machine_id: str,
        operating_regime: str,
        channel: str = "temperature",
        profile_version: str = "1.0.0",
        session_token: Optional[str] = None,
    ) -> Optional[BaselineCandidate]:
        """Retrieve the currently active baseline reference for a machine and operating regime."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return self.baselines.get_active_baseline(
            machine_id=machine_id,
            operating_regime=operating_regime,
            channel=channel,
            profile_version=profile_version,
        )

    def get_baseline_version(
        self,
        baseline_id: str,
        version: str,
        session_token: Optional[str] = None,
    ) -> Optional[BaselineCandidate]:
        """Retrieve a specific version of a baseline for historical review."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        candidate = self.baselines.get_candidate(baseline_id, version)
        if candidate is None:
            return None

        machine = self.assets.get_machine(candidate.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return candidate

    def list_baseline_history(
        self,
        machine_id: str,
        operating_regime: Optional[str] = None,
        channel: Optional[str] = None,
        session_token: Optional[str] = None,
    ) -> Optional[List[BaselineCandidate]]:
        """List historical baseline records for a machine and operating regime."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return self.baselines.list_baselines(
            machine_id=machine_id,
            operating_regime=operating_regime,
            channel=channel,
        )

    def create_investigation_job(
        self,
        window: EvidenceWindow,
        session_token: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        baseline_id: Optional[str] = None,
        baseline_version: Optional[str] = None,
        configuration_version: Optional[str] = None,
        variant: str = "C",
        job_id: Optional[str] = None,
        simulation_request: Optional[Tuple[Tuple[str, str], ...]] = None,
    ) -> Optional[InvestigationJob]:
        """Create a queued diagnostic investigation job from an authorized evidence window.

        CDT Stage 06 · Checkpoint 06A (Document 009 §§3-4, 6 and Document 032 Stage 06):
        - Verifies caller session and machine inspection permission before accessing evidence or job storage.
        - Derives tenant and machine ownership from stored asset records.
        - Constructs job snapshot from backend-verified evidence, reusing window builder logic to check
          machine, run scope, channel, observation bounds, and receipt cutoff.
        - Derives provenance and profile metadata from stored observations.
        - Records baseline and configuration versions only when verified against applicable stored records.
        - Rejects invalid evidence (raises ValueError) before writing a job or an idempotency entry.
        - An identical retry returns the same logical job.
        - A conflicting retry with the same idempotency key raises ValueError without altering the original job.
        """
        # 1. Session and machine authorization BEFORE accessing evidence or job storage
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        if not window or not isinstance(window, EvidenceWindow):
            return None

        machine = self.assets.get_machine(window.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        tenant_id = machine.tenant_id
        machine_id = machine.machine_id

        # 2. Check tenant-scoped idempotency record BEFORE rebuilding evidence
        request_inputs = InvestigationJobRequestInputs(
            tenant_id=tenant_id,
            machine_id=machine_id,
            run_scope=window.run_scope,
            start_time=window.start_time,
            end_time=window.end_time,
            cutoff_time=window.cutoff_time,
            channel=window.channel.lower(),
            references=tuple(window.references),
            source_provenance=window.source_provenance,
            profile_version=window.profile_version,
            baseline_id=baseline_id,
            baseline_version=baseline_version,
            configuration_version=configuration_version,
            variant=variant,
            job_id=job_id,
            simulation_request=simulation_request,
        )
        if idempotency_key:
            existing_job = self.investigations.resolve_idempotent_job(
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_inputs=request_inputs,
            )
            if existing_job is not None:
                return existing_job

        # 3. Validate window timestamps and bounds
        try:
            start_dt = parse_iso_timestamp(window.start_time)
            end_dt = parse_iso_timestamp(window.end_time)
            cutoff_dt = parse_iso_timestamp(window.cutoff_time)
        except Exception as e:
            raise ValueError(f"Invalid evidence window timestamps: {e}") from e

        if start_dt >= end_dt:
            raise ValueError(
                f"Invalid evidence window time bounds: start_time '{window.start_time}' "
                f"must be before end_time '{window.end_time}'"
            )

        # 3. Construct backend-verified evidence window from stored observations
        stored_obs = self.telemetry.get_observations()
        verified_window = self.twins.build_evidence_window(
            machine_id=machine_id,
            start_time=window.start_time,
            end_time=window.end_time,
            cutoff_time=window.cutoff_time,
            observations=stored_obs,
            run_scope=window.run_scope,
            channel=window.channel,
        )

        # 4. Verify that window references match backend-verified stored observations
        if window.references != verified_window.references:
            raise ValueError(
                "Invalid evidence: window references do not match backend-verified observations "
                "for specified machine, run scope, channel, bounds, and cutoff"
            )

        # 5. Check provenance and profile metadata consistency if supplied by caller
        if (
            window.source_provenance is not None
            and verified_window.source_provenance is not None
            and window.source_provenance != verified_window.source_provenance
        ):
            raise ValueError(
                f"Invalid evidence: window source_provenance '{window.source_provenance}' "
                f"conflicts with stored observation provenance '{verified_window.source_provenance}'"
            )

        if (
            window.profile_version is not None
            and verified_window.profile_version is not None
            and window.profile_version != verified_window.profile_version
        ):
            raise ValueError(
                f"Invalid evidence: window profile_version '{window.profile_version}' "
                f"conflicts with stored observation profile_version '{verified_window.profile_version}'"
            )

        # 6. Derive configuration version from verified evidence and reject disagreeing supplied version
        evidence_profile_version = verified_window.profile_version

        verified_cfg_version: Optional[str] = None
        if evidence_profile_version is not None:
            stored_profile = self.telemetry.get_channel_profile(
                window.channel, machine_id=machine_id, version=evidence_profile_version
            )
            if stored_profile is None:
                raise ValueError(
                    f"Unverified configuration version: evidence profile version '{evidence_profile_version}' "
                    f"not found in stored records for machine '{machine_id}' and channel '{window.channel}'"
                )
            verified_cfg_version = evidence_profile_version

            if configuration_version is not None and configuration_version != evidence_profile_version:
                raise ValueError(
                    f"Mismatched configuration version: supplied '{configuration_version}' "
                    f"disagrees with verified evidence configuration version '{evidence_profile_version}'"
                )
        else:
            # Evidence is empty or mixed-profile: configuration version is left unset
            verified_cfg_version = None
            if configuration_version is not None:
                raise ValueError(
                    f"Mismatched configuration version: supplied '{configuration_version}' "
                    f"disagrees with evidence (evidence is empty or mixed-profile)"
                )

        # 7. Verify baseline against stored records, profile compatibility, and prior activation
        verified_baseline_id = None
        verified_baseline_version = None
        if baseline_id is not None or baseline_version is not None:
            if not (baseline_id and baseline_version):
                raise ValueError("Both baseline_id and baseline_version must be provided together")
            stored_baseline = self.baselines.get_candidate(baseline_id, baseline_version)
            if stored_baseline is None:
                raise ValueError(
                    f"Unverified baseline: record '{baseline_id}' version '{baseline_version}' "
                    f"not found in stored baselines"
                )
            if stored_baseline.machine_id != machine_id:
                raise ValueError(
                    f"Unverified baseline: record '{baseline_id}' belongs to machine "
                    f"'{stored_baseline.machine_id}', not '{machine_id}'"
                )
            if stored_baseline.channel.lower() != window.channel.lower():
                raise ValueError(
                    f"Unverified baseline: record '{baseline_id}' is for channel "
                    f"'{stored_baseline.channel}', not '{window.channel}'"
                )

            # Require baseline profile to match verified evidence
            if (
                verified_window.profile_version is None
                or stored_baseline.profile_version != verified_window.profile_version
            ):
                raise ValueError(
                    f"Mismatched baseline profile: baseline profile version '{stored_baseline.profile_version}' "
                    f"does not match verified evidence profile version '{verified_window.profile_version}'"
                )

            # Require prior approval
            if stored_baseline.review_status != "approved":
                raise ValueError(
                    f"Unapproved baseline: baseline '{baseline_id}' version '{baseline_version}' "
                    f"has not been approved (review_status='{stored_baseline.review_status}')"
                )

            # Require prior activation, allowing compatible retired versions for historical jobs
            if stored_baseline.status not in ("active", "retired") or not stored_baseline.activated_at:
                raise ValueError(
                    f"Inactive baseline: baseline '{baseline_id}' version '{baseline_version}' "
                    f"has not been activated (status='{stored_baseline.status}')"
                )

            verified_baseline_id = baseline_id
            verified_baseline_version = baseline_version

        # 8. Create job with verified evidence and verified versions
        return self.investigations.create_job(
            tenant_id=tenant_id,
            machine_id=machine_id,
            window=verified_window,
            idempotency_key=idempotency_key,
            baseline_id=verified_baseline_id,
            baseline_version=verified_baseline_version,
            configuration_version=verified_cfg_version,
            variant=variant,
            job_id=job_id,
            created_by_user_id=session.user_id,
            request_inputs=request_inputs,
        )

    def get_investigation_job(
        self,
        job_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[InvestigationJob]:
        """Retrieve an investigation job if caller has inspection permission for its machine."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        job = self.investigations.get_job(job_id)
        if job is None:
            return None

        machine = self.assets.get_machine(job.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return job

    def list_investigation_attempts(
        self,
        job_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[List[InvestigationAttempt]]:
        """List execution attempts for an investigation job if caller is authorized."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        job = self.investigations.get_job(job_id)
        if job is None:
            return None

        machine = self.assets.get_machine(job.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return self.investigations.list_attempts(job_id)

    def get_investigation_result(
        self,
        job_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[InvestigationResult]:
        """Retrieve the committed usable result for a job if caller is authorized."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        job = self.investigations.get_job(job_id)
        if job is None:
            return None

        machine = self.assets.get_machine(job.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return self.investigations.get_usable_result(job_id)

    def retry_investigation_job(
        self,
        job_id: str,
        session_token: Optional[str] = None,
        additional_attempts: int = 1,
    ) -> Optional[InvestigationJob]:
        """Requeue a failed logical investigation job if caller is authorized."""
        if not session_token:
            return None

        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        job = self.investigations.get_job(job_id)
        if job is None:
            return None

        machine = self.assets.get_machine(job.machine_id)
        if machine is None:
            return None

        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        return self.investigations.retry_failed_job(
            job_id=job_id,
            additional_attempts=additional_attempts,
        )

    def create_investigation_worker(
        self,
        executor=None,
        worker_id: str = "worker-local-01",
        reasoner=None,
    ):
        """Create a scoped investigation worker bound to this application."""
        from digital_twin.features.investigations.worker import InvestigationWorker

        return InvestigationWorker(
            self, executor=executor, worker_id=worker_id, reasoner=reasoner
        )

    def _validate_manual_scope_targets(
        self,
        tenant_id: str,
        applicable_factory_ids: Sequence[str],
        applicable_machine_ids: Sequence[str],
    ) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
        """Ensure manual applicability IDs belong exclusively to the same organization."""
        clean_factories = tuple(
            dict.fromkeys(str(f).strip() for f in applicable_factory_ids if str(f).strip())
        )
        for fid in clean_factories:
            factory = self.assets.get_factory(fid)
            if factory is None or factory.tenant_id != tenant_id:
                raise ValueError(f"Factory '{fid}' not found in organization")

        clean_machines = tuple(
            dict.fromkeys(str(m).strip() for m in applicable_machine_ids if str(m).strip())
        )
        for mid in clean_machines:
            machine = self.assets.get_machine(mid)
            if machine is None or machine.tenant_id != tenant_id:
                raise ValueError(f"Machine '{mid}' not found in organization")

        return clean_factories, clean_machines

    def register_document_revision(
        self,
        document_id: str,
        tenant_id: str,
        title: str,
        revision: str = "1.0",
        equipment_tags: Tuple[str, ...] = (),
        revision_id: Optional[str] = None,
        approve: bool = False,
        session_token: Optional[str] = None,
        applicable_factory_ids: Tuple[str, ...] = (),
        applicable_machine_ids: Tuple[str, ...] = (),
        source_filename: str = "",
        supersedes_revision_id: Optional[str] = None,
        source_type: str = "manual",
    ) -> Optional[DocumentRevision]:
        """Register a tenant-scoped maintenance document revision if caller is authorized."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        if not self.identity.has_active_membership(session.user_id, tenant_id):
            return None
        if not self.identity.can_author_knowledge(session.user_id, tenant_id):
            raise PermissionError("Document authoring permission denied")
        if approve and not self.identity.can_approve_knowledge(session.user_id, tenant_id):
            raise PermissionError("Document approval permission denied")

        valid_factories, valid_machines = self._validate_manual_scope_targets(
            tenant_id, applicable_factory_ids, applicable_machine_ids
        )
        return self.knowledge.register_document_revision(
            document_id=document_id,
            tenant_id=tenant_id,
            title=title,
            source_type=source_type,
            revision=revision,
            equipment_tags=equipment_tags,
            revision_id=revision_id,
            approve=approve,
            approved_by=session.user_id if approve else None,
            applicable_factory_ids=valid_factories,
            applicable_machine_ids=valid_machines,
            source_filename=source_filename,
            supersedes_revision_id=supersedes_revision_id,
        )

    def approve_document_revision(
        self, revision_id: str, session_token: Optional[str] = None
    ) -> Optional[DocumentRevision]:
        """Approve a document revision within the caller's authorized organization."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        rev = self.knowledge._repo.get_revision(revision_id)
        if rev is None or not self.identity.has_active_membership(session.user_id, rev.tenant_id):
            return None
        if not self.identity.can_approve_knowledge(session.user_id, rev.tenant_id):
            raise PermissionError("Document approval permission denied")
        return self.knowledge.approve_document_revision(revision_id, approved_by=session.user_id)

    def retire_document_revision(
        self, revision_id: str, session_token: Optional[str] = None
    ) -> Optional[DocumentRevision]:
        """Retire a document revision within the caller's authorized organization."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        rev = self.knowledge._repo.get_revision(revision_id)
        if rev is None or not self.identity.has_active_membership(session.user_id, rev.tenant_id):
            return None
        if not self.identity.can_approve_knowledge(session.user_id, rev.tenant_id):
            raise PermissionError("Document retirement permission denied")
        return self.knowledge.retire_document_revision(revision_id)

    def add_document_passage(
        self,
        revision_id: str,
        heading: str,
        section_locator: str,
        text: str,
        component_tags: Tuple[str, ...] = (),
        channel_tags: Tuple[str, ...] = (),
        passage_id: Optional[str] = None,
        session_token: Optional[str] = None,
    ) -> Optional[DocumentPassage]:
        """Add an addressable passage to a draft document revision if authorized."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        rev = self.knowledge._repo.get_revision(revision_id)
        if rev is None or not self.identity.has_active_membership(session.user_id, rev.tenant_id):
            return None
        if not self.identity.can_author_knowledge(session.user_id, rev.tenant_id):
            raise PermissionError("Document authoring permission denied")
        return self.knowledge.add_document_passage(
            revision_id=revision_id,
            heading=heading,
            section_locator=section_locator,
            text=text,
            component_tags=component_tags,
            channel_tags=channel_tags,
            passage_id=passage_id,
        )

    def extract_manual_preview(
        self,
        *,
        filename: str = "",
        pdf_base64: Optional[str] = None,
        raw_text: Optional[str] = None,
        session_token: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Extract previewable passages from a text-based PDF or pasted SOP text."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        orgs = self.identity.list_accessible_organizations(session.user_id)
        if not orgs:
            return None
        if not any(self.identity.can_author_knowledge(session.user_id, oid) for oid in orgs):
            raise PermissionError("Document authoring permission denied")
        sections, page_count = extract_document_sections(
            pdf_base64=pdf_base64,
            raw_text=raw_text,
            filename=filename,
        )
        return {
            "filename": filename or "",
            "page_count": page_count,
            "sections": [
                {
                    "heading": s.heading,
                    "section_locator": s.section_locator,
                    "text": s.text,
                    "channel_tags": list(s.channel_tags),
                    "component_tags": list(s.component_tags),
                }
                for s in sections
            ],
        }

    def list_manuals(
        self,
        *,
        tenant_id: Optional[str] = None,
        machine_id: Optional[str] = None,
        session_token: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """List authorized manual revisions, passages, and caller capabilities."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        orgs = self.identity.list_accessible_organizations(session.user_id)
        if tenant_id is not None:
            if not self.identity.can_inspect_machine(session.user_id, tenant_id):
                return None
            target_orgs = (tenant_id,)
        else:
            target_orgs = tuple(
                oid for oid in orgs if self.identity.can_inspect_machine(session.user_id, oid)
            )
        if not target_orgs:
            return None

        can_author = any(self.identity.can_author_knowledge(session.user_id, oid) for oid in target_orgs)
        can_approve = any(self.identity.can_approve_knowledge(session.user_id, oid) for oid in target_orgs)

        factory_ids_for_filter: Tuple[str, ...] = ()
        if machine_id:
            machine = self.assets.get_machine(machine_id)
            if machine is None or machine.tenant_id not in target_orgs:
                return None
            factory_ids_for_filter = self.assets.get_factory_ids_for_machine(
                machine_id, tenant_id=machine.tenant_id
            )

        items: List[Dict[str, Any]] = []
        for oid in target_orgs:
            revs = self.knowledge._repo.list_revisions(tenant_id=oid)
            for rev in revs:
                if machine_id:
                    if rev.applicable_machine_ids and machine_id not in rev.applicable_machine_ids:
                        continue
                    if not rev.applicable_machine_ids and rev.applicable_factory_ids and not (
                        set(factory_ids_for_filter) & set(rev.applicable_factory_ids)
                    ):
                        continue
                passages = self.knowledge._repo.list_passages(tenant_id=oid, revision_id=rev.revision_id)
                items.append(
                    {
                        "revision_id": rev.revision_id,
                        "document_id": rev.document_id,
                        "tenant_id": rev.tenant_id,
                        "title": rev.title,
                        "source_type": rev.source_type,
                        "source_type_label": DOCUMENT_TYPE_LABELS.get(rev.source_type, rev.source_type),
                        "revision": rev.revision,
                        "status": rev.status,
                        "approved_by": rev.approved_by,
                        "approved_at": rev.approved_at,
                        "retired_at": rev.retired_at,
                        "created_at": rev.created_at,
                        "source_filename": rev.source_filename,
                        "supersedes_revision_id": rev.supersedes_revision_id,
                        "applicable_factory_ids": list(rev.applicable_factory_ids),
                        "applicable_machine_ids": list(rev.applicable_machine_ids),
                        "equipment_tags": list(rev.equipment_tags),
                        "passages": [
                            {
                                "passage_id": p.passage_id,
                                "heading": p.heading,
                                "section_locator": p.section_locator,
                                "text": p.text,
                                "channel_tags": list(p.channel_tags),
                                "component_tags": list(p.component_tags),
                            }
                            for p in passages
                        ],
                    }
                )
        items.sort(key=lambda r: (r["created_at"], r["revision_id"]), reverse=True)
        return {
            "permissions": {
                "can_author": can_author,
                "can_approve": can_approve,
            },
            "manuals": items,
        }

    def update_draft_manual_revision(
        self,
        revision_id: str,
        *,
        title: Optional[str] = None,
        source_type: Optional[str] = None,
        equipment_tags: Optional[Sequence[str]] = None,
        applicable_factory_ids: Optional[Sequence[str]] = None,
        applicable_machine_ids: Optional[Sequence[str]] = None,
        source_filename: Optional[str] = None,
        passages: Optional[Sequence[Dict[str, Any]]] = None,
        session_token: Optional[str] = None,
    ) -> Optional[DocumentRevision]:
        """Update an unapproved draft manual revision if authorized."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        rev = self.knowledge._repo.get_revision(revision_id)
        if rev is None or not self.identity.has_active_membership(session.user_id, rev.tenant_id):
            return None
        if not self.identity.can_author_knowledge(session.user_id, rev.tenant_id):
            raise PermissionError("Document authoring permission denied")

        valid_factories: Optional[Tuple[str, ...]] = None
        valid_machines: Optional[Tuple[str, ...]] = None
        if applicable_factory_ids is not None or applicable_machine_ids is not None:
            f_in = applicable_factory_ids if applicable_factory_ids is not None else rev.applicable_factory_ids
            m_in = applicable_machine_ids if applicable_machine_ids is not None else rev.applicable_machine_ids
            valid_factories, valid_machines = self._validate_manual_scope_targets(rev.tenant_id, f_in, m_in)

        return self.knowledge.update_draft_revision(
            revision_id=revision_id,
            title=title,
            source_type=source_type,
            equipment_tags=equipment_tags,
            applicable_factory_ids=valid_factories,
            applicable_machine_ids=valid_machines,
            source_filename=source_filename,
            passages=passages,
        )

    def create_manual_revision(
        self,
        source_revision_id: str,
        *,
        new_revision: Optional[str] = None,
        title: Optional[str] = None,
        source_type: Optional[str] = None,
        equipment_tags: Optional[Sequence[str]] = None,
        applicable_factory_ids: Optional[Sequence[str]] = None,
        applicable_machine_ids: Optional[Sequence[str]] = None,
        source_filename: Optional[str] = None,
        passages: Optional[Sequence[Dict[str, Any]]] = None,
        session_token: Optional[str] = None,
    ) -> Optional[DocumentRevision]:
        """Create a new editable draft revision from an approved or retired revision."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        src = self.knowledge._repo.get_revision(source_revision_id)
        if src is None or not self.identity.has_active_membership(session.user_id, src.tenant_id):
            return None
        if not self.identity.can_author_knowledge(session.user_id, src.tenant_id):
            raise PermissionError("Document authoring permission denied")

        valid_factories: Optional[Tuple[str, ...]] = None
        valid_machines: Optional[Tuple[str, ...]] = None
        if applicable_factory_ids is not None or applicable_machine_ids is not None:
            f_in = applicable_factory_ids if applicable_factory_ids is not None else src.applicable_factory_ids
            m_in = applicable_machine_ids if applicable_machine_ids is not None else src.applicable_machine_ids
            valid_factories, valid_machines = self._validate_manual_scope_targets(src.tenant_id, f_in, m_in)

        return self.knowledge.create_new_revision(
            source_revision_id=source_revision_id,
            new_revision=new_revision,
            title=title,
            source_type=source_type,
            equipment_tags=equipment_tags,
            applicable_factory_ids=valid_factories,
            applicable_machine_ids=valid_machines,
            source_filename=source_filename,
            passages=passages,
        )

    def search_local_knowledge(
        self,
        machine_id: str,
        symptoms: Sequence[str],
        operating_regime: str = "nominal",
        observed_channels: Sequence[str] = ("temperature",),
        unavailable_channels: Sequence[str] = (),
        target_incident_id: Optional[str] = None,
        session_token: Optional[str] = None,
        max_passages: int = 5,
        max_local_cases: int = 3,
    ) -> Optional[LocalRetrievalResult]:
        """Search tenant-scoped approved documents and validated local cases for an authorized machine."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        machine = self.assets.get_machine(machine_id)
        if machine is None:
            return None
        if not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        factory_ids = self.assets.get_factory_ids_for_machine(
            machine.machine_id, tenant_id=machine.tenant_id
        )
        query = RetrievalQuery(
            tenant_id=machine.tenant_id,
            machine_id=machine.machine_id,
            target_incident_id=target_incident_id,
            operating_regime=operating_regime,
            observed_channels=tuple(observed_channels),
            unavailable_channels=tuple(unavailable_channels),
            symptoms=tuple(symptoms),
            equipment_tags=(machine.machine_id, "motor"),
            max_passages=max_passages,
            max_local_cases=max_local_cases,
            factory_ids=factory_ids,
        )
        return self.knowledge.retrieve_for_incident(query)

    def resolve_citation(
        self,
        evidence_id: str,
        session_token: Optional[str] = None,
        *,
        machine_id: Optional[str] = None,
    ) -> Optional[ResolvedCitation]:
        """Resolve an evidence citation (obs, doc, lcase) under current tenant, machine, and lifecycle permissions."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        req_machine = (machine_id or "").strip() or None
        req_factory_ids: Tuple[str, ...] = ()
        if req_machine is not None:
            m_obj = self.assets.get_machine(req_machine)
            if m_obj is None or not self.identity.can_inspect_machine(session.user_id, m_obj.tenant_id):
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="unknown",
                    limitation="Access denied",
                )
            req_factory_ids = self.assets.get_factory_ids_for_machine(
                m_obj.machine_id, tenant_id=m_obj.tenant_id
            )

        if evidence_id.startswith("obs:"):
            parts = evidence_id.split(":", 2)
            if len(parts) != 3:
                return ResolvedCitation(evidence_id=evidence_id, status="not_found", source_type="observation")
            _, source_id, event_id = parts
            binding = self.assets.get_binding(source_id)
            if binding is None:
                return ResolvedCitation(evidence_id=evidence_id, status="not_found", source_type="observation")
            machine = self.assets.get_machine(binding.machine_id)
            if machine is None or not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
                return ResolvedCitation(
                    evidence_id=evidence_id, status="denied", source_type="observation", limitation="Access denied"
                )
            if req_machine is not None and req_machine != machine.machine_id:
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="observation",
                    limitation="Observation belongs to a different machine",
                )
            for obs in self.telemetry.get_observations():
                if obs.source_id == source_id and obs.event_id == event_id and obs.machine_id == machine.machine_id:
                    return ResolvedCitation(
                        evidence_id=evidence_id,
                        status="accessible",
                        source_type="observation",
                        title=f"Telemetry {obs.channel} reading ({obs.provenance})",
                        version=obs.profile_version,
                        locator=obs.observed_at,
                        content=f"{obs.channel}={obs.value} {obs.unit} observed_at={obs.observed_at}",
                    )
            return ResolvedCitation(evidence_id=evidence_id, status="not_found", source_type="observation")

        orgs = self.identity.list_accessible_organizations(session.user_id)
        if evidence_id.startswith("scase:"):
            for org_id in orgs:
                res = self.exchange.resolve_shared_citation(org_id, evidence_id)
                if res.status in ("accessible", "retired", "withdrawn"):
                    return res
                if res.status == "denied":
                    return res
            return ResolvedCitation(evidence_id=evidence_id, status="denied", source_type="shared_case", limitation="Access denied")

        for org_id in orgs:
            res = self.knowledge.resolve_citation(
                org_id,
                evidence_id,
                machine_id=req_machine,
                factory_ids=req_factory_ids,
            )
            if res.status in ("accessible", "retired"):
                return res
            if res.status == "denied":
                return res
        return ResolvedCitation(evidence_id=evidence_id, status="denied", source_type="unknown", limitation="Access denied")

    def list_investigations_for_machine(
        self,
        machine_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[List[InvestigationJob]]:
        """List investigation jobs for an authorized machine."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        machine = self.assets.get_machine(machine_id)
        if machine is None or not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None
        return [j for j in self.investigations.list_jobs(machine.tenant_id) if j.machine_id == machine_id]

    def get_structured_diagnosis(
        self,
        job_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[StructuredDiagnosis]:
        """Return structured System C diagnosis for an authorized job."""
        job = self.get_investigation_job(job_id, session_token=session_token)
        if job is None:
            return None
        return self.diagnosis.get_diagnosis_for_job(job_id)

    def get_investigation_explanation(
        self,
        job_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Assemble inspectable multi-layer explanation for an authorized investigation."""
        job = self.get_investigation_job(job_id, session_token=session_token)
        if job is None:
            return None
        attempts = self.investigations.list_attempts(job_id)
        result = self.investigations.get_usable_result(job_id)
        finding = self.diagnosis.get_diagnosis_for_job(job_id)
        reviews = self.case_review.list_reviews(job_id)
        outcomes = self.case_review.list_outcomes(job_id)
        validated_case = (
            self.case_review.get_latest_validated_local_case(job.job_id, job.tenant_id)
            if reviews and reviews[-1].promoted_local_case_id else None
        )
        return assemble_investigation_explanation(
            job=job,
            attempts=attempts,
            result=result,
            finding=finding,
            reviews=reviews,
            outcomes=outcomes,
            validated_case=validated_case,
            external_assessment=finding.external_assessment if finding else None,
        )

    def submit_investigation_review(
        self,
        job_id: str,
        decision: str,
        rationale: str,
        session_token: Optional[str] = None,
        *,
        corrected_cause: Optional[str] = None,
        supporting_evidence_ids: Tuple[str, ...] = (),
        fault_signature: Optional[str] = None,
        operating_regime: str = "nominal",
        machine_category: str = "induction_motor",
        component_inventory: Tuple[str, ...] = (),
        sensor_capabilities: Tuple[str, ...] = (),
        observed_features: Tuple[str, ...] = (),
        replay_family_id: Optional[str] = None,
    ) -> Optional[EngineerReview]:
        """Record an authorized engineer review and promote validated local cases atomically."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        job = self.investigations.get_job(job_id)
        if job is None:
            return None
        machine = self.assets.get_machine(job.machine_id)
        if machine is None or not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        if not self.identity.can_review_investigation(session.user_id, machine.tenant_id):
            raise PermissionError("Engineer review permission denied")

        finding = self.diagnosis.get_diagnosis_for_job(job_id)
        if finding is None:
            raise ValueError(f"Investigation '{job_id}' has no committed diagnosis ready for review")

        with self._atomic():
            review = self.case_review.submit_review(
                job=job,
                finding=finding,
                decision=decision,
                rationale=rationale,
                reviewer_user_id=session.user_id,
                corrected_cause=corrected_cause,
                supporting_evidence_ids=supporting_evidence_ids,
                fault_signature=fault_signature,
                operating_regime=operating_regime,
                machine_category=machine_category,
                component_inventory=component_inventory,
                sensor_capabilities=sensor_capabilities,
                observed_features=observed_features,
                replay_family_id=replay_family_id,
            )
            self.investigations.mark_reviewed(job_id=job_id, decision=review.decision)
            return review

    def record_intervention_outcome(
        self,
        job_id: str,
        intervention_taken: str,
        observed_result: str,
        resolved_fault: Optional[bool] = None,
        session_token: Optional[str] = None,
    ) -> Optional[InterventionOutcome]:
        """Record a subsequent intervention outcome for an authorized investigation."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        job = self.investigations.get_job(job_id)
        if job is None:
            return None
        machine = self.assets.get_machine(job.machine_id)
        if machine is None or not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        if not self.identity.can_review_investigation(session.user_id, machine.tenant_id):
            raise PermissionError("Engineer review permission denied")

        with self._atomic():
            return self.case_review.record_outcome(
                job=job,
                intervention_taken=intervention_taken,
                observed_result=observed_result,
                resolved_fault=resolved_fault,
                recorded_by_user_id=session.user_id,
            )

    def list_validated_local_cases(
        self, session_token: Optional[str] = None
    ) -> Optional[List[LocalCaseRecord]]:
        """List validated local cases across caller's authorized organizations."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        orgs = self.identity.list_accessible_organizations(session.user_id)
        items: List[LocalCaseRecord] = []
        for org_id in orgs:
            if self.identity.can_inspect_machine(session.user_id, org_id):
                items.extend(
                    c
                    for c in self.knowledge._repo.list_local_cases(tenant_id=org_id)
                    if c.status == "validated"
                )
        items.sort(key=lambda c: (c.case_id, c.version))
        return items

    def list_shared_cases(
        self, session_token: Optional[str] = None
    ) -> Optional[List[SharedCaseRecord]]:
        """List exchange publications visible to caller (plus own withdrawn/superseded history)."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        orgs = self.identity.list_accessible_organizations(session.user_id)
        all_cases = self.exchange._repo.list_cases()
        visible: List[SharedCaseRecord] = []
        seen = set()
        for sc in all_cases:
            for org_id in orgs:
                if sc.owner_tenant_id == org_id or (
                    sc.status == "published" and sc.is_visible_to_tenant(org_id)
                ):
                    key = (sc.case_id, sc.version)
                    if key not in seen:
                        seen.add(key)
                        visible.append(sc)
        return visible

    def create_publication_preview(
        self,
        case_id: str,
        *,
        version: Optional[str] = None,
        audience_scope: str = "all_participants",
        allowed_tenant_ids: Tuple[str, ...] = (),
        internal_notes: Optional[str] = None,
        reviewer_display: Optional[str] = None,
        override_action: Optional[str] = None,
        override_outcome_summary: Optional[str] = None,
        override_critical_features: Optional[Tuple[str, ...]] = None,
        session_token: Optional[str] = None,
    ) -> Optional[SharedCasePreview]:
        """Generate an allowlisted, digest-bound sharing preview for an authorized publisher."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        orgs = self.identity.list_accessible_organizations(session.user_id)
        owner_org: Optional[str] = None
        for org_id in orgs:
            matches = [
                c
                for c in self.knowledge._repo.list_local_cases(tenant_id=org_id)
                if c.case_id == case_id
            ]
            if matches:
                owner_org = org_id
                break
        if owner_org is None:
            return None

        if not self.identity.can_publish_case(session.user_id, owner_org):
            raise PermissionError("Authorized publisher permission required to preview case publication")

        with self._atomic():
            return self.exchange.create_publication_preview(
                source_case_id=case_id,
                owner_tenant_id=owner_org,
                created_by_user_id=session.user_id,
                source_case_version=version,
                audience_scope=audience_scope,
                allowed_tenant_ids=allowed_tenant_ids,
                internal_notes=internal_notes,
                reviewer_display=reviewer_display,
                override_action=override_action,
                override_outcome_summary=override_outcome_summary,
                override_critical_features=override_critical_features,
            )

    def approve_and_publish_case(
        self,
        preview_id: str,
        *,
        expected_digest: str,
        source_alias: Optional[str] = None,
        session_token: Optional[str] = None,
    ) -> Optional[SharedCaseRecord]:
        """Approve a reviewed sharing preview by exact digest and publish an immutable exchange version."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        preview = self.exchange._repo.get_preview(preview_id)
        if preview is None:
            return None
        if not self.identity.can_access_organization(session.user_id, preview.owner_tenant_id):
            return None
        if not self.identity.can_publish_case(session.user_id, preview.owner_tenant_id):
            raise PermissionError("Authorized publisher permission required to publish shared case")

        with self._atomic():
            return self.exchange.approve_and_publish(
                preview_id=preview_id,
                expected_digest=expected_digest,
                published_by_user_id=session.user_id,
                source_alias=source_alias,
            )

    def withdraw_shared_case(
        self,
        case_id: str,
        version: str,
        *,
        reason: str = "Owner withdrawal",
        session_token: Optional[str] = None,
        leave_warm_cache_stale_for_test: bool = False,
    ) -> Optional[SharedCaseRecord]:
        """Withdraw an immutable published exchange case version for an authorized publisher."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None

        rec = self.exchange._repo.get_case_version(case_id, version)
        if rec is None:
            return None
        if not self.identity.can_access_organization(session.user_id, rec.owner_tenant_id):
            return None
        if not self.identity.can_publish_case(session.user_id, rec.owner_tenant_id):
            raise PermissionError("Authorized publisher permission required to withdraw shared case")

        with self._atomic():
            return self.exchange.withdraw_publication(
                case_id=case_id,
                version=version,
                actor_user_id=session.user_id,
                reason=reason,
                leave_warm_cache_stale_for_test=leave_warm_cache_stale_for_test,
            )

    def configure_machine_context_profile(
        self,
        machine_id: str,
        *,
        machine_category: str = "induction_motor",
        component_inventory: Tuple[str, ...] = ("stator", "rotor", "bearing"),
        available_features: Tuple[str, ...] = (),
        operating_regime: str = "nominal",
        profile_valid: bool = True,
    ) -> None:
        """Declare target asset engineering capabilities & critical features for CVFKS compatibility checks."""
        self._machine_context_profiles[machine_id] = {
            "machine_category": machine_category,
            "component_inventory": tuple(component_inventory),
            "available_features": tuple(available_features),
            "operating_regime": operating_regime,
            "profile_valid": profile_valid,
        }

    def set_exchange_available(self, available: bool) -> None:
        """Simulate exchange availability vs outage for local fallback verification (Doc 013 §6)."""
        self._exchange_available = bool(available)

    def get_cvfks_decision_trace(
        self, pool_id: str, session_token: Optional[str] = None
    ) -> Optional[Dict[str, object]]:
        """Retrieve persisted candidate pool snapshot and CVFKS compatibility decisions if authorized."""
        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        pool = self.cvfks._repo.get_pool(pool_id)
        if pool is None or not self.identity.can_inspect_machine(session.user_id, pool.tenant_id):
            return None
        decisions = self.cvfks._repo.list_decisions(pool_id)
        return {
            "pool": dataclasses.asdict(pool),
            "decisions": [dataclasses.asdict(d) for d in decisions],
        }

    def list_machine_scenarios(
        self,
        machine_id: str,
        session_token: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """List simulation scenarios annotated with support/unavailability for an authorized machine."""
        from digital_twin.features.simulation.role_demo import describe_scenarios_for_channels

        if not session_token:
            return None
        try:
            session = self.identity.resolve_session(session_token)
        except AuthenticationError:
            return None
        machine = self.assets.get_machine(machine_id)
        if machine is None or not self.identity.can_inspect_machine(session.user_id, machine.tenant_id):
            return None

        bindings = self.assets.get_bindings_for_machine(machine.machine_id)
        binding = next((b for b in bindings if b.source_type == "simulated"), None) or (
            bindings[0] if bindings else None
        )
        permitted = tuple(b for b in (binding.permitted_channels if binding else ()))
        factory_ids = self.assets.get_factory_ids_for_machine(
            machine.machine_id, tenant_id=machine.tenant_id
        )
        return {
            "machine_id": machine.machine_id,
            "display_name": machine.display_name,
            "factory_ids": list(factory_ids),
            "source_id": binding.source_id if binding else None,
            "permitted_channels": list(permitted),
            "scenarios": describe_scenarios_for_channels(permitted),
        }

    def run_machine_simulation(
        self,
        machine_id: str,
        scenario: str,
        session_token: Optional[str] = None,
        *,
        run_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        retry_failed: bool = False,
        seed: int = 42,
        duration_seconds: Optional[float] = None,
        reporting_interval_seconds: float = 1.0,
        model_fn: Optional[Any] = None,
    ) -> Optional[Dict[str, Any]]:
        """Execute an authorized, isolated machine fault simulation and save a durable investigation."""
        from digital_twin.features.simulation.role_demo import run_authorized_machine_simulation

        return run_authorized_machine_simulation(
            self,
            machine_id=machine_id,
            scenario=scenario,
            session_token=session_token or "",
            run_id=run_id,
            idempotency_key=idempotency_key,
            retry_failed=retry_failed,
            seed=seed,
            duration_seconds=duration_seconds,
            reporting_interval_seconds=reporting_interval_seconds,
            model_fn=model_fn,
        )







