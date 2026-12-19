# Disposable domain dataset

`disposable_domains.txt` is a bundled snapshot of 111,622 known
disposable email domains, fetched 19 December 2026 from
https://github.com/disposable/disposable-email-domains (domains.txt),
which is MIT licensed, copyright Andrei Simionescu and Stefan
Meinecke, greenSec GmbH. Credit stays with that project; this package
redistributes the list under the same MIT terms.

Refresh it with:

    python3 scripts/update_disposable.py

The list changes daily. A stale snapshot still catches the large
throwaway providers, but refresh before relying on it for a decision.
Being on the list is one strong signal, never proof of fraud alone.
