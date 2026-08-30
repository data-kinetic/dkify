"""Where the volatile part of a command body sits.

A model's prompt cache is a PREFIX cache: the first token that differs between two calls
ends the reusable span. `## User Input`, containing `$ARGUMENTS`, was the FIRST section of
all 22 shipped commands — the one thing in the file that changes on every invocation, at
position zero. Nothing after it could ever be reused, which is the worst possible layout
and cost nothing to fix.

These tests pin the ordering so it cannot drift back, and pin it on the CANONICAL bodies
rather than on one agent's rendering, because every adapter passes the body through.
"""

import re

import pytest

from dkify.commands import load_catalog
from dkify.scaffold.init import _find_templates_dir

TEMPLATES = _find_templates_dir()
COMMANDS = sorted((TEMPLATES / "commands").glob("*.md"))


def _body(path) -> str:
    text = path.read_text()
    m = re.match(r"^---\n.*?\n---\n(.*)$", text, re.S)
    return m.group(1) if m else text


def test_there_are_commands_to_check():
    assert len(COMMANDS) >= 20, "the catalogue shrank; these tests would pass vacuously"


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_the_volatile_section_is_last(path):
    body = _body(path)
    if "$ARGUMENTS" not in body:
        pytest.skip(f"{path.stem} takes no arguments")

    headings = re.findall(r"^## (.+)$", body, re.M)
    assert headings, f"{path.stem} has no sections"
    assert headings[-1] == "User Input", (
        f"{path.stem} ends with '## {headings[-1]}', not '## User Input'. "
        "Everything after the first volatile token is uncacheable, so the arguments go last."
    )


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_nothing_volatile_appears_before_the_last_section(path):
    """Not just the heading — the SUBSTITUTION.

    A command that mentions `$ARGUMENTS` in step 1 of its process reintroduces the same
    problem one section further down, and it reads as harmless prose. Refer to "the user
    input" in the body instead, and let the block at the end carry the token.
    """
    body = _body(path)
    if "$ARGUMENTS" not in body:
        pytest.skip(f"{path.stem} takes no arguments")

    last_section = body.rindex("\n## ")
    early = [
        m.start() for m in re.finditer(r"\$ARGUMENTS", body) if m.start() < last_section
    ]
    assert not early, (
        f"{path.stem} substitutes $ARGUMENTS {len(early)} time(s) before its final "
        "section, which ends the cacheable prefix there instead"
    )


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_the_invariant_preamble_comes_first(path):
    """The first section is one every invocation shares, so the prefix starts long."""
    body = _body(path)
    headings = re.findall(r"^## (.+)$", body, re.M)
    if not headings:
        pytest.skip(f"{path.stem} has no sections")
    assert headings[0] != "User Input", f"{path.stem} still opens with the arguments"


def test_every_catalogued_command_is_covered():
    """The parametrisation reads the directory; the catalogue is what actually ships.

    If those two ever diverge, the tests above are checking files nobody installs.
    """
    catalogued = {spec.name for spec in load_catalog(TEMPLATES)}
    on_disk = {p.stem for p in COMMANDS}
    assert catalogued <= on_disk, f"catalogued but not checked: {catalogued - on_disk}"


# ---------- packs ----------
#
# Held to the weaker of the two rules, deliberately. A pack command's arguments are often
# passed STRAIGHT THROUGH to its own CLI —
#
#     2. Run `.dk/.venv/bin/python -m cf close $ARGUMENTS` (pass the period if given).
#
# — where the substitution is the point, and rewriting it as prose would leave the model a
# command line it cannot run verbatim. Moving the block to the end still buys the large
# invariant prefix; forbidding the substitution outright would buy the rest at the cost of
# breaking the commands.

PACK_COMMANDS = sorted((TEMPLATES / "packs").glob("*/commands/*.md"))


def test_there_are_pack_commands_to_check():
    assert len(PACK_COMMANDS) >= 40


@pytest.mark.parametrize("path", PACK_COMMANDS, ids=lambda p: f"{p.parent.parent.name}/{p.stem}")
def test_a_pack_command_does_not_open_with_its_arguments(path):
    body = _body(path)
    headings = re.findall(r"^## (.+)$", body, re.M)
    if not headings or "$ARGUMENTS" not in body:
        pytest.skip(f"{path.stem} has no sections or no arguments")
    if headings == ["User Input"]:
        pytest.skip(f"{path.stem} is nothing but its input block")
    assert headings[0] != "User Input", f"{path.stem} still opens with the arguments"
    assert headings[-1] == "User Input", (
        f"{path.stem} ends with '## {headings[-1]}', not '## User Input'"
    )


# ---------- progressive disclosure ----------
#
# `dk.debug` was 18KB and `dk.stage` 15KB, loaded in full on every invocation, most of it
# procedure that matters for one branch of one mode. The spine says when to use the
# command, what it promises, and the steps; the bundle carries the detail, read on demand.
#
# ONE COPY, agent-neutral. claude, codex and gemini use `<name>/SKILL.md` directories and
# could each carry their own bundle — but goose recipes, cursor and qwen are single files
# and could not, and five copies of the same reference text is five things to keep in step.

from dkify.commands import REFERENCE_DIR, load_reference  # noqa: E402

_REFERENCE_LINK = re.compile(r"\.dk/commands/reference/(?P<cmd>[^/\s`]+)/(?P<file>[^)\s`]+\.md)")


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_a_spine_stays_small(path):
    """Not a hard cap on every command — most are already 3-5KB and splitting those is
    churn. This catches the ones that grow back."""
    size = len(_body(path).encode())
    assert size < 8000, (
        f"{path.stem} is {size} bytes. Move the detail into "
        f"templates/commands/{REFERENCE_DIR}/{path.stem}/ and point at it."
    )


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_every_reference_path_a_spine_names_exists(path):
    """The obvious rot: a spine pointing at a file nobody shipped.

    The model would read the pointer, fail to find the file, and improvise the procedure —
    which is worse than the 18KB body it replaced, because it looks like it worked.
    """
    named = set(_REFERENCE_LINK.findall(_body(path)))
    for command, filename in named:
        src = TEMPLATES / "commands" / REFERENCE_DIR / command / filename
        assert src.is_file(), f"{path.stem} points at {src}, which does not exist"


def test_the_split_commands_have_bundles():
    """The three that were worth splitting. If one loses its bundle, its spine is a stub."""
    for name in ("dk.stage", "dk.debug", "dk.sweep"):
        bundle = load_reference(TEMPLATES / "commands", name)
        assert bundle, f"{name} has no reference bundle"
        assert all(f.endswith(".md") for f, _ in bundle)


def test_a_bundle_is_reachable_from_its_spine():
    """A reference file nothing points at is a file nobody reads."""
    for name in ("dk.stage", "dk.debug", "dk.sweep"):
        body = _body(TEMPLATES / "commands" / f"{name}.md")
        named = {f for c, f in _REFERENCE_LINK.findall(body) if c == name}
        shipped = {f for f, _ in load_reference(TEMPLATES / "commands", name)}
        assert shipped - named == set(), (
            f"{name} ships {sorted(shipped - named)} and its spine points at none of them"
        )


def test_a_command_with_no_bundle_reports_an_empty_one():
    assert load_reference(TEMPLATES / "commands", "dk.plan") == ()
