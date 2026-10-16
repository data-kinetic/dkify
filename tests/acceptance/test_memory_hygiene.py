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
    assert [a["id"] for a in json.loads(dk(repo, "--json", "tag", "list").stdout.splitlines()[-1])["available"]] == ["MEMHY"]
    assert dk(repo, "tag", "add", "MEMHY").returncode == 0
    r = dk(repo, "tag", "list")
    assert "[MEMHY] error" in r.stdout and "max_lines,max_lines,grep,unique,paths_exist" in r.stdout
    assert "available" not in r.stdout
    assert json.loads(dk(repo, "--json", "tag", "list").stdout.splitlines()[-1])["available"] == []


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
    r = dk(repo, "tag", "add", "NOLOG", "--grep", "x")
    assert r.returncode == 2 and "--title" in r.stdout + r.stderr
    r = dk(repo, "tag", "add", "NOLOG", "--title", "t")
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
