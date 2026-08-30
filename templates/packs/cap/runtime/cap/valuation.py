"""[TYPED] Scenario-local ARR × multiple valuation, and runway/ARR forecast.

Ported from `dk-cap-table/src/engine/{valuation,forecast}/*.ts`.

**Scope, deliberately narrow.** `.dk/packs/gtm` owns the company's canonical valuation and forecast
figures and publishes them to `facts.json`; this module computes the same shapes *inside one
scenario*, so a scenario file that carries a `valuation` block can be reconciled against its
own priced round. Nothing here is published — one figure, one producer ([FALSF]). If a cap
scenario's implied valuation ever needs to leave this pack, it goes through the gtm ledger,
not around it.
"""
from __future__ import annotations

import datetime as dt

from .money import safe_div
from .types import ArrValuationResult, ForecastResult

__all__ = ["value_by_arr", "reconcile", "simulate_runway", "project_arr", "RECONCILE_BAND"]

#: Tolerance for calling an ARR-implied valuation consistent with a round's post-money.
RECONCILE_BAND = 0.15


def value_by_arr(input_: dict) -> ArrValuationResult:
    """Forward-ARR × multiple, with a sensitivity grid."""
    arr_point = input_["arr_point"]
    multiple = input_["forward_multiple"]
    base = {"arr": arr_point, "multiple": multiple,
            "implied_valuation": arr_point * multiple}

    arrs = input_.get("sensitivity_arr") or [arr_point]
    multiples = input_.get("sensitivity_multiples") or [multiple]
    grid = [{"arr": a, "multiple": m, "valuation": a * m} for a in arrs for m in multiples]

    return ArrValuationResult(base=base, grid=grid)


def reconcile(round_post_money: float, arr_implied: float,
              band: float = RECONCILE_BAND) -> dict:
    """Compare a round's post-money against what the ARR multiple implies.

    `consistent` is a claim that the two agree within the band — not that either is right.
    """
    delta_pct = safe_div(round_post_money - arr_implied, arr_implied)
    return {"round_post_money": round_post_money, "arr_implied_valuation": arr_implied,
            "delta_pct": delta_pct, "consistent": abs(delta_pct) <= band}


def _add_months(iso: str, months: int) -> str:
    d = dt.date.fromisoformat(iso)
    total = d.month - 1 + months
    year, month = d.year + total // 12, total % 12 + 1
    # Clamp the day: adding a month to the 31st has no 31st to land on in half the year.
    day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return dt.date(year, month, day).isoformat()


def simulate_runway(input_: dict, horizon_months: int = 60) -> dict:
    """Monthly cash simulation: cash_{m+1} = cash_m − burn_m, with burn growing monthly."""
    growth = input_.get("burn_growth_monthly_pct") or 0.0
    cash = input_["starting_cash"] + (input_.get("raise_amount") or 0.0)
    monthly = []
    runway_months = float(horizon_months)
    zero_cash_date = None

    for m in range(horizon_months):
        burn = input_["monthly_burn"] * (1 + growth) ** m
        monthly.append({"month": m, "cash": cash, "burn": burn})
        nxt = cash - burn
        if nxt <= 0 and zero_cash_date is None:
            runway_months = m + (cash / burn if cash > 0 else 0.0)
            zero_cash_date = _add_months(input_["as_of"], int(runway_months))
        cash = nxt

    return {"runway_months": runway_months, "zero_cash_date": zero_cash_date,
            "monthly": monthly}


def _arr_at_quarter(ramp: list[float], q: int) -> float:
    if not ramp:
        return 0.0
    if q < len(ramp):
        return ramp[q]
    last = ramp[-1]
    if len(ramp) < 2:
        return last
    prev = ramp[-2]
    g = last / prev if prev > 0 else 1.0
    return last * g ** (q - (len(ramp) - 1))


def project_arr(input_: dict) -> dict:
    """Quarterly ARR ramp, plus month-24 ARR (quarter index 8), extrapolated if short."""
    ramp = input_["arr_ramp_quarterly"]
    return {"arr_by_quarter": [{"quarter": i, "arr": a} for i, a in enumerate(ramp)],
            "m24_arr": _arr_at_quarter(ramp, 8)}


def build_forecast(input_: dict) -> ForecastResult:
    runway = simulate_runway(input_)
    arr = project_arr(input_)
    return ForecastResult(runway_months=runway["runway_months"],
                          zero_cash_date=runway["zero_cash_date"],
                          monthly=runway["monthly"],
                          arr_by_quarter=arr["arr_by_quarter"],
                          m24_arr=arr["m24_arr"])
