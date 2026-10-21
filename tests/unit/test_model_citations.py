"""What 742 adds to the product model of v3.9 (`src/dkify/ground.py`): a `**Tests**:` entry must name a real test, a
`[model:mid]` lane marker is not a citation, an overlap is reported from a detached checkout (CI's), and `model show`
names the spec that last changed a node. Throwaway git repositories; v3.9's own tests are `test_ground_model.py`."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dkify import cli, ground


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root: Path, msg: str = "c") -> str:
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    root = tmp_path / "repo"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (root / "src").mkdir()
    (root / "src" / "a.py").write_text("A = 1\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    commit(root, "base")
    monkeypatch.chdir(root)
    return root


def node(root: Path, nid: str, cites: str, tests: str = "") -> Path:
    path = root / ".dk" / "model" / f"{nid}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {nid}\n\nWhat it does.\n\n**Cites**: {cites}\n**Tests**: {tests}\n")
    return path


def render(root: Path) -> None:
    index = root / ".dk" / "model" / "INDEX.md"
    index.write_text(ground.index(root, index.read_text() if index.is_file() else ""))


def run(*argv: str, capsys, human: bool = False) -> tuple[int, dict | str]:
    capsys.readouterr()
    code = cli.main([*(() if human else ("--json",)), *argv])
    out = capsys.readouterr().out
    if human:
        return code, out
    lines = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    return code, next((line for line in lines if line.get("event") == "result"), {})


def two_specs(root: Path, first: str, second: str) -> None:
    """Two open features, 001-first and 002-second, each with a spec that holds the given text."""
    node(root, "jobs/digest", "src/a.py")
    render(root)
    base = commit(root, "model")
    for feat, text in (("001-first", first), ("002-second", second)):
        git(root, "switch", "-qc", feat, base)
        (root / ".dk" / "specs" / feat).mkdir(parents=True)
        (root / ".dk" / "specs" / feat / "spec.md").write_text(f"# {feat}\n\n{text}\n")
        commit(root, feat)
    git(root, "switch", "-q", "001-first")


def test_tests_entries_must_resolve(repo):
    """FR-006, SC-006: an entry that names no file, or a file without the test, is a finding; the real test is not."""
    node(repo, "jobs/digest", "src/a.py", "tests/test_a.py::test_digest")
    render(repo)
    commit(repo, "node")
    finding = "jobs/digest: **Tests** names tests/test_a.py::test_digest, which is not there"
    assert finding in ground.findings(repo)[0]  # no such file
    (repo / "tests").mkdir()
    (repo / "tests" / "test_a.py").write_text("def test_other():\n    pass\n")
    assert finding in ground.findings(repo)[0]  # the file has no such test
    (repo / "tests" / "test_a.py").write_text("def test_digest():\n    pass\n")
    assert [f for f in ground.findings(repo)[0] if "**Tests**" in f] == []


def test_a_lane_marker_is_not_a_citation(repo):
    """FR-007, SC-003: two specs that quote the lane marker `[model:mid]` and cite no node do not warn about each other."""
    two_specs(repo, "The row runs on [model:mid].", "The row runs on [model:mid] too.")
    assert ground.findings(repo)[1] == []


def test_a_detached_checkout_reports_the_overlap(repo):
    """FR-010, SC-002: CI checks out a detached merge ref, so no branch names the feature; the overlap is still found."""
    two_specs(repo, "Changes [model: jobs/digest].", "Relies on [model: jobs/digest].")
    git(repo, "switch", "-q", "--detach")
    warns = ground.findings(repo)[1]
    assert warns == ["[model: jobs/digest] is cited by 001-first on HEAD and by 002-second on 002-second"]


def test_the_feature_branch_overlap_still_warns(repo):
    """FR-010, the control: the same two branches, checked from a feature branch, warn as on v3.9."""
    two_specs(repo, "Changes [model: jobs/digest].", "Relies on [model: jobs/digest].")
    warns = ground.findings(repo)[1]
    assert warns == ["[model: jobs/digest] is cited by 001-first on 001-first and by 002-second on 002-second"]


@pytest.mark.parametrize("count", [2, 3])
def test_detached_checkout_keeps_every_changed_features_overlap(repo, count):
    """FR-010, SC-002: every changed pair and every changed/outside pair is reported once."""
    node(repo, "jobs/digest", "src/a.py")
    render(repo)
    base = commit(repo, "model")
    git(repo, "switch", "-qc", "009-outside")
    outside = repo / ".dk/specs/009-outside/spec.md"
    outside.parent.mkdir(parents=True)
    outside.write_text("Relies on [model: jobs/digest].\n")
    commit(repo, "outside spec")
    git(repo, "switch", "-q", "--detach", base)
    features = [f"{i:03d}-change" for i in range(1, count + 1)]
    for feature in [*features, "008-control"]:
        spec = repo / ".dk/specs" / feature / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text("[model: jobs/other]\n" if feature == "008-control" else
                        "[model: jobs/digest] [model: jobs/digest]\n")
    commit(repo, "several changed specs")
    fails, warns = ground.findings(repo)
    expected = {f"[model: jobs/digest] is cited by {first} on HEAD and by {second} on HEAD"
                for first in features for second in features if first < second}
    expected |= {f"[model: jobs/digest] is cited by {feature} on HEAD and by 009-outside on 009-outside"
                 for feature in features}
    assert fails == []
    assert set(warns) == expected and len(warns) == len(expected)


def test_show_names_the_spec_that_last_changed_a_node(repo, capsys):
    """FR-012, SC-006: a node committed with a spec folder names it; a node committed alone says not recorded."""
    node(repo, "jobs/digest", "src/a.py")
    (repo / ".dk" / "specs" / "004-digest").mkdir(parents=True)
    (repo / ".dk" / "specs" / "004-digest" / "tasks.md").write_text("# Tasks\n")
    commit(repo, "T001: the digest node")
    node(repo, "web/login", "src/a.py")
    commit(repo, "a node alone")
    code, out = run("model", "show", capsys=capsys)
    assert code == 0 and {n["id"]: n["spec"] for n in out["nodes"]} == {"jobs/digest": "004-digest", "web/login": None}
    human = run("model", "show", capsys=capsys, human=True)[1]
    assert "spec: 004-digest" in human and "spec: not recorded" in human
