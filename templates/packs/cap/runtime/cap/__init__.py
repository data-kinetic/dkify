"""cap — cap-table engine for the dkify `.dk/packs/cap` pack.

A Python port of the `dk-cap-table` TypeScript engine: SAFE and note conversion, option-pool
shuffle, priced-round pricing by fixed point, secondaries, and the inverse solver.

Pure computation. No database, no network, no filesystem writes — the only read is the
scenario store under `.dk/packs/cap/scenarios/`.
"""
from __future__ import annotations

__all__ = ["build_cap_table", "load_scenario", "list_scenarios"]


def __getattr__(name):
    # Lazy re-exports so `import cap` stays cheap and free of import cycles.
    if name == "build_cap_table":
        from .captable import build_cap_table
        return build_cap_table
    if name in ("load_scenario", "list_scenarios"):
        from . import scenario
        return getattr(scenario, name)
    raise AttributeError(name)
