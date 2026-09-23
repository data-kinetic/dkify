"""[CHEAP] — the shipped routes spend in one direction only.

The owner's roster (DK-OS decision 2) makes `sonnet` the default and the code route, so
"routes.default is cheap" no longer holds and is not the invariant worth keeping. What is:
the bulk kinds (setup, test) start on a cheap alias, and every escalation chain only climbs
in price and never leaves its provider — so a retry can cost more, never route sideways or
down to a weaker model.
"""

from __future__ import annotations

import yaml

from dkd.config import DistributorConfig
from tests._config import CONFIG_PATH, PRICES_PATH


def _load() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


def _completion_rate(alias: str) -> float:
    prices = yaml.safe_load(PRICES_PATH.read_text()) or {}
    return float(prices[alias]["completion_per_mtok"])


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


def test_every_escalation_chain_only_climbs_in_price() -> None:
    cfg = _load()
    for kind, chain in cfg.escalation_chain.items():
        rates = [_completion_rate(a) for a in chain]
        assert rates == sorted(rates), f"escalation_chain.{kind} steps down: {chain!r} {rates!r}"


def test_every_escalation_chain_stays_on_one_provider() -> None:
    cfg = _load()
    for kind, chain in cfg.escalation_chain.items():
        providers = {cfg.registry.get(a).provider for a in chain}
        assert len(providers) == 1, f"escalation_chain.{kind} crosses providers: {providers!r}"
