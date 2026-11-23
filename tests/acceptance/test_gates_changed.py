"""`gates run` on a documentation-only change, through the CLI (FR-003, FR-010, SC-005).

A person pushing a docs change should see the code gates skipped by their own declaration, the run green, and the skip
named — not a fast green that reads as if everything was checked.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CONFIG = '''agents = ["claude"]

[gates]
preset = "none"
extra = [
  { name = "py-only", run = "sh -c 'touch PY_RAN'", timeout_s = 30, changed_only = [".py"] },
  { name = "always", run = "sh -c 'touch ALL_RAN'", timeout_s = 30 },
]
'''


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", *args], cwd=root,
                   check=True, capture_output=True)


def project(tmp_path: Path) -> Path:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text(CONFIG)
    (tmp_path / "notes.md").write_text("first\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "dkify", *args], cwd=root,
                          env={**os.environ, "DKIFY_HOME": str(root / "home")}, capture_output=True, text=True,
                          timeout=180)


def test_a_docs_only_change_skips_the_code_gate_and_says_so(tmp_path):
    root = project(tmp_path)
    (root / "notes.md").write_text("second\n")

    done = run(root, "--json", "gates", "run")

    assert done.returncode == 0, done.stdout + done.stderr
    payload = next(json.loads(line) for line in done.stdout.splitlines()
                   if line.startswith("{") and '"event": "result"' in line)
    by_gate = {gate["name"]: gate for gate in payload["gates"]}
    assert by_gate["py-only"]["outcome"] == "skipped"
    assert by_gate["always"]["outcome"] == "pass"
    assert payload["skipped"] == 1, "the run's own count names the skip"
    assert not (root / "PY_RAN").exists(), "a skipped gate ran no command"
    assert (root / "ALL_RAN").exists()


def test_the_human_line_names_the_skip_and_its_scope(tmp_path):
    root = project(tmp_path)
    (root / "notes.md").write_text("second\n")

    done = run(root, "gates", "run")

    assert done.returncode == 0
    assert "SKIPPED" in done.stdout and "no changed file matches .py" in done.stdout


def test_a_code_change_runs_both_gates(tmp_path):
    root = project(tmp_path)
    (root / "tool.py").write_text("x = 1\n")
    git(root, "add", "-A")

    done = run(root, "--json", "gates", "run")

    assert done.returncode == 0, done.stdout + done.stderr
    payload = next(json.loads(line) for line in done.stdout.splitlines()
                   if line.startswith("{") and '"event": "result"' in line)
    assert {gate["name"]: gate["outcome"] for gate in payload["gates"]} == {"py-only": "pass", "always": "pass", "tags": "pass"}
    assert (root / "PY_RAN").exists()
