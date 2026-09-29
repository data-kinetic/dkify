"""DKOSPLAT-77 part B (3.5 port), the core half: a stage's `**Closed by**` evidence is a field
the stage parser reads and `dkify --json stage status` reports (`stage.closed_by`), in 3.0's line
format. /dk-stage writes the line at close; the plane plugin derives closure from it and the
dk-os validator proves the item from main (D005). Planted violation: on 3eb8210 the line was
not a field, so no consumer could see the evidence."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import stage

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
URL = "https://github.com/o/r/actions/runs/1"

STATUS = """\
# Feature 001-demo — Stage Status (as of 2026-09-29)

**Pipeline state**: in-progress
**Current stage pointer**: Stage 3
**Last updated by**: /dk-stage init at 2026-09-29T02:00Z

## Dashboard

Stage 1 ✅  Stage 2 ✅  Stage 3 ⏳

## Stage 1 — Setup ✅

**Entry gate**: spec analysed
**Exit gate type**: code-only-safe
**Exit gate**: tests pass
**Task range**: T001-T002
**PR**: #1
**Merge sha**: —

- ✅ T001 — one
- ✅ T002 — two

## Stage 2 — Build ✅

**Task range**: T003

- ✅ T003 — three

## Stage 3 — Polish ⏳

**Task range**: T004

- ⏳ T004 — four

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

**Next action**: Run /dk-implement for Stage 3.
"""


def git(root: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env={**os.environ, **ENV})
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "p"
    feature = root / ".dk" / "specs" / "001-demo"
    feature.mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (feature / "stage-status.md").write_text(STATUS)
    (feature / "tasks.md").write_text("## Phase 1 — Build\n\n" + "".join(
        f"- [{'x' if n < 4 else ' '}] T00{n} Task {n} — `f{n}.py`\n" for n in range(1, 5)))
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    return root


def status(root: Path, n: int) -> dict:
    env = {**os.environ, "DKIFY_HOME": str(root.parent / "home"), "DKIFY_NO_EVENTS": "1"}
    out = subprocess.run([sys.executable, "-m", "dkify", "--json", "stage", "status", "--feature", "001-demo",
                          "--stage", str(n)], cwd=root, capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stdout + out.stderr
    return json.loads(out.stdout.splitlines()[-1])


def test_closed_by_is_a_field_stage_status_reports(project):  # the planted violation
    sha = git(project, "rev-parse", "HEAD")
    line = f"**Closed by**: {sha} · CI {URL} · success · recorded 2026-09-29T09:00:00Z · source: gh"
    path = project / ".dk/specs/001-demo/stage-status.md"
    path.write_text(path.read_text().replace("**Merge sha**: —", f"**Merge sha**: {sha}\n{line}"))
    doc = status(project, 1)
    assert doc["stage"]["closed_by"] == line.split(": ", 1)[1] and doc["stage"]["closed"] is True
    assert [t["id"] for t in doc["tasks"]] == ["T001", "T002"]
    assert "closed_by" not in status(project, 2)["stage"]  # no line, no field: nothing is synthesized


def test_a_closed_by_line_does_not_end_the_stage_block(project):
    """Rows after the line still belong to the stage (the parser treats it like every other field)."""
    path = project / ".dk/specs/001-demo/stage-status.md"
    path.write_text(path.read_text().replace("**PR**: #1", "**PR**: #1\n**Closed by**: x"))
    sf = stage.load(project / ".dk" / "specs" / "001-demo")
    assert sf.stage(1).fields["closed_by"] == "x" and sf.stage(1).fields["merge_sha"] == "—"
