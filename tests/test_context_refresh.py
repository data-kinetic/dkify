"""`dkify context refresh` — the replacement for update-agent-context.sh.

The shell script it replaces did `generate_context "$agent" > "$context_file"`: a
truncate-and-rewrite with no marker awareness, invoked by four command templates. These
tests pin the four things it got wrong.
"""

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold.context import BEGIN_MARKER, END_MARKER, active_tags

runner = CliRunner()

TAGS_MD = """# Principle Tags

## Active Tags

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
{rows}

## Available Tags

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[LATER]` | Not activated yet | nothing |
"""


def _project(tmp_path, monkeypatch, ai="claude,goose"):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", ai, "--no-git", "--profile", "dev"])
    assert result.exit_code == 0, result.output
    return tmp_path


def _write_tags(root, count):
    """Declare `count` active tags plus one inactive, in `.dk/tags.yaml`.

    THE AUTHORITY IS THE YAML. `tags.md` is generated from it, so a fixture that wrote only
    the markdown was testing the copy — and on a migrated project the two disagree, which
    is exactly the case this file has to get right.
    """
    import yaml as _yaml

    payload = {
        "version": 1,
        "tags": [
            {
                "id": f"TAG{i:02d}",
                "title": f"Principle number {i}",
                "severity": "error",
                "active": True,
                "scope": {"include": ["**/*.py"]},
                "enforce": [{"kind": "grep", "pattern": f"pattern {i}", "must": "absent"}],
            }
            for i in range(count)
        ]
        + [
            {
                "id": "LATER",
                "title": "Not activated yet",
                "severity": "warn",
                "active": False,
                "scope": {"include": ["**/*.py"]},
                "enforce": [{"kind": "grep", "pattern": "later", "must": "absent"}],
            }
        ],
    }
    (root / ".dk" / "tags.yaml").write_text(_yaml.dump(payload, sort_keys=False))


def _write_tags_markdown_only(root, count):
    """The pre-v1.0 shape: a table in `.dk/memory/tags.md` and no `tags.yaml` at all."""
    rows = "\n".join(
        f"| `[TAG{i:02d}]` | Principle number {i} | grep for pattern {i} |" for i in range(count)
    )
    (root / ".dk" / "memory" / "tags.md").write_text(TAGS_MD.format(rows=rows))
    (root / ".dk" / "tags.yaml").unlink(missing_ok=True)


# ---------- the truncation defect ----------

def test_hand_written_prose_survives_a_refresh(tmp_path, monkeypatch):
    """THE DEFECT. The script wrote with `>`, so everything a human had put in CLAUDE.md
    was gone the first time /dk-plan told the agent to run it.
    """
    root = _project(tmp_path, monkeypatch, ai="claude")
    claude = root / "AGENTS.md"
    claude.write_text("# House rules\n\nNever touch billing/.\n\n" + claude.read_text())

    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 0, result.output

    body = claude.read_text()
    assert "Never touch billing/." in body
    assert body.count(BEGIN_MARKER) == 1
    assert body.count(END_MARKER) == 1


def test_a_note_below_the_block_survives_too(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    claude = root / "AGENTS.md"
    claude.write_text(claude.read_text() + "\n## Appendix\n\nMine, not dkify's.\n")

    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    assert "Mine, not dkify's." in claude.read_text()


def test_a_lone_marker_is_refused_rather_than_truncating(tmp_path, monkeypatch):
    """The one unrecoverable failure. Splicing from an opening marker with no end would
    cut everything below it, so the refusal is the feature.
    """
    root = _project(tmp_path, monkeypatch, ai="claude")
    claude = root / "AGENTS.md"
    claude.write_text(f"# Mine\n\nImportant.\n\n{BEGIN_MARKER}\nhalf a block\n")
    before = claude.read_text()

    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 1
    assert claude.read_text() == before, "a half-marked file was written to"
    assert "marker" in result.output.lower()


# ---------- the agent-coverage defect ----------

def test_goose_gets_refreshed(tmp_path, monkeypatch):
    """The script's `case` fell through to "Unknown agent, skipping" for goose, so
    `.goosehints` had never been updated after init on a claude,goose project.
    """
    root = _project(tmp_path, monkeypatch, ai="claude,goose")
    _write_tags(root, 3)

    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 0, result.output

    hints = (root / ".goosehints").read_text()
    assert "[TAG00]" in hints, ".goosehints did not receive the active tags"
    assert "[TAG02]" in hints


def test_agents_sharing_one_file_are_reported_once(tmp_path, monkeypatch):
    """codex and claude both write AGENTS.md; reporting per agent claims it twice."""
    _project(tmp_path, monkeypatch, ai="codex,claude")
    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 0, result.output
    assert result.output.count("AGENTS.md") == 1, result.output


# ---------- the truncated-tags defect ----------

def test_every_active_tag_reaches_the_context_file(tmp_path, monkeypatch):
    """`awk ... | head -20` silently dropped every tag past about the fifteenth — no error,
    no warning, and nothing in the output that looks cut off.
    """
    root = _project(tmp_path, monkeypatch, ai="claude")
    _write_tags(root, 30)

    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    body = (root / "AGENTS.md").read_text()
    for i in range(30):
        assert f"[TAG{i:02d}]" in body, f"tag {i} was dropped"


def test_available_tags_are_not_presented_as_constraints(tmp_path, monkeypatch):
    """A tag the project chose NOT to activate must not be listed as one it enforces."""
    root = _project(tmp_path, monkeypatch, ai="claude")
    _write_tags(root, 2)

    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    body = (root / "AGENTS.md").read_text()
    assert "[TAG00]" in body
    assert "[LATER]" not in body


def test_the_markdown_table_is_still_read_when_there_is_no_tags_yaml(tmp_path, monkeypatch):
    """A project that has not migrated has only the table. It must still reach the agent."""
    root = _project(tmp_path, monkeypatch, ai="claude")
    _write_tags_markdown_only(root, 3)

    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    body = (root / "AGENTS.md").read_text()
    for i in range(3):
        assert f"[TAG{i:02d}]" in body
    assert "[LATER]" not in body


def test_a_migrated_tags_md_with_two_active_tables_does_not_double_up(tmp_path, monkeypatch):
    """`dkify migrate` appends the generated table rather than deleting the prose one.

    Scraping the markdown then found TWO `## Active Tags` headings and concatenated both
    into one table, header row and all, straight into every agent's context file. Reading
    `tags.yaml` is what makes that impossible.
    """
    root = _project(tmp_path, monkeypatch, ai="claude")
    _write_tags(root, 2)
    (root / ".dk" / "memory" / "tags.md").write_text(
        TAGS_MD.format(rows="| `[TAG00]` | Stale prose row | who knows |")
        + "\n"
        + TAGS_MD.format(rows="| `[TAG00]` | Principle number 0 | grep: absent |")
    )

    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    body = (root / "AGENTS.md").read_text()
    assert body.count("`[TAG00]`") == 1, body
    assert "Stale prose row" not in body


def test_active_tags_reads_nothing_when_there_is_no_tags_file(tmp_path):
    assert active_tags(tmp_path) == []
    assert active_tags(None) == []


# ---------- the block stays stable ----------

def test_a_second_refresh_writes_nothing(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    _write_tags(root, 4)
    runner.invoke(app, ["context", "refresh"])
    before = (root / "AGENTS.md").read_text()

    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 0
    assert (root / "AGENTS.md").read_text() == before
    assert "unchanged" in result.output


def test_the_block_does_not_churn_per_branch(tmp_path, monkeypatch):
    """The block is committed. Putting the current feature in it would rewrite CLAUDE.md on
    every branch switch and invalidate the cache prefix the stable part earns — so the
    per-branch facts stay out, discovered at run time by check-prerequisites.sh instead.
    """
    root = _project(tmp_path, monkeypatch, ai="claude")
    runner.invoke(app, ["context", "refresh"])
    before = (root / "AGENTS.md").read_text()

    specs = root / ".dk" / "specs" / "003-a-feature"
    (specs / "memory").mkdir(parents=True)
    (specs / "memory" / "context.md").write_text("branch-local scratch notes\n")
    subprocess.run(["git", "checkout", "-b", "feature/003-a-feature"], cwd=root, capture_output=True)

    runner.invoke(app, ["context", "refresh"])
    assert (root / "AGENTS.md").read_text() == before
    assert "branch-local scratch notes" not in before


# ---------- the shim ----------

def test_the_shell_script_is_now_a_shim_that_cannot_truncate(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    script = (root / ".dk" / "scripts" / "bash" / "update-agent-context.sh").read_text()
    # Executable lines only — the header explains what it used to do, and naming the old
    # writer there is the point of the comment.
    code = [
        line for line in script.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert not [line for line in code if "generate_context" in line], \
        "the truncating writer is still shipping"
    assert not [line for line in code if '> "$context_file"' in line], \
        "the truncating redirect is still shipping"
    assert any("dkify context refresh" in line for line in code)
    assert "deprecated" in script


@pytest.mark.parametrize("cmd", ["dk-plan", "dk-tag", "dk-constitution", "dk-auto"])
def test_no_command_still_tells_an_agent_to_run_the_old_script(tmp_path, monkeypatch, cmd):
    root = _project(tmp_path, monkeypatch, ai="claude")
    from dkify.command_bodies import body as command_body
    body = command_body(root, cmd).text
    assert "update-agent-context.sh" not in body, f"{cmd} still calls the deprecated script"


@pytest.mark.parametrize("cmd", ["dk-plan", "dk-constitution"])
def test_the_commands_that_edit_memory_refresh_the_context(tmp_path, monkeypatch, cmd):
    """Scoped to the commands that actually write `.dk/memory/`.

    `dk-auto` is not among them any more. It used to inline copies of five other command
    bodies, including their context-refresh steps; now it delegates to the real commands,
    and `/dk-plan` refreshes as part of doing its own job. An orchestrator repeating a
    step its phases already perform is how the copies got there in the first place.
    """
    root = _project(tmp_path, monkeypatch, ai="claude")
    from dkify.command_bodies import body as command_body
    body = command_body(root, cmd).text
    assert "dkify context refresh" in body


def test_tag_render_pushes_the_active_tags_onward_itself(tmp_path, monkeypatch):
    """`/dk-tag` does not tell the agent to refresh separately — `dkify tag render` does
    it, because the generated block renders the active-tag table out of tags.md and a
    second step is a step somebody forgets."""
    root = _project(tmp_path, monkeypatch, ai="claude,goose")
    (root / ".dk" / "tags.yaml").write_text(
        "version: 1\ntags:\n  - id: ZTAG\n    title: A distinctive constraint\n"
        "    active: true\n    enforce:\n      - kind: command\n        run: 'true'\n"
    )
    result = runner.invoke(app, ["tag", "render"])
    assert result.exit_code == 0, result.output
    assert "ZTAG" in (root / ".dk" / "memory" / "tags.md").read_text()
    assert "ZTAG" in (root / "AGENTS.md").read_text()
    assert "ZTAG" in (root / ".goosehints").read_text()


# ---------- AGENTS.md, the canonical copy ----------
#
# codex, opencode and cursor already read it. On a project configured with none of those
# it did not exist at all — so the one agent-neutral, conventional name for "read this to
# understand the project" was missing, and anything arriving later found five
# agent-specific files and no canonical one.
#
# The per-agent files are NOT reduced to pointers, deliberately. Each of them is what its
# CLI loads automatically; a pointer trades that certainty for the hope that the model
# follows it, which is the same class of failure `dkify mcp serve` exists to remove. They
# are all rendered by one function, so they cannot drift.


def _block(path):
    body = path.read_text()
    return body[body.index(BEGIN_MARKER):body.index(END_MARKER)]


def test_a_project_with_no_agents_md_agent_still_gets_one(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    assert (root / "AGENTS.md").is_file()


def test_the_canonical_copy_carries_the_same_block(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude,goose")
    _write_tags(root, 2)
    runner.invoke(app, ["context", "refresh"])

    canonical = _block(root / "AGENTS.md")
    assert "[TAG00]" in canonical
    assert "## Commands" in canonical
    # Same catalogue as goose's own copy. The discipline lines legitimately differ:
    # .goosehints is addressed to goose, AGENTS.md to every agent (#299).
    for line in ("## Commands", "## Layout", "## Active principle tags"):
        assert line in _block(root / ".goosehints"), line
        assert line in canonical, line
    assert "plan-before-edit.sh" in canonical and "/dk-status" in canonical


def test_the_block_says_which_copy_is_canonical(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude,goose")
    body = (root / "AGENTS.md").read_text()
    assert "`AGENTS.md` is the one complete context file" in body
    assert "`.goosehints` carries a copy of this block, because goose reads only its own file." in body
    # #299 item 4: no claim that per-agent copies exist because each CLI "loads AUTOMATICALLY".
    assert "AUTOMATICALLY" not in body
    assert "`CLAUDE.md` only imports it (`@AGENTS.md`)" in body


def test_an_agent_that_owns_agents_md_is_not_written_twice(tmp_path, monkeypatch):
    """codex writes AGENTS.md itself, through the owner-narrowed route. A second write
    with a different `owners` would flip the file back and forth on alternate runs."""
    from dkify.scaffold.context import refresh_canonical_context

    root = _project(tmp_path, monkeypatch, ai="codex")
    assert (root / "AGENTS.md").is_file()

    before = (root / "AGENTS.md").read_text()
    changed = refresh_canonical_context(
        root, project_name="demo", agents=["codex"], packs=[], config=None
    )
    assert changed is False
    assert (root / "AGENTS.md").read_text() == before


def test_prose_around_the_canonical_block_survives(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    path = root / "AGENTS.md"
    path.write_text("# House rules\n\nNever touch billing/.\n\n" + path.read_text())

    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    body = path.read_text()
    assert "Never touch billing/." in body
    assert body.count(BEGIN_MARKER) == 1


def test_a_second_refresh_of_the_canonical_copy_writes_nothing(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    runner.invoke(app, ["context", "refresh"])
    before = (root / "AGENTS.md").read_text()

    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 0
    assert (root / "AGENTS.md").read_text() == before


def test_upgrade_adds_it_to_a_project_that_predates_it(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, ai="claude")
    (root / "AGENTS.md").unlink()

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (root / "AGENTS.md").is_file()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


# ---------- FR-004: the documented restore path and absent files ----------


def _rocksteady_project(tmp_path, monkeypatch):
    """The shape FR-004 is written for: docs-only `.dk/`, root `CLAUDE.md`, no root
    `AGENTS.md` (the `no-hype-ai/rocksteady` migration story behind dkify#26).

    A restore spelled `git checkout AGENTS.md CLAUDE.md` fails on this shape — the
    `AGENTS.md` pathspec matches nothing git tracks — so the documented restore has to be
    the marker-aware `dkify context refresh`, which creates the absent file instead of
    failing on it.
    """
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    (tmp_path / ".dk" / "docs").mkdir(parents=True)
    (tmp_path / ".dk" / "docs" / "notes.md").write_text("existing project docs\n")
    (tmp_path / "CLAUDE.md").write_text("# my existing project notes\n")
    (tmp_path / ".dk" / "config.yaml").write_text(
        "name: rocksteady\nai: [claude, goose]\nversion: 2.0.0\n"
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_an_absent_listed_context_file_does_not_fail_the_sequence(tmp_path, monkeypatch, editable_install):
    """FR-004: the restore path operates only on the files that exist and never fails the
    sequence when one listed file is absent.

    The rocksteady shape has root `CLAUDE.md` and no root `AGENTS.md`. `dkify context
    refresh` must bridge the existing `CLAUDE.md` to AGENTS.md (hand-written prose kept,
    #299), create the absent `AGENTS.md`/`.goosehints`, and exit 0 — where the
    git-checkout restore it replaced failed outright on the absent pathspec.
    """
    root = _rocksteady_project(tmp_path, monkeypatch)

    result = runner.invoke(app, ["context", "refresh"])
    assert result.exit_code == 0, result.output

    claude = (root / "CLAUDE.md").read_text()
    assert claude.startswith("# my existing project notes\n"), "user prose was lost"
    assert BEGIN_MARKER in claude and END_MARKER in claude
    assert "@AGENTS.md" in claude
    assert "rocksteady" in (root / "AGENTS.md").read_text()

    agents_md = root / "AGENTS.md"
    assert agents_md.exists(), "absent root AGENTS.md should be created, not an error"
    assert BEGIN_MARKER in agents_md.read_text() and END_MARKER in agents_md.read_text()

    goosehints = root / ".goosehints"
    assert goosehints.exists(), "absent .goosehints should be created on a claude,goose project"
    assert BEGIN_MARKER in goosehints.read_text()

    # The sequence also completes on a second run — nothing churns, nothing fails.
    second = runner.invoke(app, ["context", "refresh"])
    assert second.exit_code == 0, second.output
    assert (root / "CLAUDE.md").read_text() == claude
    assert (root / "AGENTS.md").read_text() == agents_md.read_text()


def test_the_restore_docs_teach_refresh_not_git_checkout():
    """FR-004, documentation side: the restore path a reader is pointed to is the
    marker-aware `dkify context refresh`, and the `git checkout AGENTS.md CLAUDE.md`
    restore is nowhere *taught* — fenced commands are instructions an agent or a
    copy-paster will run, and one that fails on an absent pathspec and discards the
    prose the splice exists to keep is exactly the dishonesty FR-004 is about. Naming
    it as the anti-pattern ("never", "do not") is the point of the honesty, so the pin
    is on the fences, not on the words.
    """
    repo_root = Path(__file__).parent.parent
    docs = (repo_root / "README.md").read_text() + (repo_root / "docs" / "user-guide" / "migrating.md").read_text()

    assert "dkify context refresh" in docs, "the restore path must name the refresh command"

    in_fence = False
    for line in docs.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            assert "git checkout AGENTS.md" not in line, \
                "a fenced command block still teaches git checkout as a restore"
            assert "git checkout CLAUDE.md" not in line, \
                "a fenced command block still teaches git checkout as a restore"

    assert "never `git checkout" in docs or "do **not** reach for `git checkout" in docs, \
        "the docs must name the git-checkout restore as the anti-pattern, not silently drop it"
