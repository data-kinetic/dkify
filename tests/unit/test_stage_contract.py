"""DKOSPLAT-60 (3.5 port), core half: the Plane plugin reads stages ONLY through
`dkify --json stage verify` (dk.stage-status.v2). This pins the fields it consumes, the ones
#501's `artifacts.load_stage_view` reads, so a core change that drops one fails here, not in
the plugin at runtime. The plugin itself lives in dkify-marketplace-private (blocker B2)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "stage-status" / "three-stage"
CONSUMED = {"id": int, "title": str, "task_ids": list, "closure": str}  # the plugin's stage reader
ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def load_stage_view(doc: dict) -> list[dict]:
    """What the plugin does with the document: one work item per stage, keyed stage:F/<n>."""
    if doc.get("schema") != "dk.stage-status.v2":
        raise ValueError(f"unsupported stage view {doc.get('schema')!r}")
    items = []
    for s in doc["stages"]:
        missing = [k for k, kind in CONSUMED.items() if not isinstance(s.get(k), kind)]
        if missing:
            raise ValueError(f"stage {s.get('id')}: missing {missing}")
        items.append({"ref": f"stage:{doc['feature']}/{s['id']}", "name": f"{doc['feature']} · Stage {s['id']} — {s['title']}",
                      "tasks": s["task_ids"], "verifying": s["closure"] == "verified"})
    return items


@pytest.fixture
def view(tmp_path: Path) -> dict:
    root = tmp_path / "p"
    feature = root / ".dk" / "specs" / "001-three"
    shutil.copytree(FIXTURE, feature)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True,  # noqa: E731
                                    env={**os.environ, **ENV}).stdout.strip()
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")
    status = feature / "stage-status.md"
    status.write_text(status.read_text().replace("@SHA@", git("rev-parse", "HEAD")))
    out = subprocess.run([sys.executable, "-m", "dkify", "--json", "stage", "verify", "--feature", "001-three"],
                         cwd=root, capture_output=True, text=True,
                         env={**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "DKIFY_NO_EVENTS": "1"})
    assert out.returncode == 0, out.stdout + out.stderr
    return json.loads(out.stdout.splitlines()[-1])


def test_the_plugin_reads_every_stage_from_real_output(view):
    items = load_stage_view(view)
    assert [i["ref"] for i in items] == ["stage:001-three/1", "stage:001-three/2", "stage:001-three/3"]
    assert [i["tasks"] for i in items] == [["T001", "T002", "T003"], ["T004", "T005", "T006"], ["T007"]]
    assert [i["verifying"] for i in items] == [True, False, False]  # merged + verified → Verifying, never Done
    assert view["stages"][1]["deferred_task_ids"] == ["T006"]


@pytest.mark.parametrize("field", sorted(CONSUMED))
def test_dropping_a_consumed_field_breaks_the_contract(view, field):  # the planted violation
    del view["stages"][0][field]
    with pytest.raises(ValueError, match=field):
        load_stage_view(view)
