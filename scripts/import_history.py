#!/usr/bin/env python3
"""Import past leads into history.jsonl for template duplicate checks.

  python3 scripts/import_history.py --mbox inbox.mbox --out history.jsonl
  python3 scripts/import_history.py --csv leads.csv --out history.jsonl
  python3 scripts/import_history.py --mbox inbox.mbox --append history.jsonl

Message text, sender email, business, phone and any operator
agreement or verified-contact markers in your CSV are kept. Review
the output before committing it anywhere: it is your inbox history.
"""
import argparse
import csv
import email
import email.policy
import io
import json
import mailbox
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lead_check import _lead_from_csv_row, message_hash, parse_eml  # noqa: E402


def from_mbox(path: str) -> list:
    rows = []
    box = mailbox.mbox(path)
    for message in box:
        try:
            lead = parse_eml(message.as_bytes())
        except Exception:
            continue
        if lead.get("message"):
            rows.append({"label": lead.get("email") or "mbox import",
                         "email": lead.get("email", ""),
                         "message": lead["message"]})
    return rows


def from_csv(path: str) -> list:
    rows = []
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    for row in csv.DictReader(io.StringIO(text)):
        lead = _lead_from_csv_row(row)
        if lead.get("message"):
            row = {"label": lead.get("business") or lead.get("email") or "csv import",
                   "email": lead.get("email", ""),
                   "business": lead.get("business", ""),
                   "phone": lead.get("phone", ""),
                   "message": lead["message"]}
            for field in ("agreement_signed", "operator_verified_contact",
                          "contact_verified", "verified_contact"):
                if lead.get(field):
                    row[field] = True
            rows.append(row)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Import mbox or CSV leads into history JSONL.")
    ap.add_argument("--mbox")
    ap.add_argument("--csv")
    ap.add_argument("--out", help="write history JSONL here")
    ap.add_argument("--append", help="append to this history JSONL, skipping duplicates")
    args = ap.parse_args(argv)
    if not (args.mbox or args.csv) or not (args.out or args.append):
        ap.error("give --mbox or --csv, and --out or --append")
    rows = (from_mbox(args.mbox) if args.mbox else []) + \
           (from_csv(args.csv) if args.csv else [])
    target = Path(args.append or args.out)
    existing = set()
    if args.append and target.exists():
        for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                existing.add(message_hash(json.loads(line).get("message", "")))
            except json.JSONDecodeError:
                continue
    fresh = [r for r in rows if message_hash(r["message"]) not in existing]
    mode = "a" if args.append else "w"
    with target.open(mode, encoding="utf-8") as fh:
        for row in fresh:
            fh.write(json.dumps(row) + "\n")
    print(f"imported {len(fresh)} of {len(rows)} messages into {target} "
          f"({len(rows) - len(fresh)} duplicates skipped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
