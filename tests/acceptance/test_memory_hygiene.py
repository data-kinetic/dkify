"""674-memory-hygiene, black box: the shipped MEMHY tag through `dkify tag add|list|check` and `dkify check`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True, capture_output=True)
    return root


def dk(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, **GIT_ENV, "DKIFY_HOME": str(root.parent / "home")}
    return subprocess.run([sys.executable, "-m", "dkify", *args], cwd=root, capture_output=True, text=True, env=env)


def config(root: Path) -> dict:
    import tomllib

    return tomllib.loads((root / ".dk" / "config.toml").read_text())


def test_tag_list_offers_memhy_until_it_is_added(repo):
    r = dk(repo, "tag", "list")
    assert r.returncode == 0 and "[MEMHY] available" in r.stdout and "`dkify tag add MEMHY`" in r.stdout
    assert sorted(a["id"] for a in json.loads(dk(repo, "--json", "tag", "list").stdout.splitlines()[-1])["available"]) == sorted(
        ["MEMHY", "NOLOG", "SECRT", "NSHLL", "TYPED", "ZVAL", "IDMPT", "IMMUT", "PLATFORM_PIN"])
    assert dk(repo, "tag", "add", "MEMHY").returncode == 0
    r = dk(repo, "tag", "list")
    assert "[MEMHY] error" in r.stdout and "max_lines,max_lines,grep,unique,paths_exist" in r.stdout
    assert "[MEMHY] available" not in r.stdout
    assert "MEMHY" not in [a["id"] for a in json.loads(dk(repo, "--json", "tag", "list").stdout.splitlines()[-1])["available"]]


def test_tag_add_copies_the_shipped_definition(repo):
    from dkify import tags

    assert dk(repo, "tag", "add", "MEMHY").returncode == 0
    assert config(repo)["tags"]["MEMHY"] == tags.catalog()["MEMHY"]


def test_tag_add_flags_replace_fields_and_a_second_add_exits_2(repo):
    r = dk(repo, "tag", "add", "MEMHY", "--severity", "warn", "--fix", "archive it", "--include", "NOTES.md")
    assert r.returncode == 0, r.stderr
    tag = config(repo)["tags"]["MEMHY"]
    assert (tag["severity"], tag["fix"], tag["scope"]) == ("warn", "archive it", {"include": ["NOTES.md"]})
    assert len(tag["enforce"]) == 5
    again = dk(repo, "tag", "add", "MEMHY")
    assert again.returncode == 2 and "already exists" in again.stdout + again.stderr


def test_a_hand_described_tag_still_needs_a_title_and_a_check(repo):
    r = dk(repo, "tag", "add", "MYTAG", "--grep", "x")
    assert r.returncode == 2 and "--title" in r.stdout + r.stderr
    r = dk(repo, "tag", "add", "MYTAG", "--title", "t")
    assert r.returncode == 2 and "a tag needs a check" in r.stdout + r.stderr
    assert dk(repo, "tag", "add", "NOLOG", "--title", "t", "--grep", "x").returncode == 0
    assert config(repo)["tags"]["NOLOG"]["severity"] == "error"


def test_a_check_flag_beats_the_catalog(repo):
    assert dk(repo, "tag", "add", "MEMHY", "--title", "mine", "--grep", "x").returncode == 0
    assert config(repo)["tags"]["MEMHY"]["enforce"] == [{"grep": "x", "must": "absent"}]


def test_a_budget_of_the_wrong_type_is_refused_by_list_and_by_check(repo):
    dk(repo, "tag", "add", "MEMHY")
    path = repo / ".dk" / "config.toml"
    path.write_text(path.read_text().replace("max_lines = 150", 'max_lines = "150"'))
    listed = dk(repo, "tag", "list")
    assert listed.returncode == 1 and "max_lines must be a positive integer" in listed.stdout + listed.stderr
    checked = dk(repo, "check")
    assert checked.returncode != 0 and "FAIL  tags" in checked.stdout and "max_lines must be a positive integer" in checked.stdout


# ----------------------------------------------------------------------------- planted and control fixtures (SC-001)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "memory-hygiene"
CTX = ".dk/specs/001-planted/memory/context.md"
BLK = ".dk/specs/001-planted/memory/blockers.md"
PLANTED = {  # rule index in the shipped tag -> every (path, line) the violation tree plants for it
    0: {(CTX, None)},
    1: {(".dk/memory/lessons.md", None)},
    2: {(BLK, 4), (BLK, 10), (BLK, 13)},   # **Status**: Resolved, a bullet (Resolved), **Status**: Superseded
    3: {("NOTES.md", 6)},                   # `## Patterns` again; first at line 3
    4: {("AGENTS.md", 3)},                  # `docs/gone.md`
}


@pytest.fixture
def memhy(repo) -> Path:
    assert dk(repo, "tag", "add", "MEMHY").returncode == 0
    return repo


def check_root(root: Path, tree: str) -> tuple[int, dict]:
    r = dk(root, "--json", "tag", "check", "--tag", "MEMHY", "--root", str(FIXTURES / tree))
    return r.returncode, json.loads(r.stdout.splitlines()[-1])


def test_violation_tree_fails_every_rule_naming_each_planted_file_and_line(memhy):
    code, payload = check_root(memhy, "violation")
    assert code == 1 and payload["exit"] == 1
    assert [r["status"] for r in payload["results"]] == ["FAIL"] * 5
    for r in payload["results"]:
        assert {(v["path"], v["line"]) for v in r["violations"]} == PLANTED[r["index"]], r
    assert "repeats line 3" in payload["results"][3]["violations"][0]["message"]
    assert "`docs/gone.md` does not exist" in payload["results"][4]["violations"][0]["message"]
    assert "151 lines, over max_lines = 150" in payload["results"][0]["violations"][0]["message"]
    assert "201 lines, over max_lines = 200" in payload["results"][1]["violations"][0]["message"]


def test_violation_tree_annotations(memhy):
    r = dk(memhy, "tag", "check", "--tag", "MEMHY", "--root", str(FIXTURES / "violation"), "--format", "github")
    assert r.returncode == 1
    assert f"::error file={BLK},line=10,title=[MEMHY]::" in r.stdout
    assert "::error file=AGENTS.md,line=3,title=[MEMHY]::" in r.stdout


def test_control_tree_passes_with_every_exclusion_exercised(memhy):
    code, payload = check_root(memhy, "control")
    assert code == 0 and payload["exit"] == 0
    assert [r["status"] for r in payload["results"]] == ["PASS"] * 5, payload["results"]
    assert payload["violations"] == []


def test_dkify_check_fails_its_tags_leg_on_the_planted_files(memhy):
    for path in (FIXTURES / "violation").rglob("*"):
        if path.is_file():
            target = memhy / path.relative_to(FIXTURES / "violation")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(path.read_text())
    r = dk(memhy, "check")
    assert r.returncode != 0 and "FAIL  tags" in r.stdout


def test_dkify_check_passes_its_tags_leg_on_the_control_files(memhy):
    for path in (FIXTURES / "control").rglob("*"):
        if path.is_file():
            target = memhy / path.relative_to(FIXTURES / "control")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(path.read_text())
    assert "PASS  tags" in dk(memhy, "check").stdout


# ----------------------------------------------------------------------------- dogfood (SC-002, FR-014)

def _repo_files() -> list[str]:
    from conftest import REPO

    out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [rel for rel in out.split("\0") if rel and (REPO / rel).is_file()]


def _memhy_over(dk, root: Path) -> dict:
    dk.ok("tag", "add", "MEMHY", cwd=root)
    res = dk("--json", "tag", "check", "--tag", "MEMHY", cwd=root)
    payload = json.loads(res.stdout.splitlines()[-1])
    assert res.returncode == 0 and payload["violations"] == [], payload["violations"]
    return payload


def test_dkifys_own_tree_passes_the_shipped_tag(dk, tmp_path):
    """Its archive is where the resolved blockers went; a path its memory names exists; no heading repeats."""
    import shutil

    from conftest import REPO

    root = tmp_path / "dkify"
    for rel in _repo_files():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, root / rel)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True, capture_output=True)
    payload = _memhy_over(dk, root)
    assert any(r["status"] == "PASS" for r in payload["results"])


def test_a_fresh_init_names_no_missing_path(dk, make_repo):
    """dkify's own renders (AGENTS.md, memory seeds) never name a path that is not there."""
    repo = make_repo("python")
    dk.init(repo, "claude,codex,omp")
    (dk.home / "config.toml").write_text('attribution = "dkify"\n')
    other = make_repo("python", "attributed")
    dk.init(other, "claude,codex,omp")
    for project in (repo, other):
        payload = _memhy_over(dk, project)
        assert any(r["status"] == "PASS" for r in payload["results"])
