"""The Phase 2 gate: a registered `.dk` config file has exactly one reader (T028).

009's opening measurement was "sixteen configuration files, one reader module,
and thirty-one callers each carrying its own idea of what a missing or malformed
key means". Migrating those callers is worth nothing if the thirty-second can be
added next week without anyone noticing, so the gate is a test rather than a
convention — the plan says so in as many words: *"Enforced by a test that greps
the tree."*

WHAT COUNTS AS A VIOLATION. A call to `yaml.safe_load`, `json.load` or
`json.loads` outside `src/dkify/config/`, in a statement that names a registered
config path — either the literal (`".dk/gates.yaml"`) or a module constant bound
to one (`GATES_REL`). Reading it through `dkify.config.load` is the whole point;
reading it any other way is the defect coming back.

WHAT IS DELIBERATELY NOT COVERED, and why each exemption is narrow:

  * **Writes.** `yaml.dump` is untouched. The registry owns what a file *means*
    when read, not whether a module may write one — `models.yaml` and
    `config.yaml` are both written by the modules that own them.
  * **Append-only record stores.** `.dk/runs`, `.dk/telemetry/sent.jsonl`,
    `~/.dk/sessions.jsonl` and `~/.dk/credentials.json` are registered so that
    provenance and D-A can see them, not because they are mappings to validate.
    A JSONL reader decoding one line at a time is correct and is not what this
    gate is about.
  * **Files nothing registers.** Agent config, pack manifests, goose recipes and
    the mesh's own records are explicitly out of scope (plan, Phase 2).

WHAT THIS SCAN CANNOT SEE, stated so nobody mistakes a pass for a proof. It
follows names, not functions: a path a *function returns* is opaque to it.
`distributor.py` read `.dk/prices.yaml` as `prices_path(project_root)`, which
this never flagged and which was found by reading the module. That read is
migrated; the limit is not fixed, because resolving cross-function returns is a
different and much larger tool. Treat a green gate as "no known ad-hoc read",
not "no ad-hoc read possible".

A file may be registered and still read through the registry *untyped* — see
`tags.yaml` and `models.yaml`, whose loaders degrade on bad input and cannot
take a fail-fast schema without changing what they do. This gate is about
**where the read goes**, not about whether the entry has a schema yet. The
schema count is `UNTYPED` in `test_config_registry.py`; the two measure
different things on purpose.
"""

from __future__ import annotations

import ast
from pathlib import Path

from dkify.config import REGISTRY

SRC = Path(__file__).resolve().parents[1] / "src" / "dkify"

#: Registered for provenance and D-A, not as mappings to validate. See the
#: module docstring.
RECORD_STORES = frozenset({
    ".dk/runs",
    ".dk/telemetry/sent.jsonl",
    ".dk/sessions.jsonl",
    ".dk/credentials.json",
})

#: Every registered path this gate governs.
GOVERNED = frozenset(e.rel for e in REGISTRY) - RECORD_STORES

_PARSERS = {("yaml", "safe_load"), ("json", "load"), ("json", "loads")}


def _parse_helpers(tree: ast.AST) -> set[str]:
    """Functions that parse whatever path they are HANDED.

    Without this the gate has a hole the size of `routing.py`: its `_mapping`
    takes a path and does the `yaml.safe_load`, so the parse call and the name
    of the file being parsed are never on the same statement, and a scan of the
    parse statement sails straight past three governed paths.

    "Handed" is the load-bearing word. An earlier version counted any function
    containing a parse call, which swept in `routing.py:_history` — it does
    `json.loads` on a SQLite row, parses no file at all, and was reported as
    reading `routing.yaml` purely because one of its arguments transitively
    derives from that literal. So a helper qualifies only when a parse call's
    argument reaches one of the function's own parameters.
    """
    out = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = {a.arg for a in node.args.args} | {a.arg for a in node.args.kwonlyargs}
        for call in _parser_calls(node):
            reached = {n.id for arg in call.args for n in ast.walk(arg)
                       if isinstance(n, ast.Name)}
            if reached & params:
                out.add(node.name)
                break
    return out


def _helper_calls(tree: ast.AST, helpers: set[str]) -> list[ast.Call]:
    """Call sites of this module's own parse helpers."""
    return [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in helpers
    ]


def _parser_calls(tree: ast.AST) -> list[ast.Call]:
    """Every `yaml.safe_load` / `json.load` / `json.loads` call in a module.

    Matched on the attribute pair rather than the exact name, so `import yaml as
    _yaml` — which `distributor.py` actually does — is caught too. A gate that a
    rename walks past is not a gate.
    """
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        value = node.func.value
        if not isinstance(value, ast.Name):
            continue
        module = value.id.lstrip("_")
        if (module, node.func.attr) in _PARSERS:
            out.append(node)
    return out


def _assignments(scope: ast.AST) -> dict[str, ast.expr]:
    """`name -> the expression last assigned to it`, within one scope."""
    out: dict[str, ast.expr] = {}
    for node in ast.walk(scope):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
            out[node.target.id] = node.value
    return out


def _string_parts(node: ast.AST, names: dict[str, ast.expr], depth: int = 4) -> list[str]:
    """The string literals an expression is built from, left to right.

    Resolving names is the difference between a gate and a guess. `check.py`
    writes `config_path = dk_dir / "config.yaml"` and `dk_dir = project_root /
    ".dk"`, so the path never appears as one literal anywhere; a text scan of
    the parse statement sees `config_path.read_text()` and nothing else. Two
    hops of substitution turn that back into `.dk` + `config.yaml`.

    The same resolution is what stops `agents/goose.py` being reported: its
    parse reads `goose_config_path()` — `~/.config/goose/config.yaml`, a
    different file entirely — and the only reason a window-based scan flagged it
    was an error-message string three lines up that happens to mention
    `.dk/config.yaml`. Following the argument finds no literal at all, which is
    the right answer.
    """
    if depth <= 0:
        return []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Name):
        target = names.get(node.id)
        return _string_parts(target, names, depth - 1) if target is not None else []
    if isinstance(node, ast.BinOp):
        return (_string_parts(node.left, names, depth)
                + _string_parts(node.right, names, depth))
    if isinstance(node, ast.Attribute):
        return _string_parts(node.value, names, depth)
    if isinstance(node, ast.Call):
        parts = _string_parts(node.func, names, depth)
        for arg in node.args:
            parts += _string_parts(arg, names, depth)
        return parts
    return []


def _governed_path_read(call: ast.Call, names: dict[str, ast.expr]) -> str | None:
    """Which governed path this call parses, by following its argument."""
    parts: list[str] = []
    for arg in call.args:
        parts += _string_parts(arg, names)
    if not parts:
        return None
    joined = "/".join(p.strip("/") for p in parts if p)
    for rel in GOVERNED:
        if joined == rel or joined.endswith("/" + rel) or rel in parts:
            return rel
    return None


def _violations() -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    for path in sorted(SRC.rglob("*.py")):
        if "config" in path.relative_to(SRC).parts[:1]:
            continue
        text = path.read_text()
        tree = ast.parse(text)
        if not any(rel in text for rel in GOVERNED):
            continue
        helpers = _parse_helpers(tree)
        for scope in [tree] + [n for n in ast.walk(tree)
                               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            names = {**_assignments(tree), **_assignments(scope)}
            calls = [c for c in _parser_calls(scope) + _helper_calls(scope, helpers)
                     if getattr(c, "_scope", None) is None]
            for call in calls:
                rel = _governed_path_read(call, names)
                if rel and (str(path.relative_to(SRC)), call.lineno, rel) not in found:
                    found.append((str(path.relative_to(SRC)), call.lineno, rel))
    return found


def test_no_registered_config_file_is_parsed_outside_the_config_package():
    """The gate. Every governed path is read through `dkify.config.load`."""
    violations = _violations()
    assert not violations, (
        "these read a registered .dk config file without the registry — use "
        "`dkify.config.load` (Phase 2 gate, T028):\n"
        + "\n".join(f"  {f}:{line} reads {rel}" for f, line, rel in violations)
    )


def test_the_gate_can_actually_see_a_violation():
    """A gate nobody has watched fail is a gate nobody should trust."""
    tree = ast.parse(
        'import yaml\n'
        'GATES_REL = ".dk/gates.yaml"\n'
        'def read(root):\n'
        '    return yaml.safe_load((root / GATES_REL).read_text())\n'
    )
    call = _parser_calls(tree)[0]
    assert _governed_path_read(call, _assignments(tree)) == ".dk/gates.yaml"


def test_the_gate_sees_a_path_parsed_through_a_local_helper():
    """`routing.py`'s shape: the parse is in a helper, the path is at the call site.

    A scan of the parse statement alone finds nothing here, which is
    indistinguishable from there being nothing to find.
    """
    tree = ast.parse(
        'import yaml\n'
        'def _mapping(path):\n'
        '    return yaml.safe_load(path.read_text())\n'
        'def read(root):\n'
        '    return _mapping(root / ".dk/routing.yaml")\n'
    )
    helpers = _parse_helpers(tree)
    assert helpers == {"_mapping"}
    call = _helper_calls(tree, helpers)[0]
    assert _governed_path_read(call, _assignments(tree)) == ".dk/routing.yaml"


def test_the_gate_follows_a_path_built_across_two_assignments():
    """`check.py`'s shape: the path never appears as one literal anywhere."""
    tree = ast.parse(
        'import yaml\n'
        'def read(project_root):\n'
        '    dk_dir = project_root / ".dk"\n'
        '    config_path = dk_dir / "config.yaml"\n'
        '    return yaml.safe_load(config_path.read_text())\n'
    )
    fn = tree.body[1]
    call = _parser_calls(fn)[0]
    assert _governed_path_read(call, _assignments(fn)) == ".dk/config.yaml"


def test_the_gate_does_not_flag_a_different_file_with_the_same_basename():
    """`agents/goose.py` reads `~/.config/goose/config.yaml`, which is not ours.

    A window-based scan reported it, because an error message three lines
    earlier mentions `.dk/config.yaml`. Following the argument finds no literal
    at all, which is the right answer — and this test is why that stays true.
    """
    tree = ast.parse(
        'import yaml\n'
        'def read():\n'
        '    # raise UnsupportedInvocation("goose.model requires .dk/config.yaml")\n'
        '    path = goose_config_path()\n'
        '    return yaml.safe_load(path.read_text())\n'
    )
    fn = tree.body[1]
    call = _parser_calls(fn)[0]
    assert _governed_path_read(call, _assignments(fn)) is None


def test_record_stores_are_exempt_and_still_registered():
    """The exemption is narrow and checked, not a hole somebody widened."""
    registered = {e.rel for e in REGISTRY}
    assert RECORD_STORES <= registered
    assert not (RECORD_STORES & GOVERNED)
