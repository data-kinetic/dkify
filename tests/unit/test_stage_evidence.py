"""DKOSPLAT-77 part B (3.5 port), the core half: a stage's `**Closed by**` evidence is a field
the stage parser reads and `dkify --json stage status` reports (`stage.closed_by`), in 3.0's line
format. /dk-stage writes the line at close; the plane plugin derives closure from it and the
dk-os validator proves the item from main (D005). Planted violation: on 3eb8210 the line was
not a field, so no consumer could see the evidence."""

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


def status(root: Path, n: int) -> dict:
    env = {**os.environ, "DKIFY_HOME": str(root.parent / "home"), "DKIFY_NO_EVENTS": "1"}
    out = subprocess.run([sys.executable, "-m", "dkify", "--json", "stage", "status", "--feature", "001-demo",
                          "--stage", str(n)], cwd=root, capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stdout + out.stderr
    return json.loads(out.stdout.splitlines()[-1])


def test_closed_by_is_a_field_stage_status_reports(project):  # the planted violation
    sha = git(project, "rev-parse", "HEAD")
    line = f"**Closed by**: {sha} · CI {URL} · success · recorded 2026-09-29T09:00:00Z · source: gh"
    path = project / ".dk/specs/001-demo/stage-status.md"
    path.write_text(path.read_text().replace("**Merge sha**: —", f"**Merge sha**: {sha}\n{line}"))
    doc = status(project, 1)
    assert doc["stage"]["closed_by"] == line.split(": ", 1)[1] and doc["stage"]["closed"] is True
    assert [t["id"] for t in doc["tasks"]] == ["T001", "T002"]
    assert "closed_by" not in status(project, 2)["stage"]  # no line, no field: nothing is synthesized


def test_a_closed_by_line_does_not_end_the_stage_block(project):
    """Rows after the line still belong to the stage (the parser treats it like every other field)."""
    path = project / ".dk/specs/001-demo/stage-status.md"
    path.write_text(path.read_text().replace("**PR**: #1", "**PR**: #1\n**Closed by**: x"))
    sf = stage.load(project / ".dk" / "specs" / "001-demo")
    assert sf.stage(1).fields["closed_by"] == "x" and sf.stage(1).fields["merge_sha"] == "—"


SCRIPT = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "scripts" / "stage-evidence.sh"


def evidence(tmp_path: Path, runs: str, state: str = "MERGED") -> subprocess.CompletedProcess:
    """share/scripts/stage-evidence.sh against a fake gh that answers with `runs` (TSV: status, conclusion, url)."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    # #886: the script reads runs through `gh api …/actions/runs?head_sha=`, which every gh has; the stub answers
    # that route with the same TSV the old `gh run list` stub did, so this test still needs no jq.
    (bindir / "gh").write_text(f"""#!/bin/sh
case "$1" in
  pr) [ {state} = MERGED ] && echo {"a" * 40}; true ;;
  api) printf '{runs}' ;;
esac
""")
    (bindir / "gh").chmod(0o755)
    return subprocess.run(["sh", str(SCRIPT), "7"], capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"})


def test_the_first_non_passing_run_decides(tmp_path):
    """Review of #510: [skipped, failure] must record failure, not skipped."""
    out = evidence(tmp_path, "completed\\tskipped\\thttps://ci/1\\ncompleted\\tfailure\\thttps://ci/2\\n")
    assert out.returncode == 0 and f"**Closed by**: {'a' * 40} · CI https://ci/2 · failure · recorded " in out.stdout
    out = evidence(tmp_path, "completed\\tskipped\\thttps://ci/1\\ncompleted\\tsuccess\\thttps://ci/2\\n")
    assert " · CI https://ci/2 · success · recorded " in out.stdout  # the run that succeeded


@pytest.mark.skipif(not __import__("shutil").which("jq"), reason="needs jq to run the script's own --jq filter")
def test_a_dependabot_run_on_the_merge_sha_is_not_ci(tmp_path):
    """#773: the Closed-by line cited a 'Dependabot Updates' run (event `dynamic`) that shared the merge sha."""
    # the REST shape (#886): `html_url`, not the `url` that `gh run list --json` reports
    runs = [{"status": "completed", "conclusion": "success", "html_url": "https://ci/dependabot", "event": "dynamic"},
            {"status": "completed", "conclusion": "success", "html_url": "https://ci/real", "event": "push"}]
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text(f"""#!/bin/sh
case "$1" in
  pr) echo {"a" * 40} ;;
  api) for a in "$@"; do last="$a"; done
       echo '{json.dumps({"workflow_runs": runs})}' | jq -r "$last" ;;
esac
""")
    (bindir / "gh").chmod(0o755)
    out = subprocess.run(["sh", str(SCRIPT), "7"], capture_output=True, text=True,
                         env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"})
    assert out.returncode == 0 and " · CI https://ci/real · success · " in out.stdout and "dependabot" not in out.stdout


@pytest.mark.parametrize("runs,state,why", [("", "MERGED", "no CI run"), ("in_progress\\t\\thttps://ci/1\\n", "MERGED", "still running"),
                                            ("completed\\tsuccess\\thttps://ci/1\\n", "OPEN", "not merged")])
def test_no_evidence_is_never_evidence(tmp_path, runs, state, why):
    out = evidence(tmp_path, runs, state)
    assert out.returncode == 2 and out.stdout == "" and why in out.stderr


def test_close_refuses_without_a_success_line(project):
    """Review of #510: refusing a close without evidence is enforced by `stage close`, not left to prose."""
    tasks_md = project / ".dk/specs/001-demo/tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("- [ ] T004", "- [x] T004"))
    path = project / ".dk/specs/001-demo/stage-status.md"
    env = {**os.environ, "DKIFY_HOME": str(project.parent / "home"), "DKIFY_NO_EVENTS": "1"}
    close = lambda *a: subprocess.run([sys.executable, "-m", "dkify", "stage", "close", "--feature", "001-demo",  # noqa: E731
                                       "--stage", "3", "--next-action", "done", *a], cwd=project, capture_output=True,
                                      text=True, env=env)
    assert close("--pr", "9").returncode == 2 and "## Stage 3 — Polish ⏳" in path.read_text()
    sha = git(project, "rev-parse", "HEAD")
    bad = f"**Closed by**: {sha} · CI {URL} · failure · recorded 2026-09-29T09:00:00Z · source: gh"
    path.write_text(path.read_text().replace("**Task range**: T004", f"**Task range**: T004\n{bad}"))
    assert close("--pr", "9").returncode == 2  # red CI is not evidence of a close either
    path.write_text(path.read_text().replace(" · failure · ", " · success · "))
    assert close("--pr", "9", "--merge-sha", sha).returncode == 0 and "## Stage 3 — Polish ✅" in path.read_text()


def test_no_evidence_closes_as_a_claim(project):
    tasks_md = project / ".dk/specs/001-demo/tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("- [ ] T004", "- [x] T004"))
    env = {**os.environ, "DKIFY_HOME": str(project.parent / "home"), "DKIFY_NO_EVENTS": "1"}
    out = subprocess.run([sys.executable, "-m", "dkify", "stage", "close", "--feature", "001-demo", "--stage", "3",
                          "--no-evidence", "--next-action", "done"], cwd=project, capture_output=True, text=True, env=env)
    assert out.returncode == 0


@pytest.mark.parametrize("conclusions,recorded", [
    (["skipped", "skipped"], "skipped"),        # all skipped is skipped, never success (3.x #507's class)
    (["skipped", "failure"], "failure"),
    (["neutral", "success", "skipped"], "success"),
    (["skipped", "unknown"], None),             # an undocumented conclusion refuses, wherever it is
    (["unknown", "skipped"], None),
    (["success", "mystery"], None),
])
def test_success_needs_a_real_success_and_unknown_refuses(tmp_path, conclusions, recorded):
    runs = "".join(f"completed\\t{c}\\thttps://ci/{i}\\n" for i, c in enumerate(conclusions))
    out = evidence(tmp_path, runs)
    if recorded is None:
        assert out.returncode == 2 and out.stdout == "" and "not one GitHub documents" in out.stderr
    else:
        assert out.returncode == 0 and f" · {recorded} · recorded " in out.stdout, out.stderr
