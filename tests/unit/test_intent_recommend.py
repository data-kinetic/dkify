"""The cleanup path and the next intent (FR-007, FR-008, SC-003; research R3): releasable holds by count and by date, the
remaining rows per in-progress intent in order, the exclusion of a `ready` intent whose dependency is not complete, the
winner rule (smallest appetite, then the most dependants, then the lowest id), and the 2026-11-04 fixture's own path and
recommendation. The sweep proposes; it never starts, plans or merges anything."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from dkify import intent, intent_sweep
from test_intent_sweep import build, git, intents

pytestmark = pytest.mark.skipif(not hasattr(intent_sweep, "recommend") and not os.environ.get("DKIFY_T006_RED"),
                                reason="T006 lands these red; T007 lands `recommend`, `cleanup_path` and the Resume lines")


def merges_on_main(root: Path, count: int) -> None:
    """`count` merge commits on the default branch after everything else: the PRs that followed a landing."""
    for n in range(count):
        git(root, "checkout", "-q", "-b", f"pr-{n}")
        (root / f"pr-{n}.txt").write_text(f"pr {n}\n")
        git(root, "add", "-A")
        git(root, "commit", "-qm", f"pr {n}")
        git(root, "checkout", "-q", "main")
        git(root, "merge", "-q", "--no-ff", "-m", f"Merge pull request #{40 + n}", f"pr-{n}")


def set_line(path: Path, key: str, value: str) -> None:
    text = path.read_text()
    new = re.sub(rf"^{key}: .*$", f"{key}: {value}", text, count=1, flags=re.M)
    if new == text:  # the key is absent: add it under id:
        new = re.sub(r"^(id: .*)$", rf"\1\n{key}: {value}", text, count=1, flags=re.M)
    path.write_text(new)


def swept(root: Path):
    return intent_sweep.sweep(root, dry_run=False)


def items(path, **match) -> list:
    return [p for p in path if all(getattr(p, k) == v for k, v in match.items())]


# ----------------------------------------------------------------------------- releasable holds


def test_a_hold_naming_a_pr_count_is_releasable_once_that_many_merges_followed_the_landing(tmp_path: Path) -> None:
    root = build(tmp_path)
    before = intent_sweep.cleanup_path(root, swept(root))
    hold = items(before, feature="006-replay-under-six", id="T011")
    assert len(hold) == 1 and hold[0].kind == "hold" and "0 of 10" in " ".join(hold[0].evidence)
    merges_on_main(root, 10)
    after = intent_sweep.cleanup_path(root, swept(root))
    hold = items(after, feature="006-replay-under-six", id="T011")
    assert len(hold) == 1 and hold[0].kind == "releasable-hold"
    assert "10 of 10" in " ".join(hold[0].evidence) and "needs 10 PRs" in hold[0].text
    assert "/dk-stage replan --note" in hold[0].command and "T011" in hold[0].command


def test_a_hold_naming_a_date_is_releasable_once_it_has_passed(tmp_path: Path) -> None:
    root = build(tmp_path)
    tasks = root / ".dk" / "specs" / "001-governed-coding-delivery" / "tasks.md"
    text = tasks.read_text()
    text = text.replace("(deferred — operator-sign-off: GitHub write target, App and permissions — repository owner and org approver)",
                        "(deferred — operator-sign-off: GitHub write target, until 2026-01-01)", 1)
    text = text.replace("(deferred — scope-split: merged into T158)", "(deferred — scope-split: merged into T158, until 2099-12-31)", 1)
    tasks.write_text(text)
    path = intent_sweep.cleanup_path(root, swept(root))
    past = items(path, feature="001-governed-coding-delivery", id="T067")
    future = items(path, feature="001-governed-coding-delivery", id="T159")
    assert past[0].kind == "releasable-hold" and "2026-01-01" in " ".join(past[0].evidence)
    assert future[0].kind == "hold" and "2099-12-31" in " ".join(future[0].evidence)


def test_a_person_blocker_is_on_the_path_as_a_persons_item(tmp_path: Path) -> None:
    root = build(tmp_path)
    path = intent_sweep.cleanup_path(root, swept(root))
    person = items(path, feature="001-governed-coding-delivery", id="T159-B001")
    assert len(person) == 1 and person[0].kind == "person" and "Operator decides" in person[0].text


# ----------------------------------------------------------------------------- the order of the path


def test_in_progress_intents_are_ordered_by_remaining_rows_then_appetite_then_what_they_unblock(tmp_path: Path) -> None:
    root = build(tmp_path)
    path = intent_sweep.cleanup_path(root, swept(root))
    rows = [p for p in path if p.kind == "open-rows"]
    assert [p.intent for p in rows] == ["005", "023", "001"], "2 remaining (one open, one held), then 9, then 18"
    five = rows[0]
    assert five.remaining == 2 and "T001" in five.text and "017" in " ".join(five.evidence), "005's rows, and who waits on it"
    assert five.command == "/dk-implement" or five.command.startswith("/dk-implement")
    assert rows[2].remaining == 18


# ----------------------------------------------------------------------------- eligibility and the winner


def test_a_ready_intent_whose_dependency_is_not_complete_is_excluded_with_the_reason(tmp_path: Path) -> None:
    root = build(tmp_path)
    rec = intent_sweep.recommend(root, swept(root))
    assert rec is not None
    excluded = dict(rec.excluded)
    assert "017" in excluded and "005" in excluded["017"] and "in-progress" in excluded["017"]
    assert "018" in excluded and ("008" in excluded["018"] or "009" in excluded["018"]) and "unknown" in excluded["018"]
    assert "020" not in excluded, "its dependency 019 is complete"
    assert "021" not in excluded and "022" not in excluded


def test_the_smallest_appetite_wins_then_the_most_dependants_then_the_lowest_id(tmp_path: Path) -> None:
    """020, 021 and 022 are the eligible three. Lifting 021 to `three stages` (a larger budget keeps it shape-clean)
    makes a three-way tie on appetite; a dependant breaks it, then the lowest id; back at `one stage`, 021 wins outright.
    (Shrinking 022's appetite instead would put its 1,964 words over `one stage`'s budget and make it `draft`.)"""
    root = build(tmp_path)
    files = intents(root)
    set_line(files["021"], "appetite", '"three stages"')
    set_line(files["023"], "depends_on", '["022-ci-cd-throughput"]')     # 022 unblocks one more intent
    rec = intent_sweep.recommend(root, swept(root))
    assert rec.candidates[0] == "022" and rec.intent == "022", "most dependants breaks the appetite tie"
    set_line(files["023"], "depends_on", "[]")
    rec = intent_sweep.recommend(root, swept(root))
    assert rec.intent == "020" and rec.candidates == ["020", "021", "022"], "then the lowest id"
    set_line(files["021"], "appetite", '"one stage"')
    rec = intent_sweep.recommend(root, swept(root))
    assert rec.intent == "021" and "one stage" in rec.reason, "the smallest appetite comes first"


def test_the_2026_11_04_fixture_yields_the_intents_path_and_recommendation(tmp_path: Path) -> None:
    """The intent's W3 says the first run proposes: finish 005's T001 and release T011, mark 002 complete, then start
    021 (one stage), then 022 or 018 by Nick's choice. On the fixture: 002 is already `complete` (a person set it on
    2026-11-04) so it is not on the path; 018 is excluded by the rule (its dependencies 008 and 009 have no file), so
    the choice the intent leaves to Nick is between what the rule lists next and 018 by hand."""
    root = build(tmp_path)
    report = swept(root)
    path = intent_sweep.cleanup_path(root, report)
    five = items(path, intent="005", kind="open-rows")
    assert five and "T001" in five[0].text
    assert items(path, feature="006-replay-under-six", id="T011"), "T011's hold is on the path with its count"
    assert not items(path, intent="002")
    rec = intent_sweep.recommend(root, report)
    assert rec.intent == "021" and "one stage" in rec.reason and rec.command == "/dk-auto .dk/intents/021-land-step.md"
    assert rec.candidates == ["021", "020", "022"], "the rule's order among the eligible; 018 is excluded, not ranked"
    assert dict(rec.excluded)["018"]


def test_the_board_carries_the_path_and_the_next_intent_in_resume(tmp_path: Path) -> None:
    root = build(tmp_path)
    data = intent_sweep.board(root, swept(root))
    assert data["next"]["intent"] == "021" and data["next"]["command"] == "/dk-auto .dk/intents/021-land-step.md"
    assert data["path"] and data["path"][0]["intent"] == "005"
    block = intent_sweep.render_board(data)
    resume = block.split("## Resume", 1)[1]
    assert "- Next: 021 — " in resume and "- Command: /dk-auto .dk/intents/021-land-step.md" in resume
    assert "- Cleanup path:" in resume and "T011" in resume and "T001" in resume


def test_the_sweep_only_proposes_and_never_starts_anything(tmp_path: Path) -> None:
    root = build(tmp_path)
    intent_sweep.recommend(root, swept(root))
    assert intent.Document(intents(root)["021"]).meta["status"] == "ready", "recommended, not started"
    assert sorted(p.name for p in (root / ".dk" / "specs").iterdir()) == sorted(
        ["001-governed-coding-delivery", "003-dkify-320-clean-break", "004-dkify-intent", "006-replay-under-six",
         "007-publish-verdict", "019-open-work-closeout"]), "no feature folder appeared"
    assert git(root, "rev-parse", "--abbrev-ref", "HEAD") == "main"



def test_the_count_starts_after_the_features_own_landing_and_counts_any_merge_method(tmp_path: Path) -> None:
    """T012 (judge on T007): a feature that reached main by a merge commit must not count that merge as a PR that
    followed; and a squash- or rebase-merged PR (a plain first-parent commit) counts like a merge commit."""
    root = build(tmp_path, unmerged=("006-replay-under-six",))
    git(root, "merge", "-q", "--no-ff", "-m", "Merge pull request #30 (the landing)", "006-replay-under-six")
    hold = items(intent_sweep.cleanup_path(root, swept(root)), feature="006-replay-under-six", id="T011")[0]
    assert hold.kind == "hold" and "0 of 10" in " ".join(hold.evidence), "its own landing is not a PR that followed"
    merges_on_main(root, 1)
    hold = items(intent_sweep.cleanup_path(root, swept(root)), feature="006-replay-under-six", id="T011")[0]
    assert "1 of 10" in " ".join(hold.evidence)
    (root / "squashed.txt").write_text("a squash-merged PR is one plain commit on main\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "feat: squashed PR #41")
    hold = items(intent_sweep.cleanup_path(root, swept(root)), feature="006-replay-under-six", id="T011")[0]
    assert "2 of 10" in " ".join(hold.evidence)


def test_the_date_rule_is_until_or_due_and_strict(tmp_path: Path) -> None:
    root = build(tmp_path)
    tasks = root / ".dk" / "specs" / "001-governed-coding-delivery" / "tasks.md"
    text = tasks.read_text()
    text = text.replace("(deferred — operator-sign-off: GitHub write target, App and permissions — repository owner and org approver)",
                        f"(deferred — operator-sign-off: superseded by 2026-01-01's decision, until {intent.today()})", 1)
    tasks.write_text(text)
    hold = items(intent_sweep.cleanup_path(root, swept(root)), feature="001-governed-coding-delivery", id="T067")[0]
    assert hold.kind == "hold" and f"until {intent.today()}" in " ".join(hold.evidence), "today has not passed; `by` is not a date word"


def test_when_nothing_is_eligible_the_exclusions_still_reach_the_board(tmp_path: Path) -> None:
    root = build(tmp_path)
    files = intents(root)
    for iid in ("020", "021", "022"):
        set_line(files[iid], "depends_on", '["005-replay-under-six"]')
    rec = intent_sweep.recommend(root, swept(root))
    assert rec is not None and rec.intent is None and rec.candidates == []
    assert {i for i, _ in rec.excluded} == {"017", "018", "020", "021", "022"} and "005 in-progress" in dict(rec.excluded)["021"]
    data = intent_sweep.board(root, intent_sweep.sweep(root, dry_run=True))
    resume = intent_sweep.render_board(data).split("## Resume", 1)[1]
    assert "- Next: none eligible — " in resume and "- Not eligible: " in resume and "021 (depends on 005 in-progress)" in resume


def test_queue_ranks_ready_intents_without_writing_priority(tmp_path: Path) -> None:
    root = build(tmp_path)
    files = intents(root)
    for iid, size, value, impact in [("020", "L", 3, 3), ("021", "S", 1, 2), ("022", "M", 2, 2)]:
        for key, field in [("complexity", size), ("value", str(value)), ("impact", str(impact))]:
            set_line(files[iid], key, field)
    set_line(files["018"], "now", "true")  # still waiting on two missing intents
    before = {i: f.read_bytes() for i, f in files.items()}
    data = intent_sweep.board(root)
    rows = {row["id"]: row for row in data["intents"]}
    assert data["next"]["candidates"] == ["021", "020", "022"]
    assert [rows[i]["rank"] for i in data["next"]["candidates"]] == [1, 2, 3]
    assert "S" in rows["021"]["why"] and "3/1" in rows["021"]["why"]
    assert rows["018"]["rank"] is None and "008 unknown" in rows["018"]["why"]
    assert before == {i: f.read_bytes() for i, f in files.items()}

    set_line(files["023"], "depends_on", '["022-ci-cd-throughput", "022-ci-cd-throughput"]')
    data = intent_sweep.board(root)
    assert data["next"]["candidates"] == ["021", "022", "020"]
    assert "1 dependant" in next(row["why"] for row in data["intents"] if row["id"] == "022")
    set_line(files["020"], "now", "true")
    assert intent_sweep.board(root)["next"]["candidates"] == ["020", "021", "022"]


def test_legacy_appetite_is_the_fallback_for_an_incomplete_score(tmp_path: Path) -> None:
    root = build(tmp_path)
    files = intents(root)
    set_line(files["021"], "impact", "3")
    assert intent_sweep.board(root)["next"]["candidates"] == ["021", "020", "022"]
    for key, field in [("complexity", "L"), ("value", "1"), ("impact", "1")]:
        set_line(files["022"], key, field)
    assert intent_sweep.board(root)["next"]["candidates"] == ["022", "021", "020"]
    set_line(files["020"], "now", "true")
    assert intent_sweep.board(root)["next"]["candidates"] == ["020", "022", "021"]


@pytest.mark.parametrize(("field", "bad"), [("now", '"true"'), ("impact", "true"), ("value", "4"),
                                          ("complexity", "XL"), ("impact", "0")])
def test_bad_rank_input_is_a_shape_violation(tmp_path: Path, field: str, bad: str) -> None:
    path = intents(build(tmp_path))["021"]
    set_line(path, field, bad)
    assert intent.rule_schema(intent.Document(path)) is not None


def test_long_ids_do_not_borrow_a_shorter_intents_dependency_proof(tmp_path: Path) -> None:
    root = build(tmp_path)
    files = intents(root)
    long_id = files["021"].with_name("0021-long.md")
    long_id.write_text(files["021"].read_text().replace('id: "021"', 'id: "0021"'))
    git(root, "add", str(long_id))
    set_line(files["020"], "depends_on", '["0021-long"]')
    data = intent_sweep.board(root)
    assert "0021" in data["next"]["candidates"]
    assert "020" not in data["next"]["candidates"]


def test_a_missing_feature_cannot_reenter_the_queue_as_urgent(tmp_path: Path) -> None:
    root = build(tmp_path)
    path = intents(root)["021"]
    set_line(path, "status", "ready")
    set_line(path, "features", '["021-missing"]')
    set_line(path, "now", "true")
    set_line(path, "complexity", "[S]")
    data = intent_sweep.board(root)
    row = next(row for row in data["intents"] if row["id"] == "021")
    assert row["rank"] is None and "021-missing" in row["why"]
    assert "021" not in data["next"]["candidates"]


def test_every_ready_item_can_be_blocked(tmp_path: Path) -> None:
    report = intent_sweep.Report(True, [
        intent_sweep.State("123", Path("123-later.md"), "ready", "ready", [], depends_on=["1234-first"], now=True)
    ], None, "", None)
    board = intent_sweep.board(tmp_path, report)
    assert board["next"]["intent"] is None
    assert board["intents"][0]["rank"] is None
    assert "1234 unknown" in board["intents"][0]["why"]


def test_status_and_sweep_accept_a_repo_with_only_four_digit_intents(tmp_path: Path, monkeypatch) -> None:
    from argparse import Namespace

    root = build(tmp_path)
    files = intents(root)
    directory = files["021"].parent
    text = files["021"].read_text().replace('id: "021"', 'id: "1000"')
    git(root, "rm", "-q", *[str(f) for f in files.values()])
    path = directory / "1000-first.md"
    directory.mkdir(exist_ok=True)
    path.write_text(text)
    git(root, "add", str(path))
    (root / ".dk/config.toml").touch()
    monkeypatch.chdir(root)
    assert intent_sweep.cmd_status(Namespace(write=False)) == 0
    assert intent_sweep.cmd_sweep(Namespace(dry_run=True, write_board=False, exit_zero=True)) == 0
    assert intent_sweep.board(root)["next"]["candidates"] == ["1000"]
