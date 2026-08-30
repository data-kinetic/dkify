"""[NOSWL][FALSF][TYPED] The shared ledger reader fails loudly, in every way the three it replaces did not.

cf, pitch and board each wrote this reader, and each one turned a missing or unreadable feed
into something that renders:

    cf.fullaudit._facts   missing file  -> {}                 -> ten figures printed `[verify]`
    board.bridge._ledger  missing file  -> {"figures": {}}    -> every figure printed an em-dash
    board.bridge.fig      missing key   -> "—"
    pitch.bridge.warnings unreadable stamp -> [] (swallowed)  -> silence, which reads as "fresh"

The pitch case is the sharpest one. Its guard did:

    try:
        age = (date.today() - date.fromisoformat(gen)).days
        ...
    except ValueError:
        pass

`date.fromisoformat` accepts `"2026-06-28"` and rejects `"2026-08-09T17:18:14"`. The day
`gtm validate` started stamping a full timestamp — the more useful form — the guard began
raising on every run and swallowing its own failure. It never said it could not check. It
reported no warnings, and no warning is what everyone downstream reads as "the feed is fresh".

These tests carry the intent of the 26 in `.dk/packs/pitch/runtime/tests/test_bridge.py` and
`.dk/packs/board/runtime/tests/test_bridge.py`, against the one reader that now replaces both.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import pytest

from dk_runtime.paths import repo_root

from dk_runtime import facts
from dk_runtime.facts import (
    Ledger,
    LedgerKeyMissing,
    LedgerMalformed,
    LedgerMissing,
    LedgerSpec,
    Ledgers,
    load,
    parse_stamp,
)

REPO = repo_root(__file__)

FIG = {"post_money_usd": {"label": "Post-money valuation", "display": "$77,000,000",
                          "value": 77_000_000, "confidence": "DERIVED", "source": "gtm model"}}


def _days_ago(n: int, *, timestamp: bool = False) -> str:
    d = dt.date.today() - dt.timedelta(days=n)
    return f"{d.isoformat()}T09:30:00" if timestamp else d.isoformat()


def _spec(path, name="gtm facts", **kw) -> LedgerSpec:
    kw.setdefault("remedy", "run `gtm validate`")
    kw.setdefault("report", "the pitch deck")
    return LedgerSpec(name=name, path=path, **kw)


# ─── absence is loud ─────────────────────────────────────────────────────────

def test_a_missing_ledger_raises_and_names_path_remedy_and_the_blocked_report(tmp_path):
    """The three facts a reader of the traceback needs, and the reason none of the three packs
    returning `{}` was ever acceptable."""
    missing = tmp_path / "nope.json"

    with pytest.raises(LedgerMissing) as e:
        load(missing, name="gtm facts", remedy="run `gtm validate`", report="FINANCIAL-AUDIT.md")

    msg = str(e.value)
    assert "nope.json" in msg
    assert "gtm validate" in msg
    assert "FINANCIAL-AUDIT.md" in msg


def test_there_is_no_path_that_answers_an_empty_ledger(tmp_path):
    """The defect itself: every accessor on an absent feed must raise, not return a falsy
    value a caller can render. `has()` included — the file never being written is not an
    answer to "does this ledger carry that key"."""
    led = Ledger(_spec(tmp_path / "nope.json"))

    for call in (lambda: led.data, lambda: led.display("x"), lambda: led.has("x"),
                 lambda: led.entity(), lambda: led.warnings(), lambda: led.series("s"),
                 lambda: led.table("t"), lambda: led.generated()):
        with pytest.raises(LedgerMissing):
            call()


def test_a_ledger_deleted_after_it_was_read_stops_answering(write_ledger):
    """Existence is re-checked per access rather than cached with the parse, so a feed that
    vanishes mid-run cannot be served from memory as though it were still there."""
    path = write_ledger(figures=FIG)
    led = load(path, name="gtm facts")
    assert led.display("post_money_usd")

    path.unlink()

    with pytest.raises(LedgerMissing):
        led.display("post_money_usd")


@pytest.mark.parametrize("content", ['{"figures": {},', "[]", '"a string"'])
def test_a_truncated_or_non_object_ledger_raises_instead_of_reading_as_empty(write_ledger, content):
    """`cf` did `data.get("figures", {}) if isinstance(data, dict) else {}` — a half-written
    file produced exactly the same silent empty result as a missing one."""
    path = write_ledger(raw=content)

    with pytest.raises(LedgerMalformed) as e:
        load(path, name="gtm facts")

    assert str(path) in str(e.value)


def test_a_section_of_the_wrong_shape_raises(write_ledger):
    """`series: []` (a list, as an empty ledger sometimes serialises) would otherwise make
    every named series silently absent."""
    path = write_ledger(figures=FIG, series=[])

    with pytest.raises(LedgerMalformed):
        load(path, name="gtm facts")


@pytest.mark.parametrize("raw", [
    "{}",                                                        # the empty envelope
    '{"generated": "2026-08-09T17:18:14", "entity": "Example Corp"}',   # stamped, sectionless
    '{"generated": "2026-08-09", "series": {}, "tables": {}}',   # every section but the one
])
def test_a_ledger_with_no_figures_section_raises_rather_than_loading_clean(write_ledger, raw):
    """The envelope check only rejected a section that was PRESENT and wrongly typed, so a
    ledger carrying no sections at all parsed, and every accessor on it politely answered "no".

    That is rule 1 of this module contradicted by its own reader: `{}` loaded, `has()` returned
    False, and `cf.fullaudit` read `figures` off it as `{}` and rendered ten `[verify]` markers
    while exiting 0 — the silent-empty path the reader was extracted to close, one layer down.
    A producer that wrote an envelope without a `figures` section did not finish."""
    path = write_ledger(raw=raw)

    with pytest.raises(LedgerMalformed) as e:
        load(path, name="gtm facts")

    assert "figures" in str(e.value)
    assert str(path) in str(e.value)


def test_an_explicitly_empty_figures_section_is_a_legitimate_ledger(write_ledger):
    """The other half, and the line the rule above is drawn on.

    `figures: {}` is a producer saying "no figures" — the board ledger contributes only series
    and tables in exactly this shape. A producer that never wrote the section said nothing at
    all. Refusing both would make a feed that is doing its job indistinguishable from one that
    never ran, which is the same conflation running the other way."""
    led = load(write_ledger(figures={}, tables={"delivery": [{"row": 1}]}), name="board facts")

    assert led.has("post_money_usd") is False
    assert led.table("delivery") == [{"row": 1}]


def test_a_path_that_cannot_be_read_raises_a_ledgererror_not_a_bare_oserror(tmp_path):
    """`json.loads(Path(p).read_text())` wrapped only `JSONDecodeError`, so the read itself
    escaped: a directory at the ledger's path raised `IsADirectoryError` and an unreadable file
    raised `PermissionError`, straight past every `except LedgerError` — including
    `pitch.validate.gate`, whose whole job is turning a bad feed into a BLOCK line rather than
    a traceback. One catchable type is the promise; the read has to be inside it."""
    directory = tmp_path / "facts.json"
    directory.mkdir()

    with pytest.raises(LedgerMalformed) as e:
        load(directory, name="gtm facts")

    assert str(directory) in str(e.value)


def test_a_file_with_no_read_permission_raises_a_ledgererror(write_ledger):
    path = write_ledger(figures=FIG)
    path.chmod(0o000)
    try:
        if os.access(path, os.R_OK):              # root, or a filesystem without perms
            pytest.skip("this user can read a mode-000 file, so there is nothing to provoke")

        with pytest.raises(LedgerMalformed) as e:
            load(path, name="gtm facts")
    finally:
        path.chmod(0o600)

    assert str(path) in str(e.value)


def test_bytes_that_are_not_text_raise_a_ledgererror(tmp_path):
    """`read_text()` raises `UnicodeDecodeError` — a ValueError, not an OSError, and not a
    `JSONDecodeError` either — on a feed that was written as a binary blob. Same escape, same
    line, so it is closed with the same wrap."""
    path = tmp_path / "facts.json"
    path.write_bytes(b"\xff\xfe\x00\x00 not utf-8")

    with pytest.raises(LedgerMalformed) as e:
        load(path, name="gtm facts")

    assert str(path) in str(e.value)


# ─── a key the ledger does not carry ─────────────────────────────────────────

def test_an_unknown_figure_raises_rather_than_returning_a_placeholder(write_ledger):
    """No default, no `[verify]`, no em-dash. A report rendering a placeholder where a number
    belongs is the failure mode this whole harness has been removing."""
    led = load(write_ledger(figures=FIG), name="gtm facts")

    assert led.display("post_money_usd") == "$77,000,000"
    with pytest.raises(LedgerKeyMissing) as e:
        led.display("no_such_figure")

    assert "no_such_figure" in str(e.value)
    assert "has(" in str(e.value), "the message must point at the sanctioned way to ask"


def test_the_key_miss_is_catchable_as_a_keyerror(write_ledger):
    """Callers already write `except KeyError` around a lookup; the shared exception has to be
    one, and its `str()` has to stay a sentence rather than KeyError's quoted repr."""
    led = load(write_ledger(figures=FIG), name="gtm facts")

    with pytest.raises(KeyError) as e:
        led.figure("no_such_figure")

    assert not str(e.value).startswith('"'), "KeyError.__str__ repr-quoted the message"


def test_has_is_total_over_keys(write_ledger):
    """`has()` is the sanctioned way to ask about an optional figure. It must never raise on a
    miss — otherwise callers go back to catching the exception, which is how a default creeps
    back in."""
    led = load(write_ledger(figures=FIG), name="gtm facts")

    assert led.has("post_money_usd") is True
    assert led.has("no_such_figure") is False


def test_a_figure_with_no_display_string_raises(write_ledger):
    """cf treated an empty `display` as a missing figure and printed `[verify]` — the same
    silent degradation one level down. A figure the producer never formatted is a producer bug."""
    led = load(write_ledger(figures={"x": {"value": 12}}), name="gtm facts")

    with pytest.raises(LedgerMalformed):
        led.display("x")


def test_a_display_only_figure_has_a_none_value_but_is_not_a_missing_key(write_ledger):
    """[TYPED] `raise_range_display` and `cash_out_date` carry no number. "The ledger has no
    number for this" and "the ledger has never heard of this" are different facts and must not
    share a return value."""
    led = load(write_ledger(figures={"cash_out_date": {"display": "March 2027"}}),
               name="board facts")

    assert led.value("cash_out_date") is None
    assert led.display("cash_out_date") == "March 2027"
    with pytest.raises(LedgerKeyMissing):
        led.value("runway_months")


def test_the_figure_record_is_exposed_field_by_field(write_ledger):
    led = load(write_ledger(figures=FIG), name="gtm facts")

    assert led.label("post_money_usd") == "Post-money valuation"
    assert led.value("post_money_usd") == 77_000_000
    assert led.confidence("post_money_usd") == "DERIVED"
    assert led.source("post_money_usd") == "gtm model"


def test_an_untagged_figure_reports_no_confidence_rather_than_an_em_dash(write_ledger):
    """An em-dash reads as "not applicable". An untagged figure is a gap in the producer, and
    only the caller knows whether its output has an honest place to say so."""
    led = load(write_ledger(figures={"x": {"display": "$1", "value": 1}}), name="gtm facts")

    assert led.confidence("x") is None
    assert led.source("x") is None


# ─── the stamp format the producers actually emit ────────────────────────────

@pytest.mark.parametrize("timestamp", [False, True])
def test_a_stale_feed_warns_whichever_stamp_format_it_carries(write_ledger, timestamp):
    """`gtm validate` emits `2026-08-09T17:18:14`; older feeds carry `2026-06-28`. Both are
    valid ISO 8601 and both must be understood — `date.fromisoformat` accepts only the second,
    which is how the pitch guard came to raise on every run."""
    led = load(write_ledger(generated=_days_ago(30, timestamp=timestamp)),
               name="gtm facts", remedy="run `gtm validate`", max_age_days=7)

    warnings = led.warnings()

    assert warnings, f"a 30-day-old feed produced no warning (timestamp={timestamp})"
    assert "30d old" in warnings[0]
    assert "gtm validate" in warnings[0], "a warning that does not say what to run is noise"


@pytest.mark.parametrize("timestamp", [False, True])
def test_a_fresh_feed_is_quiet(write_ledger, timestamp):
    """The other half — a guard that always fires is one people learn to ignore."""
    led = load(write_ledger(generated=_days_ago(1, timestamp=timestamp)),
               name="gtm facts", max_age_days=7)

    assert led.warnings() == []


def test_the_boundary_is_the_configured_max_age(write_ledger):
    """`max_age_days=7`: seven days is not yet stale, eight is."""
    assert load(write_ledger(generated=_days_ago(7)), name="gtm facts",
                max_age_days=7).warnings() == []
    assert load(write_ledger(generated=_days_ago(8)), name="gtm facts", max_age_days=7).warnings()


def test_each_ledger_gets_its_own_freshness_window(write_ledger):
    """The board cadence is monthly and the pitch feed is weekly; one shared constant would
    have to be wrong for one of them."""
    stamp = _days_ago(20)

    assert load(write_ledger("a.json", generated=stamp), max_age_days=30).warnings() == []
    assert load(write_ledger("b.json", generated=stamp), max_age_days=7).warnings()


# ─── an unreadable stamp must not read as a fresh one ────────────────────────

@pytest.mark.parametrize("stamp", ["", "   ", "unknown", "28/06/2026", "2026-13-45"])
def test_an_unparseable_stamp_warns_instead_of_passing_silently(write_ledger, stamp):
    """The exact hole in the pitch bridge. If the guard cannot tell how old the feed is, the
    honest output is "I cannot tell" — not silence, which is indistinguishable from "fresh"."""
    led = load(write_ledger(generated=stamp), name="gtm facts", max_age_days=7)

    warnings = led.warnings()

    assert warnings, f"stamp {stamp!r} disabled the staleness check without saying so"
    assert any("stamp" in w for w in warnings)


def test_a_missing_stamp_warns(write_ledger):
    led = load(write_ledger(generated=None), name="gtm facts", max_age_days=7)

    warnings = led.warnings()

    assert warnings and "no `generated` stamp" in warnings[0]


def test_a_non_string_stamp_warns(write_ledger):
    """A producer that writes an epoch int would otherwise crash the guard, and a crashing
    guard inside a caller's `try` is how the pitch defect stayed invisible."""
    led = load(write_ledger(generated=20260628), name="gtm facts", max_age_days=7)

    assert led.warnings()


def test_a_stamp_in_the_future_warns(write_ledger):
    """A feed stamped ahead of today means the producer's clock or its stamp is wrong; plain
    age arithmetic would call it comfortably fresh forever."""
    led = load(write_ledger(generated=_days_ago(-3)), name="gtm facts", max_age_days=7)

    warnings = led.warnings()

    assert warnings and "future" in warnings[0]


@pytest.mark.parametrize("stamp,expected", [
    ("2026-06-28", dt.date(2026, 6, 28)),
    ("2026-08-09T17:18:14", dt.date(2026, 8, 9)),
    ("2026-08-09T17:18:14+00:00", dt.date(2026, 8, 9)),
    ("  2026-08-09  ", dt.date(2026, 8, 9)),
    ("2026-13-45", None),
    (None, None),
    (20260628, None),
])
def test_parse_stamp_covers_the_forms_the_producers_emit(stamp, expected):
    assert parse_stamp(stamp) == expected


def test_warnings_can_be_asked_about_a_fixed_day(write_ledger):
    """`today=` keeps the staleness tests from depending on the wall clock, which is what makes
    the boundary falsifiable rather than merely asserted."""
    led = load(write_ledger(generated="2026-06-28"), name="gtm facts", max_age_days=7)

    assert led.warnings(today=dt.date(2026, 7, 5)) == []
    assert led.warnings(today=dt.date(2026, 7, 6))


# ─── multi-ledger precedence ─────────────────────────────────────────────────

@pytest.fixture
def chain(write_ledger):
    """The board's arrangement: its own ledger first, gtm second."""
    def build(*, board: dict | None = None, gtm: dict | None = None,
              board_exists: bool = True, gtm_exists: bool = True, **kw) -> Ledgers:
        board_path = write_ledger("board.json", **{**(board or {})})
        gtm_path = write_ledger("gtm.json", **{**(gtm or {})})
        if not board_exists:
            board_path.unlink()
        if not gtm_exists:
            gtm_path.unlink()
        facts.cache_clear()
        return Ledgers(
            LedgerSpec("board facts", board_path, remedy="run `board facts`",
                       report="the board pack", max_age_days=kw.get("board_max_age", 30)),
            LedgerSpec("gtm facts", gtm_path, remedy="run `gtm validate`",
                       report="the board pack", max_age_days=kw.get("gtm_max_age", 30)))
    return build


def test_a_figure_present_in_both_ledgers_takes_the_first_spec(chain):
    """Board figures win: they are the operational restatement for this cadence."""
    feeds = chain(board={"figures": {"post_money_usd": {"display": "$53,000,000",
                                                        "value": 53_000_000}}},
                  gtm={"figures": FIG})

    assert feeds.display("post_money_usd") == "$53,000,000"
    assert feeds.value("post_money_usd") == 53_000_000


def test_a_figure_only_the_second_ledger_carries_still_resolves(chain):
    feeds = chain(board={"figures": {}}, gtm={"figures": FIG})

    assert feeds.display("post_money_usd") == "$77,000,000"
    assert feeds.confidence("post_money_usd") == "DERIVED"
    assert feeds.has("post_money_usd") is True
    assert feeds.has("no_such_figure") is False


def test_a_missing_second_ledger_raises_even_when_the_first_answers_the_key(chain):
    """Every ledger in the chain loads on every lookup, deliberately. Short-circuiting on the
    first hit lets a missing feed hide for as long as the first ledger happens to answer, then
    surface on whichever figure it does not."""
    feeds = chain(board={"figures": {"post_money_usd": {"display": "$53,000,000"}}},
                  gtm_exists=False)

    with pytest.raises(LedgerMissing) as e:
        feeds.display("post_money_usd")

    assert "gtm validate" in str(e.value)


def test_a_missing_first_ledger_names_its_own_remedy(chain):
    feeds = chain(gtm={"figures": FIG}, board_exists=False)

    with pytest.raises(LedgerMissing) as e:
        feeds.display("post_money_usd")

    assert "board facts" in str(e.value).lower()


def test_a_figure_neither_ledger_carries_names_both(chain):
    feeds = chain(board={"figures": {}}, gtm={"figures": FIG})

    with pytest.raises(LedgerKeyMissing) as e:
        feeds.display("no_such_figure")

    assert "board facts" in str(e.value) and "gtm facts" in str(e.value)


def test_a_named_ledger_can_be_addressed_on_its_own(chain):
    """The board's ARR ramp comes from gtm specifically — not from whichever feed happens to
    have a series by that name. This is what `gtm_series` / `gtm_tbl` were, generalised."""
    feeds = chain(board={"figures": {}, "series": {"runway_monthly": [1, 2, 3]}},
                  gtm={"figures": FIG, "series": {"arr_ramp": [10, 20]}})

    assert feeds.ledger("gtm facts").series("arr_ramp") == [10, 20]
    with pytest.raises(LedgerKeyMissing):
        feeds.ledger("gtm facts").series("runway_monthly")
    with pytest.raises(LedgerKeyMissing):
        feeds.ledger("no such feed")


def test_two_ledgers_may_not_share_a_name(tmp_path):
    """A name addresses a feed and labels its warnings; a duplicate makes both ambiguous."""
    with pytest.raises(ValueError):
        Ledgers(_spec(tmp_path / "a.json", "gtm facts"), _spec(tmp_path / "b.json", "gtm facts"))


def test_series_and_tables_follow_the_same_precedence_and_the_same_loudness(chain):
    feeds = chain(board={"figures": {}, "tables": {"delivery": [{"row": 1}]},
                         "series": {"shared": ["board"]}},
                  gtm={"figures": FIG, "tables": {"scenarios": [{"row": 2}]},
                       "series": {"shared": ["gtm"]}})

    assert feeds.table("delivery") == [{"row": 1}]
    assert feeds.table("scenarios") == [{"row": 2}]
    assert feeds.series("shared") == ["board"]
    assert feeds.has_table("delivery") is True
    assert feeds.has_series("no_such_series") is False
    with pytest.raises(LedgerKeyMissing) as e:
        feeds.table("no_such_table")
    assert "no_such_table" in str(e.value)


def test_an_absent_table_is_not_an_empty_table(chain):
    """An empty table renders as "there is nothing to report", which is a claim about the
    business rather than about the harness."""
    feeds = chain(board={"figures": {}}, gtm={"figures": FIG})

    with pytest.raises(LedgerKeyMissing):
        feeds.table("top_deals")


# ─── envelope: entity and the stamp a report prints ──────────────────────────

def test_entity_comes_from_the_first_ledger_that_names_one(chain):
    feeds = chain(board={"figures": {}, "entity": "Example Corp"},
                  gtm={"figures": FIG, "entity": "Someone Else Inc"})

    assert feeds.entity() == "Example Corp"


def test_entity_falls_through_to_the_next_ledger_but_never_to_a_hardcoded_name(chain):
    """The board bridge defaulted to a literal company name, so a pack built from a ledger for
    the wrong entity — or from none — still printed the right-looking one."""
    feeds = chain(board={"figures": {}, "entity": None}, gtm={"figures": FIG})
    assert feeds.entity() == "Example Corp"

    nameless = chain(board={"figures": {}, "entity": None}, gtm={"figures": FIG, "entity": None})
    with pytest.raises(LedgerKeyMissing):
        nameless.entity()


def test_an_entity_carried_as_a_figure_is_found(write_ledger):
    """gtm states the entity twice — top level and as an `entity` figure. Either satisfies the
    reader; neither is invented."""
    led = load(write_ledger(entity=None,
                            figures={"entity": {"display": "Example Corp"}}))

    assert led.entity() == "Example Corp"


def test_the_stamp_a_report_prints_is_the_oldest_in_the_chain(chain):
    """A two-ledger report is only as current as its stalest feed; quoting the freshest would
    overstate it."""
    feeds = chain(board={"generated": "2026-08-09T17:18:14"}, gtm={"generated": "2026-06-28"})

    assert feeds.generated() == "2026-06-28"
    assert feeds.stamps() == {"board facts": "2026-08-09T17:18:14", "gtm facts": "2026-06-28"}


def test_staleness_is_reported_per_ledger(chain):
    """One warning per feed, each naming its own feed and its own remedy — the board bridge
    had no staleness check at all, so a pack built on a three-month-old gtm ledger looked
    exactly like one built on a current one."""
    feeds = chain(board={"generated": _days_ago(1)},
                  gtm={"generated": _days_ago(45, timestamp=True)})

    warnings = feeds.warnings()

    assert len(warnings) == 1
    assert "45d old" in warnings[0]
    assert "gtm facts" in warnings[0] and "gtm validate" in warnings[0]


def test_fresh_ledgers_are_quiet(chain):
    feeds = chain(board={"generated": _days_ago(1)}, gtm={"generated": _days_ago(1)})

    assert feeds.warnings() == []


def test_both_ledgers_can_warn_at_once(chain):
    feeds = chain(board={"generated": "whenever"}, gtm={"generated": None})

    assert len(feeds.warnings()) == 2


# ─── caching is a convenience, never a source of stale answers ───────────────

def test_cache_clear_lets_a_rewritten_ledger_be_seen(write_ledger):
    """The parse is cached by path because a dozen builders read the same feed. Tests (and any
    caller that regenerates a ledger mid-process) need a way out, or they assert against the
    previous read."""
    path = write_ledger(figures={"x": {"display": "first"}})
    led = load(path, name="gtm facts")
    assert led.display("x") == "first"

    path.write_text(json.dumps({"generated": _days_ago(0), "figures": {"x": {"display": "second"}}}))
    assert led.display("x") == "first", "the cache is expected to hold until cleared"

    facts.cache_clear()
    assert led.display("x") == "second"


# ─── against the real ledgers this repo emits ────────────────────────────────

@pytest.mark.parametrize("rel,name,key", [
    (".dk/packs/gtm/facts.json", "gtm facts", "post_money_usd"),
    (".dk/packs/board/facts.json", "board facts", "runway_months"),
])
def test_the_live_ledgers_satisfy_the_shared_reader(rel, name, key):
    """Integration against the committed feeds. Freshness is each pack's own gate; what is
    asserted here is that the reader understands the envelope and the stamp these producers
    actually write — precisely what the pitch bridge got wrong in production."""
    path = REPO / rel
    if not path.exists():
        pytest.skip(f"{rel} is not present in this checkout")

    led = load(path, name=name, remedy="re-run the producer", report="this test")

    assert led.entity()
    assert led.display(key)
    assert led.confidence(key) in ([*facts.CONFIDENCE_LEVELS]
                                   + ["MODELED (illustrative)"]), led.confidence(key)
    assert parse_stamp(led.generated()) is not None, (
        f"the live {name} stamp {led.generated()!r} does not parse — a form the producer emits "
        f"that this reader does not understand is the original defect, verbatim")
    assert not [w for w in led.warnings() if "cannot be" in w], led.warnings()


def test_the_board_and_gtm_ledgers_chain_the_way_the_board_pack_reads_them():
    """The two-ledger arrangement, against the real files: board first, gtm behind it."""
    board, gtm = REPO / ".dk/packs/board/facts.json", REPO / ".dk/packs/gtm/facts.json"
    if not (board.exists() and gtm.exists()):
        pytest.skip("both live ledgers are needed for the chain check")

    feeds = Ledgers(
        LedgerSpec("board facts", board, remedy="run `board facts`", report="the board pack",
                   max_age_days=30),
        LedgerSpec("gtm facts", gtm, remedy="run `gtm validate`", report="the board pack",
                   max_age_days=30))

    assert feeds.entity()
    assert feeds.display("post_money_usd")            # from gtm
    assert feeds.display("runway_months")             # from the board ledger
    assert feeds.table("delivery")                    # a board table
    assert parse_stamp(feeds.generated()) is not None
