"""HTTP transport adapter for tenant-scoped Manuals & SOPs management."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote

from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.identity.service import AuthenticationError
from digital_twin.features.knowledge.domain import DOCUMENT_TYPE_LABELS
from digital_twin.features.knowledge.extraction import UnreadableDocumentError
from digital_twin.features.twins.api import DEFAULT_CORS_HEADERS, HttpResponse


def _extract_bearer_token(headers: Dict[str, str]) -> Optional[str]:
    auth_header = headers.get("authorization", "").strip()
    if not auth_header:
        return None
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return auth_header


def _json_response(
    status_code: int,
    payload: Dict[str, Any],
    extra_headers: Optional[Dict[str, str]] = None,
) -> HttpResponse:
    headers = {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
        **DEFAULT_CORS_HEADERS,
    }
    if extra_headers:
        headers.update(extra_headers)
    return HttpResponse(
        status_code=status_code,
        headers=headers,
        body=json.dumps(payload, indent=2).encode("utf-8"),
    )


class KnowledgeHttpAdapter:
    """HTTP endpoints for scoped Manuals & SOPs extraction, drafting, approval, and search."""

    MANUALS_LIST_RE = re.compile(r"^/v1/manuals/?$")
    MANUALS_PREVIEW_RE = re.compile(r"^/v1/manuals/extract-preview/?$")
    MANUALS_SEARCH_RE = re.compile(r"^/v1/manuals/search/?$")
    MANUAL_REV_RE = re.compile(r"^/v1/manuals/revisions/([^/]+)/?$")
    MANUAL_REV_ACTION_RE = re.compile(
        r"^/v1/manuals/revisions/([^/]+)/(approve|retire|new-revision)/?$"
    )

    def __init__(self, app: DigitalTwinApp) -> None:
        self.app = app

    def handle(
        self,
        method: str,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        """Dispatch and authorize Manuals & SOPs HTTP endpoints."""
        clean_method = (method or "GET").upper()
        req_headers = {k.lower(): v for k, v in (headers or {}).items()}
        if clean_method == "OPTIONS":
            return HttpResponse(
                status_code=204,
                headers={"Cache-Control": "no-store", **DEFAULT_CORS_HEADERS},
                body=b"",
            )

        token = _extract_bearer_token(req_headers)
        if not token:
            return _json_response(401, {"error": "Access denied"})
        try:
            session = self.app.identity.resolve_session(token)
        except AuthenticationError:
            return _json_response(401, {"error": "Access denied"})

        raw_path = path or ""
        clean_path, _, query_str = raw_path.partition("?")
        qs = parse_qs(query_str)

        # 1. GET /v1/manuals or POST /v1/manuals
        if self.MANUALS_LIST_RE.match(clean_path):
            if clean_method == "GET":
                machine_id = qs.get("machine_id", [None])[0]
                tenant_id = qs.get("organization_id", [None])[0]
                source_type_filter = qs.get("source_type", [None])[0]
                res = self.app.list_manuals(
                    tenant_id=tenant_id,
                    machine_id=machine_id,
                    session_token=token,
                )
                if res is None:
                    return _json_response(404, {"error": "No accessible manual library found"})
                if source_type_filter:
                    clean_st = source_type_filter.strip().lower()
                    res = {
                        **res,
                        "manuals": [
                            m
                            for m in res.get("manuals", [])
                            if m.get("source_type", "").lower() == clean_st
                            or (clean_st == "sop" and m.get("source_type") == "procedure")
                        ],
                    }
                return _json_response(200, res)

            if clean_method == "POST":
                return self._handle_create_draft(token, session.user_id, body)

            return _json_response(405, {"error": "Method not allowed"}, {"Allow": "GET, POST"})

        # 2. POST /v1/manuals/extract-preview
        if self.MANUALS_PREVIEW_RE.match(clean_path):
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})
            try:
                preview = self.app.extract_manual_preview(
                    filename=str(payload.get("filename", "") or ""),
                    pdf_base64=payload.get("pdf_base64"),
                    raw_text=payload.get("text") if payload.get("text") is not None else payload.get("raw_text"),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Manual authoring permission denied"})
            except UnreadableDocumentError as exc:
                return _json_response(422, {"error": str(exc)})
            except ValueError as exc:
                return _json_response(400, {"error": str(exc)})
            if preview is None:
                return _json_response(401, {"error": "Access denied"})
            return _json_response(200, preview)

        # 3. POST /v1/manuals/search
        if self.MANUALS_SEARCH_RE.match(clean_path):
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})
            machine_id = str(payload.get("machine_id", "")).strip()
            if not machine_id:
                return _json_response(400, {"error": "machine_id is required"})
            res = self.app.search_local_knowledge(
                machine_id=machine_id,
                symptoms=tuple(str(s) for s in payload.get("symptoms", ())),
                operating_regime=str(payload.get("operating_regime", "nominal")),
                observed_channels=tuple(str(c) for c in payload.get("observed_channels", ("temperature",))),
                unavailable_channels=tuple(str(c) for c in payload.get("unavailable_channels", ())),
                session_token=token,
            )
            if res is None:
                return _json_response(404, {"error": "Machine not found or access denied"})
            return _json_response(
                200,
                {
                    "passages": [
                        {
                            "evidence_id": p.evidence_id,
                            "document_title": p.document_title,
                            "document_revision": p.document_revision,
                            "revision_id": p.passage.revision_id,
                            "passage_id": p.passage.passage_id,
                            "heading": p.passage.heading,
                            "section_locator": p.passage.section_locator,
                            "text": p.passage.text,
                            "score": p.score,
                            "source_type": p.source_type,
                            "source_type_label": DOCUMENT_TYPE_LABELS.get(p.source_type, p.source_type),
                            "matched_terms": list(p.matched_terms),
                            "retrieval_reason": p.retrieval_reason,
                        }
                        for p in res.passages
                    ],
                    "excluded_ineligible_count": res.excluded_ineligible_count,
                },
            )

        # 4. PUT /v1/manuals/revisions/{revision_id}
        m_rev = self.MANUAL_REV_RE.match(clean_path)
        if m_rev:
            rev_id = unquote(m_rev.group(1))
            if clean_method != "PUT":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "PUT"})
            try:
                payload = json.loads((body or b"{}").decode("utf-8"))
            except Exception:
                return _json_response(400, {"error": "Invalid JSON payload"})
            if not isinstance(payload, dict):
                return _json_response(400, {"error": "JSON object required"})
            try:
                updated = self.app.update_draft_manual_revision(
                    revision_id=rev_id,
                    title=payload.get("title"),
                    source_type=payload.get("source_type"),
                    equipment_tags=payload.get("equipment_tags"),
                    applicable_factory_ids=payload.get("applicable_factory_ids"),
                    applicable_machine_ids=payload.get("applicable_machine_ids"),
                    source_filename=payload.get("filename"),
                    passages=payload.get("sections") if payload.get("sections") is not None else payload.get("passages"),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Manual authoring permission denied"})
            except ValueError as exc:
                msg = str(exc)
                status = 409 if "create a new revision" in msg.lower() or "locked" in msg.lower() else 400
                return _json_response(status, {"error": msg})
            if updated is None:
                return _json_response(404, {"error": "Manual revision not found or access denied"})
            return _json_response(200, {"manual": self._serialize_revision(updated)})

        # 5. POST /v1/manuals/revisions/{revision_id}/{approve|retire|new-revision}
        m_act = self.MANUAL_REV_ACTION_RE.match(clean_path)
        if m_act:
            if clean_method != "POST":
                return _json_response(405, {"error": "Method not allowed"}, {"Allow": "POST"})
            rev_id = unquote(m_act.group(1))
            action = m_act.group(2)

            if action == "approve":
                existing_revs = self.app.list_manuals(session_token=token)
                # Ensure non-empty passages before approving
                found_item = (
                    next((m for m in existing_revs["manuals"] if m["revision_id"] == rev_id), None)
                    if existing_revs
                    else None
                )
                if found_item is not None and not found_item.get("passages"):
                    return _json_response(
                        400, {"error": "Cannot approve a manual with zero extracted sections"}
                    )
                try:
                    rev = self.app.approve_document_revision(rev_id, session_token=token)
                except PermissionError:
                    return _json_response(403, {"error": "Manual approval permission denied"})
                except ValueError as exc:
                    return _json_response(400, {"error": str(exc)})
                if rev is None:
                    return _json_response(404, {"error": "Manual revision not found or access denied"})
                return _json_response(200, {"manual": self._serialize_revision(rev)})

            if action == "retire":
                try:
                    rev = self.app.retire_document_revision(rev_id, session_token=token)
                except PermissionError:
                    return _json_response(403, {"error": "Manual approval permission denied"})
                except ValueError as exc:
                    return _json_response(400, {"error": str(exc)})
                if rev is None:
                    return _json_response(404, {"error": "Manual revision not found or access denied"})
                return _json_response(200, {"manual": self._serialize_revision(rev)})

            if action == "new-revision":
                try:
                    payload = json.loads((body or b"{}").decode("utf-8"))
                except Exception:
                    return _json_response(400, {"error": "Invalid JSON payload"})
                if not isinstance(payload, dict):
                    return _json_response(400, {"error": "JSON object required"})
                try:
                    rev = self.app.create_manual_revision(
                        source_revision_id=rev_id,
                        new_revision=payload.get("revision"),
                        title=payload.get("title"),
                        source_type=payload.get("source_type"),
                        equipment_tags=payload.get("equipment_tags"),
                        applicable_factory_ids=payload.get("applicable_factory_ids"),
                        applicable_machine_ids=payload.get("applicable_machine_ids"),
                        source_filename=payload.get("filename"),
                        passages=payload.get("sections") if payload.get("sections") is not None else payload.get("passages"),
                        session_token=token,
                    )
                except PermissionError:
                    return _json_response(403, {"error": "Manual authoring permission denied"})
                except ValueError as exc:
                    return _json_response(400, {"error": str(exc)})
                if rev is None:
                    return _json_response(404, {"error": "Manual revision not found or access denied"})
                return _json_response(201, {"manual": self._serialize_revision(rev)})

        return _json_response(404, {"error": "Not found"})

    def _handle_create_draft(
        self, token: str, user_id: str, body: Optional[bytes]
    ) -> HttpResponse:
        try:
            payload = json.loads((body or b"{}").decode("utf-8"))
        except Exception:
            return _json_response(400, {"error": "Invalid JSON payload"})
        if not isinstance(payload, dict):
            return _json_response(400, {"error": "JSON object required"})

        orgs = self.app.identity.list_accessible_organizations(user_id)
        requested_org = str(payload.get("organization_id") or payload.get("tenant_id") or "").strip()
        tenant_id = requested_org or (orgs[0] if orgs else "")
        if not tenant_id or not self.app.identity.has_active_membership(user_id, tenant_id):
            return _json_response(404, {"error": "Organization not found or access denied"})

        title = str(payload.get("title", "")).strip()
        if not title:
            return _json_response(400, {"error": "Manual title is required"})

        raw_sections = payload.get("sections")
        if raw_sections is None and (payload.get("pdf_base64") or payload.get("text")):
            try:
                preview = self.app.extract_manual_preview(
                    filename=str(payload.get("filename", "") or ""),
                    pdf_base64=payload.get("pdf_base64"),
                    raw_text=payload.get("text"),
                    session_token=token,
                )
            except PermissionError:
                return _json_response(403, {"error": "Manual authoring permission denied"})
            except UnreadableDocumentError as exc:
                return _json_response(422, {"error": str(exc)})
            raw_sections = preview["sections"] if preview else []

        if not isinstance(raw_sections, list) or not raw_sections:
            return _json_response(
                400, {"error": "At least one extracted or authored section is required"}
            )

        document_id = str(payload.get("document_id") or "").strip() or f"doc-{uuid.uuid4().hex[:8]}"
        revision = str(payload.get("revision") or "1.0").strip()
        factory_ids = tuple(str(x) for x in payload.get("applicable_factory_ids", ()))
        machine_ids = tuple(str(x) for x in payload.get("applicable_machine_ids", ()))

        # Always register new uploads as unapproved drafts; approval requires explicit action.
        try:
            rev = self.app.register_document_revision(
                document_id=document_id,
                tenant_id=tenant_id,
                title=title,
                source_type=str(payload.get("source_type") or "manual"),
                revision=revision,
                equipment_tags=tuple(str(x) for x in payload.get("equipment_tags", ())),
                approve=False,
                session_token=token,
                applicable_factory_ids=factory_ids,
                applicable_machine_ids=machine_ids,
                source_filename=str(payload.get("filename") or ""),
            )
        except PermissionError:
            return _json_response(403, {"error": "Manual authoring permission denied"})
        except ValueError as exc:
            return _json_response(400, {"error": str(exc)})

        if rev is None:
            return _json_response(404, {"error": "Organization not found or access denied"})

        try:
            for idx, item in enumerate(raw_sections, 1):
                if not isinstance(item, dict):
                    raise ValueError(f"Section {idx} must be an object")
                sec_text = str(item.get("text", "")).strip()
                if not sec_text:
                    raise ValueError(f"Section {idx} text cannot be empty")
                self.app.add_document_passage(
                    revision_id=rev.revision_id,
                    heading=str(item.get("heading") or f"Section {idx}").strip(),
                    section_locator=str(item.get("section_locator") or f"Section {idx}").strip(),
                    text=sec_text,
                    component_tags=tuple(str(x) for x in item.get("component_tags", ())),
                    channel_tags=tuple(str(x) for x in item.get("channel_tags", ())),
                    session_token=token,
                )
        except ValueError as exc:
            self.app.knowledge._repo.delete_passages_for_revision(rev.revision_id)
            return _json_response(400, {"error": str(exc)})

        return _json_response(201, {"manual": self._serialize_revision(rev)})

    def _serialize_revision(self, rev: Any) -> Dict[str, Any]:
        passages: List[Dict[str, Any]] = [
            {
                "passage_id": p.passage_id,
                "heading": p.heading,
                "section_locator": p.section_locator,
                "text": p.text,
                "channel_tags": list(p.channel_tags),
                "component_tags": list(p.component_tags),
            }
            for p in self.app.knowledge._repo.list_passages(
                tenant_id=rev.tenant_id, revision_id=rev.revision_id
            )
        ]
        return {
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
            "passages": passages,
        }
