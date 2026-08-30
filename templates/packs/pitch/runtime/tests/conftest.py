"""Shared pytest fixtures for the pitch runtime.

The parsed ledger is cached by path (`dk_runtime.facts` keeps one parse per file), so any test
that rewrites the feed on disk must clear it — otherwise the second test in a module silently
asserts against the first one's data. `feed` does the clearing for you, through
`bridge.load.cache_clear()`, which is the pack-facing name for that reset.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
_RUNTIME = _TESTS.parent


# The repo root, found by walking up for `.dk/config.yaml` rather than counting levels. It was
# `_RUNTIME.parent.parent` in the deployment, which is the repo root while a pack sits at
# `.dk-<slug>/runtime/tests/` and becomes `.dk/packs/` the moment the pack moves one level
# deeper — so every path built on it resolved inside the tree it was meant to be above.
# `.dk/config.yaml` is the one marker true in BOTH layouts; the PACK root is never computed
# here at all, because `pitch._ctx` already resolves it through the shared `find_pack_root`.
def _find_repo_root(start: Path) -> Path:
    for parent in [start, *start.parents]:
        if (parent / ".dk" / "config.yaml").exists():
            return parent
    raise RuntimeError(f"no .dk/config.yaml above {start}")


REPO = _find_repo_root(_TESTS)
for _p in (_TESTS, _RUNTIME, REPO / ".dk" / "runtime-base"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


#: Sentinel for "stamp it today". Distinct from None, which means "no stamp".
_FRESH = object()


@pytest.fixture
def feed(tmp_path, monkeypatch):
    """Write a facts.json feed at a temp path and point the bridge at it.

    Returns a writer taking the `generated` stamp and any figures, so a test reads as the
    thing it is checking rather than as JSON plumbing. `raw` writes the file's bytes verbatim
    instead, which is the only way to hand the bridge a feed that is not valid JSON.

    Both `_ctx.resolve` (the module the bridge imports FROM) and `bridge.resolve` (the name it
    imported) are redirected. Patching only the first leaves the already-bound name pointing at
    the project's real feed, which is how a "sandboxed" test comes to assert against committed
    data.
    """
    from pitch import _ctx as ctx_mod, bridge

    def write(generated=_FRESH, figures=None, *, raw=None, **extra):
        # Default to TODAY, not a literal. This default used to be the string "2026-08-09",
        # which meant every caller that did not pass `generated` got a stamp that aged past
        # the 7-day freshness window a week after the fixture was written — and
        # `test_a_complete_feed_produces_no_section_warnings`, which asserts warnings() is
        # EMPTY, therefore passed only during that week and failed silently forever after.
        # The docstring above already says the section cases want a fresh feed; this makes
        # the code agree with it. `None` is not available as the sentinel: a caller passes
        # it deliberately to test a feed with no stamp at all.
        if generated is _FRESH:
            generated = dt.date.today().isoformat()
        path = tmp_path / "facts.json"
        if raw is not None:
            path.write_text(raw)
        else:
            payload = {"generated": generated, "entity": "Example Corp",
                       "figures": figures if figures is not None else {}, **extra}
            path.write_text(json.dumps(payload))
        monkeypatch.setattr(ctx_mod, "resolve", lambda rel: path)
        monkeypatch.setattr(bridge, "resolve", lambda rel: path, raising=False)
        bridge.load.cache_clear()
        return path

    yield write
    bridge.load.cache_clear()
