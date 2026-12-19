import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lead_check import (  # noqa: E402
    _parse_mx_response, business_domain_match, check_lead, domain_of,
    load_history, message_hash, normalise_message, parse_money,
    phone_plausible, similarity,
)
import secret_scan  # noqa: E402
import validate_skill  # noqa: E402

GENUINE = {
    "name": "Amelia Hart", "role": "Owner", "business": "Hart Homeware Ltd",
    "email": "amelia@harthomeware.example.co.uk", "phone": "07123456789",
    "website": "https://harthomeware.example.co.uk",
    "message": "We run a homeware shop in Stafford and our checkout loses "
               "mobile customers. Based in the town centre, happy to talk "
               "this week. Budget around £1,500 to start.",
    "budget": "£1,500",
}
TEMPLATE = ("Dear Sir/Madam, I came across your website. We have a budget "
            "of $3,000 per month for your services. Kindly send your "
            "proposal and agreement. Upfront payment, prompt payment.")


class TestHelpers(unittest.TestCase):
    def test_domain_of_email_and_url(self):
        self.assertEqual(domain_of("a@Example.CO.uk"), "example.co.uk")
        self.assertEqual(domain_of("https://www.example.co.uk/path"), "example.co.uk")

    def test_phone_formats(self):
        self.assertTrue(phone_plausible("07123456789")[0])
        self.assertTrue(phone_plausible("+44 1782 555010")[0])
        self.assertFalse(phone_plausible("0712345")[0])
        self.assertFalse(phone_plausible("12345")[0])
        self.assertIsNone(phone_plausible("")[0])

    def test_parse_money(self):
        self.assertEqual(parse_money("£1,500"), 1500)
        self.assertEqual(parse_money("$3k per month"), 3000)
        self.assertEqual(parse_money(2500), 2500)
        self.assertIsNone(parse_money("to be confirmed"))

    def test_normalise_strips_volatile_tokens(self):
        a = normalise_message("Budget $3,000, see https://x.example or a@b.example")
        b = normalise_message("Budget $9,999, see https://y.example or c@d.example")
        self.assertEqual(a, b)

    def test_hash_and_similarity(self):
        self.assertEqual(message_hash(TEMPLATE), message_hash(TEMPLATE.replace("$3,000", "$7,000")))
        self.assertGreater(similarity(TEMPLATE, TEMPLATE), 0.99)
        self.assertLess(similarity(TEMPLATE, GENUINE["message"]), 0.3)

    def test_mx_response_parser_synthetic_packet(self):
        import struct
        def name(domain):
            return b"".join(struct.pack("B", len(p)) + p.encode()
                            for p in domain.split(".")) + b"\x00"
        question = name("example.co.uk") + struct.pack(">HH", 15, 1)
        rdata = struct.pack(">H", 10) + name("mail.example.co.uk")
        answer = b"\xc0\x0c" + struct.pack(">HHIH", 15, 1, 3600, len(rdata)) + rdata
        packet = struct.pack(">HHHHHH", 0x4C43, 0x8180, 1, 1, 0, 0) + question + answer
        self.assertEqual(_parse_mx_response(packet), ["mail.example.co.uk"])
        self.assertIsNone(_parse_mx_response(b"short"))
        empty = struct.pack(">HHHHHH", 0x4C43, 0x8180, 1, 0, 0, 0) + question
        self.assertEqual(_parse_mx_response(empty), [])

    def test_business_domain_match(self):
        self.assertTrue(business_domain_match("Hart Homeware Ltd", "harthomeware.example.co.uk"))
        self.assertFalse(business_domain_match("Hart Homeware Ltd", "unrelated.example.com"))
        self.assertIsNone(business_domain_match("", "example.com"))


class TestVerdicts(unittest.TestCase):
    def test_genuine_lead(self):
        result = check_lead(GENUINE, offline=True)
        self.assertEqual(result["verdict"], "genuine")
        self.assertTrue(result["evidence"])

    def test_template_duplicate_is_fraud_risk(self):
        lead = {"name": "Helen Carter", "role": "Director of Marketing",
                "business": "Carter Studio", "email": "helen@outlook.com",
                "message": TEMPLATE, "budget": "$3,000 per month"}
        result = check_lead(lead, [{"label": "earlier", "message": TEMPLATE}], offline=True)
        self.assertEqual(result["verdict"], "fraud-risk")
        self.assertEqual(result["template_similarity"], 1.0)

    def test_weak_signals_alone_never_fraud(self):
        lead = {"name": "Marcus Webb", "role": "CEO", "business": "Webb Ventures",
                "email": "marcus@outlook.com", "budget": "£25,000",
                "message": "Urgent, we need a rebrand immediately, budget "
                           "£25,000. Send your proposal today itself."}
        self.assertEqual(check_lead(lead, offline=True)["verdict"], "unverified")

    def test_domain_mismatch_floor(self):
        lead = dict(GENUINE, email="amelia@different.example.com")
        self.assertEqual(check_lead(lead, offline=True)["verdict"], "unverified")

    def test_disposable_and_bank_ask(self):
        lead = {"email": "x@mailinator.com",
                "message": "Send bank details and sort code, pay in advance, urgent."}
        self.assertEqual(check_lead(lead, offline=True)["verdict"], "fraud-risk")

    def test_offline_mode_never_touches_network(self):
        result = check_lead(GENUINE, offline=True)
        self.assertEqual(result["mode"], "offline")
        self.assertFalse(any("MX" in e["evidence"] for e in result["evidence"]))


class TestHistoryAndCli(unittest.TestCase):
    def test_load_history_jsonl_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            jsonl = Path(tmp) / "h.jsonl"
            jsonl.write_text(json.dumps({"message": "one"}) + "\n" +
                             json.dumps({"message": "two"}) + "\n")
            self.assertEqual(len(load_history(str(jsonl))), 2)
            arr = Path(tmp) / "h.json"
            arr.write_text(json.dumps([{"message": "one"}]))
            self.assertEqual(len(load_history(str(arr))), 1)
            self.assertEqual(load_history(str(Path(tmp) / "missing.jsonl")), [])

    def test_cli_json_out_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            lead_file = Path(tmp) / "lead.json"
            lead_file.write_text(json.dumps(GENUINE))
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "lead_check.py"),
                 "--input", str(lead_file), "--offline"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["verdict"], "genuine")

    def test_cli_rejects_empty_lead(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "lead_check.py"), "--offline"],
            input="{}", capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)


class TestPackage(unittest.TestCase):
    def test_secret_scan_clean(self):
        self.assertEqual(secret_scan.scan(), [])

    def test_package_validates(self):
        self.assertEqual(validate_skill.validate(), [])


if __name__ == "__main__":
    unittest.main()
