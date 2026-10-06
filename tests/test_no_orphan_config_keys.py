"""The Phase 4 gate: a declared config key has a reader (T042, FR-011).

THE INVERSE OF THE PHASE 2 GATE. That one asks "does every registered FILE have
exactly one reader"; this asks "does every declared KEY have any reader at all".
They fail on opposite defects. A file read twice is two modules disagreeing about
what a value means; a key read zero times is a project writing config into a void —
`extensions.yml` (T040) and `tags.yaml applies_to` (T041) were both found by hand,
and the point of this gate is that the next one is not.

D111: dead config is a defect. FR-011 makes it a failing build.

WHY THIS IS NOT A GREP, stated first because the naive version is so tempting and
so useless. Grepping each declared leaf name across `src/` reports ZERO orphans —
not because there are none, but because names like `command`, `enabled` and
`timeout_s` occur all over a codebase in positions that have nothing to do with
reading a config key. That check would pass forever, including over the two real
orphans this phase deleted. It is precisely the failure the Phase 2 gate's own
docstring names: a check that reports nothing looks identical to one with nothing
to report.

So a mention only counts when it appears in a position where a key is actually
READ:

  * a subscript with a string literal   `data["stale_days"]`
  * `.get("stale_days")` / `.pop(...)`  — the defaulted read, the common one here
  * `getattr(obj, "stale_days")`
  * an attribute                        `resolved.stale_days`
  * a keyword argument                  `Phase(command=..., max_retries=...)`
  * the full dotted key as a literal    `doc.get("mesh.stale_days")`

The last one is what `dkify config get|explain` and every `resolve()` caller use,
and it is the only form that identifies a key unambiguously.

WHAT THIS CANNOT SEE, so nobody mistakes a pass for a proof:

  * **Collisions across files.** Matching is by leaf name, not by file, so a
    `timeout_s` read from `gates.yaml` also vouches for a `timeout_s` declared
    anywhere else. Scoping each key to the modules that read its file would need
    the cross-function resolution the Phase 2 gate documented as out of reach.
    The consequence is one-directional and deliberate: this gate can MISS an
    orphan, and does not invent one.
  * **A `**splat`.** A schema consumed as `Thing(**data)` names no key anywhere.
  * **Untyped files.** No schema, no declared keys, nothing to check. The count
    of those is `UNTYPED` in `test_config_registry.py`.

NESTED KEYS *ARE* COVERED, since Phase 6 — `phases[].command`, every tag and budget
field, every gate and secret row. They were not when this gate shipped, and nothing
here said so: `_declared_keys` stopped at each `Sequence`, so the gate checked the
top level of every file and looked green over everything underneath. Declared keys
went from 41 to 79 when that was fixed. The limits above are the ones this gate
knows it has; that one it did not, which is why `test_declared_keys_sees_inside_a_sequence`
now pins it.

Green means "no key that is provably unread", never "every key is used".
"""

from __future__ import annotations

import ast
from pathlib import Path

from dkify.config import REGISTRY
from dkify.config.resolve import _declared_keys

SRC = Path(__file__).resolve().parents[1] / "src" / "dkify"

#: Declared, unread, and that is correct — each with the reason it is not a defect.
#: Every entry needs one. An exemption without a reason is how a gate stops working.
ALLOWED: dict[str, str] = {
    # A version marker is compared by the version gate, which reads it off the raw
    # mapping before any schema applies — `versioning.gate()` lives inside the config
    # package, which this scan excludes by design.
    ".dk/namespace.yaml:version": "read by config/versioning.gate before coercion",
    ".dk/secrets.yaml:schema": "the `dk.secrets.v1` marker, checked in secrets.py by "
                              "identity rather than as a key lookup",
    # #424: the one reader is `dkd/worktree_setup.settings`, the stdlib-only file the
    # engine loads from the templates tree (`retry_policy.worktree_setup()`) and dkd
    # imports — outside src/dkify, which is all this scan reads.
    ".dk/config.yaml:execution.worktree_setup": "read by dkd/worktree_setup.settings, "
                                                "shared with the engine",
    ".dk/config.yaml:execution.worktree_setup_timeout_s": "read by dkd/worktree_setup."
                                                        "settings, shared with the engine",
    # Spec 017: T023 declares the key, T029 (`runtime/invoke.build`) reads it. T029
    # deletes this entry; a stale exemption here would hide a key that lost its reader.
    ".dk/config.yaml:claude.context_mode": "declared by 017 T023 ahead of its reader, "
                                           "runtime/invoke.build (017 T029)",
}


def _read_positions(tree: ast.AST) -> set[str]:
    """Every name used in a position where a config key would be READ."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            index = node.slice
            if isinstance(index, ast.Constant) and isinstance(index.value, str):
                out.add(index.value)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg:
                    out.add(kw.arg)
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in ("get", "pop", "getattr") and node.args:
                first = node.args[-1] if name == "getattr" and len(node.args) > 1 else node.args[0]
                # `getattr(o, "x")` puts the name second; `.get("x", default)` first.
                first = node.args[1] if name == "getattr" and len(node.args) > 1 else node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    out.add(first.value)
    return out


def _string_constants(tree: ast.AST) -> set[str]:
    return {n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def _readers() -> tuple[set[str], set[str]]:
    """(names read as keys, every string literal) across `src/dkify` outside config/."""
    positions: set[str] = set()
    literals: set[str] = set()
    for path in sorted(SRC.rglob("*.py")):
        if path.relative_to(SRC).parts[:1] == ("config",):
            continue
        tree = ast.parse(path.read_text())
        positions |= _read_positions(tree)
        literals |= _string_constants(tree)
    # The registry's path selector is now a real consumer of configured source
    # paths. Scan only that method, never the schema declarations beside it.
    registry = ast.parse((SRC / "config/registry.py").read_text())
    config_file = next(n for n in registry.body if isinstance(n, ast.ClassDef) and n.name == "ConfigFile")
    path_reader = next(n for n in config_file.body if isinstance(n, ast.FunctionDef) and n.name == "path")
    positions |= _read_positions(path_reader)
    literals |= _string_constants(path_reader)
    # Refresh is a runtime consumer inside config/, not a schema declaration.
    refresh = ast.parse((SRC / "config/refresh.py").read_text())
    settings_reader = next(n for n in refresh.body if isinstance(n, ast.FunctionDef) and n.name == "settings")
    positions |= _read_positions(settings_reader)
    literals |= _string_constants(settings_reader)
    return positions, literals


def _orphans() -> list[tuple[str, str]]:
    positions, literals = _readers()
    found: list[tuple[str, str]] = []
    for entry in REGISTRY:
        if entry.schema is None:
            continue
        for key in _declared_keys(entry.schema):
            if f"{entry.rel}:{key}" in ALLOWED:
                continue
            leaf = key.split(".")[-1].split("[")[0]
            if leaf in positions or key in literals:
                continue
            found.append((entry.rel, key))
    return found


def test_every_declared_config_key_has_a_reader():
    """The gate (FR-011)."""
    orphans = _orphans()
    assert not orphans, (
        "these keys are declared in the registry and nothing reads them. Wire a "
        "reader, delete the declaration, or add it to ALLOWED with a reason "
        "(T042, FR-011):\n"
        + "\n".join(f"  {rel}  {key}" for rel, key in orphans)
    )


# ---------- the scanner's own failure modes ----------

def test_the_gate_can_actually_see_an_orphan():
    """A gate nobody has watched fail is a gate nobody should trust."""
    positions = _read_positions(ast.parse('x = data["kept"]\n'))
    assert "kept" in positions
    assert "never_read" not in positions


def test_a_bare_mention_is_not_a_read():
    """The whole reason this is not a grep.

    `stale_days` appearing in a docstring, an error message or a variable name is
    exactly how the naive version of this check reports zero orphans forever.
    """
    tree = ast.parse(
        '"""Docs about stale_days."""\n'
        'stale_days = 7\n'
        'raise ValueError("stale_days must be positive")\n'
    )
    assert "stale_days" not in _read_positions(tree)


def test_the_defaulted_read_counts():
    """`.get("x", fallback)` is how most of these loaders actually read a key."""
    assert "stale_days" in _read_positions(ast.parse('cfg.get("stale_days", 7)'))


def test_getattr_takes_the_second_argument_not_the_first():
    """`getattr(obj, "name")` — reading the first would record the object."""
    positions = _read_positions(ast.parse('getattr(entry, "gates_path")'))
    assert "gates_path" in positions


def test_a_keyword_argument_counts_as_a_read():
    """`Phase(command=..., max_retries=...)` is how auto.yaml's rows are consumed."""
    assert "max_retries" in _read_positions(ast.parse("Phase(command=c, max_retries=n)"))


def test_every_allowed_entry_names_a_key_that_still_exists():
    """An exemption outliving its key is a hole nobody can see."""
    declared = {f"{e.rel}:{k}" for e in REGISTRY if e.schema is not None
                for k in _declared_keys(e.schema)}
    stale = [k for k in ALLOWED if k not in declared]
    assert not stale, f"ALLOWED names keys that are no longer declared: {stale}"


def test_every_allowed_entry_gives_a_reason():
    assert all(reason.strip() for reason in ALLOWED.values())


def test_declared_keys_sees_inside_a_sequence():
    """The blind spot that made this gate narrower than its own docstring claimed.

    `_declared_keys` stopped at every `Sequence`, so `auto.yaml` reported two declared
    keys when it declares nine, and every field of every tag, budget, gate and secret
    row was invisible. The gate passed over them without ever looking.
    """
    from dkify.config.registry import AUTO_SCHEMA
    from dkify.config.resolve import _declared_keys

    keys = _declared_keys(AUTO_SCHEMA)
    assert "phases[].command" in keys, "a field inside a list of mappings is declared"
    assert "phases" not in keys, "the list itself is not a leaf once its shape is known"


def test_the_gate_covers_more_keys_than_the_top_level_of_each_file():
    """A floor, so a regression that reintroduces the blind spot fails here.

    Pinned as a lower bound rather than an exact count: adding a declared field should
    not have to edit this test, but halving the total should not pass it.
    """
    declared = sum(
        len(_declared_keys(e.schema)) for e in REGISTRY if e.schema is not None
    )
    assert declared >= 70, f"only {declared} declared keys; the sequence recursion is gone"
