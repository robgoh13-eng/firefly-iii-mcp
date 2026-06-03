#!/usr/bin/env python3
"""Fail if portable source contains likely secrets or installation-local artifacts."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "venv"}
SKIP_FILES = {
    Path("docs/AUDIT_CHECKLIST.md"),
    Path("scripts/contamination_scan.py"),
}
PATTERNS = [
    ("github token", re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}")),
    ("inline Firefly PAT", re.compile(r"FIREFLY_PAT=[^\s'\"]{8,}")),
    ("local Hermes token file", re.compile(r"/home/hermes/[^\s'\"]+\.local")),
    ("local Hermes profile config", re.compile(r"/home/hermes/[^\s'\"]*config\.yaml")),
]
SECRETISH_FILE_NAMES = (".env", ".local", ".pem", ".key")
SECRETISH_NAME_WORDS = ("token", "secret", "credential")
ALLOW_SECRETISH_PATHS = {
    Path(".gitignore"),
    Path("README.md"),
    Path("SECURITY.md"),
    Path("CONTRIBUTING.md"),
    Path("docs/SECURITY_MODEL.md"),
    Path("docs/DEVELOPMENT.md"),
    Path("docs/AUDIT_CHECKLIST.md"),
    Path("docs/REVIEW_PIPELINE.md"),
    Path("examples/hermes-mcp-config.yaml"),
}

findings: list[str] = []
for path in ROOT.rglob("*"):
    if path.is_dir() or SKIP_PARTS.intersection(path.parts):
        continue
    rel = path.relative_to(ROOT)
    lower_name = rel.name.lower()
    if rel not in ALLOW_SECRETISH_PATHS and (
        lower_name.endswith(SECRETISH_FILE_NAMES)
        or any(word in lower_name for word in SECRETISH_NAME_WORDS)
    ):
        findings.append(f"secretish file name: {rel}")
    if rel in SKIP_FILES:
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    for label, pattern in PATTERNS:
        for match in pattern.finditer(text):
            findings.append(f"{label}: {rel}: {match.group(0)[:80]}")

if findings:
    print("Portable-source contamination scan failed:")
    for finding in findings:
        print(f"- {finding}")
    raise SystemExit(1)
print("Portable-source contamination scan clean")
