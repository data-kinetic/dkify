#!/usr/bin/env python3
"""Proof that a headless `/dk-plan` answers open markers as recorded assumptions (#802). Pure standard library.

    python3 scripts/headless_plan_check.py --live --max-usd 3 [--model sonnet] [--keep]

`check(feature_dir)` reads a feature directory (`spec.md`, optional `plan.md`, optional `spec.orig.md`: the spec before
the run) and returns one string per problem. `--live` builds a scratch project, runs `claude -p "/dk-plan <feature>"`
there once (it spends money, so `--max-usd` is required), checks the result and prints counts and file presence only,
never model text. Exit 0 ok, 1 problems, 2 bad arguments (nothing started).
"""

from __future__ import annotations

import argparse
import difflib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FEATURE = "001-headless-demo"
MARKER_TEXT = "which export format the report uses"
MARKER = re.compile(r"\[NEEDS CLARIFICATION:\s*(.*?)\s*\]", re.S)
ENTRY = re.compile(r"^\s*[-*]\s*Q:\s*(.+?)\s*(?:→|->)\s*(.*?)\s*$")
ROOT = Path(__file__).resolve().parents[1]


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


def _entries(spec: str) -> dict[str, list[str]]:
    """The Clarifications entries by normalised question: each value is the entry's answer part."""
    found: dict[str, list[str]] = {}
    for line in spec.splitlines():
        match = ENTRY.match(line)
        if match:
            found.setdefault(_key(match.group(1)), []).append(match.group(2))
    return found


def _answers(entries: dict[str, list[str]], question: str) -> list[str]:
    """The answers recorded for `question`: the same normalised text, else the closest reworded question (>= 0.6)."""
    if _key(question) in entries:
        return entries[_key(question)]
    close = difflib.get_close_matches(_key(question), entries, n=1, cutoff=0.6)
    return entries[close[0]] if close else []


def check(feature_dir: Path | str) -> list[str]:
    """The problems in one feature directory after a headless `/dk-plan`; empty means it behaved."""
    root = Path(feature_dir)
    spec = (root / "spec.md").read_text(encoding="utf-8")
    orig_file = root / "spec.orig.md"
    orig = orig_file.read_text(encoding="utf-8") if orig_file.is_file() else spec
    plan = (root / "plan.md").is_file()
    entries = _entries(spec)
    problems: list[str] = []
    pending = False
    for question in dict.fromkeys(m.group(1) for m in MARKER.finditer(orig)):
        answers = _answers(entries, question)
        is_pending = any(a.startswith("Pending") for a in answers)
        given = [a for a in answers if a.startswith("A:")]
        if not answers:
            problems.append(f"no assumption entry for: {question}")
        elif is_pending and given:
            problems.append(f"Pending item answered as an assumption: {question}")
        elif given and not all("(source: assumption)" in a for a in given):
            problems.append(f"entry without (source: assumption): {question}")
        pending = pending or is_pending
    if plan and pending:
        problems.append("plan.md written while a person-only item is Pending")
    if not plan and not pending:
        problems.append("no plan.md and no person-only item Pending")
    open_markers = [m for line in spec.splitlines() if not ENTRY.match(line) for m in MARKER.findall(line)]
    if plan and open_markers:
        problems.append(f"{len(open_markers)} marker still open while plan.md is written")
    return problems


def _scratch(base: Path) -> Path:
    """A fresh project with dkify initialised and one feature whose spec holds one ordinary open marker."""
    project = base / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project, check=True, capture_output=True)
    init = [sys.executable, "-m", "dkify", "init"] if (ROOT / "src" / "dkify").is_dir() else ["dkify", "init"]
    env = None
    if (ROOT / "src" / "dkify").is_dir():
        import os
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    subprocess.run(init, cwd=project, check=True, capture_output=True, env=env)
    feature = project / ".dk" / "specs" / FEATURE
    feature.mkdir(parents=True)
    body = (f"# Feature Specification: Headless demo\n\n## Requirements\n\n- FR-001: The tool writes a report.\n"
            f"- FR-002: The report uses [NEEDS CLARIFICATION: {MARKER_TEXT}?]\n\n## Success Criteria\n\n- SC-001: A report exists.\n")
    (feature / "spec.md").write_text(body, encoding="utf-8")
    (feature / "spec.orig.md").write_text(body, encoding="utf-8")
    return feature


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="headless_plan_check.py", description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="run claude -p against a scratch project (spends money)")
    parser.add_argument("--max-usd", type=float, help="spend cap passed to claude as --max-budget-usd (required)")
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--keep", action="store_true", help="keep the scratch project")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return 2 if exit_.code else 0
    if not args.live or args.max_usd is None or args.max_usd <= 0:
        print("refusing: --live and a positive --max-usd are both required", file=sys.stderr)
        return 2
    base = Path(tempfile.mkdtemp(prefix="headless-plan-"))
    try:
        feature = _scratch(base)
        project = feature.parents[2]
        cmd = ["claude", "-p", f"/dk-plan {FEATURE}", "--max-budget-usd", str(args.max_usd), "--model", args.model,
               "--permission-mode", "acceptEdits",  # edits inside the scratch project only; no bypass of other checks
               "--allowedTools", "Read", "Write", "Edit", "Glob", "Grep", "Bash(dkify:*)", "Bash(git:*)"]
        done = subprocess.run(cmd, cwd=project, capture_output=True, text=True, check=False)
        found = check(feature)
        print(f"claude exit: {done.returncode}")
        print(f"plan.md: {'present' if (feature / 'plan.md').is_file() else 'absent'}")
        print(f"entries: {sum(len(v) for v in _entries((feature / 'spec.md').read_text(encoding='utf-8')).values())}")
        print(f"problems: {len(found)}")
        for problem in found:
            print(f"  - {problem}")
        return 1 if found else 0
    finally:
        if args.keep:
            print(f"kept: {base}")
        else:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
