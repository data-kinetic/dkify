"""Shared pytest fixtures for the gtm runtime.

Tests must never write into the real pack. `write_facts_md` / `write_facts_json` both resolve
their output through `ctx().root`, so that is the single monkeypatch point.

This matters more than it looks. In the deployment these suites came from, a smoke test once ran
a full audit unpatched and regenerated the repo's real committed audit document from four fixture
transactions. The ledger writers here are the same hazard with a shorter fuse, because `FACTS.md`
is committed.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

# The gtm package lives one level up; the shared `dk_runtime` base is vendored at
# `.dk/runtime-base` and is normally added to PYTHONPATH by setup-runtime.sh. It is added here
# too so a collection error is never mistaken for a defect in that bootstrap.
_TESTS = Path(__file__).resolve().parent
_RUNTIME = _TESTS.parent


# The repo root, found by walking up for `.dk/config.yaml` rather than counting levels. It was
# `_RUNTIME.parent.parent` in the deployment, which is the repo root while a pack sits at
# `.dk-<slug>/runtime/tests/` and becomes `.dk/packs/` the moment the pack moves one level
# deeper — so every path built on it resolved inside the tree it was meant to be above
# (`.dk/packs/.dk/packs/gtm/data/`). `.dk/config.yaml` is the one marker true in BOTH layouts.
def _find_repo_root(start: Path) -> Path:
    for parent in [start, *start.parents]:
        if (parent / ".dk" / "config.yaml").exists():
            return parent
    raise RuntimeError(f"no .dk/config.yaml above {start}")


REPO = _find_repo_root(_TESTS)
for _p in (_TESTS, _RUNTIME, REPO / ".dk" / "runtime-base"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


@pytest.fixture
def sandboxed(tmp_path, monkeypatch):
    """Redirect the ledger writers at a temp pack root. Yields that root.

    `canonical_facts()` still reads the real config and the real model — the figures under
    test are the live ones. Only the *writes* are diverted.
    """
    from gtm import validate

    monkeypatch.setattr(validate, "ctx", lambda: SimpleNamespace(root=tmp_path))
    _ensure_declared_inputs(monkeypatch)
    return tmp_path


@pytest.fixture
def declared_inputs(monkeypatch):
    """Supply the target universe to a test that does not use `sandboxed`.

    Applied BEFORE a test does its own patching, so a test starving `target_universe` on purpose
    still wins — monkeypatch applies in order.
    """
    _ensure_declared_inputs(monkeypatch)


def _ensure_declared_inputs(monkeypatch):
    """Supply the declared target universe when the project does not have one.

    `write_facts_json` refuses when `sources.customer_intelligence` is enabled and cannot be
    read — the guard added after five figures were published from a missing input. It is doing
    its job, and it fires on CI and on any fresh clone, because the universe artifact is
    gitignored.

    That would make these tests depend on a file that exists on one laptop. A suite that passes
    only where the data happens to be is not testing the code, and the whole point of the guard
    is that it SHOULD fire on a fresh clone — so the fixture supplies the input rather than the
    guard being relaxed. Tests that are ABOUT the absent case monkeypatch `ci` themselves and
    override this.

    Config decides whether the universe is declared at all. With
    `sources.customer_intelligence.enabled: false` (the shipped default) there is nothing to
    supply and nothing to refuse, but the stub still goes in: `canonical_tables()` derives
    `target_universe` from it, and several cases below assert on the full set of sections.
    """
    from gtm import ci, forecast

    if forecast.compute().get("ci_drivers"):
        return                            # a real universe is present; use it

    # The universe shape `canonical_tables` reads off it, not a token dict — it does
    # `uni["account_count"]`, so a thin stub swaps one failure mode for another.
    monkeypatch.setattr(ci, "load", lambda *a, **k: {
        "account_count": 147, "molecule_count": 401,
        "source": "test fixture — not a cited universe",
    })
    monkeypatch.setattr(ci, "drivers", lambda *a, **k: {
        "addressable_accounts": 54, "tierA_accounts": 22,
        "runway_molecules_per_account": 3, "total_revenue_at_risk_musd": 4200,
        "account_count": 147, "molecule_count": 401, "loe_present": True,
        "source": "test fixture — not a cited universe",
    })
