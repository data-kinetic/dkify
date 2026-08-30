"""Scenario builders for the cap tests — ported from the engine's original fixture set.

A synthetic baseline, sized so the arithmetic is checkable by hand: one founder holding
7,000,000 common, a 3,000,000-share unissued option pool, and nine outstanding post-money
SAFEs at a $20M cap with a 20% discount, totalling $1,215,000.

**These numbers are the engine's golden inputs, not any company's cap table.** They exist to
pin the *maths* across the port — every expected value below is derived from them. Changing
one silently moves every assertion in the suite and proves nothing about the engine. If you
want to model your own position, write a scenario under `scenarios/` and use `/cap.run`; that
is what the scenario store is for.
"""
from __future__ import annotations

from cap.types import (
    GenesisEvent, OptionPool, PricedRoundEvent, SAFE, Scenario, SecurityLot,
    ShareClass, Stakeholder,
)

COMMON = ShareClass(id="common", name="Common", kind="common")
SEED_PREF = ShareClass(id="series-seed", name="Series Seed Preferred", kind="preferred",
                       liquidation_pref_multiple=1)

FOUNDER = Stakeholder(id="founder", name="Ada Founder", kind="founder")
NEW_INVESTOR = Stakeholder(id="series-seed-investors", name="Series Seed investors",
                           kind="investor")
#: Legacy aggregate holder, retained for mechanical instrument-level tests.
SAFE_HOLDER = Stakeholder(id="seed-safes", name="Seed SAFE holders", kind="investor")

SAFE_INVESTORS = [
    Stakeholder(id="alpha", name="Alpha Capital AG", kind="investor"),
    Stakeholder(id="bravo", name="Bravo Holdings", kind="investor"),
    Stakeholder(id="charlie", name="Charlie Ventures IV, LP", kind="investor"),
    Stakeholder(id="delta", name="Delta Partners", kind="investor"),
    Stakeholder(id="echo", name="Echo Angel Fund", kind="investor"),
    Stakeholder(id="foxtrot", name="Foxtrot Investments", kind="investor"),
    Stakeholder(id="golf", name="Golf Family Trust", kind="investor"),
    Stakeholder(id="hotel", name="Hotel Syndicate", kind="investor"),
]

SAFE_CAP = 20_000_000
SAFE_DISCOUNT = 0.2


def seed_safes() -> list[SAFE]:
    """Executed SAFEs, each post-money with a $20M cap and 20% discount."""
    def mk(id_, holder_id, investment, date):
        return SAFE(id=id_, holder_id=holder_id, investment=investment, type="post-money",
                    valuation_cap=SAFE_CAP, discount=SAFE_DISCOUNT, date=date)

    return [
        mk("safe-foxtrot", "foxtrot", 35_000, "2023-06-25"),
        mk("safe-charlie", "charlie", 100_000, "2023-08-02"),
        mk("safe-delta", "delta", 50_000, "2023-08-07"),
        mk("safe-golf", "golf", 25_000, "2023-08-21"),
        mk("safe-echo", "echo", 50_000, "2023-12-01"),
        mk("safe-bravo", "bravo", 200_000, "2023-12-09"),
        mk("safe-hotel", "hotel", 25_000, "2024-04-19"),
        mk("safe-alpha-1", "alpha", 300_000, "2024-10-30"),
        mk("safe-alpha-2", "alpha", 430_000, "2025-12-15"),
    ]


def genesis_7m() -> GenesisEvent:
    """Mechanical base: 7M common, no option pool, single aggregate SAFE holder."""
    return GenesisEvent(
        id="genesis", date="2026-05-31",
        share_classes=[COMMON],
        stakeholders=[FOUNDER, SAFE_HOLDER, NEW_INVESTOR],
        lots=[SecurityLot(id="founder-common", holder_id="founder", share_class_id="common",
                          shares=7_000_000, price_per_share=0.00001, issued_on="2026-05-31",
                          source={"type": "genesis"})],
        pools=[],
    )


def genesis_with_pool() -> GenesisEvent:
    """Real baseline: 7M founder common + 3M unissued pool + individual SAFE investors."""
    g = genesis_7m()
    return GenesisEvent(
        id=g.id, date=g.date, share_classes=g.share_classes,
        stakeholders=[FOUNDER, NEW_INVESTOR, *SAFE_INVESTORS],
        lots=g.lots,
        pools=[OptionPool(id="pool-2023", share_class_id="common",
                          authorized_shares=3_000_000, granted_shares=0)],
    )


def post_money_safe(cap=10_000_000, investment=485_000) -> SAFE:
    """Legacy single aggregate SAFE, retained for mechanical priced-round tests."""
    return SAFE(id="safe-485k", holder_id="seed-safes", investment=investment,
                type="post-money", valuation_cap=cap, date="2025-09-01")


def v7_round(**overrides) -> PricedRoundEvent:
    base = dict(id="series-seed", date="2026-09-01", new_money=3_500_000,
                driver={"kind": "new-investor-pct", "pct": 0.07},
                share_class=SEED_PREF, new_investor_id="series-seed-investors",
                pool=None, convert_outstanding=True)
    base.update(overrides)
    return PricedRoundEvent(**base)


def v7_base_scenario() -> Scenario:
    return Scenario(
        id="v7-deck-base", label="v7 investor deck — base case",
        genesis=genesis_with_pool(), safes=seed_safes(), events=[v7_round()],
        valuation={"arr_point": 5_000_000, "forward_multiple": 10,
                   "sensitivity_arr": [4_000_000, 5_000_000, 6_000_000]},
        forecast={"as_of": "2026-05-31", "starting_cash": 352_000, "raise_amount": 3_500_000,
                  "monthly_burn": 150_000, "burn_growth_monthly_pct": 0.02,
                  "arr_ramp_quarterly": [1.0e6, 1.2e6, 1.5e6, 2.0e6, 2.6e6, 3.3e6,
                                         4.0e6, 4.5e6, 5.0e6]},
    )
