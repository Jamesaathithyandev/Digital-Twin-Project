"""Controlled knowledge exchange workflow and ordinary D1 retrieval service.

CDT Stage 08 (Document 006 FR-11..13, FR-17..18, NFR-01, NFR-03, Document 013 §§2-4, Document 020 VT-07..08).
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from digital_twin.features.knowledge.domain import ResolvedCitation
from digital_twin.features.knowledge.service import KnowledgeService
from digital_twin.features.knowledge_exchange.domain import (
    ALLOWED_AUDIENCE_SCOPES,
    SharedCasePreview,
    SharedCaseRecord,
    compute_preview_digest,
    minimize_local_case_for_sharing,
)
from digital_twin.features.knowledge_exchange.repository import (
    TestOnlyInMemoryExchangeRepository,
)

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def _default_source_alias(tenant_id: str) -> str:
    digest = hashlib.sha256(f"exchange-alias:{tenant_id}".encode("utf-8")).hexdigest()[:8]
    return f"participant-{digest}"


@dataclass(frozen=True)
class D1ExchangeRankResult:
    """Result of ordinary D1 shared-case retrieval from an authorized candidate pool."""

    pool_id: str
    candidates_considered: int
    admitted_cases: Tuple[SharedCaseRecord, ...]
    scores: Tuple[Dict[str, Any], ...]
    fallback_reason: Optional[str] = None


class KnowledgeExchangeService:
    """In-process controlled exchange service handling previews, approvals, withdrawals, and D1 ranking."""

    def __init__(
        self,
        knowledge_service: KnowledgeService,
        repository: Optional[object] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._knowledge = knowledge_service
        self._repo = repository or TestOnlyInMemoryExchangeRepository()
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        # Warm candidate cache for VT-08 authoritative revalidation tests
        self._warm_cache: Dict[str, List[SharedCaseRecord]] = {}

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock

    def _now_iso(self) -> str:
        dt = self._clock()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    def create_publication_preview(
        self,
        source_case_id: str,
        owner_tenant_id: str,
        created_by_user_id: str,
        *,
        source_case_version: Optional[str] = None,
        audience_scope: str = "all_participants",
        allowed_tenant_ids: Tuple[str, ...] = (),
        internal_notes: Optional[str] = None,
        reviewer_display: Optional[str] = None,
        override_action: Optional[str] = None,
        override_outcome_summary: Optional[str] = None,
        override_critical_features: Optional[Tuple[str, ...]] = None,
    ) -> SharedCasePreview:
        """Create a deterministic allowlisted publication preview with digest binding."""
        scope = (audience_scope or "all_participants").strip().lower()
        if scope not in ALLOWED_AUDIENCE_SCOPES:
            raise ValueError(f"Unsupported audience scope '{audience_scope}'")

        clean_allowed = tuple(sorted({t.strip() for t in allowed_tenant_ids if t and t.strip()}))
        if scope == "allowlist" and not clean_allowed:
            raise ValueError("audience_scope='allowlist' requires at least one allowed_tenant_id")

        cases = [
            c
            for c in self._knowledge._repo.list_local_cases(tenant_id=owner_tenant_id)
            if c.case_id == source_case_id and c.status == "validated"
        ]
        if source_case_version is not None:
            cases = [c for c in cases if c.version == source_case_version]

        if not cases:
            raise ValueError(
                f"No eligible validated local case '{source_case_id}' found for organization"
            )
        target_case = cases[-1]

        payload, excluded = minimize_local_case_for_sharing(
            target_case,
            internal_notes=internal_notes,
            reviewer_display=reviewer_display,
            override_action=override_action,
            override_outcome_summary=override_outcome_summary,
            override_critical_features=override_critical_features,
        )
        digest = compute_preview_digest(
            payload=payload,
            source_case_id=target_case.case_id,
            source_case_version=target_case.version,
            audience_scope=scope,
            allowed_tenant_ids=clean_allowed,
        )
        preview = SharedCasePreview(
            preview_id=f"prev-{uuid.uuid4().hex[:12]}",
            source_case_id=target_case.case_id,
            source_case_version=target_case.version,
            owner_tenant_id=owner_tenant_id,
            preview_digest=digest,
            payload=payload,
            excluded_fields=excluded,
            audience_scope=scope,
            allowed_tenant_ids=clean_allowed,
            created_by=created_by_user_id,
            created_at=self._now_iso(),
        )
        self._repo.save_preview(preview)
        return preview

    def approve_and_publish(
        self,
        preview_id: str,
        expected_digest: str,
        published_by_user_id: str,
        *,
        source_alias: Optional[str] = None,
    ) -> SharedCaseRecord:
        """Publish an immutable shared case strictly bound to an approved preview digest."""
        preview = self._repo.get_preview(preview_id)
        if preview is None:
            raise ValueError(f"Publication preview '{preview_id}' not found")

        if expected_digest != preview.preview_digest:
            raise ValueError(
                "Publication preview digest mismatch: the preview must be reviewed again before approval"
            )

        # Ensure source local case is still validated (not withdrawn/retired since preview)
        source_matches = [
            c
            for c in self._knowledge._repo.list_local_cases(tenant_id=preview.owner_tenant_id)
            if c.case_id == preview.source_case_id and c.version == preview.source_case_version
        ]
        if not source_matches or source_matches[0].status != "validated":
            raise ValueError(
                "Source local case is no longer validated for exchange publication"
            )

        # Duplicate identical approval idempotently returns the existing immutable record
        existing = self._repo.get_by_preview_digest(
            preview.owner_tenant_id,
            preview.source_case_id,
            preview.source_case_version,
            preview.preview_digest,
        )
        if existing is not None:
            return existing

        shared_case_id = f"sc-{preview.source_case_id}"
        existing_versions = self._repo.list_cases(source_case_id=preview.source_case_id)
        published_priors = [c for c in existing_versions if c.status == "published"]
        supersedes_version = published_priors[-1].version if published_priors else None
        next_major = len(existing_versions) + 1
        version_str = f"{next_major}.0"

        clean_alias = (source_alias or "").strip() or _default_source_alias(preview.owner_tenant_id)
        if clean_alias == preview.owner_tenant_id:
            clean_alias = _default_source_alias(preview.owner_tenant_id)

        p = preview.payload
        record = SharedCaseRecord(
            case_id=shared_case_id,
            version=version_str,
            source_case_id=preview.source_case_id,
            source_case_version=preview.source_case_version,
            owner_tenant_id=preview.owner_tenant_id,
            source_alias=clean_alias,
            machine_category=p.machine_category,
            component_inventory=p.component_inventory,
            sensor_capabilities=p.sensor_capabilities,
            critical_features=p.critical_features,
            operating_regime=p.operating_regime,
            source_provenance=p.source_provenance,
            fault_signature=p.fault_signature,
            confirmed_cause=p.confirmed_cause,
            action=p.action,
            outcome_summary=p.outcome_summary,
            applicability_limits=p.applicability_limits,
            status="published",
            audience_scope=preview.audience_scope,
            allowed_tenant_ids=preview.allowed_tenant_ids,
            preview_id=preview.preview_id,
            preview_digest=preview.preview_digest,
            published_by=published_by_user_id,
            published_at=self._now_iso(),
            supersedes_version=supersedes_version,
            replay_family_id=p.replay_family_id,
        )
        saved = self._repo.publish_case_version(record, supersedes_version=supersedes_version)
        self._warm_cache.clear()
        return saved

    def withdraw_publication(
        self,
        case_id: str,
        version: str,
        actor_user_id: str,
        reason: str,
        *,
        leave_warm_cache_stale_for_test: bool = False,
    ) -> Optional[SharedCaseRecord]:
        """Withdraw an immutable published case version and trigger exchange revalidation."""
        clean_reason = (reason or "").strip() or "Owner withdrawal"
        updated = self._repo.withdraw_case(
            case_id=case_id,
            version=version,
            actor_id=actor_user_id,
            reason=clean_reason,
            withdrawn_at=self._now_iso(),
        )
        if updated is not None and not leave_warm_cache_stale_for_test:
            self._warm_cache.clear()
        return updated

    def build_authorized_candidate_pool(
        self,
        recipient_tenant_id: str,
        *,
        target_incident_id: Optional[str] = None,
        exclude_replay_family_id: Optional[str] = None,
        exclude_same_tenant: bool = False,
        pool_id: Optional[str] = None,
        use_warm_cache: bool = True,
    ) -> Tuple[str, Tuple[SharedCaseRecord, ...]]:
        """Build deterministically ordered authorized exchange pool (identical starting pool for D1 & D2).

        Even when a warm cache contains older entries (VT-08), every candidate is authoritatively
        revalidated against live repository status ('published') and audience permissions before
        entering the pool.
        """
        eff_pool_id = pool_id or f"pool-{uuid.uuid4().hex[:12]}"
        cache_key = "global_published"

        raw_candidates: Optional[List[SharedCaseRecord]] = (
            list(self._warm_cache[cache_key]) if use_warm_cache and cache_key in self._warm_cache else None
        )
        if raw_candidates is None:
            raw_candidates = self._repo.list_cases(status="published")
            if use_warm_cache:
                self._warm_cache[cache_key] = list(raw_candidates)

        admitted: List[SharedCaseRecord] = []
        seen_keys = set()
        for cached_item in raw_candidates:
            # Authoritative revalidation against store prevents stale warm-cache resurrection
            live = self._repo.get_case_version(cached_item.case_id, cached_item.version)
            if live is None or live.status != "published":
                continue
            if not live.is_visible_to_tenant(recipient_tenant_id):
                continue
            if exclude_same_tenant and live.owner_tenant_id == recipient_tenant_id:
                continue
            if (
                target_incident_id
                and live.owner_tenant_id == recipient_tenant_id
                and live.source_case_id == f"lcase-{target_incident_id}"
            ):
                continue
            if (
                exclude_replay_family_id
                and live.replay_family_id
                and live.replay_family_id == exclude_replay_family_id
            ):
                continue
            key = (live.case_id, live.version)
            if key not in seen_keys:
                seen_keys.add(key)
                admitted.append(live)

        admitted.sort(key=lambda c: (c.case_id, c.version))
        return eff_pool_id, tuple(admitted)

    def rank_ordinary_d1(
        self,
        pool_id: str,
        candidate_pool: Tuple[SharedCaseRecord, ...],
        symptoms: Sequence[str],
        machine_category: str = "induction_motor",
        operating_regime: str = "nominal",
        top_k: int = 2,
    ) -> D1ExchangeRankResult:
        """Rank authorized candidate pool using ordinary lexical + metadata overlap (D1 baseline).

        Intentionally does NOT run CVFKS mandatory compatibility gating or critical-feature
        withholding checks (which belong to D2 in Stage 09).
        """
        if not candidate_pool:
            return D1ExchangeRankResult(
                pool_id=pool_id,
                candidates_considered=0,
                admitted_cases=(),
                scores=(),
                fallback_reason="No authorized published cases available in exchange pool.",
            )

        query_tokens = _tokenize(" ".join(list(symptoms) + [machine_category, operating_regime]))
        scored: List[Tuple[float, SharedCaseRecord, Dict[str, Any]]] = []
        for sc in candidate_pool:
            case_tokens = _tokenize(
                f"{sc.fault_signature} {sc.confirmed_cause} {sc.action} "
                f"{sc.machine_category} {sc.operating_regime} {' '.join(sc.sensor_capabilities)}"
            )
            overlap = len(query_tokens & case_tokens)
            score = round(overlap / max(1, len(query_tokens)), 4)
            if sc.machine_category == machine_category:
                score = round(score + 0.15, 4)
            if overlap > 0 or score >= 0.15:
                scored.append(
                    (
                        score,
                        sc,
                        {
                            "case_id": sc.case_id,
                            "case_version": sc.version,
                            "source_alias": sc.source_alias,
                            "confirmed_cause": sc.confirmed_cause,
                            "status": "admitted_d1_ordinary",
                            "score": score,
                            "reason": f"Lexical/metadata similarity score {score:.2f} (no CVFKS gating)",
                        },
                    )
                )

        scored.sort(
            key=lambda item: (
                -item[0],
                (item[1].confirmed_cause or "").lower(),
                item[1].fault_signature.lower(),
                item[1].case_id,
                item[1].version,
            )
        )
        chosen = scored[:top_k]
        if not chosen:
            return D1ExchangeRankResult(
                pool_id=pool_id,
                candidates_considered=len(candidate_pool),
                admitted_cases=(),
                scores=(),
                fallback_reason="No shared cases met ordinary D1 similarity threshold.",
            )

        return D1ExchangeRankResult(
            pool_id=pool_id,
            candidates_considered=len(candidate_pool),
            admitted_cases=tuple(item[1] for item in chosen),
            scores=tuple(item[2] for item in chosen),
            fallback_reason=None,
        )

    def resolve_shared_citation(
        self, recipient_tenant_id: str, evidence_id: str
    ) -> ResolvedCitation:
        """Resolve `scase:<case_id>:<version>` under audience visibility and withdrawal lifecycle."""
        if not evidence_id.startswith("scase:"):
            return ResolvedCitation(evidence_id=evidence_id, status="not_found", source_type="shared_case")
        parts = evidence_id.split(":", 2)
        if len(parts) != 3:
            return ResolvedCitation(evidence_id=evidence_id, status="not_found", source_type="shared_case")
        _, case_id, version = parts
        rec = self._repo.get_case_version(case_id, version)
        if rec is None:
            return ResolvedCitation(evidence_id=evidence_id, status="not_found", source_type="shared_case")
        if not rec.is_visible_to_tenant(recipient_tenant_id):
            return ResolvedCitation(
                evidence_id=evidence_id,
                status="denied",
                source_type="shared_case",
                limitation="Access denied by publication audience policy",
            )
        if rec.status == "withdrawn":
            return ResolvedCitation(
                evidence_id=evidence_id,
                status="withdrawn",
                source_type="shared_case",
                version=rec.version,
                limitation=f"Publication withdrawn ({rec.withdrawal_reason or 'owner withdrawal'}); excluded from exchange.",
            )
        if rec.status == "superseded":
            return ResolvedCitation(
                evidence_id=evidence_id,
                status="retired",
                source_type="shared_case",
                title=f"Historical Shared Case {rec.case_id} ({rec.source_alias})",
                version=rec.version,
                content=f"Cause: {rec.confirmed_cause}; Action: {rec.action}",
                limitation="Superseded historical exchange version; permitted for past audit only.",
            )
        return ResolvedCitation(
            evidence_id=evidence_id,
            status="accessible",
            source_type="shared_case",
            title=f"Shared Exchange Case {rec.case_id} ({rec.source_alias})",
            version=rec.version,
            locator=f"{rec.machine_category} / {rec.operating_regime}",
            content=(
                f"Cause: {rec.confirmed_cause}. Signature: {rec.fault_signature}. "
                f"Action: {rec.action}. Outcome: {rec.outcome_summary}."
            ),
        )
