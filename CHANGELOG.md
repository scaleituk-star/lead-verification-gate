# Changelog

## 1.0.0

- Initial release. Offline-first lead scoring with evidence lines and a
  genuine, unverified or fraud-risk handling verdict.
- Template duplicate detection by normalised hashing and shingle
  similarity against a local history file.
- Optional public checks: DNS MX via stdlib query or dnspython when
  present, website existence on request. Offline is the default.
- Fraud semantics: strong signal required, thin evidence floored at
  unverified, domain mismatch floored at unverified.
- Benchmark of 16 fictional labelled leads, unit tests, package
  validator, secret scan and CI.
