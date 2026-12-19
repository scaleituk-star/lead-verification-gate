# Lead Fraud and Buyer Verification Gate

An offline-first gate for inbound leads. Score fraud risk and buyer
evidence before you spend owner time, send a proposal, or share pricing.
Stdlib-only Python, no account, no API key, no lead data leaves your
machine unless you explicitly turn on public DNS and website checks.

Built for small agencies and service businesses whose inbox mixes real
buyers with mass-produced template leads: the claimed director on a free
mailbox, the large monthly fee with upfront payment language, the same
message arriving under a new name every month.

## Quick start

```bash
git clone <repository-url> lead-verification-gate
cd lead-verification-gate

# Score the fictional examples, offline
python3 scripts/lead_check.py --input examples/lead-genuine.json --offline
python3 scripts/lead_check.py --input examples/lead-unverified.json --offline
python3 scripts/lead_check.py --input examples/lead-template.json \
  --history examples/history.jsonl --offline

# Pipe a lead straight in
cat examples/lead-genuine.json | python3 scripts/lead_check.py --offline

# Optional public checks: DNS MX, then website existence
python3 scripts/lead_check.py --input lead.json --online
python3 scripts/lead_check.py --input lead.json --check-web

# Verify the package itself
python3 -m unittest discover -s tests -v
python3 scripts/benchmark.py
python3 scripts/validate_skill.py
python3 scripts/secret_scan.py

# Install as an agent skill
python3 scripts/install.py --target claude --dry-run
python3 scripts/install.py --target generic --dest ~/my-skills
```

Exit codes: `0` genuine, `2` unverified, `3` fraud-risk, `1` usage
error. That makes the checker safe to wire into a form handler, inbox
rule or agent workflow.

## What it checks

- **Contact shape.** Email format, disposable domains, free mailbox
  against a claimed senior role, email domain against website domain,
  business name against domain stem, phone format plausibility.
- **Public presence.** Website and profile links supplied, optional MX
  records (hand-rolled stdlib DNS query, dnspython used if present) and
  an optional live website request. Offline mode is the default.
- **Template duplication.** Normalised hashing plus word-shingle
  similarity against your own history file, so copies with names and
  amounts swapped still match.
- **Message structure.** Mass-template phrases, recipient-focused text
  that never describes the sender's business, very short messages.
- **Money and timeline.** Budget against verifiability, upfront payment
  pressure, bank detail requests, gift card and wire channels,
  artificial urgency, and positive buyer signals: a call offered, a
  checkable location, a specific need.

Output is JSON: verdict, risk score, strong-signal count, template
similarity, evidence lines with points, and the recommended handling.

## Verdicts

| Verdict | Meaning | Handling |
|---|---|---|
| `genuine` | Positive buyer evidence outweighs risk | Proceed, confirm scope on a call |
| `unverified` | Thin, mismatched or weak-signal lead | One specific question, offer a call, no pricing pack yet |
| `fraud-risk` | Strong combined template or fraud evidence | No proposal, pricing or bank details. Close it or one verification reply |

Two design rules matter. Fraud-risk always requires at least one strong
signal, a pile of weak signals is unverified, never fraud. And thin
evidence floors at unverified: genuine is earned, not assumed. Weights
and bands are in [docs/SCORING.md](docs/SCORING.md).

## Use as an agent skill

`SKILL.md` is trigger-phrased for agent skill loaders (Claude, Cursor,
Codex, Muse and generic). The skill doctrine is the gate order:
capture as data, score offline, read evidence, act by verdict, record
in history, online checks only when close.

## Safety

Evidence, not accusation. Public data only, no personal data
harvesting, no people-search. The verdict decides how you spend your
own time; it is never sent to the lead. See
[docs/SAFETY.md](docs/SAFETY.md).

## What is new here

Paid email verification and enrichment tools check whether an address
exists. This gate checks whether a buyer exists: template duplication
against your own inbox history, senior-role against mailbox shape,
budget against verifiability, and a handling verdict with evidence.
Honest comparison in [docs/NOVELTY.md](docs/NOVELTY.md).

## Licence

MIT. Copyright (c) 2026 Raj Shekhar Parmar, Scale IT UK Ltd.
