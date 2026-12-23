"""`dkify intent sweep` on the 2026-11-04 folder in miniature (`fixtures/intents-sweep/`): every intent's state derived from
the tree and the refs, only `status:` and `updated:` rewritten, every change reported with its evidence (FR-001–FR-004,
FR-010, SC-001; research R1, R6). The fixture's shape is proved here too, so the sweep tests fail for the sweep's reasons."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dkify import intent, stage, tasks

FIXTURE = Path(__file__).parent / "fixtures" / "intents-sweep"
ONREF_BRANCH = "023-intent-lifecycle"

# The intent's Current state table (2026-11-04 at 89f6fb3): id → the state the evidence proves.
EXPECTED = {
    "001": "in-progress",   # 162/180, two held rows, stages 4–5 open
    "002": "complete",      # no feature; set by a person (roadmap Phase 0): kept, never derived
    "003": "complete",      # 14/14 on the default branch
    "004": "complete",      # 26/26
    "005": "in-progress",   # feature 006-replay-under-six: T001 open, T011 held
    "006": "complete",      # feature 007-publish-verdict 38/38
    "017": "ready",         # no feature, shape clean
    "018": "ready",
    "019": "complete",      # 14/14
    "020": "ready",
    "021": "ready",         # no feature on that day
    "022": "ready",
    "023": "in-progress",   # feature folder on an unmerged ref only
}
BEFORE = {"001": "ready", "002": "complete", "003": "draft", "004": "draft", "005": "draft", "006": "draft", "017": "draft",
          "018": "draft", "019": "draft", "020": "draft", "021": "draft", "022": "draft", "023": "draft"}


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if out.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def build(tmp_path: Path, *, unmerged: tuple[str, ...] = ()) -> Path:
    """The fixture as a git repository: `main` is the fake default branch and holds the merged folders; the 023 folder is
    committed on a branch of its own; each name in `unmerged` is moved off `main` onto a branch of that name (a feature
    whose PR is not merged)."""
    root = tmp_path / "project"
    shutil.copytree(FIXTURE / "tree", root)
    aside = tmp_path / "aside"
    for name in unmerged:
        shutil.move(root / ".dk" / "specs" / name, aside / name)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "gc.auto", "0")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "the tree of 2026-11-04")
    git(root, "checkout", "-q", "-b", ONREF_BRANCH)
    shutil.copytree(FIXTURE / "onref" / ONREF_BRANCH, root / ".dk" / "specs" / ONREF_BRANCH)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "docs(023-intent-lifecycle): spec, plan and tasks")
    git(root, "checkout", "-q", "main")
    for name in unmerged:
        git(root, "checkout", "-q", "-b", name)
        shutil.copytree(aside / name, root / ".dk" / "specs" / name)
        git(root, "add", "-A")
        git(root, "commit", "-qm", f"{name}: every task")
        git(root, "checkout", "-q", "main")
    assert not (root / ".dk" / "specs" / ONREF_BRANCH).exists(), "the on-ref folder is not in the main checkout"
    return root


def intents(root: Path) -> dict[str, Path]:
    return {p.name[:3]: p for p in sorted((root / ".dk" / "intents").glob("0*.md"))}


def snapshot(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and ".git" not in p.parts}


def sweep_module():
    from dkify import intent_sweep  # T001 landed these red (importorskip until T002); T002 landed the module

    return intent_sweep


def by_id(report) -> dict[str, object]:
    return {s.id: s for s in report.states}


# ----------------------------------------------------------------------------- the fixture itself


def test_the_fixture_is_the_folder_of_2026_11_04_in_miniature(tmp_path: Path) -> None:
    root = build(tmp_path)
    files = intents(root)
    assert sorted(files) == sorted(EXPECTED), "thirteen intent files"
    for iid, path in files.items():
        doc = intent.Document(path)
        assert doc.meta["status"] == BEFORE[iid], iid
        if iid != "001":
            assert intent.first_violation(doc) is None, f"{iid} is shape-clean, as the table's `ready` rows need"
    assert intent.Document(files["021"]).meta["features"] == []
    assert intent.Document(files["023"]).meta["features"] == [ONREF_BRANCH]
    t = tasks.parse(root / ".dk" / "specs" / "001-governed-coding-delivery" / "tasks.md")
    rows = t.rows
    assert len(rows) == 180 and sum(r.done for r in rows) == 162 and sorted(r.id for r in rows if r.held) == ["T067", "T159"]
    six = tasks.parse(root / ".dk" / "specs" / "006-replay-under-six" / "tasks.md").rows
    assert [r.id for r in six if not r.done and not r.held] == ["T001"] and [r.id for r in six if r.held] == ["T011"]
    assert "needs 10 PRs" in next(r.raw for r in six if r.id == "T011")
    st = stage.load(root / ".dk" / "specs" / "001-governed-coding-delivery")
    assert st is not None and st.pipeline_state == "in-progress" and st.pointer == 4
    assert [s.glyph for s in st.stages] == ["✅", "✅", "✅", "⏳", "⏳", "⛔", "⛔"] and st.next_action_last
    assert st.stage(6).deferred == {"T067": "operator-sign-off"}
    for name in ("003-dkify-320-clean-break", "004-dkify-intent", "007-publish-verdict"):
        assert stage.load(root / ".dk" / "specs" / name).pipeline_state == "done", name
    blockers = (root / ".dk" / "specs" / "001-governed-coding-delivery" / "memory" / "blockers.md").read_text()
    assert "**Status**: Active" in blockers and "T159-B001" in blockers
    assert git(root, "ls-tree", "--name-only", f"{ONREF_BRANCH}:.dk/specs") == ONREF_BRANCH or \
        ONREF_BRANCH in git(root, "ls-tree", "--name-only", f"{ONREF_BRANCH}:.dk/specs").split()
    assert (root / "_attic" / "roadmap.md").exists() and (root / "common" / "parked-items.md").exists()


# ----------------------------------------------------------------------------- the sweep


def test_a_dry_run_lists_the_thirteen_states_and_changes_no_file(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    before = snapshot(root)
    report = sweep.sweep(root, dry_run=True)
    assert report.dry_run is True
    assert {s.id: s.derived for s in report.states} == EXPECTED
    assert {s.id: s.status for s in report.states} == BEFORE
    assert snapshot(root) == before, "a dry run writes nothing"
    changed = sorted(s.id for s in report.changes)
    assert changed == sorted(i for i in EXPECTED if EXPECTED[i] != BEFORE[i]) and "002" not in changed
    for s in report.states:
        assert s.evidence, f"{s.id} carries its evidence"


def test_the_sweep_rewrites_only_status_and_updated(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    before = {iid: p.read_text().splitlines() for iid, p in intents(root).items()}
    report = sweep.sweep(root, dry_run=False)
    assert report.dry_run is False and len(report.changes) == 12
    for iid, path in intents(root).items():
        after = path.read_text().splitlines()
        assert len(after) == len(before[iid]), iid
        diff = [(a, b) for a, b in zip(before[iid], after) if a != b]
        if EXPECTED[iid] == BEFORE[iid]:
            assert diff == [], f"{iid} unchanged"
            continue
        keys = sorted(b.split(":")[0] for _, b in diff)
        assert keys in (["status", "updated"], ["status"]), f"{iid}: only the two frontmatter lines move, got {diff}"
        # an intent already touched today keeps its `updated:` byte-equal; every other one moves to today
        meta = intent.Document(path).meta
        assert meta["status"] == EXPECTED[iid] and meta["updated"] == intent.today()
    assert {s.id: s.derived for s in sweep.sweep(root, dry_run=True).states} == EXPECTED
    assert sweep.sweep(root, dry_run=True).changes == [], "the second run finds nothing to change"


def test_a_feature_whose_pr_is_not_merged_keeps_its_intent_in_progress(tmp_path: Path) -> None:
    """Every row ticked is not enough: `complete` needs the folder's last commit on the default branch."""
    sweep = sweep_module()
    root = build(tmp_path, unmerged=("019-open-work-closeout",))
    state = by_id(sweep.sweep(root, dry_run=True))["019"]
    assert state.derived == "in-progress" and state.ref == "019-open-work-closeout"
    text = " ".join(state.evidence)
    assert "019-open-work-closeout" in text and "not merged" in text and "14/14" in text


def test_a_feature_on_a_ref_only_is_read_from_the_ref_as_the_allocator_reads(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    state = by_id(sweep.sweep(root, dry_run=True))["023"]
    assert state.derived == "in-progress" and state.feature == ONREF_BRANCH and state.ref == ONREF_BRANCH
    assert "0/9" in " ".join(state.evidence)


def test_a_stale_local_branch_never_shadows_the_newer_remote_ref(tmp_path: Path) -> None:
    """#76: a local branch and its `origin/<name>` can both hold the folder; the newer commit wins.
    A stale local branch (an ancestor of the remote's tip) must not make the sweep read its older
    `tasks.md` and derive a state the refs no longer prove."""
    sweep = sweep_module()
    root = build(tmp_path)
    stale = git(root, "rev-parse", ONREF_BRANCH)
    git(root, "checkout", "-q", "-b", "newer", ONREF_BRANCH)
    tasks_md = root / ".dk" / "specs" / ONREF_BRANCH / "tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("- [ ]", "- [x]"), encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "023: every task on the newer commit")
    fresh = git(root, "rev-parse", "HEAD")
    git(root, "update-ref", f"refs/remotes/origin/{ONREF_BRANCH}", fresh)
    git(root, "checkout", "-q", "main")
    git(root, "branch", "-qD", "newer")
    assert git(root, "rev-parse", ONREF_BRANCH) == stale, "the local branch stays stale"
    assert git(root, "rev-parse", f"origin/{ONREF_BRANCH}") == fresh
    state = by_id(sweep.sweep(root, dry_run=True))["023"]
    assert state.ref == f"origin/{ONREF_BRANCH}", "the newer ref is read, not the stale branch"
    evidence = " ".join(state.evidence)
    assert "9/9" in evidence and "0/9" not in evidence
    assert state.derived == "in-progress", "unmerged on the default branch, so still in-progress"


def test_a_feature_numbered_unlike_its_intent_is_reported_and_never_renamed(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    folders = sorted(p.name for p in (root / ".dk" / "specs").iterdir())
    report = sweep.sweep(root, dry_run=False)
    assert any("005" in line and "006-replay-under-six" in line for line in report.numbering)
    assert any("006" in line and "007-publish-verdict" in line for line in report.numbering)
    assert len(report.numbering) == 2
    assert sorted(p.name for p in (root / ".dk" / "specs").iterdir()) == folders
    assert sorted(intents(root)) == sorted(EXPECTED)


def test_a_listed_feature_on_no_ref_is_reported_missing_and_the_status_stays(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    path = intents(root)["017"]
    path.write_text(path.read_text().replace("features: []", 'features: ["017-nothing-here"]', 1))
    report = sweep.sweep(root, dry_run=False)
    assert any("017-nothing-here" in line for line in report.missing)
    state = by_id(report)["017"]
    assert state.derived == "draft" and state.changed is False and intent.Document(path).meta["status"] == "draft"


def test_deferred_and_superseded_are_a_persons_and_stay(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    files = intents(root)
    intent.set_status(intent.Document(files["020"]), "deferred")
    intent.set_status(intent.Document(files["022"]), "superseded")
    report = sweep.sweep(root, dry_run=False)
    states = by_id(report)
    assert states["020"].derived == "deferred" and states["022"].derived == "superseded"
    assert states["020"].changed is False and states["022"].changed is False
    assert intent.Document(files["020"]).meta["status"] == "deferred"
    assert intent.Document(files["022"]).meta["status"] == "superseded"


def test_a_shape_violation_keeps_draft_and_names_it(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    path = intents(root)["018"]
    path.write_text(path.read_text().replace('appetite: "three stages"', 'appetite: "whenever"', 1))
    expected = intent.first_violation(intent.Document(path))
    assert expected is not None, "the planted edit is a violation"
    state = by_id(sweep.sweep(root, dry_run=False))["018"]
    assert state.derived == "draft" and state.changed is False and state.violation == expected.message
    assert expected.message in " ".join(state.evidence)


def test_an_intent_already_at_its_derived_state_is_reported_unchanged(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    intent.set_status(intent.Document(intents(root)["003"]), "complete")
    report = sweep.sweep(root, dry_run=True)
    state = by_id(report)["003"]
    assert state.status == "complete" and state.derived == "complete" and state.changed is False
    assert "003" not in {s.id for s in report.changes}


def test_the_sweep_reads_git_and_the_tree_only_with_no_gh_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    for tool in ("git",):
        found = shutil.which(tool)
        assert found, tool
        (binaries / tool).symlink_to(found)
    monkeypatch.setenv("PATH", str(binaries))
    assert shutil.which("gh") is None
    assert {s.id: s.derived for s in sweep.sweep(root, dry_run=True).states} == EXPECTED


def test_the_command_exits_one_while_something_would_change_and_zero_after(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    sweep_module()
    from dkify import cli

    root = build(tmp_path)
    monkeypatch.chdir(root)
    assert cli.main(["--json", "intent", "sweep", "--dry-run"]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert out and out[-1].startswith("{") and '"dry_run": true' in out[-1]
    assert cli.main(["--json", "intent", "sweep"]) == 1
    capsys.readouterr()
    assert cli.main(["--json", "intent", "sweep", "--dry-run"]) == 0
    assert intent.Document(intents(root)["003"]).meta["status"] == "complete"



def test_a_blocked_row_or_a_reasonless_held_row_is_open_work(tmp_path: Path) -> None:
    """FR-001 (T011, judge finding on T002): only a ticked row or a ⏸ deferred row with a reason counts; ⛔ is open."""
    sweep = sweep_module()
    root = build(tmp_path)
    nineteen = root / ".dk" / "specs" / "019-open-work-closeout" / "tasks.md"
    nineteen.write_text(nineteen.read_text().replace("- [x] T014 ", "- [ ] ⛔ T014 (blocked — waits on the GHCR credential) ", 1))
    three = root / ".dk" / "specs" / "003-dkify-320-clean-break" / "tasks.md"
    three.write_text(three.read_text().replace("- [x] T014 ", "- [ ] ⏸ T014 ", 1))   # held, no reason at all
    states = by_id(sweep.sweep(root, dry_run=True))
    assert states["019"].derived == "in-progress" and "1 open" in " ".join(states["019"].evidence)
    assert states["003"].derived == "in-progress" and "without a reason" in " ".join(states["003"].evidence)
    assert states["004"].derived == "complete", "the control: a feature with every row ticked still completes"


def test_a_held_note_with_a_parenthesis_is_read_whole(tmp_path: Path) -> None:
    sweep = sweep_module()
    root = build(tmp_path)
    six = root / ".dk" / "specs" / "006-replay-under-six" / "tasks.md"
    six.write_text(six.read_text().replace("(deferred — dependent-task: needs 10 PRs after the landing)",
                                           "(deferred — dependent-task: needs 10 PRs after the landing (PRs #19–#34 exist))", 1))
    state = by_id(sweep.sweep(root, dry_run=True))["005"]
    assert state.features[0].held_reasons["T011"] == "dependent-task: needs 10 PRs after the landing (PRs #19–#34 exist)"



def test_an_intent_file_not_yet_committed_is_skipped_not_swept(tmp_path: Path) -> None:
    """Found in the first real run (T008): another session's new intent sat untracked in the checkout; a file a person
    is still writing is not the sweep's to edit. It is listed, not swept, and the committed ones are unaffected."""
    sweep = sweep_module()
    root = build(tmp_path)
    draft = root / ".dk" / "intents" / "025-being-written.md"
    draft.write_text(intents(root)["021"].read_text().replace('id: "021"', 'id: "025"', 1))
    report = sweep.sweep(root, dry_run=False)
    assert "025" not in {s.id for s in report.states}
    assert any("025-being-written.md" in line and "not committed" in line for line in report.skipped)
    assert 'status: "draft"' in draft.read_text(), "untouched"
    assert {s.id: s.derived for s in report.states} == EXPECTED


# ----------------------------------------------------------------------------- the roadmap's mapping lines (042)


MAPPING = ("\nReserved rows that now have a real intent, recorded so the numbers never appear to align by accident:\n"
           "`008-factory-core` → `036-factory-core`, `009-factory-delivery` → `037-factory-delivery`,\n"
           "`010-retire-the-runner` → `038-retire-the-runner`. The reserved rows stay; the intents carry the work.\n")


def _present(root: Path, *extra: str) -> set[str]:
    """The numbers a sweep of this tree proves, plus whatever the test is pretending exists."""
    report = sweep_module().sweep(root, dry_run=True)
    return {s.id for s in report.states} | set(extra)


def test_a_mapping_line_hands_its_row_to_the_intent_that_carries_it(tmp_path: Path) -> None:
    root = build(tmp_path)
    roadmap = root / "_attic" / "roadmap.md"
    roadmap.write_text(roadmap.read_text(encoding="utf-8") + MAPPING, encoding="utf-8")
    module = sweep_module()

    assert module.mapping_lines(root) == {"008": "036", "009": "037", "010": "038"}

    present = _present(root, "036", "037", "038")
    assert "008" not in [r["id"] for r in module.reserved(root, present)], "a mapped row is not reserved"
    assert [r["id"] for r in module.reserved(root, present)] == ["007", "011", "012", "013", "014", "015", "016"]
    handed = module.mapped_rows(root, present)
    assert [(r["id"], r["intent"], r["slug"]) for r in handed] == [
        ("008", "036", "008-factory-core"),
        ("009", "037", "009-factory-delivery"),
        ("010", "038", "010-retire-the-runner"),
    ]
    assert handed[0]["appetite"] == "three stages", "the mapped row keeps its roadmap cells"


def test_without_a_mapping_every_row_is_reserved(tmp_path: Path) -> None:
    root = build(tmp_path)
    module = sweep_module()

    assert module.mapping_lines(root) == {}
    assert "008" in [r["id"] for r in module.reserved(root, _present(root))]
    assert module.mapped_rows(root, _present(root)) == []


def test_a_mapping_to_an_intent_with_no_file_leaves_its_row_reserved(tmp_path: Path) -> None:
    root = build(tmp_path)
    roadmap = root / "_attic" / "roadmap.md"
    roadmap.write_text(roadmap.read_text(encoding="utf-8") + MAPPING, encoding="utf-8")
    module = sweep_module()

    present = _present(root)                     # 036/037/038 have no file in the fixture
    assert "008" in [r["id"] for r in module.reserved(root, present)]
    assert module.mapped_rows(root, present) == [], "a mapping to nothing is not work someone is doing"


def test_a_line_that_is_not_a_mapping_is_ignored(tmp_path: Path) -> None:
    root = build(tmp_path)
    roadmap = root / "_attic" / "roadmap.md"
    roadmap.write_text(
        roadmap.read_text(encoding="utf-8")
        + "\nSee `008-factory-core` for 036-factory-core; also `009` → `037` is not the shape.\n",
        encoding="utf-8",
    )

    assert sweep_module().mapping_lines(root) == {}, "an equal-looking pair without both backticked slugs is not a mapping"
    assert "008" in [r["id"] for r in sweep_module().reserved(root, _present(root, "036"))]


def test_the_roadmap_may_live_in_the_plan_folder(tmp_path: Path) -> None:
    """#1007: a repo that folded its archive into common/plan kept its reservations but lost the board's source."""
    (tmp_path / "common" / "plan").mkdir(parents=True)
    (tmp_path / "common" / "plan" / "roadmap.md").write_text(
        "| `006-plugin-plane` | the plugin index | one stage | ships | — |\n", encoding="utf-8")
    module = sweep_module()

    assert module.roadmap_path(tmp_path) == tmp_path / "common" / "plan" / "roadmap.md"
    assert [r["slug"] for r in module.reserved(tmp_path, set())] == ["006-plugin-plane"]


def test_a_roadmap_row_may_put_the_number_in_its_own_cell(tmp_path: Path) -> None:
    """#993: `| 006 | `plugin-plane` |` never matched, so `intent status` reported no reserved row."""
    (tmp_path / "_attic").mkdir()
    (tmp_path / "_attic" / "roadmap.md").write_text(
        "| 006 | `plugin-plane` | the plugin index | one stage | ships | — |\n", encoding="utf-8")

    [row] = sweep_module().roadmap_rows(tmp_path)
    assert (row["id"], row["slug"], row["appetite"]) == ("006", "006-plugin-plane", "one stage")


def test_an_explicit_roadmap_setting_beats_the_candidates(tmp_path: Path) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('[intents]\nroadmap = "plan/road.md"\n', encoding="utf-8")
    (tmp_path / "plan").mkdir()
    (tmp_path / "plan" / "road.md").write_text("| `007-thing` | serves | one pr | done | — |\n", encoding="utf-8")
    (tmp_path / "_attic").mkdir()
    (tmp_path / "_attic" / "roadmap.md").write_text("| `008-other` | serves | one pr | done | — |\n", encoding="utf-8")

    assert [r["id"] for r in sweep_module().roadmap_rows(tmp_path)] == ["007"]


def test_a_named_roadmap_that_is_missing_is_not_replaced_by_a_guess(tmp_path: Path) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('[intents]\nroadmap = "plan/gone.md"\n', encoding="utf-8")
    (tmp_path / "_attic").mkdir()
    (tmp_path / "_attic" / "roadmap.md").write_text("| `008-other` | serves | one pr | done | — |\n", encoding="utf-8")

    assert sweep_module().roadmap_path(tmp_path) is None and sweep_module().roadmap_rows(tmp_path) == []


def _board_data(reserved: list[dict], mapped: list[dict]) -> dict:
    return {"schema": "dk.intent-board.v1", "swept": {"date": "2026-11-07", "sha": "abc"}, "default_branch": "main",
            "intents": [], "reserved": reserved, "mapped": mapped, "blockers": [], "parked": [], "drift": [], "path": [],
            "next": None, "sources": [".dk/intents", "_attic/roadmap.md"]}


def test_the_board_renders_a_mapped_row_once_naming_its_intent(tmp_path: Path) -> None:
    module = sweep_module()
    data = _board_data(
        [{"id": "007", "slug": "007-alchemy-promotes-staging", "serves": "", "appetite": "three stages", "depends_on": "006"}],
        [{"id": "008", "slug": "008-factory-core", "serves": "", "appetite": "three stages", "depends_on": "004", "intent": "036"}],
    )

    section = module.render_board(data).split("## Reserved", 1)[1].split("\n##", 1)[0]

    assert "Numbers held by `_attic/roadmap.md` rows with no intent file yet:" in section
    assert "- `007-alchemy-promotes-staging` — three stages; depends on 006" in section
    assert "Reserved rows a mapping hands to the intent that carries them:" in section
    assert "- `008-factory-core` → intent `036`" in section
    assert section.count("008-factory-core") == 1, "a mapped row is named once"
    assert module.render_board(data) == module.render_board(data), "the render is deterministic"


def test_a_section_with_only_mapped_rows_is_not_reported_empty(tmp_path: Path) -> None:
    module = sweep_module()
    data = _board_data([], [{"id": "010", "slug": "010-retire-the-runner", "serves": "", "appetite": "one stage",
                             "depends_on": "009", "intent": "038"}])

    section = module.render_board(data).split("## Reserved", 1)[1].split("\n##", 1)[0]

    assert "None: every roadmap row has its file." not in section
    assert "- `010-retire-the-runner` → intent `038`" in section
