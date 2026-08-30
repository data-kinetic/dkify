"""[TYPED] Event dispatcher — folds a single event onto a state.

Ported from `dk-cap-table/src/engine/events.ts`. Genesis is applied at build time by
`state.genesis_state`, not folded, so it is a no-op here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

from .priced_round import apply_priced_round
from .secondary import apply_secondary
from .types import (
    CapTableEvent, CapTableState, GenesisEvent, IssueSecurityEvent, PoolAdjustmentEvent,
    PricedRoundEvent, RoundOutcome, SecondaryEvent,
)

__all__ = ["apply_event", "ApplyResult"]


@dataclass
class ApplyResult:
    state: CapTableState
    warnings: list[str]
    outcome: Optional[RoundOutcome] = None


def apply_event(state: CapTableState, ev: CapTableEvent) -> ApplyResult:
    if isinstance(ev, GenesisEvent):
        return ApplyResult(state=state, warnings=[])

    if isinstance(ev, PricedRoundEvent):
        r = apply_priced_round(state, ev)
        return ApplyResult(state=r.state, warnings=r.warnings, outcome=r.outcome)

    if isinstance(ev, SecondaryEvent):
        next_state, warnings = apply_secondary(state, ev)
        return ApplyResult(state=next_state, warnings=warnings)

    if isinstance(ev, PoolAdjustmentEvent):
        pool = state.pools.get(ev.pool_id)
        if not pool:
            return ApplyResult(state=state,
                               warnings=[f"pool-adjust: unknown pool {ev.pool_id}"])
        pools = {pid: replace(p) for pid, p in state.pools.items()}
        pools[ev.pool_id].authorized_shares = max(
            0, pool.authorized_shares + ev.delta_authorized)
        return ApplyResult(state=replace(state, as_of=ev.date, pools=pools), warnings=[])

    if isinstance(ev, IssueSecurityEvent):
        return ApplyResult(
            state=replace(state, as_of=ev.date, lots=[*state.lots, replace(ev.lot)]),
            warnings=[])

    # Not a fallthrough to "ignore": an event type the fold does not understand would be
    # silently dropped from the cap table, which is a share count that quietly does not exist.
    raise TypeError(f"unhandled cap-table event: {type(ev).__name__}")
