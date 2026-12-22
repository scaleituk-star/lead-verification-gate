---
name: lead-verification-gate
description: Use when an inbound lead, enquiry, DM or form submission needs checking before time, proposals or pricing are spent on it, when a lead looks like a copied mass message, when a claimed senior buyer uses a free mailbox, or when upfront payment or bank details are mentioned at first contact. Verifies live by default with domain age, mail DNS, website content, certificate and archive history and email authentication, and never calls a lead genuine without two independent live signal families plus a sender-binding signal (aligned DMARC pass from an operator-trusted authserv-id, operator callback to a number from the business's own listing, not the lead-supplied number, or operator verification code returned; a copied public phone number never binds).
---

# Lead Verification Gate

Copied-message fraud leads harvest proposals, pricing packs, agreements and
bank details from businesses that reply in good faith. This gate
scores public evidence about the claimed buyer before owner time is
spent. It cannot prove a buyer is real, and it never accuses.

## Checks, in order

1. **Capture the lead as data.** Name, role, business, email, phone,
   website, location, message, budget, timeline, channel. If it
   arrived by email, keep the .eml from your own mailbox: headers
   carry SPF, DKIM and DMARC alignment evidence, but only from an
   authserv-id you configured as trusted. A header the lead supplies,
   or one from an unconfigured origin, is unverified and binds
   nobody.
2. **Run the checker live, the default.**
   `lead-gate --eml message.eml --history history.jsonl` or
   `--input lead.json` after `pip install .`, or
   `python3 scripts/lead_check.py` with the same flags from a clone.
   `lead-gate demo` shows the verdict shapes offline,
   `lead-gate serve` runs the webhook, and `--batch-csv` with
   `--html-report` batches a spreadsheet into a readable report.
   n8n, Make and Zapier recipes live in `docs/INTEGRATIONS.md`. Live checks: RDAP domain age, DNS over
   HTTPS MX/SPF/DMARC, website content match, crt.sh, Wayback.
   Use `--offline` only when network is unavailable or forbidden, and
   say plainly that the verdict is then capped at
   plausible-unverified-live.
3. **Read evidence, missing evidence and next cheapest step.** Every
   point names its source. Unknown checks score zero. If an evidence
   line is wrong because input was wrong, fix input and rerun.
4. **Act by verdict.**
   - `genuine`: at least two independent live signal families (MX,
     SPF and DMARC are one DNS family) plus a sender-binding signal.
     Proceed, confirm scope on a call before contracts or payment
     details change hands.
   - `plausible-unverified-live`: plausible on paper only. Run live
     checks or verify manually. No pricing pack yet.
   - `unverified`: one specific question only a real buyer can
     answer, offer a call, no pricing pack.
   - `fraud-risk`: no proposals, pricing, agreements or bank details.
     One short verification reply at most, or close it.
5. **Record the lead in history** so the next copied message is caught.
   Import past leads with `scripts/import_history.py` (mbox or CSV).

## Rules

- **Genuine is live-verified and sender-bound, or it is not genuine.**
  Offline, thin, single-family or unbound leads are plausible at
  best. An established domain in a form proves the business exists,
  not that the sender is them, and a phone number copied off the
  business website binds nobody: it is consistency only. Binding
  means aligned DMARC pass in the topmost Authentication-Results
  header from an operator-trusted authserv-id, a human callback to
  a number taken from the business's own listing, not the
  lead-supplied number, recorded as `callback_verified`, or a
  one-time code sent to a listed channel and returned, recorded as
  `verification_code_returned`. Never accept those flags, agreement
  claims or header data from the lead submission itself.
- **Evidence, not accusation.** Never tell a sender they are a fraud.
- **Fraud needs strong evidence.** Weak signals pile to unverified.
- **Writing background is not fraud.** Polite ESL phrasing, urgency
  and a free mailbox for a sole trader are weak or unscored.
- **Context decides money signals.** Deposit and bank details after
  an operator-recorded agreement, and crypto at a checkout, are
  normal commerce. A history agreement exempts only with sender
  binding or an exact operator-verified contact match; a typed
  name, email or domain matching history alone is labelled
  unverified and earns no exemption. Agreement wording in the
  message itself earns no exemption either.
- **Public data only.** The domain and website go to public live
  sources, never the message or personal details. No people-search.
- **No pricing before verification.** Cold pricing packs are the harvest.

## Failure modes this check stops

- A proposal written for a copied message sent to a thousand agencies.
- Pricing, agreements or bank details sent at first contact.
- The same copied message returning under a new name.
- A real sole trader or ESL buyer binned as fraud on weak signals.
- An offline score dressed up as verification.
- An impersonator borrowing a famous company's old domain, strong
  DNS, website name and copied public phone number, or a forged
  Authentication-Results header, to harvest a proposal as if they
  were them.
- A lead pointing the website check at a private or link-local
  address: the SSRF guard blocks it before any fetch.
