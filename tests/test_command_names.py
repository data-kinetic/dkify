import json
from pathlib import Path

import pytest

from dkify.command_names import normalize_command, to_v1_command


FIXTURES = json.loads(
    (Path(__file__).resolve().parents[1] / "schemas/command-normalization.fixtures.json").read_text()
)


@pytest.mark.parametrize("fixture", FIXTURES)
def test_golden_command_normalization(fixture):
    assert normalize_command(fixture["input"]) == fixture["canonical"]
    assert to_v1_command(fixture["input"]) == fixture["v1"]


def test_v1_translation_is_explicit_and_reversible():
    assert to_v1_command("dk-plan") == "dk.plan"
    assert normalize_command("dk.plan") == "dk-plan"


@pytest.mark.parametrize("value", ["", "dk_foo", "../plan", "dk-plan!"])
def test_invalid_commands_fail_closed(value):
    with pytest.raises(ValueError):
        normalize_command(value)


# ---------- legacy tolerance: both spellings, every time (T080) ----------

def test_every_legacy_tolerance_tuple_names_both_spellings():
    """The defect this catches was a copy-paste, and it was silent.

    `pipeline/auto.py` guarded its reconciliation entry point with
    `("dk-auto", "dk-auto")` — the same string twice. Every current run passes that
    check, so nothing ever failed; what it actually did was shut the operator escape
    hatch for runs recorded BEFORE the 2.5.1 rename, which are exactly the runs old
    enough to need reconciling. `conductor.py` and `implement_cli.py` had the pair
    right, which is what made the odd one out invisible.

    Scanned rather than listed, so a fourth site added next year is covered without
    anybody remembering this test exists.
    """
    import ast
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "dkify"
    offenders: list[str] = []

    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Tuple):
                continue
            values = [
                n.value for n in node.elts
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            ]
            dk = [v for v in values if v.startswith(("dk-", "dk."))]
            # A tuple of dk command ids with a repeat is the shape in question. One
            # element is a plain membership test, not a tolerance pair.
            if len(dk) > 1 and len(set(dk)) < len(dk):
                offenders.append(f"{path.relative_to(src)}:{node.lineno} {dk}")

    assert not offenders, (
        "these repeat a command id inside one tuple — almost certainly a legacy "
        "tolerance pair where the second spelling was copied from the first:\n  "
        + "\n  ".join(offenders)
    )


def test_the_dotted_and_dashed_spellings_of_one_command_differ():
    """A guard on the guard: if these ever collapsed, the test above would pass
    vacuously over a tuple that had genuinely lost its second spelling."""
    assert to_v1_command("dk-auto") == "dk.auto"
    assert normalize_command("dk.auto") == "dk-auto"
    assert to_v1_command("dk-auto") != normalize_command("dk-auto")


# ---------- T106: parity with Carbon's port of this normalizer ----------

def test_parity_with_carbons_normalization_fixtures():
    """The same input/canonical/v1 triples both ports are tested against.

    `packages/carbon-core/runs/commands.ts` is a direct port of this module, and two
    ports of one function drift silently — each stays self-consistent while they stop
    agreeing with each other, and the disagreement only shows up as a run that routes
    to nothing. The fixture file is copied verbatim from Carbon rather than rewritten
    here, so a divergence is a diff in one file and not a judgement call.

    Copied from `packages/carbon-core/runs/command-normalization.fixtures.json`.
    """
    import json
    import pathlib

    from dkify.command_names import normalize_command, to_v1_command

    fixtures = json.loads(
        (pathlib.Path(__file__).parent / "fixtures" / "command-normalization.fixtures.json")
        .read_text()
    )
    assert fixtures, "empty fixture file would make this vacuous"
    for case in fixtures:
        canonical = normalize_command(case["input"])
        assert canonical == case["canonical"], case
        assert to_v1_command(canonical) == case["v1"], case


def test_the_v1_projection_is_not_always_a_round_trip():
    """`dk.telemetry.verify` -> `dk-telemetry-verify` -> `dk.telemetry-verify`.

    The fixture above pins this and it looks like a bug, so it is stated outright: only
    the FIRST separator comes back as a dot. A nested dotted id has no v1 spelling to
    return to, because v1 never had one — the round trip is lossy by construction, not
    by accident, and code that assumes `to_v1_command(normalize_command(x)) == x` is
    wrong for exactly this shape.
    """
    from dkify.command_names import normalize_command, to_v1_command

    assert to_v1_command(normalize_command("dk.telemetry.verify")) == "dk.telemetry-verify"
