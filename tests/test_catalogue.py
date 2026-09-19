"""Model configuration vs the provider catalogue — the check nothing was doing. [NOLOG]

On 2026-09-19 the shipped distributor pool named three OpenRouter models the provider had
retired, and priced a fourth at a third of its real rate. An id is validated for shape,
never for existence, so the first sign of any of it is a run failing at the provider after
the agent invocation has been paid for.
"""
from __future__ import annotations

import pytest

from dkify.catalogue import compare


def entry(prompt: float, completion: float) -> dict:
    """A catalogue row. Rates are per token there, per Mtok everywhere we display them."""
    return {"pricing": {"prompt": str(prompt / 1e6), "completion": str(completion / 1e6)}}


CATALOGUE = {
    "anthropic/claude-opus-5": entry(5.0, 25.0),
    "anthropic/claude-opus-4.1": entry(15.0, 75.0),
    "deepseek/deepseek-v4-flash-0731": entry(0.04, 0.08),
    "deepseek/deepseek-v4-flash-0910": entry(0.04, 0.08),
    "deepseek/deepseek-v4-pro-0813": entry(0.578, 1.734),
}


def test_a_retired_id_is_reported():
    """The one that costs real money: a dispatch to it fails at the provider."""
    drifts = compare({"reviewer": "anthropic/claude-4.7-opus-20260416"}, CATALOGUE)
    assert [d.kind for d in drifts] == ["retired"]
    assert "not in the provider catalogue" in drifts[0].detail


def test_a_stale_price_is_reported_with_both_numbers():
    """The real case: plan-premium claimed 5/25 while the live rate was 15/75, so every
    plan estimate understated by 3x — and reported it as confidently as a correct one."""
    drifts = compare(
        {"plan-premium": "anthropic/claude-opus-4.1"},
        CATALOGUE,
        {"plan-premium": {"prompt_per_mtok": 5.0, "completion_per_mtok": 25.0}},
    )
    assert [d.kind for d in drifts] == ["price"]
    assert "5.0/25.0" in drifts[0].detail and "15.0/75.0" in drifts[0].detail


def test_a_correct_price_is_silent():
    drifts = compare(
        {"plan-premium": "anthropic/claude-opus-5"},
        CATALOGUE,
        {"plan-premium": {"prompt_per_mtok": 5.0, "completion_per_mtok": 25.0}},
    )
    assert drifts == []


def test_a_newer_pinned_build_is_reported():
    """Pinning to a dated slug honours 'never a moving tag' and also means nothing
    notices when a later build lands. Pinning without this becomes rotting."""
    drifts = compare({"bulk": "deepseek/deepseek-v4-flash-0731"}, CATALOGUE)
    assert [d.kind for d in drifts] == ["newer"]
    assert "deepseek/deepseek-v4-flash-0910" in drifts[0].detail


def test_the_newest_pin_is_not_reported_as_having_a_newer_sibling():
    assert compare({"bulk": "deepseek/deepseek-v4-flash-0910"}, CATALOGUE) == []


def test_an_unrelated_dated_model_is_not_treated_as_a_sibling():
    """`-0813` on the pro line must not match the flash line's later date."""
    drifts = compare({"premium": "deepseek/deepseek-v4-pro-0813"}, CATALOGUE)
    assert drifts == []


def test_a_missing_price_row_is_not_a_price_drift():
    """No row means nobody has priced it, which `prices_age_days` already covers. This
    check must not invent a disagreement out of an absence."""
    assert compare({"x": "anthropic/claude-opus-5"}, CATALOGUE, {}) == []


def test_everything_at_once_is_ordered_by_alias():
    drifts = compare(
        {
            "b-retired": "gone/forever",
            "a-priced": "anthropic/claude-opus-4.1",
        },
        CATALOGUE,
        {"a-priced": {"prompt_per_mtok": 1.0, "completion_per_mtok": 2.0}},
    )
    assert [d.alias for d in drifts] == ["a-priced", "b-retired"]


# ---------- duplicated-by-necessity constants ----------

def test_the_two_model_marker_regexes_stay_identical():
    """`[model:alias]` is parsed by two regexes in two codebases.

    `dkify.graph.build._MODEL_RE` and `dkd.tasks._MODEL_RE` are byte-identical and
    deliberately duplicated: `templates/scaffold-distributor/pyproject.toml` does not
    declare dkify, and every dkify import inside dkd is deferred to a function body so
    the vendored runtime still works standalone. Sharing the pattern would turn a soft
    dependency into a hard one.

    So they cannot be merged — but they can be pinned together, the same way
    CACHE_DIRECTORIES is pinned to .dockerignore. If they ever diverge, `allocate` writes
    a marker that `graph` reads differently, and the two disagree about which task is
    routed where. See .dk/plans/routing-consolidation-investigation.md.
    """
    import re as _re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    patterns = {}
    for label, rel in (
        ("dkify", "src/dkify/graph/build.py"),
        ("dkd", "templates/scaffold-distributor/src/dkd/tasks.py"),
    ):
        source = (root / rel).read_text()
        match = _re.search(r"^_MODEL_RE = re\.compile\((.+)\)$", source, _re.M)
        assert match, f"{rel} no longer defines _MODEL_RE the expected way"
        patterns[label] = match.group(1)

    assert patterns["dkify"] == patterns["dkd"], (
        f"the `[model:alias]` parsers have diverged:\n"
        f"  dkify: {patterns['dkify']}\n"
        f"  dkd:   {patterns['dkd']}"
    )
