"""US-10 and SC-010 (spec 015 T034): `dkify upgrade` moves an installed pack's dotted
command renders to dashed IDs, on the rc1 project with `cap` installed by 3.0.0rc2.

Black box through the CLI: `upgrade --check` is pure and names every rename, `upgrade`
removes the pristine dotted renders and their rows, keeps and reports an edited one, writes
and records the dashed renders, and a second run changes nothing. [NOLOG]
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()

CMDS = ("setup", "scenarios", "run", "reconcile")
EDITED = ".codex/skills/cap.run/SKILL.md"
AUTO = ".dk/pipelines/auto.yaml"


def _paths(sep: str) -> dict[str, str]:
    """Every render of cap's four commands for claude, codex and goose, by command."""
    out = {}
    for cmd in CMDS:
        cid = f"cap{sep}{cmd}"
        out[f".claude/skills/{cid}/SKILL.md"] = cid
        out[f".codex/skills/{cid}/SKILL.md"] = cid
        out[f".goose/recipes/{cid}.yaml"] = cid
    return out


DOTTED, DASHED = _paths("."), _paths("-")
#: A dotted command ID of any shipped pack, as it could appear in a path, a name or prose.
DOTTED_ID = re.compile(r"(?<![\w.-])(?:cap|cf|ci|connectors|gtm|kw|ops|pitch)\.[a-z]+(?![\w])")


def _dotted_render(rel: str) -> bool:
    """A command render path (skill directory or goose recipe) named by a dotted ID."""
    m = re.match(r"^\.(?:claude|codex)/skills/([^/]+)/|^\.goose/recipes/([^/]+)\.yaml$", rel)
    return bool(m) and "." in (m.group(1) or m.group(2))


def _tree(root: Path) -> str:
    return mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))


def _index(root: Path) -> str:
    listed = subprocess.run(["git", "ls-files", "-s"], cwd=root, check=True,
                            capture_output=True).stdout
    return hashlib.sha256(listed).hexdigest()


def _edit(root: Path) -> str:
    text = (root / EDITED).read_text() + "\nMy own step.\n"
    (root / EDITED).write_text(text)
    return text


def _pipeline_ref(root: Path) -> None:
    """A typed `CommandId` reference to the dotted pack ID (an auto.yaml phase)."""
    path = root / AUTO
    path.write_text(path.read_text() + "  - command: cap.setup\n    on_fail: continue\n")


def _cap_rows(root: Path) -> dict[str, mf.Entry]:
    return {rel: e for rel, e in mf.load(root).entries.items()
            if e.owner == "pack:cap" and e.agent}


def test_check_names_every_dotted_render_and_writes_nothing(rc1_project_with_cap):
    root = rc1_project_with_cap
    before = (_tree(root), _index(root))
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1, result.output
    assert (_tree(root), _index(root)) == before
    assert "would rename:  12" in result.output
    for old in DOTTED:
        new = old.replace("cap.", "cap-")
        assert f"{old} -> {new}" in result.output, old


def test_check_is_nonzero_while_only_the_renames_are_pending(rc1_project_with_cap):
    """The rename alone keeps `--check` red: the pack's own step decides it, not drift
    elsewhere in the rc1 tree."""
    from dkify.scaffold import upgrade_steps as steps

    root = rc1_project_with_cap
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    manifest = mf.load(root)
    # Put one pristine dotted render back, as rc2 wrote it: the only pending change.
    rows = json.loads(subprocess.run(["git", "show", "HEAD:.dk/manifest.json"], cwd=root,
                                     check=True, capture_output=True, text=True).stdout)
    old = ".goose/recipes/cap.setup.yaml"
    blob = subprocess.run(["git", "show", f"HEAD:{old}"], cwd=root, check=True,
                          capture_output=True).stdout
    (root / old).write_bytes(blob)
    manifest.entries[old] = mf.Entry(**{("cls" if k == "class" else k): v
                                        for k, v in rows["entries"][old].items()})
    mf.save(root, manifest, dkify_version=manifest.dkify_version)
    before = (_tree(root), _index(root))
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1, result.output
    assert "would rename:  1" in result.output
    assert f"{old} -> .goose/recipes/cap-setup.yaml" in result.output
    assert (_tree(root), _index(root)) == before
    assert "pack_command_ids" in [s.name for s in steps.UPGRADE_STEPS]


@pytest.mark.parametrize("flags", [[], ["--packs"]], ids=["bare", "packs"])
def test_upgrade_renames_pristine_renders_and_keeps_an_edited_one(rc1_project_with_cap,
                                                                    flags):
    """US-10 scenario 2 and SC-010. A bare upgrade and `--packs` give the same result."""
    root = rc1_project_with_cap
    edited = _edit(root)
    _pipeline_ref(root)
    result = runner.invoke(app, ["upgrade", *flags])
    assert result.exit_code == 0, result.output

    rows = _cap_rows(root)
    # Every pristine dotted render and its row are gone, with its directory.
    for old in DOTTED:
        if old == EDITED:
            continue
        assert not (root / old).exists(), old
        assert old not in rows, old
        if old.endswith("SKILL.md"):
            assert not (root / old).parent.exists(), old
    # Every dashed render exists and is recorded, `cap-run` for codex included.
    for new, cid in DASHED.items():
        assert (root / new).is_file(), new
        assert rows[new].sha256 == mf.sha256_file(root / new), new
        text = (root / new).read_text()
        assert (f'name: "{cid}"' in text) if new.endswith("SKILL.md") else (f"title: {cid}\n" in text)
        assert not DOTTED_ID.findall(text), (new, DOTTED_ID.findall(text))
    # The edited dotted render is kept, keeps its row, and is reported.
    assert (root / EDITED).read_text() == edited
    assert EDITED in rows and rows[EDITED].sha256 != mf.sha256_file(root / EDITED)
    assert f"{EDITED} (edited; the dashed render is .codex/skills/cap-run/SKILL.md)" in result.output
    assert "renamed:  11" in result.output and "kept dotted: 1" in result.output
    # The typed config reference is rewritten and reported.
    phases = yaml.safe_load((root / AUTO).read_text())["phases"]
    assert [p["command"] for p in phases if p["command"].startswith("cap")] == ["cap-setup"]
    assert re.search(r"\.dk/pipelines/auto\.yaml: phases\[\d+\]\.command: 'cap\.setup' -> 'cap-setup'",
                     result.output), result.output
    # SC-010: apart from the kept render, no dotted command ID in the manifest, a render
    # path, the installed pack.yaml or a context block.
    keys = [k for k in mf.load(root).entries if _dotted_render(k) and k != EDITED]
    assert not keys, keys
    renders = [p.relative_to(root).as_posix()
               for d in (".claude/skills", ".codex/skills", ".goose/recipes")
               for p in (root / d).rglob("*") if DOTTED_ID.search(p.name)]
    assert renders == [".codex/skills/cap.run"], renders
    pack = yaml.safe_load((root / ".dk/packs/cap/pack.yaml").read_text())
    assert [c["name"] for c in pack["commands"]] == [f"cap-{c}" for c in CMDS]
    for context in ("AGENTS.md", ".goosehints"):
        text = (root / context).read_text()
        assert "`/cap-run`" in text and not DOTTED_ID.findall(text), context

    # A second upgrade changes nothing, and `--check` reads up to date.
    before = (_tree(root), _index(root))
    again = runner.invoke(app, ["upgrade", *flags])
    assert again.exit_code == 0, again.output
    assert _tree(root) == before[0]
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output
    assert "Up to date." in check.output and "kept dotted: 1" in check.output
    assert _tree(root) == before[0]


def test_bare_and_packs_upgrade_leave_the_same_command_surface(rc1_project_with_cap, tmp_path):
    """The rename is decided per row, so `--packs` changes what else refreshes, never it."""
    import shutil

    root = rc1_project_with_cap
    _edit(root)
    twin = tmp_path.parent / f"{tmp_path.name}-twin"
    shutil.copytree(root, twin, symlinks=True)

    def surface(project: Path, flags: list[str]) -> tuple:
        import os

        cwd = os.getcwd()
        os.chdir(project)
        try:
            result = runner.invoke(app, ["upgrade", *flags])
        finally:
            os.chdir(cwd)
        assert result.exit_code == 0, result.output
        rows = _cap_rows(project)
        lines = [l.strip() for l in result.output.splitlines() if " -> " in l or "(edited;" in l]
        return {k: (e.sha256, e.agent) for k, e in rows.items()}, lines

    try:
        assert surface(root, []) == surface(twin, ["--packs"])
    finally:
        shutil.rmtree(twin, ignore_errors=True)


def test_a_dotted_ledger_row_is_untouched_and_found_by_both_ids(rc1_project_with_cap):
    from dkify.ledger import Ledger, Run, utc_now
    from dkify.store.db import open_store

    root = rc1_project_with_cap
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    Ledger(root).save(Run("old", "cap.setup", outcome="done", ended_at=utc_now()), export=False)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    def ids(command):
        result = runner.invoke(app, ["runs", "list", "--command", command, "--json"])
        assert result.exit_code == 0, result.output
        return [(row["run_id"], row["command"]) for row in json.loads(result.stdout)]

    assert ids("cap.setup") == ids("cap-setup") == [("old", "cap.setup")]
    with open_store(root) as con:
        stored = con.execute("SELECT command FROM runs WHERE run_id = 'old'").fetchone()[0]
    assert stored == "cap.setup"


def test_adopt_never_records_a_hand_made_file_at_a_dashed_render(rc1_project_with_cap):
    """No dkify wrote a dashed pack render before the manifest, so `--adopt` cannot
    label one as dkify's; it stays untracked and gets its own advice."""
    root = rc1_project_with_cap
    rel = ".claude/skills/cap-setup/SKILL.md"
    (root / rel).parent.mkdir(parents=True)
    (root / rel).write_text("mine\n")
    adopt = runner.invoke(app, ["upgrade", "--adopt"])
    assert adopt.exit_code == 0, adopt.output
    assert rel not in mf.load(root).entries
    assert f"{rel}: a file dkify did not write sits where pack:cap renders" in adopt.output
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1
    assert f"{rel}: a file dkify did not write sits where pack:cap renders" in check.output
    assert (root / rel).read_text() == "mine\n"
