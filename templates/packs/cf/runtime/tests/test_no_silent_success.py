"""No error handler returns a value a caller cannot tell from success.

The defect, stated once: when a read fails and the handler returns `0`, `[]` or `True`, the
caller receives a perfectly ordinary answer. Nothing downstream can distinguish "there were
no rows" from "the query raised and we made up a zero" — and the made-up zero is the more
reassuring of the two, so it survives review. In a finance pack, that is a report stating a
number nobody computed.

Every instance of this in the deployment this pack came from looked fine in review. One
returned `0` for any exception while counting rows, so a corrupt database read as an empty
table and the connector got the blame. One swallowed an API error and left the previous run's
count in place, so an outage rendered as perfect agreement. One returned `0.0` for an
unparseable amount, and `$0.00` is an ordinary thing for a ledger line to hold.

**What counts as success-shaped.** A value that is also a legitimate result: numeric zero, an
empty collection, an empty string, `True`. `None` is deliberately *not* on the list — a parser
returning `None` for an unparseable date is saying "no date", and every caller of those
helpers checks. `False` is not either, when the function's job is to answer a yes/no question:
a `reachable()` returning `False` because the connection failed is exactly right.

**Every remaining handler is reviewed, not tolerated.** `REVIEWED` names each one with the
reason it is safe. An unlisted handler fails the suite; a listed one that no longer exists
fails it too, because a registry entry protects nothing and reads as though something was
considered.
"""
from __future__ import annotations

import ast
from pathlib import Path

import cf

#: The package under test, from its own `__file__` — the code the suite actually imported,
#: on either pack layout, without counting directory levels to find it.
CF_SOURCE = Path(cf.__file__).resolve().parent


# ─── What "success-shaped" means ─────────────────────────────────────────────

def _is_success_shaped(node: ast.AST | None) -> bool:
    """True when this returned value is indistinguishable from a real result."""
    if node is None:
        return False                                  # bare `return` — no value claimed
    if isinstance(node, ast.Constant):
        value = node.value
        # Identity, not equality. `False == 0` and `True == 1` in Python, so a membership
        # test against `(0, 0.0, "", True)` matches `False` — which is the one boolean that
        # is usually right, because it answers a question rather than faking a result. The
        # first draft of this check had exactly that bug.
        if value is True:
            return True
        if value is False or value is None:
            # `None` says "no answer" and callers check it; `False` answers a question.
            return False
        return isinstance(value, (int, float, str)) and not value
    if isinstance(node, (ast.List, ast.Dict, ast.Set, ast.Tuple)):
        return not node.elts if hasattr(node, "elts") else not node.keys
    return False


def _swallows(handler: ast.ExceptHandler) -> str | None:
    """How this handler hides the error, or None if it does not."""
    body = handler.body
    if len(body) == 1 and isinstance(body[0], ast.Pass):
        return "pass"
    if len(body) == 1 and isinstance(body[0], ast.Continue):
        return "continue"
    for statement in body:
        if isinstance(statement, ast.Return) and _is_success_shaped(statement.value):
            return f"return {ast.unparse(statement.value)}"
    return None


def _handlers() -> dict[str, str]:
    """`module.py:line` -> how it swallows, for every handler in the package."""
    found = {}
    for path in sorted(CF_SOURCE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ExceptHandler):
                how = _swallows(node)
                if how:
                    found[f"{path.name}:{node.lineno}"] = how
    return found


# ─── Reviewed handlers ───────────────────────────────────────────────────────

#: Every handler that returns a success-shaped value and is nonetheless correct, with the
#: reason. Keyed by module, not by line number, which moves.
#:
#: Empty as shipped, and that is the state to keep it in. An entry here is a claim that
#: failure is *safe*, not that it is tolerable — in the deployment, the same scan found five
#: handlers and four of them were repaired rather than excused.
REVIEWED: dict[str, str] = {}


def test_no_handler_returns_a_success_shaped_value():
    """An unlisted handler is not necessarily wrong — it is unreviewed, which for this defect
    class is the same thing, because every instance of it looked fine in review."""
    unreviewed = {where: how for where, how in _handlers().items()
                  if where.split(":")[0] not in REVIEWED}

    assert not unreviewed, (
        "these handlers return a value a caller cannot tell from success:\n  "
        + "\n  ".join(f"{where}  ->  {how}" for where, how in sorted(unreviewed.items()))
        + "\n\nFix it so failure is distinguishable, or add the module to REVIEWED with the "
          "reason it is safe."
    )


def test_the_scanner_recognises_the_shapes_it_claims_to():
    """Guards the test above against passing because the scanner sees nothing — which is its
    normal state on a clean package, and therefore indistinguishable from a broken scanner.
    Every entry here is a real shape from this codebase's history."""
    cases = {
        "try:\n    x()\nexcept Exception:\n    return 0": "return 0",
        "try:\n    x()\nexcept Exception:\n    return 0.0": "return 0.0",
        "try:\n    x()\nexcept Exception:\n    return []": "return []",
        "try:\n    x()\nexcept Exception:\n    return {}": "return {}",
        "try:\n    x()\nexcept Exception:\n    return True": "return True",
        "try:\n    x()\nexcept Exception:\n    return ''": "return ''",
        "try:\n    x()\nexcept Exception:\n    pass": "pass",
        "for _ in []:\n    try:\n        x()\n    except Exception:\n        continue":
            "continue",
    }
    for source, expected in cases.items():
        handler = next(n for n in ast.walk(ast.parse(source))
                       if isinstance(n, ast.ExceptHandler))
        assert _swallows(handler) == expected, source


def test_the_scanner_allows_the_shapes_that_are_honest():
    """The other half: a scanner that flagged everything would force a REVIEWED entry for
    every handler in the package, and the registry would stop meaning anything."""
    honest = [
        "try:\n    x()\nexcept Exception:\n    return None",      # "no answer"
        "try:\n    x()\nexcept Exception:\n    return False",     # answers a question
        "try:\n    x()\nexcept Exception:\n    raise",
        "try:\n    x()\nexcept Exception as e:\n    raise RuntimeError from e",
        "try:\n    x()\nexcept Exception:\n    return {'status': 'ERROR'}",
        "try:\n    x()\nexcept Exception:\n    log.warning('x'); raise",
    ]
    for source in honest:
        handler = next(n for n in ast.walk(ast.parse(source))
                       if isinstance(n, ast.ExceptHandler))
        assert _swallows(handler) is None, source


def test_the_scanner_reads_every_module():
    """A glob that matched nothing would make the gate vacuous without failing."""
    scanned = {path.name for path in CF_SOURCE.glob("*.py")}

    assert "store.py" in scanned and len(scanned) > 5, sorted(scanned)


def test_every_reviewed_entry_still_has_a_handler():
    """A registry entry for a handler that no longer exists protects nothing and reads as
    though something was considered."""
    modules = {where.split(":")[0] for where in _handlers()}
    stale = sorted(set(REVIEWED) - modules)

    assert not stale, f"REVIEWED names modules with no such handler: {stale}"
