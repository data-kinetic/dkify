"""[TYPED] Core domain types for the cap-table engine.

Pure data shapes — no I/O, no framework. Ported from `dk-cap-table/src/engine/types.ts`,
which was itself deliberately dependency-free.

Conventions:
  - All money is whole USD (float).
  - All prices are USD per share.
  - All issued share counts are integers; the engine rounds at the moment of issuance
    (see `money.py`) and the tests assert reconciliation within tolerance.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional, Union

StakeholderKind = Literal["founder", "investor", "employee", "entity", "pool"]
ShareClassKind = Literal["common", "preferred"]
SafeType = Literal["post-money", "pre-money"]
Compounding = Literal["simple", "annual"]
DayCount = Literal["ACT/365", "ACT/360", "30/360"]
ConversionBasis = Literal["cap", "discount", "mfn", "price"]
PoolTiming = Literal["pre-money", "post-money"]


@dataclass
class Stakeholder:
    id: str
    name: str
    kind: StakeholderKind


@dataclass
class ShareClass:
    id: str
    name: str
    kind: ShareClassKind
    # Preferred economics. Carried for completeness and NOT read by any calculation — there is
    # no exit waterfall in this engine, and there was none in the TypeScript either. Keeping
    # the fields without the maths is a deliberate choice: dropping them would lose data the
    # scenario files already carry, and implying an exit model exists would be worse.
    liquidation_pref_multiple: Optional[float] = None
    participating: Optional[bool] = None
    seniority_rank: Optional[int] = None


@dataclass
class SecurityLot:
    """A concrete issued block of shares — one ledger row."""
    id: str
    holder_id: str
    share_class_id: str
    shares: int
    price_per_share: float
    issued_on: str
    source: Optional[dict] = None


@dataclass
class SAFE:
    """Simple Agreement for Future Equity, unconverted."""
    id: str
    holder_id: str
    investment: float
    type: SafeType
    date: str
    #: Post-money cap for post-money SAFEs; pre-money cap for pre-money SAFEs.
    valuation_cap: Optional[float] = None
    #: e.g. 0.20 => 20% off => price multiplied by 0.80.
    discount: Optional[float] = None
    #: Most-favoured-nation: inherits the best terms granted to a later SAFE.
    mfn: bool = False


@dataclass
class ConvertibleNote:
    id: str
    holder_id: str
    principal: float
    issue_date: str
    valuation_cap: Optional[float] = None
    #: Cap basis — notes default to pre-money.
    cap_basis: Literal["pre", "post"] = "pre"
    discount: Optional[float] = None
    interest_rate: float = 0.0
    compounding: Compounding = "simple"
    maturity_date: Optional[str] = None
    day_count: DayCount = "ACT/365"


@dataclass
class OptionPool:
    id: str
    share_class_id: str
    authorized_shares: int
    granted_shares: int = 0


# ── Events. The cap table is a fold over an ordered list of these. ───────────

@dataclass
class GenesisEvent:
    id: str
    date: str
    share_classes: list[ShareClass] = field(default_factory=list)
    stakeholders: list[Stakeholder] = field(default_factory=list)
    lots: list[SecurityLot] = field(default_factory=list)
    pools: list[OptionPool] = field(default_factory=list)
    type: str = "genesis"


@dataclass
class PricedRoundEvent:
    id: str
    date: str
    new_money: float
    #: One of {"kind": "pre-money", "pre_money": n} | {"kind": "post-money", "post_money": n}
    #: | {"kind": "new-investor-pct", "pct": p}
    driver: dict
    share_class: ShareClass
    new_investor_id: str
    #: {"target_post_round_pct": 0.10, "timing": "pre-money"|"post-money"} or None.
    pool: Optional[dict] = None
    convert_outstanding: bool = True
    type: str = "priced-round"


@dataclass
class SecondaryEvent:
    id: str
    date: str
    seller_id: str
    buyer_id: str
    share_class_id: str
    shares: int
    price_per_share: float
    type: str = "secondary"


@dataclass
class PoolAdjustmentEvent:
    id: str
    date: str
    pool_id: str
    delta_authorized: int
    type: str = "pool-adjust"


@dataclass
class IssueSecurityEvent:
    id: str
    date: str
    lot: SecurityLot
    type: str = "issue"


CapTableEvent = Union[GenesisEvent, PricedRoundEvent, SecondaryEvent,
                      PoolAdjustmentEvent, IssueSecurityEvent]


# ── State ────────────────────────────────────────────────────────────────────

@dataclass
class CapTableState:
    as_of: str
    share_classes: dict[str, ShareClass] = field(default_factory=dict)
    stakeholders: dict[str, Stakeholder] = field(default_factory=dict)
    lots: list[SecurityLot] = field(default_factory=list)
    pools: dict[str, OptionPool] = field(default_factory=dict)
    open_safes: list[SAFE] = field(default_factory=list)
    open_notes: list[ConvertibleNote] = field(default_factory=list)


@dataclass
class Scenario:
    id: str
    label: str
    genesis: GenesisEvent
    events: list[CapTableEvent] = field(default_factory=list)
    safes: list[SAFE] = field(default_factory=list)
    notes: list[ConvertibleNote] = field(default_factory=list)
    #: {"arr_point", "forward_multiple", "sensitivity_arr"?, "sensitivity_multiples"?}
    valuation: Optional[dict] = None
    #: {"as_of", "starting_cash", "raise_amount"?, "monthly_burn",
    #:  "burn_growth_monthly_pct"?, "arr_ramp_quarterly"}
    forecast: Optional[dict] = None


# ── Results ──────────────────────────────────────────────────────────────────

@dataclass
class OwnershipRow:
    holder_id: str
    holder_name: str
    outstanding_shares: int
    fully_diluted_shares: int
    outstanding_pct: float
    fully_diluted_pct: float


@dataclass
class ConversionDetail:
    instrument_id: str
    kind: Literal["safe-post", "safe-pre", "note"]
    basis_used: ConversionBasis
    conversion_price: float
    shares_issued: int
    accrued_interest: Optional[float] = None
    ownership_pct_of_post: Optional[float] = None


@dataclass
class PoolOutcome:
    added_shares: int
    post_pct: float
    timing: PoolTiming


@dataclass
class RoundOutcome:
    round_id: str
    pre_money: float
    post_money: float
    price_per_share: float
    new_shares: int
    new_investor_pct: float
    pool: PoolOutcome
    conversions: list[ConversionDetail]
    iterations: int
    residual: float


@dataclass
class ArrValuationResult:
    base: dict
    grid: list[dict]
    reconciliation: Optional[dict] = None


@dataclass
class ForecastResult:
    runway_months: float
    zero_cash_date: Optional[str]
    monthly: list[dict]
    arr_by_quarter: list[dict]
    m24_arr: float


@dataclass
class ScenarioResult:
    scenario_id: str
    label: str
    final_state: CapTableState
    ownership: list[OwnershipRow]
    rounds: list[RoundOutcome]
    warnings: list[str] = field(default_factory=list)
    valuation: Optional[ArrValuationResult] = None
    forecast: Optional[ForecastResult] = None


def as_dict(obj: Any) -> Any:
    """Recursively convert dataclasses to plain dicts, for JSON output."""
    from dataclasses import asdict, is_dataclass

    return asdict(obj) if is_dataclass(obj) else obj
