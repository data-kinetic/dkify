"""3.x tags.yaml rules convert to 3.5 enforce legs; manual legs keep their note."""

from dkify.adopt import _rule


def test_manual_leg_keeps_its_note():
    assert _rule({"kind": "manual", "note": "run doppler-reconcile by hand"}) == {"manual": "run doppler-reconcile by hand"}


def test_unknown_kind_is_flagged():
    assert "not converted" in _rule({"kind": "budget"})["manual"]


def test_dropped_core_commands_are_not_project_commands():
    from dkify.adopt import DROPPED_CORE

    assert {"dk-conductor", "dk-graph", "dk-distribute"} <= DROPPED_CORE


def test_a_carried_pnpm_silent_binary_command_is_a_note():
    """#386: a 3.x `pnpm -s <bin>` check is carried over as written, with the pnpm 12 hint."""
    from dkify.adopt import convert_config

    notes: list[str] = []
    doc = {"tags": [{"id": "LINT", "enforce": [{"kind": "command", "run": "pnpm -s eslint ."}]},
                    {"id": "TYPES", "enforce": [{"kind": "command", "run": "pnpm -s exec tsc"}]}]}
    assert 'command = "pnpm -s eslint ."' in convert_config({}, doc, notes)
    assert [n for n in notes if "pnpm" in n] == [n for n in notes if n.startswith("tag LINT: `pnpm -s eslint`")]
    assert len([n for n in notes if "pnpm -s exec eslint" in n]) == 1
    notes = []
    convert_config({}, {"tags": [{"id": "LINT", "enforce": [{"kind": "command", "run": "pnpm -s lint"}]}]}, notes,
                   scripts=frozenset({"lint"}))
    assert [n for n in notes if "pnpm" in n] == ["tag LINT: `pnpm -s lint`: pnpm 12 forwards -s to the binary; lint "
                                                 "is a package.json script: use `pnpm -s run lint`"]
