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


if __name__ == "__main__":
    unittest.main()
