"""`land.rows`: a feature's leftovers from its three records, read by line, never guessed.

The fixture is feature 019's committed files of 2026-11-04 (`fixtures/land/`): the pre-merge checklist (every item
ticked, two `N/A`), the pre-production checklist (seven rows, one done) and the dispositions errata (twenty items).
The hand step of that day filed ten issues (#24–#33) for eleven leftover rows (items 14 and 15 share #28); the five
rows an intent or another feature owns got none. The readers return what the files say; the issue step joins by link.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from dkify import land

FIX = Path(__file__).resolve().parent / "fixtures" / "land"
FEATURE = "019-open-work-closeout"
PRE_PRODUCTION = "common/pre-production-checklist.md"
ERRATA = "common/errata/open-work-dispositions-2026-11-04.md"
RUNBOOK = "common/runbooks/hub-stage-operations.md"
PRE_MERGE = f".dk/specs/{FEATURE}/checklists/pre-merge.md"
ERRATA_STEM = Path(ERRATA).stem


def eid(n: int | str) -> str:
    """The row id for errata item `n`: the id carries the source file's stem (#39)."""
    return f"errata:{ERRATA_STEM}:{n}"


LEFTOVERS = {"pre-production:1", "pre-production:2", "pre-production:6", "pre-production:4", "pre-production:5",
             "pre-production:7", eid(6), eid(14), eid(15), eid(16), eid(17)}
OWNED = {eid(2): "007-alchemy", eid(3): "007-alchemy", eid(5): "intent 018", eid(9): "intent 018", eid(12): "007-alchemy"}


def build(tmp_path: Path, *, pre_merge: str | None = None, pre_production: str | None = None,
          errata: str | None = None, errata_name: str = ERRATA, runbook: bool = True) -> tuple[Path, Path]:
    """A project holding 019's records (or the text given) at the paths the readers look at."""
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    fdir = root / ".dk" / "specs" / FEATURE
    (fdir / "checklists").mkdir(parents=True)
    (fdir / "memory").mkdir()
    (fdir / "checklists" / "pre-merge.md").write_text(pre_merge if pre_merge is not None else (FIX / "pre-merge.md").read_text())
    for rel, text, source in ((PRE_PRODUCTION, pre_production, "pre-production-checklist.md"),
                              (errata_name, errata, "errata.md")):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if text is not None else (FIX / source).read_text())
    if runbook:
        (root / RUNBOOK).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(FIX / "hub-stage-operations.md", root / RUNBOOK)
    return root, fdir


def by_id(rows: list) -> dict:
    return {row.id: row for row in rows}


def test_the_sixteen_rows_of_feature_019(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    rows = land.rows(root, fdir)
    assert len(rows) == len({row.id for row in rows}) == 16
    assert {row.id for row in rows if row.owned_by is None} == LEFTOVERS
    assert {row.id: row.owned_by for row in rows if row.owned_by} == OWNED
    assert [row.id for row in rows if row.id.startswith("pre-production")] == [
        "pre-production:1", "pre-production:2", "pre-production:6", "pre-production:4", "pre-production:5", "pre-production:7"]
    assert not [row for row in rows if row.source == PRE_MERGE], "the two N/A items name no deferral"


def test_a_pre_production_row_carries_every_field_and_quotes_its_runbook_section(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    row = by_id(land.rows(root, fdir))["pre-production:1"]
    assert row.source == PRE_PRODUCTION and row.line == 14
    assert row.title.startswith("Replace the cluster's `ghcr-pull` Secret")
    assert row.phase == "pre-launch" and row.person == "Operator"
    assert row.rationale.startswith("Operator skipped it on 2026-11-04")
    assert row.instruction_sources == [f"{RUNBOOK} §8"] and row.missing == []
    assert row.instructions.startswith("## 8. Credentials (Operator)")
    assert "sudo k3s kubectl -n dk-stage rollout restart deploy/os-api" in row.instructions
    assert row.success.startswith("the PAT is revoked at github.com/settings/tokens")
    assert "#24" in row.tracked_in and row.link == 24


def test_the_phase_is_the_row_token_else_pre_launch(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    rows = by_id(land.rows(root, fdir))
    assert rows["pre-production:7"].phase == "post-launch" and rows["pre-production:7"].link == 32
    assert {row.phase for key, row in rows.items() if key != "pre-production:7"} == {"pre-launch"}


def test_instructions_come_from_the_row_when_it_cites_no_runbook(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    rows = by_id(land.rows(root, fdir))
    row = rows["pre-production:6"]
    assert row.instructions.startswith("create an IAM user or role with `route53:ChangeResourceRecordSets`")
    assert row.instruction_sources == [] and row.missing == []
    short = rows["pre-production:7"]  # `runbook §2` resolves to the one runbook the file names
    assert short.instruction_sources == [f"{RUNBOOK} §2"]
    assert short.instructions.startswith("## 2. Apply the edge file (Operator, on edge-node)")
    assert "kubectl apply -f -" in short.instructions


def test_errata_rows_keep_their_person_success_and_links(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    rows = by_id(land.rows(root, fdir))
    fourteen = rows[eid(14)]
    assert fourteen.source == ERRATA and fourteen.person == "Operator"
    assert fourteen.title.startswith("`k3s-slave-1` drained and uncordoned")
    assert fourteen.rationale == "the brief's timeline"
    assert fourteen.success.startswith("Operator confirms nothing in")
    assert fourteen.instructions == "" and fourteen.instruction_sources == [] and fourteen.missing == []
    assert fourteen.link == rows[eid(15)].link == 28
    six = rows[eid(6)]  # `runbook §5`: the errata's preamble names the runbook
    assert six.instruction_sources == [f"{RUNBOOK} §5"]
    assert six.instructions.startswith("## 5. What stage does not have yet") and six.link == 33
    sixteen = rows[eid(16)]  # cites a runbook that is not in the tree: a gap, never invented steps
    assert sixteen.instructions == "" and sixteen.instruction_sources == []
    assert sixteen.missing == ["common/runbooks/compute-node-bringup.md §3"] and sixteen.link == 30
    assert rows[eid(17)].link == 29
    assert rows[eid(12)].link == 27 and rows[eid(12)].owned_by == "007-alchemy"


def test_the_eleven_leftovers_link_ten_distinct_issues(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    links = [row.link for row in land.rows(root, fdir) if row.owned_by is None]
    assert None not in links and len(links) == 11
    assert set(links) == {24, 25, 26, 27, 28, 29, 30, 31, 32, 33}


def test_pre_merge_items_unticked_or_deferred_are_rows(tmp_path: Path) -> None:
    text = (FIX / "pre-merge.md").read_text()
    text += ("- [ ] FR-020 the Argo application reports `Synced` — waits on the repository credential\n"
             "- [x] Flags — N/A: deferred to `common/pre-production-checklist.md` row 9\n"
             "- [x] Telemetry — N/A: none\n")
    root, fdir = build(tmp_path, pre_merge=text)
    rows = by_id(land.rows(root, fdir))
    mine = {key: row for key, row in rows.items() if row.source == PRE_MERGE}
    assert set(mine) == {"pre-merge:FR-020", "pre-merge:flags"}
    fr = mine["pre-merge:FR-020"]
    assert fr.line == 88 and fr.phase == "pre-launch" and fr.cites == ["FR-020"]
    assert fr.title.startswith("FR-020 the Argo application") and "repository credential" in fr.rationale
    assert fr.instructions == "" and fr.link is None and fr.owned_by is None
    flags = mine["pre-merge:flags"]
    assert "deferred to" in flags.rationale and flags.owned_by is None


def test_an_unticked_ci_replay_item_is_the_landings_not_a_leftover(tmp_path: Path) -> None:
    """FR-009: `land pr` ticks the items that cite "CI replay" on merge, so `land issues` never files them."""
    text = (FIX / "pre-merge.md").read_text()
    text += ("- [ ] SC-006 gates and `dkify check` green locally and in the CI replay — run id pending\n"
             "- [ ] SC-009 the replay (CI Replay) proves the head — pending\n"
             "- [ ] FR-021 the landing is recorded in memory/context.md — waits on the merge\n")
    root, fdir = build(tmp_path, pre_merge=text)
    mine = {row.id for row in land.rows(root, fdir) if row.source == PRE_MERGE}
    assert mine == {"pre-merge:FR-021"}, "the item beside them is still a leftover"


def test_a_row_owned_by_an_intent_is_marked_from_a_pre_merge_item_too(tmp_path: Path) -> None:
    text = (FIX / "pre-merge.md").read_text() + "- [ ] SC-009 model calls are metered — intent 018 W2 wires the gateway\n"
    root, fdir = build(tmp_path, pre_merge=text)
    row = by_id(land.rows(root, fdir))["pre-merge:SC-009"]
    assert row.owned_by == "intent 018" and row.cites == ["SC-009"]


def test_an_unknown_phase_token_is_refused_naming_the_row_and_the_allowed_set(tmp_path: Path) -> None:
    text = (FIX / "pre-production-checklist.md").read_text()
    text += "| 8 | Rehearse a restore | needs the backup first | Operator | runbook §5 | a restore worked once | mid-launch · open |\n"
    root, fdir = build(tmp_path, pre_production=text)
    with pytest.raises(land.LandError) as caught:
        land.rows(root, fdir)
    message = str(caught.value)
    assert "mid-launch" in message and f"{PRE_PRODUCTION}:21" in message and "row 8" in message
    assert "pre-launch, launch, post-launch" in message


def test_an_unreadable_record_is_refused_naming_the_path(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    target = root / PRE_PRODUCTION
    target.unlink()
    target.mkdir()  # a directory where the file should be: the read fails, the path is named
    with pytest.raises(land.LandError) as caught:
        land.rows(root, fdir)
    assert PRE_PRODUCTION in str(caught.value)


def test_rows_naming_another_feature_belong_to_it(tmp_path: Path) -> None:
    text = (FIX / "pre-production-checklist.md").read_text()
    text += ("| 8 | Seed the ladder file, for feature `022-ci-cd-throughput` | the ladder starts in shadow | Operator | "
             "`dkify ci ladder` | the file is on main | open |\n")
    root, fdir = build(tmp_path, pre_production=text)
    ids = {row.id for row in land.rows(root, fdir)}
    assert "pre-production:8" not in ids and "pre-production:1" in ids


def test_two_errata_files_give_distinct_errata_row_ids(tmp_path: Path) -> None:
    """Issue #39: two dated errata files for one feature can both hold row 1; the id carries the file's stem, so the
    two rows stay distinct instead of collapsing into one issue."""
    first = (f"# Dispositions of 2026-11-04\n\n4 November 2026 · feature `{FEATURE}`\n\n"
             "| # | Item | State | Owner | Evidence | Closes when | Tracked in |\n|---|---|---|---|---|---|---|\n"
             "| 1 | The first file's row one | person decision | Operator | the first list | Operator confirms | — |\n")
    second = (f"# Dispositions of 2026-11-05\n\n5 November 2026 · feature `{FEATURE}`\n\n"
              "| # | Item | State | Owner | Evidence | Closes when | Tracked in |\n|---|---|---|---|---|---|---|\n"
              "| 1 | The second file's row one | person decision | Operator | the second list | Operator confirms | — |\n")
    root, fdir = build(tmp_path, errata=first, errata_name="common/errata/dispositions-2026-11-04.md")
    (root / "common/errata/dispositions-2026-11-05.md").write_text(second)
    errata = [row for row in land.rows(root, fdir) if row.source.startswith("common/errata/")]
    assert [row.id for row in errata] == ["errata:dispositions-2026-11-04:1", "errata:dispositions-2026-11-05:1"]


def test_the_errata_is_found_by_the_feature_it_names_whatever_its_file_name(tmp_path: Path) -> None:
    root, fdir = build(tmp_path, errata_name="common/errata/dispositions.md")
    assert {row.id for row in land.rows(root, fdir) if row.source.startswith("common/errata/")} == {
        f"errata:dispositions:{n}" for n in (2, 3, 5, 6, 9, 12, 14, 15, 16, 17)}
    other = (FIX / "errata.md").read_text().replace("019-open-work-closeout", "018-cli-api-docker-openhands")
    root, fdir = build(tmp_path / "b", errata=other)
    assert not [row for row in land.rows(root, fdir) if row.source.startswith("common/errata/")]


def test_a_feature_without_records_has_no_rows(tmp_path: Path) -> None:
    root, fdir = build(tmp_path)
    bare = root / ".dk" / "specs" / "020-nothing-yet"
    bare.mkdir()
    assert land.rows(root, bare) == []
