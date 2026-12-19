import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lead_check import (  # noqa: E402
    DISPOSABLE_DOMAINS, Evidence, _dmarc_policy, _phone_on_page,
    _spf_policy, business_domain_match, check_dns, check_lead,
    check_website, domain_of, header_evidence, load_history,
    message_hash, normalise_message, parse_eml, parse_money,
    phone_plausible, similarity, validate_public_url,
)

PUBLIC_RESOLVER = lambda host: ["93.184.216.34"]  # noqa: E731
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


    def test_business_domain_match(self):
        self.assertTrue(business_domain_match("Hart Homeware Ltd", "harthomeware.example.co.uk"))
        self.assertFalse(business_domain_match("Hart Homeware Ltd", "unrelated.example.com"))
        self.assertIsNone(business_domain_match("", "example.com"))


class TestVerdicts(unittest.TestCase):
    def test_offline_best_verdict_is_plausible_not_genuine(self):
        result = check_lead(GENUINE, offline=True)
        self.assertEqual(result["verdict"], "plausible-unverified-live")
        self.assertEqual(result["live_verified_count"], 0)
        self.assertTrue(result["missing_evidence"])
        self.assertTrue(result["next_cheapest_step"])

    def test_genuine_requires_two_families_and_binding(self):
        one = [(-15, "domain old", "RDAP rdap.org", True)]
        two_no_binding = one + [(-12, "live MX", "DNS over HTTPS", True)]
        self.assertEqual(check_lead(GENUINE, simulated_live=one)["verdict"],
                         "plausible-unverified-live")
        # Two families but nothing binds this sender to the business.
        result = check_lead(GENUINE, simulated_live=two_no_binding)
        self.assertEqual(result["verdict"], "plausible-unverified-live")
        self.assertEqual(result["live_verified_count"], 2)
        self.assertFalse(result["sender_binding"])
        bound = check_lead(dict(GENUINE, callback_verified=True),
                           simulated_live=two_no_binding)
        self.assertEqual(bound["verdict"], "genuine")
        self.assertTrue(bound["sender_binding"])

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
        self.assertGreater(len(DISPOSABLE_DOMAINS), 100000)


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
            self.assertEqual(proc.returncode, 4, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["verdict"],
                             "plausible-unverified-live")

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


class TestFalsePositives(unittest.TestCase):
    """Real buyers v1 could punish. None may reach fraud-risk."""

    def test_esl_buyer_not_penalised_for_polite_phrasing(self):
        lead = dict(GENUINE, message=GENUINE["message"] +
                    " Kindly revert back when you can. Please do the needful. "
                    "Awaiting your positive response.")
        result = check_lead(lead, offline=True)
        self.assertEqual(result["verdict"], "plausible-unverified-live")
        self.assertTrue(any(e["points"] == 0 and "ESL" in e["evidence"]
                            for e in result["evidence"]))

    def test_sole_trader_free_mailbox(self):
        lead = {"name": "Grace Nolan", "role": "Owner", "sole_trader": True,
                "business": "Grace Nolan Beauty",
                "email": "gracenolanbeauty@gmail.com", "phone": "07555111222",
                "message": "I run a beauty room from home in Stone and want a "
                           "booking page with deposits. Happy to talk evenings, "
                           "call me. Budget £400.", "budget": "£400"}
        self.assertNotEqual(check_lead(lead, offline=True)["verdict"], "fraud-risk")

    def test_deposit_and_bank_after_agreement(self):
        lead = dict(GENUINE, agreement_signed=True,
                    message=GENUINE["message"] + " Contract signed, invoice "
                    "attached. Please send bank details for the deposit, "
                    "we pay the upfront deposit this week.")
        result = check_lead(lead, offline=True)
        self.assertEqual(result["verdict"], "plausible-unverified-live")

    def test_crypto_checkout_legitimate(self):
        lead = dict(GENUINE, message="We sell walking gear online and our "
                    "checkout accepts card or crypto. Customers pay by crypto "
                    "checkout and abandoned checkout emails stopped. Based in "
                    "Buxton, happy to talk. Budget £1,200.", budget="£1,200")
        self.assertNotEqual(check_lead(lead, offline=True)["verdict"], "fraud-risk")

    def test_group_domain_mismatch_not_floored(self):
        lead = dict(GENUINE, business="Hart Homeware Group",
                    email="amelia@hartgroup.example.co.uk")
        result = check_lead(lead, offline=True)
        self.assertEqual(result["verdict"], "plausible-unverified-live")


EML = b"""From: Amelia Hart <amelia@harthomeware.example.co.uk>
Reply-To: amelia@harthomeware.example.co.uk
Return-Path: <amelia@harthomeware.example.co.uk>
Authentication-Results: mx.example; spf=pass smtp.mailfrom=harthomeware.example.co.uk; dkim=pass header.d=harthomeware.example.co.uk; dmarc=pass header.from=harthomeware.example.co.uk
Subject: Checkout help
Content-Type: text/plain; charset=utf-8

We run a homeware shop in Stafford and our checkout loses mobile
customers. Based in the town centre, happy to talk this week.
"""


class TestHeadersAndLive(unittest.TestCase):
    def test_eml_parse_and_alignment(self):
        lead = parse_eml(EML)
        self.assertEqual(lead["email"], "amelia@harthomeware.example.co.uk")
        evidence = header_evidence(lead, trusted_authserv_ids=["mx.example"])
        dmarc = [e for e in evidence if "DMARC pass" in e.line]
        self.assertTrue(dmarc)
        self.assertTrue(dmarc[0].signal)
        self.assertTrue(dmarc[0].binding)
        self.assertEqual(dmarc[0].family, "email-authentication")

    def test_eml_reply_to_diversion_and_auth_fail(self):
        raw = EML.replace(b"Reply-To: amelia@harthomeware.example.co.uk",
                          b"Reply-To: collector@other.example.com") \
                 .replace(b"dmarc=pass", b"dmarc=fail")
        evidence = header_evidence(parse_eml(raw), ["mx.example"])
        self.assertTrue(any(points >= 20 for points, *_ in evidence))

    def test_live_failure_is_unknown_zero_points(self):
        def dead_fetcher(url, timeout=6.0, headers=None):
            raise OSError("network down")
        result = check_lead(GENUINE, fetcher=dead_fetcher, timeout=0.1,
                            resolver=PUBLIC_RESOLVER)
        unknowns = [e for e in result["evidence"] if "unknown" in e["evidence"]]
        self.assertTrue(unknowns)
        self.assertTrue(all(e["points"] == 0 for e in unknowns))
        self.assertNotEqual(result["verdict"], "genuine")
        self.assertNotEqual(result["verdict"], "fraud-risk")

    def test_live_mock_reaches_genuine(self):
        def fake_fetcher(url, timeout=6.0, headers=None):
            if "rdap" in url:
                return 200, json.dumps({"events": [{"eventAction": "registration",
                        "eventDate": "2018-01-01T00:00:00Z"}]}), url
            if "dns-query" in url or "dns.google" in url:
                if "type=MX" in url:
                    return 200, json.dumps({"Status": 0, "Answer": [
                        {"type": 15, "data": "10 mail.harthomeware.example.co.uk."}]}), url
                return 200, json.dumps({"Status": 0, "Answer": []}), url
            if "crt.sh" in url:
                return 200, json.dumps([{"not_before": "2019-01-01T00:00:00"}]), url
            if "web.archive.org" in url:
                return 200, json.dumps([["timestamp"], ["20190601000000"]]), url
            return 200, ("<html><body>Hart Homeware Stafford 07123456789 "
                         "homeware shop checkout</body></html>"), url
        # Website phone match alone no longer binds: plausible.
        unbound = check_lead(GENUINE, fetcher=fake_fetcher,
                             resolver=PUBLIC_RESOLVER)
        self.assertEqual(unbound["verdict"], "plausible-unverified-live",
                         unbound["evidence"])
        self.assertFalse(unbound["sender_binding"])
        result = check_lead(dict(GENUINE, callback_verified=True),
                            fetcher=fake_fetcher, resolver=PUBLIC_RESOLVER)
        self.assertEqual(result["verdict"], "genuine", result["evidence"])
        self.assertGreaterEqual(result["live_verified_count"], 2)
        # Binding came from the operator callback, not the phone match.
        self.assertTrue(result["sender_binding"])


class TestBatchAndImport(unittest.TestCase):
    def test_batch_csv_and_importers(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_file = Path(tmp) / "leads.csv"
            csv_file.write_text(
                "name,business,email,website,phone,message,budget\n"
                "Amelia Hart,Hart Homeware Ltd,amelia@harthomeware.example.co.uk,"
                "https://harthomeware.example.co.uk,07123456789,"
                "\"We run a shop in Stafford, checkout loses customers, happy to talk\",£1500\n")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "lead_check.py"),
                 "--batch-csv", str(csv_file), "--offline"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout.splitlines()[0])["verdict"],
                             "plausible-unverified-live")
            history = Path(tmp) / "history.jsonl"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "import_history.py"),
                 "--csv", str(csv_file), "--out", str(history)],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(len(load_history(str(history))), 1)

    def test_mbox_importer(self):
        with tempfile.TemporaryDirectory() as tmp:
            mbox_file = Path(tmp) / "inbox.mbox"
            mbox_file.write_bytes(b"From amelia@harthomeware.example.co.uk Sat Dec 19 2026\n" + EML + b"\n")
            history = Path(tmp) / "history.jsonl"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "import_history.py"),
                 "--mbox", str(mbox_file), "--out", str(history)],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(len(load_history(str(history))), 1)


class TestSenderBindingFloor(unittest.TestCase):
    """Council gaps: impersonation, family counting, weak policies."""

    def test_impersonation_established_domain_form_only_not_genuine(self):
        # Anyone can type a famous broadcaster's domain into a form.
        # Old domain, strong DNS, cert and archive history, website
        # name match: every family passes, sender still unbound.
        lead = {"name": "Alex Morgan", "role": "Head of Marketing",
                "business": "British Broadcasting Corporation",
                "email": "alex.morgan@bbc.co.uk", "phone": "07700900123",
                "website": "https://www.bbc.co.uk",
                "message": "We run a broadcasting operation in London and "
                           "our checkout and booking pages need work. Based "
                           "in London, happy to talk this week. Budget "
                           "around £5,000 to start.", "budget": "£5,000"}
        simulated = [
            Evidence(-15, "domain bbc.co.uk registered since 1994-01-01 (32.0 years)",
                     "RDAP Nominet", True, "domain-registration"),
            Evidence(-12, "domain bbc.co.uk has live MX records (mail.bbc.co.uk)",
                     "DNS over HTTPS (cloudflare-dns.com)", True, "dns-mail"),
            Evidence(-5, "SPF policy published with hard -all",
                     "DNS over HTTPS (cloudflare-dns.com)", True, "dns-mail"),
            Evidence(-8, "DMARC enforcement policy published (p=reject)",
                     "DNS over HTTPS (cloudflare-dns.com)", True, "dns-mail"),
            Evidence(-10, "first TLS certificate since 2010-01-01",
                     "crt.sh", True, "certificate-history"),
            Evidence(-10, "first archived capture since 1998-01-01",
                     "Wayback CDX", True, "archive-history"),
            Evidence(-18, "website content matches the lead (business name on page)",
                     "website fetch", True, "website-content"),
        ]
        result = check_lead(lead, simulated_live=simulated)
        self.assertEqual(result["verdict"], "plausible-unverified-live")
        self.assertFalse(result["sender_binding"])
        # DNS triple-counted would be 7 signals; families are 5.
        self.assertEqual(result["live_verified_count"], 5)
        self.assertTrue(any("sender-binding" in m
                            for m in result["missing_evidence"]))

    def test_dns_records_are_one_family(self):
        def fake_fetcher(url, timeout=6.0, headers=None):
            if "type=MX" in url:
                return 200, json.dumps({"Status": 0, "Answer": [
                    {"type": 15, "data": "10 mail.example.co.uk."}]}), url
            if "_dmarc" in url:
                return 200, json.dumps({"Status": 0, "Answer": [
                    {"type": 16, "data": '"v=DMARC1; p=reject; pct=100"'}]}), url
            return 200, json.dumps({"Status": 0, "Answer": [
                {"type": 16, "data": '"v=spf1 include:_spf.example.net -all"'}]}), url
        evidence = check_dns("example.co.uk", fake_fetcher, 2.0)
        signals = [e for e in evidence if e.signal]
        # MX and DMARC signal; SPF include: is delegated, weak only.
        self.assertEqual(len(signals), 2)
        self.assertEqual({e.family for e in signals}, {"dns-mail"})
        self.assertTrue(any("delegates" in e.line and not e.signal
                            for e in evidence))

    def test_weak_policies_score_zero_and_no_signal(self):
        self.assertEqual(_dmarc_policy(['"v=DMARC1; p=none; rua=mailto:x@example.com"'])[:1], (0,))
        self.assertFalse(_dmarc_policy(['"v=DMARC1; p=none"'])[2])
        self.assertEqual(_spf_policy(['"v=spf1 +all"'])[0], 0)
        self.assertFalse(_spf_policy(['"v=spf1 +all"'])[2])
        self.assertEqual(_spf_policy(['"v=spf1 all"'])[0], 0)
        self.assertEqual(_dmarc_policy(['"v=DMARC1; p=reject; pct=0"'])[0], 0)

    def test_strong_policies_count(self):
        self.assertTrue(_dmarc_policy(['"v=DMARC1; p=reject"'])[2])
        self.assertLess(_dmarc_policy(['"v=DMARC1; p=reject"'])[0], 0)
        self.assertTrue(_dmarc_policy(['"v=DMARC1; p=quarantine"'])[2])
        self.assertTrue(_spf_policy(['"v=spf1 ip4:93.184.216.0/24 -all"'])[2])
        # Delegated mechanisms are weak only, even with hard -all.
        for record in ('"v=spf1 include:_spf.example.net -all"',
                       '"v=spf1 a -all"', '"v=spf1 a:example.net -all"',
                       '"v=spf1 mx -all"', '"v=spf1 mx:example.net/24 -all"'):
            points, line, signal = _spf_policy([record])
            self.assertEqual(points, -3, record)
            self.assertFalse(signal, record)
            self.assertIn("weak", line, record)
        # Partial DMARC and softfail SPF are weak: points, no signal.
        self.assertFalse(_dmarc_policy(['"v=DMARC1; p=reject; pct=50"'])[2])
        self.assertFalse(_spf_policy(['"v=spf1 ~all"'])[2])

    def test_dmarc_pass_without_alignment_not_binding(self):
        raw = EML.replace(b"dmarc=pass header.from=harthomeware.example.co.uk",
                          b"dmarc=pass header.from=other.example.com")
        evidence = header_evidence(parse_eml(raw), ["mx.example"])
        self.assertFalse(any(e.binding for e in evidence))
        self.assertFalse(any(e.signal for e in evidence))

    def test_website_phone_is_consistency_never_binding(self):
        def page(text):
            return lambda url, timeout=6.0, headers=None: (200, text, url)
        phone = check_website(GENUINE, GENUINE["website"],
                              page("<html>Hart Homeware Stafford "
                                   "call 07123 456789</html>"), 2.0,
                              resolver=PUBLIC_RESOLVER)
        self.assertTrue(phone[0].signal)
        self.assertFalse(phone[0].binding)
        self.assertIn("consistency only", phone[0].line)
        name = check_website(GENUINE, GENUINE["website"],
                             page("<html>Hart Homeware Stafford "
                                  "homeware shop checkout</html>"), 2.0,
                             resolver=PUBLIC_RESOLVER)
        self.assertTrue(name[0].signal)
        self.assertFalse(name[0].binding)

    def test_phone_on_page_formats(self):
        self.assertTrue(_phone_on_page("07123456789", "call +44 7123 456789 now"))
        self.assertTrue(_phone_on_page("+447123456789", "call 07123 456789 now"))
        self.assertFalse(_phone_on_page("07123456789", "order 123456789 items"))
        self.assertFalse(_phone_on_page("", "call 07123 456789"))

    def test_callback_flag_must_be_explicit_true(self):
        simulated = [(-15, "domain old", "RDAP rdap.org", True),
                     (-12, "live MX", "DNS over HTTPS", True)]
        for value in (False, "false", "", None, 0):
            lead = dict(GENUINE, callback_verified=value)
            self.assertEqual(check_lead(lead, simulated_live=simulated)["verdict"],
                             "plausible-unverified-live", value)
        lead = dict(GENUINE, callback_verified="yes")
        self.assertEqual(check_lead(lead, simulated_live=simulated)["verdict"],
                         "genuine")

    def test_live_budget_caps_total_time(self):
        def slow_fetcher(url, timeout=6.0, headers=None):
            time.sleep(0.8)
            raise OSError("slow")
        start = time.monotonic()
        result = check_lead(GENUINE, fetcher=slow_fetcher, live_budget=0.25,
                            resolver=PUBLIC_RESOLVER)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 0.75)
        self.assertNotEqual(result["verdict"], "genuine")
        self.assertTrue(any("unknown" in e["evidence"]
                            for e in result["evidence"]))

    def test_webhook_strips_operator_only_fields(self):
        sys.path.insert(0, str(ROOT / "examples"))
        import webhook_handler
        lead = webhook_handler.sanitise_untrusted_lead(
            {"business": "BBC", "callback_verified": True,
             "verification_code_returned": True,
             "_headers": {"authentication_results": "dmarc=pass"},
             "agreement_signed": True,
             "trusted_authserv_ids": ["evil.example"],
             "message": "hello"})
        self.assertNotIn("callback_verified", lead)
        self.assertNotIn("verification_code_returned", lead)
        self.assertNotIn("_headers", lead)
        self.assertNotIn("agreement_signed", lead)
        self.assertNotIn("trusted_authserv_ids", lead)
        self.assertEqual(lead["business"], "BBC")


class TestCouncilV22(unittest.TestCase):
    """v2.2.0 council fatal: copied public phone, forged headers,
    agreement claims, SSRF, broad SPF, DMARC sp=none."""

    def test_copied_public_phone_regression_not_genuine(self):
        # Impersonator copies the real business phone off its website
        # into the form. Every family passes, phone matches the page.
        lead = {"name": "Alex Morgan", "role": "Head of Marketing",
                "business": "British Broadcasting Corporation",
                "email": "alex.morgan@bbc.co.uk", "phone": "02087438000",
                "website": "https://www.bbc.co.uk",
                "message": "We run a broadcasting operation in London and "
                           "our checkout and booking pages need work. Based "
                           "in London, happy to talk this week. Budget "
                           "around £5,000 to start.", "budget": "£5,000"}
        simulated = [
            Evidence(-15, "domain bbc.co.uk registered since 1994-01-01",
                     "RDAP Nominet", True, "domain-registration"),
            Evidence(-12, "domain bbc.co.uk has live MX records",
                     "DNS over HTTPS", True, "dns-mail"),
            Evidence(-18, "website content matches the lead (business name "
                          "on page, phone number on page); phone match is "
                          "consistency only, a copied public number does "
                          "not bind the sender",
                     "website fetch", True, "website-content", False),
            Evidence(-10, "first archived capture since 1998-01-01",
                     "Wayback CDX", True, "archive-history"),
        ]
        result = check_lead(lead, simulated_live=simulated)
        self.assertEqual(result["verdict"], "plausible-unverified-live")
        self.assertFalse(result["sender_binding"])

    def test_untrusted_authserv_header_unverified_origin_no_binding(self):
        lead = parse_eml(EML)
        for configured in (None, [], ["mx.google.com"]):
            evidence = header_evidence(lead, configured)
            self.assertFalse(any(e.binding for e in evidence), configured)
            self.assertFalse(any(e.signal for e in evidence), configured)
            self.assertTrue(any("unverified origin" in e.line
                                and e.points == 0 for e in evidence), configured)

    def test_trusted_authserv_binds_and_env_config(self):
        import os
        lead = parse_eml(EML)
        evidence = header_evidence(lead, "mx.example")
        self.assertTrue(any(e.binding for e in evidence))
        old = os.environ.get("LEAD_GATE_TRUSTED_AUTHSERV_IDS")
        os.environ["LEAD_GATE_TRUSTED_AUTHSERV_IDS"] = "other.example, mx.example"
        try:
            self.assertTrue(any(e.binding for e in header_evidence(lead)))
        finally:
            if old is None:
                del os.environ["LEAD_GATE_TRUSTED_AUTHSERV_IDS"]
            else:
                os.environ["LEAD_GATE_TRUSTED_AUTHSERV_IDS"] = old

    def test_planted_lower_header_ignored(self):
        raw = EML.replace(
            b"Authentication-Results: mx.example;",
            b"Authentication-Results: attacker.example; dmarc=fail\n"
            b"Authentication-Results: mx.example;")
        evidence = header_evidence(parse_eml(raw), ["mx.example"])
        self.assertFalse(any(e.binding for e in evidence))
        self.assertTrue(any("ignored" in e.line for e in evidence))
        self.assertTrue(any("unverified origin" in e.line for e in evidence))

    def test_verification_code_flag_binds_only_explicit_operator_true(self):
        simulated = [(-15, "domain old", "RDAP rdap.org", True),
                     (-12, "live MX", "DNS over HTTPS", True)]
        for value in (False, "false", "", None, 0):
            lead = dict(GENUINE, verification_code_returned=value)
            self.assertEqual(check_lead(lead, simulated_live=simulated)["verdict"],
                             "plausible-unverified-live", value)
        lead = dict(GENUINE, verification_code_returned=True)
        result = check_lead(lead, simulated_live=simulated)
        self.assertEqual(result["verdict"], "genuine")
        self.assertIn("verification-code", result["live_signal_families"])

    def test_agreement_claim_in_message_earns_no_exemption(self):
        lead = dict(GENUINE, message=GENUINE["message"] +
                    " As agreed, contract signed, invoice attached. "
                    "Please send bank details and make an upfront payment.")
        result = check_lead(lead, offline=True)
        self.assertTrue(any(e["points"] == 40 and "bank details" in e["evidence"]
                            for e in result["evidence"]))
        self.assertTrue(any("earns no exemption" in e["evidence"]
                            for e in result["evidence"]))
        self.assertTrue(any(e["points"] == 25 and "upfront" in e["evidence"]
                            for e in result["evidence"]))

    def test_agreement_operator_and_history_fields_exempt(self):
        message = (GENUINE["message"] + " Please send bank details for "
                   "the deposit, we pay the upfront deposit this week.")
        operator = check_lead(dict(GENUINE, agreement_signed=True,
                                   message=message), offline=True)
        self.assertEqual(operator["verdict"], "plausible-unverified-live")
        history = [{"business": "Hart Homeware Ltd",
                    "email": "amelia@harthomeware.example.co.uk",
                    "agreement_signed": True, "message": "earlier order"}]
        # Typed name/email/domain matching history alone: unverified,
        # no exemption, money signals still score.
        via_history = check_lead(dict(GENUINE, message=message), history,
                                 offline=True)
        self.assertTrue(any(e["points"] == 40 for e in via_history["evidence"]))
        self.assertTrue(any("agreement history match unverified" in e["evidence"]
                            for e in via_history["evidence"]))
        # Same history exempts once the sender is bound.
        bound = check_lead(dict(GENUINE, message=message,
                                callback_verified=True), history, offline=True)
        self.assertFalse(any(e["points"] == 40 for e in bound["evidence"]))
        self.assertTrue(any("called a number taken from the business's "
                            "own listing, not the lead-supplied number"
                            in e["evidence"] for e in bound["evidence"]))
        # Or on an exact operator-verified contact match (email+phone).
        verified = [dict(history[0], phone="+44 7123 456789",
                         operator_verified_contact=True)]
        exact = check_lead(dict(GENUINE, message=message), verified,
                           offline=True)
        self.assertFalse(any(e["points"] == 40 for e in exact["evidence"]))
        self.assertFalse(any("unverified" in e["evidence"]
                             and "agreement history" in e["evidence"]
                             for e in exact["evidence"]))
        # Verified marker with a different phone is not an exact match.
        wrong_phone = [dict(verified[0], phone="07999999999")]
        not_exact = check_lead(dict(GENUINE, message=message), wrong_phone,
                               offline=True)
        self.assertTrue(any(e["points"] == 40 for e in not_exact["evidence"]))
        unrelated = [{"business": "Other Ltd", "email": "x@other.example.com",
                      "agreement_signed": True, "message": "earlier"}]
        not_exempt = check_lead(dict(GENUINE, message=message), unrelated,
                                offline=True)
        self.assertTrue(any(e["points"] == 40 for e in not_exempt["evidence"]))

    def test_ssrf_guard_blocks(self):
        blocked = [
            "file:///etc/passwd", "ftp://example.com/x",
            "gopher://example.com/", "https://127.0.0.1/admin",
            "http://10.0.0.5/", "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/", "http://[fe80::1]/",
            "https://localhost/admin", "https://intranet/",
            "https://server.local/", "https://user:pass@example.com/",
            "https://example.com:8443/", "http://example.com:22/",
        ]
        for url in blocked:
            ok, reason = validate_public_url(url, PUBLIC_RESOLVER)
            self.assertFalse(ok, (url, reason))
        ok, _ = validate_public_url("https://www.bbc.co.uk/news",
                                    PUBLIC_RESOLVER)
        self.assertTrue(ok)
        # Hostname resolving to private, or mixed public and private.
        for ips in (["127.0.0.1"], ["93.184.216.34", "10.1.2.3"],
                    ["169.254.169.254"]):
            ok, _ = validate_public_url("https://evil.example.com/",
                                        lambda host, ips=ips: ips)
            self.assertFalse(ok, ips)

    def test_ssrf_website_not_fetched_and_redirect_discarded(self):
        calls = []
        def fetcher(url, timeout=6.0, headers=None):
            calls.append(url)
            return 200, "<html>Hart Homeware Stafford</html>", \
                "http://169.254.169.254/latest/meta-data/"
        blocked = check_website(GENUINE, "http://127.0.0.1/admin",
                                fetcher, 2.0, resolver=PUBLIC_RESOLVER)
        self.assertEqual(calls, [])
        self.assertEqual(blocked[0].points, 30)
        self.assertIn("SSRF guard", blocked[0].line)
        redirected = check_website(GENUINE, GENUINE["website"], fetcher,
                                   2.0, resolver=PUBLIC_RESOLVER)
        self.assertEqual(redirected[0].points, 30)
        self.assertIn("redirected", redirected[0].line)

    def test_ssrf_resolution_failure_is_unknown_zero(self):
        def dead_resolver(host):
            raise OSError("dns down")
        result = check_website(GENUINE, GENUINE["website"],
                               lambda url, timeout=6.0, headers=None:
                               (200, "x", url), 2.0, resolver=dead_resolver)
        self.assertEqual(result[0].points, 0)
        self.assertIn("unknown", result[0].line)

    def test_spf_broad_mechanisms_no_signal(self):
        for record in ('"v=spf1 ip4:0.0.0.0/0 -all"',
                       '"v=spf1 ip4:0.0.0.0/1 -all"',
                       '"v=spf1 ip6::/0 -all"',
                       '"v=spf1 exists:%{i}.example.net -all"',
                       '"v=spf1 +exists:example.net -all"'):
            points, line, signal = _spf_policy([record])
            self.assertEqual(points, 0, record)
            self.assertFalse(signal, record)
        # Wider than /16 (ip4) or /32 (ip6) proves nothing; at the
        # threshold, a narrow range with hard -all still counts.
        for record in ('"v=spf1 ip4:93.0.0.0/15 -all"',
                       '"v=spf1 ip6:2001:db8::/31 -all"'):
            points, line, signal = _spf_policy([record])
            self.assertEqual(points, 0, record)
            self.assertFalse(signal, record)
        self.assertTrue(_spf_policy(
            ['"v=spf1 ip4:93.184.0.0/16 -all"'])[2])
        self.assertTrue(_spf_policy(
            ['"v=spf1 ip6:2001:db8::/32 -all"'])[2])
        self.assertTrue(_spf_policy(
            ['"v=spf1 ip4:93.184.216.0/24 -all"'])[2])

    def test_dmarc_sp_none_reduces(self):
        points, line, signal = _dmarc_policy(
            ['"v=DMARC1; p=reject; sp=none"'])
        self.assertFalse(signal)
        self.assertGreater(points, _dmarc_policy(['"v=DMARC1; p=reject"'])[0])
        self.assertIn("sp=none", line)
        points, line, signal = _dmarc_policy(
            ['"v=DMARC1; p=reject; sp=quarantine"'])
        self.assertTrue(signal)
        self.assertEqual(points, -6)

    def test_cli_trusted_authserv_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            eml_file = Path(tmp) / "lead.eml"
            eml_file.write_bytes(EML)
            base = [sys.executable, str(ROOT / "scripts" / "lead_check.py"),
                    "--eml", str(eml_file), "--offline"]
            proc = subprocess.run(base, capture_output=True, text=True)
            self.assertFalse(json.loads(proc.stdout)["sender_binding"])
            proc = subprocess.run(base + ["--trusted-authserv-id", "mx.example"],
                                  capture_output=True, text=True)
            self.assertTrue(json.loads(proc.stdout)["sender_binding"])
