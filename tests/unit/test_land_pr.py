"""`land pr`: push once, enqueue, wait by reading state, and believe only a green run on the branch's own head.

A real git repository with a bare `origin` on disk takes the push; `gh` is `obs_fixtures.FAKE_GH`, so every GitHub
answer is recorded and every call is logged. The watcher's sleep is a no-op.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from obs_fixtures import bindir, fake_gh  # noqa: F401
from test_land_issues import INTENT, REPO
from test_land_rows import FEATURE, build

from dkify import land, watch

BRANCH = FEATURE
TEMPLATE = """<!--
lane: null
hot_paths: null
intent: null
stage: null
size: {"files":null,"additions":null,"deletions":null}
gate: {"head":null,"result":"pending","receipt":null}
risk: null
-->

## Outcome
one imperative sentence

## Why now
one sentence

## Acceptance
the criteria

## Evidence
the commands and results

## Size and leftovers
the counts

## Rollback
the reversal
"""
CHECKLIST = """# Pre-merge checklist

- [x] FR-001 the readers — `test_land_rows.py`
- [ ] SC-006 gates green locally and in the CI replay
- [ ] SC-004 the pinned surface — `test_command_surface.py`
- [ ] SC-007 CI replay green on the final head
"""


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    """(project, feature dir, bare origin): main pushed, the feature branch one commit ahead and not pushed."""
    for key, value in (("GIT_CONFIG_GLOBAL", "/dev/null"), ("GIT_CONFIG_NOSYSTEM", "1"), ("GIT_AUTHOR_NAME", "t"),
                       ("GIT_AUTHOR_EMAIL", "t@example.com"), ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("DKIFY_NO_NOTIFY", "1")
    monkeypatch.setattr(watch, "SLEEP", lambda seconds: None)
    root, fdir = build(tmp_path, pre_merge=CHECKLIST)
    (root / ".github").mkdir()
    (root / ".github" / "pull_request_template.md").write_text(TEMPLATE, encoding="utf-8")
    (root / ".dk" / "intents").mkdir()
    (root / ".dk" / "intents" / "019-open-work-closeout.md").write_text(INTENT)
    (fdir / "spec.md").write_text("# Feature specification: Leftovers become issues and the PR merges on green\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "gc.auto", "0")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "main")
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    git(root, "remote", "add", "origin", str(origin))
    git(root, "push", "-q", "-u", "origin", "main")
    git(root, "checkout", "-q", "-b", BRANCH)
    (root / "src.txt").write_text("the change\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "T001: the change")
    monkeypatch.chdir(root)
    return root, fdir, origin


def head_of(root: Path) -> str:
    return git(root, "rev-parse", "HEAD")


def pushed(origin: Path, branch: str = BRANCH) -> str | None:
    out = subprocess.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=origin, capture_output=True, text=True)
    return out.stdout.strip() or None


def calls(log: Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def view(root: Path, **over) -> dict:
    base = {"number": 50, "state": "OPEN", "isDraft": False, "headRefOid": head_of(root), "headRefName": BRANCH,
            "baseRefName": "main", "mergeCommit": None, "mergeStateStatus": "BLOCKED", "autoMergeRequest": None,
            "reviewDecision": "", "url": "https://github.com/data-kinetic/dk/pull/50"}
    base.update(over)
    return base


def run(root: Path, **over) -> dict:
    base = {"databaseId": 4101, "headSha": head_of(root), "headBranch": BRANCH, "status": "completed", "conclusion": "success",
            "event": "pull_request", "name": "ci", "url": "https://github.com/data-kinetic/dk/actions/runs/4101"}
    base.update(over)
    return base


QUEUE_RUN = {"databaseId": 4202, "headSha": "cafe", "headBranch": "gh-readonly-queue/main/pr-50-0123", "status": "completed",
             "conclusion": "success", "event": "merge_group", "name": "ci", "url": ""}
PENDING = [{"name": "replay", "state": "PENDING", "bucket": "pending"}]
PASS = [{"name": "replay", "state": "SUCCESS", "bucket": "pass"}]
FAILED = [{"name": "replay", "state": "FAILURE", "bucket": "fail"}]
SCOPED = "HTTP/2.0 200 OK\nX-Oauth-Scopes: gist, read:org, repo, workflow\n\n{}"


def scenario(root: Path, *, views: list[dict], checks: list, runs: list[list], **extra) -> dict:
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    base = {"auth status": [""], "repo view": [REPO], "api user": [SCOPED], "pr list": [[]],
            "pr create": ["https://github.com/data-kinetic/dk/pull/50"], "pr ready": [""], "pr merge": [""],
            "view": views or [merged], "checks": checks, "compare": [{"behind_by": 0}], "comments": [[]], "reviews": [[]],
            "run list": runs, "run": [{"jobs": []}]}
    base.update(extra)
    return base


def test_the_proof_accepts_only_a_green_completed_run_on_the_head() -> None:
    green = {"databaseId": 1, "headSha": "aaa", "status": "completed", "conclusion": "success", "event": "pull_request"}
    assert land.proof([green], "aaa")[0] == land.ACCEPTED
    assert land.proof([dict(green, conclusion="cancelled")], "aaa")[0] == land.CANCELLED
    assert land.proof([dict(green, status="in_progress", conclusion=None)], "aaa")[0] == land.IN_PROGRESS
    assert land.proof([dict(green, conclusion="failure")], "aaa")[0] == land.RED
    assert land.proof([green], "bbb")[0] == land.OTHER_SHA
    assert land.proof([], "aaa")[0] == land.NO_RUN
    assert land.proof([dict(green, event="merge_group")], "aaa")[0] == land.NO_RUN, "a queue run is not the branch's replay"
    newest_first = [dict(green, databaseId=2, conclusion="failure"), dict(green, databaseId=1)]
    assert land.proof(newest_first, "aaa") == (land.RED, newest_first[0]), "the newest run on the head decides"


def test_a_green_pr_is_pushed_opened_enqueued_watched_and_read_back(repo, fake_gh) -> None:
    root, fdir, origin = repo
    head = head_of(root)
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    log = fake_gh(scenario(root, views=[view(root), view(root), view(root), merged], checks=[PENDING, PASS],
                           runs=[[run(root)], [QUEUE_RUN]]))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert pushed(origin) == head, "pushed once, to origin"
    assert landing["state"] == "merged" and landing["pr"] == 50 and landing["merge_sha"] == "feedface" * 5
    assert landing["run"] == 4101 and landing["queue_run"] == 4202 and landing["ticked"] == 2
    made = calls(log)
    assert [c[:2] for c in made if c[:2] in (["pr", "create"], ["pr", "merge"])] == [["pr", "create"], ["pr", "merge"]]
    merge = next(c for c in made if c[:2] == ["pr", "merge"])
    assert merge[2:] == ["50", "--merge", "--auto"]
    assert [c for c in made if c[:2] == ["pr", "view"]][-1][2] == "50", "the PR is read back after the wait"
    checklist = (fdir / "checklists" / "pre-merge.md").read_text()
    assert f"- [x] SC-006 gates green locally and in the CI replay — CI replay run 4101 on {head[:7]} completed success" in checklist
    assert f"- [x] SC-007 CI replay green on the final head — CI replay run 4101 on {head[:7]}" in checklist
    assert "- [ ] SC-004 the pinned surface" in checklist, "an item that does not cite the replay stays as it is"
    context = (fdir / "memory" / "context.md").read_text()
    assert "## Pointers" in context and f"- Landing: PR #50 merged as `{'feedface' * 5}`" in context
    assert "replay run 4101" in context and "merge-group run 4202" in context
    state = json.loads((fdir / "memory" / "land.json").read_text())
    assert state["schema"] == "dk.land.v1" and state["state"] == "merged" and state["head"] == head
    assert state["pr"] == 50 and state["attempt"] == 1 and state["run"] == 4101 and state["queue_run"] == 4202


def test_a_red_replay_stops_with_the_gate_the_log_and_the_attempt(repo, fake_gh) -> None:
    root, fdir, origin = repo
    head = head_of(root)
    jobs = {"jobs": [{"name": "replay (lint, typecheck, test, dkify check)", "conclusion": "failure",
                      "steps": [{"name": "lint", "conclusion": "success"}, {"name": "test", "conclusion": "failure"}]}]}
    log = fake_gh(scenario(root, views=[view(root), view(root)], checks=[FAILED], runs=[[run(root, conclusion="failure")]],
                           **{"run": [jobs, "FAIL tests/unit/test_x.py::test_y\n"]}))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=60)
    message = str(caught.value)
    assert caught.value.code == 1 and message.startswith("red: run 4101 on " + head[:7]) and "failed at test" in message
    assert "attempt 1 of 3" in message and ".dk/runs/land/019-open-work-closeout-4101.log" in message
    assert (root / ".dk/runs/land/019-open-work-closeout-4101.log").read_text().startswith("FAIL tests/unit/test_x.py")
    state = json.loads((fdir / "memory" / "land.json").read_text())
    assert state["state"] == "red" and state["attempt"] == 1 and state["gate"] == "test" and state["run"] == 4101
    assert pushed(origin) == head
    assert not [c for c in calls(log) if c[:2] == ["run", "rerun"]], "nothing is retried"
    assert "- [ ] SC-006" in (fdir / "checklists" / "pre-merge.md").read_text(), "nothing ticked on red"


@pytest.mark.parametrize("variant, expected", [
    ("cancelled", "was cancelled (superseded by a later push)"),
    ("in_progress", "is still running"),
    ("other_sha", "not this head"),
])
def test_a_cancelled_running_or_foreign_run_is_not_proof(repo, fake_gh, variant: str, expected: str) -> None:
    root, fdir, _ = repo
    runs = {"cancelled": run(root, conclusion="cancelled"), "in_progress": run(root, status="in_progress", conclusion=None),
            "other_sha": run(root, headSha="0" * 40)}[variant]
    fake_gh(scenario(root, views=[view(root), view(root)], checks=[FAILED], runs=[[runs]]))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert str(caught.value).startswith("not proven: #50 is OPEN") and expected in str(caught.value)
    assert "- [ ] SC-006" in (fdir / "checklists" / "pre-merge.md").read_text()


def test_the_timeout_keeps_the_wait_resumable(repo, fake_gh) -> None:
    root, fdir, _ = repo
    fake_gh(scenario(root, views=[view(root)], checks=[PENDING], runs=[[run(root, status="in_progress", conclusion=None)]]))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=0.001)
    assert caught.value.code == 4 and "timed out" in str(caught.value)
    # #973: the timeout says the queue has not merged it, and never presents the replay as acceptance
    assert "the queue has not merged it" in str(caught.value) and "is not a merge" in str(caught.value)
    assert json.loads((fdir / "memory" / "land.json").read_text())["state"] == "waiting"


@pytest.mark.parametrize("decision", ["REVIEW_REQUIRED", "CHANGES_REQUESTED"])
def test_a_review_rule_stops_before_the_enqueue(repo, fake_gh, decision: str) -> None:
    root, fdir, _ = repo
    log = fake_gh(scenario(root, views=[view(root, reviewDecision=decision)], checks=[PASS], runs=[[run(root)]]))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert f"review required on #50 ({decision}): a person approves" in str(caught.value)
    assert json.loads((fdir / "memory" / "land.json").read_text())["state"] == "review_required"
    assert not [c for c in calls(log) if c[:2] == ["pr", "merge"]], "never enqueues"
    assert not [c for c in calls(log) if c[:2] == ["pr", "review"]], "never approves"


def test_a_workflow_change_without_the_scope_is_refused_before_the_push(repo, fake_gh) -> None:
    root, fdir, origin = repo
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text("name: ci\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "ci")
    log = fake_gh(scenario(root, views=[view(root)], checks=[PASS], runs=[[run(root)]],
                           **{"api user": ["HTTP/2.0 200 OK\nX-Oauth-Scopes: gist, read:org, repo\n\n{}"]}))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert caught.value.code == 2 and "`workflow` scope" in str(caught.value) and ".github/workflows/ci.yml" in str(caught.value)
    assert pushed(origin) is None, "refused before the push"
    assert not [c for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "merge"])]
    # the control: the same branch with the scope present pushes
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    fake_gh(scenario(root, views=[view(root), merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]]))
    assert land.pr(root, fdir, yes=True, timeout_s=60)["state"] == "merged"
    assert pushed(origin) == head_of(root)


def test_a_push_during_a_wait_is_refused(repo, fake_gh) -> None:
    root, fdir, origin = repo
    land.save_state(fdir, pr=50, head="1" * 40, attempt=1, state="waiting", run=4100)
    log = fake_gh(scenario(root, views=[view(root)], checks=[PASS], runs=[[run(root)]]))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert "a wait is in progress on 1111111" in str(caught.value) and "supersede" in str(caught.value)
    assert pushed(origin) is None and not [c for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "merge"])]


def test_the_third_red_attempt_hands_over(repo, fake_gh) -> None:
    root, fdir, origin = repo
    land.save_state(fdir, pr=50, head="2" * 40, attempt=3, state="red", run=4100, logs=[".dk/runs/land/a.log"])
    fake_gh(scenario(root, views=[view(root)], checks=[PASS], runs=[[run(root)]]))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert str(caught.value).startswith("hand over: 3 red attempts on PR #50") and ".dk/runs/land/a.log" in str(caught.value)
    assert pushed(origin) is None


def test_a_red_then_a_fix_counts_the_attempt_and_pushes_the_new_head(repo, fake_gh) -> None:
    root, fdir, origin = repo
    jobs = {"jobs": [{"name": "replay", "conclusion": "failure", "steps": [{"name": "typecheck", "conclusion": "failure"}]}]}
    fake_gh(scenario(root, views=[view(root), view(root)], checks=[FAILED], runs=[[run(root, conclusion="failure")]],
                     **{"run": [jobs, "log"]}))
    with pytest.raises(land.Refused):
        land.pr(root, fdir, yes=True, timeout_s=60)
    (root / "src.txt").write_text("the fix\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "fix")
    fixed = head_of(root)
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    fake_gh(scenario(root, views=[view(root), merged], checks=[PASS], runs=[[run(root, databaseId=4102)], [QUEUE_RUN]],
                     **{"pr list": [[{"number": 50, "state": "OPEN", "isDraft": False, "url": "", "headRefOid": fixed}]]}))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["state"] == "merged" and landing["run"] == 4102 and pushed(origin) == fixed
    state = json.loads((fdir / "memory" / "land.json").read_text())
    assert state["attempt"] == 2 and state["head"] == fixed


def test_an_already_merged_pr_is_recorded_without_a_push(repo, fake_gh) -> None:
    root, fdir, origin = repo
    head = head_of(root)
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    log = fake_gh(scenario(root, views=[merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]],
                           **{"pr list": [[{"number": 50, "state": "MERGED", "isDraft": False, "url": "", "headRefOid": head}]]}))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["state"] == "merged" and landing["ticked"] == 2
    assert pushed(origin) is None and not [c for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "merge"])]


def test_a_merged_pr_behind_the_head_is_an_earlier_landing_so_a_new_pr_is_opened(repo, fake_gh) -> None:
    """FR-007: the branch went on after its merge (post-merge records, a follow-up); the old PR is not this landing."""
    root, fdir, origin = repo
    head = head_of(root)
    earlier = {"number": 49, "state": "MERGED", "isDraft": False, "url": "", "headRefOid": "9" * 40}
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    log = fake_gh(scenario(root, views=[view(root), merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]],
                           **{"pr list": [[earlier]]}))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["pr"] == 50 and pushed(origin) == head
    assert [c[:2] for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "merge"])] == [["pr", "create"], ["pr", "merge"]]
    assert not [c for c in calls(log) if c[:2] == ["pr", "view"] and c[2] == "49"], "the earlier PR is not read as this one"


def test_a_landing_sweeps_the_intents_and_writes_the_board_after_the_record(repo, fake_gh) -> None:
    """Feature 023 FR-009 (T010): the merge moves intents, so `land pr` runs the sweep and rewrites the board once the
    landing is recorded. Here 019 lists a feature with no tasks.md and a merge that main does not hold: in-progress."""
    root, fdir, origin = repo
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    fake_gh(scenario(root, views=[view(root), view(root), view(root), merged], checks=[PENDING, PASS], runs=[[run(root)], [QUEUE_RUN]]))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["state"] == "merged" and landing["sweep"]["changes"] == [{"intent": "019", "from": "draft", "to": "in-progress"}]
    assert landing["sweep"]["board"] == ".dk/intents/STATUS.md" and landing["sweep"]["board_changed"] is True
    intent_text = (root / ".dk" / "intents" / "019-open-work-closeout.md").read_text()
    assert 'status: "in-progress"' in intent_text and "# Intent" in intent_text
    board = (root / ".dk" / "intents" / "STATUS.md").read_text()
    assert "## Resume" in board and "| 019 |" in board
    state = json.loads((fdir / "memory" / "land.json").read_text())
    assert state["state"] == "merged" and state["pr"] == 50, "the landing record was saved before the sweep"


def test_the_post_merge_sweep_fetches_the_default_branch_so_the_landed_intent_completes(repo, fake_gh) -> None:
    """T012 (judge on T010): the merge just made is on origin, not in this clone; the sweep fetches it first, so a
    feature with every row ticked goes `complete` in the same invocation."""
    root, fdir, origin = repo
    (fdir / "tasks.md").write_text("# Tasks\n\n## Phase 1 — All\n\n- [x] T001 [kind:code] the change — `src.txt`\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "T001: the change, ticked")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    head = head_of(root)
    # the merge happens "on GitHub": made here, pushed to origin, then forgotten by this clone (main and origin/main reset)
    old_main = git(root, "rev-parse", "main")
    git(root, "checkout", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "-m", "Merge pull request #50", BRANCH)
    merge_sha = head_of(root)
    git(root, "push", "-q", "origin", "main")
    git(root, "reset", "-q", "--hard", old_main)
    git(root, "update-ref", "refs/remotes/origin/main", old_main)
    git(root, "checkout", "-q", BRANCH)
    merged = view(root, state="MERGED", mergeCommit={"oid": merge_sha})
    fake_gh(scenario(root, views=[view(root), view(root), view(root), merged], checks=[PENDING, PASS], runs=[[run(root)], [QUEUE_RUN]]))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["state"] == "merged" and landing["merge_sha"] == merge_sha
    assert landing["sweep"]["changes"] == [{"intent": "019", "from": "draft", "to": "complete"}], landing["sweep"]
    assert git(root, "rev-parse", "refs/remotes/origin/main") == merge_sha, "fetched"
    assert ".dk/intents/019-open-work-closeout.md" in landing["sweep"]["uncommitted"]


def test_a_sweep_that_fails_never_undoes_the_landing(repo, fake_gh, monkeypatch) -> None:
    from dkify import intent_sweep

    root, fdir, origin = repo
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    fake_gh(scenario(root, views=[view(root), view(root), view(root), merged], checks=[PENDING, PASS], runs=[[run(root)], [QUEUE_RUN]]))

    def boom(project, *, dry_run=True, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(intent_sweep, "sweep", boom)
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["state"] == "merged" and landing["merge_sha"] == "feedface" * 5 and landing["sweep"] == {"error": "boom"}
    assert json.loads((fdir / "memory" / "land.json").read_text())["state"] == "merged"
    assert 'status: "draft"' in (root / ".dk" / "intents" / "019-open-work-closeout.md").read_text()
    assert not (root / ".dk" / "intents" / "STATUS.md").exists()
    assert "- Landing: PR #50 merged" in (fdir / "memory" / "context.md").read_text()


def test_an_open_pr_whose_head_is_not_behind_this_head_is_refused_before_the_enqueue(repo, fake_gh) -> None:
    """Issue #38 (P1 on PR #37): another checkout pushed the branch. The stale local remote ref would say "pushed";
    the fetch refreshes it, the diverged head is refused, nothing is pushed and nothing is enqueued."""
    root, fdir, origin = repo
    theirs = head_of(root)
    git(root, "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    git(root, "update-ref", "-d", f"refs/remotes/origin/{BRANCH}")   # this checkout never fetched it
    git(root, "reset", "-q", "--hard", "main")
    (root / "other.txt").write_text("a different change\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "T002: a different change")
    head = head_of(root)
    log = fake_gh(scenario(root, views=[view(root, headRefOid=theirs)], checks=[PASS], runs=[[run(root)]],
                           **{"pr list": [[{"number": 50, "state": "OPEN", "isDraft": False, "url": "", "headRefOid": theirs}]]}))
    with pytest.raises(land.Refused) as exc:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert exc.value.code == 2 and theirs[:7] in str(exc.value) and "another checkout" in str(exc.value)
    assert pushed(origin) == theirs, "nothing pushed over it"
    assert not [c for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "merge"])]
    assert head != theirs


def test_an_open_pr_at_another_head_is_refused_though_origin_matches_the_head(repo, fake_gh) -> None:
    """Issue #38: origin already holds this head, but the open PR carries another commit. The PR is refused before
    the enqueue, naming both shas, so the other checkout's commit is never merged."""
    root, fdir, origin = repo
    head = head_of(root)
    git(root, "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    git(root, "fetch", "-q", "origin", BRANCH)
    theirs = "b" * 40
    log = fake_gh(scenario(root, views=[view(root, headRefOid=theirs)], checks=[PASS], runs=[[run(root)]],
                           **{"pr list": [[{"number": 50, "state": "OPEN", "isDraft": False, "url": "", "headRefOid": theirs}]]}))
    with pytest.raises(land.Refused) as exc:
        land.pr(root, fdir, yes=True, timeout_s=60)
    assert exc.value.code == 2 and theirs[:7] in str(exc.value) and head[:7] in str(exc.value)
    assert not [c for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "merge"])]
    assert pushed(origin) == head, "the push never happened: origin was already at this head"


def test_a_landing_after_a_recorded_merged_landing_starts_at_attempt_one(repo, fake_gh) -> None:
    """The attempt counter belongs to one PR: the records pushed after a merge are a new landing, not attempt 2."""
    root, fdir, origin = repo
    land.save_state(fdir, pr=49, head="9" * 40, attempt=2, state="merged", merged="feedface" * 5, run=4000, queue_run=4100)
    earlier = {"number": 49, "state": "MERGED", "isDraft": False, "url": "", "headRefOid": "9" * 40}
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    fake_gh(scenario(root, views=[view(root), merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]], **{"pr list": [[earlier]]}))
    landing = land.pr(root, fdir, yes=True, timeout_s=60)
    assert landing["pr"] == 50 and pushed(origin) == head_of(root)
    state = json.loads((fdir / "memory" / "land.json").read_text())
    assert state["attempt"] == 1 and state["pr"] == 50


def test_a_draft_is_marked_ready_and_without_yes_nobody_is_asked_off_a_terminal(repo, fake_gh, monkeypatch) -> None:
    root, fdir, origin = repo
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    draft = {"number": 50, "state": "OPEN", "isDraft": True, "url": "", "headRefOid": head_of(root)}
    log = fake_gh(scenario(root, views=[view(root, isDraft=True), merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]],
                           **{"pr list": [[draft]]}))
    with pytest.raises(land.Refused) as caught:
        land.pr(root, fdir, yes=False, timeout_s=60)
    assert caught.value.code == 2 and "--yes" in str(caught.value) and pushed(origin) is None
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    monkeypatch.setattr("sys.stdin", type("Tty", (), {"isatty": staticmethod(lambda: True)})())
    log = fake_gh(scenario(root, views=[view(root, isDraft=True), merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]],
                           **{"pr list": [[draft]]}))
    assert land.pr(root, fdir, yes=False, timeout_s=60)["state"] == "merged"
    assert ["pr", "ready", "50"] in calls(log) and not [c for c in calls(log) if c[:2] == ["pr", "create"]]


def test_the_command_reports_the_landing_and_the_refusal_codes(repo, fake_gh, capsys) -> None:
    import argparse

    root, fdir, _ = repo
    merged = view(root, state="MERGED", mergeCommit={"oid": "feedface" * 5})
    fake_gh(scenario(root, views=[view(root), merged], checks=[PASS], runs=[[run(root)], [QUEUE_RUN]]))
    assert land.cmd_pr(argparse.Namespace(feature="019", yes=True, timeout="45m", dry_run=False)) == 0
    assert "merged: PR #50 as feedfac" in capsys.readouterr().out
    fake_gh({"auth status": [{"__exit__": 1, "out": ""}]})
    assert land.cmd_pr(argparse.Namespace(feature="019", yes=True, timeout="45m", dry_run=False)) == 2


def test_a_dry_run_prints_the_body_and_writes_nothing(repo, fake_gh, capsys) -> None:
    import argparse

    root, fdir, origin = repo
    log = fake_gh(scenario(root, views=[], checks=[], runs=[]))

    assert land.cmd_pr(argparse.Namespace(feature="019", yes=True, timeout="45m", dry_run=True)) == 0

    out = capsys.readouterr().out
    assert "dry run:" in out
    assert "lane: null" in out and "## Rollback" in out, "the repository's header keys and sections are rendered"
    assert '"result": "unavailable"' in out, "no attempt belongs to this head, so the gate is not pass"
    assert pushed(origin) is None, "a dry run pushes nothing"
    writes = [c for c in calls(log) if c[:2] in (["pr", "create"], ["pr", "ready"], ["pr", "merge"])]
    assert writes == [], f"a dry run writes nothing on GitHub: {writes}"


def test_a_missing_template_refuses_rather_than_inventing_a_body(repo, fake_gh) -> None:
    import argparse

    root, fdir, origin = repo
    (root / ".github" / "pull_request_template.md").unlink()
    fake_gh(scenario(root, views=[], checks=[], runs=[]))

    assert land.cmd_pr(argparse.Namespace(feature="019", yes=True, timeout="45m", dry_run=True)) == 2

    assert pushed(origin) is None, "a refusal pushes nothing"


def test_a_missing_template_refuses_before_the_push(repo, fake_gh, monkeypatch) -> None:
    """#987: the branch was pushed and only then refused for the template the repository did not have."""
    import argparse

    root, fdir, origin = repo
    (root / ".github" / "pull_request_template.md").unlink()
    fake_gh(scenario(root, views=[], checks=[], runs=[]))
    monkeypatch.chdir(root)
    assert land.cmd_pr(argparse.Namespace(feature="019", yes=True, timeout="45m", dry_run=False)) == 2
    assert pushed(origin) is None, "a refusal pushes nothing"
