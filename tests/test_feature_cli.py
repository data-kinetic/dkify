"""`dkify feature evidence` and `dkify feature verify` (030 T021, contracts/feature-cli.md). [NOLOG] [FROZN]

The closure table itself is pinned in `tests/test_stage_evidence.py`; this file pins the
verbs around it — feature resolution, exit codes, what goes to stdout and what to stderr,
and that `evidence` changes one line of one stage and nothing else. Git is real throughout
(`git init` in `tmp_path`); `gh` is a PATH shim at the process boundary.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.pipeline.stage import read_stage_status

runner = CliRunner()
FEATURE = "042-demo"
CI_URL = "https://github.com/acme/demo/actions/runs/1234"

STAGE_STATUS = """# Stage Status — 042-demo

**Pipeline state**: in-progress
**Current stage pointer**: Stage 2

---

## Stage 1 — Parser and judge {mark1}

**Exit gate**: T003 — suite green
{closed_by}**Task range**: T001-T003

- {mark1} T001 — Parser

---

## Stage 2 — The verbs ⏳

**Exit gate**: T006 — suite green
**Task range**: T004-T006

- ⏳ T004 — Verbs

---

## Next action

Stage 2.
"""


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, env=env, check=True, capture_output=True, text=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> dict:
    """A real repository with one feature and one commit on `main`; cwd is its root."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "README.md").write_text("demo\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    feature_dir = root / ".dk" / "specs" / FEATURE
    feature_dir.mkdir(parents=True)
    monkeypatch.chdir(root)
    return {"root": root, "dir": feature_dir, "head": _git(root, "rev-parse", "HEAD"),
            "status": feature_dir / "stage-status.md"}


def _write(repo: dict, *, mark1: str = "✅", closed_by: str = "") -> None:
    repo["status"].write_text(STAGE_STATUS.format(
        mark1=mark1, closed_by=closed_by + "\n" if closed_by else ""))


def _line(sha: str, conclusion: str = "success") -> str:
    return f"**Closed by**: {sha} · CI {CI_URL} · {conclusion} · recorded 2026-09-28T20:00:00Z"


def _invoke(*args: str):
    return runner.invoke(app, ["feature", *args])


# ---------- verify ----------

def test_verify_prints_one_line_per_stage_in_the_contract_format(repo):
    _write(repo, closed_by=_line(repo["head"]))

    result = _invoke("verify", FEATURE)

    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert lines == ["Stage 1 — Parser and judge: verified", "Stage 2 — The verbs: open"]


def test_verify_json_is_v2_and_nothing_else_on_stdout(repo):
    _write(repo)

    result = _invoke("verify", FEATURE, "--json", "--strict")

    assert result.exit_code == 1
    doc = json.loads(result.stdout)  # the whole of stdout parses: nothing else was printed
    assert doc["schema"] == "dk.stage-status.v2" and doc["default_branch"] == "main"
    assert [(s["id"], s["closure"]) for s in doc["stages"]] == [(1, "claimed"), (2, "open")]
    assert doc["stages"][0]["task_ids"] == ["T001", "T002", "T003"]
    # --strict still names the failing stage — on stderr, where it cannot corrupt the JSON.
    assert "Stage 1" in result.stderr and "claimed" in result.stderr


def test_verify_json_validates_against_the_generated_schema(repo):
    jsonschema = pytest.importorskip("jsonschema")
    _write(repo, closed_by=_line(repo["head"], "failure"))
    schema = json.loads((Path(__file__).resolve().parents[1] / "schemas"
                         / "dk.stage-status.v2.json").read_text())

    result = _invoke("verify", FEATURE, "--json")

    assert result.exit_code == 0, result.output
    jsonschema.validate(json.loads(result.stdout), schema)


def test_unverifiable_prints_the_git_fetch_remedy(repo):
    _write(repo, closed_by=_line("0" * 40))

    result = _invoke("verify", FEATURE, "--strict")

    assert result.exit_code == 1
    assert "Stage 1 — Parser and judge: unverifiable" in result.stdout
    assert "git fetch origin main" in result.stdout
    assert "Stage 1 (unverifiable)" in result.stderr


def test_strict_passes_when_every_claim_is_verified(repo):
    _write(repo, closed_by=_line(repo["head"]))
    assert _invoke("verify", FEATURE, "--strict").exit_code == 0


@pytest.mark.parametrize("setup, match", [
    (lambda r: None, "no .*stage-status.md"),
    (lambda r: r["status"].write_text("# Stage Status\n\nnothing here\n"), "no `## Stage N —` heading"),
], ids=["missing", "unparseable"])
def test_verify_exits_two_without_a_readable_stage_status(repo, setup, match):
    import re

    setup(repo)
    result = _invoke("verify", FEATURE)
    assert result.exit_code == 2
    assert re.search(match, result.output), result.output


def test_verify_refuses_to_judge_a_guessed_feature(repo):
    (repo["root"] / ".dk" / "specs" / "043-other").mkdir()
    _write(repo)

    result = _invoke("verify")  # two spec dirs, branch `main`: resolution would be `latest`

    assert result.exit_code == 2
    assert "Name the feature" in result.output and FEATURE in result.output


def test_verify_resolves_the_only_feature_without_being_told(repo):
    _write(repo)
    result = _invoke("verify")
    assert result.exit_code == 0 and "Stage 1 — Parser and judge: claimed" in result.stdout


def test_verify_exits_two_on_an_unknown_feature(repo):
    result = _invoke("verify", "999-nope")
    assert result.exit_code == 2 and "no spec directory named '999-nope'" in result.output


# ---------- evidence ----------

def test_manual_evidence_writes_one_line_and_nothing_else(repo):
    _write(repo, mark1="⏳")
    before = repo["status"].read_bytes()

    result = _invoke("evidence", FEATURE, "--stage", "1", "--sha", "HEAD",
                     "--ci-url", CI_URL, "--ci-conclusion", "success")

    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("recorded: Stage 1 — **Closed by**: " + repo["head"])
    after = repo["status"].read_bytes()
    added = [ln for ln in after.decode().splitlines() if ln not in before.decode().splitlines()]
    assert len(added) == 1 and added[0].endswith("· source: manual")
    assert after.replace((added[0] + "\n").encode(), b"") == before
    ev = read_stage_status(repo["dir"]).stage(1).evidence
    assert (ev.sha, ev.ci_conclusion, ev.source) == (repo["head"], "success", "manual")


def test_the_same_evidence_again_is_unchanged(repo):
    _write(repo)
    args = ("evidence", FEATURE, "--stage", "1", "--sha", "HEAD",
            "--ci-url", CI_URL, "--ci-conclusion", "success")
    assert _invoke(*args).exit_code == 0
    before = repo["status"].read_bytes()

    result = _invoke(*args)

    assert result.exit_code == 0 and result.stdout.strip() == "unchanged"
    assert repo["status"].read_bytes() == before


def test_different_evidence_replaces_the_line_and_names_the_old_one(repo):
    old = _line(repo["head"], "failure")
    _write(repo, closed_by=old)

    result = _invoke("evidence", FEATURE, "--stage", "1", "--sha", repo["head"][:8],
                     "--ci-url", CI_URL, "--ci-conclusion", "success")

    assert result.exit_code == 0, result.output
    assert f"replaced: {old}" in result.stderr
    text = repo["status"].read_text()
    assert text.count("**Closed by**:") == 1 and old not in text


def test_a_stage_not_in_the_file_exits_one_and_writes_nothing(repo):
    _write(repo)
    before = repo["status"].read_bytes()

    result = _invoke("evidence", FEATURE, "--stage", "7", "--sha", "HEAD",
                     "--ci-url", CI_URL, "--ci-conclusion", "success")

    assert result.exit_code == 1 and "Stage 7 is not in" in result.output
    assert repo["status"].read_bytes() == before


def test_no_evidence_source_exits_two_naming_the_remedy_and_writes_nothing(repo, tmp_path,
                                                                           monkeypatch):
    bare = tmp_path / "no-gh"
    bare.mkdir()
    (bare / "git").symlink_to(subprocess.run(["which", "git"], capture_output=True, text=True,
                                             check=True).stdout.strip())
    monkeypatch.setenv("PATH", str(bare))
    _write(repo)
    before = repo["status"].read_bytes()

    result = _invoke("evidence", FEATURE, "--stage", "1", "--sha", "HEAD")

    assert result.exit_code == 2
    assert "gh is not on PATH" in result.output
    assert repo["status"].read_bytes() == before


def test_actions_environment_records_this_runs_url(repo, monkeypatch):
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "acme/demo")
    monkeypatch.setenv("GITHUB_RUN_ID", "99")
    _write(repo)

    result = _invoke("evidence", FEATURE, "--stage", "1", "--sha", "HEAD",
                     "--ci-conclusion", "success")

    assert result.exit_code == 0, result.output
    ev = read_stage_status(repo["dir"]).stage(1).evidence
    assert (ev.ci_url, ev.source) == ("https://github.com/acme/demo/actions/runs/99", "actions")


GH_SHIM = """#!/bin/sh
case "$1 $2" in
  "pr view") cat "$GH_SHIM_DIR/pr.json" ;;
  "run list") cat "$GH_SHIM_DIR/runs.json" ;;
  *) echo "unexpected gh call: $*" >&2; exit 99 ;;
esac
"""


def test_a_merged_pr_is_recorded_from_gh_and_then_verifies(repo, tmp_path, monkeypatch):
    shim = tmp_path / "gh-shim"
    shim.mkdir()
    (shim / "gh").write_text(GH_SHIM)
    (shim / "gh").chmod(0o755)
    (shim / "pr.json").write_text(json.dumps(
        {"state": "MERGED", "mergeCommit": {"oid": repo["head"]}, "url": "https://x/pr/7"}))
    (shim / "runs.json").write_text(json.dumps([
        {"url": CI_URL, "conclusion": "success", "workflowName": "ci", "status": "completed"}]))
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GH_SHIM_DIR", str(shim))
    _write(repo)

    result = _invoke("evidence", FEATURE, "--stage", "1", "--pr", "7")

    assert result.exit_code == 0, result.output
    ev = read_stage_status(repo["dir"]).stage(1).evidence
    assert (ev.sha, ev.ci_url, ev.source) == (repo["head"], CI_URL, "gh")
    assert _invoke("verify", FEATURE, "--strict").exit_code == 0  # the claim now holds
