"""Stage closure from recorded evidence — the planted violation (030 Stage 2, DKOSPLAT-77b). [NOLOG]

A ✅ in `stage-status.md` is a keystroke. Before this stage nothing asked whether the
stage it sits on was merged or whether CI passed: a stage whose `**Closed by**:` SHA
lives only on a side branch, or whose CI run failed, reads exactly as closed as one that
landed green, and no command exits non-zero over it. US-6 / FR-022 / FR-023 give every
stage a derived closure and make `dkify feature verify --strict` the gate that fails it.

Every case below runs against a real `git init` repository in `tmp_path` — a real
`main`, a real side branch, real `merge-base --is-ancestor` — because a judge tested
against a mocked git proves only that it agrees with the mock.

REPRODUCTION THEN REGRESSION. These arrive (T015) carrying `xfail(strict=True)`. Run
against `origin/main` (5ca9863) from a scratch worktree with `--runxfail`, every case
fails the same way — exit 2, because the verb does not exist
(2026-09-28):

    $ git worktree add --detach /tmp/s2-red origin/main
    $ cp tests/test_stage_evidence.py /tmp/s2-red/tests/
    $ cd /tmp/s2-red && uv run --extra dev python -m pytest tests/test_stage_evidence.py -q --runxfail
    >       assert result.exit_code == 0, result.output
    E       AssertionError: Usage: dkify feature [OPTIONS] COMMAND [ARGS]...
    E         Try 'dkify feature --help' for help.
    E         ╭─ Error ─────────────────────────────────────────────────────────╮
    E         │ No such command 'verify'.                                       │
    E         ╰─────────────────────────────────────────────────────────────────╯
    E       assert 2 == 0
    FAILED tests/test_stage_evidence.py::test_closure_under_strict[main-sha-success-verified]
    FAILED tests/test_stage_evidence.py::test_closure_under_strict[side-branch-sha-contradicted]
    FAILED tests/test_stage_evidence.py::test_closure_under_strict[failed-ci-contradicted]
    FAILED tests/test_stage_evidence.py::test_closure_under_strict[mark-without-evidence-claimed]
    FAILED tests/test_stage_evidence.py::test_closure_under_strict[sha-not-local-unverifiable]
    FAILED tests/test_stage_evidence.py::test_closure_under_strict[no-mark-open-evidence-kept]
    FAILED tests/test_stage_evidence.py::test_strict_names_the_failing_stage_and_why
    FAILED tests/test_stage_evidence.py::test_claimed_warns_but_passes_without_strict
    8 failed in 2.46s

T016–T021 built the parser, the judge, the v2 view and the verb. As each case started
passing its strict marker turned that into a red suite, and the marker came off; T021
(the verb) removed the last of them, and T026 (the exit gate) requires none to remain. That sequence is the evidence the gate does
what it was cut for.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.pipeline.stage import StageEvidence, read_stage_status, write_evidence
from dkify import stage_evidence
from dkify.stage_evidence import (
    CLOSURES, REASON_MAX, EvidenceUnavailable, collect, default_branch, judge,
)

runner = CliRunner()
FEATURE = "042-demo"
CI_URL = "https://github.com/acme/demo/actions/runs/1234"
RECORDED = "2026-09-28T20:00:00Z"

STAGE_STATUS = """# Stage Status — {feature}

**Pipeline state**: in-progress
**Current stage pointer**: Stage 2
**Last updated by**: /dk-stage close (stage 1) at 2026-09-28T20:00:00Z

---

## Stage 1 — Parser and judge {mark}

**Entry gate**: feature branch created
**Exit gate type**: runtime-green
**Exit gate**: T003 — suite green
{closed_by}**Task range**: T001-T003

- {mark} T001 — Parser
- {mark} T002 — Judge
- {mark} T003 — Exit gate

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
def repo(tmp_path: Path) -> dict:
    """A real repository: two commits on `main`, one on a side branch that never merged.

    No `origin` remote, so the default branch falls back to `main` (research R6).
    """
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "README.md").write_text("demo\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "src.py").write_text("x = 1\n")
    _git(root, "add", "src.py")
    _git(root, "commit", "-q", "-m", "stage 1 merged")
    merged = _git(root, "rev-parse", "HEAD")

    _git(root, "checkout", "-q", "-b", "side")
    (root / "side.py").write_text("y = 2\n")
    _git(root, "add", "side.py")
    _git(root, "commit", "-q", "-m", "never merged")
    side = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "main")

    (root / ".dk" / "specs" / FEATURE).mkdir(parents=True)
    return {"root": root, "main": merged, "side": side}


def _write(repo: dict, *, mark: str, sha: str | None = None, conclusion: str = "success") -> None:
    closed_by = (f"**Closed by**: {sha} · CI {CI_URL} · {conclusion} · recorded {RECORDED}\n"
                 if sha else "")
    path = repo["root"] / ".dk" / "specs" / FEATURE / "stage-status.md"
    path.write_text(STAGE_STATUS.format(feature=FEATURE, mark=mark, closed_by=closed_by))


def _verify(repo: dict, monkeypatch, *flags: str):
    monkeypatch.chdir(repo["root"])
    return runner.invoke(app, ["feature", "verify", FEATURE, *flags])


def _stage_one(result) -> dict:
    view = json.loads(result.stdout)
    assert view["schema"] == "dk.stage-status.v2"
    return next(s for s in view["stages"] if s["id"] == 1)


# (mark, evidence sha key or None, CI conclusion, closure, --strict exit)
CASES = [
    pytest.param("✅", "main", "success", "verified", 0, id="main-sha-success-verified"),
    pytest.param("✅", "side", "success", "contradicted", 1, id="side-branch-sha-contradicted"),
    pytest.param("✅", "main", "failure", "contradicted", 1, id="failed-ci-contradicted"),
    pytest.param("✅", None, "success", "claimed", 1, id="mark-without-evidence-claimed"),
    pytest.param("✅", "absent", "success", "unverifiable", 1, id="sha-not-local-unverifiable"),
    pytest.param("⏳", "main", "success", "open", 0, id="no-mark-open-evidence-kept"),
]


@pytest.mark.parametrize("mark, sha_key, conclusion, closure, strict_exit", CASES)
def test_closure_under_strict(repo, monkeypatch, mark, sha_key, conclusion, closure, strict_exit):
    sha = {"main": repo["main"], "side": repo["side"], "absent": "0" * 40, None: None}[sha_key]
    _write(repo, mark=mark, sha=sha, conclusion=conclusion)

    result = _verify(repo, monkeypatch, "--strict", "--json")

    assert result.exit_code == strict_exit, (
        f"exit {result.exit_code}, want {strict_exit} — {result.output}")
    stage = _stage_one(result)
    assert stage["closure"] == closure
    # FR-022 / clarification Q3: evidence is reported whatever the closure, open included.
    assert (stage["evidence"] or {}).get("sha") == sha
    # FR-024: closure is additive; the v1 `state` still follows the ✅ mark.
    assert stage["state"] == ("closed" if mark == "✅" else "open")


def test_strict_names_the_failing_stage_and_why(repo, monkeypatch):
    _write(repo, mark="✅", sha=repo["side"])

    result = _verify(repo, monkeypatch, "--strict")

    assert result.exit_code == 1, result.output
    assert "Stage 1" in result.output and "contradicted" in result.output


def test_claimed_warns_but_passes_without_strict(repo, monkeypatch):
    _write(repo, mark="✅")

    result = _verify(repo, monkeypatch)

    assert result.exit_code == 0, result.output
    assert "Stage 1" in result.output and "claimed" in result.output


# ---------- the parser: `**Closed by**:` → Stage.evidence (T016) ----------

SHA = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"


def _read(tmp_path: Path, closed_by: str, mark: str = "✅"):
    (tmp_path / "stage-status.md").write_text(
        STAGE_STATUS.format(feature=FEATURE, mark=mark, closed_by=closed_by + "\n" if closed_by else ""))
    return read_stage_status(tmp_path).stage(1)


@pytest.mark.parametrize("suffix, source", [
    ("", "gh"), (" · source: manual", "manual"), (" · source: actions", "actions")])
def test_the_closed_by_line_parses_into_evidence(tmp_path, suffix, source):
    stage = _read(tmp_path, f"**Closed by**: {SHA} · CI {CI_URL} · success · recorded {RECORDED}{suffix}")
    assert stage.evidence == StageEvidence(sha=SHA, ci_url=CI_URL, ci_conclusion="success",
                                           recorded_at=RECORDED, source=source)


def test_the_conclusion_is_passed_through_and_the_mark_still_decides_closed(tmp_path):
    stage = _read(tmp_path, f"**Closed by**: {SHA} · CI {CI_URL} · timed_out · recorded {RECORDED}")
    assert stage.evidence.ci_conclusion == "timed_out"
    assert stage.closed  # FR-024: the ✅ mark, whatever the evidence says

    open_stage = _read(tmp_path, f"**Closed by**: {SHA} · CI {CI_URL} · success · recorded {RECORDED}",
                       mark="⏳")
    assert not open_stage.closed and open_stage.evidence.sha == SHA  # Q3: evidence kept


@pytest.mark.parametrize("line", [
    "",
    f"**Closed by**: {SHA[:12]} · CI {CI_URL} · success · recorded {RECORDED}",       # short sha
    f"**Closed by**: {SHA.upper()} · CI {CI_URL} · success · recorded {RECORDED}",    # not lower hex
    f"**Closed by**: {SHA} · CI http://ci.example/1 · success · recorded {RECORDED}",  # not https
    f"**Closed by**: {SHA} · CI {CI_URL} · success · recorded 2026-09-28",           # not RFC 3339
    f"**Closed by**: {SHA} · CI {CI_URL} · success · recorded {RECORDED} · source: bot",
    f"**Closed by**: {SHA} · CI {CI_URL} · success",
], ids=["absent", "short-sha", "upper-sha", "http", "date-only", "unknown-source", "truncated"])
def test_a_missing_or_malformed_line_is_no_evidence(tmp_path, line):
    assert _read(tmp_path, line).evidence is None


def test_only_the_first_line_counts_and_only_inside_its_own_stage(tmp_path):
    other = "f" * 40
    stage = _read(tmp_path, f"**Closed by**: {SHA} · CI {CI_URL} · success · recorded {RECORDED}\n"
                            f"**Closed by**: {other} · CI {CI_URL} · failure · recorded {RECORDED}")
    assert stage.evidence.sha == SHA

    # The last stage's body runs on into `## Next action`; a line there is not the stage's.
    text = STAGE_STATUS.format(feature=FEATURE, mark="✅", closed_by="").replace(
        "Stage 2.\n", f"Stage 2.\n\n**Closed by**: {SHA} · CI {CI_URL} · success · recorded {RECORDED}\n")
    (tmp_path / "stage-status.md").write_text(text)
    assert read_stage_status(tmp_path).stage(1).evidence is None


# ---------- the judge: closure table, default branch, reason (T017) ----------

def _stage(repo: dict, *, mark: str, sha: str | None = None, conclusion: str = "success"):
    _write(repo, mark=mark, sha=sha, conclusion=conclusion)
    return read_stage_status(repo["root"] / ".dk" / "specs" / FEATURE).stage(1)


# (mark, evidence sha key or None, CI conclusion, closure, a phrase the reason must carry)
TABLE = [
    pytest.param("⏳", None, "success", "open", None, id="1-no-mark-no-evidence"),
    pytest.param("⏳", "main", "success", "open", "not marked", id="1-no-mark-evidence-kept"),
    pytest.param("✅", None, "success", "claimed", "no **Closed by**", id="2-claimed"),
    pytest.param("✅", "absent", "success", "unverifiable", "git fetch", id="3-not-local"),
    pytest.param("✅", "side", "success", "contradicted", "not on main", id="4-off-branch"),
    pytest.param("✅", "main", "failure", "contradicted", "CI concluded failure", id="4-ci-failed"),
    pytest.param("✅", "side", "failure", "contradicted", "not on main", id="4-off-branch-first"),
    pytest.param("✅", "main", "success", "verified", None, id="5-verified"),
]


@pytest.mark.parametrize("mark, sha_key, conclusion, closure, phrase", TABLE)
def test_the_closure_table_first_match_wins(repo, mark, sha_key, conclusion, closure, phrase):
    sha = {"main": repo["main"], "side": repo["side"], "absent": "0" * 40, None: None}[sha_key]
    stage = _stage(repo, mark=mark, sha=sha, conclusion=conclusion)
    branch = default_branch(repo["root"])

    got = judge(stage, repo["root"], branch)

    assert got.closure == closure and closure in CLOSURES
    assert stage.closed is (mark == "✅")  # FR-024: the judge never moves the claim
    if phrase is None:
        assert got.reason is None
    else:
        assert phrase in got.reason and len(got.reason) <= REASON_MAX


def test_default_branch_falls_back_to_main_without_origin(repo):
    assert default_branch(repo["root"]) == "main"


def test_default_branch_is_origin_head_when_there_is_one(repo, tmp_path):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(repo["root"]), str(clone)], check=True,
                   capture_output=True)
    assert default_branch(clone) == "origin/main"

    # Judged against origin/main: a commit only on the clone's local main is off-branch.
    _git(clone, "commit", "-q", "--allow-empty", "-m", "local only")
    local = _git(clone, "rev-parse", "HEAD")
    (clone / ".dk" / "specs" / FEATURE).mkdir(parents=True, exist_ok=True)
    stage = _stage({"root": clone}, mark="✅", sha=local)
    got = judge(stage, clone, default_branch(clone))
    assert (got.closure, got.reason) == ("contradicted", f"sha {local[:12]}… not on origin/main")


def test_without_git_evidence_is_unverifiable_and_says_why(tmp_path, repo):
    bare = tmp_path / "no-git"
    (bare / ".dk" / "specs" / FEATURE).mkdir(parents=True)
    stage = _stage({"root": bare}, mark="✅", sha=repo["main"])

    assert default_branch(bare) is None
    got = judge(stage, bare, None)
    assert got.closure == "unverifiable" and "no git repository" in got.reason
    # Rows 1 and 2 need no git at all.
    assert judge(_stage({"root": bare}, mark="✅"), bare, None).closure == "claimed"
    assert judge(_stage({"root": bare}, mark="⏳"), bare, None).closure == "open"


def test_a_default_branch_that_does_not_resolve_is_unverifiable_not_contradicted(repo):
    stage = _stage(repo, mark="✅", sha=repo["main"])
    got = judge(stage, repo["root"], "trunk")
    assert got.closure == "unverifiable" and "trunk does not resolve" in got.reason


def test_a_long_reason_is_bounded(repo):
    stage = _stage(repo, mark="✅", sha=repo["main"], conclusion="x" * 300)
    got = judge(stage, repo["root"], "main")
    assert got.closure == "contradicted" and len(got.reason) == REASON_MAX


# ---------- the writer: one `**Closed by**:` line per stage (T019) ----------

#: Two stages with a `## Next action` tail, so a write to either has bytes on both sides
#: of it that must survive untouched. Stage 2 has no exit gate: its line goes after the heading.
TWO_STAGES = """# Stage Status — 042-demo

**Pipeline state**: in-progress
**Current stage pointer**: Stage 2

---

## Stage 1 — Parser and judge ✅

**Entry gate**: feature branch created
**Exit gate type**: runtime-green
**Exit gate**: T003 — suite green
**Task range**: T001-T003

- ✅ T001 — Parser

---

## Stage 2 — Verbs ⏳

- ⏳ T004 — Verbs

---

## Next action

Stage 2.
"""


def _evidence(sha: str = SHA, conclusion: str = "success", source: str = "gh",
              ci_url: str = CI_URL) -> StageEvidence:
    return StageEvidence(sha=sha, ci_url=ci_url, ci_conclusion=conclusion,
                         recorded_at=RECORDED, source=source)


def _file(tmp_path: Path, text: str = TWO_STAGES) -> Path:
    path = tmp_path / "stage-status.md"
    path.write_bytes(text.encode())
    return path


def _outside(text: str, stage: int) -> tuple[str, str]:
    """The bytes before and after stage `stage`'s section — what a write must not touch."""
    head = text.index(f"## Stage {stage} ")
    tail = text.index("\n## ", head + 1) + 1
    return text[:head], text[tail:]


@pytest.mark.parametrize("stage, anchor", [
    (1, "**Exit gate**: T003 — suite green\n"), (2, "## Stage 2 — Verbs ⏳\n")],
    ids=["after-exit-gate", "after-heading"])
def test_a_new_line_lands_in_its_stage_and_nothing_else_moves(tmp_path, capsys, stage, anchor):
    path = _file(tmp_path)

    assert write_evidence(tmp_path, stage, _evidence()) == ("recorded", [])

    text = path.read_bytes().decode()
    assert text == TWO_STAGES.replace(anchor, anchor + _evidence().line() + "\n")
    assert _outside(text, stage) == _outside(TWO_STAGES, stage)  # FR-021: byte for byte
    assert read_stage_status(tmp_path).stage(stage).evidence == _evidence()
    assert capsys.readouterr().err == ""


def test_the_same_evidence_recorded_again_is_a_no_op(tmp_path, capsys):
    path = _file(tmp_path)
    write_evidence(tmp_path, 1, _evidence())
    before = path.read_bytes()

    # Only the recording time differs — every recording stamps a new one (Q2).
    again = StageEvidence(sha=SHA, ci_url=CI_URL, ci_conclusion="success",
                          recorded_at="2026-09-29T08:00:00Z", source=_evidence().source)
    assert write_evidence(tmp_path, 1, again) == ("unchanged", [])
    assert path.read_bytes() == before
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("change", [{"sha": "f" * 40}, {"conclusion": "failure"},
                                    {"ci_url": CI_URL + "0"}, {"source": "manual"}],
                         ids=["other-sha", "other-conclusion", "other-ci-url", "other-source"])
def test_different_evidence_replaces_the_line_in_place_and_says_so(tmp_path, capsys, change):
    path = _file(tmp_path)
    write_evidence(tmp_path, 1, _evidence())
    first = path.read_bytes().decode()

    assert write_evidence(tmp_path, 1, _evidence(**change)) == ("replaced", [_evidence().line()])

    text = path.read_bytes().decode()
    assert text == first.replace(_evidence().line(), _evidence(**change).line())
    assert text.count("**Closed by**:") == 1
    assert capsys.readouterr().err == ""  # library code prints nothing; the CLI reports


def test_a_stage_holding_several_lines_is_left_with_exactly_one(tmp_path, capsys):
    malformed = f"**Closed by**: {SHA[:12]} · CI {CI_URL} · success"
    dupe = _evidence(sha="f" * 40).line()
    _file(tmp_path, TWO_STAGES.replace("**Task range**: T001-T003\n",
                                       f"{malformed}\n**Task range**: T001-T003\n{dupe}\n"))

    # Two lines are not "the same evidence", even when one of them matches.
    assert write_evidence(tmp_path, 1, _evidence(sha="f" * 40)) == ("replaced", [malformed, dupe])

    text = (tmp_path / "stage-status.md").read_text()
    assert text == TWO_STAGES.replace("**Task range**: T001-T003\n",
                                      f"{dupe}\n**Task range**: T001-T003\n")
    assert capsys.readouterr().err == ""


def test_crlf_and_a_file_without_a_final_newline_survive(tmp_path):
    text = TWO_STAGES.replace("\n## Next action\n\nStage 2.\n", "").rstrip("\n").replace("\n", "\r\n")
    path = _file(tmp_path, text)

    write_evidence(tmp_path, 2, _evidence())
    write_evidence(tmp_path, 1, _evidence(source="actions"))

    got = path.read_bytes().decode()
    assert "\n" not in got.replace("\r\n", "")  # no bare LF introduced
    assert got.startswith(text[:text.index("## Stage 1")])
    status = read_stage_status(tmp_path)
    assert status.stage(1).evidence == _evidence(source="actions")  # `actions` round-trips
    assert status.stage(2).evidence == _evidence()


def test_a_missing_stage_or_an_unwritable_line_writes_nothing(tmp_path):
    path = _file(tmp_path)

    with pytest.raises(LookupError, match="Stage 9"):
        write_evidence(tmp_path, 9, _evidence())
    with pytest.raises(ValueError, match="not a valid"):
        write_evidence(tmp_path, 1, _evidence(sha=SHA[:12]))  # the reader would drop it

    assert path.read_bytes() == TWO_STAGES.encode()
    assert [p.name for p in tmp_path.iterdir()] == ["stage-status.md"]


# ── T020: evidence sources — gh, the Actions environment, manual (research R6) ──────────
#
# `gh` is the one fake, and it sits at the process boundary: a PATH-shimmed script that
# prints canned JSON and logs its argv. git stays real.

GH_SHIM = """#!/bin/sh
echo "$@" >> "$GH_SHIM_DIR/calls"
case "$1 $2" in
  "pr view") f=pr ;;
  "run list") f=runs ;;
  *) echo "unexpected gh call: $*" >&2; exit 99 ;;
esac
[ -f "$GH_SHIM_DIR/sleep" ] && sleep "$(cat "$GH_SHIM_DIR/sleep")"
if [ -f "$GH_SHIM_DIR/$f.exit" ]; then
  cat "$GH_SHIM_DIR/$f.err" >&2
  exit "$(cat "$GH_SHIM_DIR/$f.exit")"
fi
cat "$GH_SHIM_DIR/$f.json"
"""
ACTIONS_ENV = {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "acme/demo",
               "GITHUB_RUN_ID": "987"}


def _run_row(conclusion: str = "success", workflow: str = "ci", status: str = "completed",
             run_id: int = 1) -> dict:
    return {"url": f"https://github.com/acme/demo/actions/runs/{run_id}",
            "conclusion": conclusion if status == "completed" else "",
            "workflowName": workflow, "status": status}


@pytest.fixture
def gh(tmp_path: Path, monkeypatch):
    """Install the shim as `gh` ahead of the real one; returns its state directory."""
    shim = tmp_path / "gh-shim"
    (shim / "bin").mkdir(parents=True)
    script = shim / "bin" / "gh"
    script.write_text(GH_SHIM)
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GH_SHIM_DIR", str(shim))

    class State:
        dir = shim

        def pr(self, payload: dict) -> None:
            (shim / "pr.json").write_text(json.dumps(payload))

        def runs(self, rows: list[dict]) -> None:
            (shim / "runs.json").write_text(json.dumps(rows))

        def fail(self, verb: str, err: str, code: int = 1) -> None:
            (shim / f"{verb}.exit").write_text(str(code))
            (shim / f"{verb}.err").write_text(err)

        def calls(self) -> list[str]:
            path = shim / "calls"
            return path.read_text().splitlines() if path.exists() else []

    return State()


def _no_gh(monkeypatch, tmp_path: Path) -> None:
    """A PATH that has git but no gh."""
    bare = tmp_path / "no-gh"
    bare.mkdir()
    (bare / "git").symlink_to(subprocess.run(["which", "git"], capture_output=True, text=True,
                                             check=True).stdout.strip())
    monkeypatch.setenv("PATH", str(bare))


def test_manual_values_are_recorded_as_manual_and_need_nothing(repo, monkeypatch, tmp_path):
    _no_gh(monkeypatch, tmp_path)
    ev = collect(repo["root"], sha="HEAD", ci_url=CI_URL, ci_conclusion="failure", env={})
    assert (ev.sha, ev.ci_url, ev.ci_conclusion, ev.source) == (
        repo["main"], CI_URL, "failure", "manual")
    assert StageEvidence.parse(ev.line()) == ev  # the recorded line reads back


def test_a_short_sha_resolves_to_forty_hex(repo, gh):
    ev = collect(repo["root"], sha=repo["side"][:8], ci_url=CI_URL, ci_conclusion="success")
    assert ev.sha == repo["side"]
    assert gh.calls() == []  # manual never asks gh


def test_actions_builds_this_runs_url(repo, gh):
    ev = collect(repo["root"], sha="HEAD", ci_conclusion="success", env=ACTIONS_ENV)
    assert ev.source == "actions"
    assert ev.ci_url == "https://github.com/acme/demo/actions/runs/987"
    assert StageEvidence.parse(ev.line()).source == "actions"
    assert gh.calls() == []


def test_a_ci_conclusion_outside_actions_without_a_url_names_the_remedy(repo, gh):
    with pytest.raises(EvidenceUnavailable, match="GITHUB_RUN_ID.*--ci-url"):
        collect(repo["root"], sha="HEAD", ci_conclusion="success", env={})


def test_pr_through_gh_takes_the_merge_commit_and_its_ci(repo, gh):
    gh.pr({"state": "MERGED", "url": "https://github.com/acme/demo/pull/7",
           "mergeCommit": {"oid": repo["main"]}})
    gh.runs([_run_row("success", "ci", run_id=5), _run_row("skipped", "docs", run_id=6)])

    ev = collect(repo["root"], pr=7)

    assert (ev.sha, ev.ci_url, ev.ci_conclusion, ev.source) == (
        repo["main"], "https://github.com/acme/demo/actions/runs/5", "success", "gh")
    assert gh.calls() == [
        "pr view 7 --json mergeCommit,url,state",
        f"run list --commit {repo['main']} --json url,conclusion,workflowName,status"]


def test_sha_alone_asks_gh_for_the_run(repo, gh):
    gh.runs([_run_row("success")])
    ev = collect(repo["root"], sha="HEAD", env={})
    assert (ev.sha, ev.source) == (repo["main"], "gh")
    assert gh.calls() == [f"run list --commit {repo['main']} --json url,conclusion,workflowName,status"]


@pytest.mark.parametrize("rows, url_id, conclusion", [
    ([_run_row("success", "ci", run_id=1), _run_row("failure", "lint", run_id=2)], 2, "failure"),
    ([_run_row("cancelled", "ci", run_id=3), _run_row("success", "lint", run_id=4)], 3, "failure"),
    ([_run_row("skipped", "ci", run_id=1), _run_row("success", "lint", run_id=2)], 1, "success"),
    ([_run_row("action_required", "ci", run_id=8)], 8, "action_required"),
    # Nothing actually judged the commit: all-skipped is not success (review of #507).
    ([_run_row("skipped", "ci", run_id=4), _run_row("skipped", "docs", run_id=5)], 4, "skipped"),
    # A workflow that ran twice for the commit counts by its newest run (gh lists newest first).
    ([_run_row("success", "ci", run_id=9), _run_row("failure", "ci", run_id=1)], 9, "success"),
], ids=["any-failure", "cancelled-is-failure", "skipped-passes", "passed-through",
         "all-skipped-is-not-success", "newest-wins"])
def test_several_runs_aggregate(repo, gh, rows, url_id, conclusion):
    gh.runs(rows)
    ev = collect(repo["root"], sha="HEAD", env={})
    assert (ev.ci_url.rsplit("/", 1)[1], ev.ci_conclusion) == (str(url_id), conclusion)


def test_workflow_selects_the_run_when_several_ran(repo, gh):
    gh.runs([_run_row("failure", "lint", run_id=2), _run_row("success", "ci", run_id=1)])
    ev = collect(repo["root"], sha="HEAD", workflow="ci", env={})
    assert (ev.ci_url.rsplit("/", 1)[1], ev.ci_conclusion) == ("1", "success")
    with pytest.raises(EvidenceUnavailable, match="no CI run of workflow 'deploy'.*ran: ci, lint"):
        collect(repo["root"], sha="HEAD", workflow="deploy", env={})


def _refuses(repo: dict, match: str, **kw) -> None:
    """Exit 2, naming the remedy — and nothing in the stage file changes."""
    status = repo["root"] / ".dk" / "specs" / FEATURE / "stage-status.md"
    _write(repo, mark="⏳")
    before = status.read_bytes()
    with pytest.raises(EvidenceUnavailable, match=match) as info:
        collect(repo["root"], **{"env": {}, **kw})
    assert info.value.exit_code == 2
    assert status.read_bytes() == before


def test_no_gh_exits_two_naming_the_remedy(repo, monkeypatch, tmp_path):
    _no_gh(monkeypatch, tmp_path)
    _refuses(repo, r"gh is not on PATH.*--sha S --ci-url U --ci-conclusion C", pr=7)
    _refuses(repo, r"gh is not on PATH", sha="HEAD")


def test_unauthenticated_gh_exits_two_naming_the_remedy(repo, gh):
    gh.fail("pr", "To get started with GitHub CLI, please run:  gh auth login\n", code=4)
    _refuses(repo, r"`gh pr view` failed: To get started.*`gh auth login`", pr=7)


@pytest.mark.parametrize("payload, match", [
    ({"state": "OPEN", "mergeCommit": None}, r"PR #7 is not merged \(state OPEN\)"),
    ({"state": "MERGED", "mergeCommit": None}, "PR #7 reports no merge commit"),
], ids=["open", "no-merge-commit"])
def test_an_unmerged_pr_exits_two(repo, gh, payload, match):
    gh.pr(payload)
    _refuses(repo, match, pr=7)


@pytest.mark.parametrize("rows, match", [
    ([], "no CI run for"),
    ([_run_row(status="in_progress"), _run_row("success", "lint")], "CI still running"),
], ids=["no-run", "still-running"])
def test_no_finished_ci_exits_two(repo, gh, rows, match):
    gh.runs(rows)
    _refuses(repo, match, sha="HEAD")


def test_an_unresolvable_sha_exits_two(repo, gh):
    _refuses(repo, "'deadbeef' does not resolve to a commit here", sha="deadbeef",
             ci_url=CI_URL, ci_conclusion="success")


@pytest.mark.parametrize("kw, match", [
    ({}, "exactly one of --pr N or --sha S"),
    ({"pr": 7, "sha": "HEAD"}, "exactly one of --pr N or --sha S"),
    ({"pr": 7, "ci_conclusion": "success"}, "go with --sha S"),
    ({"sha": "HEAD", "ci_url": CI_URL}, "--ci-url needs --ci-conclusion"),
    ({"sha": "HEAD", "ci_url": CI_URL, "ci_conclusion": "green"}, "not a GitHub conclusion"),
    ({"sha": "HEAD", "ci_url": "http://ci", "ci_conclusion": "success"}, "https:// URL"),
], ids=["neither", "both", "pr-with-ci", "url-alone", "bad-conclusion", "not-https"])
def test_inconsistent_inputs_exit_two(repo, gh, kw, match):
    _refuses(repo, match, **kw)
    assert gh.calls() == []


def test_a_hung_gh_times_out_and_exits_two(repo, gh, monkeypatch):
    monkeypatch.setattr(stage_evidence, "SOURCE_TIMEOUT_S", 0.5)
    (gh.dir / "sleep").write_text("5")
    gh.runs([_run_row("success")])
    _refuses(repo, r"`gh run list` timed out after 0.5s", sha="HEAD")


def test_every_source_subprocess_is_bounded_by_thirty_seconds(repo, monkeypatch):
    seen = []
    real = subprocess.run

    def spy(argv, **kw):
        seen.append((argv[0], kw.get("timeout")))
        return real(argv, **kw)

    monkeypatch.setattr(stage_evidence.subprocess, "run", spy)
    collect(repo["root"], sha="HEAD", ci_url=CI_URL, ci_conclusion="success")
    assert stage_evidence.SOURCE_TIMEOUT_S == 30
    assert seen == [("git", 30)]



# ---------- The evidence branch: --branch > stage_evidence.branch > origin/HEAD ----------
#
# After the 3.5 cutover `main` is a different codebase and 3.x stages merge into
# `release/3.0`. Judged against `origin/HEAD` alone, every such stage would read
# `contradicted`. The branch is therefore configurable: `--branch` overrides the
# `stage_evidence.branch` key in `.dk/config.yaml`, which overrides `origin/HEAD` (else
# `main`), which stays the default.

def _release_line(repo: dict) -> str:
    """A `release/3.0` branch off `main` with a stage merged into it and not into `main`."""
    root = repo["root"]
    _git(root, "checkout", "-q", "-b", "release/3.0", repo["main"])
    (root / "stage.py").write_text("z = 3\n")
    _git(root, "add", "stage.py")
    _git(root, "commit", "-q", "-m", "stage merged into release/3.0")
    sha = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "main")
    return sha


def _config_branch(repo: dict, branch: str) -> None:
    (repo["root"] / ".dk" / "config.yaml").write_text(
        f"name: demo\nstage_evidence:\n  branch: {branch}\n")


def test_a_stage_merged_into_the_release_line_is_contradicted_without_the_config(repo, monkeypatch):
    _write(repo, mark="✅", sha=_release_line(repo))
    result = _verify(repo, monkeypatch, "--json")
    assert _stage_one(result)["closure"] == "contradicted"
    assert json.loads(result.stdout)["default_branch"] == "main"


def test_the_config_branch_makes_a_release_line_stage_verified(repo, monkeypatch):
    _write(repo, mark="✅", sha=_release_line(repo))
    _config_branch(repo, "release/3.0")
    result = _verify(repo, monkeypatch, "--json", "--strict")
    assert result.exit_code == 0, result.output
    assert _stage_one(result)["closure"] == "verified"
    assert json.loads(result.stdout)["default_branch"] == "release/3.0"


def test_the_flag_overrides_the_config(repo, monkeypatch):
    sha = _release_line(repo)
    _write(repo, mark="✅", sha=sha)
    _config_branch(repo, "release/3.0")
    result = _verify(repo, monkeypatch, "--json", "--strict", "--branch", "main")
    assert result.exit_code == 1
    assert _stage_one(result)["closure"] == "contradicted"
    assert f"not on main" in _stage_one(result)["closure_reason"]


def test_the_flag_alone_picks_the_branch(repo, monkeypatch):
    _write(repo, mark="✅", sha=_release_line(repo))
    result = _verify(repo, monkeypatch, "--json", "--branch", "release/3.0")
    assert _stage_one(result)["closure"] == "verified"


def test_default_branch_precedence(repo, tmp_path):
    root = repo["root"]
    _release_line(repo)
    assert default_branch(root) == "main"                               # no config, no origin
    _config_branch(repo, "release/3.0")
    assert default_branch(root) == "release/3.0"                        # config over the fallback
    assert default_branch(root, "main") == "main"                       # flag over config
    clone = tmp_path / "clone-cfg"
    subprocess.run(["git", "clone", "-q", str(root), str(clone)], check=True, capture_output=True)
    assert default_branch(clone) == "origin/main"                       # origin/HEAD stays the default


def test_a_configured_branch_that_does_not_resolve_is_unverifiable(repo, monkeypatch):
    _write(repo, mark="✅", sha=repo["main"])
    _config_branch(repo, "release/9.9")
    result = _verify(repo, monkeypatch, "--json")
    stage = _stage_one(result)
    assert stage["closure"] == "unverifiable"
    assert "release/9.9" in stage["closure_reason"]


def test_a_named_branch_with_only_a_remote_tracking_ref_uses_origin(repo, tmp_path, monkeypatch):
    """CI and fresh clones have `origin/release/3.0` but no local `release/3.0`."""
    sha = _release_line(repo)
    clone = tmp_path / "clone-remote-only"
    subprocess.run(["git", "clone", "-q", str(repo["root"]), str(clone)], check=True,
                   capture_output=True)
    assert _git(clone, "branch", "--list", "release/3.0") == ""
    (clone / ".dk" / "specs" / FEATURE).mkdir(parents=True, exist_ok=True)
    _config_branch({"root": clone}, "release/3.0")
    assert default_branch(clone) == "origin/release/3.0"
    _write({"root": clone}, mark="✅", sha=sha)
    result = _verify({"root": clone}, monkeypatch, "--json", "--strict")
    assert result.exit_code == 0, result.output
    assert _stage_one(result)["closure"] == "verified"


def test_a_stale_local_branch_does_not_contradict_a_fetched_upstream(repo, tmp_path, monkeypatch):
    """Review of #507: `git fetch` (the remedy this tool prints) moves `origin/<name>`, not
    the local branch. A stage merged upstream after the clone's local `release/3.0` was cut
    must read `verified` once fetched — the SHA counts if it is on `<name>` OR
    `origin/<name>`."""
    _release_line(repo)
    clone = tmp_path / "clone-stale"
    subprocess.run(["git", "clone", "-q", str(repo["root"]), str(clone)], check=True,
                   capture_output=True)
    _git(clone, "branch", "-q", "release/3.0", "origin/release/3.0")    # local, then left behind

    root = repo["root"]                                                  # upstream advances
    _git(root, "checkout", "-q", "release/3.0")
    (root / "later.py").write_text("w = 4\n")
    _git(root, "add", "later.py")
    _git(root, "commit", "-q", "-m", "stage merged upstream later")
    merged = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "main")

    _git(clone, "fetch", "-q", "origin")                                 # the printed remedy
    assert _git(clone, "rev-parse", "release/3.0") != merged             # local is stale
    assert _git(clone, "rev-parse", "origin/release/3.0") == merged

    (clone / ".dk" / "specs" / FEATURE).mkdir(parents=True, exist_ok=True)
    _config_branch({"root": clone}, "release/3.0")
    _write({"root": clone}, mark="✅", sha=merged)
    result = _verify({"root": clone}, monkeypatch, "--json", "--strict")
    assert result.exit_code == 0, result.output
    assert _stage_one(result)["closure"] == "verified"


def test_a_sha_on_neither_ref_names_both(repo, tmp_path, monkeypatch):
    _release_line(repo)
    clone = tmp_path / "clone-neither"
    subprocess.run(["git", "clone", "-q", str(repo["root"]), str(clone)], check=True,
                   capture_output=True)
    _git(clone, "branch", "-q", "release/3.0", "origin/release/3.0")
    side = _git(clone, "rev-parse", "origin/side")
    (clone / ".dk" / "specs" / FEATURE).mkdir(parents=True, exist_ok=True)
    _config_branch({"root": clone}, "release/3.0")
    _write({"root": clone}, mark="✅", sha=side)
    stage = _stage_one(_verify({"root": clone}, monkeypatch, "--json"))
    assert stage["closure"] == "contradicted"
    assert "not on release/3.0 or origin/release/3.0" in stage["closure_reason"]


@pytest.mark.parametrize("rows", [
    [_run_row("skipped", "ci", run_id=1), _run_row("mystery", "lint", run_id=2)],
    [_run_row("mystery", "ci", run_id=1), _run_row("skipped", "lint", run_id=2)],
    [_run_row("success", "ci", run_id=1), _run_row("mystery", "lint", run_id=2)],
], ids=["skipped-then-unknown", "unknown-then-skipped", "success-then-unknown"])
def test_an_undocumented_conclusion_refuses_whatever_the_order(repo, gh, rows):
    """Review of #507: `[skipped, <unknown>]` was recorded as `skipped`, bypassing the check."""
    gh.runs(rows)
    with pytest.raises(EvidenceUnavailable, match="not one GitHub documents"):
        collect(repo["root"], sha="HEAD", env={})


def test_outside_a_git_repository_verify_gives_no_fetch_advice(tmp_path, repo, monkeypatch):
    bare = tmp_path / "no-git-cli"
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    (bare / ".dk" / "specs" / FEATURE).mkdir(parents=True)
    _write({"root": bare}, mark="✅", sha=repo["main"])
    result = _verify({"root": bare}, monkeypatch, "--strict")
    assert result.exit_code == 1
    assert "no git repository" in result.output
    assert "git fetch" not in result.output
