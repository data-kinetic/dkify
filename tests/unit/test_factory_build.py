"""A build coordinates one local skill at a time and never treats a report as a merge."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from dkify import cli, factory
from dkify import factory_build as lane
from test_factory import project, spec
from test_intent_sweep import git

FIRST = "099-different-number"
SECOND = "100-another-feature"


@pytest.fixture
def root(tmp_path):
    path = project(tmp_path)
    spec(path, staged=True)
    return path


def another(path):
    folder = path / ".dk/specs" / SECOND
    folder.mkdir()
    brief = next((path / ".dk/intents").glob("020-*.md"))
    (folder / "spec.md").write_text(f"**Input**: `.dk/intents/{brief.name}`\n")
    (folder / "stage-status.md").write_bytes((path / ".dk/specs" / FIRST / "stage-status.md").read_bytes())


def test_report_fence_and_three_red_bound(root):
    another(root)
    current = lane.build(root)
    assert (current["feature"], current["intent"], current["stage"]) == (FIRST, "021", 1)
    assert current["command"] == f"/dk-build {FIRST}"
    assert current["claim"] not in json.dumps(lane.status(root))
    with pytest.raises(factory.Refused):
        lane.build(root)
    with pytest.raises(factory.Refused):
        lane.report(root, current["claim"], 2, result="red")
    for result, count in (("red", 1), ("green", 1), ("red", 2), ("red", 3)):
        old = current["claim"]
        current = lane.report(root, old, 1, result=result)
        assert current["rounds"] == count
        with pytest.raises(factory.Refused):
            lane.report(root, old, 1, result=result)
    assert current["blocker"] == "red-after-3-rounds: 1" and "claim" not in current
    assert FIRST in lane.status(root)["blockers"]
    with pytest.raises(factory.Refused):
        lane.build(root, feature=FIRST)
    assert lane.build(root)["feature"] == SECOND
    assert FIRST in lane.status(root)["blockers"]
    lane.clear(root, FIRST)
    assert lane.status(root)["feature"] == SECOND
    assert FIRST not in lane.status(root)["blockers"]


def test_operator_blocker_persists_until_clear(root):
    first = lane.build(root)
    with pytest.raises(factory.Refused):
        lane.report(root, first["claim"], 1, reason=" ")
    stopped = lane.report(root, first["claim"], 1, reason="person must approve merge")
    assert stopped["blocker"] == "person must approve merge"
    assert lane.build(root)["state"] == "idle"
    with pytest.raises(factory.Refused):
        lane.clear(root, SECOND)
    lane.clear(root, FIRST)
    renewed = lane.build(root)
    assert renewed["rounds"] == 0 and renewed["claim"] != first["claim"]


def test_worktree_race_and_expiry_preserve_rounds(root, tmp_path, monkeypatch):
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "staged work")
    other = tmp_path / "other"
    git(root, "worktree", "add", "-q", "--detach", str(other))
    (other / ".dk/config.toml").touch()

    def claim(path):
        try:
            return path, lane.build(path)
        except factory.Refused:
            return path, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        [(owner, held)] = [(p, h) for p, h in pool.map(claim, [root, other]) if h]
    loser = root if owner == other else other
    with pytest.raises(factory.Refused):
        lane.report(loser, held["claim"], 1, result="red")
    current = lane.report(owner, held["claim"], 1, result="red")
    now = time.time() + 21601
    monkeypatch.setattr(lane.time, "time", lambda: now)
    assert lane.status(loser)["state"] == "expired"
    with pytest.raises(factory.Refused):
        lane.build(loser, resume=FIRST)
    with pytest.raises(factory.Refused):
        lane.report(owner, current["claim"], 1, result="red")
    with pytest.raises(factory.Refused):
        lane.build(owner)
    renewed = lane.build(owner, resume=FIRST)
    assert renewed["claim"] != current["claim"] and renewed["rounds"] == 1
    with pytest.raises(factory.Refused):
        lane.report(owner, current["claim"], 1, result="red")


def test_unmerged_closure_and_stage_handoff(root):
    another(root)
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    path.write_text(path.read_text() + "\n## Stage 2 — Verify ⏳\n")
    first = lane.build(root)
    held = lane.report(root, first["claim"], 1, result="red")
    git(root, "checkout", "-qb", "work")
    path.write_text(path.read_text().replace("planned", "in-progress").replace("pointer**: Stage 1", "pointer**: Stage 2")
                    .replace("Build ⏳", "Build ✅"))
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "close first stage")
    with pytest.raises(factory.Refused):
        lane.report(root, held["claim"], 1, result="green")
    with pytest.raises(factory.Refused, match="default branch"):
        lane.build(root, claim=held["claim"])
    git(root, "checkout", "-q", "main")
    git(root, "merge", "--ff-only", "work")
    second = lane.build(root, claim=held["claim"])
    assert second["stage"] == 2 and second["rounds"] == 0
    assert second["claim"] != held["claim"]
    path.write_text(path.read_text().replace("in-progress", "done").replace("Verify ⏳", "Verify ✅"))
    with pytest.raises(factory.Refused):
        lane.build(root)
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "final closure on default branch")
    assert lane.build(root)["feature"] == SECOND


def two_stages(root):
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    path.write_text(path.read_text() + "\n## Stage 2 — Verify ⏳\n")
    return path


def land_first(root, path, glyph):
    # The owner sees the closure, but still has a waiting stage in its checkout.
    waiting = (path.read_text().replace("planned", "in-progress").replace("pointer**: Stage 1", "pointer**: Stage 2")
               .replace("Build ⏳", "Build ✅"))
    path.write_text(waiting.replace("Verify ⏳", f"Verify {glyph}"))
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "land stage one")
    path.write_text(waiting)


@pytest.mark.parametrize("glyph", ["⏸", "⛔"])
@pytest.mark.parametrize("expired", [False, True])
def test_default_branch_hold_preserves_owner_until_release(root, monkeypatch, glyph, expired):
    path = two_stages(root)
    current = lane.build(root)
    held = lane.report(root, current["claim"], 1, result="red")
    land_first(root, path, glyph)
    if expired:
        now = time.time() + 21601
        monkeypatch.setattr(lane.time, "time", lambda: now)
    args = {"resume": FIRST} if expired else {"claim": held["claim"]}
    saved = lane._file(root).read_bytes()
    with pytest.raises(factory.Refused, match="on hold on the default branch"):
        lane.build(root, **args)
    assert lane._file(root).read_bytes() == saved
    assert lane.status(root)["rounds"] == 1

    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "release stage two")
    second = lane.build(root, **args)
    assert second["stage"] == 2 and second["rounds"] == 0 and second["claim"] != held["claim"]


def test_selection_skips_a_landed_hold_but_can_claim_another_feature(root):
    another(root)
    land_first(root, two_stages(root), "⛔")
    with pytest.raises(factory.Refused, match="not eligible"):
        lane.build(root, feature=FIRST)
    assert lane.build(root)["feature"] == SECOND


def test_in_progress_on_default_branch_is_not_a_hold(root):
    path = two_stages(root)
    held = lane.build(root)
    land_first(root, path, "🔄")
    assert lane.build(root, claim=held["claim"])["stage"] == 2


@pytest.mark.parametrize("bad", ["", "bogus", "## Stage 1 — Duplicate ⏳", "**Current stage pointer**: Stage 2"])
def test_invalid_stage_cannot_take_lane(root, bad):
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    if bad.startswith(("#", "*")):
        path.write_text(path.read_text() + "\n" + bad)
    elif bad:
        path.write_text(bad)
    else:
        path.unlink()
    with pytest.raises(factory.Refused):
        lane.build(root)
    assert lane.status(root)["state"] == "idle"


@pytest.mark.parametrize("bad", ["[", "{}", '{"state":"held"}', '{"state":"idle","blockers":true}'])
def test_bad_records_preserved(root, bad):
    path = root / ".dk/runs/factory/build.json"
    path.parent.mkdir(parents=True)
    path.write_text(bad)
    with pytest.raises(factory.Refused):
        lane.build(root)
    assert path.read_text() == bad


def test_stale_stage_never_reopens_an_earlier_round(root):
    current = lane.build(root)
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    path.write_text(path.read_text().replace("Build ⏳", "Replacement ⏳"))
    with pytest.raises(factory.Refused):
        lane.report(root, current["claim"], 1, result="red")


def test_cli_actions(root, monkeypatch, capsys):
    monkeypatch.chdir(root)
    parser = cli.build_parser()

    def run(*argv):
        args = parser.parse_args(["factory", *argv])
        assert args.fn(args) == 0
        return capsys.readouterr().out

    assert FIRST in run("build")
    state = root / ".dk/runs/factory/build.json"
    token = json.loads(state.read_text())["claim"]
    assert token not in run("status")
    run("round", "--claim", token, "--stage", "1", "--result", "green")
    token = json.loads(state.read_text())["claim"]
    run("block", "needs a person", "--claim", token, "--stage", "1")
    run("clear", FIRST)
    assert lane.status(root)["blockers"] == {}


def test_pending_plan_cannot_start_a_build(tmp_path):
    path = project(tmp_path)
    held = factory.claim(path)
    spec(path, staged=True)
    assert lane.build(path)["state"] == "idle"
    factory.finish(path, held["claim"])
    assert lane.build(path)["feature"] == FIRST


def test_ambiguous_dependency_blocks_claim_and_later_reports(root):
    another(root)
    current = lane.build(root, feature=SECOND)
    duplicate = root / ".dk/intents/019-duplicate.md"
    duplicate.write_bytes(next(duplicate.parent.glob("019-*.md")).read_bytes())
    git(root, "add", ".dk/intents")
    with pytest.raises(factory.Refused, match="dependency"):
        lane.report(root, current["claim"], 1, result="red")
    assert lane.status(root)["rounds"] == 0


def test_reports_do_not_rescan_other_specs(root, monkeypatch):
    current = lane.build(root)
    monkeypatch.setattr(lane.intent_sweep, "spec_links", lambda root: pytest.fail("unnecessary spec scan"))
    with pytest.raises(factory.Refused):
        lane.build(root, claim=current["claim"])
    new = lane.report(root, current["claim"], 1, result="green")
    path = root / ".dk/specs" / FIRST / "spec.md"
    path.write_text(path.read_text().replace("021-land-step", "999-changed"))
    with pytest.raises(factory.Refused):
        lane.report(root, new["claim"], 1, result="green")


def test_person_can_block_a_local_close_awaiting_merge(root):
    current = lane.build(root)
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    path.write_text(path.read_text().replace("planned", "done").replace("⏳", "✅"))
    with pytest.raises(factory.Refused):
        lane.build(root)
    assert lane.report(root, current["claim"], 1, reason="merge needs review")["state"] == "blocked"
    assert lane.status(root)["blockers"][FIRST] == "merge needs review"


def test_earlier_stage_cannot_be_removed_before_handoff(root):
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    original = path.read_text()
    path.write_text(original + "\n## Stage 2 — Review ⏳\n")
    held = lane.build(root)
    path.write_text(original.replace("planned", "done").replace("⏳", "✅"))
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "remove a planned stage")
    with pytest.raises(factory.Refused):
        lane.build(root, claim=held["claim"])


def test_build_rejects_a_redirected_state_file(root):
    path = root / ".dk/runs/factory/build.json"
    path.parent.mkdir(parents=True)
    before = (root / ".dk/config.toml").read_bytes()
    path.symlink_to(root / ".dk/config.toml")
    with pytest.raises(factory.Refused):
        lane.build(root)
    assert before == (root / ".dk/config.toml").read_bytes()


def test_a_human_can_stop_on_hold_or_after_losing_a_dependency(root):
    another(root)
    stage_file = root / ".dk/specs" / FIRST / "stage-status.md"
    first = lane.build(root)
    stage_file.write_text(stage_file.read_text().replace("⏳", "⛔"))
    with pytest.raises(factory.Refused):
        lane.report(root, first["claim"], 1, result="green")
    lane.report(root, first["claim"], 1, reason="stage on hold")
    other = lane.build(root)
    assert other["feature"] == SECOND
    next((root / ".dk/intents").glob("019-*.md")).unlink()
    with pytest.raises(factory.Refused):
        lane.report(root, other["claim"], 1, result="green")
    lane.report(root, other["claim"], 1, reason="dependency missing")
    assert lane.status(root)["blockers"] == {FIRST: "stage on hold", SECOND: "dependency missing"}


def test_abandoned_partial_plan_waits_for_explicit_finish(tmp_path):
    path = project(tmp_path)
    held = factory.claim(path)
    spec(path, staged=True)
    factory.finish(path, held["claim"], reason="needs review")
    assert lane.build(path)["state"] == "idle"
    resumed = factory.claim(path, resume=held["intent"])
    assert lane.build(path)["state"] == "idle"
    factory.finish(path, resumed["claim"])
    assert lane.build(path)["feature"] == FIRST


def test_merged_intent_can_be_complete_at_handoff(root):
    another(root)
    held = lane.build(root)
    status = root / ".dk/specs" / FIRST / "stage-status.md"
    brief = next((root / ".dk/intents").glob("021-*.md"))
    brief.write_text(brief.read_text().replace('status: "ready"', 'status: "complete"'))
    with pytest.raises(factory.Refused):
        lane.report(root, held["claim"], 1, result="green")
    status.write_text(status.read_text().replace("planned", "done").replace("⏳", "✅"))
    git(root, "add", ".dk/specs", ".dk/intents")
    git(root, "commit", "-qm", "complete intent and close final stage")
    assert lane.build(root, claim=held["claim"])["feature"] == SECOND


def test_extra_stage_on_default_branch_prevents_false_completion(root):
    held = lane.build(root)
    path = root / ".dk/specs" / FIRST / "stage-status.md"
    closed = path.read_text().replace("planned", "done").replace("⏳", "✅")
    path.write_text(closed.replace("done", "in-progress").replace("pointer**: Stage 1", "pointer**: Stage 2")
                    + "\n## Stage 2 — Not yet done ⏳\n")
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "extra stage added upstream")
    path.write_text(closed)
    with pytest.raises(factory.Refused, match="default branch"):
        lane.build(root, claim=held["claim"])
    assert lane.status(root)["feature"] == FIRST


def test_only_expired_owner_can_release_broken_plan_to_blocker(root, tmp_path, monkeypatch):
    another(root)
    other = tmp_path / "other"
    git(root, "worktree", "add", "-q", "--detach", str(other))
    (other / ".dk/config.toml").touch()
    first = lane.build(root)
    live = lane.report(root, first["claim"], 1, result="red")
    (root / ".dk/specs" / FIRST / "stage-status.md").unlink()
    now = time.time() + 21601
    monkeypatch.setattr(lane.time, "time", lambda: now)
    with pytest.raises(factory.Refused):
        lane.build(root, resume=FIRST)
    for path, token, stage in [(other, live["claim"], 1), (root, first["claim"], 1), (root, live["claim"], 2)]:
        with pytest.raises(factory.Refused):
            lane.report(path, token, stage, reason="missing stage")
    with pytest.raises(factory.Refused):
        lane.report(root, live["claim"], 1, result="green")
    assert lane.status(root)["state"] == "expired"
    assert lane.report(root, live["claim"], 1, reason="missing stage")["state"] == "blocked"
    assert lane.build(root)["feature"] == SECOND
    with pytest.raises(factory.Refused):
        lane.report(root, live["claim"], 1, reason="stale")
    assert lane.status(root)["blockers"] == {FIRST: "missing stage"}


@pytest.mark.parametrize("change", ["missing", "other", "renamed", "body", "symlink"])
def test_completion_requires_the_same_landed_brief(root, change):
    held = lane.build(root)
    saved = lane._file(root).read_bytes()
    folder = root / ".dk/specs" / FIRST
    plan = folder / "spec.md"
    original = plan.read_text()
    status = folder / "stage-status.md"
    status.write_text(status.read_text().replace("planned", "done").replace("⏳", "✅"))
    plan.unlink()
    if change == "other":
        plan.write_text(original.replace("021-land-step", "020-retained-feature-integrity"))
    elif change == "renamed":
        plan.write_text(original.replace("021-land-step", "021-unrelated"))
    elif change == "body":
        plan.write_text("## Examples\n" + original)
    elif change == "symlink":
        plan.symlink_to("**Input**: .dk/intents/021-land-step.md")
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "close without the claimed brief")
    plan.unlink(missing_ok=True)
    plan.write_text(original)
    with pytest.raises(factory.Refused, match="default branch"):
        lane.build(root, claim=held["claim"])
    assert lane._file(root).read_bytes() == saved

    plan.write_text(original.replace("**Input**:", "**Intent**:") + "Updated description\n")
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "restore the link with updated prose")
    plan.write_text(original)
    assert FIRST in lane.build(root, claim=held["claim"])["completed"]


@pytest.mark.parametrize("action", ["select", "advance", "resume"])
def test_first_closure_cannot_authorize_a_different_intent(root, monkeypatch, action):
    path = two_stages(root)
    held = lane.build(root) if action != "select" else None
    plan = path.with_name("spec.md")
    original = plan.read_text()
    plan.write_text(original.replace("021-land-step", "020-retained-feature-integrity"))
    land_first(root, path, "⏳")
    plan.write_text(original)
    if action == "resume":
        monkeypatch.setattr(lane.time, "time", lambda: held["expires"] + 1)
    file = lane._file(root)
    saved = file.read_bytes() if file.exists() else None
    with pytest.raises(factory.Refused, match="default branch"):
        if action == "select":
            lane.build(root, feature=FIRST)
        elif action == "advance":
            lane.build(root, claim=held["claim"])
        else:
            lane.build(root, resume=FIRST)
    assert (file.read_bytes() if file.exists() else None) == saved


def test_handoff_cannot_mix_two_default_branch_snapshots(root, monkeypatch):
    path = two_stages(root)
    held = lane.build(root)
    saved = lane._file(root).read_bytes()
    git(root, "add", ".dk/specs")
    git(root, "commit", "-qm", "correct intent but first stage still open")
    plan = path.with_name("spec.md")
    original = plan.read_text()
    path.write_text(path.read_text().replace("planned", "in-progress")
                    .replace("pointer**: Stage 1", "pointer**: Stage 2").replace("Build ⏳", "Build ✅"))
    read = lane.paths.git
    moved = False

    def move_after_lookup(project, *args, **kwargs):
        nonlocal moved
        value = read(project, *args, **kwargs)
        if args[0] == "ls-tree" and not moved:
            moved = True
            plan.write_text(original.replace("021-land-step", "020-retained-feature-integrity"))
            git(root, "add", ".dk/specs")
            git(root, "commit", "-qm", "closed first stage but for a different intent")
            plan.write_text(original)
        return value

    monkeypatch.setattr(lane.paths, "git", move_after_lookup)
    with pytest.raises(factory.Refused, match="default branch"):
        lane.build(root, claim=held["claim"])
    assert moved and lane._file(root).read_bytes() == saved
