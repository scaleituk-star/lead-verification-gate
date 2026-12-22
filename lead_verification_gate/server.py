"""Webhook server example: POST a lead, get the verdict JSON.

Stdlib only. Operator-only fields are stripped from every submission, so a
form can never bind its own sender identity or reach genuine alone.
Set LEAD_GATE_WEBHOOK_TOKEN to require an X-Lead-Gate-Token header.
Put authentication, TLS and rate limiting in front before exposing it.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .lead_check import VERSION, check_lead, load_history

OPERATOR_ONLY_FIELDS = ("callback_verified", "verification_code_returned",
                        "_headers", "agreement_signed",
                        "operator_verified_contact", "contact_verified",
                        "verified_contact", "trusted_authserv_ids",
                        "trusted_authserv_id")
MAX_BODY = 256 * 1024


def sanitise_untrusted_lead(lead):
    if not isinstance(lead, dict):
        return {}
    return {k: v for k, v in lead.items() if k not in OPERATOR_ONLY_FIELDS}


def make_handler(history=None, offline=False, token=None):
    history = history or []

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/health", "/"):
                self._send(200, {"status": "ok", "service": "lead-verification-gate",
                                 "version": VERSION, "offline": offline})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path not in ("/lead", "/check"):
                return self._send(404, {"error": "POST /lead"})
            if token and self.headers.get("X-Lead-Gate-Token") != token:
                return self._send(401, {"error": "missing or wrong X-Lead-Gate-Token"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY:
                return self._send(413, {"error": f"body must be 1..{MAX_BODY} bytes"})
            try:
                lead = json.loads(self.rfile.read(length))
                if not isinstance(lead, dict) or not (lead.get("message") or lead.get("email")):
                    return self._send(400, {"error": "lead needs at least a message or an email"})
                result = check_lead(sanitise_untrusted_lead(lead), history,
                                    offline=offline)
                self._send(200, result)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                self._send(400, {"error": f"invalid JSON: {exc}"})
            except Exception as exc:  # verdict service must answer, not hang
                self._send(500, {"error": str(exc)})

        def log_message(self, *args):
            pass

    return Handler


def serve(host="127.0.0.1", port=8790, history_path=None, offline=False):
    token = os.environ.get("LEAD_GATE_WEBHOOK_TOKEN") or None
    handler = make_handler(load_history(history_path), offline=offline, token=token)
    server = ThreadingHTTPServer((host, port), handler)
    print(f"lead-verification-gate {VERSION} listening on http://{host}:{port}/lead"
          f"{' (offline ceiling)' if offline else ''}"
          f"{' (token required)' if token else ''}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
