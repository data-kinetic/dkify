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
# `dk-debug` was 18KB and `dk-stage` 15KB, loaded in full on every invocation, most of it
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
    """Not a hard cap on every command — the median is ~3.8KB and splitting those is churn.
    This catches the ones that grow back.

    RAISED FROM 8000 to 16000, and the old number was doing harm. 8000 bytes is ~2000 tokens
    against a context window measured in hundreds of thousands, so it was never a budget
    constraint — and it pushed in the wrong direction on the two costs that are real:

      PREFIX CACHING. Every command body ends with a comment explaining that `## User Input`
      sits last precisely because the cache is a prefix cache. A cached spine costs almost
      nothing on repeat; a `reference/` read is an UNCACHED tool round-trip, every time the
      command runs. Splitting to satisfy the cap made the common path slower.

      ATTENTION. Real, but driven by TOTAL instructions and conflicting ones, not by one 8KB
      block — which is what the companion test below now measures.

    It was also about to misfire for a reason unrelated to quality: dk-conductor sat at 7998
    bytes, two bytes of headroom, so the next clarifying word would have failed the build.
    """
    size = len(_body(path).encode())
    assert size < 16000, (
        f"{path.stem} is {size} bytes. Move the detail into "
        f"templates/commands/{REFERENCE_DIR}/{path.stem}/ and point at it."
    )


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_total_reachable_instructions_stay_small(path):
    """The spine cap measures the first file. This measures what the model actually READS.

    A spine can satisfy an 8KB cap while pointing at 17KB of reference — dk-debug does
    exactly that: a 2808-byte spine and 20KB of reachable instructions, passing cleanly,
    while a self-contained 8.1KB command failed. The old rule could be satisfied by moving
    text sideways without reducing anything anyone reads, which is not a constraint.

    Reachable means NAMED BY THE SPINE, not everything in the directory: a reference file
    nothing points at is dead weight the model never loads, and `test_every_reference_path_a_
    spine_names_exists` already covers the opposite rot.
    """
    total = len(_body(path).encode())
    named = set(_REFERENCE_LINK.findall(_body(path)))
    for command, filename in named:
        src = TEMPLATES / "commands" / REFERENCE_DIR / command / filename
        if src.is_file():
            total += src.stat().st_size
    assert total < 32000, (
        f"{path.stem} reaches {total} bytes of instructions "
        f"({len(named)} reference file(s)). Cut the procedure down, do not move it again — "
        f"the spine cap is satisfied by relocation, this one is not."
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
    for name in ("dk-stage", "dk-debug", "dk-sweep"):
        bundle = load_reference(TEMPLATES / "commands", name)
        assert bundle, f"{name} has no reference bundle"
        assert all(f.endswith(".md") for f, _ in bundle)


def test_a_bundle_is_reachable_from_its_spine():
    """A reference file nothing points at is a file nobody reads."""
    for name in ("dk-stage", "dk-debug", "dk-sweep"):
        body = _body(TEMPLATES / "commands" / f"{name}.md")
        named = {f for c, f in _REFERENCE_LINK.findall(body) if c == name}
        shipped = {f for f, _ in load_reference(TEMPLATES / "commands", name)}
        assert shipped - named == set(), (
            f"{name} ships {sorted(shipped - named)} and its spine points at none of them"
        )


def test_a_command_with_no_bundle_reports_an_empty_one():
    assert load_reference(TEMPLATES / "commands", "dk-plan") == ()


# ---------- T125: a per-command size budget, with an overflow that already exists ----------

#: Bytes of command BODY (frontmatter excluded) before a command must move detail into
#: `.dk/commands/reference/<name>/`.
#:
#: 10 KiB, chosen against the measured distribution rather than picked round: the largest
#: body today is `dk-conductor` at 7,997 B, the median is 3,783 B. That leaves ~2.2 KiB —
#: about 25% growth — before the budget bites, which is the point. A budget set at today's
#: maximum fails on the next typo and gets raised or disabled within a week; one set where
#: a command has to genuinely sprawl to reach it is a budget that survives to do its job.
#:
#: This is NOT a guess at what a model can read. It is a duplication brake: every byte here
#: is re-rendered into six per-agent surfaces (measured 2026-09-20 at 6.7x the canonical
#: set), so a command body is the one place in this repo where a paragraph costs seven.
COMMAND_BODY_BUDGET = 10 * 1024


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.stem)
def test_a_command_body_stays_within_its_budget(path):
    """Overflow goes to the reference bundle, which four commands already use.

    `dk-debug` is the worked example and the reason this is a budget rather than a ban:
    it has the second-SMALLEST body in the catalogue and seven reference files. The detail
    did not disappear, it moved to the one place that is agent-neutral and rendered once.
    """
    size = len(_body(path).encode())
    assert size <= COMMAND_BODY_BUDGET, (
        f"{path.stem} body is {size} B, over the {COMMAND_BODY_BUDGET} B budget. "
        f"Move the detail its spine can point at into "
        f"templates/commands/reference/{path.stem}/ — see dk-debug, which carries seven "
        f"such files and one of the smallest bodies here."
    )


def test_the_budget_has_headroom_but_not_a_licence():
    """The budget must sit ABOVE today's largest and BELOW twice it.

    Above, or it is a failing build rather than a brake. Below twice, or it stops being a
    brake at all — a limit nothing can plausibly reach constrains nothing, and would let
    every body double before anyone noticed. This test is what makes raising the budget a
    deliberate act with a number to justify rather than a quiet edit.
    """
    largest = max(len(_body(p).encode()) for p in COMMANDS)
    assert largest <= COMMAND_BODY_BUDGET
    assert COMMAND_BODY_BUDGET < largest * 2, (
        f"budget {COMMAND_BODY_BUDGET} is more than twice the largest body ({largest}); "
        f"it no longer constrains anything"
    )
