"""DKOSPLAT-60 (3.5 port), core half: the plane plugin (dkify-marketplace-private) builds its
stage view from `dkify --json stage status` (D005): the stage numbers from `dashboard[]`, then
per stage `stage.{number, title, closed, closed_by}` and `tasks[].id`. It derives closure from
`closed_by` itself. This pins exactly those fields on real output, so a core change that drops
one fails here, not in the plugin at runtime."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "stage-status" / "three-stage"
CONSUMED = {"number": int, "title": str, "closed": bool}  # per stage; closed_by is present only with evidence
ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def load_stage_view(status) -> list[dict]:
    """What the plugin does: one work item per stage, keyed stage:F/<n>, with its task ids and evidence."""
    first = status(None)
    items = []
    for n in [d["number"] for d in first["dashboard"]]:
        doc = status(n)
        missing = [k for k, kind in CONSUMED.items() if not isinstance(doc["stage"].get(k), kind)]
        if missing or not all(isinstance(t.get("id"), str) for t in doc["tasks"]):
            raise ValueError(f"stage {n}: missing {missing or 'tasks[].id'}")
        s = doc["stage"]
        items.append({"ref": f"stage:{doc['feature']}/{s['number']}", "title": s["title"], "closed": s["closed"],
                      "tasks": [t["id"] for t in doc["tasks"]], "closed_by": s.get("closed_by")})
    return items


@pytest.fixture
def status(tmp_path: Path):
    root = tmp_path / "p"
    feature = root / ".dk" / "specs" / "001-three"
    shutil.copytree(FIXTURE, feature)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True,  # noqa: E731
                                    env={**os.environ, **ENV}).stdout.strip()
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")
    path = feature / "stage-status.md"
    path.write_text(path.read_text().replace("@SHA@", git("rev-parse", "HEAD")))

    def run(n: int | None) -> dict:
        argv = [sys.executable, "-m", "dkify", "--json", "stage", "status", "--feature", "001-three"]
        out = subprocess.run(argv + (["--stage", str(n)] if n else []), cwd=root, capture_output=True, text=True,
                             env={**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "DKIFY_NO_EVENTS": "1"})
        assert out.returncode == 0, out.stdout + out.stderr
        return json.loads(out.stdout.splitlines()[-1])
    return run


def test_the_plugin_reads_every_stage_from_real_output(status):
    items = load_stage_view(status)
    assert [i["ref"] for i in items] == ["stage:001-three/1", "stage:001-three/2", "stage:001-three/3"]
    assert [i["tasks"] for i in items] == [["T001", "T002", "T003"], ["T004", "T005", "T006"], ["T007"]]
    assert [i["closed"] for i in items] == [True, False, False]
    assert items[0]["closed_by"].split(" · ")[1:3] == ["CI https://github.com/o/r/actions/runs/11", "success"]
    assert items[1]["closed_by"] is None  # no evidence line, no field


@pytest.mark.parametrize("field", sorted(CONSUMED))
def test_dropping_a_consumed_field_breaks_the_contract(status, field):  # the planted violation
    def broken(n):
        doc = status(n)
        doc["stage"].pop(field, None)
        return doc
    with pytest.raises(ValueError, match=field):
        load_stage_view(broken)
