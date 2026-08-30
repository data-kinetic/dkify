"""[TYPED] SAFE conversion basis, MFN re-rating, and note accrual — golden numbers.

Ported from `dk-cap-table/test/engine/instruments.test.ts`. The accrual figures are pinned to
exact dollars on purpose: a day-count convention that is subtly wrong produces a plausible
number, and a plausible wrong number in an interest calculation is the kind of thing that
survives review and surfaces at conversion.
"""
from __future__ import annotations

import pytest

from cap.captable import build_cap_table
from cap.instruments import accrue_note, resolve_mfn
from cap.types import SAFE, ConvertibleNote, Scenario
from fixtures import genesis_7m, v7_round


def _conversions(safes, notes=None):
    return build_cap_table(Scenario(
        id="conv", label="conv", genesis=genesis_7m(), safes=safes, notes=notes or [],
        events=[v7_round(pool=None)])).rounds[0].conversions


# ─── conversion basis ────────────────────────────────────────────────────────

def test_a_cap_only_post_money_safe_owns_investment_over_cap():
    """#2. $485,000 on a $10M post-money cap is 4.85% of the post-money capitalisation."""
    conv = _conversions([SAFE(id="s", holder_id="seed-safes", investment=485_000,
                              type="post-money", valuation_cap=10_000_000, date="2025-09-01")])

    assert conv[0].ownership_pct_of_post == pytest.approx(0.0485, abs=1e-6)
    assert conv[0].basis_used == "cap"


@pytest.mark.parametrize("cap,expected", [
    (100_000_000, "discount"),   # cap so high it never binds — the discount is the better deal
    (5_000_000, "cap"),          # cap below the discounted round price — the cap binds
])
def test_cap_versus_discount_tie_break(cap, expected):
    """#5. The holder gets whichever is more favourable, and which one that is depends on the
    round price — so the basis has to be decided inside the fixed point, not before it."""
    conv = _conversions([SAFE(id="s", holder_id="h", investment=485_000, type="post-money",
                              valuation_cap=cap, discount=0.2, date="2025-09-01")])

    assert conv[0].basis_used == expected


# ─── MFN (#6) ────────────────────────────────────────────────────────────────

def test_an_mfn_safe_inherits_the_best_later_cap():
    safes, warnings = resolve_mfn([
        SAFE(id="mfn", holder_id="h1", investment=200_000, type="post-money", mfn=True,
             date="2025-06-01"),
        SAFE(id="later", holder_id="h2", investment=300_000, type="post-money",
             valuation_cap=8_000_000, date="2025-08-01"),
    ])

    assert next(s for s in safes if s.id == "mfn").valuation_cap == 8_000_000
    assert warnings, "an MFN re-rate must be announced — it silently changes a holder's terms"


def test_mfn_leaves_a_safe_alone_when_no_later_terms_are_better():
    """The other half. Re-rating unconditionally would hand every MFN holder the best cap in
    the file whether or not one was ever granted."""
    safes, warnings = resolve_mfn([
        SAFE(id="mfn", holder_id="h1", investment=200_000, type="post-money",
             valuation_cap=5_000_000, mfn=True, date="2025-06-01"),
        SAFE(id="later", holder_id="h2", investment=300_000, type="post-money",
             valuation_cap=8_000_000, date="2025-08-01"),
    ])

    assert next(s for s in safes if s.id == "mfn").valuation_cap == 5_000_000
    assert not warnings


# ─── note accrual (#9) ───────────────────────────────────────────────────────

_BASE_NOTE = dict(id="n", holder_id="h", principal=100_000, interest_rate=0.05,
                  issue_date="2024-05-31")


def test_simple_interest_act_365_over_two_years_is_ten_thousand_dollars():
    result = accrue_note(ConvertibleNote(**_BASE_NOTE), "2026-05-31")

    assert result.accrued_interest == pytest.approx(10_000, abs=0.5)


def test_annual_compounding_over_two_years_is_ten_thousand_two_hundred_and_fifty():
    result = accrue_note(ConvertibleNote(**_BASE_NOTE, compounding="annual"), "2026-05-31")

    assert result.accrued_interest == pytest.approx(10_250, abs=0.5)


@pytest.mark.parametrize("day_count", ["ACT/365", "ACT/360", "30/360"])
def test_every_day_count_convention_is_supported(day_count):
    """ACT/360 accrues faster than ACT/365 on the same period — the year is shorter, so the
    same elapsed days are a larger fraction of it. A convention silently defaulting to the
    wrong one is a real and quiet overstatement."""
    result = accrue_note(ConvertibleNote(**_BASE_NOTE, day_count=day_count), "2026-05-31")

    assert result.accrued_interest > 0


def test_act_360_accrues_more_than_act_365_over_the_same_period():
    period = ("2026-05-31",)
    act365 = accrue_note(ConvertibleNote(**_BASE_NOTE, day_count="ACT/365"), *period)
    act360 = accrue_note(ConvertibleNote(**_BASE_NOTE, day_count="ACT/360"), *period)

    assert act360.accrued_interest > act365.accrued_interest


def test_converting_past_maturity_is_flagged():
    """Not an error — it happens routinely — but it must not pass unremarked."""
    note = ConvertibleNote(**_BASE_NOTE, maturity_date="2025-05-31")

    assert accrue_note(note, "2026-05-31").past_maturity is True
    assert accrue_note(note, "2025-01-01").past_maturity is False
