# Scoring model

Risk points. Positive is risk evidence, negative is buyer evidence.
Every point is an evidence line naming its source.

## Verdicts

| Verdict | Condition |
|---|---|
| fraud-risk | score 70+ with 1 strong signal (25+), or 55+ with 2 strong |
| unverified | score 25+, or a floor applies |
| genuine | score below 25, no floor, at least 2 independent live signal families, at least 1 sender-binding signal, live mode |
| plausible-unverified-live | score below 25 but live proof or sender binding missing, or offline |

Signal families: domain-registration (RDAP), dns-mail (MX, SPF and
DMARC together, counted once however many pass), website-content,
certificate-history, archive-history, email-authentication,
companies-house, callback, verification-code. Sender-binding
signals, and only these: aligned DMARC pass in the topmost
Authentication-Results header from an operator-trusted authserv-id,
operator-set callback_verified, operator-set
verification_code_returned. A website name, location or phone match
is a family signal but never binds the sender; all three are public
copy an impersonator can repeat, the phone number included.
Form-only leads cap at plausible however old or well configured the
domain is and however exactly the copied phone number matches.

Floors: email and website domain mismatch (group domains exempt),
fewer than 3 positive buyer signals, short message with nothing to
verify against.

## Live weights

- Domain registered 2+ years -15, 6 months to 2 years -8, 30 to 180
  days +12, under 30 days +28, no registration record +35 (RDAP)
- Live MX -12, no MX +25, null MX +30, NXDOMAIN +35 (DNS over
  HTTPS, one dns-mail family with SPF and DMARC)
- SPF hard -all -5 and a family signal only with no broad or
  delegated mechanism; include:, a and mx delegate to DNS answers
  not expanded here, so -3 weak and no signal even with -all;
  softfail ~all -3 weak; +all, bare all, an ip4 range wider than
  /16, an ip6 range wider than /32, or an exists: mechanism 0 and
  no signal (authorises effectively any sender, proves nothing);
  absent +4. DMARC p=reject -8,
  p=quarantine -6, both family signals at full pct; partial pct -3
  weak; sp=none reduces to -3 weak with no signal, sp=quarantine
  under p=reject reduces to -6; p=none 0 (monitoring only, proves
  nothing); absent +4
- Website content matches business, phone or location -18, name only
  -8, live but no business mention +12, parked or placeholder +30.
  Consistency only, never sender-binding, phone match included.
  SSRF guard: non-http/https scheme, credentials, non-standard
  port, local or intranet name, or any non-public resolved address
  (private, loopback, link-local, reserved) +30 and nothing is
  fetched; redirects capped at 5, re-validated every hop
- Operator callback_verified -15, its own family, sender-binding:
  a human called a number taken from the business's own listing,
  not the lead-supplied number, and reached the claimed buyer.
  Operator verification_code_returned -15, its own family,
  sender-binding. Operator-set only; both stripped from untrusted
  webhook submissions
- First certificate or archive capture 2+ years -10, young +12 to
  +28, none ever +8 (crt.sh, Wayback)
- DMARC pass aligned with the From domain -15, email-authentication
  family signal and sender-binding, only from the topmost
  Authentication-Results header whose authserv-id the operator
  configured as trusted. DMARC pass without shown alignment -8, no
  signal, no binding. A header from an untrusted or unconfigured
  origin is labelled unverified origin and scores 0, pass or fail.
  Lower Authentication-Results headers are ignored. From a trusted
  header: DMARC fail +25, DKIM pass -8 fail +12, SPF pass -8 fail
  +15. Reply-To diverted +18 to +20 (email headers)
- Companies House active match -15, dissolved or other status +20,
  no match +6, only when the operator supplies a key
- Any live check failing: 0, unknown, source named. Never negative
  evidence. All live checks share one total budget, 12 seconds
  maximum; per-check caps inside it, crt.sh and Wayback single
  attempt at 3 seconds each

## Offline weights

- Disposable domain +45 against the bundled 111,622-domain snapshot
- Invalid email +25, free mailbox senior role +15, sole trader +3,
  company domain -8, domain mismatch +15 (group exempt +4)
- Business name matches domain -8, does not resemble +8, phone
  plausible -5 implausible +15, website supplied -3 none +8
- Template phrases 3+ +25, 2 +12, 1 +4. ESL polite phrasing 0.
- Template duplicate similarity 0.85+ +50, 0.55+ +30, no match -5
- Large budget no verifiable business +20, specific budget -5, large
  monthly fee with upfront language +20
- Upfront pushed pre-contract +25, bank details at first contact +40,
  gift card or money transfer +35, crypto outside checkout +25.
  After an operator-recorded agreement, or crypto at checkout: 0,
  context named. agreement_signed set by the operator on the
  current lead record exempts. A history entry with
  agreement_signed exempts only when the sender is sender-bound or
  exactly matches an operator-verified contact in that entry
  (exact email and phone, operator_verified_contact set); a typed
  name, email or domain matching history alone is labelled
  unverified at 0 and money signals still score. Agreement wording
  in the message itself earns no exemption and is labelled as a
  sender claim at 0.
- Urgency +5, call offered -10, location detail -5, specific need -5

## Tuning

Weights are judgement, not measured probabilities. Extend the
synthetic calibration and benchmark first, change one weight at a
time, regenerate docs/CALIBRATION.md, and keep the semantics: fraud
needs strong evidence, genuine needs two live families plus sender
binding, unknown scores zero.
