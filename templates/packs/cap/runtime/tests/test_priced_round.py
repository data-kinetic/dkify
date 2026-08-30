"""[TYPED][AUDIT] Priced-round solver — the golden numbers, ported from the TS engine.

These are the acceptance criterion for the port. Every expected value here was produced by
`dk-cap-table`'s vitest suite and is reproduced without adjustment: if a number below had to
move to make the Python pass, the port changed the maths, which is the one thing it must not do.

Why the port exists at all: the TypeScript source is **untracked** in its own repo — 31 `??`
entries, three commits, nothing on the remote, not on npm — behind 410 MB of Next/React with no
CLI. The arithmetic is ~1,350 lines and depends on nothing. Depending on it would have meant
writing the CLI wrapper anyway, against source one `rm -rf` from gone.

Numbered references (#2, #7, …) are the original test IDs, kept so the two suites can be
diffed against each other for as long as the TypeScript still exists.
"""
from __future__ import annotations

import pytest

from cap.captable import build_cap_table
from cap.types import SAFE, Scenario
from fixtures import SEED_PREF, genesis_7m, post_money_safe, v7_base_scenario, v7_round


def fd_pct(result, holder_id: str) -> float:
    row = next((r for r in result.ownership if r.holder_id == holder_id), None)
    return row.fully_diluted_pct if row else 0.0


@pytest.fixture(scope="module")
def v7():
    return build_cap_table(v7_base_scenario())


# ─── v7 base scenario (#7) ───────────────────────────────────────────────────

def test_converges_quickly_with_a_tiny_residual(v7):
    """#12. The fixed point resolves PPS ↔ pool ↔ SAFE conversion; if it needed hundreds of
    iterations or left a loose residual, the published ownership would be approximate and
    nothing in the output would say so."""
    round_ = v7.rounds[0]

    assert round_.iterations < 20
    assert round_.residual < 1e-10


def test_post_money_is_50m_and_pre_money_465m(v7):
    round_ = v7.rounds[0]

    assert round_.post_money == pytest.approx(50_000_000, abs=0.5)
    assert round_.pre_money == pytest.approx(46_500_000, abs=0.5)


def test_new_investors_own_seven_percent(v7):
    assert v7.rounds[0].new_investor_pct == pytest.approx(0.07, abs=5e-5)


def test_the_existing_3m_pool_needs_no_top_up(v7):
    """It is already ~26.2% of post-round FD, far above any target, so the round adds nothing."""
    round_ = v7.rounds[0]

    assert round_.pool.post_pct == pytest.approx(0.262, abs=5e-3)
    assert round_.pool.added_shares == 0


def test_founder_dilutes_to_611_and_safes_convert_as_individual_rows(v7):
    assert fd_pct(v7, "founder") == pytest.approx(0.611, abs=5e-3)

    safe_ids = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot",
                "golf", "hotel"]
    assert sum(fd_pct(v7, i) for i in safe_ids) == pytest.approx(0.0565, abs=5e-3)
    # Alpha Capital is the largest SAFE holder — two SAFEs, $730,000.
    assert fd_pct(v7, "alpha") == pytest.approx(0.034, abs=5e-3)
    for i in safe_ids:
        assert fd_pct(v7, i) > 0, f"{i} did not convert to its own row"


def test_ownership_sums_to_one_hundred_percent(v7):
    """The check that catches a whole class of errors at once: any share created, dropped or
    double-counted anywhere in the fold shows up here."""
    assert sum(r.fully_diluted_pct for r in v7.ownership) == pytest.approx(1.0, abs=1e-6)


def test_price_times_new_shares_reconciles_to_the_new_money(v7):
    round_ = v7.rounds[0]

    assert round_.price_per_share * round_.new_shares == pytest.approx(3_500_000, abs=10_000)


def test_valuation_reconciles_arr_times_multiple_to_round_post(v7):
    """#5. $5M ARR × 10 = $50M, against a $50M post — inside the ±15% band."""
    assert v7.valuation.base["implied_valuation"] == 50_000_000
    assert v7.valuation.reconciliation["consistent"] is True
    assert [g["valuation"] for g in v7.valuation.grid] == [40_000_000, 50_000_000, 60_000_000]


# ─── pool shuffle: pre- vs post-money timing (#8) ────────────────────────────

def _with_timing(timing: str) -> Scenario:
    return Scenario(
        id=f"t-{timing}", label=timing, genesis=genesis_7m(), safes=[post_money_safe()],
        events=[v7_round(pool={"target_post_round_pct": 0.1, "timing": timing})],
    )


def test_pre_money_pool_keeps_new_investors_at_exactly_seven_percent():
    """The whole point of the pre-money/post-money distinction, and the number a term sheet
    turns on: a pre-money pool is carved out of the founders' side, so the lead's percentage
    is untouched. Post-money, the pool dilutes the new money too."""
    pre = build_cap_table(_with_timing("pre-money")).rounds[0]
    post = build_cap_table(_with_timing("post-money")).rounds[0]

    assert pre.new_investor_pct == pytest.approx(0.07, abs=5e-5)
    assert post.new_investor_pct < pre.new_investor_pct


# ─── post-money SAFEs do not dilute each other (#3) ──────────────────────────

def test_two_post_money_safes_each_keep_investment_over_cap():
    """The defining property of a post-money SAFE: the holder's percentage is fixed at
    investment/cap regardless of who else converts alongside them."""
    a = SAFE(id="a", holder_id="ha", investment=485_000, type="post-money",
             valuation_cap=10_000_000, date="2025-09-01")
    b = SAFE(id="b", holder_id="hb", investment=500_000, type="post-money",
             valuation_cap=10_000_000, date="2025-09-01")
    result = build_cap_table(Scenario(
        id="two-post-safes", label="two post safes", genesis=genesis_7m(), safes=[a, b],
        events=[v7_round(pool=None, convert_outstanding=True)]))

    conv = {c.instrument_id: c for c in result.rounds[0].conversions}

    assert conv["a"].ownership_pct_of_post == pytest.approx(0.0485, abs=1e-6)
    assert conv["b"].ownership_pct_of_post == pytest.approx(0.05, abs=1e-6)


# ─── pre-money SAFEs DO dilute each other (#4) ───────────────────────────────

def test_pre_money_safes_dilute_each_other():
    """The mirror of the test above, and the reason the distinction is worth modelling: with
    identical caps, two pre-money SAFEs end up with fewer combined shares than two post-money
    ones, because each is priced off a base the other has not yet joined."""
    def scenario(safe_type):
        a = SAFE(id="a", holder_id="ha", investment=485_000, type=safe_type,
                 valuation_cap=10_000_000, date="2025-09-01")
        b = SAFE(id="b", holder_id="hb", investment=500_000, type=safe_type,
                 valuation_cap=10_000_000, date="2025-09-01")
        return Scenario(id=safe_type, label=safe_type, genesis=genesis_7m(), safes=[a, b],
                        events=[v7_round(pool=None)])

    def total_shares(result):
        return sum(c.shares_issued for c in result.rounds[0].conversions)

    assert total_shares(build_cap_table(scenario("pre-money"))) < \
           total_shares(build_cap_table(scenario("post-money")))
