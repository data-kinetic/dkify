"""DKOSPLAT-77 (3.5 port): a closed stage carries evidence, and closure is derived from it.

Planted violation: a ✅ stage with no evidence must fail `stage verify --strict` (on 3.5.0 the
verb does not exist and the ✅ is simply trusted)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import stage

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
URL = "https://github.com/o/r/actions/runs/1"

STATUS = """\
# Feature 001-demo — Stage Status (as of 2026-09-29)

**Pipeline state**: in-progress
**Current stage pointer**: Stage 3
**Last updated by**: /dk-stage init at 2026-09-29T02:00Z

## Dashboard

Stage 1 ✅  Stage 2 ✅  Stage 3 ⏳

## Stage 1 — Setup ✅

**Entry gate**: spec analysed
**Exit gate type**: code-only-safe
**Exit gate**: tests pass
**Task range**: T001-T002
**PR**: #1
**Merge sha**: —

- ✅ T001 — one
- ✅ T002 — two

## Stage 2 — Build ✅

**Task range**: T003

- ✅ T003 — three

## Stage 3 — Polish ⏳

**Task range**: T004

- ⏳ T004 — four

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

**Next action**: Run /dk-implement for Stage 3.
"""


def git(root: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env={**os.environ, **ENV})
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "p"
    feature = root / ".dk" / "specs" / "001-demo"
    feature.mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (feature / "stage-status.md").write_text(STATUS)
    (feature / "tasks.md").write_text("## Phase 1 — Build\n\n" + "".join(
        f"- [{'x' if n < 4 else ' '}] T00{n} Task {n} — `f{n}.py`\n" for n in range(1, 5)))
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    return root


def run(root: Path, *args: str, path_prefix: Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "DKIFY_HOME": str(root.parent / "home"), "DKIFY_NO_EVENTS": "1"}
    env.pop("GITHUB_ACTIONS", None)
    if path_prefix:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    return subprocess.run([sys.executable, "-m", "dkify", *args, "--feature", "001-demo"], cwd=root,
                          capture_output=True, text=True, env=env)


def fake_gh(tmp_path: Path, *, merged_sha: str, conclusion: str = "success") -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "gh"
    script.write_text(f"""#!/bin/sh
case "$1 $2" in
  "pr view") echo '{{"state": "MERGED", "mergeCommit": {{"oid": "{merged_sha}"}}}}' ;;
  "run list") echo '[{{"url": "{URL}", "conclusion": "{conclusion}", "status": "completed"}}]' ;;
  *) exit 1 ;;
esac
""")
    script.chmod(0o755)
    return bin_dir


def closures(root: Path) -> dict[int, str]:
    sf = stage.load(root / ".dk" / "specs" / "001-demo")
    return {s.number: stage.closure(root, s, "main")[0] for s in sf.stages}


def test_claimed_stage_fails_strict_verify(project):  # the planted violation
    r = run(project, "stage", "verify", "--strict")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Stage 1 is claimed" in r.stdout and "Stage 2 is claimed" in r.stdout
    assert run(project, "stage", "verify").returncode == 0  # claimed warns without --strict


def test_evidence_from_gh_is_one_line_and_nothing_else_moves(project, tmp_path):
    sha = git(project, "rev-parse", "HEAD")
    before = (project / ".dk/specs/001-demo/stage-status.md").read_text().splitlines()
    r = run(project, "--json", "stage", "evidence", "--stage", "1", "--pr", "1",
            path_prefix=fake_gh(tmp_path, merged_sha=sha))
    assert r.returncode == 0, r.stderr
    after = (project / ".dk/specs/001-demo/stage-status.md").read_text().splitlines()
    added = [l for l in after if l not in before]
    assert added == [f"**Closed by**: {sha} · CI {URL} · success · recorded {added[0].split('recorded ')[1].split(' ·')[0]} · source: gh"]
    assert [l for l in after if l != added[0]] == before
    assert closures(project) == {1: "verified", 2: "claimed", 3: "open"}
    again = run(project, "--json", "stage", "evidence", "--stage", "1", "--pr", "1",
                path_prefix=fake_gh(tmp_path, merged_sha=sha))
    assert json.loads(again.stdout.splitlines()[-1])["changed"] is False
    assert (project / ".dk/specs/001-demo/stage-status.md").read_text().splitlines() == after


def test_different_evidence_replaces_and_reports_the_old_line(project):
    sha = git(project, "rev-parse", "HEAD")
    assert run(project, "stage", "evidence", "--stage", "1", "--sha", sha, "--ci-url", URL,
               "--ci-conclusion", "success").returncode == 0
    r = run(project, "stage", "evidence", "--stage", "1", "--sha", sha, "--ci-url", URL + "2",
            "--ci-conclusion", "failure")
    assert r.returncode == 0 and "replaced **Closed by**" in r.stderr
    text = (project / ".dk/specs/001-demo/stage-status.md").read_text()
    assert text.count("**Closed by**") == 1 and "source: manual" in text
    assert closures(project)[1] == "contradicted"


def test_no_source_exits_2_and_writes_nothing(project, tmp_path):
    before = (project / ".dk/specs/001-demo/stage-status.md").read_bytes()
    empty = tmp_path / "nogh"
    empty.mkdir()
    (empty / "gh").write_text("#!/bin/sh\nexit 4\n")
    (empty / "gh").chmod(0o755)
    for args in (("--pr", "1"), ("--sha", "HEAD")):
        r = run(project, "stage", "evidence", "--stage", "1", *args, path_prefix=empty)
        assert r.returncode == 2 and "gh auth login" in (r.stdout + r.stderr)
    assert (project / ".dk/specs/001-demo/stage-status.md").read_bytes() == before


def test_actions_environment_builds_the_url(project, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "77")
    ev = stage.gather(project, None, "HEAD", None, "success")
    assert ev["source"] == "actions" and ev["ci_url"] == "https://github.com/o/r/actions/runs/77"


def test_every_closure_kind(project):
    sf = stage.load(project / ".dk" / "specs" / "001-demo")
    s1 = sf.stage(1)
    on_main = git(project, "rev-parse", "HEAD")
    git(project, "switch", "-qc", "side")
    (project / "x.txt").write_text("x\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "off main")
    off_main = git(project, "rev-parse", "HEAD")
    git(project, "switch", "-q", "main")

    def kind(sha: str, conclusion: str = "success") -> str:
        s1.fields["closed_by"] = f"{sha} · CI {URL} · {conclusion} · recorded 2026-09-29T00:00:00Z · source: manual"
        return stage.closure(project, s1, "main")[0]

    assert kind(on_main) == "verified"
    assert kind(on_main, "failure") == "contradicted"
    assert kind(off_main) == "contradicted"
    assert kind("f" * 40) == "unverifiable"
    s3 = sf.stage(3)
    s3.fields["closed_by"] = s1.fields["closed_by"]
    assert stage.closure(project, s3, "main") == ("open", None)  # evidence without ✅ proves nothing


def test_close_with_pr_records_evidence_or_refuses(project, tmp_path):
    sha = git(project, "rev-parse", "HEAD")
    (project / ".dk/specs/001-demo/tasks.md").write_text(
        (project / ".dk/specs/001-demo/tasks.md").read_text().replace("- [ ] T004", "- [x] T004"))
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "gh").write_text("#!/bin/sh\nexit 4\n")
    (broken / "gh").chmod(0o755)
    r = run(project, "stage", "close", "--stage", "3", "--pr", "9", "--next-action", "done", path_prefix=broken)
    text = (project / ".dk/specs/001-demo/stage-status.md").read_text()
    assert r.returncode == 2 and "## Stage 3 — Polish ⏳" in text and "--no-evidence" in (r.stdout + r.stderr)
    r = run(project, "stage", "close", "--stage", "3", "--pr", "9", "--next-action", "done",
            path_prefix=fake_gh(tmp_path, merged_sha=sha))
    assert r.returncode == 0, r.stdout + r.stderr
    text = (project / ".dk/specs/001-demo/stage-status.md").read_text()
    assert "## Stage 3 — Polish ✅" in text and f"**Closed by**: {sha}" in text and f"**Merge sha**: {sha}" in text
    assert closures(project)[3] == "verified"


def test_close_no_evidence_is_claimed(project):
    (project / ".dk/specs/001-demo/tasks.md").write_text(
        (project / ".dk/specs/001-demo/tasks.md").read_text().replace("- [ ] T004", "- [x] T004"))
    r = run(project, "stage", "close", "--stage", "3", "--pr", "9", "--no-evidence", "--next-action", "done")
    assert r.returncode == 0, r.stderr
    assert closures(project)[3] == "claimed"
