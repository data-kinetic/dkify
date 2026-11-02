"""`dkify feature new --brief`: the intent is checked before a feature exists.

The gate is only worth anything if it is the *same* verdict as `dkify intent check`: a brief refused by the check
must be refused here, with the same code, and the refusal must leave no directory behind to plan into.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PASSING = """\
---
id: "001"
title: "Small thing gets done"
kind: "feature"
status: "ready"
owner: "Test"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "one PR"
features: []
---
# Intent: small thing
## Outcome
Do the thing.
## Users and situation
When it is needed, someone wants it, so they can.
## Current state (verified)
- It is missing (checked: `ls`).
## Workstreams
### W1. The thing exists (P1)
- **Problem:** nothing does it today.
- **Do:** add it.
- **Don't:** add more than it.
- **Done when:** `test_thing` passes.
- **Risk:** none.
## Out of scope
Everything else.
## Known answers
- Nothing was asked.
## Decisions only a person makes
None.
## Verification
The thing works.
"""


def _project(tmp_path: Path) -> Path:
    (tmp_path / ".dk" / "intents").mkdir(parents=True)
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    return tmp_path


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "dkify", *args], cwd=project,
                          env={**os.environ, "DKIFY_HOME": str(project / "home")},
                          capture_output=True, text=True, timeout=120)


def test_a_refused_brief_writes_no_feature(tmp_path):
    project = _project(tmp_path)
    brief = project / ".dk" / "intents" / "001-big.md"
    brief.write_text(PASSING.replace('appetite: "one PR"', 'appetite: "six months"'))
    checked = _run(project, "--json", "intent", "check", "001")
    created = _run(project, "--json", "feature", "new", "probe", "--brief", str(brief), "--no-branch")

    assert checked.returncode == 1 and created.returncode == 1
    assert "intent.appetite" in checked.stdout and "intent.appetite" in created.stdout
    assert not (project / ".dk" / "specs").exists()


def test_a_passing_brief_creates_the_feature(tmp_path):
    project = _project(tmp_path)
    brief = project / ".dk" / "intents" / "001-small.md"
    brief.write_text(PASSING)
    assert _run(project, "--json", "intent", "check", "001").returncode == 0

    done = _run(project, "--json", "feature", "new", "probe", "--brief", str(brief), "--no-branch")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (project / ".dk" / "specs" / "001-probe").is_dir()


def test_a_missing_brief_is_refused(tmp_path):
    project = _project(tmp_path)

    done = _run(project, "--json", "feature", "new", "probe", "--brief", str(project / "nope.md"), "--no-branch")
    assert done.returncode == 2, "the contract gives an unreadable brief exit 2, not a refusal's 1"
    assert "nope.md" in (done.stdout + done.stderr)
    assert not (project / ".dk" / "specs").exists()


def test_brief_belongs_to_new_only(tmp_path):
    project = _project(tmp_path)
    (project / ".dk" / "specs" / "001-probe").mkdir(parents=True)

    done = _run(project, "--json", "feature", "use", "001-probe", "--brief", "x.md")
    assert done.returncode == 2 and "--brief belongs to `feature new`" in (done.stdout + done.stderr)
