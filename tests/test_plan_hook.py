"""T132 — `plan-before-edit.sh` gates the feature being edited, not the repo. [NOLOG]

D209: "A hook that passes unconditionally after day one is not a gate." It did exactly
that. The first thing it checked was `.dk/specs/*/plan.md`, a glob that matches on the
first feature ever planned — so from the day 001 got a plan, an edit under a plan-less
014 passed too. `test_the_old_project_wide_rule_would_have_passed_this` pins the defect
itself, so a revert to the old shape fails here rather than quietly restoring a no-op.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "plan-before-edit.sh"


def run(project: Path, edited: Path | str) -> subprocess.CompletedProcess:
    """Invoke the hook the way Claude Code does: payload on stdin, cwd = project root."""
    payload = json.dumps({"tool_input": {"file_path": str(edited)}})
    return subprocess.run(
        ["bash", str(HOOK)],
        input=payload, text=True, capture_output=True, cwd=project,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """US-4's setup: 001-other has a plan, 014-example does not."""
    (tmp_path / ".dk" / "specs" / "001-other").mkdir(parents=True)
    (tmp_path / ".dk" / "specs" / "001-other" / "plan.md").write_text("# plan\n")
    (tmp_path / ".dk" / "specs" / "014-example").mkdir(parents=True)
    (tmp_path / "src").mkdir()
    return tmp_path


def test_an_edit_under_a_plan_less_feature_blocks_and_names_it(project):
    r = run(project, project / ".dk" / "specs" / "014-example" / "tasks.md")
    assert r.returncode == 1
    assert "014-example" in r.stderr, "the block must name the feature, not just refuse"


def test_an_edit_under_a_planned_feature_passes(project):
    r = run(project, project / ".dk" / "specs" / "001-other" / "tasks.md")
    assert r.returncode == 0, r.stderr


def test_the_old_project_wide_rule_would_have_passed_this(project):
    """The defect, stated as a test.

    001's plan exists, so ANY project-wide check — the old hook's, or a future
    re-simplification of this one — answers "a plan exists" and lets the 014 edit through.
    This asserts the two features are judged independently, which is the whole change.
    """
    assert (project / ".dk" / "specs" / "001-other" / "plan.md").is_file()
    blocked = run(project, project / ".dk" / "specs" / "014-example" / "tasks.md")
    allowed = run(project, project / ".dk" / "specs" / "001-other" / "tasks.md")
    assert (blocked.returncode, allowed.returncode) == (1, 0), (
        "both features answered the same way; the hook is still project-wide"
    )


@pytest.mark.parametrize(
    "rel",
    ["plan.md", "spec.md", "research.md", "data-model.md",
     "memory/context.md", "contracts/api.md", "checklists/requirements.md"],
)
def test_the_planning_artifacts_themselves_are_never_blocked(project, rel):
    """Otherwise the hook deadlocks the pipeline it protects.

    Read literally, "block every edit under a plan-less feature" stops `/dk-specify`
    writing `spec.md` and stops `/dk-plan` writing the very `plan.md` being demanded.
    This list is the `writes:` frontmatter of dk-specify, dk-clarify and dk-plan.
    """
    r = run(project, project / ".dk" / "specs" / "014-example" / rel)
    assert r.returncode == 0, f"{rel} blocked: {r.stderr}"


def test_tasks_md_is_not_exempt(project):
    """The carve-out must not swallow the rule. `dk-tasks` runs AFTER `dk-plan`."""
    assert run(project, project / ".dk" / "specs" / "014-example" / "tasks.md").returncode == 1


def test_outside_dk_specs_the_project_wide_check_still_applies(project):
    """T131. Code paths keep today's behaviour, deliberately."""
    assert run(project, project / "src" / "foo.py").returncode == 0


def test_outside_dk_specs_with_no_plan_anywhere_still_blocks(tmp_path):
    (tmp_path / "src").mkdir()
    r = run(tmp_path, tmp_path / "src" / "foo.py")
    assert r.returncode == 1 and "No plan file found" in r.stderr


def test_an_unreadable_payload_falls_back_rather_than_blocking_everything(project):
    """A hook that fails closed on its own parse error stops all work in the repo.

    The path is an input, not an authorisation: if it cannot be read, the honest answer
    is the weaker check that existed before, not a refusal nobody can act on.
    """
    r = subprocess.run(["bash", str(HOOK)], input="not json", text=True,
                       capture_output=True, cwd=project)
    assert r.returncode == 0, r.stderr


# ---------- the drift this change nearly shipped ----------

def test_every_scaffolded_hook_on_disk_matches_the_constant_it_renders_from():
    """`.claude/hooks/*.sh` here is a RENDERED COPY; `agents/claude.py` is the source.

    I fixed the rendered copy first. `dkify upgrade` would have silently overwritten it
    from the unchanged constant, and every scaffolded project would have kept the broken
    hook — the exact failure mode CLAUDE.md warns about ("editing the rendered copy here
    is overwritten, silently, on the next upgrade"). Nothing in the suite would have said
    so, because nothing compared the two. Now something does.
    """
    from dkify.agents.claude import CLAUDE_HOOK_SCRIPTS

    root = Path(__file__).resolve().parents[1]
    mismatched = []
    for name, const_name, body in CLAUDE_HOOK_SCRIPTS:
        on_disk = root / ".claude" / "hooks" / name
        if not on_disk.is_file():
            continue  # this repo need not install every hook it ships
        if on_disk.read_text() != body:
            mismatched.append(f"{name} differs from {const_name}")
    assert not mismatched, (
        f"{mismatched} — edit the constant in src/dkify/agents/claude.py, not the "
        f"rendered file, then copy it out."
    )


@pytest.mark.parametrize(
    "name,body",
    [(n, b) for n, _, b in __import__(
        "dkify.agents.claude", fromlist=["CLAUDE_HOOK_SCRIPTS"]).CLAUDE_HOOK_SCRIPTS],
)
def test_a_shipped_hook_is_syntactically_valid_bash(name, body, tmp_path):
    """A hook with a syntax error fails open or fails everything, depending on the shell,
    and either way it is discovered in someone else's project rather than here."""
    script = tmp_path / name
    script.write_text(body)
    r = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert r.returncode == 0, f"{name}: {r.stderr}"
