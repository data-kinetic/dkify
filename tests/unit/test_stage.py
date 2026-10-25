"""stage-status.md: parse the exact lines the format names; close rewrites only those lines,
keeps the production-state table append-only and the Next action line last."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkify import paths, stage, tasks

TEMPLATE = (paths.PACKAGE_SHARE / "templates" / "stage-status.md").read_text(encoding="utf-8")

LEGACY = """\
# Feature 012-auth-refresh — Stage Status (as of 2026-09-28)

**Pipeline state**: in-progress
**Current stage pointer**: Stage 2

## Dashboard

Stage 1 ✅  Stage 2 ⏳  Stage 3 ⏳

## Stage 1 — Setup ✅

**Task range**: T001-T005

## Stage 2 — Refresh endpoint + client ⏳

**Entry gate**: Stage 1 merged
**Exit gate type**: runtime-green
**Exit gate**: all tests pass + PR merged
**Task range**: T018-T031,T040
**PR**: not opened

- ⏳ T018 — Add refresh token table
- ✅ T019 — Client

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- ⏸ T043 — operator-sign-off: Doppler token scope — natural reschedule: after ops approves

## Stage 3 — Hardening ⏳

**Task range**: T050-T060

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|
| refresh table | prod db | drop table |

## Next action

Run `/dk-stage exec` to start Stage 2.
"""


def test_parse_range():
    assert stage.parse_range("T010-T017,T050") == [(10, 17), (50, 50)]
    assert stage.parse_range("T018–T031, T040") == [(18, 31), (40, 40)]
    assert stage.parse_range("") == []


def test_parse_legacy_file():
    sf = stage.parse_text(LEGACY)
    assert (sf.pipeline_state, sf.pointer) == ("in-progress", 2)
    assert [(s.number, s.glyph) for s in sf.stages] == [(1, "✅"), (2, "⏳"), (3, "⏳")]
    two = sf.stage(2)
    assert two.title == "Refresh endpoint + client"
    assert two.fields["exit_gate_type"] == "runtime-green"
    assert two.deferred == {"T043": "operator-sign-off"}
    assert two.contains("T018") and two.contains("T040") and not two.contains("T032")
    assert sf.next_action == "Run `/dk-stage exec` to start Stage 2."
    assert sf.next_action_last


def test_parse_template():
    sf = stage.parse_text(TEMPLATE)
    assert sf.pointer == 1 and sf.pipeline_state == "init"
    assert sf.next_action and sf.next_action_last


def test_next_action_not_last_is_flagged():
    sf = stage.parse_text(LEGACY.replace("## Next action\n\nRun `/dk-stage exec` to start Stage 2.\n", "")
                          + "\n## Next action\n\n")
    assert not sf.next_action_last


def close(text: str, number: int, **kw) -> str:
    sf = stage.parse_text(text)
    defaults = dict(landed={"T018", "T019"}, pointer=3, pipeline="in-progress",
                    prod_rows=[[stage.SENTINEL, f"Stage {number}", "—"]], next_action="Open the Stage 3 PR",
                    pr=None, merge_sha=None, stamp="2026-09-28T10:00Z")
    return stage.close_text(sf, sf.stage(number), **(defaults | kw))


def test_close_marks_advances_appends_and_ends_with_next_action():
    out = close(LEGACY, 2, pr="#12", merge_sha="abc123")
    sf = stage.parse_text(out)
    assert sf.stage(2).glyph == "✅" and sf.pointer == 3
    assert sf.stage(2).fields["pr"] == "#12" and sf.stage(2).fields["merge_sha"] == "abc123"
    assert "- ✅ T018 — Add refresh token table" in out
    assert "Stage 1 ✅  Stage 2 ✅  Stage 3 ⏳" in out
    table = out.split("## Cumulative production state")[1]
    assert table.index("| refresh table |") < table.index("| no runtime state changed | Stage 2 | — |")
    assert out.rstrip("\n").splitlines()[-1] == "**Next action**: Open the Stage 3 PR"
    assert "## Next action" not in out and out.count("**Next action**") == 1
    assert sf.next_action_last
    # everything else is untouched
    assert "**Deferred from Stage 2**" in out and "## Stage 3 — Hardening ⏳" in out


def test_close_replaces_an_in_progress_glyph_in_the_heading_and_the_dashboard():
    """#779 (#774, #777): `## Stage 2 — … 🔄` closed as `… 🔄 ✅`, and the Dashboard kept `Stage 2 🔄`."""
    text = LEGACY.replace("## Stage 2 — Refresh endpoint + client ⏳", "## Stage 2 — Refresh endpoint + client 🔄") \
        .replace("Stage 2 ⏳  Stage 3", "Stage 2 🔄  Stage 3")
    assert stage.parse_text(text).stage(2).glyph == "🔄"
    out = close(text, 2, pr="#12", merge_sha="abc123")
    assert "## Stage 2 — Refresh endpoint + client ✅" in out and "🔄" not in out
    assert "Stage 1 ✅  Stage 2 ✅  Stage 3 ⏳" in out


def test_close_last_stage_marks_pipeline_done():
    out = close(LEGACY, 3, landed=set(), pointer=3, pipeline="done")
    sf = stage.parse_text(out)
    assert sf.pipeline_state == "done" and sf.stage(3).closed


def test_close_creates_a_missing_production_table():
    text = "**Pipeline state**: init\n**Current stage pointer**: Stage 1\n\n## Stage 1 — A ⏳\n\n**Task range**: T001\n"
    out = close(text, 1, landed={"T001"}, pointer=1, pipeline="done",
                prod_rows=[["flag on", "prod", "flag off"]])
    assert "| flag on | prod | flag off |" in out
    assert out.rstrip().endswith("**Next action**: Open the Stage 3 PR")


@pytest.mark.parametrize("raw,tag", [
    ("- [ ] ⏸ T043 (deferred — operator-sign-off: scope) Rotate", "operator-sign-off"),
    ("- [ ] ⏸ T043 (deferred — risk-defer) Rotate", "risk-defer"),
    ("- [ ] ⏸ T043 (deferred — because) Rotate", None),
])
def test_deferral_tag_from_the_row(raw, tag):
    row = tasks.parse_text(raw + "\n").rows[0]
    empty = stage.Stage(1, "A", "⏳", 0, 1)
    assert stage.deferral_tag(row, empty) == tag


def test_deferral_tag_from_the_stage_list():
    row = tasks.parse_text("- [ ] ⏸ T043 Rotate\n").rows[0]
    assert stage.deferral_tag(row, stage.parse_text(LEGACY).stage(2)) == "operator-sign-off"


def test_signed_off(tmp_path: Path):
    assert not stage.signed_off(tmp_path, "T043")
    (tmp_path / "verification").mkdir()
    (tmp_path / "verification" / "T043.md").write_text("**Signed-off-by**:\nnotes\n")
    assert not stage.signed_off(tmp_path, "T043")
    (tmp_path / "verification" / "T043.md").write_text("**Signed-off-by**: ops lead, 2026-09-28\n")
    assert stage.signed_off(tmp_path, "T043")


def test_pr_value_builds_a_url_or_keeps_the_existing_one(tmp_path):  # 005 FR-015 (#713, #724)
    import subprocess

    url = "https://github.com/acme/app/pull/16"
    assert stage.pr_value("16", url, tmp_path) == url and stage.pr_value("#16", url, tmp_path) == url
    assert stage.pr_value("https://x.test/pr/3", url, tmp_path) == "https://x.test/pr/3"
    assert stage.pr_value("#7", None, tmp_path) == "#7"  # no origin: kept as given
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", "git@github.com:Acme/App.git"], check=True)
    assert stage.pr_value("16", None, tmp_path) == url
    assert stage.pr_value("17", url, tmp_path) == "https://github.com/acme/app/pull/17"


# ---- operator signals (826, T003): red until T004 adds stage.due_items


def test_due_lines_open_done_and_unreadable(tmp_path: Path):
    due_items = getattr(stage, "due_items")
    (tmp_path / "verification").mkdir()
    (tmp_path / "verification" / "T002.md").write_text(
        "# T002\n"
        "- [ ] Due 2026-10-20T05:40Z — em dash open\n"
        "- [x] Due 2026-10-19T12:00Z — done lower\n"
        "- [X] Due 2026-10-19T13:00Z — done upper\n"
        "- [ ] Due 2026-10-26 — bare date\n"
        "- [ ] Due 2026-10-21T10:00:00+02:00 – offset en dash\n"
        "- [ ] Due 2026-10-22T08:30 - naive hyphen\n"
        "- [ ] Due next-tuesday — garbage time\n"
        "not a due line\n",
        encoding="utf-8",
    )
    items = due_items(tmp_path, 0.0)
    assert {i["what"] for i in items} == {
        "em dash open", "bare date", "offset en dash", "naive hyphen", "garbage time"}
    assert all(i["task"] == "T002" for i in items)
    by_what = {i["what"]: i for i in items}
    assert by_what["em dash open"]["due"] == "2026-10-20T05:40Z"
    assert by_what["garbage time"]["overdue"] is None
    assert all(by_what[w]["overdue"] is False for w in ("em dash open", "bare date", "offset en dash", "naive hyphen"))
    assert due_items(tmp_path / "missing", 0.0) == []


def test_due_items_are_sorted_and_marked_overdue_against_now(tmp_path: Path):
    from datetime import datetime, timezone

    due_items = getattr(stage, "due_items")
    (tmp_path / "verification").mkdir()
    (tmp_path / "verification" / "T001.md").write_text(
        "- [ ] Due 2026-10-26 — later\n- [ ] Due 2026-10-20T05:40Z — earlier\n"
        "- [ ] Due soonish — unreadable\n", encoding="utf-8")
    (tmp_path / "verification" / "T002.md").write_text(
        "- [ ] Due 2026-10-22T00:00Z — middle\n", encoding="utf-8")
    now = datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc).timestamp()
    items = due_items(tmp_path, now)
    assert [i["what"] for i in items] == ["earlier", "middle", "later", "unreadable"]
    assert [i["overdue"] for i in items] == [True, True, False, None]
    # a bare date is due at the end of that UTC day
    just_before = datetime(2026, 10, 26, 23, 59, tzinfo=timezone.utc).timestamp()
    just_after = datetime(2026, 10, 27, 0, 1, tzinfo=timezone.utc).timestamp()
    assert {i["what"]: i["overdue"] for i in due_items(tmp_path, just_before)}["later"] is False
    assert {i["what"]: i["overdue"] for i in due_items(tmp_path, just_after)}["later"] is True


# ---- unclosed stage signal (830, T002): red until T004 adds stage.blocking, unclosed and candidates

RED_830 = "red until T004: stage.blocking, stage.unclosed and stage.candidates do not exist yet"

THREE = """\
**Pipeline state**: in-progress
**Current stage pointer**: Stage 1

## Stage 1 — A ⏳

**Exit gate type**: code-only-safe
**Task range**: T001-T003

## Cumulative production state

**Next action**: go
"""


def _row(task_id: str, state: str, held: str | None = None, raw: str = "", reasons=()):
    from types import SimpleNamespace

    return SimpleNamespace(id=task_id, state=state, reasons=list(reasons),
                           row=SimpleNamespace(id=task_id, held=held, raw=raw, description=task_id))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_830)
def test_close_and_unclosed_share_one_rule(tmp_path: Path):
    assert hasattr(stage, "blocking") and hasattr(stage, "unclosed")
    from types import SimpleNamespace

    sf = stage.parse_text(THREE)
    st = sf.stage(1)
    sign_off = "- [ ] ⏸ T002 (deferred — operator-sign-off: ops) x"
    rows = [_row("T001", "landed"), _row("T002", "held", "deferred", sign_off), _row("T003", "landed")]
    view = SimpleNamespace(tasks={r.id: r for r in rows})

    # unsigned sign-off: close refuses on it, and unclosed reports the stage waiting on exactly that reason
    problems, deferred = stage.blocking(st, rows, tmp_path)
    assert problems == [("T002", "operator-sign-off: verification/T002.md has no **Signed-off-by** line")]
    assert deferred == []
    entry = stage.unclosed(sf, view, tmp_path)
    assert [e["number"] for e in entry] == [1] and entry[0]["evidence"] is False
    assert problems[0][1] in entry[0]["waits"] or any("T002" in w for w in entry[0]["waits"])

    # signed: no problem, the deferral is recorded, and only the exit-gate evidence is left
    (tmp_path / "verification").mkdir()
    (tmp_path / "verification" / "T002.md").write_text("**Signed-off-by**: ops lead\n")
    assert stage.blocking(st, rows, tmp_path) == ([], [{"id": "T002", "tag": "operator-sign-off"}])
    assert stage.unclosed(sf, view, tmp_path)[0]["waits"] == ["exit-gate evidence"]

    # an unlanded row: close's problem list names it, and unclosed does not list the stage at all
    rows[2] = _row("T003", "runnable")
    view = SimpleNamespace(tasks={r.id: r for r in rows})
    problems, _ = stage.blocking(st, rows, tmp_path)
    assert [i for i, _ in problems] == ["T003"]
    assert stage.unclosed(sf, view, tmp_path) == []


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_830)
def test_candidates_from_stage_status_alone():
    assert hasattr(stage, "candidates")
    head = "**Pipeline state**: in-progress\n**Current stage pointer**: Stage {p}\n\n"
    below = head.format(p=2) + "## Stage 1 — A ⏳\n\n**Task range**: T001\n\n## Stage 2 — B ⏳\n\n**Task range**: T002\n"
    landed = head.format(p=1) + ("## Stage 1 — A ⏳\n\n**Task range**: T001-T002\n\n- ✅ T001 — a\n- ⏸ T002 — scope-split: b\n\n"
                                 "## Stage 2 — B ⏳\n\n**Task range**: T003\n")
    neither = head.format(p=1) + ("## Stage 1 — A ⏳\n\n**Task range**: T001-T002\n\n- ✅ T001 — a\n- ⏳ T002 — b\n\n"
                                  "## Stage 2 — B ⏳\n\n**Task range**: T003\n")
    assert stage.candidates(stage.parse_text(below)) is True  # a non-✅ stage below the pointer
    assert stage.candidates(stage.parse_text(landed)) is True  # a non-✅ stage whose rows are all ✅ or ⏸
    assert stage.candidates(stage.parse_text(neither)) is False
