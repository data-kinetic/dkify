"""Classification — the function that decides where every dollar goes.

`categorize` routes every transaction into the categories that `spend`, `close` and `runway`
add up, so a wrong answer here moves a published figure and nothing downstream can notice it
happened. In the deployment this pack was ported from, that function had no tests at all
until a rules-file edit silently rerouted a category and two reports began disagreeing about
the same month.

Three things are pinned:

**Precedence.** Rules beat Plaid's `personal_finance_category`, Plaid beats the fallback.
That order is the whole design — rules exist so an operator can correct a miscategorization
without touching code, and a rule that could be overruled by the source it corrects would be
pointless.

**Transfers.** `runway` and `close` skip `transfer` and `financing` outright. Money moving
between your own accounts is not burn, and a card payoff is not a second purchase — the
card's own line items are already in the outflow set, so counting the payoff double-books
every dollar on it.

**That the rules file was found at all.** See `test_config.py`; `_rules()` returning `[]` is
indistinguishable from a file with no rules in it.

The memos below are shaped like real bank descriptors — all-caps, vendor code, trailing
reference — because that is what the substring matcher actually meets. They name only the
vendors the shipped `rules.yaml` already names.
"""
from __future__ import annotations

import pytest

from cf.categorize import _PFC_MAP, _rules, categorize


# ─── Precedence ──────────────────────────────────────────────────────────────

def test_a_rule_beats_plaids_category():
    """Plaid files most SaaS under GENERAL_SERVICES, which maps to `software`. The rules file
    is how an operator says a particular vendor is really infrastructure."""
    assert categorize("AWS EMEA BILLING", None, "GENERAL_SERVICES") == "infrastructure"
    assert categorize("GUSTO PAY 1234", "Gusto", "GENERAL_SERVICES") == "payroll"


def test_a_rule_matches_the_merchant_when_the_memo_does_not():
    """Half the feed carries a useful `name` and half carries a useful `merchant_name`. A
    matcher that read only one would categorize half the store by Plaid's guess."""
    assert categorize("ACH DEBIT 8891244", "Slack", "GENERAL_MERCHANDISE") == "software"


def test_plaids_category_beats_the_fallback():
    assert categorize("nothing matches this", None, "BANK_FEES") == "fees"
    assert categorize("nothing matches this", None, None) == "other"


def test_an_unmapped_plaid_category_falls_back():
    """Plaid adds `personal_finance_category` values over time. An unknown one must land in
    `other`, not raise in the middle of a close."""
    assert categorize("nothing matches this", None, "SOMETHING_PLAID_ADDED_LATER") == "other"


def test_matching_is_case_insensitive():
    """Bank descriptors arrive upper-cased; the rules file is written lower-case."""
    assert categorize("SLACK T014CCH50J2", None, None) == "software"
    assert categorize("slack t014cch50j2", None, None) == "software"


# ─── Transfers are not spend ─────────────────────────────────────────────────

def test_plaid_transfers_are_transfers_in_both_directions():
    """Excluding only the outflow half would improve gross spend and make net burn worse:
    the paired inflow leg counts as operating income until both are excluded."""
    assert categorize("ONLINE BANKING TRANSFER", None, "TRANSFER_OUT") == "transfer"
    assert categorize("ONLINE BANKING TRANSFER", None, "TRANSFER_IN") == "transfer"


def test_the_categories_the_reports_exclude_are_reachable():
    """`runway.compute` and the burn figure skip exactly `transfer` and `financing`. If no
    rule and no Plaid mapping could ever produce them, that exclusion is dead code and every
    internal transfer is counted as burn."""
    reachable = {category for _needle, category in _rules()} | set(_PFC_MAP.values())

    assert {"transfer", "financing"} <= reachable


def test_the_rules_file_marks_internal_transfers_too():
    """Plaid only sees `TRANSFER_OUT` when it recognises the movement. A wire between two of
    your own accounts usually arrives as an ordinary memo, so the rules file has to carry
    patterns for it — the shipped ones are placeholders a project replaces with its own.
    """
    assert any(category == "transfer" for _needle, category in _rules()), (
        "rules.yaml has no `transfer` rule — every internal transfer counts as spend"
    )
