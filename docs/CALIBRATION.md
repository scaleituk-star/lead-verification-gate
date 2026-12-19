# Calibration: 200 synthetic adversarial cases

**Honest label: synthetic.** Every case is generated programmatically
(`scripts/calibration.py`, seeded) from templates with variation,
including false-positive traps: ESL polite phrasing on genuine buyers,
sole traders on free mailboxes, group domains, deposits after an
agreement, legitimate crypto checkout, and genuine cases thatcarry a sender-binding signal. This measures whether the
scorer behaves as designed. It does not measure real-inbox accuracy,
and no real-inbox accuracy percentage is claimed anywhere in this
package. Genuine cases use simulated live-signal fixtures; the CLI
never accepts simulated evidence.

Split: 100 train / 100 held-out, stratified by verdict. Held-out accuracy 100.0%.

| Verdict | Precision | Recall | TP | FP | FN |
|---|---|---|---|---|---|
| genuine | 1.000 | 1.000 | 25 | 0 | 0 |
| plausible-unverified-live | 1.000 | 1.000 | 35 | 0 | 0 |
| unverified | 1.000 | 1.000 | 15 | 0 | 0 |
| fraud-risk | 1.000 | 1.000 | 25 | 0 | 0 |

Held-out confusion (rows actual, columns predicted):

| actual \ predicted | genuine | plausible-unverified-live | unverified | fraud-risk |
|---|---|---|---|---|
| genuine | 25 | 0 | 0 | 0 |
| plausible-unverified-live | 0 | 35 | 0 | 0 |
| unverified | 0 | 0 | 15 | 0 |
| fraud-risk | 0 | 0 | 0 | 25 |

Regenerate with `python3 scripts/calibration.py`. If a weight
change moves these numbers, say so in the changelog. Synthetic
calibration catching a regression is useful; synthetic numbers
quoted as real-world accuracy would be fraud of exactly the kind
this gate exists to stop.
