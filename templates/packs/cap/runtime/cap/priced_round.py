"""[TYPED] Priced-round solver — the heart of the engine.

Resolves the mutual dependency between price-per-share, option-pool size, and SAFE/note
conversion by a fixed-point iteration on PPS. Ported from
`dk-cap-table/src/engine/rounds/pricedRound.ts`.

Model — all share counts are pre-new-money totals unless noted:

    I         issued shares (constant)
    E         existing option-pool authorised (constant)
    FD_pre    I + E, the denominator for pre-money instrument cap prices
    P         Σ ownership-pct of post-money SAFEs converting on the CAP path; each owns
              p = investment / cap of the post-money capitalisation
    S_other   Σ shares of pre-money SAFEs, notes, and discount-path post-money SAFEs
    Z         pre-new-money capitalisation (issued + pool + all converted)
    PPS       preMoney / Z
    newShares newMoney / PPS
    postFD    Z + newShares

Why it has to iterate: PPS depends on Z, Z depends on how many shares the convertibles take,
and how many they take depends on PPS. Each is defined in terms of the others, so the solution
is a fixed point rather than a formula.

Pre-money pool (the lead-friendly case, and the one the deck assumes): the pool sits inside Z,
sized to `target` of post-round FD, so the new investor's percentage is exactly
newMoney/postMoney.

    Z = (I + target·newShares + S_other) / (1 − P − target)

Post-money pool: carved from post, diluting everyone including the new money.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .instruments import accrue_note, resolve_mfn
from .money import round_shares, safe_div
from .state import outstanding_shares
from .types import (
    CapTableState, ConversionDetail, PoolOutcome, PricedRoundEvent, RoundOutcome,
    SecurityLot, Stakeholder,
)

__all__ = ["apply_priced_round", "PricedRoundResult"]

#: Iteration cap. Convergence is typically reached in well under 20 passes; this is a
#: runaway backstop, not an expected limit.
MAX_ITERATIONS = 500
#: Below this relative change the fixed point is considered solved.
CONVERGENCE_TOLERANCE = 1e-13
#: Above this, the round is reported as unconverged rather than quietly returning an
#: approximation — an ownership table nobody was told is approximate is the failure mode.
WARN_RESIDUAL = 1e-9


def _resolve_price(round_: PricedRoundEvent) -> tuple[float, float, float]:
    """Return (pre_money, post_money, new_money) from whichever driver the round declares."""
    new_money = round_.new_money
    driver = round_.driver
    kind = driver["kind"]
    if kind == "pre-money":
        pre = driver["pre_money"]
        return pre, pre + new_money, new_money
    if kind == "post-money":
        post = driver["post_money"]
        return post - new_money, post, new_money
    if kind == "new-investor-pct":
        post = safe_div(new_money, driver["pct"])
        return post - new_money, post, new_money
    raise ValueError(f"unknown price driver {kind!r} — expected pre-money, post-money, "
                     f"or new-investor-pct")


@dataclass
class _Converter:
    kind: str                    # "safe" | "note"
    id: str
    holder_id: str
    amount: float
    safe: object = None          # the SAFE, when kind == "safe"
    cap: float = None
    discount: float = None
    cap_basis: str = "pre"
    accrued_interest: float = 0.0


def _classify(converters, pps, z, pre_money, fd_pre):
    """Compute P, S_other and per-converter detail at a given (PPS, Z).

    Called inside the iteration *and* once more at the end with the settled values, because
    which basis wins can change as PPS moves — a cap that binds at a low price stops binding
    at a high one.
    """
    total_pct = 0.0        # P
    s_other = 0.0
    details = []

    for c in converters:
        if c.kind == "safe":
            s = c.safe
            inv = s.investment
            d = s.discount or 0.0
            if s.type == "post-money":
                has_cap = s.valuation_cap is not None
                has_disc = s.discount is not None
                # The cap path wins only if the cap is below the discounted round valuation.
                cap_wins = has_cap and (not has_disc or s.valuation_cap < pre_money * (1 - d))
                if cap_wins:
                    p = safe_div(inv, s.valuation_cap)
                    total_pct += p
                    details.append(dict(id=s.id, holder_id=s.holder_id, kind="safe-post",
                                        basis="cap", shares=p * z,
                                        price=safe_div(inv, p * z), pct_of_post=p))
                else:
                    price = pps * (1 - d) if has_disc else pps
                    shares = safe_div(inv, price)
                    s_other += shares
                    details.append(dict(id=s.id, holder_id=s.holder_id, kind="safe-post",
                                        basis="discount" if has_disc else "price",
                                        shares=shares, price=price))
            else:
                cap_price = (safe_div(s.valuation_cap, fd_pre)
                             if s.valuation_cap is not None else math.inf)
                disc_price = pps * (1 - d) if s.discount is not None else math.inf
                price = min(cap_price, disc_price)
                if not math.isfinite(price):
                    price, basis = pps, "price"
                else:
                    basis = "cap" if cap_price <= disc_price else "discount"
                shares = safe_div(inv, price)
                s_other += shares
                details.append(dict(id=s.id, holder_id=s.holder_id, kind="safe-pre",
                                    basis=basis, shares=shares, price=price))
        else:
            denom = z if c.cap_basis == "post" else fd_pre
            cap_price = safe_div(c.cap, denom) if c.cap is not None else math.inf
            disc_price = pps * (1 - c.discount) if c.discount is not None else math.inf
            price = min(cap_price, disc_price)
            if not math.isfinite(price):
                price, basis = pps, "price"
            else:
                basis = "cap" if cap_price <= disc_price else "discount"
            shares = safe_div(c.amount, price)
            s_other += shares
            details.append(dict(id=c.id, holder_id=c.holder_id, kind="note", basis=basis,
                                shares=shares, price=price,
                                accrued_interest=c.accrued_interest))

    return total_pct, s_other, details


@dataclass
class PricedRoundResult:
    state: CapTableState
    outcome: RoundOutcome
    warnings: list[str]


def apply_priced_round(state: CapTableState, round_: PricedRoundEvent) -> PricedRoundResult:
    warnings: list[str] = []
    pre_money, post_money, new_money = _resolve_price(round_)

    issued = outstanding_shares(state)
    existing_pool = sum(p.authorized_shares for p in state.pools.values())
    fd_pre = issued + existing_pool

    # ── Gather and normalise converters ──────────────────────────────────────
    safes = list(state.open_safes) if round_.convert_outstanding else []
    if safes:
        safes, mfn_warnings = resolve_mfn(safes)
        warnings.extend(mfn_warnings)

    converters = [_Converter(kind="safe", id=s.id, holder_id=s.holder_id,
                             amount=s.investment, safe=s) for s in safes]
    if round_.convert_outstanding:
        for note in state.open_notes:
            acc = accrue_note(note, round_.date)
            if acc.past_maturity:
                warnings.append(
                    f"Note {note.id} converted past maturity {note.maturity_date}")
            converters.append(_Converter(
                kind="note", id=note.id, holder_id=note.holder_id, amount=acc.amount,
                cap=note.valuation_cap, discount=note.discount,
                cap_basis=note.cap_basis, accrued_interest=acc.accrued_interest))

    target = (round_.pool or {}).get("target_post_round_pct", 0.0)
    pool_timing = (round_.pool or {}).get("timing", "pre-money")

    # ── Fixed-point iteration on PPS ─────────────────────────────────────────
    pps = safe_div(pre_money, fd_pre or 1)
    z = fd_pre
    iterations = 0
    residual = math.inf
    while iterations < MAX_ITERATIONS:
        new_shares_exact = safe_div(new_money, pps)
        total_pct, s_other, _ = _classify(converters, pps, z, pre_money, fd_pre)

        if round_.pool and pool_timing == "pre-money":
            cand_z = safe_div(issued + target * new_shares_exact + s_other,
                              1 - total_pct - target)
            cand_pool_after = target * (cand_z + new_shares_exact)
            # If the existing pool already exceeds the target there is no top-up: it simply
            # sits in the pre-money base. Without this branch a 3M pool against a 10% target
            # would be "topped up" by a negative number.
            next_z = (cand_z if cand_pool_after >= existing_pool
                      else safe_div(issued + existing_pool + s_other, 1 - total_pct))
        else:
            next_z = safe_div(issued + existing_pool + s_other, 1 - total_pct)

        next_pps = safe_div(pre_money, next_z)
        residual = safe_div(abs(next_pps - pps), pps or 1)
        z, pps = next_z, next_pps
        iterations += 1
        if residual < CONVERGENCE_TOLERANCE:
            break

    if residual >= WARN_RESIDUAL:
        warnings.append(
            f"Priced round {round_.id} did not fully converge (residual={residual})")

    # ── Finalise with integer share counts ───────────────────────────────────
    new_shares_exact = safe_div(new_money, pps)
    _, _, final_details = _classify(converters, pps, z, pre_money, fd_pre)

    if round_.pool and pool_timing == "pre-money":
        pool_after = max(target * (z + new_shares_exact), existing_pool)
    elif round_.pool and pool_timing == "post-money":
        post_fd0 = z + new_shares_exact
        delta = safe_div(target * post_fd0 - existing_pool, 1 - target)
        pool_after = existing_pool + max(0.0, delta)
    else:
        pool_after = existing_pool
    delta_authorized = round_shares(max(0.0, pool_after - existing_pool))

    new_shares = round_shares(new_shares_exact)

    # ── Build lots for the converters ────────────────────────────────────────
    conversions: list[ConversionDetail] = []
    new_lots: list[SecurityLot] = []
    stakeholders = dict(state.stakeholders)
    for det in final_details:
        shares = round_shares(det["shares"])
        conversions.append(ConversionDetail(
            instrument_id=det["id"], kind=det["kind"], basis_used=det["basis"],
            conversion_price=det["price"], shares_issued=shares,
            accrued_interest=det.get("accrued_interest"),
            ownership_pct_of_post=det.get("pct_of_post")))
        if shares > 0:
            new_lots.append(SecurityLot(
                id=f"{round_.id}-conv-{det['id']}", holder_id=det["holder_id"],
                share_class_id=round_.share_class.id, shares=shares,
                price_per_share=det["price"], issued_on=round_.date,
                source={"type": "note" if det["kind"] == "note" else "safe",
                        "ref_id": det["id"]}))
            stakeholders.setdefault(det["holder_id"], Stakeholder(
                id=det["holder_id"], name=det["holder_id"], kind="investor"))

    if new_shares > 0:
        new_lots.append(SecurityLot(
            id=f"{round_.id}-newmoney", holder_id=round_.new_investor_id,
            share_class_id=round_.share_class.id, shares=new_shares,
            price_per_share=pps, issued_on=round_.date,
            source={"type": "round", "ref_id": round_.id}))
        stakeholders.setdefault(round_.new_investor_id, Stakeholder(
            id=round_.new_investor_id, name=round_.new_investor_id, kind="investor"))

    # ── Assemble the next state ──────────────────────────────────────────────
    pools = {pid: replace(p) for pid, p in state.pools.items()}
    if delta_authorized > 0:
        if pools:
            # Grow the first existing pool rather than creating a second. Two pools would
            # both count toward fully-diluted and the ownership table would still sum to
            # 100%, so the duplication would not show up anywhere a reader would catch it.
            pid = next(iter(pools))
            pools[pid].authorized_shares += delta_authorized
        else:
            pool = _new_pool(round_, delta_authorized)
            pools[pool.id] = pool

    share_classes = dict(state.share_classes)
    share_classes[round_.share_class.id] = round_.share_class

    next_state = CapTableState(
        as_of=round_.date,
        share_classes=share_classes,
        stakeholders=stakeholders,
        lots=[*state.lots, *new_lots],
        pools=pools,
        open_safes=[] if round_.convert_outstanding else state.open_safes,
        open_notes=[] if round_.convert_outstanding else state.open_notes,
    )

    conv_shares = sum(c.shares_issued for c in conversions)
    post_fd = issued + (existing_pool + delta_authorized) + conv_shares + new_shares
    outcome = RoundOutcome(
        round_id=round_.id,
        pre_money=pre_money,
        post_money=post_money,
        price_per_share=pps,
        new_shares=new_shares,
        new_investor_pct=safe_div(new_shares, post_fd),
        pool=PoolOutcome(added_shares=delta_authorized,
                         post_pct=safe_div(existing_pool + delta_authorized, post_fd),
                         timing=pool_timing),
        conversions=conversions,
        iterations=iterations,
        residual=residual,
    )
    return PricedRoundResult(state=next_state, outcome=outcome, warnings=warnings)


def _new_pool(round_: PricedRoundEvent, delta_authorized: int):
    from .types import OptionPool

    return OptionPool(id=f"{round_.id}-pool", share_class_id=round_.share_class.id,
                      authorized_shares=delta_authorized, granted_shares=0)
