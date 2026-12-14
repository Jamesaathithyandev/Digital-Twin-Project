"""Tests for tenant-scoped factory layouts, floor equipment, and telemetry history APIs."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.assets.service import FactoryZone
from digital_twin.run_local_server import create_seeded_app


class TestFactoryAndHistoryApi(unittest.TestCase):
    """Verify tenant isolation, masked denials, and data integrity for factory + history routes."""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        self.app = DigitalTwinApp(clock=lambda: self.now)
        self.http = DigitalTwinHttpApp(self.app)

        self.app.register_organization("org-a", "Tenant A")
        self.app.register_organization("org-b", "Tenant B")

        self.app.register_user("admin-a", "a@example.com", "Admin A", credentials="pw-a")
        self.app.add_user_to_organization("admin-a", "org-a", role="organization_admin")
        self.app.register_user("viewer-a", "va@example.com", "Viewer A", credentials="pw-va")
        self.app.add_user_to_organization(
            "viewer-a", "org-a", role="member", capabilities=("inspect_machine",)
        )
        self.app.register_user("admin-b", "b@example.com", "Admin B", credentials="pw-b")
        self.app.add_user_to_organization("admin-b", "org-b", role="organization_admin")

        self.tok_admin_a = self.app.sign_in("admin-a", "pw-a").session_token
        self.tok_viewer_a = self.app.sign_in("viewer-a", "pw-va").session_token
        self.tok_admin_b = self.app.sign_in("admin-b", "pw-b").session_token

        self.app.register_machine("m-a-1", "org-a", "CNC Spindle A1", session_token=self.tok_admin_a)
        self.app.bind_source(
            "src-a-1",
            "m-a-1",
            source_type="simulated",
            permitted_channels=("rpm", "temperature"),
            credential="cred-a-1",
            session_token=self.tok_admin_a,
        )
        self.app.register_machine("m-b-1", "org-b", "Press B1", session_token=self.tok_admin_b)

        self.app.register_factory(
            "fac-a-1",
            "org-a",
            "Tenant A Machining Plant",
            plant_type="machining",
            description="Precision cell layout",
            zones=(
                FactoryZone("z-spindle", "Spindle Bay", "machining", 1.0, 1.0, 4.0, 3.0),
            ),
            session_token=self.tok_admin_a,
        )
        self.app.register_floor_equipment(
            "eq-a-lathe",
            "fac-a-1",
            "CNC Lathe A1",
            "cnc_lathe",
            "z-spindle",
            pos_x=2.2,
            pos_y=2.0,
            twin_machine_id="m-a-1",
            twin_role_note="CNC enclosure wired to m-a-1 spindle motor twin.",
            is_illustrative=False,
            session_token=self.tok_admin_a,
        )
        self.app.register_floor_equipment(
            "eq-a-conveyor",
            "fac-a-1",
            "Transfer Conveyor",
            "conveyor",
            "z-spindle",
            pos_x=3.8,
            pos_y=2.0,
            twin_role_note="Illustrative conveyor without connected twin.",
            is_illustrative=True,
            session_token=self.tok_admin_a,
        )
        self.app.register_factory(
            "fac-b-1",
            "org-b",
            "Tenant B Press Plant",
            plant_type="press_shop",
            zones=(FactoryZone("z-press", "Press Bay", "machining", 1.0, 1.0, 4.0, 3.0),),
            session_token=self.tok_admin_b,
        )

    def test_factory_registration_enforces_roles_and_tenant_links(self) -> None:
        with self.assertRaises(PermissionError):
            self.app.register_factory(
                "fac-unauth", "org-a", "Denied", session_token=self.tok_viewer_a
            )
        with self.assertRaises(PermissionError):
            self.app.register_floor_equipment(
                "eq-cross-tenant",
                "fac-a-1",
                "Cross Tenant Link",
                "motor",
                "z-spindle",
                twin_machine_id="m-b-1",
                is_illustrative=False,
                session_token=self.tok_admin_a,
            )
        with self.assertRaises(ValueError):
            self.app.register_floor_equipment(
                "eq-ambiguous",
                "fac-a-1",
                "Ambiguous Equipment",
                "motor",
                "z-spindle",
                twin_machine_id="m-a-1",
                is_illustrative=True,
                session_token=self.tok_admin_a,
            )

    def test_list_and_detail_factory_routes_enforce_tenant_isolation(self) -> None:
        # Missing/invalid/query token denied with 401 + Cache-Control: no-store
        for headers, path in (
            ({}, "/v1/factories"),
            ({"Authorization": "Bearer wrong-token"}, "/v1/factories"),
            ({}, f"/v1/factories?token={self.tok_admin_a}"),
        ):
            res = self.http.handle("GET", path, headers=headers)
            self.assertEqual(res.status_code, 401)
            self.assertEqual(res.headers.get("Cache-Control"), "no-store")

        # Tenant A viewer sees Tenant A factory only
        res_list = self.http.handle(
            "GET",
            "/v1/factories",
            headers={"Authorization": f"Bearer {self.tok_viewer_a}"},
        )
        self.assertEqual(res_list.status_code, 200)
        factories = res_list.json()["factories"]
        self.assertEqual([f["factory_id"] for f in factories], ["fac-a-1"])
        self.assertNotIn("tenant_id", factories[0])
        self.assertEqual(factories[0]["equipment_count"], 2)
        self.assertEqual(factories[0]["connected_twin_count"], 1)

        # Foreign factory and nonexistent factory return identical masked 404
        res_foreign = self.http.handle(
            "GET",
            "/v1/factories/fac-b-1",
            headers={"Authorization": f"Bearer {self.tok_admin_a}"},
        )
        res_unknown = self.http.handle(
            "GET",
            "/v1/factories/fac-does-not-exist",
            headers={"Authorization": f"Bearer {self.tok_admin_a}"},
        )
        self.assertEqual(res_foreign.status_code, 404)
        self.assertEqual(res_unknown.status_code, 404)
        self.assertEqual(res_foreign.text, res_unknown.text)

        # Authorized floor read returns exact twin + illustrative layout
        res_floor = self.http.handle(
            "GET",
            "/v1/factories/fac-a-1/floor",
            headers={"Authorization": f"Bearer {self.tok_viewer_a}"},
        )
        self.assertEqual(res_floor.status_code, 200)
        payload = res_floor.json()
        self.assertEqual(payload["factory"]["display_name"], "Tenant A Machining Plant")
        by_id = {e["equipment_id"]: e for e in payload["equipment"]}
        self.assertFalse(by_id["eq-a-lathe"]["is_illustrative"])
        self.assertEqual(by_id["eq-a-lathe"]["twin_machine_id"], "m-a-1")
        self.assertEqual(by_id["eq-a-lathe"]["supported_channels"], ["rpm", "temperature"])
        self.assertTrue(by_id["eq-a-conveyor"]["is_illustrative"])
        self.assertIsNone(by_id["eq-a-conveyor"]["twin_machine_id"])
        self.assertEqual(by_id["eq-a-conveyor"]["supported_channels"], [])

    def test_telemetry_history_chronological_scope_and_masked_denial(self) -> None:
        # Ingest out-of-order timestamps + a replay point
        self.app.ingest_reading(
            event_id="evt-2",
            source_id="src-a-1",
            channel="temperature",
            value=66.5,
            unit="°C",
            observed_at="2026-12-13T11:58:00Z",
            credential="cred-a-1",
        )
        self.app.ingest_reading(
            event_id="evt-1",
            source_id="src-a-1",
            channel="temperature",
            value=64.0,
            unit="°C",
            observed_at="2026-12-13T11:55:00Z",
            credential="cred-a-1",
        )
        self.app.ingest_reading(
            event_id="evt-replay",
            source_id="src-a-1",
            channel="temperature",
            value=99.0,
            unit="°C",
            observed_at="2026-12-13T11:59:00Z",
            credential="cred-a-1",
            run_scope="replay-test",
        )

        # Foreign caller & missing token get masked 404 identical to unknown machine
        r_foreign = self.http.handle(
            "GET",
            "/v1/machines/m-a-1/telemetry/history",
            headers={"Authorization": f"Bearer {self.tok_admin_b}"},
        )
        r_unknown = self.http.handle(
            "GET",
            "/v1/machines/m-unknown/telemetry/history",
            headers={"Authorization": f"Bearer {self.tok_admin_a}"},
        )
        self.assertEqual(r_foreign.status_code, 404)
        self.assertEqual(r_unknown.status_code, 404)
        self.assertEqual(r_foreign.text, r_unknown.text)

        # Authorized caller receives chronological live readings only
        r_ok = self.http.handle(
            "GET",
            "/v1/machines/m-a-1/telemetry/history?limit=10",
            headers={"Authorization": f"Bearer {self.tok_viewer_a}"},
        )
        self.assertEqual(r_ok.status_code, 200)
        hist = r_ok.json()
        self.assertEqual(hist["supported_channels"], ["rpm", "temperature"])
        temp_pts = hist["channels"]["temperature"]
        self.assertEqual([p["value"] for p in temp_pts], [64.0, 66.5])
        self.assertEqual(hist["channels"]["rpm"], [])

        # Channel filter returns only requested supported channel
        r_chan = self.http.handle(
            "GET",
            "/v1/machines/m-a-1/telemetry/history?channel=temperature&limit=1",
            headers={"Authorization": f"Bearer {self.tok_admin_a}"},
        )
        self.assertEqual(r_chan.status_code, 200)
        self.assertEqual([p["value"] for p in r_chan.json()["channels"]["temperature"]], [66.5])

    def test_seeded_demo_app_exposes_two_factories_and_preserves_stage_03_twin(self) -> None:
        http_seeded = create_seeded_app()
        headers = {"Authorization": "Bearer token-admin-motorcorp"}
        r_list = http_seeded.handle("GET", "/v1/factories", headers=headers)
        self.assertEqual(r_list.status_code, 200)
        ids = [f["factory_id"] for f in r_list.json()["factories"]]
        self.assertEqual(ids, ["factory-machining-north", "factory-utilities-west"])

        # North Machining Plant preserves Stage 03 Lathe twin values + multi-point history
        r_twin = http_seeded.handle("GET", "/v1/machines/machine-lathe-01/twin", headers=headers)
        self.assertEqual(r_twin.status_code, 200)
        chans = r_twin.json()["channels"]
        self.assertEqual(chans["rpm"]["value"], 1750.0)
        self.assertEqual(chans["temperature"]["value"], 65.0)
        self.assertEqual(chans["vibration"]["value"], 2.8)
        self.assertEqual(chans["current"]["value"], 9.4)

        r_hist = http_seeded.handle(
            "GET", "/v1/machines/machine-lathe-01/telemetry/history", headers=headers
        )
        self.assertEqual(r_hist.status_code, 200)
        self.assertGreaterEqual(len(r_hist.json()["channels"]["temperature"]), 7)

        # Utilities Pump demonstrates unsupported current channel cleanly
        r_pump = http_seeded.handle(
            "GET", "/v1/machines/machine-pump-drive-01/twin", headers=headers
        )
        self.assertEqual(r_pump.status_code, 200)
        pump_ch = r_pump.json()["channels"]
        self.assertIn("rpm", pump_ch)
        self.assertIn("temperature", pump_ch)
        self.assertIn("vibration", pump_ch)
        self.assertNotIn("current", pump_ch)

        # Utilities Compressor demonstrates stale reading visibility
        r_comp = http_seeded.handle(
            "GET", "/v1/machines/machine-compressor-02/twin", headers=headers
        )
        self.assertEqual(r_comp.status_code, 200)
        self.assertEqual(r_comp.json()["channels"]["temperature"]["freshness"], "stale")


if __name__ == "__main__":
    unittest.main()
