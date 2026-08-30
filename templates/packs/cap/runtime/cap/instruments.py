"""[TYPED] Convertible instruments — MFN resolution and note interest accrual.

Ported from `dk-cap-table/src/engine/instruments/{mfn,note}.ts`.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace

from .types import ConvertibleNote, DayCount, SAFE

__all__ = ["resolve_mfn", "accrue_note", "day_count_fraction", "AccrualResult"]


# ── MFN ──────────────────────────────────────────────────────────────────────

def resolve_mfn(safes: list[SAFE]) -> tuple[list[SAFE], list[str]]:
    """Re-rate MFN SAFEs to the best terms granted to any non-MFN SAFE.

    "Best" means most investor-favourable: the lowest cap, the highest discount. The rewrite
    is returned as a new list and every change emits a warning — an MFN re-rate silently
    changes what a holder owns, and a change nobody is told about is one nobody can audit.
    """
    warnings: list[str] = []
    if not any(s.mfn for s in safes):
        return safes, warnings

    comparables = [s for s in safes if not s.mfn]
    caps = [s.valuation_cap for s in comparables if s.valuation_cap is not None]
    discounts = [s.discount for s in comparables if s.discount is not None]
    best_cap = min(caps) if caps else None
    best_discount = max(discounts) if discounts else None

    rewritten: list[SAFE] = []
    for s in safes:
        if not s.mfn:
            rewritten.append(s)
            continue
        nxt = replace(s)
        if best_cap is not None and (nxt.valuation_cap is None or best_cap < nxt.valuation_cap):
            nxt.valuation_cap = best_cap
            warnings.append(f"MFN: SAFE {s.id} re-rated to valuation cap {best_cap}")
        if best_discount is not None and (nxt.discount is None or best_discount > nxt.discount):
            nxt.discount = best_discount
            warnings.append(f"MFN: SAFE {s.id} re-rated to discount {best_discount}")
        rewritten.append(nxt)

    return rewritten, warnings


# ── Notes ────────────────────────────────────────────────────────────────────

def _parse(d: str) -> dt.date:
    return dt.date.fromisoformat(d)


def day_count_fraction(start: str, end: str, day_count: DayCount = "ACT/365") -> float:
    """Year fraction between two ISO dates under the given convention.

    ACT/360 yields a *larger* fraction than ACT/365 over the same period — the denominator is
    the shorter year — so the convention is not a formatting detail, it changes the money.
    """
    a, b = _parse(start), _parse(end)
    if day_count == "30/360":
        d1 = min(a.day, 30)
        d2 = min(b.day, 30) if a.day >= 30 else b.day
        days = (b.year - a.year) * 360 + (b.month - a.month) * 30 + (d2 - d1)
        return days / 360
    actual_days = (b - a).days
    return actual_days / (360 if day_count == "ACT/360" else 365)


@dataclass(frozen=True)
class AccrualResult:
    amount: float           # principal + interest at conversion
    accrued_interest: float
    past_maturity: bool


def accrue_note(note: ConvertibleNote, conversion_date: str) -> AccrualResult:
    """Accrue interest to the conversion date.

    Past maturity is reported rather than raised: converting a matured note is routine, but it
    is a fact about the instrument that should reach the round's warnings.
    """
    t = day_count_fraction(note.issue_date, conversion_date, note.day_count)
    if note.compounding == "annual":
        amount = note.principal * (1 + note.interest_rate) ** t
    else:
        amount = note.principal * (1 + note.interest_rate * t)

    past_maturity = (note.maturity_date is not None
                     and _parse(conversion_date) > _parse(note.maturity_date))
    return AccrualResult(amount=amount, accrued_interest=amount - note.principal,
                         past_maturity=past_maturity)
