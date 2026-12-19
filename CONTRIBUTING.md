# Contributing

Thanks for helping make the gate sharper. Rules that keep it safe:

- Fictional examples only. No real names, businesses, emails, phone
  numbers or lead messages in code, tests, examples or issues.
- New scoring signals need a fictional benchmark case that fails
  without the change and passes with it.
- Keep the fraud semantics: fraud-risk requires a strong signal, thin
  evidence floors at unverified. Changes that weaken this need a very
  good reason stated in the pull request.
- Stdlib only. Optional integrations must degrade gracefully offline.
- No personal data harvesting features. Public data and supplied data
  only, per docs/SAFETY.md.
- Before opening a pull request, run:
  `python3 -m unittest discover -s tests -v`,
  `python3 scripts/benchmark.py`,
  `python3 scripts/validate_skill.py`,
  `python3 scripts/secret_scan.py`.
- Template phrase additions: explain the structure the phrase signals,
  not which sender used it. Phrases must not target a nationality,
  language group or protected characteristic.
