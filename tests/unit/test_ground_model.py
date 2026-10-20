"""Grounding notes (#710, FR-028) and the product model (#711, FR-029): `dkify ground status`,
`dkify model init|render|show` and check's model leg, in throwaway git repos."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dkify import check, cli, ground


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
    (root / "src" / "b.py").write_text("B = 1\n")
    (root / "fixtures").mkdir()
    (root / "fixtures" / "api.json").write_text("{}\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    commit(root, "base")
    monkeypatch.chdir(root)
    return root


def run(*argv: str, capsys) -> tuple[int, dict]:
    capsys.readouterr()
    code = cli.main(["--json", *argv])
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]
    return code, next((l for l in lines if l.get("event") == "result"), {})


def note(root: Path, sha: str) -> None:
    (root / ".dk" / "ground").mkdir(exist_ok=True)
    (root / ".dk" / "ground" / "api.md").write_text(
        "# api\n\nProse is not a fact.\n\n"
        f"- a holds A [src: src/a.py::A @ {sha}]\n"
        f"- b holds B [src: src/b.py, src/ @ {sha}]\n"
        f"- the remote answers {{}} [probe: fixtures/api.json @ {sha}]\n"
        "- nobody checked this [src: src/a.py @ 0123abcd]\n")


def test_ground_status_fresh_stale_unverifiable_and_probe(repo, capsys):
    """FR-028: a fact whose cited file changed between its commit and HEAD is stale; an unknown sha is unverifiable."""
    assert run("ground", "status", capsys=capsys)[0] == 3  # no .dk/ground: nothing to check
    note(repo, git(repo, "rev-parse", "HEAD"))
    code, out = run("ground", "status", capsys=capsys)
    area = out["areas"][0]
    assert code == 0 and area["facts"] == 4 and area["stale"] == []
    assert [f["line"] for f in area["unverifiable"]] == [8]
    (repo / "src" / "b.py").write_text("B = 2\n")
    (repo / "fixtures" / "api.json").write_text('{"x": 1}\n')
    commit(repo)
    code, out = run("ground", "status", "api", capsys=capsys)
    stale = out["areas"][0]["stale"]
    assert code == 1 and [f["fact"] for f in stale] == ["b holds B", "the remote answers {}"]
    assert stale[0]["paths"] == ["src/b.py", "src/"] and stale[1]["kind"] == "probe"
    assert run("ground", "status", "nope", capsys=capsys)[0] == 2


def node(root: Path, nid: str, cites: str, tests: str = "") -> Path:
    path = root / ".dk" / "model" / f"{nid}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {nid}\n\nWhat it does.\n\n**Cites**: {cites}\n**Tests**: {tests}\n")
    return path


def test_model_init_render_and_check_after_a_hand_edit(repo, capsys):
    """FR-029: init seeds the model; render regenerates INDEX.md; --check reports a generated section edited by hand."""
    assert run("model", "init", capsys=capsys)[0] == 0
    assert (repo / ".dk" / "model" / "README.md").is_file() and (repo / ".dk" / "model" / "example" / "node.md").is_file()
    assert run("model", "init", capsys=capsys)[0] == 2  # refuses to overwrite
    assert run("model", "render", "--check", capsys=capsys)[0] == 0
    node(repo, "jobs/digest", "src/a.py, src/", "tests/test_a.py::test_digest")
    assert run("model", "render", "--check", capsys=capsys)[0] == 1  # a new node: the index is stale
    assert run("model", "render", capsys=capsys)[0] == 0
    index = (repo / ".dk" / "model" / "INDEX.md")
    assert "| `jobs/digest` | `src/a.py`, `src/` | `tests/test_a.py::test_digest` |" in index.read_text()
    index.write_text(index.read_text().replace("jobs/digest", "jobs/other") + "\nnotes kept outside the markers\n")
    assert run("model", "render", "--check", capsys=capsys)[0] == 1
    run("model", "render", capsys=capsys)
    assert "notes kept outside the markers" in index.read_text() and "`jobs/digest`" in index.read_text()


def _model_leg(root: Path) -> dict:
    return next(l for l in check.run(root) if l["leg"] == "model")


def test_check_leg_skips_fails_on_drift_and_passes_with_the_node(repo, capsys):
    """FR-029: a branch changing a node's cited code without the node fails `dkify check`; touching the node passes."""
    assert _model_leg(repo)["status"] == "SKIP"
    node(repo, "jobs/digest", "src/")
    run("model", "render", capsys=capsys)
    commit(repo, "model")
    assert _model_leg(repo)["status"] == "PASS"
    git(repo, "switch", "-qc", "001-change")
    (repo / "src" / "a.py").write_text("A = 2\n")
    commit(repo, "change a")
    leg = _model_leg(repo)
    assert leg["status"] == "FAIL" and "jobs/digest" in leg["detail"] and "src/a.py" in leg["detail"]
    node(repo, "jobs/digest", "src/").write_text("# jobs/digest\n\nNow A is 2.\n\n**Cites**: src/\n")
    commit(repo, "node too")
    assert _model_leg(repo)["status"] == "PASS"
    (repo / ".dk" / "model" / "INDEX.md").write_text("hand-made\n")
    assert _model_leg(repo)["status"] == "FAIL"


def test_cross_branch_citation_names_both_branches(repo, capsys):
    """FR-029: two open branches whose specs cite the same node are reported, naming both (refs read offline)."""
    node(repo, "jobs/digest", "src/a.py")
    run("model", "render", capsys=capsys)
    base = commit(repo, "model")
    for feat in ("001-first", "003-remote", "002-second"):
        git(repo, "switch", "-qc", feat, base)
        (repo / ".dk" / "specs" / feat).mkdir(parents=True)
        (repo / ".dk" / "specs" / feat / "spec.md").write_text(f"# {feat}\n\nChanges [model: jobs/digest].\n")
        commit(repo, feat)
    git(repo, "update-ref", "refs/remotes/origin/003-remote", "003-remote")  # only remote-tracking: never fetched
    git(repo, "branch", "-qD", "003-remote")
    fails, warns = ground.findings(repo)
    assert fails == [] and len(warns) == 2
    assert all("002-second" in w and "jobs/digest" in w for w in warns)
    assert any(" 001-first" in w for w in warns) and any("origin/003-remote" in w for w in warns)
    leg = _model_leg(repo)
    assert leg["status"] == "PASS" and len(leg["warnings"]) == 2


def test_model_show_lists_nodes_with_their_last_change(repo, capsys):
    node(repo, "jobs/digest", "src/a.py", "tests/test_a.py::t")
    node(repo, "web/login", "src/b.py")
    commit(repo, "add the nodes")
    code, out = run("model", "show", capsys=capsys)
    assert code == 0 and [n["id"] for n in out["nodes"]] == ["jobs/digest", "web/login"]
    assert out["nodes"][0]["last"].endswith("add the nodes") and out["nodes"][0]["tests"] == ["tests/test_a.py::t"]
    assert [n["id"] for n in run("model", "show", "web", capsys=capsys)[1]["nodes"]] == ["web/login"]
