# Scoring model

Risk points. Positive points are risk evidence, negative points are
buyer evidence. Every point appears in the output evidence lines, so a
verdict can always be audited back to its inputs.

## Bands

| Score | Verdict | Extra condition |
|---|---|---|
| 70 or more | fraud-risk | at least 1 strong signal (25+ points) |
| 55 or more | fraud-risk | at least 2 strong signals |
| 25 or more | unverified | also the floor for thin or mismatched leads |
| below 25 | genuine | only with enough positive buyer evidence |

A pile of weak signals can reach a high score and still be unverified.
That is deliberate: fraud is a strong claim and needs strong evidence.

## Floors

These states can never read as genuine, however friendly the rest
looks. The score is raised to the unverified floor and the reason is
recorded as an evidence line.

- Email domain and website domain differ: identity not tied together.
- Fewer than 3 positive buyer signals: too thin to call genuine.
- Short message with no budget, phone or profile to verify against.

## Weights

Contact shape:

- Invalid email format: +25
- Disposable email domain: +45
- Free mailbox with claimed senior role: +15, otherwise +5
- Company-domain email: -10
- Email domain differs from website domain: +15
- Business name matches domain stem: -10, does not resemble it: +10
- Phone format plausible: -5, implausible: +15

Public presence:

- Website supplied: -5, none supplied: +10
- Public profile links supplied: -10
- Online only: MX records present -10, no MX +30, check could not run 0
- Web check only: site answers -15, does not answer +35

Message structure:

- 3 or more template phrases: +25, 2 phrases +12, 1 phrase +4
- Very short message: +8
- Recipient-focused text, sender's business never described: +8
- Template similarity 0.85 or more against history: +50
- Similarity 0.55 or more: +30
- History present and no match: -5

Money and timeline:

- Large budget with no verifiable business: +20
- Specific budget stated: -5
- Large monthly fee with upfront or prompt payment language: +20
- Upfront payment pushed before scope or contract: +25
- Bank details asked at first contact: +40
- Gift card, crypto or wire channel named: +35
- Artificial urgency: +8
- Call or meeting offered: -10
- Checkable location detail: -5

## Tuning

Weights are judgement, not measured probabilities. If you tune them,
extend the benchmark with fictional labelled cases first, change one
weight at a time, and keep the fraud semantics: strong signal required,
thin evidence floored at unverified. A tuning change that makes a weak
signal sufficient for fraud is a safety regression, not an improvement.
