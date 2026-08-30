"""Fixtures for the vendored `dk_runtime` suites (facts, report, paths).

Imported by the modules that need them via `pytest_plugins`; not named `conftest.py` because
these fixtures only make sense for the three ported suites and putting them in the package-wide
conftest would put a `sys.path` mutation in front of every other test.

`dk_runtime.facts` caches parsed ledgers by path, so any test that rewrites a feed on disk must
clear the cache or the next assertion is made against the previous test's data. `write_ledger`
does it for you, and the autouse fixture covers everyone else.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

#: The vendored tree as it ships, not as it lands in a project — these suites test the template.
#: `parents[2]` is the repo root from `tests/runtime/conftest.py`.
RUNTIME_BASE = Path(__file__).resolve().parents[2] / "templates" / "scaffold-runtime-base"
if str(RUNTIME_BASE) not in sys.path:
    sys.path.insert(0, str(RUNTIME_BASE))

_FRESH = object()  # sentinel: "today", so the default feed is never accidentally stale


@pytest.fixture
def write_ledger(tmp_path):
    """Write a ledger envelope to a temp path and return the path.

    The default stamp is today, so a test that is not about staleness never trips over it.
    `generated` may be passed as `None` to omit the stamp entirely, which is a different feed
    defect from a stamp that is present and unreadable.
    """
    from dk_runtime import facts

    def write(
        filename: str = "facts.json",
        *,
        generated: str | None = _FRESH,
        entity: str | None = "Example Corp",
        figures: dict | None = None,
        raw: object = None,
        **sections,
    ) -> Path:
        path = tmp_path / filename
        stamp = dt.date.today().isoformat() if generated is _FRESH else generated
        if raw is not None:  # malformed-envelope tests write bytes directly
            path.write_text(raw if isinstance(raw, str) else json.dumps(raw))
        else:
            payload: dict = {"figures": figures if figures is not None else {}, **sections}
            if stamp is not None:
                payload["generated"] = stamp
            if entity is not None:
                payload["entity"] = entity
            path.write_text(json.dumps(payload))
        facts.cache_clear()
        return path

    yield write
    facts.cache_clear()


@pytest.fixture(autouse=True)
def _clear_ledger_cache():
    """No test inherits another's parsed ledgers."""
    from dk_runtime import facts

    facts.cache_clear()
    yield
    facts.cache_clear()
