# Lead Verification Gate

Check an inbound business lead against live public evidence before
anyone spends time on it or sends a proposal. The result is a
scored verdict with the evidence behind every point, tied to a
clear next step.

![Lead Verification Gate demo with offline ceiling stated](assets/demo.gif)

**Limits.** No check can prove a buyer is real. Live sources can
fail, registries can be wrong, a real sole trader can look thin,
and a determined fraudster can build a convincing presence. Use the
verdict to decide how to spend your time and what to send. It is
decision support, not proof and not an accusation.

## How it works

Live verification is **on by default**. A lead is only called
`genuine` with at least **two independent live-verified signal
families** and at least one **sender-binding signal**. Sender binding means proof
that this sender controls a channel belonging to the claimed
business, not merely that they can name it:

- aligned **DMARC pass** in the topmost Authentication-Results
  header. DMARC is the email policy that ties a message to its
  domain; aligned means the checked domain matches the visible
  From domain. The header must come from an authserv-id, the
  identifier of the mail server that ran the check, that **you**
  configured as trusted
  (`--trusted-authserv-id mx.google.com`, or the
  `LEAD_GATE_TRUSTED_AUTHSERV_IDS` environment variable), with the
  `.eml` taken from your own mailbox. A supplied header from any
  other origin is labelled unverified origin and scores zero, pass
  or fail: a forged header can claim either, or
- an operator-set **`callback_verified`** flag, set by a human who
  called a number taken from the business's own listing, not the
  lead-supplied number, and reached the claimed buyer, or
- an operator-set **`verification_code_returned`** flag, set when
  the buyer returns a one-time code sent to an address or number
  taken from the business's own public listing, not from the lead.

Never accept those flags, agreement claims or header data from the
lead itself; the webhook example strips them. A lead phone number
matching the number published on the business website is
**consistency only, never binding**: anyone can copy a public
number into a form.

A form submission naming a famous company, however old its domain
and however strong its DNS, caps at `plausible-unverified-live`
without one of those. Anyone can type a domain into a form. MX, SPF
and DMARC records are **one** DNS signal family, not three: whoever
controls the DNS publishes all of them. Weak policies prove nothing
and score zero: DMARC `p=none` is monitoring only and `sp=none`
reduces enforcement to weak, SPF `+all`, an ip4 range wider than
`/16`, an ip6 range wider than `/32`, or an `exists:` mechanism
authorises effectively any sender and scores zero. SPF `include:`,
`a` and `mx` mechanisms delegate the decision to DNS answers this
checker does not expand, so they are weak only and never a signal,
even beside a hard `-all`. `--offline` touches no network and caps
the verdict at `plausible-unverified-live`: plausible on paper,
never verified. All live checks share one total time budget,
12 seconds maximum (`--live-budget`), however slow the sources are.

Live sources, public, no account or key needed:

- **Domain age** via RDAP, the public domain registration lookup
  protocol (rdap.org, Nominet for .uk domains)
- **Mail DNS records** over HTTPS (Cloudflare, Google fallback):
  MX (where mail is delivered), null MX (domain accepts no mail),
  SPF (which servers may send for the domain) and DMARC (what to do
  when a message fails those checks)
- **Website fetch**: business name, phone and location content match
  (consistency only), parked or placeholder detection, behind an
  SSRF guard (protection against tricking the checker into fetching
  internal addresses): http/https only, standard ports, no credentials, and
  every resolved address must be public, so private, loopback and
  link-local targets are blocked before any fetch, redirects are
  capped at 5 and re-validated at every hop
- **crt.sh** first TLS certificate date and **Wayback CDX** first
  archived capture, both showing how long the site has existed
- **Email headers** from a supplied `.eml`: SPF, DKIM (the
  cryptographic signature on a message) and DMARC
  alignment, From against Reply-To and Return-Path
- Optional **Companies House** search, only with your own key in
  `COMPANIES_HOUSE_API_KEY`

Every check that fails or times out scores zero and is named as
unknown with its source. Unknown is never evidence against a lead.
Only the domain and website are sent to those public sources, never
the message, name or phone number. The website fetch requests the
lead's own site, which will see the request in its logs. Behind a
fake-IP or split-horizon DNS that resolves public hosts to
non-public ranges, the SSRF guard blocks live fetches as unknown
and the verdict caps at plausible.

Offline evidence still runs in both modes: a bundled snapshot of
**111,622 disposable email domains** (MIT list, credit in
`data/README.md`, refresh with `scripts/update_disposable.py`),
copied-message detection against your own history, contact shape, and
context-aware money signals. A deposit or bank details after an
operator-recorded agreement is normal commerce and scores zero:
either `agreement_signed` set by the operator on the current lead
record, or a history entry with `agreement_signed` where this
sender is already sender-bound or exactly matches an
operator-verified contact in that entry (exact email and phone,
with `operator_verified_contact` set on the history entry). A
typed business name, email or domain matching history alone is
labelled unverified and earns no exemption: an impersonator copies
all three from a public listing. Agreement wording inside the
message itself, "as agreed", "contract signed", earns no exemption
either: that is what a copied-message lead writes before asking for bank
details. Crypto at a checkout is
legitimate and scores zero. Polite ESL phrasing scores zero.

## Quick start

Install it and run the demo, one command each:

```bash
pip install git+https://github.com/scaleituk-star/lead-verification-gate.git
lead-gate demo
```

The demo scores three fictional leads offline, so the best verdict
shown is `plausible-unverified-live`: offline can never verify a
buyer, genuine needs live checks plus sender binding. Then check a
real lead, serve the webhook, or batch a spreadsheet:

```bash
lead-gate --input lead.json
lead-gate serve --port 8790 --history history.jsonl
lead-gate --batch-csv leads.csv --html-report report.html
```

Recipes for n8n, Make and Zapier, with importable workflow files, are
in [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md). From a clone, every
command also works without installing:

```bash
git clone https://github.com/scaleituk-star/lead-verification-gate.git
cd lead-verification-gate
python3 scripts/demo.py

# Live verification, the default
python3 scripts/lead_check.py --input examples/lead-genuine.json

# From a real email, headers included
python3 scripts/lead_check.py --eml message.eml --history history.jsonl \
  --trusted-authserv-id mx.google.com

# Offline only, verdict capped at plausible-unverified-live
python3 scripts/lead_check.py --input examples/lead-genuine.json --offline

# Batch a CSV of leads, one verdict JSON per line, plus an HTML report
python3 scripts/lead_check.py --batch-csv examples/leads.csv --offline \
  --html-report report.html

# Build history from your inbox export or a spreadsheet
python3 scripts/import_history.py --mbox inbox.mbox --out history.jsonl
python3 scripts/import_history.py --csv leads.csv --append history.jsonl

# Refresh the disposable domain snapshot
python3 scripts/update_disposable.py

# Webhook server for form submissions (POST /lead, GET /health)
python3 examples/webhook_handler.py --port 8790

# Verify the package itself
python3 -m unittest discover -s tests -v
python3 scripts/benchmark.py
python3 scripts/calibration.py
python3 scripts/validate_skill.py
python3 scripts/secret_scan.py
```

Exit codes: `0` genuine, `4` plausible-unverified-live, `2`
unverified, `3` fraud-risk, `1` usage error.

## Output

JSON with verdict, risk score, confidence, evidence lines each naming
its source and signal family, `live_signal_families`, `sender_binding`
and the signals behind both, `missing_evidence`, and
`next_cheapest_step`: the single cheapest action that would most
improve the verdict.

| Verdict | Meaning | Handling |
|---|---|---|
| `genuine` | Low risk, at least 2 live signal families, plus a sender-binding signal | Proceed, confirm scope on a call |
| `plausible-unverified-live` | Plausible on paper, live proof missing | Run live checks or verify manually before pricing |
| `unverified` | Thin, mismatched or weak-signal lead | One specific question, offer a call, no pricing pack yet |
| `fraud-risk` | Strong combined copied-message or fraud evidence | No proposal, pricing or bank details. Close it or one verification reply |

Fraud-risk always requires at least one strong signal. A pile of weak
signals is unverified, never fraud. Weights in
[docs/SCORING.md](docs/SCORING.md), calibration in
[docs/CALIBRATION.md](docs/CALIBRATION.md), safety in
[docs/SAFETY.md](docs/SAFETY.md), comparison with paid tools in
[docs/NOVELTY.md](docs/NOVELTY.md).

## Use as an agent skill

`SKILL.md` is trigger-phrased for agent skill loaders (Claude, Cursor,
Codex, Muse and generic). Install with
`python3 scripts/install.py --target claude` or `--target generic`.

## Licence

MIT. Copyright (c) 2026 Raj Shekhar Parmar, Scale IT UK Ltd.
Disposable domain dataset MIT, credit in `data/README.md`.
