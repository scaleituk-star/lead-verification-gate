#!/usr/bin/env python3
"""Lead fraud and buyer verification gate.

Offline-first, stdlib only. Scores one inbound lead from evidence the
operator already holds plus, optionally, public DNS and website checks.
It never harvests personal data and never accuses: output is an evidence
list and a handling verdict (genuine / unverified / fraud-risk).

Usage:
  python3 scripts/lead_check.py --input examples/lead-genuine.json
  cat lead.json | python3 scripts/lead_check.py --offline
  python3 scripts/lead_check.py --input lead.json --history history.jsonl --check-web

Input JSON fields (all optional except message or email):
  name, role, business, email, phone, website, message,
  budget (string or number), currency, timeline, channel,
  asks_upfront_payment (bool), asks_for_bank_details (bool),
  social_profiles (list of URLs the lead supplied or public listings)

Exit code: 0 genuine, 2 unverified, 3 fraud-risk, 1 usage error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import socket
import struct
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com",
    "temp-mail.org", "throwawaymail.com", "yopmail.com", "getnada.com",
    "sharklasers.com", "maildrop.cc", "dispostable.com", "fakeinbox.com",
    "mintemail.com", "trashmail.com", "mytemp.email", "emailondeck.com",
    "tempinbox.com", "burnermail.io", "inboxkitten.com", "mohmal.com",
    "tempmailo.com", "tmailor.com", "mailnesia.com", "spambog.com",
    "anonbox.net", "deadaddress.com", "mailexpire.com", "safetymail.info",
    "spamgourmet.com", "spam4.me", "grr.la", "pokemail.net", "binkmail.com",
    "bobmail.info", "chammy.info", "devnullmail.com", "letthemeatspam.com",
    "mailnull.com", "mailshell.com", "meltmail.com", "objectmail.com",
    "proxymail.eu", "rcpt.at", "reallymymail.com", "recode.me",
    "safetypost.de", "soodonims.com", "spambox.us", "spamcero.com",
    "spamfree24.org", "spamhereplease.com", "spamspot.com", "tempemail.net",
    "temporaryemail.net", "thanksnospam.info", "trashmail.net",
    "turual.com", "uggsrock.com", "veryrealemail.com", "viditag.com",
    "viewcastmedia.com", "viewcastmedia.net", "viewcastmedia.org",
    "webm4il.info", "wegwerfmail.de", "wetrainbayarea.com",
    "wh4f.org", "whyspam.me", "willhackforfood.biz", "wuzup.net",
    "xagloo.com", "xemaps.com", "xents.com", "xmaily.com", "xoxy.net",
    "xyzfree.net", "yep.it", "yogamaven.com", "yuurok.com", "zehnminuten.de",
    "zippymail.info", "zoaxe.com", "zomg.info",
}

FREE_MAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com",
    "hotmail.co.uk", "outlook.com", "live.com", "icloud.com", "aol.com",
    "protonmail.com", "proton.me", "gmx.com", "mail.com", "yandex.com",
    "btinternet.com", "sky.com", "virginmedia.com", "talktalk.net",
}

SENIOR_ROLE_WORDS = ("director", "owner", "founder", "ceo", "managing",
                     "head of", "partner", "proprietor")

# Phrases that appear in mass-produced template leads. Presence alone is
# weak evidence; combined with duplication or no verifiable business it
# becomes strong. Keep this list about structure, not about any sender.
TEMPLATE_PHRASES = (
    "i came across your website", "i was impressed by your portfolio",
    "we are looking for a long term partnership", "kindly send your proposal",
    "send us your pricing and agreement", "prompt payment",
    "upfront payment", "we will pay in advance", "dear sir/madam",
    "dear sir or madam", "to whom it may concern",
    "we found your company online", "your esteemed company",
    "please revert back", "do the needful", "awaiting your positive response",
    "we have a budget of", "monthly retainer of", "per month for your services",
    "kindly get back to us", "looking forward to your reply",
)

URGENT_WORDS = ("urgent", "immediately", "asap", "today itself",
                "within 24 hours", "right away", "no time to waste")

EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
MONEY_RE = re.compile(r"(?:£|\$|€|GBP|USD|EUR)\s?([0-9][0-9,]*(?:\.[0-9]+)?)\s?(k|K|thousand|million|m)?")


def normalise_message(text: str) -> str:
    """Strip volatile tokens so template copies hash alike."""
    t = text.lower()
    t = re.sub(r"https?://\S+|www\.\S+", " ", t)
    t = re.sub(r"\S+@\S+", " ", t)
    t = re.sub(r"(?:£|\$|€)\s?[0-9][0-9,]*", " money ", t)
    t = re.sub(r"[0-9]+", " ", t)
    t = re.sub(r"[^a-z ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def message_hash(text: str) -> str:
    return hashlib.sha256(normalise_message(text).encode()).hexdigest()


def shingles(text: str, n: int = 5) -> set:
    words = normalise_message(text).split()
    if len(words) < n:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def similarity(a: str, b: str) -> float:
    sa, sb = shingles(a), shingles(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def load_history(path: str | None) -> list:
    if not path:
        return []
    p = Path(path)
    if not p.exists():
        return []
    raw = p.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if raw.startswith("["):
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    rows = []
    for line in raw.splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                rows.append({"message": line})
    return rows


def domain_of(value: str) -> str:
    value = (value or "").strip().lower()
    if "@" in value:
        return value.rsplit("@", 1)[1].strip(" .>")
    if "://" not in value:
        value = "https://" + value
    host = urlparse(value).hostname or ""
    return host[4:] if host.startswith("www.") else host


def dns_mx(domain: str, timeout: float = 3.0) -> list | None:
    """Minimal DNS MX query over UDP, stdlib only.

    Returns list of MX hosts, [] if the domain answers with no MX,
    or None if the check could not run (offline, blocked, parse error).
    """
    if not domain or "." not in domain:
        return None
    try:
        import dns.resolver  # type: ignore  # dnspython if installed
        answers = dns.resolver.resolve(domain, "MX", lifetime=timeout)
        return sorted(str(r.exchange).rstrip(".") for r in answers)
    except ImportError:
        pass
    except Exception:
        return None
    # Hand-rolled query: header + question, parse answers for MX (type 15).
    txid = 0x4C43
    header = struct.pack(">HHHHHH", txid, 0x0100, 1, 0, 0, 0)
    qname = b"".join(struct.pack("B", len(p)) + p.encode() for p in domain.split(".")) + b"\x00"
    packet = header + qname + struct.pack(">HH", 15, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(packet, ("8.8.8.8", 53))
            data, _ = sock.recvfrom(4096)
    except OSError:
        return None
    return _parse_mx_response(data)


def _parse_mx_response(data: bytes) -> list | None:
    try:
        if len(data) < 12:
            return None
        _, _, qd, an, _, _ = struct.unpack(">HHHHHH", data[:12])
        offset = 12
        for _ in range(qd):
            while data[offset] != 0:
                offset += data[offset] + 1
            offset += 5
        hosts = []
        for _ in range(an):
            # name pointer or labels
            while True:
                length = data[offset]
                if length == 0:
                    offset += 1
                    break
                if length & 0xC0 == 0xC0:
                    offset += 2
                    break
                offset += length + 1
            rtype, _rclass, _ttl, rdlen = struct.unpack(">HHIH", data[offset:offset + 10])
            offset += 10
            rdata = data[offset:offset + rdlen]
            offset += rdlen
            if rtype == 15 and rdlen > 2:
                hosts.append(_read_name(data, offset - rdlen + 2))
        return hosts
    except (IndexError, struct.error):
        return None


def _read_name(data: bytes, offset: int) -> str:
    labels, jumped = [], False
    seen = 0
    while offset < len(data) and seen < 30:
        length = data[offset]
        if length == 0:
            break
        if length & 0xC0 == 0xC0:
            offset = struct.unpack(">H", data[offset:offset + 2])[0] & 0x3FFF
            jumped = True
            seen += 1
            continue
        labels.append(data[offset + 1:offset + 1 + length].decode(errors="replace"))
        offset += length + 1
        seen += 1
    return ".".join(labels)


def website_exists(url: str, timeout: float = 5.0) -> bool | None:
    """True/False if the site answered, None if the check could not run."""
    if not url:
        return None
    if "://" not in url:
        url = "https://" + url
    req = urllib.request.Request(url, method="GET",
                                 headers={"User-Agent": "lead-verification-gate/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except urllib.error.HTTPError as exc:
        return exc.code < 500  # 404 still proves a live host answered
    except (urllib.error.URLError, OSError, ValueError):
        return False


def parse_money(value) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if not value:
        return None
    m = MONEY_RE.search(str(value))
    if not m:
        m2 = re.search(r"([0-9][0-9,]*)", str(value))
        return float(m2.group(1).replace(",", "")) if m2 else None
    amount = float(m.group(1).replace(",", ""))
    suffix = (m.group(2) or "").lower()
    if suffix in ("k", "thousand"):
        amount *= 1_000
    elif suffix in ("m", "million"):
        amount *= 1_000_000
    return amount


def phone_plausible(phone: str) -> tuple:
    """Return (ok, evidence). Format only, never a lookup."""
    digits = re.sub(r"[^0-9+]", "", phone or "")
    if not digits:
        return None, "no phone supplied"
    if digits.startswith("+44"):
        rest = digits[3:]
        if len(rest) == 10 and rest[0] in "123789":
            return True, "UK number format plausible"
        return False, "UK number length or prefix implausible"
    if digits.startswith("0"):
        if len(digits) == 11 and digits[1] in "123789":
            return True, "UK number format plausible"
        return False, "UK number length or prefix implausible"
    if digits.startswith("+"):
        if 8 <= len(digits) - 1 <= 15:
            return True, "international number format plausible"
        return False, "international number length implausible"
    return False, "phone has no country code or UK leading zero"


def business_domain_match(business: str, domain: str) -> bool | None:
    if not business or not domain:
        return None
    stem = domain.split(".")[0].replace("-", "")
    words = [w for w in re.sub(r"[^a-z0-9 ]", " ", business.lower()).split()
             if w not in ("ltd", "limited", "llp", "plc", "inc", "llc", "the", "and", "uk")]
    if not words:
        return None
    joined = "".join(words)
    initials = "".join(w[0] for w in words)
    return stem in joined or joined in stem or stem == initials or \
        any(w in stem for w in words if len(w) >= 4)


def check_lead(lead: dict, history: list | None = None,
               offline: bool = True, check_web: bool = False) -> dict:
    """Score one lead. Returns verdict, score and evidence lines.

    Score is risk points. Negative points are positive buyer evidence.
    Verdict bands are deliberately conservative: fraud-risk needs strong
    combined evidence, never one weak signal.
    """
    history = history or []
    evidence = []          # (points, line)
    message = str(lead.get("message") or "")
    email = str(lead.get("email") or "").strip().lower()
    website = str(lead.get("website") or "").strip()
    business = str(lead.get("business") or "").strip()
    role = str(lead.get("role") or "").strip().lower()

    def add(points, line):
        evidence.append({"points": points, "evidence": line})

    # --- identity and contact shape -------------------------------------
    email_domain = domain_of(email) if email else ""
    site_domain = domain_of(website) if website else ""
    if email and not EMAIL_RE.match(email):
        add(25, "email address format is invalid")
    if email_domain in DISPOSABLE_DOMAINS:
        add(45, f"email uses disposable domain {email_domain}")
    elif email_domain in FREE_MAIL_DOMAINS:
        if any(w in role for w in SENIOR_ROLE_WORDS):
            add(15, "senior role claimed but contact email is a free mailbox, not a company domain")
        else:
            add(5, "contact email is a free mailbox, not a company domain")
    elif email_domain:
        add(-10, f"contact email is on a company domain ({email_domain})")

    if email_domain and site_domain and email_domain != site_domain:
        add(15, f"email domain {email_domain} does not match website domain {site_domain}")
    match = business_domain_match(business, site_domain or email_domain)
    if match is True:
        add(-10, "business name matches the domain stem")
    elif match is False and business:
        add(10, "business name does not resemble the email or website domain")

    phone_ok, phone_line = phone_plausible(str(lead.get("phone") or ""))
    if phone_ok is True:
        add(-5, phone_line)
    elif phone_ok is False:
        add(15, phone_line)

    # --- public presence (only what was supplied, or opt-in checks) -----
    if website:
        add(-5, "website supplied for checking")
    else:
        add(10, "no website supplied, business cannot be checked from the lead alone")
    profiles = lead.get("social_profiles") or []
    if profiles:
        add(-10, f"{len(profiles)} public profile link(s) supplied")
    if not offline:
        for label, domain in (("email", email_domain), ("website", site_domain)):
            if domain and domain not in FREE_MAIL_DOMAINS:
                mx = dns_mx(domain)
                if mx is None:
                    add(0, f"{label} domain MX check could not run, treated as unknown")
                elif mx:
                    add(-10, f"{label} domain {domain} has MX records ({mx[0]})")
                else:
                    add(30, f"{label} domain {domain} has no MX records, mail to it cannot be delivered")
        if check_web and website:
            alive = website_exists(website)
            if alive is True:
                add(-15, "website answered a live request")
            elif alive is False:
                add(35, "website did not answer, supplied site may not exist")
            else:
                add(0, "website check could not run, treated as unknown")

    # --- message structure and template duplication ---------------------
    lower = message.lower()
    hits = [p for p in TEMPLATE_PHRASES if p in lower]
    if len(hits) >= 3:
        add(25, f"message contains {len(hits)} mass-template phrases: " + "; ".join(hits[:4]))
    elif len(hits) == 2:
        add(12, "message contains 2 mass-template phrases: " + "; ".join(hits))
    elif len(hits) == 1:
        add(4, f"message contains a template phrase: {hits[0]}")
    if message and len(message.split()) < 25:
        add(8, "message is very short, no specific need described")
    if re.search(r"\b(your (website|company|business|services)|the project|the work)\b", lower) \
            and not re.search(r"\b(our|we run|we sell|we are based|my shop|my clinic|my firm)\b", lower):
        add(8, "message talks about the recipient, never describes the sender's own business")

    this_hash = message_hash(message) if message else ""
    best_sim, best_label = 0.0, ""
    for row in history:
        other = str(row.get("message") or "")
        if not other:
            continue
        if message_hash(other) == this_hash and this_hash:
            best_sim, best_label = 1.0, str(row.get("label") or row.get("business") or "history entry")
            break
        sim = similarity(message, other)
        if sim > best_sim:
            best_sim, best_label = sim, str(row.get("label") or row.get("business") or "history entry")
    if best_sim >= 0.85:
        add(50, f"message is a near-exact template duplicate of a previous lead ({best_label}, similarity {best_sim:.2f})")
    elif best_sim >= 0.55:
        add(30, f"message closely matches a previous lead template ({best_label}, similarity {best_sim:.2f})")
    elif history and message:
        add(-5, "message does not match any previous lead template in history")

    # --- money and timeline plausibility --------------------------------
    budget = parse_money(lead.get("budget")) or parse_money(message)
    if budget is not None:
        if budget >= 10000 and not website and email_domain in FREE_MAIL_DOMAINS | DISPOSABLE_DOMAINS:
            add(20, f"large budget claimed ({budget:,.0f}) with no verifiable business behind it")
        elif budget >= 1000:
            add(-5, f"specific budget stated ({budget:,.0f})")
        if re.search(r"(per month|monthly|/month)", lower) and budget >= 2000 \
                and any(w in lower for w in ("upfront", "in advance", "prompt payment")):
            add(20, "large monthly fee offered with upfront or prompt payment language")
    if lead.get("asks_upfront_payment") or "pay in advance" in lower or "upfront payment" in lower:
        add(25, "lead pushes upfront payment before any scope, call or contract")
    if lead.get("asks_for_bank_details") or re.search(r"\b(bank details|sort code|account number|iban|swift)\b", lower):
        add(40, "lead asks for bank details at first contact")
    if re.search(r"\b(gift cards?|crypto|bitcoin|western union|moneygram|wire transfer)\b", lower):
        add(35, "payment method named is a classic fraud channel")
    timeline = str(lead.get("timeline") or "").lower()
    if any(w in lower or w in timeline for w in URGENT_WORDS):
        add(8, "artificial urgency in message or timeline")
    if re.search(r"\b(book a call|happy to talk|call me|meet|visit|come in|see the shop)\b", lower):
        add(-10, "lead offers a real conversation or meeting")
    if re.search(r"\b(based in|we are in|our shop in|our office in|local)\b", lower):
        add(-5, "lead gives a checkable location detail")

    score = sum(e["points"] for e in evidence)
    strong = sum(1 for e in evidence if e["points"] >= 25)
    # Evidence floors: some states can never read as genuine, however
    # friendly the rest looks. A domain mismatch or a lead too thin to
    # verify stays unverified until a human checks it.
    floors = []
    if email_domain and site_domain and email_domain != site_domain:
        floors.append("email and website domains differ, identity not yet tied together")
    buyer_signals = sum(1 for e in evidence if e["points"] <= -5)
    if buyer_signals < 3:
        floors.append(f"only {buyer_signals} positive buyer signal(s), too thin to call genuine")
    if len(message.split()) < 25 and not lead.get("budget") \
            and not lead.get("phone") and not profiles:
        floors.append("short message with no budget, phone or profile to verify against")
    if floors and score < 25:
        for line in floors:
            add(0, "floor: " + line)
        score = 25
    # Fraud-risk always needs at least one strong signal. A pile of weak
    # signals is unverified, never fraud.
    if (score >= 70 and strong >= 1) or (score >= 55 and strong >= 2):
        verdict = "fraud-risk"
        action = ("Do not send proposals, pricing packs or bank details. "
                  "One short verification reply at most, or close it. "
                  "Evidence supports template or fraud handling, not an accusation to the sender.")
    elif score >= 25:
        verdict = "unverified"
        action = ("Verify before investing time: check the website and public "
                  "listing yourself, ask one specific question only a real buyer "
                  "can answer, offer a call. No pricing pack until verified.")
    else:
        verdict = "genuine"
        action = ("Proceed as a real buyer. Still confirm scope on a call before "
                  "any contract or payment details change hands.")
    return {
        "verdict": verdict,
        "risk_score": score,
        "strong_signals": strong,
        "message_hash": this_hash,
        "template_similarity": round(best_sim, 3),
        "evidence": evidence,
        "recommended_action": action,
        "mode": "offline" if offline else ("online+web" if check_web else "online-dns"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Score one inbound lead for fraud and buyer verification.")
    ap.add_argument("--input", help="JSON file with one lead, default stdin")
    ap.add_argument("--history", help="JSON or JSONL file of previous leads for template matching")
    ap.add_argument("--offline", action="store_true",
                    help="no network checks at all (default when neither flag is given)")
    ap.add_argument("--online", action="store_true", help="run DNS MX checks")
    ap.add_argument("--check-web", action="store_true",
                    help="also request the supplied website (implies --online)")
    args = ap.parse_args(argv)
    try:
        raw = Path(args.input).read_text(encoding="utf-8") if args.input else sys.stdin.read()
        lead = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": f"could not read lead JSON: {exc}"}))
        return 1
    if not isinstance(lead, dict) or not (lead.get("message") or lead.get("email")):
        print(json.dumps({"error": "lead JSON needs at least a message or an email"}))
        return 1
    offline = not (args.online or args.check_web)
    result = check_lead(lead, load_history(args.history),
                        offline=offline, check_web=args.check_web)
    print(json.dumps(result, indent=2))
    return {"genuine": 0, "unverified": 2, "fraud-risk": 3}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
