"""Tenant-scoped local knowledge indexing, lexical retrieval, and citation resolution.

CDT Stage 06 · Checkpoint 06C (Document 006 FR-07-08, FR-10, Document 011 §§2-6, Document 032 Stage 06).
"""

from __future__ import annotations

import dataclasses
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from digital_twin.features.knowledge.domain import (
    DOCUMENT_TYPE_LABELS,
    DocumentPassage,
    DocumentRevision,
    IndexRevision,
    LocalCaseRecord,
    LocalRetrievalResult,
    ResolvedCitation,
    RetrievalQuery,
    RetrievedLocalCase,
    RetrievedPassage,
    validate_document_source_type,
)
from digital_twin.features.knowledge.repository import TestOnlyInMemoryKnowledgeRepository

DISALLOWED_LABEL_MARKERS = ("held_out_label:", "ground_truth_label:", "evaluator_answer:")

_TERM_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "overheating": ("thermal", "temperature", "hot", "heat"),
    "temperature": ("thermal", "heat", "celsius", "overheating"),
    "overload": ("current", "ampere", "amps", "load", "torque"),
    "current": ("ampere", "amps", "electrical", "overload"),
    "vibration": ("rms", "acceleration", "bearing", "imbalance", "oscillation"),
    "bearing": ("vibration", "wear", "degradation", "friction"),
    "imbalance": ("rotor", "vibration", "unbalance"),
    "stall": ("rpm", "zero", "locked", "rotor", "speed"),
    "rpm": ("speed", "rotational", "velocity"),
    "pressure": ("bar", "kpa", "manifold", "discharge", "psi", "drop", "compressor", "leak"),
    "malfunction": ("sensor", "dropout", "stale", "implausible", "fault", "clipped", "quality"),
    "sensor_fault": ("sensor", "malfunction", "clipped", "missing", "dropout", "quality"),
}

_GENERIC_DOMAIN_TOKENS = frozenset(
    {
        "motor",
        "machine",
        "equipment",
        "device",
        "unit",
        "system",
        "check",
        "checks",
        "inspection",
        "inspect",
        "manual",
        "sop",
        "procedure",
        "report",
        "log",
        "maintenance",
        "reading",
        "readings",
        "sensor",
        "sensors",
        "value",
        "values",
        "status",
        "history",
        "data",
        "note",
        "notes",
        "housing",
        "panel",
        "weekly",
        "daily",
        "ambient",
        "room",
        "floor",
        "nominal",
    }
)


def _tokenize(text: str) -> Set[str]:
    return set(re.findall(r"[a-z0-9_]+", (text or "").lower()))


def _expand_query_terms(terms: Iterable[str]) -> Set[str]:
    base: Set[str] = set()
    for t in terms:
        base.update(_tokenize(t))
    expanded = set(base)
    for tok in list(base):
        expanded.update(_TERM_SYNONYMS.get(tok, ()))
    return expanded


def _assert_no_evaluator_label_leakage(text: str) -> None:
    lowered = (text or "").lower()
    for marker in DISALLOWED_LABEL_MARKERS:
        if marker in lowered:
            raise ValueError(
                f"Disallowed evaluator label marker '{marker}' cannot enter diagnostic knowledge store"
            )


def _revision_applies_to_ids(
    rev: DocumentRevision,
    machine_id: Optional[str],
    factory_ids: Tuple[str, ...] = (),
) -> bool:
    """Enforce factory and machine applicability boundaries within a tenant."""
    if rev.applicable_machine_ids:
        return bool(machine_id and machine_id in rev.applicable_machine_ids)
    if rev.applicable_factory_ids:
        return bool(set(factory_ids) & set(rev.applicable_factory_ids))
    return True


def _revision_applies_to_query(rev: DocumentRevision, query: RetrievalQuery) -> bool:
    """Enforce factory and machine applicability boundaries for retrieval queries."""
    return _revision_applies_to_ids(rev, query.machine_id, query.factory_ids)


class KnowledgeService:
    """Scoped service managing tenant documents, passages, local cases, and lexical retrieval."""

    def __init__(
        self,
        repository: Optional[TestOnlyInMemoryKnowledgeRepository] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._repo = repository or TestOnlyInMemoryKnowledgeRepository()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock

    def _now_iso(self) -> str:
        dt = self._clock()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    def register_document_revision(
        self,
        document_id: str,
        tenant_id: str,
        title: str,
        revision: str = "1.0",
        equipment_tags: Tuple[str, ...] = (),
        revision_id: Optional[str] = None,
        approve: bool = False,
        approved_by: Optional[str] = None,
        applicable_factory_ids: Tuple[str, ...] = (),
        applicable_machine_ids: Tuple[str, ...] = (),
        source_filename: str = "",
        supersedes_revision_id: Optional[str] = None,
        source_type: str = "manual",
    ) -> DocumentRevision:
        """Register a tenant-owned document revision (starts draft unless approved explicitly)."""
        _assert_no_evaluator_label_leakage(title)
        if not title or not title.strip():
            raise ValueError("Document title is required")
        clean_source_type = validate_document_source_type(source_type)
        rev_id = revision_id or f"rev-{document_id}-{revision}-{uuid.uuid4().hex[:6]}"
        existing = self._repo.get_revision(rev_id)
        if existing is not None:
            raise ValueError(f"Document revision '{rev_id}' already exists")

        now_iso = self._now_iso()
        status = "approved" if approve else "draft"
        doc_rev = DocumentRevision(
            revision_id=rev_id,
            document_id=document_id,
            tenant_id=tenant_id,
            title=title.strip(),
            source_type=clean_source_type,
            revision=revision,
            equipment_tags=tuple(t.lower() for t in equipment_tags),
            status=status,
            approved_by=approved_by if approve else None,
            approved_at=now_iso if approve else None,
            created_at=now_iso,
            applicable_factory_ids=tuple(
                dict.fromkeys(str(f).strip() for f in applicable_factory_ids if str(f).strip())
            ),
            applicable_machine_ids=tuple(
                dict.fromkeys(str(m).strip() for m in applicable_machine_ids if str(m).strip())
            ),
            source_filename=(source_filename or "").strip(),
            supersedes_revision_id=supersedes_revision_id,
        )
        self._repo.save_revision(doc_rev)
        return doc_rev

    def approve_document_revision(self, revision_id: str, approved_by: str) -> DocumentRevision:
        """Approve a draft document revision so its passages become eligible for retrieval."""
        rev = self._repo.get_revision(revision_id)
        if rev is None:
            raise ValueError(f"Document revision '{revision_id}' not found")
        if rev.status == "retired":
            raise ValueError(f"Retired document revision '{revision_id}' cannot be re-approved")

        now_iso = self._now_iso()
        if rev.supersedes_revision_id:
            prev = self._repo.get_revision(rev.supersedes_revision_id)
            if (
                prev is not None
                and prev.tenant_id == rev.tenant_id
                and prev.document_id == rev.document_id
                and prev.status == "approved"
            ):
                retired_prev = dataclasses.replace(prev, status="retired", retired_at=now_iso)
                self._repo.save_revision(retired_prev)

        updated = dataclasses.replace(
            rev,
            status="approved",
            approved_by=approved_by,
            approved_at=now_iso,
        )
        self._repo.save_revision(updated)
        return updated

    def retire_document_revision(self, revision_id: str) -> DocumentRevision:
        """Retire a document revision so it immediately exits current retrieval."""
        rev = self._repo.get_revision(revision_id)
        if rev is None:
            raise ValueError(f"Document revision '{revision_id}' not found")
        updated = dataclasses.replace(rev, status="retired", retired_at=self._now_iso())
        self._repo.save_revision(updated)
        return updated

    def add_document_passage(
        self,
        revision_id: str,
        heading: str,
        section_locator: str,
        text: str,
        component_tags: Tuple[str, ...] = (),
        channel_tags: Tuple[str, ...] = (),
        passage_id: Optional[str] = None,
    ) -> DocumentPassage:
        """Attach an addressable passage to a draft document revision."""
        rev = self._repo.get_revision(revision_id)
        if rev is None:
            raise ValueError(f"Document revision '{revision_id}' not found")
        if rev.status != "draft":
            raise ValueError(
                f"Document revision '{revision_id}' is {rev.status} and cannot be modified; create a new revision to edit."
            )
        _assert_no_evaluator_label_leakage(f"{heading} {text}")

        pid = passage_id or f"pas-{uuid.uuid4().hex[:10]}"
        if self._repo.get_passage(pid) is not None:
            raise ValueError(f"Document passage '{pid}' already exists")

        passage = DocumentPassage(
            passage_id=pid,
            document_id=rev.document_id,
            revision_id=rev.revision_id,
            tenant_id=rev.tenant_id,
            heading=heading,
            section_locator=section_locator,
            text=text,
            component_tags=tuple(c.lower() for c in component_tags),
            channel_tags=tuple(c.lower() for c in channel_tags),
        )
        self._repo.save_passage(passage)
        return passage

    def update_draft_revision(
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
    ) -> DocumentRevision:
        """Edit metadata and/or sections on an unapproved draft revision."""
        rev = self._repo.get_revision(revision_id)
        if rev is None:
            raise ValueError(f"Document revision '{revision_id}' not found")
        if rev.status != "draft":
            raise ValueError(
                f"Document revision '{revision_id}' is {rev.status} and locked; create a new revision to edit."
            )

        new_title = title.strip() if title is not None else rev.title
        if not new_title:
            raise ValueError("Document title is required")
        _assert_no_evaluator_label_leakage(new_title)
        clean_source_type = (
            validate_document_source_type(source_type)
            if source_type is not None
            else rev.source_type
        )

        updated = dataclasses.replace(
            rev,
            title=new_title,
            source_type=clean_source_type,
            equipment_tags=(
                tuple(t.lower() for t in equipment_tags)
                if equipment_tags is not None
                else rev.equipment_tags
            ),
            applicable_factory_ids=(
                tuple(dict.fromkeys(str(f).strip() for f in applicable_factory_ids if str(f).strip()))
                if applicable_factory_ids is not None
                else rev.applicable_factory_ids
            ),
            applicable_machine_ids=(
                tuple(dict.fromkeys(str(m).strip() for m in applicable_machine_ids if str(m).strip()))
                if applicable_machine_ids is not None
                else rev.applicable_machine_ids
            ),
            source_filename=source_filename.strip() if source_filename is not None else rev.source_filename,
        )
        self._repo.save_revision(updated)

        if passages is not None:
            new_records: List[DocumentPassage] = []
            for idx, item in enumerate(passages, 1):
                heading = str(item.get("heading", "") or f"Section {idx}").strip()
                locator = str(item.get("section_locator", "") or f"Section {idx}").strip()
                body = str(item.get("text", "")).strip()
                if not body:
                    raise ValueError(f"Section {idx} text cannot be empty")
                _assert_no_evaluator_label_leakage(f"{heading} {body}")
                new_records.append(
                    DocumentPassage(
                        passage_id=f"pas-{uuid.uuid4().hex[:10]}",
                        document_id=updated.document_id,
                        revision_id=updated.revision_id,
                        tenant_id=updated.tenant_id,
                        heading=heading,
                        section_locator=locator,
                        text=body,
                        component_tags=tuple(str(c).lower() for c in item.get("component_tags", ())),
                        channel_tags=tuple(str(c).lower() for c in item.get("channel_tags", ())),
                    )
                )
            if not new_records:
                raise ValueError("At least one passage section is required")
            self._repo.delete_passages_for_revision(updated.revision_id)
            for rec in new_records:
                self._repo.save_passage(rec)

        return updated

    def create_new_revision(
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
    ) -> DocumentRevision:
        """Create a new draft revision from an approved or retired revision without mutating history."""
        src = self._repo.get_revision(source_revision_id)
        if src is None:
            raise ValueError(f"Source document revision '{source_revision_id}' not found")

        existing_doc_revs = [
            r for r in self._repo.list_revisions(tenant_id=src.tenant_id) if r.document_id == src.document_id
        ]
        if new_revision and new_revision.strip():
            next_label = new_revision.strip()
        else:
            majors: List[int] = []
            for r in existing_doc_revs:
                m = re.match(r"^(\d+)", str(r.revision).strip())
                if m:
                    majors.append(int(m.group(1)))
            next_major = (max(majors) + 1) if majors else 2
            next_label = f"{next_major}.0"

        new_rev = self.register_document_revision(
            document_id=src.document_id,
            tenant_id=src.tenant_id,
            title=title.strip() if title is not None else src.title,
            source_type=source_type or src.source_type,
            revision=next_label,
            equipment_tags=tuple(equipment_tags) if equipment_tags is not None else src.equipment_tags,
            approve=False,
            applicable_factory_ids=(
                tuple(applicable_factory_ids) if applicable_factory_ids is not None else src.applicable_factory_ids
            ),
            applicable_machine_ids=(
                tuple(applicable_machine_ids) if applicable_machine_ids is not None else src.applicable_machine_ids
            ),
            source_filename=source_filename if source_filename is not None else src.source_filename,
            supersedes_revision_id=src.revision_id,
        )

        if passages is not None:
            self.update_draft_revision(new_rev.revision_id, passages=passages)
        else:
            src_passages = self._repo.list_passages(tenant_id=src.tenant_id, revision_id=src.revision_id)
            for p in src_passages:
                self.add_document_passage(
                    revision_id=new_rev.revision_id,
                    heading=p.heading,
                    section_locator=p.section_locator,
                    text=p.text,
                    component_tags=p.component_tags,
                    channel_tags=p.channel_tags,
                )
        return new_rev

    def record_local_case(
        self,
        case_id: str,
        version: str,
        tenant_id: str,
        machine_id: str,
        source_incident_id: str,
        source_provenance: str = "simulated",
        operating_regime: str = "nominal",
        machine_category: str = "induction_motor",
        component_inventory: Tuple[str, ...] = (),
        sensor_capabilities: Tuple[str, ...] = (),
        observed_features: Tuple[str, ...] = (),
        fault_signature: str = "",
        confirmed_cause: Optional[str] = None,
        intervention: str = "",
        observed_outcome: str = "",
        evidence_refs: Tuple[str, ...] = (),
        applicability_limits: str = "",
        replay_family_id: Optional[str] = None,
    ) -> LocalCaseRecord:
        """Create a draft local case record (requires explicit validation before retrieval)."""
        _assert_no_evaluator_label_leakage(f"{fault_signature} {intervention} {observed_outcome}")
        if self._repo.get_local_case(case_id, version) is not None:
            raise ValueError(f"Local case '{case_id}' version '{version}' already exists")

        case = LocalCaseRecord(
            case_id=case_id,
            version=version,
            tenant_id=tenant_id,
            machine_id=machine_id,
            source_incident_id=source_incident_id,
            source_provenance=source_provenance,
            operating_regime=operating_regime,
            machine_category=machine_category,
            component_inventory=tuple(c.lower() for c in component_inventory),
            sensor_capabilities=tuple(s.lower() for s in sensor_capabilities),
            observed_features=tuple(f.lower() for f in observed_features),
            fault_signature=fault_signature,
            confirmed_cause=confirmed_cause,
            intervention=intervention,
            observed_outcome=observed_outcome,
            evidence_refs=tuple(evidence_refs),
            applicability_limits=applicability_limits,
            status="draft",
            replay_family_id=replay_family_id,
        )
        self._repo.save_local_case(case)
        return case

    def validate_local_case(
        self,
        case_id: str,
        version: str,
        validated_by: str,
        confirmed_cause: Optional[str] = None,
    ) -> LocalCaseRecord:
        """Mark a local case validated by an authorized engineer so it enters tenant retrieval."""
        case = self._repo.get_local_case(case_id, version)
        if case is None:
            raise ValueError(f"Local case '{case_id}' version '{version}' not found")
        if case.status == "retired":
            raise ValueError(f"Retired local case '{case_id}' version '{version}' cannot be validated")

        cause = confirmed_cause if confirmed_cause is not None else case.confirmed_cause
        if not cause or not cause.strip() or cause.strip().lower() == "unresolved":
            raise ValueError("Unresolved cases cannot be promoted to validated local cases")

        updated = dataclasses.replace(
            case,
            confirmed_cause=cause.strip(),
            status="validated",
            validated_by=validated_by,
            validated_at=self._now_iso(),
        )
        self._repo.save_local_case(updated)
        return updated

    def retire_local_case(self, case_id: str, version: str) -> LocalCaseRecord:
        """Retire a local case version so it is immediately excluded from current retrieval."""
        case = self._repo.get_local_case(case_id, version)
        if case is None:
            raise ValueError(f"Local case '{case_id}' version '{version}' not found")
        updated = dataclasses.replace(case, status="retired", retired_at=self._now_iso())
        self._repo.save_local_case(updated)
        return updated

    def publish_index_revision(self, tenant_id: str) -> IndexRevision:
        """Publish an immutable index manifest capturing currently approved revisions and validated cases."""
        revs = [r.revision_id for r in self._repo.list_revisions(tenant_id) if r.is_eligible]
        cases = [(c.case_id, c.version) for c in self._repo.list_local_cases(tenant_id) if c.is_eligible]
        idx = IndexRevision(
            index_revision_id=f"idx-{tenant_id}-{uuid.uuid4().hex[:8]}",
            tenant_id=tenant_id,
            revision_ids=tuple(sorted(revs)),
            case_keys=tuple(sorted(cases)),
            ranking_config="lexical_metadata_v1",
            is_active=True,
            created_at=self._now_iso(),
        )
        self._repo.save_index_revision(idx)
        return idx

    def retrieve_for_incident(self, query: RetrievalQuery) -> LocalRetrievalResult:
        """Search tenant-scoped approved document passages and validated local cases.

        Enforces Document 011 §§2-6:
        - Hard tenant isolation: only records owned by query.tenant_id.
        - Hard status checks: only approved document revisions and validated local cases.
        - Distinct incident & replay family guard: never returns source case matching target incident
          or excluded replay families.
        - Authoritative revalidation even when an active IndexRevision includes now-retired IDs.
        - Deterministic tie-breaking by (-score, source_id, item_id).
        """
        raw_terms: List[str] = [
            *query.symptoms,
            *query.observed_channels,
            *query.equipment_tags,
            query.operating_regime,
            query.machine_category,
        ]
        query_tokens = _expand_query_terms(raw_terms)
        # Do not let unavailable channels act as positive symptom terms
        unavailable_norm = {c.strip().lower() for c in query.unavailable_channels}
        observed_norm = {c.strip().lower() for c in query.observed_channels}
        equip_norm = {e.strip().lower() for e in query.equipment_tags}

        active_idx = self._repo.get_active_index_revision(query.tenant_id)
        excluded_ineligible = 0

        # 1. Rank & revalidate tenant document passages
        revs_by_id: Dict[str, DocumentRevision] = {
            r.revision_id: r for r in self._repo.list_revisions(tenant_id=query.tenant_id)
        }
        passages = self._repo.list_passages(tenant_id=query.tenant_id)
        scored_passages: List[Tuple[float, str, str, RetrievedPassage]] = []

        for passage in passages:
            rev = revs_by_id.get(passage.revision_id)
            if rev is None or rev.tenant_id != query.tenant_id or not rev.is_eligible:
                excluded_ineligible += 1
                continue
            if not _revision_applies_to_query(rev, query):
                excluded_ineligible += 1
                continue

            doc_tokens = _tokenize(f"{rev.title} {passage.heading} {passage.text}")
            tag_tokens = set(rev.equipment_tags) | set(passage.component_tags) | set(passage.channel_tags)
            all_tokens = doc_tokens | tag_tokens

            matched = sorted(query_tokens & all_tokens)
            if not matched and query_tokens:
                continue

            specific_matched = [t for t in matched if t not in _GENERIC_DOMAIN_TOKENS]
            generic_matched = [t for t in matched if t in _GENERIC_DOMAIN_TOKENS]
            channel_overlap = sorted(observed_norm & set(passage.channel_tags))
            symptom_tokens = _expand_query_terms(query.symptoms) - _GENERIC_DOMAIN_TOKENS

            if symptom_tokens and not (set(specific_matched) & symptom_tokens) and not channel_overlap:
                # Reject surface-word distractors lacking either symptom concepts or observed channel alignment
                excluded_ineligible += 1
                continue

            score = (2.0 * len(specific_matched)) + (0.35 * len(generic_matched))
            reasons: List[str] = []
            if specific_matched:
                reasons.append(f"Matched diagnostic terms: {', '.join(specific_matched[:6])}")
            elif generic_matched:
                reasons.append(f"Matched general terms: {', '.join(generic_matched[:4])}")

            if channel_overlap:
                score += 2.0
                reasons.append(f"Channel tag match: {', '.join(channel_overlap)}")
            elif passage.channel_tags and observed_norm:
                # Document explicitly specifies different channel tags than currently observed
                score -= 1.5

            if query.machine_id in rev.applicable_machine_ids:
                score += 1.5
                reasons.append(f"Scoped to {query.machine_id}")
            elif bool(set(query.factory_ids) & set(rev.applicable_factory_ids)):
                score += 0.75
                reasons.append("Scoped to plant factory")
            elif equip_norm & set(rev.equipment_tags):
                score += 0.75
                reasons.append(f"Matched equipment tags: {', '.join(sorted(equip_norm & set(rev.equipment_tags)))}")

            # Penalize passages strictly focused on an unavailable channel
            if passage.channel_tags and set(passage.channel_tags).issubset(unavailable_norm):
                score -= 0.75

            if score < (2.0 if query_tokens else 0.1):
                excluded_ineligible += 1
                continue

            doc_label = DOCUMENT_TYPE_LABELS.get(rev.source_type, rev.source_type)
            reasons.append(f"Type: {doc_label} v{rev.revision}")

            retrieved = RetrievedPassage(
                evidence_id=f"doc:{rev.revision_id}:{passage.passage_id}",
                passage=passage,
                document_title=rev.title,
                document_revision=rev.revision,
                source_type=rev.source_type,
                score=round(score, 4),
                matched_terms=tuple(matched),
                retrieval_reason="; ".join(reasons),
            )
            scored_passages.append((-score, rev.document_id, passage.passage_id, retrieved))

        scored_passages.sort(key=lambda item: (item[0], item[1], item[2]))

        # Deduplicate to avoid one document filling the entire passage budget
        selected_passages: List[RetrievedPassage] = []
        counts_per_doc: Dict[str, int] = {}
        max_per_doc = max(1, query.max_passages_per_document)
        for _, doc_id, _, item in scored_passages:
            if len(selected_passages) >= query.max_passages:
                break
            if counts_per_doc.get(doc_id, 0) >= max_per_doc:
                continue
            counts_per_doc[doc_id] = counts_per_doc.get(doc_id, 0) + 1
            selected_passages.append(item)

        # 2. Rank & revalidate tenant validated local cases
        excluded_incidents = set(query.excluded_incident_ids)
        if query.target_incident_id:
            excluded_incidents.add(query.target_incident_id)
        excluded_families = set(query.excluded_replay_families)

        local_cases = self._repo.list_local_cases(tenant_id=query.tenant_id)
        scored_cases: List[Tuple[float, str, str, RetrievedLocalCase]] = []

        for case in local_cases:
            if case.tenant_id != query.tenant_id:
                continue
            if not case.is_eligible:
                excluded_ineligible += 1
                continue
            if case.source_incident_id in excluded_incidents:
                excluded_ineligible += 1
                continue
            if case.replay_family_id and case.replay_family_id in excluded_families:
                excluded_ineligible += 1
                continue

            case_text = " ".join(
                [
                    case.machine_category,
                    case.operating_regime,
                    case.fault_signature,
                    case.confirmed_cause or "",
                    case.intervention,
                    *case.component_inventory,
                    *case.observed_features,
                    *case.sensor_capabilities,
                ]
            )
            case_tokens = _tokenize(case_text)
            matched = sorted(query_tokens & case_tokens)
            if not matched and query_tokens:
                continue

            score = float(len(matched))
            case_reasons: List[str] = []
            if matched:
                case_reasons.append(f"Matched case terms: {', '.join(matched[:6])}")
            if case.operating_regime.lower() == query.operating_regime.lower():
                score += 1.0
                case_reasons.append(f"Same operating regime ({case.operating_regime})")
            if case.machine_category.lower() == query.machine_category.lower():
                score += 0.5
            if case.machine_id == query.machine_id:
                score += 0.5
                case_reasons.append(f"Same machine ({case.machine_id})")

            retrieved_case = RetrievedLocalCase(
                evidence_id=f"lcase:{case.case_id}:{case.version}",
                case=case,
                score=round(score, 4),
                matched_terms=tuple(matched),
                retrieval_reason="; ".join(case_reasons),
            )
            scored_cases.append((-score, case.case_id, case.version, retrieved_case))

        scored_cases.sort(key=lambda item: (item[0], item[1], item[2]))
        selected_cases = [item[3] for item in scored_cases[: query.max_local_cases]]

        return LocalRetrievalResult(
            query=query,
            passages=tuple(selected_passages),
            local_cases=tuple(selected_cases),
            index_revision_id=active_idx.index_revision_id if active_idx else None,
            excluded_ineligible_count=excluded_ineligible,
        )

    def resolve_citation(
        self,
        tenant_id: str,
        evidence_id: str,
        *,
        machine_id: Optional[str] = None,
        factory_ids: Tuple[str, ...] = (),
    ) -> ResolvedCitation:
        """Resolve a local document or local case citation under current tenant, machine, and lifecycle rules."""
        parts = (evidence_id or "").split(":")
        if len(parts) == 3 and parts[0] == "doc":
            _, rev_id, pas_id = parts
            rev = self._repo.get_revision(rev_id)
            pas = self._repo.get_passage(pas_id)
            if rev is None or pas is None or pas.revision_id != rev.revision_id:
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="not_found",
                    source_type="document_passage",
                )
            if rev.tenant_id != tenant_id:
                # Reveal zero protected metadata or title on cross-tenant denial
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="document_passage",
                    limitation="Access denied",
                )
            if machine_id and not _revision_applies_to_ids(rev, machine_id, factory_ids):
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="document_passage",
                    limitation=f"Document applicability scope excludes machine '{machine_id}'",
                )
            if rev.status == "draft":
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="document_passage",
                    limitation="Draft revision is not approved for citation",
                )
            if rev.status == "retired":
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="retired",
                    source_type="document_passage",
                    title=rev.title,
                    version=rev.revision,
                    locator=pas.section_locator,
                    content=None,
                    limitation="Document revision has been retired from active use",
                )
            return ResolvedCitation(
                evidence_id=evidence_id,
                status="accessible",
                source_type="document_passage",
                title=rev.title,
                version=rev.revision,
                locator=f"{pas.heading} ({pas.section_locator})",
                content=pas.text,
            )

        if len(parts) == 3 and parts[0] == "lcase":
            _, case_id, version = parts
            case = self._repo.get_local_case(case_id, version)
            if case is None:
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="not_found",
                    source_type="local_case",
                )
            if case.tenant_id != tenant_id:
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="local_case",
                    limitation="Access denied",
                )
            if case.status == "draft":
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="denied",
                    source_type="local_case",
                    limitation="Unvalidated local case cannot be cited",
                )
            if case.status == "retired":
                return ResolvedCitation(
                    evidence_id=evidence_id,
                    status="retired",
                    source_type="local_case",
                    version=case.version,
                    content=None,
                    limitation="Local case version has been retired",
                )
            return ResolvedCitation(
                evidence_id=evidence_id,
                status="accessible",
                source_type="local_case",
                title=f"Local Case {case.case_id}",
                version=case.version,
                locator=case.machine_id,
                content=(
                    f"Confirmed cause: {case.confirmed_cause}; "
                    f"Signature: {case.fault_signature}; "
                    f"Intervention: {case.intervention}; Outcome: {case.observed_outcome}"
                ),
            )

        return ResolvedCitation(
            evidence_id=evidence_id,
            status="not_found",
            source_type="unknown",
        )
