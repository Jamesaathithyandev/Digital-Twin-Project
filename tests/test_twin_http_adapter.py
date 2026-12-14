"""Unit tests for minimal HTTP read adapter for GET /v1/machines/{id}/twin.

CDT Stage 03 · Checkpoint 03I (Document 007 §5 & Document 032 Stage 03):
- Minimal HTTP read adapter for GET /v1/machines/{id}/twin.
- Delegates to the existing session-protected application method.
- Uses Authorization header for the test session token and keeps it out of URLs, logs, and response bodies.
- Uses synthetic in-memory fixtures and keeps the test local.
- Verifies that an authorized request returns the four channels with their values, units, timestamps, freshness, and source provenance.
- Verifies that a foreign machine and an unknown machine produce the same outward response.
- Verifies awaiting_data channels, 405 Method Not Allowed, and standard library loopback server.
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

from digital_twin.app.api import DigitalTwinHttpApp, SanitizedWSGIRequestHandler
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.twins.api import HttpResponse, TwinHttpAdapter


class HttpTestClient:
    """In-memory HTTP test client for local adapter verification."""

    def __init__(self, app: DigitalTwinHttpApp | TwinHttpAdapter) -> None:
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


class TestTwinHttpAdapter(unittest.TestCase):
    """Test suite for HTTP twin read adapter."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.clock = lambda: self.current_time

        self.app = DigitalTwinApp(clock=self.clock)
        self.http_app = DigitalTwinHttpApp(self.app)
        self.client = HttpTestClient(self.http_app)

        # 1. Organization 1 setup
        self.org1_id = "org_motor_corp"
        self.app.register_organization(self.org1_id, "Motor Corp")

        self.admin1 = self.app.register_user("admin-01", "admin1@motorcorp.com", "Admin One")
        self.app.set_user_credentials("admin-01", "admin-pass-01")
        self.app.add_user_to_organization("admin-01", self.org1_id, role="organization_admin")
        self.admin1_session = self.app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)

        self.member1 = self.app.register_user("member-01", "member1@motorcorp.com", "Member One")
        self.app.set_user_credentials("member-01", "member-pass-01")
        self.app.add_user_to_organization("member-01", self.org1_id, role="member")
        self.member1_session = self.app.sign_in("member-01", "member-pass-01", ttl_seconds=3600)

        # 2. Organization 2 setup (foreign organization)
        self.org2_id = "org_foreign_corp"
        self.app.register_organization(self.org2_id, "Foreign Corp")

        self.admin2 = self.app.register_user("admin-02", "admin2@foreigncorp.com", "Admin Two")
        self.app.set_user_credentials("admin-02", "admin-pass-02")
        self.app.add_user_to_organization("admin-02", self.org2_id, role="organization_admin")
        self.admin2_session = self.app.sign_in("admin-02", "admin-pass-02", ttl_seconds=3600)

        # 3. Machines registration
        self.machine1_id = "machine-lathe-01"
        self.app.register_machine(
            self.machine1_id,
            self.org1_id,
            "Lathe Motor #1",
            session_token=self.admin1_session.session_token,
        )

        self.machine2_id = "machine-press-02"
        self.app.register_machine(
            self.machine2_id,
            self.org2_id,
            "Press Motor #2",
            session_token=self.admin2_session.session_token,
        )

        # 4. Source binding for Machine 1 with all 4 permitted channels
        self.source1_id = "sensor-sim-01"
        self.cred1 = "cred-secret-01"
        self.app.bind_source(
            source_id=self.source1_id,
            machine_id=self.machine1_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.admin1_session.session_token,
            credential=self.cred1,
        )

        # 5. Ingest valid readings for all four channels on Machine 1
        # RPM
        self.app.ingest_reading(
            event_id="evt-rpm-01",
            source_id=self.source1_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.cred1,
        )

        # Temperature
        self.current_time = self.t0 + timedelta(seconds=1)
        self.app.ingest_reading(
            event_id="evt-temp-01",
            source_id=self.source1_id,
            channel="temperature",
            value=65.0,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred1,
        )

        # Vibration
        self.current_time = self.t0 + timedelta(seconds=2)
        self.app.ingest_reading(
            event_id="evt-vib-01",
            source_id=self.source1_id,
            channel="vibration",
            value=2.8,
            unit="m/s²",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred1,
        )

        # Current
        self.current_time = self.t0 + timedelta(seconds=3)
        self.app.ingest_reading(
            event_id="evt-curr-01",
            source_id=self.source1_id,
            channel="current",
            value=9.4,
            unit="A",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred1,
        )

    def test_authorized_request_returns_all_four_channels_with_metadata(self) -> None:
        """An authorized request returns the four channels with their values, units, timestamps, freshness, and provenance."""
        resp = self.client.get(
            f"/v1/machines/{self.machine1_id}/twin",
            headers={"Authorization": f"Bearer {self.admin1_session.session_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Content-Type"), "application/json")
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")

        data = resp.json()
        self.assertEqual(data["machine_id"], self.machine1_id)
        self.assertIn("channels", data)
        channels = data["channels"]

        # 1. RPM channel
        self.assertIn("rpm", channels)
        rpm = channels["rpm"]
        self.assertEqual(rpm["channel"], "rpm")
        self.assertEqual(rpm["value"], 1750.0)
        self.assertEqual(rpm["unit"], "RPM")
        self.assertEqual(rpm["observed_at"], "2026-11-24T16:00:00Z")
        self.assertEqual(rpm["freshness"], "fresh")
        self.assertEqual(rpm["source_provenance"], "simulated")
        self.assertEqual(rpm["provenance"], "simulated")
        self.assertEqual(rpm["source_id"], self.source1_id)

        # 2. Temperature channel
        self.assertIn("temperature", channels)
        temp = channels["temperature"]
        self.assertEqual(temp["channel"], "temperature")
        self.assertEqual(temp["value"], 65.0)
        self.assertEqual(temp["unit"], "°C")
        self.assertEqual(temp["observed_at"], "2026-11-24T16:00:01Z")
        self.assertEqual(temp["freshness"], "fresh")
        self.assertEqual(temp["source_provenance"], "simulated")
        self.assertEqual(temp["provenance"], "simulated")
        self.assertEqual(temp["source_id"], self.source1_id)

        # 3. Vibration channel
        self.assertIn("vibration", channels)
        vib = channels["vibration"]
        self.assertEqual(vib["channel"], "vibration")
        self.assertEqual(vib["value"], 2.8)
        self.assertEqual(vib["unit"], "m/s²")
        self.assertEqual(vib["observed_at"], "2026-11-24T16:00:02Z")
        self.assertEqual(vib["freshness"], "fresh")
        self.assertEqual(vib["source_provenance"], "simulated")
        self.assertEqual(vib["provenance"], "simulated")
        self.assertEqual(vib["source_id"], self.source1_id)

        # 4. Current channel
        self.assertIn("current", channels)
        curr = channels["current"]
        self.assertEqual(curr["channel"], "current")
        self.assertEqual(curr["value"], 9.4)
        self.assertEqual(curr["unit"], "A")
        self.assertEqual(curr["observed_at"], "2026-11-24T16:00:03Z")
        self.assertEqual(curr["freshness"], "fresh")
        self.assertEqual(curr["source_provenance"], "simulated")
        self.assertEqual(curr["provenance"], "simulated")
        self.assertEqual(curr["source_id"], self.source1_id)

    def test_bearer_prefix_optional_in_authorization_header(self) -> None:
        """Authorization header accepts both 'Bearer <token>' and raw '<token>' format."""
        resp = self.client.get(
            f"/v1/machines/{self.machine1_id}/twin",
            headers={"Authorization": self.admin1_session.session_token},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["machine_id"], self.machine1_id)

    def test_token_kept_out_of_urls_logs_and_response_bodies(self) -> None:
        """Session token is never included in the HTTP response body, headers, or URL paths."""
        resp = self.client.get(
            f"/v1/machines/{self.machine1_id}/twin",
            headers={"Authorization": f"Bearer {self.admin1_session.session_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        # Token must not appear anywhere in response text or response headers
        self.assertNotIn(self.admin1_session.session_token, resp.text)
        for val in resp.headers.values():
            self.assertNotIn(self.admin1_session.session_token, val)

    def test_foreign_machine_and_unknown_machine_produce_same_outward_response(self) -> None:
        """A foreign machine and an unknown machine produce the exact same outward response."""
        token_hdr = {"Authorization": f"Bearer {self.admin1_session.session_token}"}

        # 1. Foreign machine belonging to Organization 2
        resp_foreign = self.client.get(
            f"/v1/machines/{self.machine2_id}/twin",
            headers=token_hdr,
        )

        # 2. Unknown machine that does not exist anywhere
        resp_unknown = self.client.get(
            "/v1/machines/machine-nonexistent-999/twin",
            headers=token_hdr,
        )

        self.assertEqual(resp_foreign.status_code, 404)
        self.assertEqual(resp_unknown.status_code, 404)
        self.assertEqual(resp_foreign.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp_unknown.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp_foreign.headers.get("Content-Type"), "application/json")
        self.assertEqual(resp_foreign.body, resp_unknown.body)
        self.assertEqual(resp_foreign.text, resp_unknown.text)
        self.assertEqual(resp_foreign.headers, resp_unknown.headers)
        self.assertEqual(resp_foreign.json(), {"error": "Machine not found or access denied"})

    def test_missing_unknown_and_expired_tokens_produce_same_outward_response(self) -> None:
        """Missing tokens, unknown tokens, and expired tokens produce the same outward 404 response."""
        path = f"/v1/machines/{self.machine1_id}/twin"

        # 1. Missing Authorization header
        resp_missing = self.client.get(path, headers={})

        # 2. Unknown token
        resp_unknown_token = self.client.get(
            path, headers={"Authorization": "Bearer unrecognized-token-xyz"}
        )

        # 3. Expired token (advance controllable clock past TTL)
        self.current_time = self.t0 + timedelta(seconds=7200)
        resp_expired = self.client.get(
            path, headers={"Authorization": f"Bearer {self.admin1_session.session_token}"}
        )

        # 4. Ordinary member token (unauthorized for admin machine read)
        resp_member = self.client.get(
            path, headers={"Authorization": f"Bearer {self.member1_session.session_token}"}
        )

        for resp in (resp_missing, resp_unknown_token, resp_expired, resp_member):
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
            self.assertEqual(resp.json(), {"error": "Machine not found or access denied"})

    def test_query_parameter_grants_no_access(self) -> None:
        """A session token or credential sent in query parameters grants zero access."""
        token = self.admin1_session.session_token
        query_cases = (
            f"/v1/machines/{self.machine1_id}/twin?token={token}",
            f"/v1/machines/{self.machine1_id}/twin?session_token={token}",
            f"/v1/machines/{self.machine1_id}/twin?authorization={token}",
            f"/v1/machines/{self.machine1_id}/twin?access_token={token}",
        )
        for path in query_cases:
            with self.subTest(path=path):
                # Request with NO Authorization header
                resp = self.client.get(path, headers={})
                self.assertEqual(resp.status_code, 404)
                self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
                self.assertEqual(resp.json(), {"error": "Machine not found or access denied"})
                self.assertNotIn(token, resp.text)

    def test_registered_channel_shows_awaiting_data_before_first_valid_reading(self) -> None:
        """Registered channel shows awaiting_data with value=None and canonical unit before first reading."""
        machine_new = "machine-lathe-02"
        self.app.register_machine(
            machine_new,
            self.org1_id,
            "Lathe Motor #2",
            session_token=self.admin1_session.session_token,
        )
        self.app.bind_source(
            source_id="sensor-sim-new",
            machine_id=machine_new,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.admin1_session.session_token,
            credential="cred-new-02",
        )

        resp = self.client.get(
            f"/v1/machines/{machine_new}/twin",
            headers={"Authorization": f"Bearer {self.admin1_session.session_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        channels = resp.json()["channels"]

        expected_units = {
            "rpm": "RPM",
            "temperature": "°C",
            "vibration": "m/s²",
            "current": "A",
        }

        for chan_name, expected_unit in expected_units.items():
            self.assertIn(chan_name, channels)
            chan = channels[chan_name]
            self.assertEqual(chan["channel"], chan_name)
            self.assertIsNone(chan["value"])
            self.assertEqual(chan["unit"], expected_unit)
            self.assertEqual(chan["freshness"], "awaiting_data")
            self.assertEqual(chan["observed_at"], "")
            self.assertEqual(chan["source_provenance"], "simulated")

    def test_non_get_methods_return_405_method_not_allowed(self) -> None:
        """Non-GET methods (POST, PUT, DELETE) return 405 Method Not Allowed with Allow: GET."""
        path = f"/v1/machines/{self.machine1_id}/twin"
        headers = {"Authorization": f"Bearer {self.admin1_session.session_token}"}

        for method_fn in (self.client.post, self.client.put, self.client.delete):
            with self.subTest(fn=method_fn.__name__):
                resp = method_fn(path, headers=headers)
                self.assertEqual(resp.status_code, 405)
                self.assertEqual(resp.headers.get("Allow"), "GET")
                self.assertEqual(resp.json(), {"error": "Method not allowed"})

    def test_options_preflight_returns_cors_headers(self) -> None:
        """OPTIONS preflight request returns 204 No Content with CORS allow headers."""
        path = f"/v1/machines/{self.machine1_id}/twin"
        resp = self.http_app.handle("OPTIONS", path)
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("GET", resp.headers.get("Access-Control-Allow-Methods", ""))
        self.assertIn("Authorization", resp.headers.get("Access-Control-Allow-Headers", ""))

    def test_unmatched_route_returns_404_not_found(self) -> None:
        """Routes that do not match the twin read endpoint return 404 Not Found."""
        headers = {"Authorization": f"Bearer {self.admin1_session.session_token}"}
        unmatched_paths = (
            "/v1/other",
            f"/v1/machines/{self.machine1_id}",
            f"/v1/machines/{self.machine1_id}/observations",
            "/v1/unknown",
        )
        for p in unmatched_paths:
            with self.subTest(path=p):
                resp = self.client.get(p, headers=headers)
                self.assertEqual(resp.status_code, 404)
                self.assertEqual(resp.json(), {"error": "Not found"})

    def test_loopback_http_server_authorized_request(self) -> None:
        """Verify the WSGI adapter over an actual local loopback HTTP socket via urllib.

        CDT Stage 03 · Checkpoint 03I:
        - Uses synthetic values in a loopback test.
        - Confirms Cache-Control: no-store on successful responses and denials.
        - Confirms token sent in Authorization header is absent from response and captured server logs.
        - Confirms query parameter grants no access.
        - Configures local test server to omit query strings from request logs.
        """
        # Set up an in-memory stream to capture server request logs
        log_stream = io.StringIO()

        class TestLoggingHandler(SanitizedWSGIRequestHandler):
            pass

        TestLoggingHandler.log_stream = log_stream

        # Spin up standard library WSGI server on ephemeral port 0 (localhost)
        server = make_server("127.0.0.1", 0, self.http_app, handler_class=TestLoggingHandler)
        host, port = server.server_address
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        token = self.admin1_session.session_token

        try:
            # 1. Authorized GET request via Authorization header
            url_authorized = f"http://127.0.0.1:{port}/v1/machines/{self.machine1_id}/twin"
            req_auth = urllib.request.Request(
                url_authorized,
                headers={"Authorization": f"Bearer {token}"},
                method="GET",
            )
            with urllib.request.urlopen(req_auth, timeout=5.0) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get("Content-Type"), "application/json")
                self.assertEqual(response.headers.get("Cache-Control"), "no-store")
                body = response.read().decode("utf-8")
                data = json.loads(body)
                self.assertEqual(data["machine_id"], self.machine1_id)
                self.assertIn("rpm", data["channels"])
                self.assertIn("temperature", data["channels"])
                self.assertIn("vibration", data["channels"])
                self.assertIn("current", data["channels"])
                self.assertEqual(data["channels"]["rpm"]["value"], 1750.0)
                self.assertEqual(data["channels"]["temperature"]["value"], 65.0)
                self.assertEqual(data["channels"]["vibration"]["value"], 2.8)
                self.assertEqual(data["channels"]["current"]["value"], 9.4)

                # Confirm token is absent from response body and headers
                self.assertNotIn(token, body)
                for header_key, header_val in response.headers.items():
                    self.assertNotIn(token, header_val)

            # 2. Attempt access via query parameter with NO Authorization header
            # Query parameter must grant NO access and return 404
            leak_secret = "sensitive-leak-param-987"
            url_query = f"http://127.0.0.1:{port}/v1/machines/{self.machine1_id}/twin?token={token}&secret={leak_secret}"
            req_query = urllib.request.Request(url_query, method="GET")

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_query, timeout=5.0)

            http_err = ctx.exception
            self.assertEqual(http_err.code, 404)
            self.assertEqual(http_err.headers.get("Cache-Control"), "no-store")
            err_body = http_err.read().decode("utf-8")
            self.assertIn("Machine not found or access denied", err_body)
            self.assertNotIn(token, err_body)
            self.assertNotIn(leak_secret, err_body)

            # 3. Verify server request logs (allow brief moment for server thread handler finish)
            import time
            time.sleep(0.05)
            captured_logs = log_stream.getvalue()

            # Confirm token is absent from captured server logs
            self.assertNotIn(token, captured_logs)

            # Confirm query string is omitted from request line logs
            self.assertNotIn(leak_secret, captured_logs)
            self.assertNotIn("?token=", captured_logs)
            self.assertNotIn("&secret=", captured_logs)

            # Confirm sanitized request lines are present
            self.assertIn(f'"GET /v1/machines/{self.machine1_id}/twin HTTP/1.1" 200', captured_logs)
            self.assertIn(f'"GET /v1/machines/{self.machine1_id}/twin HTTP/1.1" 404', captured_logs)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
