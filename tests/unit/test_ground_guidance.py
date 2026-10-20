"""The planning commands read `.dk/ground/` notes through `dkify ground status`, trust only fresh facts and write back
what they learn (#710). The bodies are prose, so the test holds them to the words they must contain."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dkify import hooks

SHARE = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share"
STATUS = "dkify --json ground status"
READ_AND_WRITE = [STATUS, ".dk/ground/<area>.md", "dkify path templates/ground.md", "stale", "unverifiable"]
NEEDS = {"dk-specify": [*READ_AND_WRITE, "exit 3"], "dk-plan": READ_AND_WRITE}
TEMPLATE_NEEDS = ["[src:", "[probe:", "git merge-base", "dkify ground status"]


def _block(body: str, step: str, next_step: str) -> str:
    """The numbered step `step` of a command body, up to the line that starts the next one."""
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(f"{step}. ")), len(lines))
    end = next((i for i, line in enumerate(lines) if i > start and line.startswith(f"{next_step}. ")), len(lines))
    return "\n".join(lines[start:end])


def _grounding_gaps(name: str, body: str) -> list[str]:
    """What a command body lacks of the grounding guidance; empty when it has all of it."""
    if name != "dk-auto":
        return [need for need in NEEDS.get(name, []) if need not in body]
    commit = next((line for line in body.splitlines() if "git add .dk/specs/<feature>/" in line), "")
    gaps = [] if STATUS in _block(body, "1", "2") else [f"step 1: {STATUS}"]
    return gaps + [f"commit step: {need}" for need in (".dk/memory/decisions.md", ".dk/ground/") if need not in commit]


def _read(*parts: str) -> str:
    path = SHARE.joinpath(*parts)
    return path.read_text(encoding="utf-8") if path.is_file() else ""


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T008: the bodies and templates do not carry the guidance yet")
def test_planning_bodies_read_and_write_the_notes() -> None:
    for name in ("dk-specify", "dk-plan", "dk-auto"):
        assert _grounding_gaps(name, _read("commands", f"{name}.md")) == [], name
    assert ".dk/ground/" in _read("templates", "intent.md")
    template = _read("templates", "ground.md")
    assert template, "share/templates/ground.md does not exist"
    assert [need for need in TEMPLATE_NEEDS if need not in template] == []


def test_the_grounding_lint_catches_a_body_that_skips_the_notes() -> None:
    """The planted cases: a /dk-specify body without the status call, and a /dk-auto commit step that stages the plan alone."""
    assert STATUS in _grounding_gaps("dk-specify", "1. Do the work.\n2. Write the spec.\n")[0]
    auto = "1. **Read the brief.**\n2. **Run.**\n6. **Commit.** `git add .dk/specs/<feature>/ && git commit -m x`\n"
    assert _grounding_gaps("dk-auto", auto) == [
        f"step 1: {STATUS}", "commit step: .dk/memory/decisions.md", "commit step: .dk/ground/"]
    good = (f"1. **Read.** {STATUS}\n2. **Run.**\n"
            "6. **Commit.** `git add .dk/specs/<feature>/ .dk/memory/decisions.md .dk/ground/ && git commit`\n")
    assert _grounding_gaps("dk-auto", good) == []
    assert _grounding_gaps("dk-plan", " ".join(READ_AND_WRITE)) == []


def test_a_note_written_before_a_plan_passes_the_plan_gate(tmp_path: Path) -> None:
    """The control: planning writes `.dk/ground/` notes before `plan.md` exists, so the plan gate must let them through."""
    for argv in (["init", "-q", "-b", "main"], ["switch", "-q", "-c", "001-demo"]):
        subprocess.run(["git", *argv], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / ".dk" / "specs" / "001-demo").mkdir(parents=True)
    assert hooks.plan_gate_reason(tmp_path, ".dk/ground/scheduler.md") is None
    assert "no plan.md" in (hooks.plan_gate_reason(tmp_path, "src/a.py") or "")  # the gate is live: source is refused
