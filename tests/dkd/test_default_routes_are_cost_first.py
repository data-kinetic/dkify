"""[CHEAP] — the shipped routes spend in one direction only.

The owner's roster (DK-OS decision 2) makes `sonnet` the default and the code route, so
"routes.default is cheap" no longer holds and is not the invariant worth keeping. What is:
the bulk kinds (setup, test) start on a cheap alias, and every escalation chain only climbs
in price and never leaves its provider — so a retry can cost more, never route sideways or
down to a weaker model.

`test_every_escalation_chain_only_climbs_in_price` and `test_every_escalation_chain_stays_on_
one_provider` assert this about dkify's SHIPPED DEFAULT roster specifically, not about every
registry that could ever load — a generated project's `.dk/distributor.yaml` is its own the
moment `dkify init` writes it, and a project that retunes a price or re-orders a chain must
not fail `make test` over it. They run for real in the source tree (where
`templates/scaffold/distributor.yaml` exists) and skip everywhere else.
"""

from __future__ import annotations

import pytest
import yaml

from dkd.config import DistributorConfig
from tests.dkd._config import CONFIG_PATH, IS_SOURCE_LAYOUT, PRICES_PATH

#: Reused by both invariant tests below, and by the test that proves the skip actually fires.
SHIPPED_DEFAULT_ONLY = (
    "invariant of dkify's shipped default roster; this project's .dk/distributor.yaml is its own"
)


def _load() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


def _rate_from_prices(prices: dict, alias: str) -> float:
    """Pure lookup, split out from `_completion_rate` so it's testable without a real file.

    A bare `prices[alias]["completion_per_mtok"]` raised `KeyError: 'some-alias'` with no
    hint of WHY — that an `escalation_chain` step named an alias with no row in prices.yaml
    at all. This fails with the actual question the reader needs answered.
    """
    row = prices.get(alias)
    if not isinstance(row, dict) or "completion_per_mtok" not in row:
        raise AssertionError(
            f"prices.yaml has no completion_per_mtok row for alias {alias!r} — an "
            "escalation_chain step names an alias missing from prices.yaml"
        )
    return float(row["completion_per_mtok"])


def _completion_rate(alias: str) -> float:
    prices = yaml.safe_load(PRICES_PATH.read_text()) or {}
    return _rate_from_prices(prices, alias)


def test_completion_rate_fails_clearly_when_a_chain_alias_has_no_price_row() -> None:
    with pytest.raises(AssertionError, match="no completion_per_mtok row for alias 'ghost'"):
        _rate_from_prices({"flash": {"completion_per_mtok": 1.2}}, "ghost")


def test_bulk_kinds_route_to_a_cheap_alias() -> None:
    cfg = _load()
    for kind in ("setup", "test"):
        alias = cfg.routes.by_task_kind[kind]
        assert "cheap" in cfg.registry.get(alias).tags, f"by_task_kind.{kind}={alias!r}"


def test_escalation_chain_present_for_code() -> None:
    """Demotion is unsafe without a chain: `code` must have somewhere to climb to."""
    chain = _load().escalation_chain.get("code") or ()
    assert len(chain) >= 2, f"escalation_chain.code = {chain!r}"


def test_escalation_chain_implementer_only() -> None:
    cfg = _load()
    for kind, chain in cfg.escalation_chain.items():
        for alias_name in chain:
            tags = cfg.registry.get(alias_name).tags
            assert "review" not in tags and "judge" not in tags, (
                f"escalation_chain.{kind} contains reviewer alias {alias_name!r}"
            )


@pytest.mark.skipif(not IS_SOURCE_LAYOUT, reason=SHIPPED_DEFAULT_ONLY)
def test_every_escalation_chain_only_climbs_in_price() -> None:
    cfg = _load()
    for kind, chain in cfg.escalation_chain.items():
        rates = [_completion_rate(a) for a in chain]
        assert rates == sorted(rates), f"escalation_chain.{kind} steps down: {chain!r} {rates!r}"


@pytest.mark.skipif(not IS_SOURCE_LAYOUT, reason=SHIPPED_DEFAULT_ONLY)
def test_every_escalation_chain_stays_on_one_provider() -> None:
    cfg = _load()
    for kind, chain in cfg.escalation_chain.items():
        providers = {cfg.registry.get(a).provider for a in chain}
        assert len(providers) == 1, f"escalation_chain.{kind} crosses providers: {providers!r}"
