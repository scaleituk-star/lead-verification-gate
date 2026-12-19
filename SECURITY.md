# Security

- This package makes no network calls in default offline mode. The
  opt-in online checks query public DNS for supplied domains and
  request the supplied website only.
- Never commit a real lead history file. It contains message text and
  must be treated as private personal data.
- Report vulnerabilities privately to the maintainer through the
  repository security advisory route rather than a public issue.
  Include a fictional reproduction, never a real lead.
- The secret scan in scripts/secret_scan.py runs in CI on every push.
