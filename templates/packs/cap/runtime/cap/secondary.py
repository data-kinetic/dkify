"""[TYPED] Secondary / tender transaction.

Transfers issued shares from seller to buyer. No new shares are created — pure ownership
reallocation, no dilution. Ported from `dk-cap-table/src/engine/rounds/secondary.ts`.
"""
from __future__ import annotations

from dataclasses import replace

from .types import CapTableState, SecondaryEvent, SecurityLot

__all__ = ["apply_secondary"]


def apply_secondary(state: CapTableState,
                    ev: SecondaryEvent) -> tuple[CapTableState, list[str]]:
    """Move `ev.shares` from seller to buyer, drawing down the seller's lots in order.

    A transfer larger than the seller's holding is refused with a warning rather than
    clamped or allowed: completing it would manufacture shares, which reads as a secondary
    but is a silent dilution of everyone not in the trade.
    """
    seller_lots = [lot for lot in state.lots
                   if lot.holder_id == ev.seller_id and lot.share_class_id == ev.share_class_id]
    available = sum(lot.shares for lot in seller_lots)
    if available < ev.shares:
        return state, [
            f"Secondary {ev.id}: seller {ev.seller_id} holds {available} of "
            f"{ev.share_class_id}, cannot transfer {ev.shares}"]

    remaining = ev.shares
    next_lots: list[SecurityLot] = []
    for lot in state.lots:
        if (remaining > 0 and lot.holder_id == ev.seller_id
                and lot.share_class_id == ev.share_class_id):
            take = min(remaining, lot.shares)
            remaining -= take
            if lot.shares - take > 0:
                next_lots.append(replace(lot, shares=lot.shares - take))
        else:
            next_lots.append(replace(lot))

    next_lots.append(SecurityLot(
        id=f"{ev.id}-buyer", holder_id=ev.buyer_id, share_class_id=ev.share_class_id,
        shares=ev.shares, price_per_share=ev.price_per_share, issued_on=ev.date,
        source={"type": "secondary", "ref_id": ev.id}))

    return replace(state, as_of=ev.date, lots=next_lots), []
