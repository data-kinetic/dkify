"""dkify#704: a live branch on origin that this clone has not fetched is named in a warning, never skipped."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from _entries import env, git, project  # noqa: F401
from dkify import emit, features
from test_feature_numbers import push_spec, with_origin

RED = pytest.mark.xfail(strict=True, reason="#704: red until T007")


def _text(captured) -> str:
    return captured.out + captured.err


@RED
def test_an_unfetched_head_is_named(project, tmp_path, capsys):
    _, other = with_origin(project, tmp_path)
    push_spec(other, "topic/y", "009-y")
    assert features.create(project, "mine", branch=False)["feature"].endswith("-mine")  # still created
    text = _text(capsys.readouterr())
    assert text.count("has not fetched") == 1
    assert "topic/y" in text and "fetch to check it" in text


@RED
def test_the_unfetched_warning_carries_the_names_in_json(project, tmp_path, capsys):
    _, other = with_origin(project, tmp_path)
    push_spec(other, "topic/y", "009-y")
    emit.configure(json_mode=True, project=project)
    features.create(project, "mine", branch=False)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    warnings = [e for e in events if e["event"] == "warning" and "has not fetched" in e["message"]]
    assert len(warnings) == 1 and warnings[0]["branches"] == ["topic/y"]


def test_a_fetched_clone_gets_no_unfetched_warning(project, tmp_path, capsys):
    _, other = with_origin(project, tmp_path)
    push_spec(other, "topic/y", "009-y")
    git(project, "fetch", "-q", "origin")
    features.create(project, "mine", branch=False)
    assert "has not fetched" not in _text(capsys.readouterr())


def test_offline_gives_no_unfetched_warning(project, capsys):
    git(project, "remote", "add", "origin", "/nonexistent/remote.git")
    features.create(project, "first", branch=False)
    text = _text(capsys.readouterr())
    assert "checked against this clone only" in text and "has not fetched" not in text


@pytest.mark.xfail(strict=True, reason="#704: red until T008")
def test_dk_specify_fetches_before_feature_new():
    body = (Path(features.__file__).parent / "share" / "commands" / "dk-specify.md").read_text()
    assert "git fetch origin" in body and "not fetched" in body
    assert body.index("git fetch origin") < body.index("dkify --json feature new")
