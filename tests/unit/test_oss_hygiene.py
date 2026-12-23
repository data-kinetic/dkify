"""Open-source hygiene guard: refuse personal paths, internal hostnames, private LAN IPs,
and Tailscale domains anywhere inside the published dkify package tree."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", ".venv", "__pycache__", "dist", "build", ".mypy_cache", ".pytest_cache"}
SELF_REL = Path("tests/unit/test_oss_hygiene.py")

# Built via concatenation so this guard file does not carry raw literals itself.
FORBIDDEN = [
    ("personal macOS home path", re.compile(r"/Users" + r"/(?!me/|alice/|bob/|user/|operator/)[A-Za-z0-9._-]+/")),
    ("Tailscale tailnet URL", re.compile(r"\.[a-z0-9-]+\.ts" + r"\.net\b", re.I)),
    ("internal homelab/LAN IP", re.compile(r"\b(?:192\.168\.(?:100|10)\.|70\.92\.32\.|24\.227\.221\.|66\.68\.)\d+")),
    (
        "internal server hostname",
        re.compile(r"\b(?:" + "|".join(["pen" + "guin", "kr" + "ang", "scare" + "crow", "rid" + "dler", "mor" + "pheus", "black" + "beard"]) + r")\b", re.I),
    ),
    ("internal systemd runner unit", re.compile(r"dk-runner" + r"@")),
    ("internal repo name", re.compile(r"dayone-" + r"frexa")),
]


def _iter_text_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or rel == SELF_REL:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        yield rel, text


def test_package_tree_has_no_internal_paths_hosts_or_ips() -> None:
    hits: list[str] = []
    for rel, text in _iter_text_files(ROOT):
        for label, pattern in FORBIDDEN:
            for lineno, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    hits.append(f"{rel}:{lineno}: {label}: {line.strip()[:120]}")
    assert hits == [], "OSS hygiene violations found:\n" + "\n".join(hits)
