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
