"""Planning shares one fenced claim across worktrees. No planning or delivery side effects."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from dkify import cli, factory
from test_intent_sweep import build, git


def project(tmp_path: Path) -> Path:
    root = build(tmp_path)
    (root / ".dk/config.toml").touch()
    for path in (root / ".dk/intents").glob("0*.md"):
        if path.name[:3] in {"018", "020", "021", "022"}:
            path.write_text(path.read_text().replace('status: "draft"', 'status: "ready"'))
    git(root, "add", ".dk/intents")
    git(root, "commit", "-qm", "declare the ready queue")
    return root


def spec(root: Path, *, staged: bool) -> None:
    path = root / ".dk/specs/099-different-number"
    path.mkdir(exist_ok=True)
    (path / "spec.md").write_text("# Result\n\n**Input**: `.dk/intents/021-land-step.md`\n\n## Requirements\n")
    if staged:
        (path / "stage-status.md").write_text(
            "**Pipeline state**: planned\n**Current stage pointer**: Stage 1\n\n## Stage 1 — Build ⏳\n"
        )


def test_claim_finish_and_fence(tmp_path: Path) -> None:
    root = project(tmp_path)
    held = factory.claim(root)
    assert held["intent"] == "021" and "021-land-step.md" in held["command"]
    assert "claim" not in factory.status(root)
    with pytest.raises(factory.Refused, match="occupied"):
        factory.claim(root, "020")
    with pytest.raises(factory.Refused, match="owner"):
        factory.finish(root, "wrong", reason="cancelled")
    with pytest.raises(factory.Refused, match="feature"):
        factory.finish(root, held["claim"])
    spec(root, staged=False)
    with pytest.raises(factory.Refused, match="stage"):
        factory.finish(root, held["claim"])
    spec(root, staged=True)
    result = factory.finish(root, held["claim"])
    assert result["feature"] == "099-different-number"
    assert factory.status(root)["state"] == "done"
    assert factory.claim(root)["intent"] == "020"


def test_expired_owner_cannot_release_replacement(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    first = factory.claim(root)
    clock = time.time() + 6 * 3600 + 1
    monkeypatch.setattr(factory.time, "time", lambda: clock)
    second = factory.claim(root, "022")
    assert second["claim"] != first["claim"]
    with pytest.raises(factory.Refused, match="owner"):
        factory.finish(root, first["claim"], reason="late")
    with pytest.raises(factory.Refused, match="reason"):
        factory.finish(root, second["claim"], reason=" ")
    assert factory.finish(root, second["claim"], reason="scope changed")["state"] == "abandoned"


def test_dependency_and_shape_refusals_never_take_the_lane(tmp_path: Path) -> None:
    root = project(tmp_path)
    for iid in ("018", "001", "999"):
        with pytest.raises(factory.Refused):
            factory.claim(root, iid)
    path = root / ".dk/intents/021-land-step.md"
    path.write_text(path.read_text().replace("features: []", "complexity: XL\nfeatures: []"))
    with pytest.raises(factory.Refused):
        factory.claim(root, "021")
    assert factory.status(root)["state"] == "idle"


def test_two_worktrees_cannot_win_one_plan(tmp_path: Path) -> None:
    root = project(tmp_path)
    other = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "--detach", str(other))
    (other / ".dk/config.toml").touch()

    def enter(path):
        try:
            return path, factory.claim(path)
        except factory.Refused:
            return path, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(enter, [root, other]))
    [(winner, held)] = [(p, h) for p, h in results if h]
    loser = other if winner == root else root
    assert factory.status(loser)["state"] == "held"
    with pytest.raises(factory.Refused):
        factory.finish(loser, held["claim"], reason="wrong checkout")
    factory.finish(winner, held["claim"], reason="test")


def test_invalid_record_is_preserved(tmp_path: Path) -> None:
    root = project(tmp_path)
    file = root / ".dk/runs/factory/plan.json"
    file.parent.mkdir(parents=True)
    file.write_text('{"state":"held"}')
    with pytest.raises(factory.Refused):
        factory.claim(root)
    assert json.loads(file.read_text()) == {"state": "held"}


def test_factory_is_reachable_from_the_cli(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    monkeypatch.chdir(root)
    parser = cli.build_parser()
    args = parser.parse_args(["factory", "plan", "--intent", "020"])
    assert args.fn(args) == 0
    assert factory.status(root)["intent"] == "020"


def test_completed_plan_is_visible_in_status_and_cannot_be_planned_in_sibling(tmp_path: Path) -> None:
    from dkify import intent_sweep

    root = project(tmp_path)
    other = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "--detach", str(other))
    (other / ".dk/config.toml").touch()
    held = factory.claim(root)
    spec(root, staged=True)
    factory.finish(root, held["claim"])
    assert next(s for s in intent_sweep.sweep(root).states if s.id == "021").derived == "in-progress"
    with pytest.raises(factory.Refused):
        factory.claim(other, "021")
    assert factory.claim(other)["intent"] == "020"


def test_changed_intent_or_ambiguous_stage_cannot_complete(tmp_path: Path) -> None:
    root = project(tmp_path)
    held = factory.claim(root)
    spec(root, staged=True)
    path = root / ".dk/intents/021-land-step.md"
    original = path.read_text()
    path.write_text(original.replace("## Outcome", "## Outcome\n\nChanged scope."))
    with pytest.raises(factory.Refused):
        factory.finish(root, held["claim"])
    path.write_text(original)
    status = root / ".dk/specs/099-different-number/stage-status.md"
    status.write_text(status.read_text() + "\n## Stage 1 — Duplicate ⏳\n")
    with pytest.raises(factory.Refused):
        factory.finish(root, held["claim"])
    assert factory.status(root)["state"] == "held"


def test_spec_body_is_not_a_link(tmp_path: Path) -> None:
    root = project(tmp_path)
    spec(root, staged=True)
    path = root / ".dk/specs/099-different-number/spec.md"
    path.write_text("# Result\n\n## Examples\n**Input**: `.dk/intents/021-land-step.md`")
    assert factory.claim(root)["intent"] == "021"


def test_shape_clean_draft_is_not_authority_to_plan(tmp_path: Path) -> None:
    root = project(tmp_path)
    path = root / ".dk/intents/021-land-step.md"
    path.write_text(path.read_text().replace('status: "ready"', 'status: "draft"'))
    with pytest.raises(factory.Refused):
        factory.claim(root, "021")
    assert factory.claim(root)["intent"] == "020"


def test_invalid_duration_does_not_issue_a_claim(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / ".dk/config.toml").write_text("[factory]\nclaim_ttl_s = 0\n")
    with pytest.raises(factory.Refused, match="claim_ttl_s"):
        factory.claim(root)
    assert factory.status(root)["state"] == "idle"


def test_missing_claim_id_cannot_release_the_lane(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    monkeypatch.chdir(root)
    factory.claim(root)
    args = cli.build_parser().parse_args(["factory", "plan", "--abandon", "stop"])
    assert args.fn(args) == 1
    assert factory.status(root)["state"] == "held"


def test_secondary_reference_in_header_does_not_claim_another_intent(tmp_path: Path) -> None:
    from dkify import intent_sweep

    root = project(tmp_path)
    spec(root, staged=True)
    path = root / ".dk/specs/099-different-number/spec.md"
    path.write_text(path.read_text().replace("land-step.md`", "land-step.md`, see `.dk/intents/022-ci-cd-throughput.md`"))
    assert "022-ci-cd-throughput.md" not in intent_sweep.spec_links(root)


def test_expired_partial_plan_resumes_after_an_intervening_claim(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    first = factory.claim(root)
    spec(root, staged=True)
    later = time.time() + 21601
    monkeypatch.setattr(factory.time, "time", lambda: later)
    second = factory.claim(root, "020")
    with pytest.raises(factory.Refused):
        factory.claim(root, resume="021")
    factory.finish(root, second["claim"], reason="other work")
    new = factory.claim(root, resume="021")
    assert new["claim"] != first["claim"]
    assert new["command"] == "/dk-auto --resume 099-different-number"
    with pytest.raises(factory.Refused):
        factory.finish(root, first["claim"])
    assert factory.finish(root, new["claim"])["feature"] == "099-different-number"
    with pytest.raises(factory.Refused):
        factory.claim(root, resume="021")


def test_recovery_requires_original_worktree_and_unchanged_brief(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    sibling = tmp_path / "sibling"
    git(root, "worktree", "add", "-q", "--detach", str(sibling))
    (sibling / ".dk/config.toml").touch()
    factory.claim(root)
    spec(root, staged=True)
    spec(sibling, staged=True)
    later = time.time() + 21601
    monkeypatch.setattr(factory.time, "time", lambda: later)
    with pytest.raises(factory.Refused):
        factory.claim(sibling, resume="021")
    brief = root / ".dk/intents/021-land-step.md"
    brief.write_text(brief.read_text().replace("## Outcome", "## Outcome\n\nChanged scope."))
    with pytest.raises(factory.Refused):
        factory.claim(root, resume="021")
    assert factory.status(root)["state"] == "expired"


def test_research_spikes_are_not_admitted_for_staged_planning(tmp_path: Path) -> None:
    from dkify import intent

    root = project(tmp_path)
    path = root / ".dk/intents/021-land-step.md"
    path.write_text(path.read_text().replace('kind: "feature"', 'kind: "spike"')
                    + "\n## Question and exit (kind: spike)\n\nWhich alternative should we use? Record a decision.\n")
    assert intent.first_violation(intent.Document(path)) is None
    with pytest.raises(factory.Refused, match="spike"):
        factory.claim(root, "021")
    assert factory.claim(root)["intent"] == "020"
