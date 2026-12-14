"""Tests for Stage 1 Manuals & SOPs extraction, permissions, revisions, and machine scoping."""

from __future__ import annotations

import base64
import json
import unittest
from datetime import datetime, timezone

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.assets.service import FactoryZone


def _build_minimal_pdf(page_texts: list[str]) -> bytes:
    """Construct a valid multi-page uncompressed PDF containing exact Tj text streams (or empty image-only streams)."""
    objects: list[bytes] = []

    def add_obj(content: bytes) -> int:
        objects.append(content)
        return len(objects)

    # 1: Catalog (placeholder updated later), 2: Pages (placeholder), 3: Helvetica Font
    add_obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    add_obj(b"<< /Type /Pages /Kids [] /Count 0 >>")
    add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for raw_page in page_texts:
        lines = [ln.strip() for ln in raw_page.split("\n") if ln.strip()]
        if lines:
            stream_parts = ["BT", "/F1 11 Tf", "50 740 Td", "15 TL"]
            for i, line in enumerate(lines):
                safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                if i == 0:
                    stream_parts.append(f"({safe}) Tj")
                else:
                    stream_parts.append(f"T* ({safe}) Tj")
            stream_parts.append("ET")
            stream_bytes = "\n".join(stream_parts).encode("latin-1")
        else:
            # Simulates an image/vector-only page with zero extractable text operators
            stream_bytes = b"q 0.5 0.5 0.5 rg 50 50 200 200 re f Q"

        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode(
                "ascii"
            )
        )
        page_ids.append(page_id)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for idx, obj_body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{idx} 0 obj\n".encode("ascii"))
        pdf.extend(obj_body)
        pdf.extend(b"\nendobj\n")

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(pdf)


class TestManualsAndSops(unittest.TestCase):
    """Verify PDF/text extraction, approval workflow, immutability, RBAC, and machine isolation."""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 14, 9, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.now)
        self.http = DigitalTwinHttpApp(self.app)

        self.org_a = "org-alpha"
        self.org_b = "org-beta"
        self.app.register_organization(self.org_a, "Alpha Plant")
        self.app.register_organization(self.org_b, "Beta Plant")

        self.app.register_user("admin-a", "aa@example.com", "Admin A", credentials="pw-aa")
        self.app.add_user_to_organization(
            "admin-a", self.org_a, role="organization_admin", capabilities=("engineer", "publisher")
        )
        self.app.register_user("eng-a", "ea@example.com", "Engineer A", credentials="pw-ea")
        self.app.add_user_to_organization("eng-a", self.org_a, role="maintenance_engineer")
        self.app.register_user("view-a", "va@example.com", "Viewer A", credentials="pw-va")
        self.app.add_user_to_organization(
            "view-a", self.org_a, role="member", capabilities=("inspect_machine",)
        )
        self.app.register_user("admin-b", "ab@example.com", "Admin B", credentials="pw-ab")
        self.app.add_user_to_organization(
            "admin-b", self.org_b, role="organization_admin", capabilities=("engineer", "publisher")
        )

        self.tok_admin = self.app.sign_in("admin-a", "pw-aa").session_token
        self.tok_eng = self.app.sign_in("eng-a", "pw-ea").session_token
        self.tok_viewer = self.app.sign_in("view-a", "pw-va").session_token
        self.tok_foreign = self.app.sign_in("admin-b", "pw-ab").session_token

        self.app.register_machine("m-lathe", self.org_a, "Lathe #1", session_token=self.tok_admin)
        self.app.register_machine("m-pump", self.org_a, "Coolant Pump #1", session_token=self.tok_admin)
        self.app.register_machine("m-press-other-fac", self.org_a, "Press #3", session_token=self.tok_admin)

        self.app.register_factory(
            "fac-north",
            self.org_a,
            "North Bay",
            zones=(FactoryZone("z-1", "Zone 1", "machining", 1.0, 1.0, 4.0, 3.0),),
            session_token=self.tok_admin,
        )
        self.app.register_factory(
            "fac-south",
            self.org_a,
            "South Bay",
            zones=(FactoryZone("z-2", "Zone 2", "utilities", 1.0, 1.0, 4.0, 3.0),),
            session_token=self.tok_admin,
        )
        self.app.register_floor_equipment(
            "eq-lathe",
            "fac-north",
            "Lathe",
            "cnc_lathe",
            "z-1",
            twin_machine_id="m-lathe",
            session_token=self.tok_admin,
        )
        self.app.register_floor_equipment(
            "eq-pump",
            "fac-north",
            "Pump",
            "pump",
            "z-1",
            twin_machine_id="m-pump",
            session_token=self.tok_admin,
        )
        self.app.register_floor_equipment(
            "eq-press",
            "fac-south",
            "Press",
            "motor",
            "z-2",
            twin_machine_id="m-press-other-fac",
            session_token=self.tok_admin,
        )

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def test_pdf_extraction_and_unreadable_pdf_explanation(self) -> None:
        pdf_bytes = _build_minimal_pdf(
            [
                "§4.1 Coolant Cavitation Check\n\nCheck pump seal temperature rise and vibration when coolant supply drops.",
                "§4.2 Impeller Venting SOP\n\nBleed air from housing vent valve until steady fluid return is confirmed.",
            ]
        )
        resp = self.http.handle(
            "POST",
            "/v1/manuals/extract-preview",
            headers=self._headers(self.tok_eng),
            body=json.dumps(
                {
                    "filename": "pump_sop.pdf",
                    "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
                }
            ).encode("utf-8"),
        )
        self.assertEqual(resp.status_code, 200)
        body = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(body["page_count"], 2)
        self.assertGreaterEqual(len(body["sections"]), 2)
        locators = [s["section_locator"] for s in body["sections"]]
        self.assertTrue(any("Page 1" in loc and "§4.1" in loc for loc in locators))
        self.assertTrue(any("Page 2" in loc and "§4.2" in loc for loc in locators))

        # Image-only / zero-text PDF must explain clearly why it failed
        blank_pdf = _build_minimal_pdf([""])
        bad = self.http.handle(
            "POST",
            "/v1/manuals/extract-preview",
            headers=self._headers(self.tok_eng),
            body=json.dumps(
                {
                    "filename": "scanned_sop.pdf",
                    "pdf_base64": base64.b64encode(blank_pdf).decode("ascii"),
                }
            ).encode("utf-8"),
        )
        self.assertEqual(bad.status_code, 422)
        bad_err = json.loads(bad.body.decode("utf-8"))["error"].lower()
        self.assertIn("no extractable text", bad_err)
        self.assertIn("image-only", bad_err)

    def test_draft_approval_immutability_new_revision_and_machine_isolation(self) -> None:
        # 1. Engineer uploads a new SOP scoped exclusively to m-pump
        create_resp = self.http.handle(
            "POST",
            "/v1/manuals",
            headers=self._headers(self.tok_eng),
            body=json.dumps(
                {
                    "title": "Coolant Pump Cavitation & Thermal SOP",
                    "source_type": "procedure",
                    "revision": "1.0",
                    "filename": "pump_sop_v1.pdf",
                    "applicable_factory_ids": ["fac-north"],
                    "applicable_machine_ids": ["m-pump"],
                    "sections": [
                        {
                            "heading": "Glycol Sump Screen Clogging",
                            "section_locator": "Page 1 · §6.4",
                            "text": (
                                "Pump housing overheating with elevated vibration indicates clogged glycol suction strainer "
                                "or dry-running impeller cavitation in m-pump seal chamber."
                            ),
                            "channel_tags": ["temperature", "vibration"],
                        }
                    ],
                }
            ).encode("utf-8"),
        )
        self.assertEqual(create_resp.status_code, 201)
        rev1 = json.loads(create_resp.body.decode("utf-8"))["manual"]
        self.assertEqual(rev1["status"], "draft")

        # Draft MUST NOT be retrieved before explicit approval
        pre_ret = self.app.search_local_knowledge(
            machine_id="m-pump",
            symptoms=("overheating", "cavitation", "glycol"),
            observed_channels=("temperature", "vibration"),
            session_token=self.tok_viewer,
        )
        self.assertIsNotNone(pre_ret)
        self.assertEqual(len(pre_ret.passages), 0)

        # Engineer CANNOT approve (needs admin/publisher approval permission) -> 403
        deny_app = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev1['revision_id']}/approve",
            headers=self._headers(self.tok_eng),
        )
        self.assertEqual(deny_app.status_code, 403)

        # Viewer CANNOT author or approve -> 403
        deny_view = self.http.handle(
            "POST",
            "/v1/manuals",
            headers=self._headers(self.tok_viewer),
            body=json.dumps({"title": "X", "sections": [{"text": "Some unauthorized manual passage"}]}).encode("utf-8"),
        )
        self.assertEqual(deny_view.status_code, 403)
        deny_view_app = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev1['revision_id']}/approve",
            headers=self._headers(self.tok_viewer),
        )
        self.assertEqual(deny_view_app.status_code, 403)

        # Foreign tenant sees masked 404
        deny_foreign = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev1['revision_id']}/approve",
            headers=self._headers(self.tok_foreign),
        )
        self.assertEqual(deny_foreign.status_code, 404)

        # Authorized admin approves rev 1.0
        ok_app = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev1['revision_id']}/approve",
            headers=self._headers(self.tok_admin),
        )
        self.assertEqual(ok_app.status_code, 200)
        self.assertEqual(json.loads(ok_app.body.decode("utf-8"))["manual"]["status"], "approved")

        # Now m-pump retrieves the distinctive SOP passage
        pump_ret = self.app.search_local_knowledge(
            machine_id="m-pump",
            symptoms=("overheating", "cavitation", "glycol"),
            observed_channels=("temperature", "vibration"),
            session_token=self.tok_viewer,
        )
        self.assertEqual(len(pump_ret.passages), 1)
        self.assertIn("glycol suction strainer", pump_ret.passages[0].passage.text)
        self.assertEqual(pump_ret.passages[0].document_revision, "1.0")

        # Same-organization DIFFERENT machine (even in same factory!) CANNOT retrieve it
        lathe_ret = self.app.search_local_knowledge(
            machine_id="m-lathe",
            symptoms=("overheating", "cavitation", "glycol"),
            observed_channels=("temperature", "vibration"),
            session_token=self.tok_viewer,
        )
        self.assertEqual(len(lathe_ret.passages), 0)

        # Editing approved revision directly MUST be blocked (409 Conflict / ValueError)
        lock_resp = self.http.handle(
            "PUT",
            f"/v1/manuals/revisions/{rev1['revision_id']}",
            headers=self._headers(self.tok_admin),
            body=json.dumps({"title": "Mutated in place"}).encode("utf-8"),
        )
        self.assertEqual(lock_resp.status_code, 409)

        # Creating a new revision produces draft 2.0 while 1.0 remains active until 2.0 is approved
        rev2_resp = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev1['revision_id']}/new-revision",
            headers=self._headers(self.tok_eng),
            body=json.dumps(
                {
                    "sections": [
                        {
                            "heading": "Updated Suction Strainer & Flushing",
                            "section_locator": "Page 1 · §6.4",
                            "text": (
                                "Pump housing overheating with cavitation vibration requires ultrasonic flush of strainer "
                                "and bleed valve check (Rev 2.0 specification)."
                            ),
                            "channel_tags": ["temperature", "vibration"],
                        }
                    ]
                }
            ).encode("utf-8"),
        )
        self.assertEqual(rev2_resp.status_code, 201)
        rev2 = json.loads(rev2_resp.body.decode("utf-8"))["manual"]
        self.assertEqual(rev2["revision"], "2.0")
        self.assertEqual(rev2["status"], "draft")
        self.assertEqual(rev2["supersedes_revision_id"], rev1["revision_id"])

        # While 2.0 is draft, search still serves 1.0
        mid_ret = self.app.search_local_knowledge(
            machine_id="m-pump",
            symptoms=("overheating", "cavitation", "ultrasonic"),
            observed_channels=("temperature", "vibration"),
            session_token=self.tok_viewer,
        )
        self.assertEqual([p.document_revision for p in mid_ret.passages], ["1.0"])

        # Approve 2.0 -> 2.0 becomes active, 1.0 transitions to retired automatically
        app2 = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev2['revision_id']}/approve",
            headers=self._headers(self.tok_admin),
        )
        self.assertEqual(app2.status_code, 200)

        post_ret = self.app.search_local_knowledge(
            machine_id="m-pump",
            symptoms=("overheating", "cavitation", "ultrasonic"),
            observed_channels=("temperature", "vibration"),
            session_token=self.tok_viewer,
        )
        self.assertEqual([p.document_revision for p in post_ret.passages], ["2.0"])
        self.assertIn("ultrasonic flush", post_ret.passages[0].passage.text)

        old_cit = self.app.resolve_citation(
            f"doc:{rev1['revision_id']}:{rev1['passages'][0]['passage_id']}",
            session_token=self.tok_admin,
        )
        self.assertEqual(old_cit.status, "retired")
        self.assertEqual(old_cit.version, "1.0")
        self.assertEqual(old_cit.title, "Coolant Pump Cavitation & Thermal SOP")

    def test_factory_scoped_manual_applies_to_all_machines_in_factory_only(self) -> None:
        resp = self.http.handle(
            "POST",
            "/v1/manuals",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {
                    "title": "North Bay Shared Cooling Manifold SOP",
                    "applicable_factory_ids": ["fac-north"],
                    "applicable_machine_ids": [],
                    "sections": [
                        {
                            "heading": "North Loop Chiller",
                            "section_locator": "§2.0",
                            "text": "North bay manifold thermal overheating bypass check.",
                            "channel_tags": ["temperature"],
                        }
                    ],
                }
            ).encode("utf-8"),
        )
        self.assertEqual(resp.status_code, 201)
        rev = json.loads(resp.body.decode("utf-8"))["manual"]
        self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev['revision_id']}/approve",
            headers=self._headers(self.tok_admin),
        )

        # Both machines in fac-north match; machine in fac-south does NOT
        self.assertEqual(
            len(
                self.app.search_local_knowledge(
                    machine_id="m-lathe",
                    symptoms=("overheating", "manifold"),
                    session_token=self.tok_viewer,
                ).passages
            ),
            1,
        )
        self.assertEqual(
            len(
                self.app.search_local_knowledge(
                    machine_id="m-pump",
                    symptoms=("overheating", "manifold"),
                    session_token=self.tok_viewer,
                ).passages
            ),
            1,
        )
        self.assertEqual(
            len(
                self.app.search_local_knowledge(
                    machine_id="m-press-other-fac",
                    symptoms=("overheating", "manifold"),
                    session_token=self.tok_viewer,
                ).passages
            ),
            0,
        )

    def test_four_doc_types_retrieval_reasons_distractor_and_machine_scoped_citations(self) -> None:
        """All 4 doc types work; irrelevant distractors and wrong-machine citations are blocked; historical refs persist across revisions."""
        # 1. Create and approve all 4 document types for Pump (manual, sop, incident_report, maintenance_log)
        created_revs = []
        for idx, (stype, heading, text) in enumerate(
            [
                ("manual", "Pump Manual Ch.3", "Centrifugal coolant pump discharge pressure and temperature limits."),
                (
                    "sop",
                    "Impeller Seal Strainer SOP",
                    "When m-pump temperature spikes above 80 C, flush the impeller seal strainer and verify coolant bypass.",
                ),
                (
                    "incident_report",
                    "INC-2026-04 Pump Overheating",
                    "Overheating resolved after clearing impeller seal strainer obstruction.",
                ),
                (
                    "maintenance_log",
                    "Monthly Pump Lubrication Log",
                    "Recorded nominal bearing vibration 2.4 m/s^2 during October preventive maintenance.",
                ),
            ],
            1,
        ):
            r = self.http.handle(
                "POST",
                "/v1/manuals",
                headers=self._headers(self.tok_admin),
                body=json.dumps(
                    {
                        "title": f"Pump {stype} #{idx}",
                        "source_type": stype,
                        "applicable_machine_ids": ["m-pump"],
                        "sections": [
                            {
                                "heading": heading,
                                "section_locator": f"Sec {idx}.1",
                                "text": text,
                                "channel_tags": ["temperature"] if stype != "maintenance_log" else ["vibration"],
                            }
                        ],
                    }
                ).encode("utf-8"),
            )
            self.assertEqual(r.status_code, 201, r.text)
            rev = r.json()["manual"]
            self.assertEqual(rev["source_type"], stype)
            r_app = self.http.handle(
                "POST",
                f"/v1/manuals/revisions/{rev['revision_id']}/approve",
                headers=self._headers(self.tok_admin),
            )
            self.assertEqual(r_app.status_code, 200)
            created_revs.append(rev)

        # Filter listing by source_type=incident_report
        r_filter = self.http.handle(
            "GET",
            "/v1/manuals?machine_id=m-pump&source_type=incident_report",
            headers=self._headers(self.tok_viewer),
        )
        self.assertEqual(r_filter.status_code, 200)
        self.assertEqual(len(r_filter.json()["manuals"]), 1)
        self.assertEqual(r_filter.json()["manuals"][0]["source_type_label"], "Historical Incident Report")

        # 2. Approved irrelevant passage with similar generic wording ("pump", "motor", "housing", "flush", "log")
        r_dist = self.http.handle(
            "POST",
            "/v1/manuals",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {
                    "title": "Cafeteria & Floor Drain Ambient Check Log",
                    "source_type": "maintenance_log",
                    "applicable_machine_ids": ["m-pump"],
                    "sections": [
                        {
                            "heading": "Weekly Floor Drain Flush Note",
                            "section_locator": "Log §9",
                            "text": "Flush floor drain weekly in pump corridor housing; record ambient room status in maintenance log.",
                            "channel_tags": ["vibration"],
                        }
                    ],
                }
            ).encode("utf-8"),
        )
        self.assertEqual(r_dist.status_code, 201)
        dist_rev = r_dist.json()["manual"]
        self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{dist_rev['revision_id']}/approve",
            headers=self._headers(self.tok_admin),
        )

        # 3. Relevant-looking document assigned exclusively to ANOTHER machine (m-lathe)
        r_other = self.http.handle(
            "POST",
            "/v1/manuals",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {
                    "title": "Lathe Only Impeller Thermal SOP",
                    "source_type": "sop",
                    "applicable_machine_ids": ["m-lathe"],
                    "sections": [
                        {
                            "heading": "Lathe Strainer Flush",
                            "section_locator": "§8.4",
                            "text": "Flush impeller seal strainer immediately on overheating above 80 C.",
                            "channel_tags": ["temperature"],
                        }
                    ],
                }
            ).encode("utf-8"),
        )
        self.assertEqual(r_other.status_code, 201)
        other_rev = r_other.json()["manual"]
        self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{other_rev['revision_id']}/approve",
            headers=self._headers(self.tok_admin),
        )

        # Search for m-pump overheating -> distinctive SOP/incident retrieved with retrieval_reason; distractor & other-machine excluded!
        search_res = self.app.search_local_knowledge(
            machine_id="m-pump",
            symptoms=("overheating", "impeller", "strainer", "bypass"),
            observed_channels=("temperature",),
            session_token=self.tok_viewer,
        )
        retrieved_titles = {p.document_title for p in search_res.passages}
        self.assertIn("Pump sop #2", retrieved_titles)
        self.assertNotIn("Cafeteria & Floor Drain Ambient Check Log", retrieved_titles)
        self.assertNotIn("Lathe Only Impeller Thermal SOP", retrieved_titles)
        top_pas = next(p for p in search_res.passages if p.document_title == "Pump sop #2")
        self.assertTrue(top_pas.retrieval_reason)
        self.assertIn("Scoped to m-pump", top_pas.retrieval_reason)

        # 4. Machine-scoped citation endpoint denies Lathe SOP when inspected for m-pump, allows own SOP
        lathe_ev = f"doc:{other_rev['revision_id']}:{other_rev['passages'][0]['passage_id']}"
        pump_ev = top_pas.evidence_id
        r_cit_denied = self.http.handle(
            "GET",
            f"/v1/evidence/{lathe_ev}?machine_id=m-pump",
            headers=self._headers(self.tok_viewer),
        )
        self.assertEqual(r_cit_denied.status_code, 404)
        r_cit_ok = self.http.handle(
            "GET",
            f"/v1/evidence/{pump_ev}?machine_id=m-pump",
            headers=self._headers(self.tok_viewer),
        )
        self.assertEqual(r_cit_ok.status_code, 200)
        self.assertEqual(r_cit_ok.json()["version"], "1.0")

        # 5. Run simulation citing v1.0, revise SOP to v2.0, confirm historical investigation keeps v1.0 evidence!
        self.app.bind_source(
            "src-pump",
            "m-pump",
            source_type="simulated",
            permitted_channels=("temperature", "rpm", "vibration"),
            credential="cred-pump",
            session_token=self.tok_admin,
        )
        self.app.ingest_reading(
            event_id="evt-p-live",
            source_id="src-pump",
            channel="temperature",
            value=66.0,
            unit="°C",
            observed_at="2026-12-14T08:59:58Z",
            credential="cred-pump",
        )
        def stub_model(task, ledger, options, refs):
            manual_key = next((k for k in ledger if k.startswith("manual_")), None)
            if "possible overheating" in [o.lower() for o in options]:
                choice = next(o for o in options if "overheating" in o.lower())
            else:
                choice = options[0]
            return {
                "choice": choice,
                "evidence": manual_key or "thermal_check",
                "purpose": "Inspect cooling & impeller strainer",
            }

        sim_res = self.app.run_machine_simulation(
            machine_id="m-pump",
            scenario="heat",
            session_token=self.tok_admin,
            idempotency_key="sop-rev-preserve-1",
            model_fn=stub_model,
        )
        job_id = sim_res["job_id"]
        expl_before = self.app.get_investigation_explanation(job_id, session_token=self.tok_viewer)
        doc_entries_before = [
            e for e in expl_before["original_finding"]["evidence_ledger"] if e["source_type"] == "document_passage"
        ]
        self.assertTrue(any(e["version"] == "1.0" for e in doc_entries_before))

        # Revise Pump SOP to v2.0 and approve (retires v1.0)
        r_v2 = self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{created_revs[1]['revision_id']}/new-revision",
            headers=self._headers(self.tok_admin),
            body=json.dumps(
                {
                    "revision": "2.0",
                    "sections": [
                        {
                            "heading": "Updated v2 Impeller Strainer Check",
                            "section_locator": "Sec 2.2",
                            "text": "Revised v2 text: verify impeller differential pressure before flushing.",
                            "channel_tags": ["temperature"],
                        }
                    ],
                }
            ).encode("utf-8"),
        )
        self.assertEqual(r_v2.status_code, 201)
        rev2_id = r_v2.json()["manual"]["revision_id"]
        self.http.handle(
            "POST",
            f"/v1/manuals/revisions/{rev2_id}/approve",
            headers=self._headers(self.tok_admin),
        )
        expl_after = self.app.get_investigation_explanation(job_id, session_token=self.tok_viewer)
        doc_entries_after = [
            e for e in expl_after["original_finding"]["evidence_ledger"] if e["source_type"] == "document_passage"
        ]
        self.assertEqual(doc_entries_after, doc_entries_before)


if __name__ == "__main__":
    unittest.main()
