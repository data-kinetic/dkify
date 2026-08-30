"""A pack's agent-facing templates must name the layout and the interpreter that actually ship.

Two defects, both of which an agent obeys silently and neither of which fails loudly:

  1. `.dk-<slug>/` is the LEGACY SIBLING LAYOUT. Packs resolve from `.dk/packs/<slug>/` now
     (`src/dkify/pack.py:pack_dir` still accepts the sibling form, so an instruction naming it
     does not error — it just sends the agent to a directory that new projects do not have).

  2. `.dk-cf/runtime/.venv/bin/python` — a PER-PACK VENV. There is exactly one interpreter,
     at `.dk/.venv`, built by `.dk/scripts/bash/setup-runtime.sh` and named by `DK_VENV` in
     `.dk/make/common.mk`. An agent following an instruction that spells its own venv path
     builds a second environment and runs the pack under an interpreter `make test` never
     uses — the pack's figures then come out of one Python while its suite is gated by
     another. That is precisely the state the single-venv migration ended, and it comes back
     the moment a template invites it.

THE RULE THIS GATE USES, AND WHAT IT CANNOT DO.

`.dk-<slug>/` is banned OUTRIGHT in the scoped files, via an allowlist (`HISTORICAL`) that is
currently EMPTY. The distinction the sweep had to draw by hand — an *instruction* naming the
old path is a bug, but prose explaining that a path USED to be `.dk-cf/` and moved is correct
documentation — cannot be drawn by regex, and a heuristic ("allow it on lines containing
'used to'") is one an author defeats accidentally. So: any genuinely historical line gets
added to `HISTORICAL` by hand, quoting its file and its exact text. The cost is a deliberate
edit when someone writes such a line; the benefit is that a NEW stale path can never hide
behind a rule that was widened for an old one.

SCOPE: the agent-facing doc surfaces only — `bootstrap.md`, `commands/`, `processes/`,
`memory/`, `templates/`. These are the files an agent reads and follows, and the ones the
sweep covered. Deliberately NOT covered, each with live offenders as of this writing:

    packs/cf/scripts/bash/{common,setup-runtime,check-prerequisites}.sh
                                    — `find_cf_root()` searches for `.dk-cf/` and
                                      `venv_python()` returns the per-pack venv; the whole
                                      script family predates both migrations.
    packs/cf/runtime/README.md      — eight `.dk-cf/runtime/.venv/bin/python` command lines.
    packs/pitch/runtime/pitch/bridge.py — its BridgeError message names the old interpreter.
    packs/pitch/config.example.yaml — `bridge.gtm_facts: .dk-gtm/facts.json`.
    packs/kw/design/{SPEC,FACTS}.md — four `.dk-kw/` references.
    packs/*/.gitignore              — `runtime/.venv/` is a correct thing to ignore.

Widening the glob is the next step, not this one: a gate that fails the moment it lands is a
gate somebody deletes rather than fixes (the same reasoning `test_pack_templates_are_clean.py`
records for its own scope).
"""

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
PACKS = TEMPLATES / "packs"

#: Discovered from disk, never hardcoded — pack number eight is covered the day it lands, and
#: nobody has to remember to add it here.
SLUGS = sorted(p.name for p in PACKS.iterdir() if p.is_dir() and (p / "pack.yaml").exists())

#: The one interpreter. Every pack runs under it; see `templates/scripts/setup-runtime.sh`.
CANONICAL_PY = ".dk/.venv/bin/python"

#: Any venv interpreter or installer path. Matched with a leading `(?<![\w./-])`-style guard so
#: that the canonical `.dk/.venv/bin/python` is EXCLUDED by construction: the group before
#: `.venv` captures whatever directory prefix is attached, and only `.dk/` is acceptable.
_VENV_BIN = re.compile(r"(?P<prefix>[\w./-]*?)\.venv/bin/(?P<exe>python3?|pip3?)")

#: `python -m venv` / `python3 -m venv` — an instruction to BUILD an environment. Allowed only
#: on a line that forbids it (the setup commands say "Do NOT `python3 -m venv` under
#: `runtime/`"), which is the one shape in which the string is not an instruction to run it.
_MAKE_VENV = re.compile(r"-m\s+venv\b")

#: The legacy sibling layout, e.g. `.dk-cf/`, `.dk-gtm`, `.dk-board`. The leading dot is what
#: distinguishes a path from a name: `dk-pitch — sources` (a heading) and the
#: `dk-cap-table/scenario@1` schema id are not paths and must keep working.
_SIBLING = re.compile(r"\.dk-[a-z][a-z0-9-]*")

#: Lines that name `.dk-<slug>/` as HISTORY rather than as an instruction — prose of the form
#: "this used to live at `.dk-cf/` and moved". Add the file and the exact line text; a partial
#: match is refused on purpose so an entry cannot quietly cover a second, newer offender.
#:
#: EMPTY BY MEASUREMENT, not by assumption: the WS-4 sweep read every match in scope and found
#: none that was about the past. Every one was a live instruction, and all of them changed.
HISTORICAL: tuple[tuple[str, str], ...] = ()


def _doc_files(slug: str) -> list[Path]:
    """The agent-facing markdown of one pack — what a command actually tells an agent to do."""
    root = PACKS / slug
    found = [root / "bootstrap.md"] if (root / "bootstrap.md").exists() else []
    for sub in ("commands", "processes", "memory", "templates"):
        if (root / sub).is_dir():
            found += sorted((root / sub).rglob("*.md"))
    return found


def _lines(slug: str):
    """(path, line-number, text) for every scoped line, so a failure names where to look."""
    for p in _doc_files(slug):
        for n, line in enumerate(p.read_text().splitlines(), start=1):
            yield p, n, line


def test_the_gate_found_packs_to_check():
    """A gate whose glob silently matches nothing passes forever and protects nothing.

    `SLUGS` comes from a directory listing, so a move of `templates/packs/` — or a pack layout
    that stops shipping `pack.yaml` — would empty it and turn every parametrized test below
    into zero test cases, which pytest reports as success.
    """
    assert len(SLUGS) >= 2, f"expected the shipped packs, discovered {SLUGS}"
    for slug in SLUGS:
        assert _doc_files(slug), f"pack {slug} has no agent-facing markdown — did the layout move?"


@pytest.mark.parametrize("slug", SLUGS)
def test_no_per_pack_venv_interpreter(slug):
    """`.dk-cf/runtime/.venv/bin/python` sends the agent to a second, unregistered interpreter.

    The failure mode is the quiet one: the command succeeds. It just runs under a Python that
    `make test` does not gate, so the suite can be green while the reported figures came out
    of an environment nobody checked.
    """
    offenders = []
    for p, n, line in _lines(slug):
        for m in _VENV_BIN.finditer(line):
            # `.dk/` is the only acceptable prefix. A bare `.venv/bin/python` (no prefix) is an
            # offender too: relative to what? It resolves against the agent's cwd.
            if m.group("prefix") != ".dk/":
                offenders.append((str(p.relative_to(TEMPLATES)), n, m.group(0)))
    assert not offenders, (
        f"a venv interpreter that is not {CANONICAL_PY} — one venv per project, built by "
        f"`bash .dk/scripts/bash/setup-runtime.sh`: {offenders}"
    )


@pytest.mark.parametrize("slug", SLUGS)
def test_no_instruction_to_build_a_venv(slug):
    """Only `setup-runtime.sh` may create an environment; a template that does it competes with it.

    Negated mentions survive — the setup commands say "Do NOT `python3 -m venv` under
    `runtime/`", and deleting that sentence is how the instruction comes back. The test for
    "this line forbids rather than instructs" is a literal `NOT` on the line, which is narrow
    enough to be honest about: it will not recognise "never run `-m venv`", and the fix for
    that is to write `NOT` rather than to loosen this.
    """
    offenders = [
        (str(p.relative_to(TEMPLATES)), n, line.strip())
        for p, n, line in _lines(slug)
        if _MAKE_VENV.search(line) and "NOT" not in line
    ]
    assert not offenders, (
        f"a template tells the agent to build a venv — point at "
        f"`bash .dk/scripts/bash/setup-runtime.sh` instead: {offenders}"
    )


@pytest.mark.parametrize("slug", SLUGS)
def test_no_legacy_sibling_layout(slug):
    """`.dk-<slug>/` is where packs used to live; `.dk/packs/<slug>/` is where they are.

    Not an error an agent notices: `pack_dir` still resolves the sibling form for projects that
    have not migrated, so following the instruction in a new project fails at the filesystem —
    file-not-found, several steps from the template that caused it.

    See this module's docstring for why the exemption list is explicit lines rather than a
    "sounds historical" heuristic.
    """
    offenders = []
    for p, n, line in _lines(slug):
        if not _SIBLING.search(line):
            continue
        if (str(p.relative_to(TEMPLATES)), line) in HISTORICAL:
            continue
        offenders.append((str(p.relative_to(TEMPLATES)), n, _SIBLING.findall(line)))
    assert not offenders, (
        f"the legacy sibling layout in an instruction — packs live at `.dk/packs/<slug>/`: "
        f"{offenders}"
    )
