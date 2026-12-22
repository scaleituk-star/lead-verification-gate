# Changelog

## 2.3.0

- Installable package: `pip install .` provides the `lead-gate`
  console command and `python3 -m lead_verification_gate`, with the
  disposable domain dataset bundled as package data. The engine moved
  into `lead_verification_gate/lead_check.py`;
  `scripts/lead_check.py` remains as a compatibility shim.
- One-command demo: `lead-gate demo` scores three fictional leads
  offline and states the offline ceiling, plausible-unverified-live
  at best, in the output.
- Webhook server: `lead-gate serve` with `POST /lead`, `GET /health`,
  optional `LEAD_GATE_WEBHOOK_TOKEN` header check, body size limit,
  and operator-only fields stripped from every submission.
- CSV batch HTML report: `--batch-csv leads.csv --html-report
  report.html` writes a standalone report with verdict summary,
  evidence and next step per lead. Sample input in
  `examples/leads.csv`.
- Integration recipes in `docs/INTEGRATIONS.md` with importable
  `examples/n8n-workflow.json` and `examples/make-scenario.json`,
  plus a Zapier recipe. All route by verdict, never by score alone.

## 2.2.1

- Agreement history tightened: a history entry with
  agreement_signed exempts upfront-payment and bank-details scoring
  only when the sender is sender-bound or exactly matches an
  operator-verified contact in that entry (exact email and phone,
  operator_verified_contact set on the history entry). A typed
  business name, email or domain matching history alone is labelled
  unverified and earns no exemption. agreement_signed set by the
  operator on the current lead record still exempts.
- Callback wording everywhere: callback_verified means a human
  called a number taken from the business's own listing, not the
  lead-supplied number, and reached the claimed buyer.
- SPF thresholds tightened: ip4 ranges wider than /16 and ip6
  ranges wider than /32 score zero with no signal. Positive
  include:, a and mx mechanisms delegate to DNS answers this
  checker does not expand, so they are weak only (-3, no signal)
  even beside a hard -all.

## 2.2.0

- Copied public phone no longer binds. A lead
  phone matching the number published on the business website is
  consistency only, never sender-binding, because an impersonator
  copies that number off the real website into the form.
  Regression test: established domain, every family passing, copied
  phone matching the page, still plausible-unverified-live.
- Binding is now only: aligned DMARC pass in the topmost
  Authentication-Results header from an authserv-id the operator
  configured as trusted (--trusted-authserv-id, repeatable, or
  LEAD_GATE_TRUSTED_AUTHSERV_IDS), operator-set callback_verified,
  or the new operator-set verification_code_returned flag (buyer
  returns a one-time code sent to a channel from the business's own
  listing). A supplied header from an untrusted or unconfigured
  origin is labelled unverified origin and scores zero, pass or
  fail. Lower Authentication-Results headers are ignored.
- Agreement context is operator or history evidence only:
  agreement_signed on the operator's lead record or a matching
  history entry. Agreement wording inside the message ("as agreed",
  "contract signed") earns no exemption from upfront-payment or
  bank-details scoring and is labelled a sender claim.
- SSRF guard on every fetch: http/https only, standard ports, no
  embedded credentials, local and intranet names blocked, every
  resolved address must be public, so private, loopback and
  link-local targets are blocked before fetching and score +30 as
  a lead signal. Redirects capped at 5 and re-validated every hop.
  Residual DNS rebinding race documented in docs/SAFETY.md.
- Policy strength: SPF broad authorising mechanisms score zero with
  no signal, including ip4:0.0.0.0/0, other very wide ip4/ip6
  ranges and exists:, even with hard -all after them. DMARC sp=none
  reduces enforcement to weak with no signal; sp=quarantine under
  p=reject reduces points.
- Webhook example strips verification_code_returned and trusted
  authserv configuration as well as callback_verified, _headers and
  agreement_signed. Calibration genuine cases now bind by operator
  callback; website phone is a consistency fixture. 52 tests.

## 2.1.0

- Sender-binding floor. Genuine
  now requires at least one sender-binding signal on top of two
  independent live families: aligned DMARC pass in the .eml
  headers, the lead phone number published on the business website,
  or an operator-set callback_verified flag after a human call.
  Form-only leads with no headers cap at plausible-unverified-live
  however old or well configured the claimed domain is. Regression
  test: established-domain impersonation with every family passing
  is not genuine.
- Independent signal families. MX, SPF and DMARC records are one
  dns-mail family, counted once. Output adds live_signal_families,
  sender_binding and sender_binding_signals; live_verified_count
  now counts families, not raw signals.
- Policy strength parsed. DMARC p=none scores zero with no signal,
  p=quarantine and p=reject count, partial pct is weak. SPF +all
  and bare all score zero with no signal, hard -all counts,
  softfail ~all is weak. DMARC pass without shown From alignment
  no longer counts as a signal or binding.
- Total live time budget: all live checks together capped at 12
  seconds (--live-budget, hard maximum), per-check caps inside it,
  crt.sh and Wayback single attempt at 3 seconds each, unfinished
  checks unknown at zero. Previously Wayback alone could take two
  10 second attempts.
- Website phone matching fixed for UK 0-prefixed numbers and made
  token-based, so a match cannot assemble across unrelated digit
  runs. Webhook example strips operator-only fields
  (callback_verified, _headers, agreement_signed) from untrusted
  submissions.

## 2.0.0

- Live verification on by default: RDAP domain age (Nominet for .uk), DNS over HTTPS MX, null
  MX, SPF and DMARC with Google fallback, website content match and
  parked detection, crt.sh first certificate, Wayback first capture.
  Every failure is unknown at zero points with its source named.
- Genuine now requires at least two live-verified signals. Offline
  mode caps at the new plausible-unverified-live verdict, exit code 4.
- Disposable dataset: bundled snapshot of 111,622 domains from the
  MIT disposable/disposable-email-domains list, replacing 83 hardcoded
  domains. Refresh script and credit in data/README.md.
- .eml header parsing: SPF, DKIM, DMARC alignment, From against
  Reply-To and Return-Path. History importers for mbox and CSV, batch
  CSV mode, webhook example.
- Context-aware money signals: deposit and bank details after an
  agreement and crypto at checkout score zero. ESL polite phrasing
  unscored. Sole trader and group domain false positives fixed, with
  a dedicated false-positive test suite.
- Calibration: 200 labelled synthetic adversarial cases, held-out
  precision and recall per verdict in docs/CALIBRATION.md. Output adds confidence, missing evidence and
  next cheapest step. Optional Companies House module behind the
  operator's own key.

## 1.0.0

- Initial release. Offline-first lead scoring with evidence lines and a
  genuine, unverified or fraud-risk handling verdict.
- Copied-message detection by normalised hashing and shingle
  similarity against a local history file.
- Optional public checks: DNS MX via stdlib query or dnspython when
  present, website existence on request. Offline is the default.
- Fraud semantics: strong signal required, thin evidence floored at
  unverified, domain mismatch floored at unverified.
- Benchmark of 16 fictional labelled leads, unit tests, package
  validator, secret scan and CI.
