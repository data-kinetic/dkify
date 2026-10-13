"""DKOSPLAT-60 (3.5 port), core half: core's `dkify --json stage status` must keep answering the
plane plugin with what the plugin captured (tests/fixtures/stage-status/plane-plugin/, the same bytes
the plugin keeps in data-kinetic/dk-harnesses `plugins/plane`). The plugin builds its stage view from
these fields; nothing of the plugin's loader is repeated here, only the fields and values it reads."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "stage-status"
ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
READ_TOP = ("feature", "pipeline_state", "current_stage", "next_action")
READ_STAGE = ("number", "title", "glyph", "closed", "closed_by", "entry_gate", "exit_gate_type", "exit_gate", "deferred")


def consumed(doc: dict) -> dict:
    """The plugin's reads (dk_plugin_plane/stage/view.py): the top fields, the dashboard numbers, each stage's fields, the task ids."""
    return {**{k: doc.get(k) for k in READ_TOP}, "dashboard": [d.get("number") for d in doc.get("dashboard", [])],
            "stage": {k: doc["stage"].get(k) for k in READ_STAGE}, "tasks": [t.get("id") for t in doc.get("tasks", [])]}


@pytest.fixture(scope="module")
def core(tmp_path_factory) -> dict:
    """Real core output for the dashboard call and each stage, with the repo's HEAD written back as @SHA@."""
    root = tmp_path_factory.mktemp("c") / "p"
    feature = root / ".dk" / "specs" / "001-three"
    shutil.copytree(FIXTURES / "three-stage", feature)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True,  # noqa: E731
                                    env={**os.environ, **ENV}).stdout.strip()
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")
    sha = git("rev-parse", "HEAD")
    (feature / "stage-status.md").write_text((feature / "stage-status.md").read_text().replace("@SHA@", sha))
    out = {}
    for n in ("pointer", "1", "2", "3"):
        argv = [sys.executable, "-m", "dkify", "--json", "stage", "status", "--feature", "001-three"]
        run = subprocess.run(argv + ([] if n == "pointer" else ["--stage", n]), cwd=root, capture_output=True, text=True,
                             env={**os.environ, "DKIFY_HOME": str(root.parent / "home"), "DKIFY_NO_EVENTS": "1"})
        assert run.returncode == 0, run.stdout + run.stderr
        out[n] = json.loads(run.stdout.splitlines()[-1].replace(sha, "@SHA@"))
    return out


@pytest.mark.parametrize("n", ["pointer", "1", "2", "3"])
def test_core_answers_what_the_plugin_captured(core, n):  # the planted violation is core dropping a read
    captured = json.loads((FIXTURES / "plane-plugin" / f"{n}.ndjson").read_text())
    assert consumed(core[n]) == consumed(captured)
