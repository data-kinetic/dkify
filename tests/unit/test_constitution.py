"""The 3-tier constitution, its Impact Scores, and `constitution show|recommend|apply` (FR-023, FR-024)."""

from __future__ import annotations

import argparse
import json

import pytest

from dkify import constitution, emit, scaffold, tags

IDS = [f"C-{i:02d}" for i in range(1, 11)]


@pytest.fixture
def env(tmp_path, monkeypatch):
    home, project = tmp_path / "dkhome", tmp_path / "proj"
    (project / ".dk" / "memory").mkdir(parents=True)
    (project / ".dk" / "config.toml").write_text("")
    monkeypatch.setenv("DKIFY_HOME", str(home))
    monkeypatch.chdir(project)
    monkeypatch.setattr(emit, "JSON", True)
    return home, project


def run(fn, capsys, **kw):
    code = fn(argparse.Namespace(**kw))
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return code, next((o for o in out if o.get("event") == "result"), None)


def test_tiers_resolve_repo_over_machine_over_packaged(env):
    home, project = env
    assert constitution.locate(project)[0] == "packaged"
    home.mkdir()
    (home / "constitution.md").write_text("machine")
    assert constitution.locate(project) == ("machine", home / "constitution.md")
    (project / ".dk" / "memory" / "constitution.md").write_text("repo")
    assert constitution.locate(project)[0] == "repo"


def test_setup_installs_when_missing_and_keeps_an_edited_copy(env):
    home, _ = env
    assert scaffold.setup() == 0
    assert (home / "constitution.md").read_text().count("### C-") == 10
    (home / "constitution.md").write_text("mine\n")
    assert scaffold.setup() == 0
    assert (home / "constitution.md").read_text() == "mine\n"


def test_show_scores_lists_ten_principles_with_null_for_no_data(env, capsys):
    code, res = run(constitution.cmd_show, capsys, scores=True)
    assert code == 0 and res["schema"] == "dk.constitution.v1" and res["source"] == "packaged"
    assert [p["id"] for p in res["principles"]] == IDS
    p = res["principles"][1]
    assert p["binding"] == "MEMHY" and p["active"] is False and p["fleet_score"] is None
    assert p["dimensions"]["prevention"] is None and p["dimensions"]["reliability"] is None
    assert p["score"] == 0.0  # only detection has data: tag inactive
    gate = res["principles"][-1]
    assert gate["kind"] == "gate" and gate["score"] is None  # no dimension has data


def test_show_without_scores_omits_them(env, capsys):
    _, res = run(constitution.cmd_show, capsys, scores=False)
    assert "score" not in res["principles"][0]


def test_score_renormalises_over_present_dimensions():
    assert constitution.score({"prevention": None, "detection": 100.0, "reliability": 50.0, "verification": None}) \
        == round((25 * 100 + 20 * 50) / 45, 1)
    assert constitution.score({k: None for k in constitution.WEIGHTS}) is None


def test_ops_constitution_json_gives_the_fleet_score(env, capsys):
    _, project = env
    ops = project / ".dk" / "runs" / "ops"
    ops.mkdir(parents=True)
    (ops / "constitution.json").write_text(json.dumps({"schema": "x", "principles": [{"id": "C-02", "score": 88}]}))
    _, res = run(constitution.cmd_show, capsys, scores=True)
    assert {p["id"]: p["fleet_score"] for p in res["principles"]}["C-02"] == 88
    assert res["principles"][0]["fleet_score"] is None


def test_recommend_lists_inactive_tags_and_apply_removes_one(env, capsys):
    _, res = run(constitution.cmd_recommend, capsys)
    assert [p["id"] for p in res["recommended"]] == ["C-02", "C-03", "C-05", "C-07", "C-08"]  # the tag-bound ones
    assert res["recommended"][0]["command"] == "dkify constitution apply C-02"
    code, _ = run(constitution.cmd_apply, capsys, id="C-02")
    assert code == 0
    _, res = run(constitution.cmd_recommend, capsys)
    assert "C-02" not in [p["id"] for p in res["recommended"]]


def test_apply_adds_the_tag_and_runs_its_self_test(env, capsys, monkeypatch):
    _, project = env
    seen = []
    real = tags.self_test
    monkeypatch.setattr(tags, "self_test", lambda only=None: seen.append(only) or real(only))
    code, res = run(constitution.cmd_apply, capsys, id="c-05")
    assert code == 0 and res["tag"] == "NSHLL" and res["self_test_ok"] is True and seen == [["NSHLL"]]
    assert "[tags.NSHLL]" in (project / ".dk" / "config.toml").read_text()


def test_a_principle_with_two_tags_is_active_only_when_both_are(env, capsys, monkeypatch):
    _, project = env
    seen = []
    real = tags.self_test
    monkeypatch.setattr(tags, "self_test", lambda only=None: seen.append(only) or real(only))
    _, res = run(constitution.cmd_show, capsys, scores=False)
    c03 = next(p for p in res["principles"] if p["id"] == "C-03")
    assert c03["tags"] == ["NOLOG", "SECRT"] and c03["gate"] == "gate output redaction" and c03["active"] is False
    code, res = run(constitution.cmd_apply, capsys, id="C-03")
    assert code == 0 and res["tags"] == ["NOLOG", "SECRT"] and seen == [["NOLOG", "SECRT"]]
    text = (project / ".dk" / "config.toml").read_text()
    assert "[tags.NOLOG]" in text and "[tags.SECRT]" in text
    _, res = run(constitution.cmd_show, capsys, scores=False)
    assert next(p for p in res["principles"] if p["id"] == "C-03")["active"] is True


def test_apply_exits_1_when_the_self_test_fails(env, capsys, monkeypatch):
    monkeypatch.setattr(tags, "self_test", lambda only=None: [{"id": "NOLOG", "control_ok": True, "violation_ok": False}])
    code, res = run(constitution.cmd_apply, capsys, id="C-02")
    assert code == 1 and res["self_test_ok"] is False


def test_apply_on_a_gate_bound_principle_exits_2(env, capsys):
    _, project = env
    code, _ = run(constitution.cmd_apply, capsys, id="C-09")
    assert code == 2 and "tags" not in (project / ".dk" / "config.toml").read_text()
    assert run(constitution.cmd_apply, capsys, id="C-99")[0] == 2
