"""Targeted coverage for `config.yaml` — the one file every module reads.

A malformed or truncated edit does not announce itself: `yaml.safe_load` returns whatever
parsed, callers `.get()` their way past the gap, and the harness runs on defaults nobody
chose. In the deployment this was ported from, three blocks disappeared that way without a
single error.

So this checks that the blocks other code depends on are actually present, rather than that
the file parses.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import cf
from cf._ctx import cf_root, config

#: The package under test, located from its own `__file__` rather than from the pack root.
#: `cf_root()/runtime/cf` is the same directory on both layouts, but only this is guaranteed
#: to be the code the rest of the suite actually imported.
CF_SOURCE = Path(cf.__file__).resolve().parent

#: Top-level blocks something in `cf/` reads. A missing one degrades silently to a default.
REQUIRED_BLOCKS = ("company", "plaid", "outputs", "spend", "financing")


@pytest.mark.parametrize("block", REQUIRED_BLOCKS)
def test_the_block_is_present(block):
    assert isinstance(config().get(block), dict), f"config.yaml lost the `{block}` block"


def test_the_match_block_carries_both_tolerances():
    """`reconcile` indexes these rather than defaulting, so a gap breaks at run time — in the
    command that decides whether money arrived. This says which key."""
    match = config()["financing"]["match"]

    for key in ("amount_tolerance_usd", "date_window_days"):
        assert key in match, f"financing.match.{key} is missing"
        assert isinstance(match[key], (int, float)), key


def test_every_practice_the_code_writes_to_is_configured():
    """`practice_dir` indexes `outputs.practices[name]`, so a practice named in code and
    absent from config is a `KeyError` at the end of a report run — after the work.

    The names are read out of the runtime rather than restated here, so this cannot fall
    behind a practice added later.
    """
    source = "\n".join(p.read_text() for p in sorted(CF_SOURCE.glob("*.py")))
    used = set(re.findall(r'(?:practice_dir|write|write_period)\(\s*["\']([a-z-]+)["\']', source))
    assert used, "read no practice names out of the runtime — the regex has drifted"

    configured = set(config()["outputs"]["practices"])
    assert used <= configured, f"written to but not configured: {sorted(used - configured)}"


def test_every_budgeted_category_is_reachable_from_categorization():
    """A budget line no classification can ever produce shows `$0.00` actual against it in
    every spend report, forever — which reads as underspend rather than as a broken mapping.

    The deployment's version of this checked rules against its chart of accounts; this pack
    has no chart, and `spend.budgets_usd` is what the report actually compares against.
    """
    from cf.categorize import _PFC_MAP, _rules

    reachable = {category for _needle, category in _rules()}
    reachable |= set(_PFC_MAP.values())
    reachable.add("other")                      # the fallback

    budgeted = set(config()["spend"].get("budgets_usd") or {})
    assert budgeted <= reachable, (
        f"budget categories nothing can be categorized into: {sorted(budgeted - reachable)}"
    )


def test_the_rules_file_resolves_on_either_layout():
    """`_rules()` returns `[]` when it cannot find the file — and an empty rule set is not an
    error anywhere downstream, it simply means every transaction is categorized by Plaid's
    guess. Silent, and it moves every total in the spend and close reports.

    The path in config is written for one layout (`.dk-cf/templates/rules.yaml`); a pack at
    `.dk/packs/cf/` resolves it through the `cf_root()` fallback instead. This asserts the
    fallback is load-bearing rather than decorative.
    """
    from cf.categorize import _rules

    assert (cf_root() / "templates" / "rules.yaml").is_file()
    assert _rules(), "no categorization rules loaded — check `spend.rules_file`"


def test_config_is_cached_not_reread_per_call():
    """Every module calls `config()` freely; re-reading and re-parsing the YAML per call
    would also mean two callers could disagree mid-run after an edit."""
    assert config() is config()
