"""Loopback server bridging /classroom/analysis directly to the authorized main backend (:8000)."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
}


def _backend_base_url() -> str:
    return os.environ.get("DIGITAL_TWIN_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(code)
        for key, value in CORS.items():
            self.send_header(key, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, None)

    def do_POST(self):
        if self.path.split("?")[0] != "/classroom/analysis":
            return self._send(404, {"error": "Not found"})
        length = int(self.headers.get("Content-Length", "0"))
        try:
            raw = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._send(400, {"error": "Invalid JSON body"})
        if not isinstance(payload, dict):
            return self._send(400, {"error": "JSON object required"})

        scenario = str(payload.get("scenario", "")).strip()
        machine_id = str(payload.get("machine_id", "")).strip()
        if not machine_id:
            return self._send(400, {"error": "machine_id is required"})

        auth = self.headers.get("Authorization", "")
        if not auth:
            return self._send(401, {"error": "Authorization header required"})

        target_url = f"{_backend_base_url()}/v1/machines/{quote(machine_id, safe='')}/simulations"
        fwd_payload = {
            "scenario": scenario,
            "run_id": payload.get("run_id"),
            "idempotency_key": payload.get("idempotency_key"),
            "retry_failed": bool(payload.get("retry_failed", False)),
        }
        for optional_key in ("seed", "duration_seconds", "reporting_interval_seconds"):
            if optional_key in payload:
                fwd_payload[optional_key] = payload[optional_key]
        fwd_body = json.dumps(fwd_payload).encode("utf-8")
        req = Request(
            target_url,
            data=fwd_body,
            method="POST",
            headers={"Content-Type": "application/json", "Authorization": auth},
        )
        try:
            with urlopen(req, timeout=180) as resp:
                body_bytes = resp.read()
                data = json.loads(body_bytes.decode("utf-8"))
                return self._send(resp.status, data)
        except HTTPError as err:
            try:
                err_payload = json.loads(err.read().decode("utf-8"))
            except Exception:
                err_payload = {"error": str(err)}
            return self._send(err.code, err_payload)
        except URLError as err:
            return self._send(502, {"error": f"Main backend unreachable: {err.reason}"})

    def log_message(self, format, *args):
        return


def main():
    print("Authorized simulation compatibility bridge running on http://127.0.0.1:18442")
    HTTPServer(("127.0.0.1", 18442), Handler).serve_forever()


if __name__ == "__main__":
    main()
