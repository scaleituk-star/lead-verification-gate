#!/usr/bin/env python3
"""Lead fraud and buyer verification gate, version 2.3.0.

Live verification is ON by default. A lead can only be called
``genuine`` when at least two independent live-verified signal
FAMILIES back it (domain registration, DNS mail records as one
family, website content, certificate history, archive history, email
authentication, Companies House, operator callback) AND at least one
sender-binding signal ties this sender to that business: aligned
DMARC pass in an Authentication-Results header from an authserv-id
the operator configured as trusted, an operator-set
``callback_verified`` flag (a human called a number taken from
the business's own listing, not the lead-supplied number), or an
operator-set
``verification_code_returned`` flag. A lead phone number that merely
matches the number published on the business website is consistency
only, never binding: anyone can copy a public number into a form.
An established domain alone never makes a form submission genuine:
anyone can type a famous company's domain into a form. With
``--offline`` no network is touched and the best possible verdict is
``plausible-unverified-live``: plausible on paper, never verified.
Every live check that fails or times out is recorded as unknown with
zero points and its source named. Unknown is never treated as
evidence against the lead. All live checks share one total time
budget, 12 seconds maximum.

Live sources, all public, no account or key needed:
  RDAP (rdap.org, Nominet for .uk), DNS over HTTPS (Cloudflare, Google
  fallback), the lead's own website, crt.sh, Wayback CDX.
Optional: Companies House search, only when the operator supplies
their own key in the COMPANIES_HOUSE_API_KEY environment variable.

Usage:
  python3 scripts/lead_check.py --input examples/lead-genuine.json
  python3 scripts/lead_check.py --input lead.json --offline
  python3 scripts/lead_check.py --eml message.eml --history history.jsonl \
      --trusted-authserv-id mx.google.com
  python3 scripts/lead_check.py --batch-csv leads.csv --history history.jsonl

Exit codes: 0 genuine, 4 plausible-unverified-live, 2 unverified,
3 fraud-risk, 1 usage error. Batch mode exits 0 if it ran.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import csv
import email
import email.policy
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from collections import namedtuple
from pathlib import Path

VERSION = "2.3.0"
ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = f"lead-verification-gate/{VERSION} (+https://github.com/scaleituk-star/lead-verification-gate)"

# One evidence item from a live or header check. ``signal`` marks a
# live-verified signal, ``family`` names its independent signal family
# (genuine needs at least two families; MX, SPF and DMARC records are
# one DNS family, not three), ``binding`` marks a sender-binding
# signal (genuine needs at least one).
Evidence = namedtuple("Evidence",
                      ["points", "line", "source", "signal", "family", "binding"],
                      defaults=[False, None, False])

LIVE_BUDGET_MAX = 12.0  # seconds, hard cap on all live checks together
# Per-check timeout ceilings inside the shared budget. Certificate and
# archive history are the slowest, least decisive sources, so they get
# the shortest leash and a single attempt each.
CHECK_TIMEOUT_CAPS = {"rdap": 4.0, "dns_query": 2.5, "website": 5.0,
                      "crtsh": 3.0, "wayback": 3.0, "companies_house": 4.0}


def _ev(points, line, source, signal=False, family=None, binding=False):
    return Evidence(points, line, source, signal, family, binding)

# Bundled snapshot: data/disposable_domains.txt, 111,622 domains from
# the MIT licensed disposable/disposable-email-domains list. Credit and
# refresh instructions in data/README.md, scripts/update_disposable.py.
_FALLBACK_DISPOSABLE = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com",
    "tempmail.com", "temp-mail.org", "yopmail.com", "getnada.com",
    "sharklasers.com", "maildrop.cc", "trashmail.com", "burnermail.io",
}


def load_disposable_domains() -> set:
    for candidate in (Path(__file__).resolve().parent / "data" / "disposable_domains.txt",
                      ROOT / "data" / "disposable_domains.txt",
                      Path(__file__).resolve().parent.parent / "data" / "disposable_domains.txt"):
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
            domains = {l.strip().lower() for l in lines if l.strip() and not l.startswith("#")}
            if len(domains) > 1000:
                return domains
        except OSError:
            continue
    return set(_FALLBACK_DISPOSABLE)


DISPOSABLE_DOMAINS = load_disposable_domains()

FREE_MAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com",
    "hotmail.co.uk", "outlook.com", "live.com", "icloud.com", "aol.com",
    "protonmail.com", "proton.me", "gmx.com", "mail.com", "yandex.com",
    "btinternet.com", "sky.com", "virginmedia.com", "talktalk.net",
}

SENIOR_ROLE_WORDS = ("director", "owner", "founder", "ceo", "managing",
                     "head of", "partner", "proprietor")

# Structural mass-template phrases. Deliberately NOT on this list:
# polite or ESL phrasing such as "kindly", "please revert back",
# "do the needful", "awaiting your positive response". Those mark a
# writer's English background, not fraud, and scoring them was a v1
# false-positive trap.
TEMPLATE_PHRASES = (
    "i came across your website", "i was impressed by your portfolio",
    "we are looking for a long term partnership",
    "send us your pricing and agreement", "send your pricing and agreement",
    "kindly send your proposal", "prompt payment guaranteed",
    "we will pay in advance", "dear sir/madam", "dear sir or madam",
    "to whom it may concern", "we found your company online",
    "your esteemed company", "monthly retainer of",
    "per month for your services", "we have a budget of",
)
ESL_POLITE_PHRASES = (
    "kindly", "please revert back", "do the needful",
    "awaiting your positive response", "looking forward to your reply",
    "please do the needful", "revert back to us",
)
URGENT_WORDS = ("urgent", "immediately", "asap", "today itself",
                "within 24 hours", "right away", "no time to waste")
PARKED_PHRASES = (
    "domain is for sale", "buy this domain", "this domain is parked",
    "parked domain", "domain parking", "coming soon",
    "website coming soon", "under construction", "sedoparking",
    "dan.com", "afternic", "hugedomains",
)
AGREEMENT_CONTEXT = (
    "contract signed", "agreement signed", "signed agreement",
    "signed contract", "invoice attached", "invoice enclosed",
    "as agreed", "per our agreement", "deposit invoice",
    "after signing", "once signed", "terms agreed",
)
CHECKOUT_CONTEXT = (
    "checkout", "payment page", "pay online", "our shop accepts",
    "we accept", "customers pay", "card or crypto", "crypto checkout",
    "pay by card", "online store", "ecommerce checkout",
)

EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
MONEY_RE = re.compile(r"(?:£|\$|€|GBP|USD|EUR)\s?([0-9][0-9,]*(?:\.[0-9]+)?)\s?(k|K|thousand|million|m)?")


# ---------------------------------------------------------------- text

def normalise_message(text: str) -> str:
    t = (text or "").lower()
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


def domain_of(value: str) -> str:
    value = (value or "").strip().lower()
    if "@" in value:
        return value.rsplit("@", 1)[1].strip(" .>")
    if "://" not in value:
        value = "https://" + value
    host = urllib.parse.urlparse(value).hostname or ""
    return host[4:] if host.startswith("www.") else host


def registrable(domain: str) -> str:
    """Rough registrable domain: last two labels, three for co.uk style."""
    parts = [p for p in domain.split(".") if p]
    if len(parts) >= 3 and parts[-2] in ("co", "org", "net", "ac", "gov", "me") \
            and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else domain


def parse_money(value):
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


def business_domain_match(business: str, domain: str):
    if not business or not domain:
        return None
    labels = [part.replace("-", "") for part in domain.split(".")
              if part not in ("co", "org", "net", "ac", "gov", "me", "uk", "com", "io", "example")]
    stem = labels[0] if labels else ""
    words = [w for w in re.sub(r"[^a-z0-9 ]", " ", business.lower()).split()
             if w not in ("ltd", "limited", "llp", "plc", "inc", "llc", "the", "and", "uk", "group", "holdings")]
    if not words:
        return None
    joined = "".join(words)
    initials = "".join(w[0] for w in words)
    return stem in joined or joined in stem or stem == initials or \
        any(w in stem for w in words if len(w) >= 4)


def load_history(path) -> list:
    if not path:
        return []
    p = Path(path)
    if not p.exists():
        return []
    raw = p.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []
    rows = []
    for line in raw.splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                rows.append({"message": line})
    return rows


# ------------------------------------------------------------ live I/O

MAX_REDIRECTS = 5
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa",
                          ".lan", ".corp", ".intranet")


def _resolved_ips(host: str, resolver) -> list:
    """IP strings a hostname resolves to. Resolver is injectable for tests."""
    if resolver is None:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
        return sorted({info[4][0] for info in infos})
    result = resolver(host)
    ips = []
    for item in result or []:
        if isinstance(item, str):
            ips.append(item)
        else:  # getaddrinfo tuple shape
            ips.append(item[4][0])
    return sorted(set(ips))


def validate_public_url(url: str, resolver=None) -> tuple:
    """SSRF guard: (ok, reason) for a URL the checker may fetch.

    Only http/https on the standard port, no embedded credentials,
    no localhost or intranet names, and every address the host
    resolves to must be a globally routable public IP. Private,
    loopback, link-local, multicast, reserved, CGNAT and
    documentation ranges are all blocked, for literal IPs and for
    hostnames resolving to them. Residual risk, stated plainly: the
    HTTP client resolves again when it connects, so a hostile DNS
    answer that changes between this check and the connect (rebinding
    race) is narrowed, not eliminated, by this guard.
    """
    try:
        parsed = urllib.parse.urlparse(url)
        port = parsed.port
    except ValueError:
        return False, "URL could not be parsed"
    if parsed.scheme not in ("http", "https"):
        return False, f"scheme {parsed.scheme or '(none)'} is not http or https"
    if parsed.username or parsed.password:
        return False, "URL embeds credentials"
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        return False, "URL has no host"
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        return False, f"non-standard port {port} for {parsed.scheme}"
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        return False, f"host {host} is a local or intranet name"
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not literal.is_global:
            return False, f"host {host} is not a public IP address"
        return True, "public IP literal"
    if "." not in host:
        return False, f"host {host} is a single-label intranet name"
    try:
        ips = _resolved_ips(host, resolver)
    except Exception as exc:
        return False, f"unknown: host {host} could not be resolved ({type(exc).__name__})"
    if not ips:
        return False, f"unknown: host {host} resolved to no addresses"
    for text in ips:
        try:
            addr = ipaddress.ip_address(text)
        except ValueError:
            return False, f"host {host} resolved to an unparsable address"
        # IPv4-mapped IPv6 must be judged by the embedded IPv4.
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if not addr.is_global:
            return False, f"host {host} resolves to non-public address {text}"
    return True, "host resolves only to public addresses"


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow at most MAX_REDIRECTS, re-validating every hop."""

    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ok, reason = validate_public_url(newurl)
        if not ok:
            raise urllib.error.URLError(
                f"SSRF guard blocked redirect to {newurl}: {reason}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def default_fetcher(url: str, timeout: float = 6.0, headers: dict | None = None):
    """Return (status, text, final_url). Raise on transport failure.

    Every URL, and every redirect hop, passes the SSRF guard first:
    http/https only, standard ports, public addresses only, at most
    MAX_REDIRECTS hops.
    """
    ok, reason = validate_public_url(url)
    if not ok:
        raise ValueError(f"SSRF guard blocked {url}: {reason}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    opener = urllib.request.build_opener(_GuardedRedirectHandler())
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read(600_000)
            return resp.status, body.decode("utf-8", errors="replace"), resp.geturl()
    except urllib.error.HTTPError as exc:
        body = exc.read(200_000) if hasattr(exc, "read") else b""
        return exc.code, body.decode("utf-8", errors="replace"), url


def _age_days(iso_text: str):
    try:
        text = iso_text.strip().replace("Z", "+00:00")
        when = datetime.fromisoformat(text)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - when).days, when.date().isoformat()
    except (ValueError, AttributeError):
        return None, None


def _age_evidence(label: str, days, date_text: str, source: str):
    """(points, line, is_live_signal) for an age in days."""
    if days is None:
        return 0, f"{label} date could not be parsed, treated as unknown", False
    years = days / 365.25
    if days >= 730:
        return -15, f"{label} since {date_text} ({years:.1f} years)", True
    if days >= 180:
        return -8, f"{label} since {date_text} ({days} days)", True
    if days >= 30:
        return 12, f"{label} only {days} days ago ({date_text}), young presence", False
    return 28, f"{label} only {days} days ago ({date_text}), brand new presence", False


def check_rdap(domain: str, fetcher, timeout: float):
    if domain.endswith(".uk"):
        url = f"https://rdap.nominet.uk/uk/domain/{domain}"
        source = "RDAP Nominet"
    else:
        url = f"https://rdap.org/domain/{domain}"
        source = "RDAP rdap.org"
    try:
        status, text, _ = fetcher(url, timeout)
    except Exception as exc:
        return [_ev(0, f"domain registration check failed ({exc}), treated as unknown", source)]
    if status == 404:
        return [_ev(35, f"domain {domain} has no registration record", source)]
    if status != 200:
        return [_ev(0, f"domain registration check returned HTTP {status}, treated as unknown", source)]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [_ev(0, "domain registration response unparsable, treated as unknown", source)]
    for event in data.get("events", []):
        if event.get("eventAction") in ("registration", "registered"):
            days, date_text = _age_days(event.get("eventDate", ""))
            points, line, signal = _age_evidence(f"domain {domain} registered", days, date_text, source)
            return [_ev(points, line, source, signal, "domain-registration")]
    return [_ev(0, "domain registration date not in RDAP record, treated as unknown", source)]

def doh_query(name: str, record_type: str, fetcher, timeout: float):
    """DNS over HTTPS. Returns (status_code, [answer data]) or None."""
    query = urllib.parse.urlencode({"name": name, "type": record_type})
    for base in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
        try:
            status, text, _ = fetcher(f"{base}?{query}", timeout,
                                      {"Accept": "application/dns-json"})
            if status != 200:
                continue
            data = json.loads(text)
            answers = [a.get("data", "") for a in data.get("Answer", [])
                       if str(a.get("type")) in (record_type, {"MX": "15", "TXT": "16", "A": "1"}.get(record_type, ""))]
            return data.get("Status", 0), answers, base.split("/")[2]
        except Exception:
            continue
    return None


def _spf_broad_mechanism(record: str):
    """Name of a broad authorising mechanism in an SPF record, or None.

    ip4:0.0.0.0/0, any ip4 range wider than /16, and any ip6 range
    wider than /32 authorise a huge slice of the internet however
    the record ends, and an
    exists: mechanism authorises by a DNS lookup the checker cannot
    judge, commonly a wildcard. Either one makes the policy prove
    nothing, even with a hard -all after it.
    """
    for token in record.split()[1:]:
        qualifier = token[0] if token[:1] in "+-~?" else "+"
        mechanism = token[1:] if token[:1] in "+-~?" else token
        if qualifier != "+":
            continue
        if mechanism.startswith("exists:"):
            return "exists: mechanism"
        for family, min_prefix in (("ip4:", 16), ("ip6:", 32)):
            if mechanism.startswith(family):
                network = mechanism[len(family):]
                if "/" in network:
                    try:
                        prefix = int(network.rsplit("/", 1)[1])
                    except ValueError:
                        continue
                    if prefix < min_prefix:
                        return f"{family}{network} broad range"
    return None


def _spf_delegated_mechanism(record: str):
    """Name of a positive include/a/mx mechanism, or None.

    Those mechanisms delegate the authorised-sender decision to
    another DNS answer this checker does not expand or judge, so
    they are weak evidence only, even beside a hard -all.
    """
    for token in record.split()[1:]:
        qualifier = token[0] if token[:1] in "+-~?" else "+"
        mechanism = token[1:] if token[:1] in "+-~?" else token
        if qualifier != "+":
            continue
        if mechanism.startswith("include:"):
            return "include:"
        if mechanism == "a" or mechanism.startswith(("a:", "a/")):
            return "a"
        if mechanism == "mx" or mechanism.startswith(("mx:", "mx/")):
            return "mx"
    return None


def _spf_policy(txts):
    """(points, line, is_signal) for the SPF records found, or None.

    A record ending +all authorises every sender on the internet, so
    it proves nothing and scores zero. So does a record with a broad
    authorising mechanism such as ip4:0.0.0.0/0, an ip4 range wider
    than /16, an ip6 range wider than /32, or exists:, whatever
    follows it. Positive include:, a and mx mechanisms delegate the
    decision to DNS answers not expanded here, so they are weak
    only. Only a hard -all without broad or delegated mechanisms
    (or a redirect, judged by its target, unknown here) is strong.
    """
    records = [t.replace('"', "").strip() for t in txts
               if t.replace('"', "").strip().lower().startswith("v=spf1")]
    if not records:
        return None
    if len(records) > 1:
        return 0, "multiple SPF records published, invalid, treated as no policy", False
    record = records[0].lower()
    broad = _spf_broad_mechanism(record)
    if broad:
        return 0, (f"SPF record authorises {broad}, it proves nothing "
                   "about who may send"), False
    if re.search(r"(^|\s)\+all(\s|$)", record) or re.search(r"(^|\s)all(\s|$)", record):
        return 0, "SPF record ends +all, it authorises any sender and proves nothing", False
    delegated = _spf_delegated_mechanism(record)
    if delegated:
        return -3, (f"SPF policy delegates authorised senders through "
                    f"{delegated}, strength not expanded or judged here, weak"), False
    if re.search(r"(^|\s)-all(\s|$)", record):
        return -5, "SPF policy published with hard -all", True
    if re.search(r"(^|\s)~all(\s|$)", record):
        return -3, "SPF policy published with softfail ~all, weak", False
    if "redirect=" in record:
        return -3, "SPF policy redirects to another domain, strength not judged here", False
    return 0, "SPF record published with no all mechanism, neutral, proves nothing", False


def _dmarc_policy(txts):
    """(points, line, is_signal) for the DMARC records found, or None.

    p=none is monitoring only: receivers are told to do nothing with
    failing mail, so it proves nothing and scores zero. Quarantine
    and reject are enforcement and count, scaled by pct coverage.
    A weaker subdomain policy (sp=) reduces the result: sp=none
    leaves every subdomain unprotected, so enforcement at the
    organisational domain alone is weak evidence, not a signal.
    """
    records = [t.replace('"', "").strip() for t in txts
               if t.replace('"', "").strip().lower().startswith("v=dmarc1")]
    if not records:
        return None
    tags = {}
    for part in records[0].split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            tags[key.strip().lower()] = value.strip().lower()
    policy = tags.get("p", "")
    try:
        pct = int(tags.get("pct", "100"))
    except ValueError:
        pct = 100
    if policy == "none" or not policy:
        return 0, "DMARC policy is p=none, monitoring only, proves nothing", False
    if policy not in ("quarantine", "reject"):
        return 0, f"DMARC policy value {policy!r} not recognised, treated as no policy", False
    if pct <= 0:
        return 0, f"DMARC p={policy} applies to 0% of mail, proves nothing", False
    if pct < 100:
        return -3, f"DMARC p={policy} applies to only {pct}% of mail, partial", False
    subdomain = tags.get("sp", "")
    if subdomain == "none":
        return -3, (f"DMARC p={policy} but sp=none leaves subdomains "
                    "unprotected, reduced to weak"), False
    points = -8 if policy == "reject" else -6
    if subdomain == "quarantine" and policy == "reject":
        points = -6
        return points, ("DMARC enforcement policy published (p=reject, "
                        "subdomains only sp=quarantine, reduced)"), True
    return points, f"DMARC enforcement policy published (p={policy})", True


def check_dns(domain: str, fetcher, timeout: float):
    """MX, SPF and DMARC are ONE signal family: dns-mail.

    All three records are published by whoever controls the domain's
    DNS, so counting them as three independent signals triple-counts
    a single fact. The family counts once however many records pass.
    """
    out = []
    result = doh_query(domain, "MX", fetcher, timeout)
    if result is None:
        out.append(_ev(0, "mail DNS check failed on both resolvers, treated as unknown",
                       "DNS over HTTPS"))
    else:
        status, mx, resolver = result
        source = f"DNS over HTTPS ({resolver})"
        cleaned = [re.sub(r"^\d+\s+", "", m).strip().rstrip(".") for m in mx]
        if status == 3:
            out.append(_ev(35, f"domain {domain} does not resolve (NXDOMAIN)", source))
        elif cleaned == [""] or cleaned == ["."] or (mx and all(m.strip().endswith(" .") or m.strip() == "0 ." for m in mx)):
            out.append(_ev(30, f"domain {domain} publishes null MX, it accepts no mail", source))
        elif cleaned:
            out.append(_ev(-12, f"domain {domain} has live MX records ({cleaned[0]})",
                           source, True, "dns-mail"))
        else:
            out.append(_ev(25, f"domain {domain} has no MX records, mail to it cannot be delivered", source))
    for label, names, parser in (
            ("SPF", [domain], _spf_policy),
            ("DMARC", [f"_dmarc.{domain}"] +
             ([f"_dmarc.{registrable(domain)}"] if registrable(domain) != domain else []),
             _dmarc_policy)):
        judged = None
        resolver = None
        failed = False
        for name in names:
            result = doh_query(name, "TXT", fetcher, timeout)
            if result is None:
                failed = True
                continue
            _, txts, resolver = result
            judged = parser(txts)
            if judged is not None:
                break
        source = f"DNS over HTTPS ({resolver})" if resolver else "DNS over HTTPS"
        if judged is not None:
            points, line, signal = judged
            out.append(_ev(points, line, source, signal, "dns-mail" if signal else None))
        elif failed and resolver is None:
            out.append(_ev(0, f"{label} check failed, treated as unknown", "DNS over HTTPS"))
        else:
            out.append(_ev(4, f"no {label} policy published for {domain}", source))
    return out

def _phone_nsn(digits: str) -> str:
    """National significant number: strip UK country code or trunk 0."""
    if digits.startswith("44") and len(digits) == 12:
        return digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        return digits[1:]
    return digits


def _phone_on_page(phone: str, plain_text: str) -> bool:
    """True when the lead phone number is published in the page text.

    Page numbers are extracted as phone-shaped tokens first, so a
    match cannot be assembled accidentally across unrelated digit
    runs. UK numbers compare by national significant number, so
    07123 456789, +44 7123 456789 and 00447123456789 all match.
    """
    lead_digits = re.sub(r"\D", "", phone or "")
    if len(lead_digits) < 10:
        return False
    lead_nsn = _phone_nsn(lead_digits)
    for token in re.findall(r"\+?\d[\d\s().-]{7,}\d", plain_text):
        digits = re.sub(r"\D", "", token)
        if digits.startswith("00"):
            digits = digits[2:]
        if len(digits) >= 10 and _phone_nsn(digits) == lead_nsn:
            return True
    return False


def check_website(lead: dict, website: str, fetcher, timeout: float,
                  resolver=None):
    url = website if "://" in website else "https://" + website
    ok, reason = validate_public_url(url, resolver)
    if not ok:
        if reason.startswith("unknown:"):
            # Resolution failure is unknown evidence, zero points,
            # never evidence against the lead.
            return [_ev(0, f"website host check {reason}, treated as unknown",
                        "website fetch SSRF guard")]
        # A lead pointing the checker at a private, loopback or
        # link-local address, a non-http scheme or an odd port is
        # either an SSRF attempt or a broken submission. Either way
        # nothing is fetched and it counts against the lead.
        return [_ev(30, f"website URL blocked by SSRF guard ({reason}), not fetched",
                    "website fetch SSRF guard")]
    try:
        status, text, final_url = fetcher(url, timeout)
    except Exception as exc:
        return [_ev(0, f"website fetch failed ({type(exc).__name__}), treated as unknown",
                    "website fetch")]
    if final_url and final_url != url:
        ok, reason = validate_public_url(final_url, resolver)
        if not ok:
            points = 0 if reason.startswith("unknown:") else 30
            return [_ev(points, f"website redirected to a URL blocked by SSRF guard "
                                f"({reason}), content discarded",
                        "website fetch SSRF guard")]
    if status >= 500:
        return [_ev(0, f"website returned HTTP {status}, treated as unknown", "website fetch")]
    if status >= 400:
        return [_ev(25, f"website returned HTTP {status}, supplied site may not exist",
                    "website fetch")]
    plain = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.S | re.I)
    plain = re.sub(r"<[^>]+>", " ", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    lower = plain.lower()
    out = []
    parked = [p for p in PARKED_PHRASES if p in lower]
    if parked and len(plain) < 2500:
        out.append(_ev(30, f"website looks parked or placeholder ({parked[0]})", "website fetch"))
        return out
    business = str(lead.get("business") or "")
    words = [w for w in re.sub(r"[^a-z0-9 ]", " ", business.lower()).split()
             if len(w) >= 4 and w not in ("limited", "group", "holdings")]
    matched = [w for w in words if w in lower]
    phone_match = _phone_on_page(str(lead.get("phone") or ""), plain)
    location = str(lead.get("location") or "")
    loc_match = bool(location) and location.lower() in lower
    if matched and (phone_match or loc_match or len(matched) >= 2):
        detail = []
        if matched:
            detail.append("business name on page")
        if phone_match:
            detail.append("phone number on page")
        if loc_match:
            detail.append("location on page")
        # Consistency only, never sender-binding. Name, town and the
        # published phone number are all public copy: an impersonator
        # copies the real business number off its own website into
        # the form and matches perfectly. Binding requires proof the
        # sender controls something, not proof they can read a page.
        out.append(_ev(-18, "website content matches the lead (" + ", ".join(detail) + ")"
                       + ("; phone match is consistency only, a copied public "
                          "number does not bind the sender" if phone_match else ""),
                       "website fetch", True, "website-content", False))
    elif matched:
        out.append(_ev(-8, "website mentions the business name", "website fetch",
                       True, "website-content"))
    elif len(plain) > 400:
        out.append(_ev(12, "website is live but does not mention the claimed business",
                       "website fetch"))
    else:
        out.append(_ev(10, "website is live but nearly empty, no business content to match",
                       "website fetch"))
    return out


def check_crtsh(domain: str, fetcher, timeout: float):
    # Single attempt, short timeout: crt.sh is slow and flaky, and
    # certificate age is supporting evidence, never decisive.
    url = "https://crt.sh/?" + urllib.parse.urlencode({"q": f"%.{domain}", "output": "json"})
    try:
        status, text, _ = fetcher(url, timeout)
        if status != 200:
            raise ValueError(f"HTTP {status}")
        rows = json.loads(text)
    except Exception as exc:
        return [_ev(0, f"certificate history check failed ({exc}), treated as unknown",
                    "crt.sh")]
    dates = sorted(r.get("not_before", "") for r in rows if r.get("not_before"))
    if not dates:
        return [_ev(8, "no TLS certificates ever issued for this domain in public logs",
                    "crt.sh")]
    days, date_text = _age_days(dates[0].replace(" ", "T"))
    points, line, signal = _age_evidence("first TLS certificate", days, date_text, "crt.sh")
    return [_ev(max(points, -10) if points < 0 else points, line, "crt.sh",
                signal, "certificate-history")]


def check_wayback(domain: str, fetcher, timeout: float):
    # Single attempt, short timeout, same reasoning as crt.sh.
    query = urllib.parse.urlencode(
        {"url": domain, "output": "json", "limit": "1", "from": "1996", "fl": "timestamp"})
    url = f"https://web.archive.org/cdx/search/cdx?{query}"
    try:
        status, text, _ = fetcher(url, timeout)
        if status != 200:
            raise ValueError(f"HTTP {status}")
        rows = json.loads(text)
    except Exception as exc:
        return [_ev(0, f"archive history check failed ({exc}), treated as unknown",
                    "Wayback CDX")]
    stamps = [r[0] for r in rows[1:] if r and r[0].isdigit()] if len(rows) > 1 else []
    if not stamps:
        return [_ev(8, "no archived captures of this domain, no web history", "Wayback CDX")]
    stamp = stamps[0]
    iso = f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}T00:00:00+00:00"
    days, date_text = _age_days(iso)
    points, line, signal = _age_evidence("first archived capture", days, date_text, "Wayback CDX")
    return [_ev(max(points, -10) if points < 0 else points, line, "Wayback CDX",
                signal, "archive-history")]

def check_companies_house(business: str, fetcher, timeout: float):
    key = os.environ.get("COMPANIES_HOUSE_API_KEY", "").strip()
    if not key or not business:
        return []
    url = "https://api.company-information.service.gov.uk/search/companies?" + \
        urllib.parse.urlencode({"q": business, "items_per_page": "5"})
    auth = base64.b64encode(f"{key}:".encode()).decode()
    try:
        status, text, _ = fetcher(url, timeout, {"Authorization": f"Basic {auth}"})
        if status != 200:
            raise ValueError(f"HTTP {status}")
        items = json.loads(text).get("items", [])
    except Exception as exc:
        return [_ev(0, f"Companies House check failed ({type(exc).__name__}), treated as unknown",
                    "Companies House")]
    wanted = re.sub(r"[^a-z0-9]", "", business.lower())
    for item in items:
        title = re.sub(r"[^a-z0-9]", "", str(item.get("title", "")).lower())
        if title and (title in wanted or wanted in title):
            status_text = str(item.get("company_status", "")).lower()
            created = str(item.get("date_of_creation", ""))
            if status_text == "active":
                return [_ev(-15, f"Companies House lists {item.get('title')} as active"
                            + (f" since {created}" if created else ""),
                            "Companies House", True, "companies-house")]
            return [_ev(20, f"Companies House lists {item.get('title')} as {status_text or 'not active'}",
                        "Companies House")]
    return [_ev(6, "no close Companies House match for the claimed business name",
                "Companies House")]


def run_live_checks(lead: dict, domain: str, fetcher, timeout: float,
                    budget: float = LIVE_BUDGET_MAX, resolver=None):
    """All live checks in parallel inside one total time budget.

    The budget is capped at LIVE_BUDGET_MAX (12s) however it is set.
    Every fetch is given at most the time left in the budget and at
    most its per-check cap, so no check, and no sequence of checks,
    can run past the deadline. Checks still unfinished at the
    deadline are recorded unknown at zero points.
    """
    budget = max(0.0, min(float(budget), LIVE_BUDGET_MAX))
    deadline = time.monotonic() + budget

    def bounded_fetcher(url, req_timeout=6.0, headers=None):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("live check budget exhausted")
        return fetcher(url, min(req_timeout, remaining), headers)

    def capped(name):
        return min(timeout, CHECK_TIMEOUT_CAPS[name], budget)

    jobs = []
    if domain:
        jobs += [lambda: check_rdap(domain, bounded_fetcher, capped("rdap")),
                 lambda: check_dns(domain, bounded_fetcher, capped("dns_query")),
                 lambda: check_crtsh(domain, bounded_fetcher, capped("crtsh")),
                 lambda: check_wayback(domain, bounded_fetcher, capped("wayback"))]
    website = str(lead.get("website") or "").strip()
    if website:
        jobs.append(lambda: check_website(lead, website, bounded_fetcher, capped("website"), resolver))
    elif domain:
        jobs.append(lambda: check_website(lead, f"https://{domain}", bounded_fetcher, capped("website"), resolver))
    if lead.get("business"):
        jobs.append(lambda: check_companies_house(str(lead["business"]),
                                                  bounded_fetcher, capped("companies_house")))
    results = []
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=8)
    try:
        futures = [pool.submit(job) for job in jobs]
        for future in futures:
            remaining = deadline - time.monotonic()
            try:
                results.extend(future.result(timeout=max(remaining, 0.0)))
            except concurrent.futures.TimeoutError:
                results.append(_ev(0, f"live check did not finish inside the "
                                      f"{budget:g}s total live budget, treated as unknown",
                                   "live checks"))
            except Exception as exc:
                results.append(_ev(0, f"live check failed ({type(exc).__name__}), treated as unknown",
                                   "live checks"))
    finally:
        # Do not wait for stragglers: their fetches were bounded by
        # the same deadline, so they end on their own shortly after.
        pool.shutdown(wait=False, cancel_futures=True)
    return results

# ------------------------------------------------------------- headers

def _addr_domain(value: str) -> str:
    match = re.search(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", value or "")
    return match.group(1).lower() if match else ""


def parse_eml(raw: bytes) -> dict:
    """Parse a .eml message into a lead dict plus header evidence data."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try:
                    body += part.get_content()
                except Exception:
                    payload = part.get_payload(decode=True) or b""
                    body += payload.decode("utf-8", errors="replace")
    else:
        try:
            body = msg.get_content()
        except Exception:
            payload = msg.get_payload(decode=True) or b""
            body = payload.decode("utf-8", errors="replace")
    from_header = str(msg.get("From", ""))
    name_match = re.match(r'\s*"?([^"<]+?)"?\s*<', from_header)
    lead = {
        "name": name_match.group(1).strip() if name_match else "",
        "email": (re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", from_header) or [""])[0]
                 if "@" in from_header else "",
        "message": body.strip(),
        "channel": "email",
        "_headers": {
            "from": from_header,
            "reply_to": str(msg.get("Reply-To", "")),
            "return_path": str(msg.get("Return-Path", "")),
            # Ordered list, topmost first: only the first header can
            # be the receiving server's own. Lower ones may have been
            # planted by the sender before submission.
            "authentication_results": [
                str(v) for v in msg.get_all("Authentication-Results", [])],
        },
    }
    return lead


TRUSTED_AUTHSERV_ENV = "LEAD_GATE_TRUSTED_AUTHSERV_IDS"


def _trusted_authserv_set(configured=None) -> set:
    """Operator-configured authserv-ids whose headers may bind.

    From the explicit argument (CLI --trusted-authserv-id) or the
    LEAD_GATE_TRUSTED_AUTHSERV_IDS environment variable, comma
    separated. Never from lead data: a submitter naming their own
    header trusted would defeat the check. Empty means no header
    binds, which is the safe default until the operator configures
    their receiving server, for example mx.google.com.
    """
    values = []
    if configured:
        if isinstance(configured, str):
            values = configured.split(",")
        else:
            for item in configured:
                values.extend(str(item).split(","))
    elif os.environ.get(TRUSTED_AUTHSERV_ENV):
        values = os.environ[TRUSTED_AUTHSERV_ENV].split(",")
    return {v.strip().lower().rstrip(".") for v in values if v.strip()}


def _authserv_id(header: str) -> str:
    """First token of an Authentication-Results header, lowercased."""
    without_comments = re.sub(r"\([^)]*\)", " ", header or "")
    first = without_comments.split(";", 1)[0].strip()
    tokens = first.split()
    return tokens[0].strip('\"').lower().rstrip(".") if tokens else ""


def header_evidence(lead: dict, trusted_authserv_ids=None):
    """SPF/DKIM/DMARC alignment and address consistency from .eml headers.

    An aligned DMARC pass binds the sender only when it comes from
    an Authentication-Results header whose authserv-id the operator
    configured as trusted, and only the topmost such header is
    considered: lower headers may have been planted by the sender.
    A supplied header from any other origin is labelled unverified
    origin and scores zero, pass or fail, because a forged header
    can claim either. The operator must supply the .eml from their
    own mailbox and configure their receiving server's authserv-id;
    a .eml handed over by the lead proves nothing either way.
    """
    headers = lead.get("_headers") or {}
    if not headers:
        return []
    out = []
    from_domain = _addr_domain(headers.get("from", ""))
    reply_domain = _addr_domain(headers.get("reply_to", ""))
    return_domain = _addr_domain(headers.get("return_path", ""))
    raw_auth = headers.get("authentication_results") or []
    if isinstance(raw_auth, str):
        auth_headers = [line for line in raw_auth.splitlines() if line.strip()]
    else:
        auth_headers = [str(v) for v in raw_auth if str(v).strip()]
    if auth_headers:
        top = auth_headers[0]
        authserv = _authserv_id(top)
        trusted = _trusted_authserv_set(trusted_authserv_ids)
        if len(auth_headers) > 1:
            out.append(_ev(0, f"{len(auth_headers) - 1} additional "
                              "Authentication-Results header(s) ignored: only the "
                              "topmost can be the receiving server's own",
                           "email headers"))
        if authserv not in trusted:
            label = authserv or "(no authserv-id)"
            if trusted:
                detail = f"authserv-id {label} is not operator-trusted"
            else:
                detail = ("no trusted authserv-id configured by the operator "
                          "(--trusted-authserv-id or "
                          f"{TRUSTED_AUTHSERV_ENV})")
            out.append(_ev(0, "Authentication-Results header is unverified origin: "
                              f"{detail}. Its pass or fail claims score zero and "
                              "cannot bind the sender",
                           "Authentication-Results header"))
        else:
            auth = top.lower()
            header_from = ""
            match_from = re.search(r"header\.from=([\w-]+(?:\.[\w-]+)+)", auth)
            if match_from:
                header_from = match_from.group(1)
            for mechanism, pass_points, fail_points in (
                    ("dmarc", -15, 25), ("dkim", -8, 12), ("spf", -8, 15)):
                match = re.search(rf"\b{mechanism}=(pass|fail|softfail|neutral|none)\b", auth)
                if not match:
                    continue
                result = match.group(1)
                if result == "pass":
                    if mechanism == "dmarc":
                        aligned = bool(from_domain and header_from
                                       and registrable(header_from) == registrable(from_domain))
                        if aligned:
                            out.append(_ev(pass_points,
                                           "email authentication DMARC pass aligned with From "
                                           f"domain, trusted authserv-id {authserv}; "
                                           "sender bound to domain",
                                           "Authentication-Results header", True,
                                           "email-authentication", True))
                        else:
                            out.append(_ev(-8,
                                           "email authentication DMARC pass but alignment with "
                                           "the From domain not shown in headers, not counted "
                                           "as sender-binding",
                                           "Authentication-Results header"))
                    else:
                        out.append(_ev(pass_points,
                                       f"email authentication {mechanism.upper()} pass "
                                       f"(trusted authserv-id {authserv})",
                                       "Authentication-Results header"))
                elif result in ("fail", "softfail"):
                    out.append(_ev(fail_points,
                                   f"email authentication {mechanism.upper()} {result} "
                                   f"(trusted authserv-id {authserv}), sender may be spoofed",
                                   "Authentication-Results header"))
    else:
        out.append(_ev(0, "no Authentication-Results header supplied, sender authentication unknown",
                       "email headers"))
    if reply_domain and from_domain and registrable(reply_domain) != registrable(from_domain) \
            and reply_domain not in FREE_MAIL_DOMAINS:
        out.append(_ev(20, f"Reply-To domain {reply_domain} differs from From domain {from_domain}, replies diverted elsewhere",
                       "email headers"))
    elif reply_domain in FREE_MAIL_DOMAINS and from_domain not in FREE_MAIL_DOMAINS:
        out.append(_ev(18, f"Reply-To is a free mailbox ({reply_domain}) while From claims {from_domain}",
                       "email headers"))
    if return_domain and from_domain and registrable(return_domain) != registrable(from_domain):
        out.append(_ev(8, f"Return-Path domain {return_domain} differs from From domain {from_domain} (common with mailing services, weak alone)",
                       "email headers"))
    return out

# -------------------------------------------------------------- scoring

def _normalise_evidence(item) -> Evidence:
    """Accept Evidence or a legacy (points, line, source, signal) tuple.

    Legacy tuples (calibration fixtures) get their family inferred
    from the source. Binding is never inferred from a bare tuple:
    a website phone match is consistency only, and a DMARC line
    binds only as an explicit Evidence item from header_evidence
    after the trusted authserv-id check.
    """
    if isinstance(item, Evidence):
        return item
    points, line, source = item[0], item[1], item[2]
    signal = bool(item[3]) if len(item) > 3 else False
    family = item[4] if len(item) > 4 else None
    binding = bool(item[5]) if len(item) > 5 else False
    if signal and not family:
        src = source.lower()
        if "rdap" in src:
            family = "domain-registration"
        elif "dns" in src:
            family = "dns-mail"
        elif "website" in src:
            family = "website-content"
        elif "crt.sh" in src:
            family = "certificate-history"
        elif "wayback" in src:
            family = "archive-history"
        elif "companies house" in src:
            family = "companies-house"
        elif "authentication" in src:
            family = "email-authentication"
        else:
            family = src or "live"
    return Evidence(points, line, source, signal, family, binding)


def _operator_flag(lead: dict, field: str) -> bool:
    """Operator-set boolean flag. Only an explicit true counts.

    These fields are trust assertions set by the operator after a
    human check, never accepted from the lead itself; the webhook
    example strips them from untrusted submissions.
    """
    value = lead.get(field)
    if value is True:
        return True
    return isinstance(value, str) and value.strip().lower() in ("true", "yes", "1")


def _callback_verified(lead: dict) -> bool:
    """Operator-set flag: a human called a number taken from the
    business's own listing, not the lead-supplied number, and reached
    the claimed buyer."""
    return _operator_flag(lead, "callback_verified")


def _verification_code_returned(lead: dict) -> bool:
    """Operator-set flag: the buyer returned a one-time verification code.

    The operator sends a code to an address or number taken from the
    business's own public listing, not from the lead, and sets this
    only when the correct code comes back. Possession of the code
    proves control of that channel, which a copied public phone
    number in a form does not.
    """
    return _operator_flag(lead, "verification_code_returned")


def _phone_key(phone) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if digits.startswith("00"):
        digits = digits[2:]
    return _phone_nsn(digits) if len(digits) >= 10 else ""


def _exact_operator_verified_contact(lead: dict, row: dict) -> bool:
    """Exact email and phone match to an operator-verified history contact.

    The history row must carry an explicit operator-verified-contact
    marker, and both contact details must match exactly after
    normalisation. A typed business name, domain or email alone is
    public copy an impersonator can repeat, so it never qualifies.
    """
    if not any(_operator_flag(row, field) for field in
               ("operator_verified_contact", "contact_verified",
                "verified_contact")):
        return False
    lead_email = str(lead.get("email") or "").strip().lower()
    row_email = str(row.get("email") or "").strip().lower()
    lead_phone = _phone_key(lead.get("phone"))
    row_phone = _phone_key(row.get("phone"))
    return bool(lead_email and lead_email == row_email
                and lead_phone and lead_phone == row_phone)


def _agreement_context(lead: dict, history: list,
                       sender_bound: bool = False):
    """(exempt, unverified_history_match) for agreement money context.

    Message text claiming "as agreed" or "contract signed" earns no
    exemption. The operator setting agreement_signed on the current
    lead record exempts. A history entry carrying agreement_signed
    exempts only when this sender is already sender-bound, or the
    lead exactly matches an operator-verified contact in that entry
    (exact email and phone, explicit verified-contact marker). A
    typed business name, email domain or email address matching
    history alone is unverified: an impersonator can copy all three
    from a public listing, so money signals still score and the
    match is labelled unverified.
    """
    if _operator_flag(lead, "agreement_signed"):
        return True, False
    lead_email = str(lead.get("email") or "").strip().lower()
    lead_domain = domain_of(lead_email) if lead_email else ""
    lead_business = re.sub(r"[^a-z0-9]", "", str(lead.get("business") or "").lower())
    unverified = False
    for row in history or []:
        if not isinstance(row, dict) or not _operator_flag(row, "agreement_signed"):
            continue
        row_email = str(row.get("email") or "").strip().lower()
        row_business = re.sub(r"[^a-z0-9]", "", str(row.get("business") or "").lower())
        typed_match = bool(
            (lead_email and row_email == lead_email)
            or (lead_domain and row_email
                and domain_of(row_email) == lead_domain
                and lead_domain not in FREE_MAIL_DOMAINS
                and lead_domain not in DISPOSABLE_DOMAINS)
            or (lead_business and row_business
                and lead_business == row_business))
        if not typed_match:
            continue
        if sender_bound or _exact_operator_verified_contact(lead, row):
            return True, False
        unverified = True
    return False, unverified

def check_lead(lead: dict, history: list | None = None, offline: bool = False,
               fetcher=None, timeout: float = 6.0, simulated_live=None,
               live_budget: float = LIVE_BUDGET_MAX,
               trusted_authserv_ids=None, resolver=None) -> dict:
    """Score one lead. Live checks run unless offline=True.

    Genuine requires at least two independent live signal families
    and at least one sender-binding signal: aligned DMARC pass from
    an operator-trusted authserv-id, operator-set callback_verified,
    or operator-set verification_code_returned. A phone number
    matching the business website is consistency only, never
    binding. simulated_live is for calibration tests only: evidence
    tuples standing in for network results. The CLI never sets it.
    live_budget caps all live checks together, 12s maximum.
    trusted_authserv_ids is operator configuration, never lead data.
    resolver is injectable for tests of the SSRF guard.
    """
    history = history or []
    fetcher = fetcher or default_fetcher
    evidence = []
    live_signals = []
    signal_families = set()
    binding_signals = []

    def add(points, line, source="lead content", signal=False,
            family=None, binding=False):
        entry = {"points": points, "evidence": line, "source": source}
        if family:
            entry["family"] = family
        if binding:
            entry["sender_binding"] = True
        evidence.append(entry)
        if signal:
            live_signals.append(line)
            if family:
                signal_families.add(family)
        if binding:
            binding_signals.append(line)

    def add_evidence(item):
        ev = _normalise_evidence(item)
        add(ev.points, ev.line, ev.source, ev.signal, ev.family, ev.binding)

    message = str(lead.get("message") or "")
    lower = message.lower()
    email_addr = str(lead.get("email") or "").strip().lower()
    website = str(lead.get("website") or "").strip()
    business = str(lead.get("business") or "").strip()
    role = str(lead.get("role") or "").strip().lower()
    email_domain = domain_of(email_addr) if email_addr else ""
    site_domain = domain_of(website) if website else ""
    domain = site_domain or (email_domain if email_domain not in FREE_MAIL_DOMAINS
                             and email_domain not in DISPOSABLE_DOMAINS else "")
    sole_trader = bool(lead.get("sole_trader")) or bool(re.search(
        r"\b(sole trader|my shop|my clinic|my salon|i run|from home|self[- ]employed)\b", lower))
    group_context = bool(lead.get("group_domain")) or "group" in business.lower() \
        or "part of" in lower

    # contact shape
    if email_addr and not EMAIL_RE.match(email_addr):
        add(25, "email address format is invalid")
    if email_domain in DISPOSABLE_DOMAINS:
        add(45, f"email uses disposable domain {email_domain} "
                f"(bundled list of {len(DISPOSABLE_DOMAINS):,} known disposable domains)",
            "disposable domain dataset")
    elif email_domain in FREE_MAIL_DOMAINS:
        if sole_trader:
            add(3, "free mailbox, consistent with a sole trader")
        elif any(w in role for w in SENIOR_ROLE_WORDS):
            add(15, "senior role claimed but contact email is a free mailbox, not a company domain")
        else:
            add(5, "contact email is a free mailbox, not a company domain")
    elif email_domain:
        add(-8, f"contact email is on a company domain ({email_domain})")

    mismatch = bool(email_domain and site_domain
                    and registrable(email_domain) != registrable(site_domain))
    if mismatch:
        if group_context or lead.get("group_domain") in (email_domain, site_domain):
            add(4, f"email domain {email_domain} differs from website domain {site_domain}, "
                   "consistent with a group or sister-company domain, verify on call")
            mismatch = False
        else:
            add(15, f"email domain {email_domain} does not match website domain {site_domain}")
    match = business_domain_match(business, site_domain or email_domain)
    if match is True:
        add(-8, "business name matches the domain stem")
    elif match is False and business:
        add(8, "business name does not resemble the email or website domain")

    phone_ok, phone_line = phone_plausible(str(lead.get("phone") or ""))
    if phone_ok is True:
        add(-5, phone_line)
    elif phone_ok is False:
        add(15, phone_line)
    if website:
        add(-3, "website supplied for checking")
    else:
        add(8, "no website supplied, business cannot be checked from the lead alone")
    profiles = lead.get("social_profiles") or []
    if profiles:
        add(-6, f"{len(profiles)} public profile link(s) supplied")

    # message structure, ESL-safe
    hits = [p for p in TEMPLATE_PHRASES if p in lower]
    if len(hits) >= 3:
        add(25, f"message contains {len(hits)} mass-template phrases: " + "; ".join(hits[:4]))
    elif len(hits) == 2:
        add(12, "message contains 2 mass-template phrases: " + "; ".join(hits))
    elif len(hits) == 1:
        add(4, f"message contains a template phrase: {hits[0]}")
    esl_hits = [p for p in ESL_POLITE_PHRASES if p in lower]
    if esl_hits:
        add(0, "polite or ESL phrasing present, not scored: writing background is not fraud evidence")
    specific = bool(re.search(
        r"\b(checkout|booking|orders?|customers?|patients?|enquiries|listing|"
        r"website|shop|clinic|salon|practice|firm|store|menu|stock)\b", lower))
    if message and len(message.split()) < 25 and not specific:
        add(8, "message is very short and names no specific need")
    elif specific and len(message.split()) >= 15:
        add(-5, "message names a specific business need")
    this_hash = message_hash(message) if message else ""
    best_sim, best_label = 0.0, ""
    for row in history:
        other = str(row.get("message") or "")
        if not other:
            continue
        if this_hash and message_hash(other) == this_hash:
            best_sim, best_label = 1.0, str(row.get("label") or row.get("business") or "history entry")
            break
        sim = similarity(message, other)
        if sim > best_sim:
            best_sim, best_label = sim, str(row.get("label") or row.get("business") or "history entry")
    if best_sim >= 0.85:
        add(50, f"message is a near-exact template duplicate of a previous lead ({best_label}, similarity {best_sim:.2f})",
            "history duplicate check")
    elif best_sim >= 0.55:
        add(30, f"message closely matches a previous lead template ({best_label}, similarity {best_sim:.2f})",
            "history duplicate check")
    elif history and message:
        add(-5, "message does not match any previous lead template in history",
            "history duplicate check")

    # money, context-aware. Agreement context is operator or
    # history evidence only; agreement wording inside the message
    # itself is a claim by the sender and earns no exemption.
    preliminary_binding = bool(
        _callback_verified(lead) or _verification_code_returned(lead)
        or any(getattr(item, "binding", False)
               or (isinstance(item, tuple) and len(item) > 5 and item[5])
               for item in header_evidence(lead, trusted_authserv_ids))
        or any(getattr(item, "binding", False)
               or (isinstance(item, tuple) and len(item) > 5 and item[5])
               for item in (simulated_live or [])))
    agreement, unverified_agreement = _agreement_context(
        lead, history, sender_bound=preliminary_binding)
    if unverified_agreement:
        add(0, "agreement history match unverified: typed business name, "
               "email or domain matching history alone earns no exemption "
               "from money signals; sender binding or an exact "
               "operator-verified contact match is required")
    elif not agreement and any(p in lower for p in AGREEMENT_CONTEXT):
        add(0, "agreement claimed in message text only, not operator or "
               "history evidence, earns no exemption from money signals")
    checkout = any(p in lower for p in CHECKOUT_CONTEXT)
    budget = parse_money(lead.get("budget")) or parse_money(message)
    if budget is not None:
        if budget >= 10000 and not website and email_domain in FREE_MAIL_DOMAINS | DISPOSABLE_DOMAINS:
            add(20, f"large budget claimed ({budget:,.0f}) with no verifiable business behind it")
        elif budget >= 1000:
            add(-5, f"specific budget stated ({budget:,.0f})")
        if re.search(r"(per month|monthly|/month)", lower) and budget >= 2000 \
                and any(w in lower for w in ("upfront", "in advance", "prompt payment")) \
                and not agreement:
            add(20, "large monthly fee offered with upfront or prompt payment language")
    if lead.get("asks_upfront_payment") or "pay in advance" in lower or "upfront payment" in lower:
        if agreement:
            add(0, "upfront or deposit payment after an operator-recorded agreement, normal commercial practice, not scored")
        else:
            add(25, "lead pushes upfront payment before any scope, call or contract")
    if lead.get("asks_for_bank_details") or re.search(
            r"\b(bank details|sort code|account number|iban|swift)\b", lower):
        if agreement:
            add(0, "bank details after an operator-recorded agreement, normal payment setup, not scored")
        else:
            add(40, "lead asks for bank details at first contact")
    if re.search(r"\b(gift cards?|western union|moneygram)\b", lower):
        add(35, "payment method named is a classic fraud channel")
    if re.search(r"\b(crypto|bitcoin|wire transfer)\b", lower):
        if checkout:
            add(0, "crypto mentioned in a checkout or customer-payment context, legitimate commerce, not scored")
        else:
            add(25, "crypto or wire payment pushed outside any checkout context")
    timeline = str(lead.get("timeline") or "").lower()
    if any(w in lower or w in timeline for w in URGENT_WORDS):
        add(5, "urgency in message or timeline (weak alone, real buyers are often in a hurry)")
    if re.search(r"\b(book a call|happy to talk|call me|meet|visit|come in|see the shop|can talk|talk evenings)\b", lower):
        add(-10, "lead offers a real conversation or meeting")
    if re.search(r"\b(based in|we are in|our shop in|our office in|local|from home in|room from home)\b", lower) \
            or lead.get("location"):
        add(-5, "lead gives a checkable location detail")

    # operator callback: a human dialled a number taken from the
    # business's own listing, not the lead-supplied number, and
    # reached the claimed buyer. Sender-binding, own signal family.
    if _callback_verified(lead):
        add(-15, "operator callback verified: a human called a number "
                 "taken from the business's own listing, not the "
                 "lead-supplied number, and reached the claimed buyer; "
                 "sender bound to business",
            "operator callback", signal=True, family="callback", binding=True)
    if _verification_code_returned(lead):
        add(-15, "operator verification code returned: the buyer proved "
                 "control of a channel taken from the business's own "
                 "public listing; sender bound to business",
            "operator verification code", signal=True,
            family="verification-code", binding=True)

    # headers, then live checks
    for item in header_evidence(lead, trusted_authserv_ids):
        add_evidence(item)
    if simulated_live is not None:
        for item in simulated_live:
            add_evidence(item)
    elif not offline:
        if domain or website:
            for item in run_live_checks(lead, domain, fetcher, timeout,
                                        budget=live_budget, resolver=resolver):
                add_evidence(item)
        else:
            add(0, "no domain or website to verify live, live signals unavailable",
                "live checks")

    score = sum(e["points"] for e in evidence)
    strong = sum(1 for e in evidence if e["points"] >= 25)
    buyer_signals = sum(1 for e in evidence if e["points"] <= -5)
    floors = []
    if mismatch:
        floors.append("email and website domains differ, identity not yet tied together")
    if buyer_signals < 3:
        floors.append(f"only {buyer_signals} positive buyer signal(s), too thin to call genuine")
    if len(message.split()) < 25 and not lead.get("budget") \
            and not lead.get("phone") and not profiles and not specific:
        floors.append("short message with no budget, phone or profile to verify against")
    fraud = (score >= 70 and strong >= 1) or (score >= 55 and strong >= 2)
    if fraud:
        verdict = "fraud-risk"
    elif score >= 25 or floors:
        verdict = "unverified"
        if floors and score < 25:
            for line in floors:
                add(0, "floor: " + line, "verdict floors")
            score = 25
    elif len(signal_families) >= 2 and binding_signals and not offline:
        verdict = "genuine"
    else:
        verdict = "plausible-unverified-live"

    missing = []
    if offline:
        missing.append("live verification not run (--offline): domain age, mail DNS, website content, certificate and archive history all unchecked")
    if len(signal_families) < 2:
        missing.append(f"only {len(signal_families)} independent live signal "
                       f"families ({', '.join(sorted(signal_families)) or 'none'}), "
                       "genuine requires at least 2; MX, SPF and DMARC count as one DNS family")
    if not binding_signals:
        missing.append("no sender-binding signal: nothing ties this sender to the "
                       "business. An established domain in a form proves the business "
                       "exists, not that the sender is them, and a copied public "
                       "phone number binds nobody. Supply the .eml from your own "
                       "mailbox with a trusted authserv-id configured, verify by "
                       "callback to a number taken from the business's own "
                       "listing, not the lead-supplied number, and set "
                       "callback_verified, or send a verification "
                       "code to a channel from the business's own listing and set "
                       "verification_code_returned when it comes back")
    if not website:
        missing.append("no website supplied to match against the claimed business")
    if not lead.get("phone"):
        missing.append("no phone number to cross-check on the website")
    if not history:
        missing.append("no history file, template duplication against past leads unchecked")
    if not (lead.get("_headers") or {}).get("authentication_results"):
        missing.append("no email authentication headers (supply the .eml to check SPF, DKIM, DMARC alignment)")
    unknowns = [e["evidence"] for e in evidence if e["points"] == 0 and "unknown" in e["evidence"]]
    if unknowns:
        missing.append(f"{len(unknowns)} live check(s) returned unknown and scored zero")

    if verdict == "genuine":
        confidence = "high" if len(signal_families) >= 3 else "medium"
        action = ("Proceed as a real buyer. Live evidence backs the business. "
                  "Still confirm scope on a call before contracts or payment details change hands.")
        next_step = "Book the call and confirm scope."
    elif verdict == "plausible-unverified-live":
        confidence = "low" if offline else "medium"
        action = ("Plausible on paper, not live-verified. Do not treat as genuine yet. "
                  "Run live checks or verify manually before pricing.")
        if offline:
            next_step = "Rerun without --offline for live domain, DNS and website checks."
        elif not binding_signals:
            next_step = ("Bind the sender: ask them to email from the company domain "
                         "and check the .eml from your own mailbox with a trusted "
                         "authserv-id, call a number taken from the business's "
                         "own listing, not the lead-supplied number, and set "
                         "callback_verified, or send a verification "
                         "code to a listed channel and set "
                         "verification_code_returned when it returns.")
        else:
            next_step = "Ask for the website or a company-domain email, then rerun live checks."
    elif verdict == "unverified":
        confidence = "medium" if evidence else "low"
        action = ("Verify before investing time: check the website and public listing, "
                  "ask one specific question only a real buyer can answer, offer a call. "
                  "No pricing pack until verified.")
        next_step = "One specific verification question plus a call offer."
    else:
        confidence = "high" if strong >= 2 else "medium"
        action = ("Do not send proposals, pricing packs or bank details. One short "
                  "verification reply at most, or close it. Evidence supports template "
                  "or fraud handling, not an accusation to the sender.")
        next_step = "Close it, or one verification reply with no pricing or bank details."

    return {
        "verdict": verdict,
        "risk_score": score,
        "confidence": confidence,
        "strong_signals": strong,
        "live_verified_signals": live_signals,
        "live_verified_count": len(signal_families),
        "live_signal_families": sorted(signal_families),
        "sender_binding": bool(binding_signals),
        "sender_binding_signals": binding_signals,
        "missing_evidence": missing,
        "next_cheapest_step": next_step,
        "message_hash": this_hash,
        "template_similarity": round(best_sim, 3),
        "evidence": evidence,
        "recommended_action": action,
        "mode": "offline" if offline else "live",
        "version": VERSION,
    }


EXIT_CODES = {"genuine": 0, "plausible-unverified-live": 4,
              "unverified": 2, "fraud-risk": 3}


def _lead_from_csv_row(row: dict) -> dict:
    lead = {k.strip(): (v.strip() if isinstance(v, str) else v)
            for k, v in row.items() if k and v not in (None, "")}
    for flag in ("asks_upfront_payment", "asks_for_bank_details",
                 "agreement_signed", "sole_trader", "callback_verified",
                 "verification_code_returned", "operator_verified_contact",
                 "contact_verified", "verified_contact"):
        if flag in lead:
            lead[flag] = str(lead[flag]).lower() in ("1", "true", "yes", "y")
    if "social_profiles" in lead:
        lead["social_profiles"] = [p.strip() for p in str(lead["social_profiles"]).split(";") if p.strip()]
    return lead


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Score one inbound lead. Live verification on by default.")
    ap.add_argument("--input", help="JSON file with one lead, default stdin")
    ap.add_argument("--eml", help=".eml file: headers and body parsed as the lead")
    ap.add_argument("--batch-csv", help="CSV of leads, one verdict JSON per line out")
    ap.add_argument("--html-report", help="with --batch-csv, also write a standalone HTML report to this path")
    ap.add_argument("--history", help="JSON or JSONL history for template matching")
    ap.add_argument("--offline", action="store_true",
                    help="no network at all; best verdict is plausible-unverified-live")
    ap.add_argument("--online", action="store_true",
                    help="live checks (this is the default, flag kept for clarity)")
    ap.add_argument("--check-web", action="store_true",
                    help="accepted for v1 compatibility; website check is live by default")
    ap.add_argument("--timeout", type=float, default=6.0,
                    help="per-check network timeout ceiling in seconds")
    ap.add_argument("--live-budget", type=float, default=LIVE_BUDGET_MAX,
                    help="total budget for all live checks together, "
                         "seconds, capped at 12")
    ap.add_argument("--trusted-authserv-id", action="append", default=None,
                    metavar="ID",
                    help="authserv-id of your receiving mail server, for "
                         "example mx.google.com; repeatable, comma "
                         "separated accepted. Only Authentication-Results "
                         "from a trusted id can bind the sender. Or set "
                         "LEAD_GATE_TRUSTED_AUTHSERV_IDS")
    args = ap.parse_args(argv)
    history = load_history(args.history)

    if args.batch_csv:
        try:
            rows = list(csv.DictReader(io.StringIO(
                Path(args.batch_csv).read_text(encoding="utf-8", errors="replace"))))
        except OSError as exc:
            print(json.dumps({"error": f"could not read batch CSV: {exc}"}))
            return 1
        counts = {}
        results = []
        for row in rows:
            lead = _lead_from_csv_row(row)
            result = check_lead(lead, history, offline=args.offline, timeout=args.timeout,
                           live_budget=args.live_budget,
                           trusted_authserv_ids=args.trusted_authserv_id)
            result["lead"] = {k: lead.get(k) for k in ("name", "business", "email") if lead.get(k)}
            counts[result["verdict"]] = counts.get(result["verdict"], 0) + 1
            results.append(result)
            print(json.dumps(result))
        if args.html_report:
            from .report import write_html_report
            write_html_report(results, args.html_report)
        print(json.dumps({"batch_summary": counts, "total": len(rows)}), file=sys.stderr)
        return 0

    try:
        if args.eml:
            lead = parse_eml(Path(args.eml).read_bytes())
            if args.input:
                extra = json.loads(Path(args.input).read_text(encoding="utf-8"))
                lead.update({k: v for k, v in extra.items() if v})
        else:
            raw = Path(args.input).read_text(encoding="utf-8") if args.input else sys.stdin.read()
            lead = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": f"could not read lead: {exc}"}))
        return 1
    if not isinstance(lead, dict) or not (lead.get("message") or lead.get("email")):
        print(json.dumps({"error": "lead needs at least a message or an email"}))
        return 1
    result = check_lead(lead, history, offline=args.offline, timeout=args.timeout,
                           live_budget=args.live_budget,
                           trusted_authserv_ids=args.trusted_authserv_id)
    print(json.dumps(result, indent=2))
    return EXIT_CODES[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
