"""[FALSF] Config values come out of config.yaml, or the accessor says they could not.

Every accessor here is a one-liner, which is exactly what makes the failure mode worth a test
file of its own: a default written into `.get(key, 30)` that happens to equal the 30 in
config.yaml is unobservable. It agrees with the file on the day it is written, it keeps
agreeing after the key is renamed or mistyped, and the pack then runs on a value nobody
configured while `git diff` shows a config edit that looks like it took effect.

`windows.expiring_days` is the pointed case: 90 was both the configured window and the
fallback, so a `windowz:` typo would have gone on reporting a 90-day window over a file that
said 45 — and a renewal window that is quietly wrong announces itself as "nothing falls due".
"""
from __future__ import annotations

import pytest

from ops import config


@pytest.mark.parametrize("accessor,key", [
    ("facts_max_age_days", "max_age_days"),
    ("expiring_days", "expiring_days"),
])
def test_a_mistyped_config_key_raises_rather_than_falling_back_to_a_default(
        monkeypatch, accessor, key):
    """The accessor must fail on a key it cannot find, not substitute the value it expected.

    Both of these used `.get(..., <the same number config.yaml holds>)`, so the only way to
    observe the fallback was to remove the key — which is what a rename or a typo does, and
    which is why nobody ever observed it.
    """
    monkeypatch.setattr(config, "settings", lambda: {"facts": {}, "windows": {}})

    with pytest.raises(KeyError) as exc:
        getattr(config, accessor)()

    assert key in str(exc.value)


@pytest.mark.parametrize("accessor,section,key", [
    ("facts_max_age_days", "facts", "max_age_days"),
    ("expiring_days", "windows", "expiring_days"),
])
def test_the_configured_value_is_the_one_returned(monkeypatch, accessor, section, key):
    """The other half: pinning the raise alone would be satisfied by an accessor that always
    raises, and by one that returns the fallback for every key it does find."""
    monkeypatch.setattr(config, "settings", lambda: {section: {key: 45}})

    assert getattr(config, accessor)() == 45


def test_entity_has_no_fallback_company_name(monkeypatch):
    """`entity()` names the company the emitted ledger is about, and it must not invent one.

    The docstring says "no fallback" and nothing held it: the committed-config test below is
    `assert config.entity()`, which a hardcoded `"Example Corp"` satisfies perfectly. The
    cost of the fallback is one level up — `dk_runtime.facts.entity()` raises for a
    ledger that names nobody, which is its job, and it can only do it if a mistyped `companys:`
    key reaches it as an absence rather than as a plausible name stamped into `facts.json`.
    """
    monkeypatch.setattr(config, "settings", lambda: {"company": {}})

    with pytest.raises(KeyError) as exc:
        config.entity()

    assert "legal_names" in str(exc.value)


def test_an_empty_legal_names_list_names_nobody_and_raises_too(monkeypatch):
    """The other shape a fallback hides behind: the key is there and holds nothing.

    `(… or ["Example Corp"])[0]` passes the test above and fails here, which is why both
    are pinned — an empty list is a config that names no company just as much as a missing key.
    """
    monkeypatch.setattr(config, "settings", lambda: {"company": {"legal_names": []}})

    with pytest.raises(IndexError):
        config.entity()


def test_entity_is_the_first_legal_name_in_config(monkeypatch):
    """And the raise alone would be satisfied by an accessor that always raises."""
    monkeypatch.setattr(
        config, "settings", lambda: {"company": {"legal_names": ["A Co", "B Co"]}})

    assert config.entity() == "A Co"


def test_the_committed_config_carries_every_key_the_runtime_reads():
    """The accessors now refuse a missing key, so the shipped config.yaml has to hold them all.

    Without this the fix trades a silent wrong number for a loud crash on a fresh clone, which
    is better but not good. `settings()` is read unpatched here on purpose: this is a test
    about the committed file, not about the accessor.
    """
    config.settings.cache_clear()

    assert config.facts_max_age_days() > 0
    assert config.expiring_days() > 0
    assert config.entity()
    assert config.ledgers_dir().is_dir()
