"""`dkify intent status [--write] [--json]`: the board `.dk/intents/STATUS.md` rendered between the hub's generated markers
from the sweep's evidence — the intents table, the roadmap's reserved numbers, every held row and active blocker with its
release condition, parked items naming an intent, and the Resume section (FR-005, FR-006, SC-002; research R2). Plus the
guard FR-009 puts in code: `feature new --brief` refuses an intent the sweep shows `complete` or `superseded`."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from dkify import context, features, intent, intent_sweep
from test_intent_sweep import EXPECTED, build, git, intents, snapshot

pytestmark = pytest.mark.skipif(not hasattr(intent_sweep, "board") and not os.environ.get("DKIFY_T003_RED"),
                                reason="T003 lands these red; T004 lands `board`, `render_board`, `write_board` and `intent status`")

BOARD = Path(".dk") / "intents" / "STATUS.md"
SECTIONS = ("## Intents", "## Reserved", "## Blockers", "## Resume")
BACKTICKED_PATH = re.compile(r"`((?:\.dk|common|_attic|packages|tools|src)/[^`\s]+)`")


def swept(tmp_path: Path, **kw) -> tuple[Path, object]:
    root = build(tmp_path, **kw)
    report = intent_sweep.sweep(root, dry_run=False)
    return root, report


def block_of(text: str) -> str:
    assert text.count(context.MD_START) == 1 and text.count(context.MD_END) == 1
    return text.split(context.MD_START, 1)[1].split(context.MD_END, 1)[0]


def section(block: str, heading: str) -> str:
    assert heading in block, heading
    rest = block.split(heading, 1)[1]
    nxt = [rest.index(h) for h in SECTIONS if h != heading and h in rest]
    return rest[: min(nxt)] if nxt else rest


def table_rows(text: str) -> dict[str, str]:
    rows = {}
    for line in text.splitlines():
        if re.match(r"^\| \d{3} \|", line):
            rows[line[2:5]] = line
    return rows


# ----------------------------------------------------------------------------- the board


def test_the_board_has_four_sections_and_every_intent_once(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    data = intent_sweep.board(root, report)
    assert data["schema"] == "dk.intent-board.v1" and data["swept"]["date"] == report.date and data["swept"]["sha"] == report.sha
    assert [i["id"] for i in data["intents"]] == sorted(EXPECTED)
    block = intent_sweep.render_board(data)
    for heading in SECTIONS:
        assert heading in block
    rows = table_rows(section(block, "## Intents"))
    assert sorted(rows) == sorted(EXPECTED), "one table row per intent"
    assert "complete" in rows["002"] and "in-progress" in rows["023"] and "0/9" in rows["023"]
    assert "162/180" in rows["001"] and "in-progress" in rows["001"] and "1 blocker" in rows["001"]
    assert "006-replay-under-six" in rows["005"] and "10/12" in rows["005"], "the board shows both numbers"
    assert "two stages" in rows["023"] and "feature" in rows["023"]
    assert "ready" in rows["017"] and "—" in rows["017"], "no feature: the feature cells are a dash"


def test_the_reserved_list_comes_from_the_roadmap_and_drops_numbers_that_have_files(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    data = intent_sweep.board(root, report)
    ids = [r["id"] for r in data["reserved"]]
    assert ids == [f"{n:03d}" for n in range(7, 17)], ids
    assert next(r for r in data["reserved"] if r["id"] == "007")["slug"] == "007-alchemy-promotes-staging"
    reserved = section(intent_sweep.render_board(data), "## Reserved")
    assert "007-alchemy-promotes-staging" in reserved and "016-desktop-os-app-os-mcp" in reserved
    assert "003-dkify-320-clean-break" not in reserved, "a number with a file is not reserved"


def test_the_blockers_list_holds_every_held_row_and_active_entry_with_its_release_condition(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    data = intent_sweep.board(root, report)
    held = {(b["feature"], b["id"]): b for b in data["blockers"]}
    assert ("001-governed-coding-delivery", "T067") in held and "operator-sign-off" in held[("001-governed-coding-delivery", "T067")]["reason"]
    assert ("001-governed-coding-delivery", "T159") in held
    t011 = held[("006-replay-under-six", "T011")]
    assert "needs 10 PRs after the landing" in t011["reason"] and t011["kind"] == "held"
    entry = held[("001-governed-coding-delivery", "T159-B001")]
    assert entry["kind"] == "blocker" and "Operator decides" in entry["release"]
    text = section(intent_sweep.render_board(data), "## Blockers")
    assert "T067" in text and "T011" in text and "needs 10 PRs after the landing" in text and "T159-B001" in text


def test_parked_items_naming_an_intent_are_listed_under_it(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    data = intent_sweep.board(root, report)
    parked = {(p["intent"], p["item"][:30]): p for p in data["parked"]}
    assert any(k[0] == "018" and k[1].startswith("CI publication of the runtime") for k in parked)
    assert any(k[0] == "007" for k in parked), "a reserved id's parked items are listed too"
    block = intent_sweep.render_board(data)
    assert "### Parked" in block and "018" in section(block, "## Intents") and "CI publication of the runtime image" in block


def test_the_resume_section_names_the_sweep_the_next_step_and_the_command(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    block = intent_sweep.render_board(intent_sweep.board(root, report))
    resume = section(block, "## Resume")
    assert f"- Last sweep: {report.date} at {report.sha}" in resume
    assert "- Next:" in resume and "- Command:" in resume


def test_the_resume_line_names_the_default_branch_head_not_the_checkout(tmp_path: Path) -> None:
    """#79: the Resume line records the commit the evidence was proven against — the default
    branch's head, resolved the same way the merged ancestry is — not the checkout's HEAD when the
    checkout sits on a feature branch."""
    root = build(tmp_path)
    default = intent_sweep.default_branch(root)
    head = git(root, "rev-parse", "--short", default)
    assert intent_sweep.sweep(root, dry_run=False).sha == head, "same value on the default branch"
    git(root, "checkout", "-q", "-b", "intents/board")
    (root / ".dk" / "intents" / "notes.md").write_text("board branch work\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "the board branch moves off the default")
    branch = git(root, "rev-parse", "--short", "HEAD")
    assert branch != head, "the checkout has moved off the default branch"
    report = intent_sweep.sweep(root, dry_run=False)
    path, _ = intent_sweep.write_board(root, intent_sweep.board(root, report))
    lines = path.read_text(encoding="utf-8").splitlines()
    line = next(ln for ln in lines if ln.startswith("- Last sweep:"))
    assert line == f"- Last sweep: {report.date} at {head} (default branch {default})"
    assert branch not in line


def test_write_is_byte_idempotent_and_json_without_write_changes_nothing(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    before = snapshot(root)
    data = intent_sweep.board(root, report)
    assert snapshot(root) == before, "reading the board writes nothing"
    path, changed = intent_sweep.write_board(root, data)
    assert path == root / BOARD and changed is True
    first = path.read_bytes()
    assert intent_sweep.write_board(root, intent_sweep.board(root, intent_sweep.sweep(root, dry_run=True))) == (path, False)
    assert path.read_bytes() == first, "the same tree renders the same bytes"


def test_hand_text_outside_the_markers_survives_and_a_markerless_file_is_kept_above_the_block(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    path = root / BOARD
    path.write_text(f"# My board\n\nA note above.\n\n{context.MD_START}\nold block\n{context.MD_END}\n\nA note below.\n")
    intent_sweep.write_board(root, intent_sweep.board(root, report))
    text = path.read_text()
    assert text.startswith("# My board\n\nA note above.\n") and text.endswith("\nA note below.\n")
    assert "old block" not in text and "## Intents" in block_of(text)
    path.write_text("# Hand-made\n\nsome prose without markers\n")
    _, changed = intent_sweep.write_board(root, intent_sweep.board(root, report))
    text = path.read_text()
    assert changed and text.startswith("# Hand-made\n\nsome prose without markers\n") and "## Intents" in block_of(text)


def test_every_path_the_block_names_exists_in_the_checkout(tmp_path: Path) -> None:
    """R2: the board names only paths it read; a feature on a ref is named without a backticked path."""
    root, report = swept(tmp_path)
    block = intent_sweep.render_board(intent_sweep.board(root, report))
    named = BACKTICKED_PATH.findall(block)
    assert named, "the block cites its sources"
    missing = [p for p in named if not (root / p).exists()]
    assert missing == [], missing
    assert "023-intent-lifecycle" in block and "`.dk/specs/023-intent-lifecycle" not in block


def test_free_text_copied_into_the_board_loses_its_backticks(tmp_path: Path) -> None:
    """T011 (judge finding on T004): a held reason quoting a `path` that is gone must not make the board name it."""
    root, _ = swept(tmp_path)
    six = root / ".dk" / "specs" / "006-replay-under-six" / "tasks.md"
    six.write_text(six.read_text().replace("needs 10 PRs after the landing)", "needs 10 PRs after the landing; see `tools/scripts/gone.mjs`)", 1))
    block = intent_sweep.render_board(intent_sweep.board(root, intent_sweep.sweep(root, dry_run=True)))
    assert "tools/scripts/gone.mjs" in block and "`tools/scripts/gone.mjs`" not in block
    missing = [p for p in BACKTICKED_PATH.findall(block) if not (root / p).exists()]
    assert missing == []
    first = block.splitlines()[0]
    assert "Generated by" in first and not re.search(r"\d{4}-\d{2}-\d{2}", first) and "`.dk/intents`" in first, "date and sha live in Resume only"


def test_a_blockers_line_prints_its_reason_once(tmp_path: Path) -> None:
    root, report = swept(tmp_path)
    text = section(intent_sweep.render_board(intent_sweep.board(root, report)), "## Blockers")
    line = next(l for l in text.splitlines() if "T011" in l)
    assert line.count("needs 10 PRs after the landing") == 1 and "release:" not in line
    entry = next(l for l in text.splitlines() if "T159-B001" in l)
    assert "release: Operator decides" in entry


def test_the_command_prints_json_without_writing_and_writes_with_the_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from dkify import cli

    root, _ = swept(tmp_path)
    monkeypatch.chdir(root)
    before = snapshot(root)
    assert cli.main(["--json", "intent", "status"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("{") and '"schema": "dk.intent-board.v1"' in out[-1]
    assert snapshot(root) == before
    assert cli.main(["--json", "intent", "status", "--write"]) == 0
    assert (root / BOARD).is_file() and "## Resume" in (root / BOARD).read_text()
    assert cli.main(["intent", "status", "--write"]) == 0, "a second write is a no-op, still exit 0"


# ----------------------------------------------------------------------------- the guard in code (FR-009)


def test_a_feature_cannot_be_planned_from_a_complete_or_superseded_intent(tmp_path: Path) -> None:
    root, _ = swept(tmp_path)
    files = intents(root)
    assert intent.Document(files["003"]).meta["status"] == "complete"
    with pytest.raises(features.FeatureError) as exc:
        features.create(root, "again", branch=False, brief=files["003"])
    assert "complete" in str(exc.value) and "003-dkify-320-clean-break" in str(exc.value)
    intent.set_status(intent.Document(files["022"]), "superseded")
    with pytest.raises(features.FeatureError) as exc:
        features.create(root, "again", branch=False, brief=files["022"])
    assert "superseded" in str(exc.value)
    assert not list((root / ".dk" / "specs").glob("*-again")), "nothing was created"
    made = features.create(root, "again", branch=False, brief=files["017"])  # the control: a ready intent plans
    assert made["feature"].endswith("-again")
