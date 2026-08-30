"""[TYPED] Cap-table state construction and ownership maths.

State is built by folding events (see `events.py`). This module owns genesis construction and
the pure ownership computation that turns a state into per-holder outstanding / fully-diluted
rows. Ported from `dk-cap-table/src/engine/state.ts`.
"""
from __future__ import annotations

from dataclasses import replace

from .money import safe_div
from .types import CapTableState, GenesisEvent, OwnershipRow

__all__ = ["genesis_state", "outstanding_shares", "unissued_pool_shares",
           "fully_diluted_shares", "compute_ownership"]


def genesis_state(genesis: GenesisEvent) -> CapTableState:
    """Build the initial state. SAFEs and notes are attached separately by `build_cap_table`."""
    return CapTableState(
        as_of=genesis.date,
        share_classes={sc.id: sc for sc in genesis.share_classes},
        stakeholders={s.id: s for s in genesis.stakeholders},
        lots=[replace(lot) for lot in genesis.lots],
        pools={p.id: p for p in genesis.pools},
        open_safes=[],
        open_notes=[],
    )


def outstanding_shares(state: CapTableState) -> int:
    """Total issued shares across all lots."""
    return sum(lot.shares for lot in state.lots)


def unissued_pool_shares(state: CapTableState) -> int:
    """Pool capacity not yet granted, clamped at zero."""
    return sum(max(0, p.authorized_shares - p.granted_shares) for p in state.pools.values())


def fully_diluted_shares(state: CapTableState) -> int:
    """FD = issued shares + the entire authorised option pool (granted + available).

    Outstanding convertibles are deliberately NOT counted: a SAFE converts *into* a priced
    round, not before it, so including it here would show dilution that has not happened and
    understate every existing holder.
    """
    pool_authorized = sum(p.authorized_shares for p in state.pools.values())
    return outstanding_shares(state) + pool_authorized


def _issued_for(state: CapTableState, holder_id: str) -> int:
    return sum(lot.shares for lot in state.lots if lot.holder_id == holder_id)


def compute_ownership(state: CapTableState) -> list[OwnershipRow]:
    """Per-holder ownership rows, largest fully-diluted holding first.

    The pool's unissued capacity gets its own synthetic row rather than being dropped or
    spread across holders. Without it the fully-diluted column does not sum to 100%, and a
    column that does not sum to 100% is one nobody can check.
    """
    out_total = outstanding_shares(state)
    fd_total = fully_diluted_shares(state)

    rows: list[OwnershipRow] = []
    for holder_id in dict.fromkeys(lot.holder_id for lot in state.lots):
        holder = state.stakeholders.get(holder_id)
        issued = _issued_for(state, holder_id)
        rows.append(OwnershipRow(
            holder_id=holder_id,
            holder_name=holder.name if holder else holder_id,
            outstanding_shares=issued,
            fully_diluted_shares=issued,
            outstanding_pct=safe_div(issued, out_total),
            fully_diluted_pct=safe_div(issued, fd_total),
        ))

    pool_available = unissued_pool_shares(state)
    if pool_available > 0:
        rows.append(OwnershipRow(
            holder_id="__pool_available__",
            holder_name="Option pool (available)",
            outstanding_shares=0,
            fully_diluted_shares=pool_available,
            outstanding_pct=0.0,
            fully_diluted_pct=safe_div(pool_available, fd_total),
        ))

    rows.sort(key=lambda r: r.fully_diluted_shares, reverse=True)
    return rows
