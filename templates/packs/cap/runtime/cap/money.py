"""[TYPED] Rounding and numeric helpers.

Shares are integers. Money and prices are carried as high-precision floats internally and
share counts are floored or rounded explicitly at issuance, then reconciled within tolerance
by the tests. Ported from `dk-cap-table/src/engine/money.ts`.
"""
from __future__ import annotations

import math

__all__ = ["floor_shares", "round_shares", "round_money", "safe_div", "approx_equal"]


def floor_shares(x: float) -> int:
    """Floor to an integer share count. Non-finite and negative inputs clamp to 0."""
    if not math.isfinite(x) or x <= 0:
        return 0
    return math.floor(x + 1e-9)  # nudge past float dust sitting just below an integer


def round_shares(x: float) -> int:
    """Round to the nearest integer share count.

    Deliberately *not* Python's `round()`, which is banker's rounding: `round(0.5) == 0` and
    `round(1.5) == 2`. The TypeScript this ports from uses `Math.round`, which is round-half-up,
    and a half-share landing differently in the two implementations would move a conversion by
    one share and put the reconciliation tests out by a cent.
    """
    if not math.isfinite(x) or x <= 0:
        return 0
    return math.floor(x + 0.5)


def round_money(x: float) -> float:
    """Round money to cents."""
    return math.floor(x * 100 + 0.5) / 100


def safe_div(a: float, b: float) -> float:
    """Division that returns 0 when the denominator is ~0.

    The fixed-point iteration divides by quantities that are legitimately zero on the first
    pass (an empty cap table has no shares), and a `ZeroDivisionError` there would be a crash
    in a case the algorithm handles by construction.
    """
    if not math.isfinite(b) or abs(b) < 1e-12:
        return 0.0
    return a / b


def approx_equal(a: float, b: float, rel: float = 1e-6, abs_: float = 1e-6) -> bool:
    """Approximate equality with both a relative and an absolute tolerance."""
    diff = abs(a - b)
    if diff <= abs_:
        return True
    return diff <= rel * max(abs(a), abs(b))
