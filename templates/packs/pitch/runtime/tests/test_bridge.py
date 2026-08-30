"""The upstream feed is read, checked, and never silently skipped.

`bridge.py` is the only read of upstream truth in this pack: no builder recomputes a figure,
so every number in the deck comes through here. That makes its staleness guard load-bearing —
a deck built from a three-month-old ledger looks exactly like a deck built from a current one.

**The defect this pins.** The guard did:

    try:
        age = (date.today() - date.fromisoformat(gen)).days
        ...
    except ValueError:
        pass

`date.fromisoformat` accepts `"2026-06-28"` and rejects `"2026-08-09T17:18:14"`. When
`gtm validate` began emitting `facts.json` it stamped a full timestamp, which is the more useful
form — and the guard started raising `ValueError` on every single run and swallowing it. It did
not warn that it could not check. It reported no warnings, which reads as "the feed is fresh".

A staleness check that silently stops checking is worse than no check, because the absence of
a warning is what everyone downstream relies on.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from pitch import bridge
from pitch.bridge import BridgeError

#: Resolved from this file rather than from `pitch._ctx`, because the source-reading cases below
#: exist to check what the pack declares about itself — borrowing the pack's own path resolution
#: would let the same bug write both sides of the test.
_RUNTIME = Path(__file__).resolve().parent.parent


def _days_ago(n: int, *, timestamp: bool = False) -> str:
    d = dt.date.today() - dt.timedelta(days=n)
    return f"{d.isoformat()}T09:30:00" if timestamp else d.isoformat()


#: A feed carrying one row in every section the builders read. `warnings()` reports two
#: independent defects — a stale stamp and a missing section — so the age cases below hand it a
#: sectionally-complete feed and the section cases below hand it a fresh one. Either test
#: asserting on a feed that is broken both ways would pass for the wrong reason.
#:
#: The numbers are neutral round figures, not a real model's output: this fixture is about the
#: SHAPE the bridge reads, and nothing here derives an assertion from a value's magnitude.
_COMPLETE = {
    "series": {"ramp": [1_000_000, 2_000_000]},
    "tables": {"scenarios": [{"id": "base", "total_arr": 12_000_000}],
               "round_options": [{"label": "Lead", "raise_usd": 5_000_000}],
               "use_of_funds": [{"category": "demand_gen", "amount_usd": 1_000_000}],
               "hires": [{"role": "Solution Engineer", "count": 1}],
               "unit_econ": {"nrr": 1.15},
               "market": {"tam_2025_usd": 40_000_000_000},
               "founder_pct_pre": 0.75,
               "target_universe": {"accounts": 100}},
}


# ─── the stamp format the producer actually emits ────────────────────────────

@pytest.mark.parametrize("timestamp", [False, True])
def test_a_stale_feed_warns_whichever_stamp_format_it_carries(feed, timestamp):
    """`gtm validate` emits `2026-08-09T17:18:14`; hand-written files carry `2026-06-28`.
    Both are valid ISO 8601 and both must be understood."""
    feed(generated=_days_ago(30, timestamp=timestamp))

    warnings = bridge.warnings()

    assert warnings, f"a 30-day-old feed produced no warning (timestamp={timestamp})"
    assert "30d old" in warnings[0]


@pytest.mark.parametrize("timestamp", [False, True])
def test_a_fresh_feed_is_quiet(feed, timestamp):
    """The other half — a guard that always fires is one people learn to ignore."""
    feed(generated=_days_ago(1, timestamp=timestamp), **_COMPLETE)

    assert bridge.warnings() == []


def test_the_boundary_is_the_configured_max_age(feed):
    """`max_age_days: 7`. Seven days is not yet stale; eight is."""
    feed(generated=_days_ago(7), **_COMPLETE)
    assert bridge.warnings() == []

    feed(generated=_days_ago(8), **_COMPLETE)
    assert bridge.warnings()


# ─── an unreadable stamp must not read as a fresh one ────────────────────────

@pytest.mark.parametrize("stamp", ["", "unknown", "28/06/2026", "2026-13-45"])
def test_an_unparseable_stamp_warns_instead_of_passing_silently(feed, stamp):
    """The exact hole. If the guard cannot tell how old the feed is, the honest output is
    "I cannot tell" — not silence, which is indistinguishable from "it is fresh"."""
    feed(generated=stamp)

    warnings = bridge.warnings()

    assert warnings, f"stamp {stamp!r} disabled the staleness check without saying so"
    assert any("generated" in w or "stamp" in w for w in warnings)


def test_a_missing_stamp_warns(feed):
    feed(generated=None)

    assert bridge.warnings()


def test_a_feed_stamped_in_the_future_warns(feed):
    """The other end of the same hole, which the pack's own guard never covered.

    The check was `age > max_age_days`, and a feed stamped ahead of today has a negative age —
    so a producer with a skewed clock, or a hand-edited stamp, bought itself a ledger that
    reads as permanently fresh. `dk_runtime.facts` calls that out instead of letting the
    arithmetic round it away.
    """
    ahead = (dt.date.today() + dt.timedelta(days=3)).isoformat()
    feed(generated=ahead)

    warnings = bridge.warnings()

    assert warnings, "a feed stamped three days in the future reported as fresh"
    assert "future" in warnings[0]


# ─── absence is loud ─────────────────────────────────────────────────────────

def test_a_missing_feed_raises_and_names_the_command_that_makes_it(tmp_path, monkeypatch):
    from pitch import _ctx as ctx_mod, bridge as b

    monkeypatch.setattr(ctx_mod, "resolve", lambda rel: tmp_path / "nope.json")
    monkeypatch.setattr(b, "resolve", lambda rel: tmp_path / "nope.json", raising=False)
    b.load.cache_clear()

    with pytest.raises(BridgeError) as e:
        b.load()

    assert "gtm validate" in str(e.value)


def test_a_truncated_ledger_raises_a_bridge_error_like_any_other_bad_feed(feed):
    """A half-written facts.json is a feed defect, and callers catch feed defects as
    `BridgeError`. Letting the raw `json.JSONDecodeError` escape meant `pitch validate`'s
    `except BridgeError` — which exists to turn a bad feed into a BLOCK line — walked straight
    past the one case where the file on disk is actively damaged.
    """
    feed(raw='{"generated": "2026-08-09", "figures": {"raise_amount_usd":')

    with pytest.raises(BridgeError):
        bridge.load()


def test_a_figure_the_ledger_does_not_carry_raises(feed):
    """No default, no placeholder. A deck rendering `[verify]` where a number belongs is the
    failure mode this whole harness has been removing."""
    feed(figures={"raise_amount_usd": {"display": "$5,000,000", "value": 5_000_000}})

    assert bridge.fig("raise_amount_usd") == "$5,000,000"
    with pytest.raises(BridgeError):
        bridge.fig("no_such_figure")


# ─── a section the feed does not carry is not an empty section ───────────────
# The same defect as the figures, one shape out. `series()` answered `[]` and `tbl()` answered
# `None` for a name the ledger omits, and the call sites compounded it: `deck.py` writes
# `b.tbl("scenarios") or []` at five places. `gtm validate` emitted `"series": {}, "tables": {}`
# for months, so the deck rendered a growth chart with no ramp, a ladder with no scenarios, an
# appendix with no round options and a use-of-funds chart with no bars — and reported success.
#
# The resolution: these lookups raise like `fig()` does. A figure and a section are the same
# kind of claim about the feed, and there is no reason one fails loudly and the other returns
# a shape that renders as a blank. `has_series()` / `has_table()` are how a builder asks about
# a section that is genuinely optional.

def test_an_absent_series_raises_instead_of_answering_an_empty_list(feed):
    """`[]` is what `deck.build_spec` charts. It has to be impossible to get one by accident."""
    feed(**_COMPLETE)

    assert bridge.series("ramp") == [1_000_000, 2_000_000]
    with pytest.raises(BridgeError) as e:
        bridge.series("no_such_series")

    assert "no_such_series" in str(e.value)


def test_an_absent_table_raises_instead_of_answering_none(feed):
    """`None` is what `b.tbl(...) or []` turns into an empty table with no rows."""
    feed(**_COMPLETE)

    assert bridge.tbl("scenarios") == [{"id": "base", "total_arr": 12_000_000}]
    with pytest.raises(BridgeError) as e:
        bridge.tbl("no_such_table")

    assert "no_such_table" in str(e.value)


def test_a_feed_with_the_sections_stubbed_empty_is_not_treated_as_present(feed):
    """The exact bytes `gtm validate` used to emit. `series: {}` is a producer that wrote the
    section and put nothing in it; nothing downstream may read that as data."""
    feed(series={}, tables={})

    with pytest.raises(BridgeError):
        bridge.series("ramp")
    with pytest.raises(BridgeError):
        bridge.tbl("scenarios")


def test_has_series_and_has_table_are_how_a_builder_asks_about_an_optional_section(feed):
    """The sanctioned escape hatch, and the one a call site must use instead of `or []`.
    Both stay total — asking never raises, only reading does."""
    feed(**_COMPLETE)

    assert bridge.has_series("ramp") and not bridge.has_series("nope")
    assert bridge.has_table("scenarios") and not bridge.has_table("nope")


# ─── the gate has to show the real state of the feed ─────────────────────────

def test_the_gate_names_every_section_the_builders_need_and_the_feed_lacks(feed):
    """`pitch validate` and `pitch facts` both print `bridge.warnings()`. With the sections
    stubbed empty they printed nothing at all, so the only signal that the deck had no data in
    it was looking at the deck. Each missing section is named, with what stops rendering.
    """
    feed(series={}, tables={})

    warnings = bridge.warnings()

    for name in ("ramp", "scenarios", "round_options", "use_of_funds", "hires", "unit_econ",
                 "market", "founder_pct_pre", "target_universe"):
        assert any(f"`{name}`" in w for w in warnings), f"nothing warned about the missing {name}"
    assert any("gtm validate" in w for w in warnings), "no warning names the command that fixes it"


def test_a_complete_feed_produces_no_section_warnings(feed):
    """The other half — a gate that always complains is one people learn to scroll past."""
    feed(**_COMPLETE)

    assert bridge.warnings() == []


def test_the_required_section_list_matches_what_the_builders_actually_ask_for(feed):
    """The registry is hand-declared so each entry can say which slide it feeds. Hand-declared
    lists drift, so read the names back out of `deck.py` / `docs.py` and assert they agree —
    otherwise a builder could start reading a section the gate never checks for, which is the
    silent-empty-render hole reopening under a different name.
    """
    src = "\n".join(p.read_text() for p in sorted((_RUNTIME / "pitch").glob("*.py"))
                    if p.name != "bridge.py")
    asked_series = set(re.findall(r'\.series\(\s*["\'](\w+)["\']', src))
    asked_tables = set(re.findall(r'\.tbl\(\s*["\'](\w+)["\']', src))

    assert asked_series and asked_tables, "read no sections out of the builders — the regex drifted"
    assert asked_series == set(bridge.REQUIRED_SERIES) | set(bridge.CONDITIONAL_SERIES)
    assert asked_tables == set(bridge.REQUIRED_TABLES) | set(bridge.CONDITIONAL_TABLES)
    for required, conditional in ((bridge.REQUIRED_SERIES, bridge.CONDITIONAL_SERIES),
                                  (bridge.REQUIRED_TABLES, bridge.CONDITIONAL_TABLES)):
        assert not (set(required) & set(conditional)), (
            "a section cannot be both unconditionally required and legitimately absent")


# ─── producer and consumer must agree about what is optional ─────────────────
# `gtm.validate.canonical_tables()` emits `market`, `hires` and `target_universe` only when the
# model carries them. This pack listed all three as REQUIRED, so the gate reported a feed that
# was doing exactly what it should as a broken one — and pointed at `/gtm.validate`, which would
# emit the identical feed again.
#
# `target_universe` is the sharp case. `gtm.validate._check_inputs` REFUSES to write the ledger
# when `sources.customer_intelligence` is enabled and the universe cannot be read, so the
# section can only be absent when that source is DISABLED upstream: a deliberate statement that
# this model does not use a target universe. Demanding it back is demanding something the
# producer has said it does not have.

def test_a_conditionally_produced_section_is_not_reported_as_an_unwritten_feed(feed):
    """The absence is still reported — the why-now slide really does lose its universe — but
    with the remedy that applies, not the one for a feed nobody emitted."""
    feed(series=_COMPLETE["series"],
         tables={k: v for k, v in _COMPLETE["tables"].items() if k != "target_universe"})

    warned = [w for w in bridge.warnings() if "target_universe" in w]

    assert len(warned) == 1, f"expected one warning about target_universe, got {warned}"
    assert "gtm validate" not in warned[0], (
        f"the gate sends the reader to the command that produced this very feed: {warned[0]}")
    assert "customer_intelligence" in warned[0], (
        f"the warning does not name what actually governs the section: {warned[0]}")


def test_the_read_that_actually_stops_the_render_carries_the_same_split(feed):
    """The split was applied to the gate's warning and not to the accessors — and the accessors
    are where a user meets this first, because `deck.py` / `docs.py` die on the read whether or
    not `pitch validate` ever ran.

    `tbl()` delegates to `dk_runtime.facts`, whose generic miss message is "Re-emit the ledger,
    or use `has_table(...)`" — the exact misdirection the split exists to remove, arriving
    through the door the reader opens first.
    """
    feed(series=_COMPLETE["series"],
         tables={k: v for k, v in _COMPLETE["tables"].items() if k != "target_universe"})

    with pytest.raises(BridgeError) as e:
        bridge.tbl("target_universe")

    assert "gtm validate" not in str(e.value), (
        f"the read sends the reader to the command that produced this very feed: {e.value}")
    assert "customer_intelligence" in str(e.value), (
        f"the read does not name what actually governs the section: {e.value}")


def test_the_accessors_and_the_gate_give_the_same_remedy_for_every_section(feed):
    """The class, not the one section: every registered series and table, through both doors.

    Two places decide what a reader is told about an absent section — `missing_sections()` and
    the accessor that raises — and they must not be able to disagree. A conditional section may
    never be answered with "re-emit the feed"; a required one must always be.
    """
    feed(series={}, tables={})
    read = {"series": bridge.series, "table": bridge.tbl}

    for kind, required, conditional in (("series", bridge.REQUIRED_SERIES, bridge.CONDITIONAL_SERIES),
                                        ("table", bridge.REQUIRED_TABLES, bridge.CONDITIONAL_TABLES)):
        for name, why in required.items():
            with pytest.raises(BridgeError) as e:
                read[kind](name)
            assert "gtm validate" in str(e.value), (
                f"the {kind} `{name}` is always produced, but its miss does not say so: {e.value}")
            assert why in str(e.value), (
                f"the {kind} `{name}` miss does not say what stops rendering: {e.value}")
        for name, (why, remedy) in conditional.items():
            with pytest.raises(BridgeError) as e:
                read[kind](name)
            assert "gtm validate" not in str(e.value), (
                f"conditional {kind} `{name}` sends the reader to `/gtm.validate`: {e.value}")
            assert why in str(e.value) and remedy.rstrip(".") in str(e.value), (
                f"conditional {kind} `{name}` does not carry its declared remedy: {e.value}")


def test_a_scalar_section_stating_zero_is_carried_not_reported_missing(feed):
    """The consumer half of the producer defect fixed in `gtm.validate._emit_declared`.

    `founder_pct_pre` is a value `config.yaml` states and gtm passes through, so a feed can
    legitimately carry `0` — a cap table with no founder stake left pre-round. That must read as
    the statement it is: present, quoted by `docs.py` as "0.0%", and NOT reported as a section
    the feed lacks. Presence, not truthiness, is the only honest test on this side too.
    """
    feed(series=_COMPLETE["series"],
         tables={**_COMPLETE["tables"], "founder_pct_pre": 0.0})

    assert bridge.has_table("founder_pct_pre")
    assert bridge.tbl("founder_pct_pre") == 0.0
    assert not [w for w in bridge.warnings() if "founder_pct_pre" in w], (
        "a stated 0 founder stake is reported as a hole in the feed")


def test_a_newly_declared_conditional_section_needs_no_second_fix(feed, monkeypatch):
    """A section in the same class as `target_universe`, of the kind the registries do not carry
    today: a conditionally-produced SERIES.

    The original split covered tables only, and covered them in the gate only. If the fix were
    to the two reproductions rather than to the class, declaring a new conditional section —
    especially on the series half — would reopen both holes at once: the gate would name it and
    the read would still recite the shared "re-emit the ledger". Register one and check both
    doors.
    """
    monkeypatch.setitem(bridge.CONDITIONAL_SERIES, "partner_ramp",
                        ("the partner-motion curve on go-to-market",
                         "gtm emits it only when `forecast.motions.partner` is configured. "
                         "Configure the motion upstream, or stop rendering the partner curve."))
    feed(**_COMPLETE)

    warned = [w for w in bridge.warnings() if "partner_ramp" in w]
    with pytest.raises(BridgeError) as e:
        bridge.series("partner_ramp")

    assert len(warned) == 1 and "gtm validate" not in warned[0], warned
    assert "forecast.motions.partner" in warned[0]
    assert "gtm validate" not in str(e.value), (
        f"the read still recites the re-emit remedy for a conditional section: {e.value}")
    assert "forecast.motions.partner" in str(e.value)
    assert "go-to-market" in str(e.value), f"the read does not say what stops rendering: {e.value}"


def test_a_section_no_builder_declares_keeps_the_shared_message(feed):
    """The registries describe what this pack reads. For a name outside them there is nothing
    pack-specific to say, and inventing a remedy would be worse than the generic one."""
    feed(**_COMPLETE)

    with pytest.raises(BridgeError) as e:
        bridge.tbl("no_such_table")

    assert "no_such_table" in str(e.value)


def test_a_missing_required_section_still_names_the_producer(feed):
    """The other half. `scenarios` is built from a config block gtm cannot run without, so a
    feed lacking it IS an unfinished write, and re-emitting is exactly the fix."""
    feed(series=_COMPLETE["series"],
         tables={k: v for k, v in _COMPLETE["tables"].items() if k != "scenarios"})

    warned = [w for w in bridge.warnings() if "scenarios" in w]

    assert len(warned) == 1, f"expected one warning about scenarios, got {warned}"
    assert "gtm validate" in warned[0]


# ─── an empty tag is a different fact from an absent one ─────────────────────

def test_an_explicitly_empty_confidence_tag_is_not_reported_as_untagged(feed):
    """`or "—"` collapsed a tag the producer emitted as empty into the same em-dash it uses
    for a tag the producer never wrote. Those are different defects upstream — one is a
    figure whose provenance field was cleared, the other is a figure that never had the
    field — and the em-dash is only honest about the second.
    """
    feed(figures={"emptied": {"display": "$1", "confidence": ""},
                  "untagged": {"display": "$2"}})

    assert bridge.confidence("emptied") == ""
    assert bridge.confidence("untagged") == "—"


def test_an_unknown_figure_still_raises_rather_than_reporting_a_tag(feed):
    """Reading off the record must not turn a key-miss into a placeholder: `figure()` raises
    for a key the ledger has never heard of, and that has to keep travelling."""
    feed(figures={"emptied": {"display": "$1", "confidence": ""}})

    with pytest.raises(BridgeError):
        bridge.confidence("no_such_figure")


# ─── the entity is read the way the producers actually write it ──────────────

def test_an_entity_named_only_on_the_figure_record_is_still_read(feed):
    """`entity()` tested `data["entity"]` — the top-level envelope key — and answered '' for
    anything else. But `Ledger.entity()` also falls back to `figures["entity"]["display"]`,
    which is a rendering `gtm validate` emits.

    The cost is not a blank string in isolation: `validate.gate` interpolates this into a BLOCK,
    so a feed naming its entity that way printed `raise entity must be , not the product brand
    <X>` — a blocking finding that names no entity at all.
    """
    feed(entity=None, figures={"entity": {"display": "Example Corp", "value": None}})

    assert bridge.entity() == "Example Corp"


def test_a_ledger_that_names_nobody_still_answers_the_empty_string(feed):
    """The behaviour `validate.gate` and `docs` are written against stays put — only the
    no-entity case is caught, and it is caught rather than guessed at."""
    feed(entity=None, figures={"raise_amount_usd": {"display": "$5,000,000"}})

    assert bridge.entity() == ""


def test_a_damaged_feed_does_not_read_as_an_unnamed_one(feed):
    """Catching must not widen into swallowing. A missing or truncated ledger is not a ledger
    with no entity in it, and `''` here would let the deck render under no name at all."""
    feed(raw='{"generated": "2026-08-09", "figures": {"entity":')

    with pytest.raises(BridgeError):
        bridge.entity()
