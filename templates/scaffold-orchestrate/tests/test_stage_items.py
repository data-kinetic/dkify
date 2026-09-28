"""Stage = one Plane work item (DKOSPLAT-60): where a feature's stages come from.

`load_stage_view` reads `dkify feature verify F --json` and falls back to the
stage-status.md headings on any failure, saying which source it used (R5, FR-012).
A fake `dkify` on PATH stands in for each dkify; no network, no creds.
"""

import json
import os
import stat
import textwrap

import pytest

from plane.local import artifacts
from plane.local.artifacts import load_stage_view

STAGE_STATUS = textwrap.dedent("""\
    # Stage Status — demo

    **Current stage pointer**: Stage 2

    Stage 1 ✅  Stage 2 ⏳  Stage 3 ⏳

    ## Stage 1 — Foundation ✅
    ## Stage 2 — Stories ⏳
    ⏳ Stage 3: Polish
""")


def _v2_doc(**stage1):
    s1 = {"id": 1, "title": "Foundation", "state": "closed", "task_ids": ["T001", "T002"],
          "deferred_task_ids": [], "closure": "verified"}
    s1.update(stage1)
    return {"schema": "dk.stage-status.v2", "feature": "demo", "default_branch": "main",
            "stages": [s1,
                       {"id": 2, "title": "Stories", "state": "open", "task_ids": ["T003"],
                        "deferred_task_ids": [], "closure": "open"}]}


@pytest.fixture
def feature_dir(tmp_path):
    d = tmp_path / "proj" / ".dk" / "specs" / "demo"
    d.mkdir(parents=True)
    (d / "stage-status.md").write_text(STAGE_STATUS, encoding="utf-8")
    return str(d)


@pytest.fixture
def fake_dkify(tmp_path, monkeypatch):
    """Install `dkify` ahead of the system dirs on PATH; returns a writer for its body."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join([str(bindir), "/usr/bin", "/bin"]))

    def install(body):
        exe = bindir / "dkify"
        exe.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        return exe
    return install


def _emit(tmp_path, doc):
    out = tmp_path / "view.json"
    out.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return f'echo "$PWD $*" > "{tmp_path}/argv"\ncat "{out}"\n'


def test_dkify_view_supplies_task_ranges_and_evidence_closure(feature_dir, fake_dkify, tmp_path):
    fake_dkify(_emit(tmp_path, _v2_doc()))
    view = load_stage_view(feature_dir)

    assert view.stage_source == "dkify"
    assert view.closure_source == "evidence"
    assert view.task_parents_mapped is True
    assert view.reason is None
    assert [(s.sid, s.title, s.task_ids, s.closure, s.closed) for s in view.stages] == [
        ("1", "Foundation", ["T001", "T002"], "verified", True),
        ("2", "Stories", ["T003"], "open", False),
    ]
    # Run from the project root, for this feature.
    cwd, argv = (tmp_path / "argv").read_text().strip().split(" ", 1)
    assert os.path.realpath(cwd) == os.path.realpath(tmp_path / "proj")
    assert argv == "feature verify demo --json"


def test_claimed_closure_is_reported_not_upgraded(feature_dir, fake_dkify, tmp_path):
    fake_dkify(_emit(tmp_path, _v2_doc(closure="claimed")))
    view = load_stage_view(feature_dir)
    assert view.closure_source == "evidence"
    assert view.stages[0].closure == "claimed"
    assert view.stages[0].closed is True


def test_view_without_closure_uses_the_mark(feature_dir, fake_dkify, tmp_path):
    doc = _v2_doc()
    for s in doc["stages"]:
        del s["closure"]
    fake_dkify(_emit(tmp_path, doc))
    view = load_stage_view(feature_dir)
    assert view.stage_source == "dkify"
    assert view.task_parents_mapped is True
    assert view.closure_source == "mark"
    assert "closure" in view.reason
    assert [s.closed for s in view.stages] == [True, False]


def _assert_headings(view):
    assert view.stage_source == "headings"
    assert view.closure_source == "mark"
    assert view.task_parents_mapped is False
    assert [(s.sid, s.title, s.closed, s.task_ids, s.closure) for s in view.stages] == [
        ("1", "Foundation", True, [], None),
        ("2", "Stories", False, [], None),
        ("3", "Polish", False, [], None),
    ]


def test_no_dkify_on_path_falls_back_to_headings(feature_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason == "dkify not on PATH"


def test_older_dkify_without_feature_verify_falls_back_to_headings(feature_dir, fake_dkify):
    # Before Stage 2 merges, typer rejects the unknown command with exit 2 -- this is
    # its stderr verbatim, usage first and the error boxed.
    fake_dkify(textwrap.dedent("""\
        cat >&2 <<'OUT'
        Usage: dkify feature [OPTIONS] COMMAND [ARGS]...
        Try 'dkify feature --help' for help.
        ╭─ Error ──────────────────────────────────────╮
        │ No such command 'verify'.                    │
        ╰──────────────────────────────────────────────╯
        OUT
        exit 2
    """))
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason == "`dkify feature verify` exited 2: No such command 'verify'."


def test_nonzero_exit_without_stderr_falls_back(feature_dir, fake_dkify):
    fake_dkify("exit 1\n")
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason == "`dkify feature verify` exited 1"


@pytest.mark.parametrize("payload", ["not json", {"schema": "dk.stage-status.v2"},
                                     {"stages": [{"title": "no id"}]}, {"stages": ["x"]}])
def test_unreadable_output_falls_back(feature_dir, fake_dkify, tmp_path, payload):
    fake_dkify(_emit(tmp_path, payload))
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason.startswith("`dkify feature verify --json` output unreadable")


def test_timeout_falls_back(feature_dir, fake_dkify, monkeypatch):
    monkeypatch.setattr(artifacts, "STAGE_VIEW_TIMEOUT", 0.2)
    fake_dkify("sleep 5\n")
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert "timed out" in view.reason


def test_missing_stage_status_is_an_empty_view(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    d = tmp_path / "specs" / "none"
    d.mkdir(parents=True)
    view = load_stage_view(str(d))
    assert view.stages == []
    assert view.stage_source == "headings"
