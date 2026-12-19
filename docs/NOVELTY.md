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
- **Disposable domain lists**: public and well maintained. The embedded
  list here is a small offline subset, not a contribution.

## What is new in this combination

- **Buyer existence, not mailbox existence.** The unit of analysis is
  the whole lead: claimed role against mailbox shape, business name
  against domain, budget against verifiability, message structure
  against how real buyers write.
- **Template duplication against your own history.** Normalised hashing
  and shingle similarity catch the same template returning under a new
  name with amounts swapped. Paid verifiers never see your inbox
  history; this runs on it locally.
- **Handling verdict with evidence lines.** Genuine, unverified or
  fraud-risk, each point explained, each verdict tied to what the owner
  does next: proceed, verify with one question, or close it. Scores
  without a handling rule do not save time.
- **Conservative fraud semantics.** Fraud-risk requires a strong signal;
  weak signals pile up to unverified, never fraud. Thin evidence floors
  at unverified. A real sole trader on a free mailbox gets a question,
  not a bin.
- **Offline first, data stays home.** Default mode makes no network
  calls. Optional checks touch public DNS and the supplied website
  only. Nothing about the lead is sent to a vendor.
- **Agent-skill form.** Trigger-phrased doctrine plus runnable checker,
  benchmark and tests, so an AI agent applies the same gate every time
  instead of improvising lead judgement per message.

## Limits, stated plainly

- Offline mode cannot prove a domain or website exists; that is what
  the opt-in online checks are for, and a determined fraudster can
  register a real domain and site.
- Template phrases are English and agency-flavoured. Other languages
  and trades should extend the list and re-run the benchmark.
- The benchmark is 16 fictional labelled leads. It proves the scoring
  behaves as designed, not a measured accuracy rate on real inboxes.
  No accuracy percentage is claimed anywhere in this package.
