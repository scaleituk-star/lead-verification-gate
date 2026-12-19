---
name: lead-verification-gate
description: Use when an inbound lead, enquiry, DM or form submission needs checking before time, proposals or pricing are spent on it, when a lead looks like a mass template, when a claimed senior buyer uses a free mailbox, or when upfront payment or bank details are mentioned at first contact. Scores fraud risk and buyer evidence offline first, with evidence lines, never an accusation.
---

# Lead Fraud and Buyer Verification Gate

Inbound leads cost the scarcest thing a small business has: owner time.
Template fraud leads are built to harvest proposals, pricing packs,
agreements and bank details from businesses that reply in good faith.
This skill puts a hard gate in front of every inbound lead: score the
evidence, then spend time only where the evidence earns it.

## The gate, in order

1. **Capture the lead as data.** Name, role, business, email, phone,
   website, message, budget, timeline, channel. Facts only, exactly as
   received. Never enrich with scraped personal data.
2. **Run the checker offline first.**
   `python3 scripts/lead_check.py --input lead.json --history history.jsonl --offline`
   Offline is the default: no network, no data leaves the machine.
3. **Read the evidence lines, not just the verdict.** Every point is
   explained. If an evidence line is wrong because the input was wrong,
   fix the input and rerun. Never override a verdict by feel.
4. **Act by verdict.**
   - `genuine`: proceed as a real buyer. Confirm scope on a call before
     contracts or payment details change hands.
   - `unverified`: verify before investing. Check the website and public
     listing yourself, ask one specific question only a real buyer can
     answer, offer a call. No pricing pack until verified.
   - `fraud-risk`: do not send proposals, pricing packs, agreements or
     bank details. One short verification reply at most, or close it.
5. **Record the lead in history.** Append the message to the history
   file so the next template copy is caught by duplicate detection.
   The second copy of a template is the one that must never get through.
6. **Optional online checks, only when the verdict is close.** `--online`
   adds DNS MX checks on the email and website domains. `--check-web`
   also requests the supplied website. Both use public infrastructure
   only and send nothing about the lead anywhere.

## Hard rules

- **Evidence, not accusation.** The verdict is a handling decision for
  your own time. Never tell a sender they are a fraud. A genuine buyer
  who looks unverified gets a polite verification question, nothing more.
- **Fraud needs strong evidence.** One weak signal, a free mailbox, a
  vague message, urgency, never makes fraud. The scorer enforces this:
  fraud-risk requires at least one strong signal.
- **Thin is unverified, not genuine.** A short message with nothing to
  check against stays unverified however friendly it reads. Genuine is
  earned by positive buyer evidence: company domain, matching business
  name, checkable location, specific need, a real conversation offered.
- **Domain mismatch floors the verdict.** If the email domain and the
  website domain differ, identity is not tied together yet. Verify first.
- **Money language is evidence.** Large monthly fees with upfront or
  prompt payment language, bank detail requests at first contact, and
  gift card or wire channels are classic template fraud structure.
- **Public data only.** Check what the lead supplied and what is
  publicly listed for the business. No personal data harvesting, no
  people-search sites, no guessing private emails or phone numbers.
- **No pricing before verification.** Cold pricing packs are the harvest.
  A verified buyer gets pricing after a call, in context.

## What the checker weighs

- Contact shape: email format, disposable domains, free mailbox against
  a claimed senior role, email domain against website domain, business
  name against domain stem, phone format plausibility.
- Public presence: website supplied, profile links supplied, optional
  MX records and live website answer.
- Message structure: mass-template phrases, recipient-focused text that
  never describes the sender's own business, very short messages.
- Template duplication: normalised hashing and shingle similarity
  against your own history file, so copies with names and amounts
  swapped still match.
- Money and timeline: budget plausibility against verifiability,
  upfront payment pressure, bank detail requests, fraud payment
  channels, artificial urgency, and positive signals like a call offer
  or a checkable location.

Scoring bands and every weight are documented in `docs/SCORING.md`.
Safety boundaries are in `docs/SAFETY.md`. What already exists
elsewhere and what is new here is in `docs/NOVELTY.md`.

## Worked examples

Fictional leads in `examples/`:

- `lead-genuine.json`: local retailer, company email, specific need.
  Verdict genuine.
- `lead-unverified.json`: sole trader on a free mailbox, specific but
  no website. Verdict unverified, verify with one question and a call.
- `lead-template.json` with `history.jsonl`: near-exact copy of a
  previous template. Verdict fraud-risk, close it.

## Failure modes this gate stops

- The owner writes a full proposal for a template lead that was sent to
  a thousand agencies the same morning.
- Pricing, agreements or bank details leave the business at first
  contact, before any verification.
- The same template returns under a new name and is treated as new.
- A real sole trader on a free mailbox is binned as fraud on one weak
  signal. The gate says unverified and asks one good question instead.
- Time is spent in inbox order instead of evidence order.
