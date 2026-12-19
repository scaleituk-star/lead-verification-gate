#!/usr/bin/env python3
"""Install the skill into an agent skills directory. Stdlib only.

  python3 scripts/install.py --target claude --dry-run
  python3 scripts/install.py --target generic --dest ~/my-skills
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {
    "claude": Path.home() / ".claude" / "skills" / "lead-verification-gate",
    "cursor": Path.home() / ".cursor" / "skills" / "lead-verification-gate",
    "codex": Path.home() / ".codex" / "skills" / "lead-verification-gate",
    "muse": Path.home() / ".muse" / "skills" / "lead-verification-gate",
    "generic": Path.cwd() / "lead-verification-gate",
}
INCLUDE = ["SKILL.md", "README.md", "LICENSE", "scripts", "docs", "examples"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install lead-verification-gate skill.")
    ap.add_argument("--target", choices=sorted(TARGETS), default="generic")
    ap.add_argument("--dest", help="explicit destination directory, overrides --target")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    dest = Path(args.dest).expanduser() if args.dest else TARGETS[args.target]
    plan = []
    for item in INCLUDE:
        src = ROOT / item
        if src.is_dir():
            plan += [(p, dest / item / p.relative_to(src))
                     for p in sorted(src.rglob("*")) if p.is_file()
                     and "__pycache__" not in p.parts]
        elif src.is_file():
            plan.append((src, dest / item))
    for src, dst in plan:
        print(f"{'would copy' if args.dry_run else 'copy'} {src.relative_to(ROOT)} -> {dst}")
        if not args.dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    print(f"{len(plan)} files {'planned' if args.dry_run else 'installed'} to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
