"""DKOSPLAT-64 (3.5 port), black box: the context block is never lost or de-linked silently."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import agents_block, snapshot

EDIT = "\nHAND EDIT inside the block\n"
# dkify 3.x opened its block with another start marker and closed it with the same end marker.
OLD_3X = ("<!-- dk:generated:begin — edited by dkify; your notes outside this block are preserved -->\n"
          "# dkify\n\nold 3.x block\n<!-- dk:generated:end -->")
HEAD, TAIL = "# Team rules\n\nOurs.\n\n", "\n\n## Deploy\n\nAlso ours.\n"
START, END = "<!-- dk:generated:start -->", "<!-- dk:generated:end -->"


def _edit_block(repo) -> None:
    text = (repo / "AGENTS.md").read_text()
    (repo / "AGENTS.md").write_text(text.replace("<!-- dk:generated:end -->", EDIT + "<!-- dk:generated:end -->"))


def test_a_hand_edited_block_is_kept_with_a_warning(dk, make_repo):
    """Planted violation: on 3eb8210 `sync` rewrote the block and the edit vanished without a word."""
    repo = make_repo("python")
    dk.init(repo)
    quiet = dk.ok("sync", cwd=repo)
    assert "edited by hand" not in quiet.stderr  # an unedited block never warns
    _edit_block(repo)
    kept = dk.ok("sync", cwd=repo)
    assert "HAND EDIT" in agents_block(repo) and "edited by hand; kept" in kept.stderr
    assert ".dk/overrides/templates/agents-block.md" in kept.stderr
    forced = dk.ok("sync", "--force", cwd=repo)
    assert "HAND EDIT" not in agents_block(repo), forced.stderr
    backups = list((repo / ".dk" / "runs" / "backup").rglob("AGENTS.md"))
    assert backups and "HAND EDIT" in backups[0].read_text()
    assert "edited by hand" not in dk.ok("sync", cwd=repo).stderr


def test_a_symlinked_context_file_is_never_replaced(dk, make_repo):
    """Planted violation: on 3eb8210 `sync` replaced the link with a regular file."""
    repo = make_repo("python")
    (repo / "docs").mkdir()
    target = repo / "docs" / "AGENTS.shared.md"
    target.write_text("# Shared rules\n")
    (repo / "AGENTS.md").symlink_to("docs/AGENTS.shared.md")
    res = dk.init(repo)
    assert (repo / "AGENTS.md").is_symlink() and target.read_text() == "# Shared rules\n"
    assert "AGENTS.md is a symlink to docs/AGENTS.shared.md" in res.stderr


def test_the_block_hash_is_recorded(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    record = json.loads((repo / ".dk" / ".sync.json").read_text())
    assert set(record["blocks"]) == {"AGENTS.md"} and len(record["blocks"]["AGENTS.md"]) == 64


def test_an_unwired_hook_the_block_claims_is_reported(dk, make_repo):
    """The block claims each agent's plan-gate hook. 3.5 already reports a missing one through the
    render-drift check (`agent surfaces are out of date`), so no second claims check is added; this
    pins that behaviour (green on 3eb8210 too, a regression guard rather than a planted violation)."""
    repo = make_repo("python")
    dk.init(repo, agents="claude,codex")
    assert "agent surfaces are out of date" not in dk("doctor", cwd=repo).stdout
    settings = repo / ".claude" / "settings.local.json"
    data = json.loads(settings.read_text())
    data["hooks"].pop("PreToolUse")
    settings.write_text(json.dumps(data))
    assert "agent surfaces are out of date" in dk("doctor", cwd=repo).stdout


def test_doctor_names_missing_skills_and_hooks_and_an_unregistered_project(dk, make_repo):
    """dkify-v3's .claude/ was emptied (no skills, agents or hooks, no .sync.json) and the repo was not in
    projects.txt: doctor said only "agent surfaces are out of date", and sync-all never came back to it."""
    import shutil

    repo = make_repo("python")
    temp_ok = {"DKIFY_REGISTER_TEMP": "1"}  # a temp repo is never registered otherwise
    dk.setup()
    dk.ok("init", "--agents", "claude", cwd=repo, env=temp_ok)
    skill_count = len(list((repo / ".claude" / "skills").glob("*/SKILL.md")))
    assert skill_count > 0
    out = dk("doctor", cwd=repo, env=temp_ok).stdout
    assert "missing" not in out and "projects.txt" not in out
    shutil.rmtree(repo / ".claude")
    (repo / ".dk" / ".sync.json").unlink()
    (dk.home / "projects.txt").write_text("")
    out = dk("doctor", cwd=repo, env=temp_ok).stdout
    assert (f"dkify renders for the agents are missing ({skill_count} skill(s); "
            "the hooks in .claude/settings.local.json") in out
    assert "not in ~/.dk/projects.txt" in out
    dk.ok("sync", cwd=repo, env=temp_ok)
    out = dk("doctor", cwd=repo, env=temp_ok).stdout
    assert "missing" not in out and "projects.txt" not in out


def test_check_sees_drift_in_committed_renders_when_the_rest_are_gitignored(dk, make_repo):
    """#760: commit_renders = false skipped the whole sync leg, yet .codex/hooks.json is always committed: CI never
    saw its drift. Now only the gitignored renders (absent on a CI checkout) go unchecked."""
    import shutil

    from conftest import git

    repo = make_repo("python")
    dk.init(repo, agents="claude,codex")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "dkify")
    for rel in (".claude", ".agents", ".codex/agents", ".codex/rules", ".dk/.sync.json"):  # what a CI checkout lacks
        shutil.rmtree(repo / rel) if (repo / rel).is_dir() else (repo / rel).unlink()
    leg = lambda: next(l for l in dk("--json", "check", cwd=repo).result()["legs"] if l["leg"] == "sync")
    assert leg()["status"] == "PASS"
    hooks = repo / ".codex" / "hooks.json"
    hooks.write_text(hooks.read_text().replace("plan-gate", "plan-gat"))
    assert leg()["status"] == "FAIL" and ".codex/hooks.json" in leg()["detail"]


def test_doctor_reports_a_symlinked_context_file(dk, make_repo):
    """Planted violation: on 3eb8210 doctor said nothing about a linked AGENTS.md sync cannot update."""
    repo = make_repo("python")
    (repo / "docs").mkdir()
    (repo / "docs" / "AGENTS.shared.md").write_text("# Shared\n")
    (repo / "AGENTS.md").symlink_to("docs/AGENTS.shared.md")
    dk.init(repo)
    assert "AGENTS.md or CLAUDE.md is a symlink" in dk("doctor", cwd=repo).stdout


def test_a_record_from_before_block_hashes_backs_up_a_hand_edit(dk, make_repo):
    """Review of #512: a project synced before this change has no `blocks` hash, so nothing proves its
    block unedited. The first sync backs the file up and says so instead of overwriting in silence."""
    repo = make_repo("python")
    dk.init(repo)
    record = repo / ".dk" / ".sync.json"
    doc = json.loads(record.read_text())
    doc.pop("blocks")
    record.write_text(json.dumps(doc))
    _edit_block(repo)
    res = dk.ok("sync", cwd=repo)
    backups = list((repo / ".dk" / "runs" / "backup").rglob("AGENTS.md"))
    assert backups and "HAND EDIT" in backups[0].read_text(), res.stderr
    assert "backed up to" in res.stderr


def _hand_made(dk, make_repo, files: dict[str, str]) -> Path:
    """A 3.5 project nobody ran `init` in: someone wrote .dk/config.toml by hand, and 3.x's leftovers stayed."""
    repo = make_repo("python")
    dk.setup()
    for rel, body in {".dk/config.toml": 'agents = ["claude"]\n', **files}.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(body)
    return repo


def test_a_3x_block_is_replaced_in_place(dk, make_repo):
    """Planted violation: on 5f46d03d `sync` died here with IndexError('list index out of range')."""
    repo = _hand_made(dk, make_repo, {"AGENTS.md": HEAD + OLD_3X + TAIL})
    res = dk.ok("sync", cwd=repo)
    text = (repo / "AGENTS.md").read_text()
    assert text.startswith(HEAD + START + "\n") and text.endswith(END + TAIL)  # outside the block: byte for byte
    assert "dk:generated:begin" not in text and "old 3.x block" not in text and text.count(START) == 1
    backups = list((repo / ".dk" / "runs" / "backup").rglob("AGENTS.md"))
    assert backups and backups[0].read_text() == HEAD + OLD_3X + TAIL, res.stderr
    assert "AGENTS.md: its dkify 3.x block" in res.stderr and "backed up to" in res.stderr
    assert dk.ok("sync", cwd=repo).stderr == ""  # the next sync has nothing to say
    dk.ok("sync", "--check", cwd=repo)


def test_sync_check_on_a_3x_block_writes_nothing(dk, make_repo):
    repo = _hand_made(dk, make_repo, {"AGENTS.md": HEAD + OLD_3X + TAIL})
    before = snapshot(repo)
    res = dk("--json", "sync", "--check", cwd=repo)
    assert res.returncode == 1 and res.result()["changed"] > 0, res.stdout  # drift, reported as drift
    assert snapshot(repo) == before and not (repo / ".dk" / "runs" / "backup").exists()


def test_a_symlinked_context_file_with_a_3x_block_is_never_written_through(dk, make_repo):
    """#430 still holds when the link's target carries a 3.x block."""
    repo = _hand_made(dk, make_repo, {"docs/AGENTS.shared.md": HEAD + OLD_3X + TAIL})
    (repo / "AGENTS.md").symlink_to("docs/AGENTS.shared.md")
    res = dk.ok("sync", cwd=repo)
    assert (repo / "AGENTS.md").is_symlink() and (repo / "docs" / "AGENTS.shared.md").read_text() == HEAD + OLD_3X + TAIL
    assert "AGENTS.md is a symlink to docs/AGENTS.shared.md" in res.stderr
    assert not (repo / ".dk" / "runs" / "backup").exists()  # nothing was replaced, so nothing claims a backup


def test_a_3x_block_beside_a_3_5_block_just_leaves(dk, make_repo):
    """A machine whose global dkify stayed 3.0 re-adds its block after a 3.5 sync: the file then has both."""
    repo = make_repo("python")
    dk.init(repo)
    rendered = (repo / "AGENTS.md").read_text()
    (repo / "AGENTS.md").write_text(rendered + "\n" + OLD_3X + TAIL)
    res = dk.ok("sync", cwd=repo)
    assert (repo / "AGENTS.md").read_text() == rendered + "\n" + TAIL
    assert "edited by hand" not in res.stderr and "AGENTS.md: its dkify 3.x block" in res.stderr


def test_a_3x_block_in_claude_md_leaves_and_the_import_stays(dk, make_repo):
    """3.5 renders no block in CLAUDE.md, only the `@AGENTS.md` import: 3.x's pointer block goes, the notes stay."""
    pointer = OLD_3X.replace("# dkify\n\nold 3.x block", "@AGENTS.md\n\nold 3.x pointer")
    repo = _hand_made(dk, make_repo, {"CLAUDE.md": "# Claude notes\n\n" + pointer + "\n\nPrefer small diffs.\n"})
    dk.ok("sync", cwd=repo)
    assert (repo / "CLAUDE.md").read_text() == "@AGENTS.md\n\n# Claude notes\n\n\n\nPrefer small diffs.\n"
    backups = list((repo / ".dk" / "runs" / "backup").rglob("CLAUDE.md"))
    assert backups and "old 3.x pointer" in backups[0].read_text()


def test_routine_lines_are_pointers_and_other_lines_stay_verbatim(dk, make_repo):
    """Each routine skill costs one capped pointer line in the 8 KiB block; every other line stays verbatim."""
    repo = make_repo("uv-workspace")
    dk.init(repo)
    block = agents_block(repo)
    commands = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
    shipped = sorted(p.stem for p in commands.glob("dk-routine-*.md"))
    routine = [line for line in block.splitlines() if line.startswith("- `/dk-routine-")]
    assert len(routine) == len(shipped) == len({line.split("`")[1] for line in routine})
    assert {line.split("`")[1] for line in routine} == {f"/{name}" for name in shipped}
    assert max(len(line.encode()) for line in routine) <= 105
    assert "Routine (twice weekly)" in next(line for line in routine if "dk-routine-closeout" in line)
    specify = next(line for line in block.splitlines() if line.startswith("- `/dk-specify`"))
    assert len(specify) > 100 and not specify.endswith(" ..."), specify
