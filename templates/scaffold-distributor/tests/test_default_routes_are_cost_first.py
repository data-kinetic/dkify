"""T261 — regression: cost-first default routes + populated escalation chain.

This test prevents silent reversion of the 002 demotion. Both must hold
together; the demotion is unsafe without the chain.
"""

from __future__ import annotations

from pathlib import Path

from dkd.config import DistributorConfig

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load() -> DistributorConfig:
    return DistributorConfig.load(REPO_ROOT / "templates" / "scaffold" / "distributor.yaml")


def test_routes_default_is_cheap() -> None:
    """[CHEAP] — routes.default must resolve to an alias tagged `cheap`."""
    cfg = _load()
    alias = cfg.registry.get(cfg.routes.default)
    assert "cheap" in alias.tags, (
        f"routes.default={cfg.routes.default!r} has tags {alias.tags!r}; "
        "the [CHEAP] tag must be present (002 cost-first invariant)."
    )


def test_routes_by_task_kind_code_is_cheap() -> None:
    """[CHEAP] — routes.by_task_kind.code must resolve to a `cheap` alias."""
    cfg = _load()
    code_alias_name = cfg.routes.by_task_kind.get("code")
    assert code_alias_name is not None
    alias = cfg.registry.get(code_alias_name)
    assert "cheap" in alias.tags, (
        f"routes.by_task_kind.code={code_alias_name!r} has tags {alias.tags!r}; "
        "the [CHEAP] tag must be present (002 cost-first invariant)."
    )


def test_escalation_chain_present_for_code() -> None:
    """[CHEAP] — demotion is unsafe without an escalation chain. The chain
    for `code` must be non-empty so flash failures can retry up the ladder."""
    cfg = _load()
    chain = cfg.escalation_chain.get("code") or ()
    assert len(chain) >= 2, (
        f"escalation_chain.code = {chain!r}; must have ≥2 aliases so "
        "default-route demotion has a real safety net."
    )


def test_escalation_chain_implementer_only() -> None:
    """All escalation_chain aliases MUST be implementer-eligible (no review/judge)."""
    cfg = _load()
    for kind, chain in cfg.escalation_chain.items():
        for alias_name in chain:
            alias = cfg.registry.get(alias_name)
            assert "review" not in alias.tags, (
                f"escalation_chain.{kind} contains reviewer alias {alias_name!r}"
            )
            assert "judge" not in alias.tags, (
                f"escalation_chain.{kind} contains judge alias {alias_name!r}"
            )


def test_escalation_chain_first_entry_is_cheap_for_code() -> None:
    """The chain starts cheap and escalates upward — first entry MUST be cheap."""
    cfg = _load()
    chain = cfg.escalation_chain.get("code") or ()
    assert chain, "code chain missing"
    first_alias = cfg.registry.get(chain[0])
    assert "cheap" in first_alias.tags, (
        f"escalation_chain.code[0]={chain[0]!r} should be a cheap alias "
        "so the chain represents a real cost ladder."
    )
