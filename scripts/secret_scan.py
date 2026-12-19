#!/usr/bin/env python3
"""Scan the package for secrets and personal data before any push.

Stdlib only. Patterns are assembled from fragments so this file does not
match itself. Exit 0 clean, 1 findings.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache"}
SKIP_FILES = {"secret_scan.py"}
TEXT_SUFFIXES = {".py", ".md", ".json", ".jsonl", ".yml", ".yaml", ".txt", ".toml", ""}

def _p(*parts):
    return re.compile("".join(parts))

PATTERNS = [
    ("private key block", _p(r"-----BEGIN [A-Z ]*PRIVATE", r" KEY-----")),
    ("aws access key", _p(r"AK", r"IA[0-9A-Z]{16}")),
    ("github token", _p(r"gh", r"[pousr]_[A-Za-z0-9]{30,}")),
    ("generic api key assignment", _p(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{12,}['\"]")),
    ("bearer token", _p(r"(?i)bearer\s+[A-Za-z0-9._-]{24,}")),
    ("uk sort code and account", _p(r"\b\d{2}-\d{2}-\d{2}\b.{0,20}\b\d{8}\b")),
    ("iban", _p(r"\bGB\d{2}[A-Z]{4}\d{14}\b")),
]

# Fictional example domains and reserved ranges are allowed.
ALLOWED = ("example.com", "example.org", "example.co.uk", "fictional")


def scan(root: Path = ROOT) -> list:
    findings = []
    for path in sorted(root.rglob("*")):
        if path.is_dir() or any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES or path.suffix not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, pattern in PATTERNS:
                if pattern.search(line):
                    findings.append(f"{path.relative_to(root)}:{lineno}: {label}")
    return findings


def main() -> int:
    findings = scan()
    if findings:
        print("SECRET SCAN FAILED")
        for f in findings:
            print(" ", f)
        return 1
    print("secret scan clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
