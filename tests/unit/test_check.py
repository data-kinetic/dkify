"""check.py: legs, SKIP rules, and failing closed."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from dkify import check


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    return tmp_path


def _status(legs):
    return {l["leg"]: l["status"] for l in legs}


def test_zero_tags_fails_unless_the_project_says_so(project):
    """dk-os B3 (`tags-ci`): a tags leg that ran no tag is not a pass. 3.7.2 made it a SKIP and exited 0."""
    legs = check.run(project)
    assert _status(legs)["tags"] == "FAIL" and "check.require_tags = false" in legs[2]["detail"]
    assert _status(legs)["sync"] == "SKIP" and "not a git checkout" in legs[1]["detail"]
    (project / ".dk" / "config.toml").write_text(
        '[tags.LOUD]\ntitle = "x"\nseverity = "warn"\nenforce = [{ grep = "x", must = "absent" }]\n')
    assert _status(check.run(project))["tags"] == "FAIL"  # a warn tag is not enforcement either
    (project / ".dk" / "config.toml").write_text('[check]\nrequire_tags = false\n')
    legs = check.run(project)
    assert _status(legs)["tags"] == "SKIP" and "check.require_tags = false" in legs[2]["detail"]
    assert not [l for l in legs if l["status"] == "FAIL"]


def test_dkifys_own_repo_is_not_the_first_project_the_rule_fails(monkeypatch, tmp_path):
    """dkify's repository is a dkify project too, with no principle tag: its rules are its tests. Its config has to
    say so on purpose, or `dkify check` fails in the very checkout the rule was written in."""
    from dkify import config

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    repo = Path(__file__).resolve().parents[2]
    leg = check.leg_tags(repo, {"cfg": config.load(repo)[0]})
    assert "no tag ran" not in leg["detail"], leg


def test_manual_only_active_tag_fails(project):
    (project / ".dk" / "config.toml").write_text('[tags.DEBT]\ntitle = "x"\nenforce = [{ manual = "later" }]\n')
    assert _status(check.run(project))["tags"] == "FAIL"


def test_tag_without_enforce_fails(project):
    (project / ".dk" / "config.toml").write_text('[tags.BAD]\ntitle = "x"\n')
    assert _status(check.run(project))["tags"] == "FAIL"


def test_config_that_does_not_parse_fails_every_leg(project):
    (project / ".dk" / "config.toml").write_text("agents = [\n")
    legs = check.run(project)
    assert all(l["status"] == "FAIL" for l in legs)


def test_leg_exception_fails_closed(project, monkeypatch):
    def boom(project, state):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(check, "LEGS", (("config", check.leg_config), ("tags", boom)))
    legs = check.run(project)
    assert _status(legs)["tags"] == "FAIL" and "kaboom" in legs[1]["detail"]


def test_optional_graph_module_raising_fails_closed(project, monkeypatch):
    (project / ".dk" / "specs" / "001-x").mkdir(parents=True)
    (project / ".dk" / "specs" / "001-x" / "tasks.md").write_text("- [ ] T001 do it\n")
    fake = types.ModuleType("dkify.graph")

    def raising(project, feature):
        raise ValueError("graph broke")

    fake.check = raising
    monkeypatch.setitem(sys.modules, "dkify.graph", fake)
    assert _status(check.run(project))["graph"] == "FAIL"
    fake.check = lambda project, feature: 0
    assert _status(check.run(project))["graph"] == "PASS"
    fake.check = lambda project, feature: [{"severity": "critical", "code": "GRAPH-CYCLE"}]
    assert _status(check.run(project))["graph"] == "FAIL"


def test_harness_module_without_verify_fails(project, monkeypatch):
    monkeypatch.setitem(sys.modules, "dkify.harness", types.ModuleType("dkify.harness"))
    assert _status(check.run(project))["harness"] == "FAIL"


def test_harness_leg_fails_on_a_nested_failed_check(project, monkeypatch):
    """#721/#722: verify() nests lowercase statuses; the leg agrees with `dkify harness verify`."""
    fake = types.ModuleType("dkify.harness")
    report = lambda status: [{"harness": "dataset", "checks": [{"id": "cli-probe", "status": status}, {"id": "x", "status": "pass"}]}]
    monkeypatch.setitem(sys.modules, "dkify.harness", fake)
    fake.verify = lambda project: report("fail")
    leg = [l for l in check.run(project) if l["leg"] == "harness"][0]
    assert leg["status"] == "FAIL" and "dataset: cli-probe" in leg["detail"]
    fake.verify = lambda project: report("n/a")
    assert _status(check.run(project))["harness"] == "PASS"


def test_sync_leg_runs_when_renders_are_committed(project, monkeypatch):
    (project / ".dk" / "config.toml").write_text("commit_renders = true\n")
    import subprocess

    from dkify import scaffold

    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    monkeypatch.setattr(scaffold, "sync", lambda *a, **k: 1)
    assert _status(check.run(project))["sync"] == "FAIL"
    monkeypatch.setattr(scaffold, "sync", lambda *a, **k: 0)
    assert _status(check.run(project))["sync"] == "PASS"
