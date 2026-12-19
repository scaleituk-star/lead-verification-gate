#!/usr/bin/env python3
"""Refresh data/disposable_domains.txt from the maintained MIT list.

Source: https://github.com/disposable/disposable-email-domains
(domains.txt, MIT, Andrei Simionescu and Stefan Meinecke).
"""
import re
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/disposable/disposable-email-domains/master/domains.txt"
DEST = Path(__file__).resolve().parent.parent / "data" / "disposable_domains.txt"


def main() -> int:
    req = urllib.request.Request(URL, headers={"User-Agent": "lead-verification-gate/2.2.1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        print(f"fetch failed ({type(exc).__name__}: {exc}); existing snapshot kept")
        return 1
    domains = sorted({line.strip().lower() for line in raw.splitlines()
                      if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", line.strip().lower())})
    if len(domains) < 1000:
        print(f"fetched list suspiciously small ({len(domains)}), existing snapshot kept")
        return 1
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text("\n".join(domains) + "\n", encoding="utf-8")
    print(f"wrote {len(domains):,} disposable domains to {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
