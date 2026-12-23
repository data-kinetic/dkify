"""Each sweep shares successful Git discovery without sharing evidence across runs."""

from pathlib import Path

import pytest
from dkify import intent_sweep, paths
from test_intent_sweep import ONREF_BRANCH, build, by_id, git

TOPIC = "003-dkify-320-clean-break"


def test_one_scan_per_sweep_and_fresh_refs_next_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = build(tmp_path, unmerged=(TOPIC,))
    original = paths.git
    calls = []

    def count(project, *args, **kwargs):
        calls.append(args)
        return original(project, *args, **kwargs)

    monkeypatch.setattr(paths, "git", count)
    states = by_id(intent_sweep.sweep(root))
    assert states["003"].features[0].ref == TOPIC
    assert states["023"].features[0].ref == ONREF_BRANCH
    assert sorted(args[-1] for args in calls if args[0] == "ls-tree") == sorted(
        f"{ref}:.dk/specs" for ref in ("main", TOPIC, ONREF_BRANCH)
    )
    assert sum(args[0] == "for-each-ref" for args in calls) == 1
    assert calls.count(("rev-parse", "--show-toplevel")) == 1

    git(root, "branch", "-m", TOPIC, "renamed")
    git(root, "branch", "-f", ONREF_BRANCH, "main")
    fresh = by_id(intent_sweep.sweep(root))
    assert fresh["003"].features[0].ref == "renamed"
    assert fresh["023"].missing == [f"intent 023: feature {ONREF_BRANCH} exists on no ref"]


def test_failed_tree_lookup_is_retried_for_the_next_feature(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = build(tmp_path, unmerged=(TOPIC,))
    original = paths.git
    attempts = 0

    def transient_failure(project, *args, **kwargs):
        nonlocal attempts
        if args == ("ls-tree", "--name-only", f"{ONREF_BRANCH}:.dk/specs"):
            attempts += 1
            if attempts == 1:
                return None
        return original(project, *args, **kwargs)

    monkeypatch.setattr(paths, "git", transient_failure)
    states = by_id(intent_sweep.sweep(root))
    assert attempts == 2
    assert states["023"].features[0].ref == ONREF_BRANCH


def test_checkout_only_sweep_skips_ref_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = build(tmp_path)
    git(root, "merge", "--ff-only", ONREF_BRANCH)
    original = paths.git

    def local_only(project, *args, **kwargs):
        assert args[0] not in {"for-each-ref", "ls-tree"}
        return original(project, *args, **kwargs)

    monkeypatch.setattr(paths, "git", local_only)
    feature = by_id(intent_sweep.sweep(root))["023"].features[0]
    assert feature.ref is None and feature.merged


@pytest.mark.parametrize("other_status", ["ready", "complete"])
@pytest.mark.parametrize("reverse", [True, False])
def test_duplicate_ids_cannot_be_recommended_or_satisfy_dependencies(
    tmp_path: Path, other_status: str, reverse: bool
) -> None:
    def state(iid, slug, status, deps=()):
        return intent_sweep.State(iid, tmp_path / f"{iid}-{slug}.md", status, status, [], depends_on=list(deps))

    states = [
        state("001", "first", "ready"),
        state("001", "second", other_status),
        state("002", "dependent", "ready", ["001-second"]),
        state("003", "safe", "ready"),
    ]
    if reverse:
        states.reverse()
    report = intent_sweep.Report(True, states, None, "", None)
    rec = intent_sweep.recommend(tmp_path, report)
    assert rec.intent == "003" and rec.candidates == ["003"]
    assert len(rec.excluded) == 2
    assert "duplicate" in rec.reasons["001"]
    assert "001" in rec.reasons["002"] and "duplicate" in rec.reasons["002"]

    # Even two complete records cannot establish a unique dependency.
    for item in states:
        if item.id == "001":
            item.derived = "complete"
    report.states = [s for s in states if s.id != "003"]
    blocked = intent_sweep.recommend(tmp_path, report)
    assert blocked.intent is None and not blocked.command and not blocked.candidates
    assert "001" in blocked.reason and "duplicate" in blocked.reason


@pytest.mark.parametrize("filename", ["tasks.md", "stage-status.md"])
@pytest.mark.parametrize("change", ["unstaged", "staged", "untracked", "ignored"])
def test_only_committed_local_completion_can_unlock_a_dependency(
    tmp_path: Path, filename: str, change: str
) -> None:
    root = build(tmp_path)
    path = root / ".dk/specs" / TOPIC / filename
    done = path.read_text()
    if change in {"untracked", "ignored"}:
        path.unlink()
        if change == "ignored":
            (root / ".gitignore").write_text(f"/.dk/specs/{TOPIC}/{filename}\n")
    else:
        path.write_text(done.replace("[x]", "[ ]", 1).replace("state**: done", "state**: in-progress"))
    git(root, "add", "-A")
    git(root, "commit", "-qm", "no committed completion evidence")
    path.write_text(done)
    if change == "staged":
        git(root, "add", str(path))

    states = by_id(intent_sweep.sweep(root))
    assert states["003"].features[0].finished
    assert states["003"].features[0].merged is None
    assert states["003"].derived == "in-progress"
    assert states["004"].derived == "complete"

    git(root, "add", "-f", str(path))
    git(root, "commit", "-qm", "commit the local evidence")
    assert by_id(intent_sweep.sweep(root))["003"].derived == "complete"


def test_deleting_an_open_stage_does_not_complete_a_feature(tmp_path: Path) -> None:
    root = build(tmp_path)
    stage = root / ".dk/specs" / TOPIC / "stage-status.md"
    stage.write_text(stage.read_text().replace("state**: done", "state**: in-progress"))
    git(root, "commit", "-qam", "open stage")
    stage.unlink()
    assert intent_sweep.evidence(root, TOPIC, "main").merged is None


def test_one_failed_status_check_withholds_only_checkout_proof(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = build(tmp_path)
    original = paths.git
    checks = []

    def no_status(project, *args, **kwargs):
        if "status" in args:
            checks.append(args)
            return None
        return original(project, *args, **kwargs)

    monkeypatch.setattr(paths, "git", no_status)
    states = by_id(intent_sweep.sweep(root))
    assert len(checks) == 1 and "--no-optional-locks" in checks[0]
    assert states["003"].derived == states["004"].derived == "in-progress"
    assert states["023"].features[0].merged is False


def test_uncommitted_blocker_removal_cannot_supply_clean_evidence(tmp_path: Path) -> None:
    root = build(tmp_path)
    blocker = root / ".dk/specs" / TOPIC / "memory/blockers.md"
    blocker.parent.mkdir(exist_ok=True)
    blocker.write_text("## B001 — Waiting\n**Status**: Active\n")
    git(root, "add", str(blocker))
    git(root, "commit", "-qm", "active blocker")
    blocker.write_text("## B001 — Waiting\n**Status**: Resolved\n")
    assert by_id(intent_sweep.sweep(root))["003"].derived == "in-progress"


def test_local_landing_checkpoint_requires_matching_merged_feature(tmp_path: Path) -> None:
    from dkify import land

    root = build(tmp_path)
    feature = root / ".dk/specs" / TOPIC
    old = git(root, "rev-parse", "main")
    git(root, "checkout", "-qb", "work")
    tasks = feature / "tasks.md"
    tasks.write_text(tasks.read_text().replace("Row 1 ", "Changed row 1 "))
    git(root, "commit", "-qam", "new evidence")
    head = git(root, "rev-parse", "HEAD")

    # An old main SHA is an ancestor but does not contain this feature revision.
    land.save_state(feature, pr=42, state="merged", head=head, merged=old)
    assert by_id(intent_sweep.sweep(root))["003"].derived == "in-progress"

    # Land saves its checkpoint before sweeping, including after a squash merge.
    git(root, "checkout", "-q", "main")
    git(root, "merge", "--squash", "work")
    git(root, "commit", "-qm", "squash the feature")
    merged = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "-q", "work")
    land.save_state(feature, pr=42, state="merged", head=head, merged=merged)
    state = by_id(intent_sweep.sweep(root))["003"]
    assert state.derived == "complete" and state.features[0].landing == merged


def test_factory_waits_for_committed_dependency_evidence(tmp_path: Path) -> None:
    from dkify import factory
    from test_factory import project

    root = project(tmp_path)
    path = root / ".dk/specs/019-open-work-closeout/tasks.md"
    done = path.read_text()
    path.write_text(done.replace("[x]", "[ ]", 1))
    git(root, "commit", "-qam", "reopen a task for 019")
    path.write_text(done)
    with pytest.raises(factory.Refused, match="not eligible"):
        factory.claim(root, "020")
    assert factory.status(root)["state"] == "idle"
    git(root, "commit", "-qam", "finish 019")
    assert factory.claim(root, "020")["intent"] == "020"
