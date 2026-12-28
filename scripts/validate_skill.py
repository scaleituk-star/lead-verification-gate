#!/usr/bin/env python3
"""Validate package structure: frontmatter, required files, no placeholders."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = [
    "SKILL.md", "README.md", "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md",
    "SECURITY.md", "scripts/lead_check.py", "scripts/secret_scan.py",
    "scripts/validate_skill.py", "scripts/benchmark.py", "scripts/install.py",
    "tests/test_lead_check.py", "docs/NOVELTY.md", "docs/SAFETY.md",
    "docs/CALIBRATION.md", "data/disposable_domains.txt", "data/README.md",
    "scripts/calibration.py", "scripts/import_history.py",
    "scripts/update_disposable.py", "examples/webhook_handler.py",
    "docs/SCORING.md", ".github/workflows/ci.yml", "pyproject.toml",
    "lead_verification_gate/__init__.py", "lead_verification_gate/cli.py",
    "lead_verification_gate/demo.py", "lead_verification_gate/server.py",
    "lead_verification_gate/report.py", "docs/INTEGRATIONS.md",
    "examples/n8n-workflow.json", "examples/make-scenario.json",
    "examples/leads.csv", "tests/test_usability.py",
]
PLACEHOLDERS = ("TODO", "FIXME", "Lorem ipsum", "your-name-here", "TBD")


def validate(root: Path = ROOT) -> list:
    problems = []
    for rel in REQUIRED:
        if not (root / rel).is_file():
            problems.append(f"missing required file: {rel}")
    skill = root / "SKILL.md"
    if skill.is_file():
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---"):
            problems.append("SKILL.md has no YAML frontmatter")
        else:
            front = text.split("---", 2)[1]
            for field in ("name:", "description:"):
                if field not in front:
                    problems.append(f"SKILL.md frontmatter missing {field}")
            desc = re.search(r"description:\s*(.+)", front)
            if desc and not re.search(r"\b(use when|use this|trigger)", desc.group(1), re.I):
                problems.append("SKILL.md description is not trigger-phrased")
    licence = root / "LICENSE"
    if licence.is_file():
        text = licence.read_text(encoding="utf-8")
        for needle in ("MIT License", "Scale IT UK Ltd",
                       "THE SOFTWARE IS PROVIDED"):
            if needle not in text:
                problems.append(f"LICENSE missing: {needle}")
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in (".md", ".py", ".yml") \
                and ".git" not in path.parts and path.name != "validate_skill.py":
            text = path.read_text(encoding="utf-8", errors="replace")
            for marker in PLACEHOLDERS:
                if marker in text:
                    problems.append(f"placeholder {marker} in {path.relative_to(root)}")
    return problems


def main() -> int:
    problems = validate()
    if problems:
        print("VALIDATION FAILED")
        for p in problems:
            print(" ", p)
        return 1
    print("skill package valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
