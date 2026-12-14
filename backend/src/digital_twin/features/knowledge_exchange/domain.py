"""Domain models and deterministic allowlist minimization for controlled knowledge exchange.

CDT Stage 08 (Document 006 FR-11..13, NFR-01, NFR-03, Document 013 §§2-4, Document 020 VT-07..08):
- Enforces field-level allowlist minimization stripping tenant identifiers, raw machine IDs,
  local incident/observation/document IDs, reviewer identities, and internal notes.
- Computes canonical SHA-256 preview digests binding human publisher approval to the exact reviewed payload.
- Represents immutable versioned exchange publications (`published` -> `superseded` / `withdrawn`).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from digital_twin.features.knowledge.domain import LocalCaseRecord

ALLOWED_AUDIENCE_SCOPES = frozenset({"all_participants", "allowlist", "private_hold"})

BLOCKED_LABEL_PREFIXES = (
    "held_out_label:",
    "ground_truth_label:",
    "evaluator_answer:",
)


def _redact_text(text: str, forbidden_tokens: Sequence[str], excluded_log: List[str], field_name: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    for tok in forbidden_tokens:
        if tok and len(tok) >= 3 and tok in cleaned:
            cleaned = cleaned.replace(tok, "[REDACTED]")
            marker = f"redacted:{field_name}:{tok}"
            if marker not in excluded_log:
                excluded_log.append(marker)
    # Strip any internal obs:/doc:/lcase: ID tokens accidentally pasted into free text
    internal_ref_re = re.compile(r"\b(?:obs|doc|lcase):[A-Za-z0-9_.:-]+\b")
    if internal_ref_re.search(cleaned):
        cleaned = internal_ref_re.sub("[INTERNAL_REF_REMOVED]", cleaned)
        marker = f"redacted:{field_name}:internal_evidence_refs"
        if marker not in excluded_log:
            excluded_log.append(marker)
    return cleaned


@dataclass(frozen=True)
class MinimizedSharedPayload:
    """Allowlisted de-identified summary eligible for controlled cross-tenant exchange."""

    machine_category: str
    component_inventory: Tuple[str, ...]
    sensor_capabilities: Tuple[str, ...]
    critical_features: Tuple[str, ...]
    operating_regime: str
    source_provenance: str
    fault_signature: str
    confirmed_cause: str
    action: str
    outcome_summary: str
    applicability_limits: str
    replay_family_id: Optional[str] = None

    def to_canonical_dict(self) -> Dict[str, Any]:
        return {
            "machine_category": self.machine_category,
            "component_inventory": list(self.component_inventory),
            "sensor_capabilities": list(self.sensor_capabilities),
            "critical_features": list(self.critical_features),
            "operating_regime": self.operating_regime,
            "source_provenance": self.source_provenance,
            "fault_signature": self.fault_signature,
            "confirmed_cause": self.confirmed_cause,
            "action": self.action,
            "outcome_summary": self.outcome_summary,
            "applicability_limits": self.applicability_limits,
            "replay_family_id": self.replay_family_id,
        }


def compute_preview_digest(
    payload: MinimizedSharedPayload,
    source_case_id: str,
    source_case_version: str,
    audience_scope: str,
    allowed_tenant_ids: Tuple[str, ...],
) -> str:
    """Compute SHA-256 digest binding exact sanitized fields and audience scope."""
    canonical = {
        "source_case_id": source_case_id,
        "source_case_version": source_case_version,
        "audience_scope": audience_scope,
        "allowed_tenant_ids": sorted(set(allowed_tenant_ids)),
        "payload": payload.to_canonical_dict(),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def minimize_local_case_for_sharing(
    local_case: LocalCaseRecord,
    *,
    internal_notes: Optional[str] = None,
    reviewer_display: Optional[str] = None,
    override_action: Optional[str] = None,
    override_outcome_summary: Optional[str] = None,
    override_critical_features: Optional[Tuple[str, ...]] = None,
) -> Tuple[MinimizedSharedPayload, Tuple[str, ...]]:
    """Apply strict allowlist sanitization to produce a minimized shareable summary + audit list."""
    if local_case.status != "validated" or not local_case.confirmed_cause:
        raise ValueError("Only validated local cases with a confirmed cause can be previewed for sharing")

    excluded: List[str] = [
        f"excluded:tenant_id({local_case.tenant_id})",
        f"excluded:machine_id({local_case.machine_id})",
        f"excluded:source_incident_id({local_case.source_incident_id})",
    ]
    if local_case.validated_by:
        excluded.append("excluded:validated_by_identity")
    if local_case.evidence_refs:
        excluded.append(f"excluded:private_evidence_refs({len(local_case.evidence_refs)})")
    if internal_notes:
        excluded.append("excluded:internal_notes")
    if reviewer_display:
        excluded.append("excluded:reviewer_identity")

    forbidden = [
        local_case.tenant_id,
        local_case.machine_id,
        local_case.source_incident_id,
    ]
    if local_case.validated_by:
        forbidden.append(local_case.validated_by)
    if reviewer_display:
        forbidden.append(reviewer_display)

    raw_sig = _redact_text(local_case.fault_signature, forbidden, excluded, "fault_signature")
    raw_action = _redact_text(
        override_action if override_action is not None else local_case.intervention,
        forbidden,
        excluded,
        "action",
    )
    raw_outcome = _redact_text(
        override_outcome_summary if override_outcome_summary is not None else local_case.observed_outcome,
        forbidden,
        excluded,
        "outcome_summary",
    )
    raw_limits = _redact_text(local_case.applicability_limits, forbidden, excluded, "applicability_limits")

    for val in (raw_sig, raw_action, raw_outcome, raw_limits, local_case.confirmed_cause):
        low = val.lower()
        if any(prefix in low for prefix in BLOCKED_LABEL_PREFIXES):
            raise ValueError("Evaluator ground-truth label markers are prohibited in shared exchange payloads")

    crit_feats = tuple(
        sorted(set(override_critical_features if override_critical_features is not None else local_case.observed_features))
    )

    payload = MinimizedSharedPayload(
        machine_category=local_case.machine_category,
        component_inventory=tuple(sorted(set(local_case.component_inventory))),
        sensor_capabilities=tuple(sorted(set(local_case.sensor_capabilities))),
        critical_features=crit_feats,
        operating_regime=local_case.operating_regime,
        source_provenance=local_case.source_provenance,
        fault_signature=raw_sig,
        confirmed_cause=local_case.confirmed_cause,
        action=raw_action,
        outcome_summary=raw_outcome,
        applicability_limits=raw_limits,
        replay_family_id=local_case.replay_family_id,
    )
    return payload, tuple(excluded)


@dataclass(frozen=True)
class SharedCasePreview:
    """Minimized exchange publication preview awaiting explicit human publisher approval."""

    preview_id: str
    source_case_id: str
    source_case_version: str
    owner_tenant_id: str
    preview_digest: str
    payload: MinimizedSharedPayload
    excluded_fields: Tuple[str, ...]
    audience_scope: str
    allowed_tenant_ids: Tuple[str, ...]
    created_by: str
    created_at: str


@dataclass(frozen=True)
class SharedCaseRecord:
    """Immutable published version in the controlled cross-tenant exchange repository."""

    case_id: str
    version: str
    source_case_id: str
    source_case_version: str
    owner_tenant_id: str
    source_alias: str
    machine_category: str
    component_inventory: Tuple[str, ...]
    sensor_capabilities: Tuple[str, ...]
    critical_features: Tuple[str, ...]
    operating_regime: str
    source_provenance: str
    fault_signature: str
    confirmed_cause: str
    action: str
    outcome_summary: str
    applicability_limits: str
    status: str  # "published", "superseded", "withdrawn"
    audience_scope: str  # "all_participants", "allowlist", "private_hold"
    allowed_tenant_ids: Tuple[str, ...]
    preview_id: str
    preview_digest: str
    published_by: str
    published_at: str
    supersedes_version: Optional[str] = None
    withdrawn_by: Optional[str] = None
    withdrawn_at: Optional[str] = None
    withdrawal_reason: Optional[str] = None
    replay_family_id: Optional[str] = None

    def is_visible_to_tenant(self, recipient_tenant_id: str) -> bool:
        """Check whether recipient tenant lies within authorized audience scope."""
        if self.audience_scope == "all_participants":
            return True
        if self.audience_scope == "allowlist":
            return recipient_tenant_id in self.allowed_tenant_ids or recipient_tenant_id == self.owner_tenant_id
        if self.audience_scope == "private_hold":
            return recipient_tenant_id == self.owner_tenant_id
        return False

    @property
    def evidence_id(self) -> str:
        return f"scase:{self.case_id}:{self.version}"
