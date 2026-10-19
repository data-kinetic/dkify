"""Skill lint: every canonical body in share/commands is checked for what broke the old ones —
unknown CLI commands, paths a scaffolded project does not have, history narration, `{{`
(OMP renders bodies through Handlebars), a missing `$ARGUMENTS`, and size."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dkify.render import split_frontmatter

COMMANDS = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
BODIES = sorted(COMMANDS.glob("*.md"))
MAX_BYTES = 9 * 1024

# plan-lazarus §4.3, plus `feature new`, `path` and `hook`. None = no subcommand grammar.
CLI = {
    "setup": None, "init": None, "sync": None, "doctor": None, "check": None, "connect": None,
    "config": {"show", "get", "set", "unset", "explain"},
    "feature": {"new", "use", "show"},
    "gates": {"list", "run"},
    "path": None,
    "tasks": None,
    "graph": {"check", "waves", "blast", "path", "why"},
    "stage": {"status", "next", "close"},
    "task": {"begin", "verify", "abandon", "wait"},
    "swarm": {"prepare", "report", "merge", "status", "abort"},
    "tag": {"check", "list", "add"},
    "jev": {"gate", "coverage", "kinds"},
    "hook": {"plan-gate", "tag-gate", "brief", "stop", "session-end"},
    "report": {"review", "log", "issue", "prune"},
    "dashboard": None,
    "watch": {"pr", "feature", "ci", "session"},
    "nudge": None,
    "harness": {"new", "verify", "add", "update", "eject", "list"},
    "plugin": {"add", "update", "remove", "list", "exec"},
    "marketplace": {"new", "validate", "build", "publish"},
    "feedback": {"add", "list", "show", "fix", "wontfix", "reopen", "send"},
}

# What `dkify init` scaffolds (or dkify itself writes) — anything else under .dk/ is invented.
KNOWN_DK = (
    ".dk/config.toml", ".dk/config.local.toml", ".dk/dkify.lock",
    ".dk/memory/", ".dk/memory/principles.md", ".dk/memory/decisions.md",
    ".dk/memory/lessons.md", ".dk/memory/attribution.md",
    ".dk/specs/", ".dk/plans/",
)
KNOWN_DK_PREFIXES = (".dk/runs/", ".dk/overrides/", ".dk/specs/<", ".dk/specs/NNN-", ".dk/specs/012-")

NARRATION = re.compile(r"used to|until v\d|no longer|previously|was renamed", re.I)
CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
DKIFY_CALL = re.compile(r"\bdkify(?:\s+--json)?\s+([a-z][a-z-]*)(?:\s+([a-z][a-z-]*))?")
DK_PATH = re.compile(r"\.dk/[A-Za-z0-9_./<>*-]*")
# dkify#706: decisions are files, recorded and read through scripts/decisions.sh (decision D022). No text an agent
# reads numbers a decision by hand or names the numbered file.
BY_HAND = re.compile(r"next D-number|D-numbered|<D-numbers>|\.dk/memory/decisions\.md")
TEMPLATES = COMMANDS.parent / "templates"
DECISIONS_NEW = 'sh "$(dkify path --packaged scripts/decisions.sh)" new'
RECORDS_DECISIONS = ("dk-plan", "dk-constitution", "dk-stage", "dk-build")


def _ids(paths):
    return [p.stem for p in paths]


def test_bodies_exist():
    names = {p.stem for p in BODIES}
    expected = {
        "dk-constitution", "dk-specify", "dk-clarify", "dk-plan", "dk-tasks", "dk-analyze", "dk-stage",
        "dk-implement", "dk-swarm", "dk-auto", "dk-build", "dk-checklist", "dk-debug", "dk-taskstoissues",
        "dk-harness", "lessons-learned",
    }
    assert expected <= names, f"missing: {sorted(expected - names)}"


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_frontmatter(path):
    meta, body = split_frontmatter(path.read_text())
    assert meta.get("name") == path.stem
    assert isinstance(meta.get("description"), str) and meta["description"].strip()
    assert "$ARGUMENTS" in body


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_user_input_is_last(path):
    body = split_frontmatter(path.read_text())[1]
    headings = re.findall(r"^## (.+)$", body, re.M)
    assert headings and headings[-1].strip().lower() == "user input", headings[-1:]
    assert body.rstrip().endswith("$ARGUMENTS")


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_no_handlebars_no_narration_within_budget(path):
    text = path.read_text()
    assert "{{" not in text, "OMP renders bodies through Handlebars; `{{` is consumed"
    hits = NARRATION.findall(text)
    assert not hits, f"history narration: {hits}"
    assert len(text.encode()) <= MAX_BYTES, f"{len(text.encode())} bytes > {MAX_BYTES}"


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_only_known_cli_commands(path):
    code = "\n".join(m.group(0) for m in CODE.finditer(path.read_text()))
    bad = []
    for cmd, sub in DKIFY_CALL.findall(code):
        if cmd not in CLI:
            bad.append(f"dkify {cmd}")
        elif CLI[cmd] is not None and sub and sub not in CLI[cmd]:
            bad.append(f"dkify {cmd} {sub}")
    assert not bad, f"not in the CLI surface: {sorted(set(bad))}"


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_only_known_dk_paths(path):
    bad = []
    for raw in DK_PATH.findall(path.read_text()):
        p = raw.rstrip(".")
        if p in KNOWN_DK or p.startswith(KNOWN_DK_PREFIXES):
            continue
        bad.append(p)
    assert not bad, f"paths a scaffolded project does not have: {sorted(set(bad))}"


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_agent_fences_balanced_and_known(path):
    text = path.read_text()
    opens = re.findall(r"<!-- only:([a-z,]+) -->", text)
    assert len(opens) == text.count("<!-- /only -->")
    for agents in opens:
        assert set(agents.split(",")) <= {"claude", "codex", "omp"}, agents


def test_lint_catches_what_it_claims():
    assert DKIFY_CALL.findall("`dkify --json graph waves`") == [("graph", "waves")]
    assert DKIFY_CALL.findall("`dkify implement run`")[0][0] not in CLI
    assert NARRATION.search("this used to be a loop")
    assert not (".dk/scripts/bash/x.sh".startswith(KNOWN_DK_PREFIXES) or ".dk/scripts/bash/x.sh" in KNOWN_DK)


def _by_hand(paths):
    return [f"{p.parent.name}/{p.name}:{n}" for p in paths for n, line in enumerate(p.read_text().splitlines(), 1)
            if BY_HAND.search(line)]


@pytest.mark.xfail(strict=True, reason="red until T013: dk-plan.md:30, dk-constitution.md:44, dk-stage.md:43 and dk-build.md:47 number decisions by hand")
def test_no_body_numbers_decisions_by_hand():
    bad = _by_hand([*BODIES, *sorted(TEMPLATES.glob("*.md"))])
    assert not bad, f"say `scripts/decisions.sh new`, never a D-number or the numbered file: {bad}"


@pytest.mark.xfail(strict=True, reason="red until T013: no body tells an agent to run scripts/decisions.sh new")
@pytest.mark.parametrize("name", RECORDS_DECISIONS)
def test_the_bodies_that_record_decisions_run_the_script(name):
    assert DECISIONS_NEW in (COMMANDS / f"{name}.md").read_text()


def test_the_by_hand_lint_catches_what_it_claims(tmp_path):
    """Planted violations (the shipped wording of f6212585), each caught; the new wording is not."""
    for text in ("Append each significant decision to `.dk/memory/decisions.md` (next D-number, dated).",
                 "append new decisions (D-numbered) to it", "Decisions: <D-numbers>"):
        planted = tmp_path / "planted.md"
        planted.write_text(text + "\n")
        assert _by_hand([planted]) == [f"{tmp_path.name}/planted.md:1"], text
    planted.write_text(f"Record it with `{DECISIONS_NEW} \"<title>\"` and cite the id it prints.\n")
    assert _by_hand([planted]) == []
