"""[TYPED][ZVAL] Scenario file loading and validation.

One JSON file per scenario under `.dk/packs/cap/scenarios/<id>.json`, carried over unchanged from
`dk-cap-table` under the original `dk-cap-table/scenario@1` envelope. Keeping the envelope is
deliberate: the ten committed files back the pro-forma memos, and a schema change here would
mean re-deriving numbers that have already been quoted.

The TypeScript validated with zod. This validates explicitly — unknown event types and missing
required fields raise `ScenarioError` rather than being skipped, because a scenario that
silently loses an event is a cap table that silently loses shares while still summing to 100%.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .types import (
    ConvertibleNote, GenesisEvent, IssueSecurityEvent, OptionPool, PoolAdjustmentEvent,
    PricedRoundEvent, SAFE, Scenario, SecondaryEvent, SecurityLot, ShareClass, Stakeholder,
)

__all__ = ["load_scenario", "load_scenario_file", "list_scenarios", "scenarios_dir",
           "ScenarioError", "SCHEMA_ID"]

SCHEMA_ID = "dk-cap-table/scenario@1"


class ScenarioError(Exception):
    """A scenario file could not be understood. Never raised for a file that is merely empty."""


def scenarios_dir() -> Path:
    """`.dk/packs/cap/scenarios/`, resolved from this module rather than the working directory.

    The TypeScript resolved against `process.cwd()`, so it only worked when run from the repo
    root. Anchoring to the module means the loader behaves the same from anywhere.
    """
    return Path(__file__).resolve().parent.parent.parent / "scenarios"


def _camel(d: dict, *names: str) -> tuple:
    """Read camelCase keys from the JSON, returning None for absent ones."""
    return tuple(d.get(n) for n in names)


def _require(d: dict, key: str, ctx: str) -> Any:
    if key not in d:
        raise ScenarioError(f"{ctx}: missing required field {key!r}")
    return d[key]


def _share_class(d: dict) -> ShareClass:
    return ShareClass(id=_require(d, "id", "shareClass"), name=d.get("name", d["id"]),
                      kind=d.get("kind", "common"),
                      liquidation_pref_multiple=d.get("liquidationPrefMultiple"),
                      participating=d.get("participating"),
                      seniority_rank=d.get("seniorityRank"))


def _lot(d: dict) -> SecurityLot:
    return SecurityLot(id=_require(d, "id", "lot"), holder_id=_require(d, "holderId", "lot"),
                       share_class_id=_require(d, "shareClassId", "lot"),
                       shares=_require(d, "shares", "lot"),
                       price_per_share=d.get("pricePerShare", 0.0),
                       issued_on=d.get("issuedOn", ""), source=d.get("source"))


def _pool(d: dict) -> OptionPool:
    return OptionPool(id=_require(d, "id", "pool"),
                      share_class_id=d.get("shareClassId", "common"),
                      authorized_shares=_require(d, "authorizedShares", "pool"),
                      granted_shares=d.get("grantedShares", 0))


def _safe(d: dict) -> SAFE:
    return SAFE(id=_require(d, "id", "safe"), holder_id=_require(d, "holderId", "safe"),
                investment=_require(d, "investment", "safe"),
                type=d.get("type", "post-money"), date=d.get("date", ""),
                valuation_cap=d.get("valuationCap"), discount=d.get("discount"),
                mfn=bool(d.get("mfn", False)))


def _note(d: dict) -> ConvertibleNote:
    return ConvertibleNote(
        id=_require(d, "id", "note"), holder_id=_require(d, "holderId", "note"),
        principal=_require(d, "principal", "note"), issue_date=d.get("issueDate", ""),
        valuation_cap=d.get("valuationCap"), cap_basis=d.get("capBasis", "pre"),
        discount=d.get("discount"), interest_rate=d.get("interestRate", 0.0),
        compounding=d.get("compounding", "simple"), maturity_date=d.get("maturityDate"),
        day_count=d.get("dayCount", "ACT/365"))


def _driver(d: dict) -> dict:
    """Normalise the price driver's camelCase payload to the engine's snake_case."""
    kind = _require(d, "kind", "driver")
    if kind == "pre-money":
        return {"kind": kind, "pre_money": _require(d, "preMoney", "driver")}
    if kind == "post-money":
        return {"kind": kind, "post_money": _require(d, "postMoney", "driver")}
    if kind == "new-investor-pct":
        return {"kind": kind, "pct": _require(d, "pct", "driver")}
    raise ScenarioError(f"unknown price driver kind {kind!r}")


def _event(d: dict):
    kind = _require(d, "type", "event")
    if kind == "priced-round":
        pool = d.get("pool")
        return PricedRoundEvent(
            id=_require(d, "id", "priced-round"), date=d.get("date", ""),
            new_money=_require(d, "newMoney", "priced-round"),
            driver=_driver(_require(d, "driver", "priced-round")),
            share_class=_share_class(_require(d, "shareClass", "priced-round")),
            new_investor_id=_require(d, "newInvestorId", "priced-round"),
            pool=({"target_post_round_pct": pool["targetPostRoundPct"],
                   "timing": pool.get("timing", "pre-money")} if pool else None),
            convert_outstanding=d.get("convertOutstanding", True))
    if kind == "secondary":
        return SecondaryEvent(
            id=_require(d, "id", "secondary"), date=d.get("date", ""),
            seller_id=_require(d, "sellerId", "secondary"),
            buyer_id=_require(d, "buyerId", "secondary"),
            share_class_id=_require(d, "shareClassId", "secondary"),
            shares=_require(d, "shares", "secondary"),
            price_per_share=d.get("pricePerShare", 0.0))
    if kind == "pool-adjust":
        return PoolAdjustmentEvent(
            id=_require(d, "id", "pool-adjust"), date=d.get("date", ""),
            pool_id=_require(d, "poolId", "pool-adjust"),
            delta_authorized=_require(d, "deltaAuthorized", "pool-adjust"))
    if kind == "issue":
        return IssueSecurityEvent(id=_require(d, "id", "issue"), date=d.get("date", ""),
                                  lot=_lot(_require(d, "lot", "issue")))
    if kind == "genesis":
        return _genesis(d)
    raise ScenarioError(f"unknown event type {kind!r} — refusing to skip it silently")


def _genesis(d: dict) -> GenesisEvent:
    return GenesisEvent(
        id=d.get("id", "genesis"), date=d.get("date", ""),
        share_classes=[_share_class(x) for x in d.get("shareClasses", [])],
        stakeholders=[Stakeholder(id=x["id"], name=x.get("name", x["id"]),
                                  kind=x.get("kind", "investor"))
                      for x in d.get("stakeholders", [])],
        lots=[_lot(x) for x in d.get("lots", [])],
        pools=[_pool(x) for x in d.get("pools", [])])


def _forecast(d: dict) -> dict:
    return {"as_of": d.get("asOf", ""), "starting_cash": d.get("startingCash", 0.0),
            "raise_amount": d.get("raiseAmount"), "monthly_burn": d.get("monthlyBurn", 0.0),
            "burn_growth_monthly_pct": d.get("burnGrowthMonthlyPct"),
            "arr_ramp_quarterly": d.get("arrRampQuarterly", [])}


def _valuation(d: dict) -> dict:
    return {"arr_point": _require(d, "arrPoint", "valuation"),
            "forward_multiple": _require(d, "forwardMultiple", "valuation"),
            "sensitivity_arr": d.get("sensitivityArr"),
            "sensitivity_multiples": d.get("sensitivityMultiples")}


def load_scenario_file(scenario_id: str) -> dict:
    """Read and envelope-check one scenario file. Raises `FileNotFoundError` if absent."""
    path = scenarios_dir() / f"{scenario_id}.json"
    if not path.exists():
        raise FileNotFoundError(
            f"no scenario {scenario_id!r} at {path} — `cap scenarios` lists what is available")
    raw = json.loads(path.read_text())
    schema = raw.get("$schema")
    if schema != SCHEMA_ID:
        raise ScenarioError(
            f"{path.name}: expected $schema {SCHEMA_ID!r}, found {schema!r}")
    return raw


def load_scenario(scenario_id: str) -> Scenario:
    """Load, validate and convert one scenario into engine types."""
    raw = load_scenario_file(scenario_id)
    s = _require(raw, "scenario", raw.get("id", scenario_id))
    return Scenario(
        id=s.get("id", scenario_id), label=s.get("label", scenario_id),
        genesis=_genesis(_require(s, "genesis", scenario_id)),
        events=[_event(e) for e in s.get("events", [])],
        safes=[_safe(x) for x in s.get("safes", [])],
        notes=[_note(x) for x in s.get("notes", [])],
        valuation=_valuation(s["valuation"]) if s.get("valuation") else None,
        forecast=_forecast(s["forecast"]) if s.get("forecast") else None)


def list_scenarios() -> list[dict]:
    """Every scenario in the store, by id and label.

    A file that fails to parse raises rather than being skipped. The TypeScript swallowed the
    error and omitted the row, so a corrupted scenario vanished from the list instead of
    announcing itself.
    """
    out = []
    for path in sorted(scenarios_dir().glob("*.json")):
        raw = load_scenario_file(path.stem)
        out.append({"id": raw.get("id", path.stem), "label": raw.get("label", "")})
    return out
