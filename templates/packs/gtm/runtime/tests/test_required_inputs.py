"""A declared input that is absent stops the ledger — it does not move the figures.

**The defect this pins, and it shipped.** In the deployment this pack was ported out of,
`gtm validate` was run to emit `facts.json` for the first time. The pack's `data/` directory was
empty, so `ci.load()` found no target universe, `forecast.compute()` fell through to its
un-grounded branch, and five figures came out lower — the headline M24 ARR by 24%, the
key-account ARR by a quarter, both entry multiples correspondingly up.

The gate said `GATE PASSED` and exited 0. Its one signal was a WARN — "key-account motion not
universe-grounded" — indistinguishable in weight from a formatting nit. The committed `FACTS.md`
was overwritten with the lower numbers, they reached `facts.json`, and from there the downstream
audit; and the commit message asserted the *previous* values had been stale. They had not been.
The input had gone missing.

That is worse than the `[verify]` markers this ledger was built to remove. A `[verify]` is
visibly not a number. These were plausible numbers of the right order of magnitude, published
with the same `MODELED` tag they carry when the universe is present, and nothing anywhere said
the model had run without a declared input.

So: an input the config DECLARES must be present, or the ledger is not written. Config decides
which inputs are declared — `sources.customer_intelligence.enabled` is a statement that the
universe is part of this model, and a model that quietly runs without a part of itself is the
whole defect class.
"""
from __future__ import annotations

import json

import pytest

from gtm import validate


#: The figures whose value changes when the target universe is absent. Measured by moving the
#: universe artifact aside and recomputing, not assumed from reading the code.
CI_DEPENDENT = {"m24_base_arr_usd", "ntm_arr_usd", "ntm_entry_multiple",
                "m24_entry_multiple", "fde_arr_per_account_usd"}


@pytest.fixture
def declared(monkeypatch):
    """State that this model USES the target universe.

    The shipped example config ships `sources.customer_intelligence.enabled: false`, because a
    new project has no universe to point at. Everything below is about what happens when the
    config DOES declare the source, so each of these tests states that itself rather than
    depending on a config value a project is expected to change.
    """
    cfg = validate.config()
    cfg.setdefault("sources", {}).setdefault("customer_intelligence", {})
    monkeypatch.setitem(cfg["sources"]["customer_intelligence"], "enabled", True)
    return cfg


@pytest.fixture
def no_universe(monkeypatch):
    """The state the repo was actually in: ci declared enabled, no universe artifact."""
    monkeypatch.setattr(validate.ci, "load", lambda *a, **k: None)
    monkeypatch.setattr(validate.ci, "drivers", lambda *a, **k: None)
    if hasattr(validate.forecast.compute, "cache_clear"):
        validate.forecast.compute.cache_clear()


# ─── the writers refuse ──────────────────────────────────────────────────────

def test_the_json_ledger_is_not_written_when_a_declared_input_is_absent(
        sandboxed, declared, no_universe):
    with pytest.raises(validate.MissingInput) as e:
        validate.write_facts_json()

    assert not (sandboxed / "facts.json").exists(), "a partial ledger was left on disk"
    assert "customer_intelligence" in str(e.value) or "universe" in str(e.value).lower()


def test_the_markdown_ledger_is_not_written_either(sandboxed, declared, no_universe):
    """Both renderings or neither. A `FACTS.md` that disagrees with a refused `facts.json` is
    the two-producer split this ledger exists to prevent, arriving by a different door."""
    with pytest.raises(validate.MissingInput):
        validate.write_facts_md()

    assert not (sandboxed / "FACTS.md").exists()


def test_the_refusal_names_the_input_the_remedy_and_the_figures_at_stake(
        sandboxed, declared, no_universe):
    """A refusal that says only "an input is missing" leaves the reader to guess what moved."""
    with pytest.raises(validate.MissingInput) as e:
        validate.write_facts_json()
    msg = str(e.value)

    assert "gtm.targets" in msg or "targets" in msg, "must name how to supply it"
    assert any(k in msg for k in CI_DEPENDENT), "must name at least one affected figure"


# ─── the gate blocks rather than warns ───────────────────────────────────────

def test_an_absent_declared_input_is_a_block_not_a_warn(declared, no_universe):
    """It was a WARN, ranked alongside "run /gtm.targets" as though it were a to-do. A WARN on
    a condition that moves a published figure by 24% is a category error."""
    findings = validate.check_ci_grounding(validate.config())

    assert findings, "the gate said nothing at all"
    assert any(f.level == validate.V.BLOCK for f in findings), (
        f"only {[f.level for f in findings]} for an absent declared input")


# ─── a cited `0` is a statement, not a missing citation ──────────────────────
# The same falsiness class as `founder_pct_pre` in the ledger emitter, one gate over. The drivers
# `ci.drivers()` returns are `None` when it could not compute them and a NUMBER when it did — so
# `if not d.get(...)` reads a universe that states zero as one that states nothing, and the gate
# then blocks with "missing/uncited" over a figure that is present, cited and zero. The reader
# goes looking for a citation defect that is not there.


def _grounded(monkeypatch, **drivers):
    """A universe-grounded forecast whose drivers are exactly what this case is about."""
    d = {"addressable_accounts": 40, "runway_molecules_per_account": 3,
         "total_revenue_at_risk_musd": 900, **drivers}
    monkeypatch.setattr(validate.forecast, "compute", lambda *a, **k: {"ci_drivers": d})
    return d


def test_a_cited_expansion_runway_of_zero_is_not_reported_as_uncited(monkeypatch):
    """`runway_molecules_per_account` is the median expansion unit count over the viable
    accounts — `0` when none of them carries a second one. That still blocks (a key-account
    thesis with no expansion runway is not fundable), but it is not the citation defect the
    message claimed."""
    _grounded(monkeypatch, runway_molecules_per_account=0)

    findings = validate.check_ci_grounding(validate.config())
    blocks = [f for f in findings if f.level == validate.V.BLOCK]

    assert blocks, "a universe with no expansion runway must still block"
    assert not any(w in blocks[0].msg.lower() for w in ("missing", "uncited")), (
        f"a cited runway of 0 is reported as absent: {blocks[0].msg}")
    assert "0" in blocks[0].msg, f"the block does not say what the universe states: {blocks[0].msg}"


def test_an_absent_expansion_runway_is_still_the_uncited_case(monkeypatch):
    """The other half — `None` is the driver that could not be computed, and that message must
    keep pointing at the citation."""
    _grounded(monkeypatch, runway_molecules_per_account=None)

    blocks = [f for f in validate.check_ci_grounding(validate.config())
              if f.level == validate.V.BLOCK]

    assert blocks and "uncited" in blocks[0].msg


def test_a_cited_revenue_at_risk_of_zero_is_not_reported_as_a_gap(monkeypatch):
    """`total_revenue_at_risk_musd` rounds a sum of per-account figures, so a universe of small
    exposures states `0` $M. A GAP is a figure the snapshot does not carry; this one it does."""
    _grounded(monkeypatch, total_revenue_at_risk_musd=0)

    warns = [f for f in validate.check_ci_grounding(validate.config()) if f.level == validate.V.WARN]

    assert not any("gap" in f.msg.lower() for f in warns), (
        f"a stated $0M at risk is reported as a snapshot gap: {[f.msg for f in warns]}")


def test_an_absent_revenue_at_risk_is_still_a_gap(monkeypatch):
    """And the half that must not move: nothing stated is still nothing stated."""
    _grounded(monkeypatch, total_revenue_at_risk_musd=None)

    warns = [f for f in validate.check_ci_grounding(validate.config()) if f.level == validate.V.WARN]

    assert any("GAP" in f.msg for f in warns)


# ─── an UNdeclared input is a different thing ────────────────────────────────

def test_a_disabled_source_does_not_block(sandboxed, no_universe, monkeypatch):
    """The discriminator is the config, not the file. A model that never claimed to use the
    universe is complete without it, and blocking there would make the guard noise."""
    cfg = validate.config()
    monkeypatch.setitem(cfg["sources"]["customer_intelligence"], "enabled", False)

    path = validate.write_facts_json()

    assert path.exists(), "a disabled source must not stop the ledger"


# ─── present is still fine ───────────────────────────────────────────────────

def test_the_ledger_writes_normally_when_every_declared_input_is_present(sandboxed, declared):
    """The other half. A guard that refuses everything is not a guard — and a check that cannot
    fail is the defect this whole harness is written against."""
    data = json.loads(validate.write_facts_json().read_text())

    assert CI_DEPENDENT <= set(data["figures"]), "the ci-dependent figures are not being published"
    assert data["figures"]["m24_base_arr_usd"]["value"] > 0
