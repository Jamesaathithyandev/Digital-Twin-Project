"""Unit and integration tests for GET /v1/machines read-only endpoint.

CDT Stage 03 · Checkpoint 03K (Document 006 FR-01, Document 007 §5 & Document 032 Stage 03):
- Read-only endpoint GET /v1/machines.
- Resolves caller from existing session token.
- Returns only machines the caller is allowed to inspect.
- Returns machine IDs and display names in a stable order.
- Uses generic denial with Cache-Control: no-store for invalid sessions.
- Tests with two organizations: each administrator sees only their own machines.
- Verifies authorized administrator with no machines gets an empty list.
- Verifies missing, unknown, or expired sessions receive no machine data.
- Loopback socket test over local WSGI server with sanitized logs.
"""

from __future__ import annotations

import io
import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional
from wsgiref.simple_server import make_server

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.twins.api import HttpResponse, SanitizedWSGIRequestHandler


class HttpTestClient:
    """In-memory HTTP test client for local adapter verification."""

    def __init__(self, app: DigitalTwinHttpApp) -> None:
        self.app = app

    def get(
        self,
        path: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> HttpResponse:
        return self.app.handle("GET", path, headers=headers)

    def post(
        self,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        return self.app.handle("POST", path, headers=headers, body=body)

    def put(
        self,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
    ) -> HttpResponse:
        return self.app.handle("PUT", path, headers=headers, body=body)

    def delete(
        self,
        path: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> HttpResponse:
        return self.app.handle("DELETE", path, headers=headers)


class TestMachinesHttpAdapter(unittest.TestCase):
    """Test suite for GET /v1/machines endpoint."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 18, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.clock = lambda: self.current_time

        self.app = DigitalTwinApp(clock=self.clock)
        self.http_app = DigitalTwinHttpApp(self.app)
        self.client = HttpTestClient(self.http_app)

        # 1. Organization 1 setup (Motor Corp) with 2 machines
        self.org1_id = "org_motor_corp"
        self.app.register_organization(self.org1_id, "Motor Corp")

        self.admin1 = self.app.register_user("admin-01", "admin1@motorcorp.com", "Admin One")
        self.app.set_user_credentials("admin-01", "admin-pass-01")
        self.app.add_user_to_organization("admin-01", self.org1_id, role="organization_admin")
        self.admin1_session = self.app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        self.machine1_a = "machine-lathe-01"
        self.app.register_machine(
            self.machine1_a,
            self.org1_id,
            "Lathe Motor #1",
            session_token=self.admin1_session.session_token,
        )

        self.machine1_b = "machine-grinder-02"
        self.app.register_machine(
            self.machine1_b,
            self.org1_id,
            "Grinder Motor #2",
            session_token=self.admin1_session.session_token,
        )

        # 2. Organization 2 setup (Foreign Corp) with 2 machines
        self.org2_id = "org_foreign_corp"
        self.app.register_organization(self.org2_id, "Foreign Corp")

        self.admin2 = self.app.register_user("admin-02", "admin2@foreigncorp.com", "Admin Two")
        self.app.set_user_credentials("admin-02", "admin-pass-02")
        self.app.add_user_to_organization("admin-02", self.org2_id, role="organization_admin")
        self.admin2_session = self.app.sign_in("admin-02", "admin-pass-02", ttl_seconds=3600)

        self.machine2_a = "machine-press-03"
        self.app.register_machine(
            self.machine2_a,
            self.org2_id,
            "Press Motor #3",
            session_token=self.admin2_session.session_token,
        )

        self.machine2_b = "machine-assembly-04"
        self.app.register_machine(
            self.machine2_b,
            self.org2_id,
            "Assembly Motor #4",
            session_token=self.admin2_session.session_token,
        )

        # 3. Organization 3 setup (Empty Corp) with 0 machines
        self.org3_id = "org_empty_corp"
        self.app.register_organization(self.org3_id, "Empty Corp")

        self.admin3 = self.app.register_user("admin-03", "admin3@emptycorp.com", "Admin Three")
        self.app.set_user_credentials("admin-03", "admin-pass-03")
        self.app.add_user_to_organization("admin-03", self.org3_id, role="organization_admin")
        self.admin3_session = self.app.sign_in("admin-03", "admin-pass-03", ttl_seconds=3600)

    def test_admin_sees_only_own_machines_in_stable_order(self) -> None:
        """Each administrator sees only their own machines in a stable sorted order."""
        # Admin 1 query
        resp1 = self.client.get(
            "/v1/machines",
            headers={"Authorization": f"Bearer {self.admin1_session.session_token}"},
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1.headers.get("Content-Type"), "application/json")
        self.assertEqual(resp1.headers.get("Cache-Control"), "no-store")

        data1 = resp1.json()
        self.assertIn("machines", data1)
        machines1 = data1["machines"]
        self.assertEqual(len(machines1), 2)

        # Verify stable alphabetical sort order by machine_id
        self.assertEqual(machines1[0]["machine_id"], "machine-grinder-02")
        self.assertEqual(machines1[0]["display_name"], "Grinder Motor #2")
        self.assertEqual(machines1[1]["machine_id"], "machine-lathe-01")
        self.assertEqual(machines1[1]["display_name"], "Lathe Motor #1")

        # Confirm Org 2 machines are completely absent from Org 1 view
        self.assertNotIn("machine-press-03", resp1.text)
        self.assertNotIn("machine-assembly-04", resp1.text)

        # Admin 2 query
        resp2 = self.client.get(
            "/v1/machines",
            headers={"Authorization": f"Bearer {self.admin2_session.session_token}"},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.headers.get("Cache-Control"), "no-store")

        data2 = resp2.json()
        self.assertIn("machines", data2)
        machines2 = data2["machines"]
        self.assertEqual(len(machines2), 2)

        # Verify stable alphabetical sort order by machine_id
        self.assertEqual(machines2[0]["machine_id"], "machine-assembly-04")
        self.assertEqual(machines2[0]["display_name"], "Assembly Motor #4")
        self.assertEqual(machines2[1]["machine_id"], "machine-press-03")
        self.assertEqual(machines2[1]["display_name"], "Press Motor #3")

        # Confirm Org 1 machines are completely absent from Org 2 view
        self.assertNotIn("machine-grinder-02", resp2.text)
        self.assertNotIn("machine-lathe-01", resp2.text)

    def test_authorized_administrator_with_no_machines_gets_empty_list(self) -> None:
        """An authorized administrator for an organization with no machines receives an empty list."""
        resp = self.client.get(
            "/v1/machines",
            headers={"Authorization": f"Bearer {self.admin3_session.session_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")

        data = resp.json()
        self.assertIn("machines", data)
        self.assertEqual(data["machines"], [])

        # In-process application method also returns empty list
        in_process_result = self.app.list_machines(self.admin3_session.session_token)
        self.assertEqual(in_process_result, [])

    def test_missing_token_receives_generic_denial_and_no_machine_data(self) -> None:
        """Request with omitted Authorization header receives a generic denial and zero machine data."""
        resp = self.client.get("/v1/machines", headers={})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp.json(), {"error": "Access denied"})

        # Zero machine details leaked in response text
        for mid in ("machine-lathe-01", "machine-grinder-02", "machine-press-03", "machine-assembly-04"):
            self.assertNotIn(mid, resp.text)

    def test_unknown_token_receives_generic_denial_and_no_machine_data(self) -> None:
        """Request with unrecognized session token receives generic denial and zero machine data."""
        resp = self.client.get(
            "/v1/machines",
            headers={"Authorization": "Bearer unrecognized-token-xyz"},
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp.json(), {"error": "Access denied"})

        for mid in ("machine-lathe-01", "machine-grinder-02", "machine-press-03", "machine-assembly-04"):
            self.assertNotIn(mid, resp.text)

    def test_expired_token_receives_generic_denial_and_no_machine_data(self) -> None:
        """Request with expired session token receives generic denial and zero machine data."""
        # Advance controllable clock past session TTL (3600 seconds)
        self.current_time = self.t0 + timedelta(seconds=7200)

        resp = self.client.get(
            "/v1/machines",
            headers={"Authorization": f"Bearer {self.admin1_session.session_token}"},
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp.json(), {"error": "Access denied"})

        for mid in ("machine-lathe-01", "machine-grinder-02", "machine-press-03", "machine-assembly-04"):
            self.assertNotIn(mid, resp.text)

    def test_query_parameter_grants_no_access(self) -> None:
        """Session token sent in query parameter grants zero access and returns 401 denial."""
        token = self.admin1_session.session_token
        query_paths = (
            f"/v1/machines?token={token}",
            f"/v1/machines?session_token={token}",
            f"/v1/machines?authorization={token}",
            f"/v1/machines?access_token={token}",
        )
        for p in query_paths:
            with self.subTest(path=p):
                resp = self.client.get(p, headers={})
                self.assertEqual(resp.status_code, 401)
                self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
                self.assertEqual(resp.json(), {"error": "Access denied"})
                self.assertNotIn(token, resp.text)
                self.assertNotIn("machine-lathe-01", resp.text)

    def test_non_get_methods_return_405_method_not_allowed(self) -> None:
        """Non-GET methods (POST, PUT, DELETE) on /v1/machines return 405 Method Not Allowed."""
        headers = {"Authorization": f"Bearer {self.admin1_session.session_token}"}
        for method_fn in (self.client.post, self.client.put, self.client.delete):
            with self.subTest(fn=method_fn.__name__):
                resp = method_fn("/v1/machines", headers=headers)
                self.assertEqual(resp.status_code, 405)
                self.assertEqual(resp.headers.get("Allow"), "GET")
                self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
                self.assertEqual(resp.json(), {"error": "Method not allowed"})

    def test_options_preflight_returns_cors_headers(self) -> None:
        """OPTIONS preflight request returns 204 No Content with CORS allow headers."""
        resp = self.client.app.handle("OPTIONS", "/v1/machines")
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("GET", resp.headers.get("Access-Control-Allow-Methods", ""))
        self.assertIn("Authorization", resp.headers.get("Access-Control-Allow-Headers", ""))

    def test_loopback_http_server_machines_endpoint(self) -> None:
        """Verify GET /v1/machines over actual local loopback HTTP socket via urllib."""
        log_stream = io.StringIO()

        class TestLoggingHandler(SanitizedWSGIRequestHandler):
            pass

        TestLoggingHandler.log_stream = log_stream

        server = make_server("127.0.0.1", 0, self.http_app, handler_class=TestLoggingHandler)
        host, port = server.server_address
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        token = self.admin1_session.session_token

        try:
            # 1. Authorized GET request via Authorization header
            url_auth = f"http://127.0.0.1:{port}/v1/machines"
            req_auth = urllib.request.Request(
                url_auth,
                headers={"Authorization": f"Bearer {token}"},
                method="GET",
            )
            with urllib.request.urlopen(req_auth, timeout=5.0) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get("Content-Type"), "application/json")
                self.assertEqual(response.headers.get("Cache-Control"), "no-store")
                body = response.read().decode("utf-8")
                data = json.loads(body)
                self.assertIn("machines", data)
                self.assertEqual(len(data["machines"]), 2)
                self.assertEqual(data["machines"][0]["machine_id"], "machine-grinder-02")
                self.assertEqual(data["machines"][1]["machine_id"], "machine-lathe-01")

                # Token must not leak into response body or response headers
                self.assertNotIn(token, body)
                for header_val in response.headers.values():
                    self.assertNotIn(token, header_val)

            # 2. Denied request with missing token returns 401
            req_denied = urllib.request.Request(url_auth, method="GET")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_denied, timeout=5.0)

            err = ctx.exception
            self.assertEqual(err.code, 401)
            self.assertEqual(err.headers.get("Cache-Control"), "no-store")
            err_body = err.read().decode("utf-8")
            self.assertIn("Access denied", err_body)
            self.assertNotIn("machine-lathe-01", err_body)

            # 3. Verify server request logs omit credentials
            import time
            time.sleep(0.05)
            captured = log_stream.getvalue()
            self.assertNotIn(token, captured)
            self.assertIn('"GET /v1/machines HTTP/1.1" 200', captured)
            self.assertIn('"GET /v1/machines HTTP/1.1" 401', captured)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
