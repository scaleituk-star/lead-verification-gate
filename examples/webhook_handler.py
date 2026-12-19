#!/usr/bin/env python3
"""Webhook example: score form submissions as they arrive.

Stdlib only. Run it, then POST a lead as JSON:

  python3 examples/webhook_handler.py --port 8790
  curl -X POST localhost:8790/lead -H 'Content-Type: application/json' \
    -d '{"business":"Hart Homeware Ltd","email":"amelia@harthomeware.example.co.uk",
         "website":"https://harthomeware.example.co.uk",
         "message":"Our checkout loses mobile customers. Happy to talk."}'

Returns the verdict JSON. Wire the verdict into your form handler:
genuine goes to the owner, plausible-unverified-live and unverified go
to a verify queue, fraud-risk is logged and closed. A form submission
alone can never reach genuine: a copied public phone number is
consistency only, and operator-only fields such as callback_verified,
verification_code_returned, agreement_signed and header data are
stripped from submissions. Genuine needs a later operator step:
callback to a number taken from the business's own listing (not
the lead-supplied number), verification code, or a trusted-header
email. Put this behind
your own authentication and rate limiting before exposing it; it is an
example, not a hardened service. Lead data goes to the public live
check sources named in the README (domain and website only, never the
message).
"""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from lead_check import check_lead, load_history  # noqa: E402

HISTORY = load_history(str(Path(__file__).resolve().parent / "history.jsonl"))

# Fields a form submitter must never be able to set about themselves.
# callback_verified and verification_code_returned are operator
# assertions after a human check (callback to a number from the
# business's own listing, never the lead-supplied number),
# agreement_signed is operator evidence, _headers is parsed from a
# real .eml by the
# operator, and trusted authserv configuration is operator config.
# Accepting any of them from the submission would let an
# impersonator bind their own sender identity and reach genuine.
OPERATOR_ONLY_FIELDS = ("callback_verified", "verification_code_returned",
                        "_headers", "agreement_signed",
                        "operator_verified_contact", "contact_verified",
                        "verified_contact",
                        "trusted_authserv_ids", "trusted_authserv_id")


def sanitise_untrusted_lead(lead):
    if not isinstance(lead, dict):
        return {}
    return {k: v for k, v in lead.items() if k not in OPERATOR_ONLY_FIELDS}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/lead":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            lead = json.loads(self.rfile.read(length) or b"{}")
            result = check_lead(sanitise_untrusted_lead(lead), HISTORY)
            status = 200
        except Exception as exc:
            result, status = {"error": str(exc)}, 400
        body = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args()
    print(f"listening on http://127.0.0.1:{args.port}/lead")
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
