# Novelty: what exists, what is new

Honest positioning. This skill does not invent email verification, and
promotion must never claim it does.

## Already exists elsewhere

- **Paid email verification** (NeverBounce, ZeroBounce, Bouncer and
  similar): syntax, MX, SMTP mailbox checks, disposable detection, sold
  per check. Stronger than this skill at proving a mailbox exists.
- **Fraud and risk scoring APIs** (IPQualityScore, SEON, MaxMind):
  IP, device and email risk signals for payments and signups, paid,
  built for transaction fraud rather than inbound sales leads.
- **Enrichment platforms** (Clearbit, Apollo, HubSpot and similar):
  firmographic data appended to leads, paid, and they move lead data to
  a third party by design.
- **CAPTCHA and form spam filters** (reCAPTCHA, Akismet, honeypots):
  stop bots at the form. They do not judge a human-sent template lead
  that arrives by email or DM.
- **Public registers** (Companies House in the UK and equivalents):
  authoritative company existence checks a human can run in minutes.
  This skill complements that check, it does not replace it.
- **Disposable domain lists**: public and well maintained. V2 bundles
  a 111,622-domain snapshot of the MIT disposable-email-domains list
  with credit and a refresh script. The list is theirs, not ours.

## What is new in this combination

- **Buyer existence, not mailbox existence.** The unit of analysis is
  the whole lead: claimed role against mailbox shape, business name
  against domain, budget against verifiability, message structure
  against how real buyers write.
- **Template duplication against your own history.** Normalised hashing
  and shingle similarity catch the same template returning under a new
  name with amounts swapped. Paid verifiers never see your inbox
  history; this runs on it locally.
- **Handling verdict with evidence lines.** Genuine,
  plausible-unverified-live, unverified or fraud-risk, each point
  explained and sourced, each verdict tied to what the owner does
  next, plus missing evidence and the next cheapest step.
- **Conservative fraud semantics.** Fraud-risk requires a strong signal;
  weak signals pile up to unverified, never fraud. Thin evidence floors
  at unverified. A real sole trader on a free mailbox gets a question,
  not a bin.
- **Live by default, genuine earned and sender-bound.** Domain age,
  mail DNS, website content, certificate and archive history and
  email authentication are checked live from public sources. Genuine
  requires two independent signal families (MX, SPF and DMARC are
  one DNS family, not three) plus a sender-binding signal: aligned
  DMARC pass from an operator-trusted authserv-id, an operator
  callback to a number taken from the business's own listing, not
  the lead-supplied number, or an operator verification code
  returned. A phone
  number copied off the business website is consistency only and
  binds nobody. An established domain typed into a form caps at
  plausible, which closes the impersonation route paid mailbox
  verifiers do not judge at all. Weak policies score zero: DMARC
  p=none, SPF +all, ip4 ranges wider than /16, ip6 ranges wider
  than /32 and exists: prove nothing; SPF include:, a and mx are
  delegated and weak only.
  Offline mode caps at
  plausible-unverified-live. Only the domain and website leave the
  machine, never the message or personal details.
- **Agent-skill form.** Trigger-phrased doctrine plus runnable checker,
  benchmark and tests, so an AI agent applies the same gate every time
  instead of improvising lead judgement per message.

## Limits, stated plainly

- Live checks cannot prove a buyer is real. A determined fraudster
  can register a domain, wait, build a matching website, answer a
  callback on a number from their own listing and return a code
  sent to their own channel. Age, history and binding raise the
  cost of faking, they do not eliminate it. Callback and code
  checks are only as strong as the channel they use: take the
  number or address from the real business's own listing, never
  the lead-supplied number or address. Agreement history is the
  same: typed name, email or domain matches alone are unverified
  and exempt nothing without sender binding or an exact
  operator-verified contact match. Header binding is
  only as strong as the operator's trusted authserv-id config and
  the .eml coming from their own mailbox.
- Template phrases are English and agency-flavoured. Other languages
  and trades should extend the list and re-run the benchmark.
- The benchmark is 16 fictional leads and calibration is 200
  synthetic cases, honestly labelled. They prove the scoring behaves
  as designed, not a measured accuracy rate on real inboxes. No
  real-inbox accuracy percentage is claimed anywhere in this package.
