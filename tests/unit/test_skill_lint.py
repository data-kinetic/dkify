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
# A routine (`dk-routine-*`) carries a person-authored review prompt verbatim; it runs as a scheduled job, not
# inside an interactive turn, so it gets a wider budget. Every other body keeps MAX_BYTES.
ROUTINE_MAX_BYTES = 18 * 1024

# plan-lazarus §4.3, plus `feature new`, `path` and `hook`. None = no subcommand grammar.
CLI = {
    "upgrade": None, "setup": None, "clean": None, "init": None, "sync": None, "doctor": None, "check": None, "connect": None,
    "config": {"show", "get", "set", "unset", "explain"},
    "feature": {"new", "use", "rename", "show"},
    "intent": {"create", "check", "split", "submit", "sweep", "status"},
    "factory": {"plan", "status", "build", "round", "block", "clear"},
    "ground": {"status"},
    "secrets": {"check", "list", "inventory", "request", "set", "edit", "rotate"},
    "model": {"init", "render", "show"},
    "gates": {"list", "run"},
    "path": None,
    "tasks": None,
    "graph": {"check", "waves", "blast", "path", "why"},
    "stage": {"status", "next", "close"},
    "task": {"begin", "verify", "abandon", "wait", "rebegin"},
    "swarm": {"prepare", "report", "merge", "status", "abort"},
    "tag": {"check", "list", "add"},
    "constitution": {"show", "recommend", "apply"},
    "jev": {"gate", "coverage", "kinds"},
    "hook": {"plan-gate", "tag-gate", "brief", "stop", "session-end"},
    "report": {"review", "log", "issue", "prune"},
    "dashboard": None,
    "watch": {"pr", "feature", "ci", "session"},
    "land": {"issues", "pr"},
    "nudge": None,
    "harness": {"new", "verify", "add", "update", "eject", "list"},
    "plugin": {"add", "update", "remove", "list", "exec"},
    "marketplace": {"new", "validate", "build", "publish"},
    "feedback": {"add", "list", "show", "fix", "wontfix", "reopen", "send"},
    "eval": {"check", "run", "show", "compare", "history", "list"},
    "routine": {"begin", "source", "action", "finding", "finish", "abandon", "show", "marker", "triage", "prs", "sweep", "hygiene",
                "ci", "digest", "evals", "experiments", "closeout"},
}

# What `dkify init` scaffolds (or dkify itself writes) — anything else under .dk/ is invented.
KNOWN_DK = (
    ".dk/config.toml", ".dk/config.local.toml", ".dk/dkify.lock",
    ".dk/memory/", ".dk/memory/principles.md", ".dk/memory/decisions.md",
    ".dk/memory/lessons.md", ".dk/memory/attribution.md", ".dk/memory/constitution.md",
    ".dk/secrets.toml",  # an app's own declaration (dkify secrets), written by /dk-secrets, not by init
    ".dk/specs/", ".dk/intents/", ".dk/plans/",
)
KNOWN_DK_PREFIXES = (".dk/evals/", ".dk/ground/", ".dk/model/", ".dk/runs/", ".dk/overrides/", ".dk/intents/NNN-", ".dk/intents/STATUS.md",  # written by `intent status --write`
                     ".dk/specs/<", ".dk/specs/NNN-", ".dk/specs/012-")

NARRATION = re.compile(r"used to|until v\d|no longer|previously|was renamed", re.I)
CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
DKIFY_CALL = re.compile(r"\bdkify(?:\s+--json)?\s+([a-z][a-z-]*)(?:\s+([a-z][a-z-]*))?")
DK_PATH = re.compile(r"\.dk/[A-Za-z0-9_./<>*-]*")


def _ids(paths):
    return [p.stem for p in paths]


def test_bodies_exist():
    names = {p.stem for p in BODIES}
    expected = {
        "dk-constitution", "dk-specify", "dk-clarify", "dk-plan", "dk-tasks", "dk-analyze", "dk-stage",
        "dk-implement", "dk-swarm", "dk-auto", "dk-build", "dk-factory-plan", "dk-factory-build", "dk-factory-prereview", "dk-checklist", "dk-debug", "dk-taskstoissues",
        "dk-harness", "dk-model", "lessons-learned",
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
    budget = ROUTINE_MAX_BYTES if path.stem.startswith("dk-routine-") else MAX_BYTES
    assert len(text.encode()) <= budget, f"{len(text.encode())} bytes > {budget}"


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


def test_resolved_blockers_are_archived_never_kept_live():
    """674-memory-hygiene (D016): a resolved blocker moves verbatim to the archive; no body says to keep it in place."""
    implement = (COMMANDS / "dk-implement.md").read_text(encoding="utf-8")
    assert "memory/archive/blockers-resolved.md" in implement and "verbatim" in implement
    assert "mark it `Resolved`" not in implement
    for path in BODIES:
        assert not re.search(r"(?i)never delete a blocker", path.read_text(encoding="utf-8")), path.name
    assert "after a wave has merged" in (COMMANDS / "dk-swarm.md").read_text(encoding="utf-8")
    assert "`MEMHY`" in (COMMANDS / "lessons-learned.md").read_text(encoding="utf-8")


# 742: every feature that has a product model keeps it current, and `/dk-model` is how a project gets one.
MODEL_NEEDS = {
    "dk-model": ["init", "update", "dkify --json ground status", "dkify model init", "dkify model render", "dkify --json check",
                 "commits nothing", "review list", "renderer", "`command` tag"],
    "dk-specify": ["[model: <area>/<name>]", "no product change", "dkify --json check"],
    "dk-plan": ["dkify model show"],
    "dk-tasks": ["/dk-model update", "dkify model render"],
    "dk-stage": ["node's update row"],
    "dk-analyze": ["dkify --json check", "dkify --json model show", '"source": "model"'],
}


def _model_gaps(name: str, body: str) -> list[str]:
    """What a command body lacks of the product-model guidance; empty when it has all of it."""
    return [need for need in MODEL_NEEDS.get(name, []) if need not in body]


def test_the_bodies_make_the_model_part_of_every_feature():
    """FR-013, FR-014: each body names its step, and `/dk-model` exists."""
    from dkify import validate

    for name in MODEL_NEEDS:
        path = COMMANDS / f"{name}.md"
        assert path.is_file(), f"{name}.md does not exist"
        assert _model_gaps(name, path.read_text()) == [], name
    spec = (COMMANDS.parent / "templates" / "spec.md").read_text()
    assert "<!-- With .dk/model/: cite each node" in spec
    assert "dk-model" in validate.CORE_COMMANDS


def test_the_model_lint_catches_a_body_that_skips_the_model():
    """FR-013, the planted violation: a /dk-specify body without the check call, and an empty /dk-model, are named."""
    assert "dkify --json check" in _model_gaps("dk-specify", "cite [model: <area>/<name>] or write no product change")
    assert len(_model_gaps("dk-model", "")) == len(MODEL_NEEDS["dk-model"])
    assert _model_gaps("dk-plan", "run dkify model show jobs") == [] and _model_gaps("dk-clarify", "") == []
