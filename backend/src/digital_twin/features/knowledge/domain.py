"""Domain models for tenant-scoped local knowledge retrieval.

CDT Stage 06 · Checkpoint 06C (Document 006 FR-07-08, FR-10, Document 011 §§2-6, Document 032 Stage 06).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Optional, Tuple

VALID_DOCUMENT_SOURCE_TYPES = frozenset(
    {"manual", "sop", "procedure", "incident_report", "maintenance_log", "internal_guidance"}
)

DOCUMENT_TYPE_LABELS = {
    "manual": "Maintenance Manual",
    "sop": "SOP",
    "procedure": "SOP",
    "incident_report": "Historical Incident Report",
    "maintenance_log": "Maintenance Log",
    "internal_guidance": "Internal Guidance",
}


def validate_document_source_type(raw: Optional[str]) -> str:
    """Validate and normalize document source type against all diagram knowledge base categories."""
    clean = (raw or "manual").strip().lower()
    aliases = {
        "maintenance_manual": "manual",
        "manuals": "manual",
        "standard_operating_procedure": "sop",
        "sops": "sop",
        "historical_incident_report": "incident_report",
        "incident": "incident_report",
        "incident_reports": "incident_report",
        "log": "maintenance_log",
        "maintenance_logs": "maintenance_log",
    }
    clean = aliases.get(clean, clean)
    if clean not in VALID_DOCUMENT_SOURCE_TYPES:
        raise ValueError(
            f"Unsupported document type '{raw}'. Allowed: manual, sop, incident_report, maintenance_log"
        )
    return clean


@dataclass(frozen=True)
class DocumentRevision:
    """Tenant-owned maintenance document revision with lifecycle status."""

    revision_id: str
    document_id: str
    tenant_id: str
    title: str
    source_type: str = "manual"  # "manual", "sop", "incident_report", "maintenance_log", "procedure", "internal_guidance"
    revision: str = "1.0"
    equipment_tags: Tuple[str, ...] = field(default_factory=tuple)
    status: str = "draft"  # "draft", "approved", "retired"
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None
    retired_at: Optional[str] = None
    created_at: str = ""
    applicable_factory_ids: Tuple[str, ...] = field(default_factory=tuple)
    applicable_machine_ids: Tuple[str, ...] = field(default_factory=tuple)
    source_filename: str = ""
    supersedes_revision_id: Optional[str] = None

    @property
    def is_eligible(self) -> bool:
        """True only when this document revision is currently approved for retrieval."""
        return self.status == "approved"


@dataclass(frozen=True)
class DocumentPassage:
    """Addressable, hashed excerpt belonging to a document revision."""

    passage_id: str
    document_id: str
    revision_id: str
    tenant_id: str
    heading: str
    section_locator: str
    text: str
    component_tags: Tuple[str, ...] = field(default_factory=tuple)
    channel_tags: Tuple[str, ...] = field(default_factory=tuple)
    content_hash: str = ""
    token_count: int = 0

    def __post_init__(self) -> None:
        if not self.content_hash:
            digest = hashlib.sha256(f"{self.heading}\n{self.text}".encode("utf-8")).hexdigest()
            object.__setattr__(self, "content_hash", digest)
        if self.token_count <= 0:
            object.__setattr__(self, "token_count", len(self.text.split()))


@dataclass(frozen=True)
class LocalCaseRecord:
    """Versioned local maintenance experience record isolated to its owning tenant."""

    case_id: str
    version: str
    tenant_id: str
    machine_id: str
    source_incident_id: str
    source_provenance: str = "simulated"
    operating_regime: str = "nominal"
    machine_category: str = "induction_motor"
    component_inventory: Tuple[str, ...] = field(default_factory=tuple)
    sensor_capabilities: Tuple[str, ...] = field(default_factory=tuple)
    observed_features: Tuple[str, ...] = field(default_factory=tuple)
    fault_signature: str = ""
    confirmed_cause: Optional[str] = None
    intervention: str = ""
    observed_outcome: str = ""
    evidence_refs: Tuple[str, ...] = field(default_factory=tuple)
    applicability_limits: str = ""
    status: str = "draft"  # "draft", "validated", "retired"
    validated_by: Optional[str] = None
    validated_at: Optional[str] = None
    retired_at: Optional[str] = None
    replay_family_id: Optional[str] = None

    @property
    def is_eligible(self) -> bool:
        """True only when validated with a confirmed cause and not retired."""
        return self.status == "validated" and bool(self.confirmed_cause)


@dataclass(frozen=True)
class IndexRevision:
    """Recorded manifest for an active lexical index snapshot per tenant."""

    index_revision_id: str
    tenant_id: str
    revision_ids: Tuple[str, ...] = field(default_factory=tuple)
    case_keys: Tuple[Tuple[str, str], ...] = field(default_factory=tuple)
    ranking_config: str = "lexical_metadata_v1"
    is_active: bool = True
    created_at: str = ""


@dataclass(frozen=True)
class RetrievalQuery:
    """Target incident context used to search tenant-scoped local passages and cases."""

    tenant_id: str
    machine_id: str
    target_incident_id: Optional[str] = None
    machine_category: str = "induction_motor"
    operating_regime: str = "nominal"
    observed_channels: Tuple[str, ...] = field(default_factory=tuple)
    unavailable_channels: Tuple[str, ...] = field(default_factory=tuple)
    symptoms: Tuple[str, ...] = field(default_factory=tuple)
    equipment_tags: Tuple[str, ...] = field(default_factory=tuple)
    max_passages: int = 5
    max_local_cases: int = 3
    max_passages_per_document: int = 2
    excluded_incident_ids: Tuple[str, ...] = field(default_factory=tuple)
    excluded_replay_families: Tuple[str, ...] = field(default_factory=tuple)
    factory_ids: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class RetrievedPassage:
    """Ranked and revalidated local document passage with stable reference identifier."""

    evidence_id: str
    passage: DocumentPassage
    document_title: str
    document_revision: str
    source_type: str
    score: float
    matched_terms: Tuple[str, ...] = field(default_factory=tuple)
    retrieval_reason: str = ""


@dataclass(frozen=True)
class RetrievedLocalCase:
    """Ranked and revalidated local case record with stable reference identifier."""

    evidence_id: str
    case: LocalCaseRecord
    score: float
    matched_terms: Tuple[str, ...] = field(default_factory=tuple)
    retrieval_reason: str = ""


@dataclass(frozen=True)
class LocalRetrievalResult:
    """Output of local retrieval preserving candidate counts and exclusions."""

    query: RetrievalQuery
    passages: Tuple[RetrievedPassage, ...] = field(default_factory=tuple)
    local_cases: Tuple[RetrievedLocalCase, ...] = field(default_factory=tuple)
    index_revision_id: Optional[str] = None
    excluded_ineligible_count: int = 0


@dataclass(frozen=True)
class ResolvedCitation:
    """Outcome of resolving an evidence identifier under current permissions and lifecycle."""

    evidence_id: str
    status: str  # "accessible", "retired", "denied", "not_found"
    source_type: str
    title: Optional[str] = None
    version: Optional[str] = None
    locator: Optional[str] = None
    content: Optional[str] = None
    limitation: Optional[str] = None
