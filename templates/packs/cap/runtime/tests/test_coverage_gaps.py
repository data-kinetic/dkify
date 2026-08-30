"""[FALSF] Four branches the original TypeScript suite never exercised.

A port is only as trustworthy as the tests that accept it, so the ported suite was checked by
mutation rather than taken at its word: change the maths, and see whether anything goes red.
Five of eight mutations survived 36 passing tests. One was a harness artefact; the other four
were real holes, inherited from the source suite:

    no-top-up branch             no fixture had both an existing pool and a round pool target
    post-money pool sizing       only an inequality was asserted, never the resulting size
    pre-money cap-vs-discount    no pre-money SAFE fixture carried both terms
    MFN best-of-many             the MFN fixture had one comparable, so min == max

Each test below was written against a deliberately broken engine first and observed failing.
The expected values are the correct engine's own output — which is legitimate here only
because the correct engine is pinned, line for line, by the golden numbers ported from the
TypeScript in the sibling test files.
"""
from __future__ import annotations

import pytest

from cap.captable import build_cap_table
from cap.instruments import resolve_mfn
from cap.types import SAFE, Scenario
from fixtures import genesis_7m, genesis_with_pool, post_money_safe, v7_round


def _round(genesis, safes, pool):
    return build_cap_table(Scenario(id="t", label="t", genesis=genesis, safes=safes,
                                    events=[v7_round(pool=pool)])).rounds[0]


# ─── 1. the no-top-up branch ─────────────────────────────────────────────────

@pytest.mark.parametrize("timing", ["pre-money", "post-money"])
def test_an_existing_pool_above_target_is_not_topped_up_or_shrunk(timing):
    """A 3,000,000-share pool is ~27.9% of post-round FD against a 10% target.

    The round must add nothing — and must not "correct" the pool downward either. A pool
    cannot be un-authorised by a financing; the overhang is a governance decision, not an
    arithmetic one, and the engine quietly resizing it would hide the very decision the pool
    memos exist to make.

    The identity that proves the branch ran: with the pool left in the pre-money base, the new
    investor still lands on 7%. Size the base as though the pool were 10% and it lands on 5.57%.

    The tolerance is 5e-7, not 0: `new_investor_pct` is computed from the *rounded* integer
    share count, so it is 0.069999985 rather than exactly 0.07. That residue is share rounding
    and is meant to be there — tightening past it would fail the correct engine, and the
    mutation this guards against misses by 1.4e-2, four orders of magnitude clear.
    """
    r = _round(genesis_with_pool(), [], {"target_post_round_pct": 0.10, "timing": timing})

    assert r.pool.added_shares == 0
    assert r.pool.post_pct == pytest.approx(0.279, abs=5e-4)
    assert r.new_investor_pct == pytest.approx(0.07, abs=5e-7)


# ─── 2. post-money pool sizing ───────────────────────────────────────────────

def test_a_post_money_pool_is_carved_to_exactly_the_target():
    """The `/(1 − target)` in the carve is what makes the pool 10% *of the post-round total
    including itself*. Without it the pool is sized against a base it is not yet part of and
    comes out systematically small — a shortfall that looks like a rounding difference and
    is not.
    """
    r = _round(genesis_7m(), [post_money_safe()],
               {"target_post_round_pct": 0.10, "timing": "post-money"})

    assert r.pool.post_pct == pytest.approx(0.10, abs=1e-6)


def test_a_post_money_pool_dilutes_the_new_investor_and_a_pre_money_pool_does_not():
    """The economic difference between the two timings, as exact numbers rather than an
    inequality. 7% × (1 − 10%) = 6.3% is the price the lead pays for a post-money pool."""
    pre = _round(genesis_7m(), [post_money_safe()],
                 {"target_post_round_pct": 0.10, "timing": "pre-money"})
    post = _round(genesis_7m(), [post_money_safe()],
                  {"target_post_round_pct": 0.10, "timing": "post-money"})

    assert pre.new_investor_pct == pytest.approx(0.070, abs=1e-6)
    assert post.new_investor_pct == pytest.approx(0.063, abs=1e-6)
    assert pre.pool.post_pct == pytest.approx(0.10, abs=1e-6)


# ─── 3. pre-money SAFE carrying both a cap and a discount ────────────────────

@pytest.mark.parametrize("cap,expected_basis,expected_price", [
    (5_000_000, "cap", 0.714286),         # a low cap beats the discounted round price
    (200_000_000, "discount", 5.245),     # a cap this high never binds
])
def test_a_pre_money_safe_takes_whichever_of_cap_and_discount_is_cheaper(
        cap, expected_basis, expected_price):
    """`min(cap_price, discount_price)` — the holder gets the better of the two, which is the
    entire point of holding both terms. `max` would hand them the worse one and still produce
    a cap table that sums to 100%, which is why no existing assertion caught it."""
    safe = SAFE(id="s", holder_id="h", investment=485_000, type="pre-money",
                valuation_cap=cap, discount=0.2, date="2025-09-01")
    conv = build_cap_table(Scenario(id="p", label="p", genesis=genesis_7m(), safes=[safe],
                                    events=[v7_round(pool=None)])).rounds[0].conversions[0]

    assert conv.basis_used == expected_basis
    assert conv.conversion_price == pytest.approx(expected_price, rel=1e-5)


# ─── 4. MFN with more than one comparable ────────────────────────────────────

def test_an_mfn_safe_takes_the_lowest_cap_and_highest_discount_across_all_comparables():
    """With one comparable, min and max agree and the test proves nothing. With three, taking
    the *best* terms rather than merely *some* terms is what is actually being asserted."""
    safes, warnings = resolve_mfn([
        SAFE(id="mfn", holder_id="h0", investment=200_000, type="post-money", mfn=True,
             date="2025-06-01"),
        SAFE(id="c1", holder_id="h1", investment=100_000, type="post-money",
             valuation_cap=12_000_000, discount=0.10, date="2025-07-01"),
        SAFE(id="c2", holder_id="h2", investment=100_000, type="post-money",
             valuation_cap=8_000_000, discount=0.15, date="2025-08-01"),
        SAFE(id="c3", holder_id="h3", investment=100_000, type="post-money",
             valuation_cap=15_000_000, discount=0.25, date="2025-09-01"),
    ])
    mfn = next(s for s in safes if s.id == "mfn")

    assert mfn.valuation_cap == 8_000_000, "must take the lowest cap, not any cap"
    assert mfn.discount == 0.25, "must take the highest discount, not any discount"
    assert len(warnings) == 2, "both re-rates must be announced separately"


def test_mfn_does_not_disturb_the_comparables_it_reads():
    """The re-rate returns a new list; a comparable mutated in place would propagate the MFN
    holder's terms to investors who never negotiated them."""
    comparable = SAFE(id="c1", holder_id="h1", investment=100_000, type="post-money",
                      valuation_cap=12_000_000, date="2025-07-01")
    safes, _ = resolve_mfn([
        SAFE(id="mfn", holder_id="h0", investment=200_000, type="post-money", mfn=True,
             valuation_cap=20_000_000, date="2025-06-01"),
        comparable,
    ])

    assert comparable.valuation_cap == 12_000_000
    assert next(s for s in safes if s.id == "c1").valuation_cap == 12_000_000
