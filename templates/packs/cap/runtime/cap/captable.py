"""[TYPED] Top-level entry point: `build_cap_table(scenario) -> ScenarioResult`.

Folds the scenario's events onto the genesis state, attaches convertibles, collects round
outcomes, then layers valuation and forecast. Ported from
`dk-cap-table/src/engine/captable.ts`.
"""
from __future__ import annotations

from dataclasses import replace

from .events import apply_event
from .state import compute_ownership, genesis_state
from .types import RoundOutcome, Scenario, ScenarioResult
from .valuation import build_forecast, reconcile, value_by_arr

__all__ = ["build_cap_table"]


def build_cap_table(scenario: Scenario) -> ScenarioResult:
    state = genesis_state(scenario.genesis)
    state = replace(state,
                    open_safes=[replace(s) for s in (scenario.safes or [])],
                    open_notes=[replace(n) for n in (scenario.notes or [])])

    warnings: list[str] = []
    rounds: list[RoundOutcome] = []
    for ev in scenario.events:
        result = apply_event(state, ev)
        state = result.state
        warnings.extend(result.warnings)
        if result.outcome:
            rounds.append(result.outcome)

    ownership = compute_ownership(state)

    forecast = build_forecast(scenario.forecast) if scenario.forecast else None

    valuation = None
    if scenario.valuation:
        valuation = value_by_arr(scenario.valuation)
        if rounds:
            valuation.reconciliation = reconcile(
                rounds[-1].post_money, valuation.base["implied_valuation"])

    return ScenarioResult(
        scenario_id=scenario.id, label=scenario.label, final_state=state,
        ownership=ownership, rounds=rounds, warnings=warnings,
        valuation=valuation, forecast=forecast,
    )
