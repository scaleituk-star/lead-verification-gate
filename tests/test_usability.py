"""Usability layer: package CLI, demo, webhook server, HTML batch report."""
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lead_verification_gate import __version__, check_lead  # noqa: E402
from lead_verification_gate.cli import main as cli_main  # noqa: E402
from lead_verification_gate.demo import DEMO_LEADS, run_demo  # noqa: E402
from lead_verification_gate.report import render_html_report  # noqa: E402
from lead_verification_gate.server import make_handler, sanitise_untrusted_lead  # noqa: E402


class PackageTest(unittest.TestCase):
    def test_version_and_disposable_dataset_packaged(self):
        self.assertEqual(__version__, "2.3.0")
        result = check_lead({"email": "x@mailinator.com",
                             "message": "Send bank details, pay in advance urgent"},
                            [], offline=True)
        self.assertEqual(result["verdict"], "fraud-risk")
        self.assertTrue(any("111,622" in e["evidence"] for e in result["evidence"]))

    def test_demo_verdicts_offline_ceiling(self):
        verdicts = [check_lead(lead, hist, offline=True)["verdict"]
                    for _, lead, hist in DEMO_LEADS]
        self.assertEqual(verdicts, ["plausible-unverified-live", "unverified",
                                    "fraud-risk"])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(run_demo(), 0)
        self.assertIn("Offline ceiling", out.getvalue())

    def test_cli_demo_json(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli_main(["demo", "--json"]), 0)
        self.assertEqual(len(json.loads(out.getvalue())), 3)


class BatchReportTest(unittest.TestCase):
    def test_csv_batch_writes_html_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.html"
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli_main(["--batch-csv", str(ROOT / "examples" / "leads.csv"),
                                 "--offline", "--html-report", str(report)])
            self.assertEqual(code, 0)
            lines = [json.loads(l) for l in out.getvalue().splitlines()]
            self.assertEqual(len(lines), 3)
            self.assertNotIn("genuine", [l["verdict"] for l in lines])
            page = report.read_text()
            self.assertIn("batch report", page)
            self.assertIn("Hart Homeware Ltd", page)
            self.assertIn("offline can never verify a buyer", page)

    def test_html_report_escapes_lead_data(self):
        page = render_html_report([{
            "verdict": "unverified", "risk_score": 10, "confidence": "low",
            "lead": {"business": "<script>alert(1)</script>", "email": "a@b.example"},
            "evidence": [{"evidence": "<b>bold claim</b>"}],
            "next_cheapest_step": "Ask one question"}])
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)


class WebhookServerTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler([], offline=True, token="test-token"))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def _post(self, payload, token="test-token"):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/lead",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "X-Lead-Gate-Token": token}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())

    def test_health_and_lead_round_trip(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health",
                                    timeout=5) as resp:
            self.assertEqual(json.loads(resp.read())["status"], "ok")
        status, result = self._post({
            "business": "Hart Homeware Ltd",
            "email": "amelia@harthomeware.example.co.uk",
            "website": "https://harthomeware.example.co.uk",
            "message": "Our checkout loses mobile customers. Happy to talk.",
            "callback_verified": True, "agreement_signed": True})
        self.assertEqual(status, 200)
        self.assertNotEqual(result["verdict"], "genuine")
        self.assertFalse(result["sender_binding"])

    def test_token_required_and_sanitiser(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"email": "a@b.example", "message": "hi"}, token="wrong")
        self.assertEqual(ctx.exception.code, 401)
        cleaned = sanitise_untrusted_lead(
            {"email": "a@b.example", "callback_verified": True, "_headers": {}})
        self.assertEqual(cleaned, {"email": "a@b.example"})


class RecipeFilesTest(unittest.TestCase):
    def test_recipes_are_valid_json_and_route_by_verdict(self):
        for name in ("n8n-workflow.json", "make-scenario.json"):
            data = json.loads((ROOT / "examples" / name).read_text())
            self.assertIn("verdict", json.dumps(data))
        doc = (ROOT / "docs" / "INTEGRATIONS.md").read_text()
        for word in ("n8n", "Make", "Zapier", "fraud-risk"):
            self.assertIn(word, doc)


if __name__ == "__main__":
    unittest.main()
