"""Gate presets — the language stubs `templates/scaffold/gates.yaml` ships, by name.

`gates.yaml` has no `preset:` key and gets none. A preset is a NAME FOR A SET OF GATE ROWS:
the Python rows the scaffold ships active, and the TypeScript and Go rows it ships as
commented stubs. `dkify config get gates.preset` reads which set the file currently holds;
`dkify config set gates.preset <name>` swaps one set for another. Storing the name in the
file instead would give it a second authority that goes stale the first time someone edits
a gate by hand — the list of gates is the fact, the preset is a reading of it.

WHAT A SWAP TOUCHES. Only rows whose name belongs to some preset. The `jev` gate is kept where
it is (LAST, `dkify.jev`), and any gate the project added itself keeps its place. A swap
that would remove a gate is destructive, so `config set` refuses it without `--force` and
names what would go (`removals`). Setting the preset the file already holds writes nothing.
The new rows take the place of the old ones rather than moving to the top (`plan`).

`tests/test_config_file_qualified.py` pins these rows against the template's own text, so
the stubs a new project reads and the rows a preset writes cannot drift apart.
"""

from __future__ import annotations

from typing import Any

from dkify.jev import is_jev_gate

PRESET_NAMES: tuple[str, ...] = ("python", "ts", "go", "none")

#: Rows in the order and spelling the template carries them.
PRESETS: dict[str, tuple[dict[str, Any], ...]] = {
    "python": (
        {"name": "ruff", "command": "bash .dk/scripts/bash/gate-changed.sh ruff check",
         "must_exit": 0, "timeout_s": 60},
        {"name": "mypy", "command": "bash .dk/scripts/bash/gate-changed.sh mypy --strict",
         "must_exit": 0, "timeout_s": 120},
        {"name": "pytest", "command": '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q',
         "must_exit": 0, "timeout_s": 180, "min_tests": 1, "max_skips": 0,
         "forbid_output": ["no tests ran", "collected 0 items"]},
    ),
    "ts": (
        {"name": "eslint", "command": "pnpm lint", "must_exit": 0, "timeout_s": 60},
        {"name": "tsc", "command": "pnpm tsc --noEmit", "must_exit": 0, "timeout_s": 120},
        {"name": "vitest", "command": "pnpm test --run", "must_exit": 0, "timeout_s": 180},
    ),
    "go": (
        {"name": "vet", "command": "go vet ./...", "must_exit": 0, "timeout_s": 60},
        {"name": "gotest", "command": "go test ./...", "must_exit": 0, "timeout_s": 180},
    ),
    "none": (),
}

#: Every name some preset owns. A gate with one of these names is the preset's to replace.
PRESET_GATE_NAMES: frozenset[str] = frozenset(
    row["name"] for rows in PRESETS.values() for row in rows
)


def _is_jev(row: Any) -> bool:
    return isinstance(row, dict) and is_jev_gate(str(row.get("name", "")), str(row.get("command", "")))


def _is_preset_row(row: Any) -> bool:
    return isinstance(row, dict) and row.get("name") in PRESET_GATE_NAMES and not _is_jev(row)


def current_preset(gates: list[Any]) -> str:
    """Which preset `gates` holds: a preset name, or `custom` for a mix or a partial set.

    `none` means no preset-owned gate at all — the project's own gates and `jev` may still
    be there.
    """
    names = {row["name"] for row in gates if _is_preset_row(row)}
    if not names:
        return "none"
    for preset, rows in PRESETS.items():
        if rows and names == {row["name"] for row in rows}:
            return preset
    return "custom"


def plan(gates: list[Any], preset: str) -> tuple[list[Any], list[Any]]:
    """The swap to `preset`, as two lists: `gates` with the new rows INSERTED, and then the
    final list with the old preset rows removed.

    IN PLACE, NOT REBUILT. The new rows go where the first old preset row was, or just
    ahead of `jev` when there is none, or at the end when there is no `jev` either. Every
    other row keeps its position, so run order does not change underneath the project
    and a gate after `jev` stays after it.

    Two lists rather than one because the writer diffs lists item by item. Inserting and
    then deleting keeps the diff to pure inserts and deletes; going straight to the final
    list would let it pair `ruff` with `vet` and rewrite one into the other, which is how
    a comment about pytest ended up next to `gotest`.
    """
    if preset not in PRESETS:
        raise KeyError(preset)
    old_rows = [i for i, row in enumerate(gates) if _is_preset_row(row)]
    if old_rows:
        at = old_rows[0]
    else:
        at = next((i for i, row in enumerate(gates) if _is_jev(row)), len(gates))
    new_rows = [dict(row) for row in PRESETS[preset]]
    with_new = list(gates[:at]) + new_rows + list(gates[at:])
    fresh = {id(row) for row in new_rows}
    final = [row for row in with_new if id(row) in fresh or not _is_preset_row(row)]
    return with_new, final


def apply_preset(gates: list[Any], preset: str) -> list[Any]:
    """`gates` with its preset rows swapped for `preset`'s, in place (see `plan`)."""
    return plan(gates, preset)[1]


def removals(gates: list[Any], preset: str) -> list[str]:
    """Names of the gates `apply_preset(gates, preset)` would drop or rewrite.

    A preset row that already matches the target preset exactly is not a removal.
    """
    target = {row["name"]: row for row in PRESETS[preset]}
    return [
        str(row["name"]) for row in gates
        if _is_preset_row(row) and target.get(row["name"]) != row
    ]
