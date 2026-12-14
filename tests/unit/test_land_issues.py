"""`land issues`: one issue per leftover row, idempotent by the body marker, against a recorded `gh`.

Two trees: feature 019's committed records (every row already links its hand-made issue #24–#33, no markers: the
one-time adoption), and the same records with the links stripped (the fresh case: every row creates). Nothing here
reaches the network: `gh` is `obs_fixtures.FAKE_GH`, and its calls log is the proof of what was and was not written.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from obs_fixtures import bindir, fake_gh  # noqa: F401
from test_land_rows import ERRATA, FEATURE, FIX, PRE_PRODUCTION, build, eid

from dkify import land

REPO = {"nameWithOwner": "data-kinetic/dk", "defaultBranchRef": {"name": "main"}}
INTENT = """---
id: "019"
title: "Every item in the 2026-11-04 open-work list is closed here or owned elsewhere"
kind: "ops"
status: "draft"
owner: "Nick King / Data Kinetic"
created: "2026-11-03"
updated: "2026-11-04"
version: "1.0.1"
appetite: "one stage"
features: ["019-open-work-closeout"]
---

# Intent
"""
LINK = re.compile(r"\s*(?:·|;)?\s*(?:issue )?\[#\d+\]\([^)]*\)")
HAND_LABELS = {24: "pre-launch", 25: "pre-launch", 26: "pre-launch", 27: "pre-launch", 28: "pre-launch", 29: "pre-launch",
               30: "pre-launch", 31: "launch", 32: "post-launch", 33: "post-launch"}


def stripped(name: str) -> str:
    return LINK.sub("", (FIX / name).read_text())


def tree(tmp_path: Path, *, fresh: bool) -> tuple[Path, Path]:
    kwargs = {"pre_production": stripped("pre-production-checklist.md"), "errata": stripped("errata.md")} if fresh else {}
    root, fdir = build(tmp_path, **kwargs)
    (root / ".dk" / "intents").mkdir()
    (root / ".dk" / "intents" / "019-open-work-closeout.md").write_text(INTENT)
    return root, fdir


def scenario(**extra) -> dict:
    base = {"auth status": [""], "repo view": [REPO], "label create": [""], "issues": [[]],
            "issue create": [f"https://github.com/data-kinetic/dk/issues/{n}" for n in range(40, 60)],
            "issue edit": ["https://github.com/data-kinetic/dk/issues/0"]}
    base.update(extra)
    return base


def calls(log: Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def created_bodies(log: Path) -> dict[int, dict]:
    """number -> {title, body, labels} for every `issue create` in the log, numbered as the fake answered."""
    out = {}
    for n, argv in enumerate((c for c in calls(log) if c[:2] == ["issue", "create"]), 40):
        out[n] = {"number": n, "title": argv[argv.index("--title") + 1], "body": argv[argv.index("--body") + 1],
                  "labels": [{"name": argv[argv.index("--label") + 1]}], "state": "OPEN"}
    return out


def hand_issue(n: int, *rows_: str) -> dict:
    return {"number": n, "title": f"{HAND_LABELS[n]}: hand-written {n}", "state": "OPEN", "labels": [{"name": HAND_LABELS[n]}],
            "body": "**Phase**: hand-written\n\n## Rationale\n\nwritten by hand on 2026-11-04 for " + ", ".join(rows_) + "\n"}


HAND = {str(n): hand_issue(n) for n in HAND_LABELS}


def test_a_fresh_tree_creates_eleven_issues_with_marker_label_references_and_sections(tmp_path: Path, fake_gh) -> None:
    root, fdir = tree(tmp_path, fresh=True)
    log = fake_gh(scenario())
    report = land.issues(root, fdir)
    assert len(report["created"]) == 11 and report["updated"] == [] and report["existing"] == []
    assert {s["row"]: s["owner"] for s in report["skipped_owned"]} == {
        eid(2): "007-alchemy", eid(3): "007-alchemy", eid(5): "intent 018", eid(9): "intent 018", eid(12): "007-alchemy"}
    made = created_bodies(log)
    by_row = {m["row"]: issue for issue in made.values() for m in land.MARKER.finditer(issue["body"])}
    assert set(by_row) == {"pre-production:1", "pre-production:2", "pre-production:6", "pre-production:4", "pre-production:5",
                           "pre-production:7", eid(6), eid(14), eid(15), eid(16), eid(17)}
    one = by_row["pre-production:1"]
    assert one["body"].startswith("<!-- dk-land:019-open-work-closeout:pre-production:1 -->\n**Phase**: `pre-launch`   **Owner**: Operator   **From**: feature `019-open-work-closeout`")
    assert one["title"].startswith("pre-launch: Replace the cluster's `ghcr-pull` Secret") and one["labels"] == [{"name": "pre-launch"}]
    refs = next(line for line in one["body"].splitlines() if line.startswith("**References**: "))
    assert "Intent [`.dk/intents/019-open-work-closeout.md`](https://github.com/data-kinetic/dk/blob/main/.dk/intents/019-open-work-closeout.md) v1.0.1" in refs
    assert f"[`{PRE_PRODUCTION}`](https://github.com/data-kinetic/dk/blob/main/{PRE_PRODUCTION}) row 1" in refs
    assert "[`common/runbooks/hub-stage-operations.md`](https://github.com/data-kinetic/dk/blob/main/common/runbooks/hub-stage-operations.md) §8" in refs
    for heading in ("## Rationale", "## Instructions", "## Success criteria"):
        assert heading in one["body"]
    assert "### 8. Credentials (Operator)" in one["body"] and "rollout restart deploy/os-api" in one["body"]
    assert "- [ ] the PAT is revoked at github.com/settings/tokens" in one["body"]
    assert one["body"].rstrip().endswith(land.FOOTER)
    assert by_row["pre-production:7"]["labels"] == [{"name": "post-launch"}]
    assert "none recorded; see `common/errata/open-work-dispositions-2026-11-04.md` row 14" in by_row[eid(14)]["body"]
    assert "`common/runbooks/compute-node-bringup.md §3` (not in the tree)" in by_row[eid(16)]["body"]
    assert "### 5. What stage does not have yet" in by_row[eid(6)]["body"]
    # the rows gained their links, one line each, and the files still parse to the same rows
    text = (root / PRE_PRODUCTION).read_text()
    assert f"| open · [#{by_row['pre-production:1']['number']}](https://github.com/data-kinetic/dk/issues/{by_row['pre-production:1']['number']}) |" in text
    assert f"this row · [#{by_row[eid(14)]['number']}]" in (root / ERRATA).read_text()
    assert sorted(report["linked"]) == sorted(f"{row.source}:{row.line}" for row in land.leftovers(land.rows(root, fdir)))
    assert all(row.link is not None for row in land.leftovers(land.rows(root, fdir)))


def test_the_second_run_finds_every_issue_existing_and_writes_nothing(tmp_path: Path, fake_gh) -> None:
    root, fdir = tree(tmp_path, fresh=True)
    log = fake_gh(scenario())
    land.issues(root, fdir)
    made = list(created_bodies(log).values())
    before = {rel: (root / rel).read_text() for rel in (PRE_PRODUCTION, ERRATA)}
    log = fake_gh(scenario(issues=[made]))
    report = land.issues(root, fdir)
    assert len(report["existing"]) == 11 and report["created"] == [] and report["updated"] == []
    assert land.summary(report) == "11 existing, 0 created, 0 updated, 5 owned elsewhere"
    assert not [c for c in calls(log) if c[:2] in (["issue", "create"], ["issue", "edit"])]
    assert {rel: (root / rel).read_text() for rel in before} == before


def test_a_changed_row_is_updated_in_place(tmp_path: Path, fake_gh) -> None:
    root, fdir = tree(tmp_path, fresh=True)
    log = fake_gh(scenario())
    land.issues(root, fdir)
    made = created_bodies(log)
    number = next(n for n, issue in made.items() if "dk-land:019-open-work-closeout:pre-production:6 -->" in issue["body"])
    path = root / PRE_PRODUCTION
    path.write_text(path.read_text().replace("routine DNS changes should not need root", "routine DNS changes must not need root"))
    log = fake_gh(scenario(issues=[list(made.values())]))
    report = land.issues(root, fdir)
    assert [u["number"] for u in report["updated"]] == [number] and report["created"] == [] and len(report["existing"]) == 10
    edits = [c for c in calls(log) if c[:2] == ["issue", "edit"]]
    assert len(edits) == 1 and edits[0][2] == str(number) and "must not need root" in edits[0][edits[0].index("--body") + 1]
    assert "--add-label" not in edits[0]


def test_a_changed_row_title_is_written_with_the_title(tmp_path: Path, fake_gh) -> None:
    """Issue #40: a title that drifted is drift too — the issue counts as updated and `gh issue edit` writes the new
    title alongside the body (the row's body here is unchanged)."""
    root, fdir = tree(tmp_path, fresh=True)
    log = fake_gh(scenario())
    land.issues(root, fdir)
    made = created_bodies(log)
    number = next(n for n, issue in made.items() if "dk-land:019-open-work-closeout:pre-production:6 -->" in issue["body"])
    path = root / PRE_PRODUCTION
    path.write_text(path.read_text().replace("An IAM identity for Route53 changes", "A dedicated IAM identity for Route53 changes"))
    log = fake_gh(scenario(issues=[list(made.values())]))
    report = land.issues(root, fdir)
    assert len(report["updated"]) == 1 and report["updated"][0]["number"] == number and report["created"] == []
    assert len(report["existing"]) == 10
    edits = [c for c in calls(log) if c[:2] == ["issue", "edit"]]
    assert len(edits) == 1 and edits[0][2] == str(number)
    assert "--title" in edits[0]
    assert edits[0][edits[0].index("--title") + 1] == "pre-launch: A dedicated IAM identity for Route53 changes instead of the account root"


def test_a_row_that_lost_its_link_is_linked_again(tmp_path: Path, fake_gh) -> None:
    """Issue #41: an issue found by its marker whose row lost the link gets the link back, reported under `linked`;
    a second run changes nothing."""
    root, fdir = tree(tmp_path, fresh=True)
    log = fake_gh(scenario())
    land.issues(root, fdir)
    made = created_bodies(log)
    listed = list(made.values())
    row = next(r for r in land.leftovers(land.rows(root, fdir)) if r.source == PRE_PRODUCTION)
    number = next(issue["number"] for issue in listed for m in land.MARKER.finditer(issue["body"]) if m["row"] == row.id)
    path = root / PRE_PRODUCTION
    lines = path.read_text().splitlines(keepends=True)
    lines[row.line - 1] = LINK.sub("", lines[row.line - 1])  # the link is gone from the row
    path.write_text("".join(lines))
    log = fake_gh(scenario(issues=[listed]))
    report = land.issues(root, fdir)
    assert report["linked"] == [f"{row.source}:{row.line}"] and report["created"] == [] and len(report["existing"]) == 11
    assert f"[#{number}](https://github.com/data-kinetic/dk/issues/{number})" in (root / PRE_PRODUCTION).read_text()
    # the second run: the link is back, so nothing is written again
    log = fake_gh(scenario(issues=[listed]))
    again = land.issues(root, fdir)
    assert again["linked"] == [] and len(again["existing"]) == 11
    assert not [c for c in calls(log) if c[:2] in (["issue", "create"], ["issue", "edit"])]


def test_two_errata_files_keep_two_distinct_markers(tmp_path: Path, fake_gh) -> None:
    """Issue #39: two dated errata files for one feature keep two distinct row markers, so their issues never merge."""
    root, fdir = tree(tmp_path, fresh=True)
    (root / "common/errata/open-work-dispositions-2026-11-05.md").write_text(
        f"# Dispositions of 2026-11-05\n\n5 November 2026 · feature `{FEATURE}`\n\n"
        "| # | Item | State | Owner | Evidence | Closes when | Tracked in |\n|---|---|---|---|---|---|---|\n"
        "| 1 | A later row one | person decision | Nick | the later list | Nick confirms | — |\n")
    log = fake_gh(scenario())
    land.issues(root, fdir)
    markers = [m["row"] for issue in created_bodies(log).values() for m in land.MARKER.finditer(issue["body"])]
    assert "errata:open-work-dispositions-2026-11-04:14" in markers
    assert "errata:open-work-dispositions-2026-11-05:1" in markers
    assert len(markers) == len(set(markers)), "two markers never collide"


def test_the_committed_records_adopt_the_hand_made_issues_by_their_links(tmp_path: Path, fake_gh) -> None:
    root, fdir = tree(tmp_path, fresh=False)
    log = fake_gh(scenario(**{"issue view": HAND}))
    report = land.issues(root, fdir)
    assert report["created"] == [] and report["existing"] == []
    assert sorted(u["number"] for u in report["updated"]) == list(range(24, 34)) and all(u["adopted"] for u in report["updated"])
    edits = {int(c[2]): c for c in calls(log) if c[:2] == ["issue", "edit"]}
    assert sorted(edits) == list(range(24, 34))
    twenty_eight = edits[28][edits[28].index("--body") + 1]
    assert twenty_eight.startswith(f"<!-- dk-land:019-open-work-closeout:{eid(14)} -->\n<!-- dk-land:019-open-work-closeout:{eid(15)} -->\n")
    assert f"**{eid(14)}** —" in twenty_eight and f"**{eid(15)}** —" in twenty_eight
    assert "--add-label" not in edits[31], "the row names no phase: the hand label `launch` stays"
    assert "--add-label" not in edits[33], "same for post-launch on #33"
    assert "--add-label" not in edits[32] and HAND_LABELS[32] == "post-launch"  # the row says post-launch, the label agrees
    views = [c[2] for c in calls(log) if c[:2] == ["issue", "view"]]
    assert sorted(views) == sorted(str(n) for n in range(24, 34)), "one read per linked issue"
    # the second run: the edited bodies and titles are what the issues now carry, so everything is existing
    listed = [{**HAND[str(n)], "title": edits[n][edits[n].index("--title") + 1],
               "body": edits[n][edits[n].index("--body") + 1]} for n in range(24, 34)]
    log = fake_gh(scenario(issues=[listed], **{"issue view": HAND}))
    again = land.issues(root, fdir)
    assert again["created"] == [] and again["updated"] == [] and sorted(e["number"] for e in again["existing"]) == list(range(24, 34))
    assert land.summary(again).startswith("10 existing, 0 created")
    assert not [c for c in calls(log) if c[:2] in (["issue", "create"], ["issue", "edit"], ["issue", "view"])]


def test_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path, fake_gh, capsys) -> None:
    root, fdir = tree(tmp_path, fresh=True)
    before = {rel: (root / rel).read_text() for rel in (PRE_PRODUCTION, ERRATA)}
    log = fake_gh(scenario())
    report = land.issues(root, fdir, dry_run=True)
    assert report["dry_run"] and report["created"] == [] and len(report["plan"]) == 11
    assert {item["action"] for item in report["plan"]} == {"create"}
    assert all(item["title"] and item["label"] in land.PHASES and land.FOOTER in item["body"] for item in report["plan"])
    written = [c for c in calls(log) if c[:2] in (["issue", "create"], ["issue", "edit"], ["label", "create"])]
    assert written == []
    assert {rel: (root / rel).read_text() for rel in before} == before
    out = capsys.readouterr().out
    assert "would create: pre-launch: Replace the cluster's `ghcr-pull` Secret" in out


def test_an_unauthenticated_gh_stops_before_any_write(tmp_path: Path, fake_gh) -> None:
    root, fdir = tree(tmp_path, fresh=True)
    log = fake_gh({"auth status": [{"__exit__": 1, "out": ""}]})
    with pytest.raises(land.LandError) as caught:
        land.issues(root, fdir)
    assert "gh is not authenticated" in str(caught.value)
    assert [c[:2] for c in calls(log)] == [["auth", "status"]]


def test_the_command_resolves_the_feature_and_reports(tmp_path: Path, fake_gh, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    import argparse

    root, fdir = tree(tmp_path, fresh=True)
    monkeypatch.chdir(root)
    fake_gh(scenario())
    assert land.cmd_issues(argparse.Namespace(feature="019", dry_run=False)) == 0
    assert "0 existing, 11 created, 0 updated, 5 owned elsewhere" in capsys.readouterr().out
    assert land.cmd_issues(argparse.Namespace(feature="099", dry_run=False)) == 2
