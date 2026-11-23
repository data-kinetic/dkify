"""#708: merging the default branch into a feature branch leaves the head NOT VERIFIED (`dkify tasks`, `stage close`)
until every configured gate is green on it: `dkify gates run` records that verdict, #666's `full_gates` shape."""

from __future__ import annotations

import json
from pathlib import Path

from test_swarm import FEATURE, SPEC, STAGE, TASKS_REL, TWO_WAVES, Repo

GATES = '[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }, { name = "suite", run = "test ! -f broken" }]\n'


def _merged_repo(tmp_path: Path) -> Repo:
    root = tmp_path / "proj"
    root.mkdir()
    repo = Repo(root, tmp_path / "home")
    repo.git("init", "-q", "-b", "main")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
        repo.git("config", key, value)
    repo.write("README.md", "# fixture\n")
    repo.dk("init", ".", "--agents", "claude", expect=0)
    cfg = root / ".dk/config.toml"
    cfg.write_text(cfg.read_text() + "\n" + GATES)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "setup")
    repo.git("switch", "-q", "-c", FEATURE)
    repo.write(TASKS_REL, TWO_WAVES)
    repo.write(f".dk/specs/{FEATURE}/spec.md", SPEC)
    repo.write(f".dk/specs/{FEATURE}/stage-status.md", STAGE)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "feature")
    return repo


def _merge_main(repo: Repo, rel: str) -> str:
    repo.git("switch", "-q", "main")
    repo.write(rel, "upstream\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", f"upstream {rel}")
    repo.git("switch", "-q", FEATURE)
    repo.git("merge", "-q", "--no-edit", "main")
    return repo.git("rev-parse", "HEAD").strip()


def test_merging_main_is_not_verified_until_the_full_gates_pass_on_that_head(tmp_path: Path) -> None:
    repo = _merged_repo(tmp_path)
    assert repo.result("tasks")["merge_unverified"] is None  # nothing merged yet
    assert "NOT VERIFIED" not in repo.dk("stage", "close", "--feature", FEATURE, "--next-action", "x",
                                          "--no-evidence").stdout
    merge = _merge_main(repo, "broken")  # main's change breaks the feature's suite: only a full run sees it
    said = repo.dk("tasks", expect=0).stdout
    assert f"NOT VERIFIED: HEAD merges main ({merge[:12]})" in said and "run `dkify gates run` on this head" in said
    assert repo.result("tasks")["merge_unverified"].startswith("NOT VERIFIED")
    closed = repo.dk("stage", "close", "--feature", FEATURE, "--next-action", "x", "--no-evidence", expect=2)
    assert "Stage 1 cannot close: NOT VERIFIED: HEAD merges main" in closed.stdout + closed.stderr

    repo.dk("gates", "run", "--only", "ok", expect=0)  # a partial run records nothing
    assert not (repo.root / ".dk/runs/full-gates.json").exists()
    assert repo.dk("gates", "run", expect=1)  # red: the record names the failing gate
    record = json.loads((repo.root / ".dk/runs/full-gates.json").read_text())
    assert record["verdict"] == "fail" and record["failed"] == "suite" and record["head"] == merge
    assert [g["name"] for g in record["gates"]] == ["ok", "suite", "tags"]  # the tag leg runs last (#939)
    assert "are not green (fail): suite" in repo.dk("tasks").stdout

    repo.git("rm", "-q", "broken")  # fixed on the branch, then a green full run on that head clears it
    repo.git("commit", "-q", "-m", "fix")
    assert "are not green (fail): suite" in repo.dk("tasks").stdout  # the last full run is still red
    repo.dk("gates", "run", expect=0)
    assert "NOT VERIFIED" not in repo.dk("tasks").stdout
    assert repo.result("tasks")["merge_unverified"] is None
    closed = repo.dk("stage", "close", "--feature", FEATURE, "--next-action", "x", "--no-evidence")
    assert "NOT VERIFIED" not in closed.stdout + closed.stderr

    _merge_main(repo, "more.txt")  # a newer merge of main needs its own green run
    assert "NOT VERIFIED: HEAD merges main" in repo.dk("tasks").stdout


TAG = '''
[tags.NOLOG]
title = "no secret is printed"
severity = "error"
enforce = [{ grep = "print\\\\(.*password", message = "a secret is printed" }]
'''


def test_a_tag_violation_fails_the_full_gates_verdict(tmp_path: Path) -> None:
    """#939: the merge verdict is the last word before the default branch, so a tag breach fails it there."""
    repo = _merged_repo(tmp_path)
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text() + TAG)
    repo.write("src/a.py", "def show(password):\n    print(password)\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "a tag violation")
    out = repo.dk("--json", "gates", "run", expect=1)
    doc = [json.loads(line) for line in out.stdout.splitlines() if line.strip().startswith("{")][-1]
    doc = doc.get("result", doc)
    assert doc["verdict"] == "fail"
    tags_leg = next(g for g in doc["gates"] if g["name"] == "tags")
    assert tags_leg["passed"] is False and "tag violation" in tags_leg["reason"]
