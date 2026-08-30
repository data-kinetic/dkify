"""[FALSF][AUDIT] The ops ledger publishes what the CSVs actually say, and labels the rest.

`.dk/packs/ops/facts.json` goes out on the same envelope as every other pack's, which means anything
in it can be quoted by any report in this repo without the reader knowing where it came from.
Two things therefore have to hold, and these tests are what hold them:

  1. **An example row never becomes a fact.** The scaffolded ledgers ship with example rows so
     the shape of a vendor register is legible before anyone has curated one. A figure derived
     from a set of rows containing an example is published as ASSUMPTION with an
     "(example data)" display — so a deck that quotes it is visibly quoting a placeholder,
     rather than telling a board we spend $42,000 a year on software we have never bought.

  2. **An empty ledger publishes nothing.** `vendor_count: 0` out of a register nobody has
     written yet is a claim that the company has no vendors. The figure is omitted and a
     warning names the file — the same distinction `dk_runtime.facts` draws between a
     ledger that is absent and one that is merely empty, one level up the pipe.

The round trip through `dk_runtime.facts` is tested here too. This pack is the first
built on that module, so "the envelope we emit is one the shared reader accepts" is a real
claim about two components, not a tautology.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import json

import pytest

from dk_runtime import facts as facts_ledger
from dk_runtime.facts import CONFIDENCE_LEVELS

from ops import facts, ledgers
from ops.ledgers import LedgerFileMissing

from conftest import REPO

# The pack root comes from the pack's own resolver, not from `REPO / ".dk/packs/ops"`.
# `find_pack_root` handles both the nested (`.dk/packs/<slug>/`) and sibling (`.dk-<slug>/`)
# layouts; a hardcoded path passes in whichever tree it was written in and fails in the other,
# which is exactly the class of defect `find_pack_root` exists to end.
from ops.config import ops_root as _ops_root

OPS_ROOT = _ops_root()

TODAY = dt.date(2026, 6, 1)


def _live(**cells):
    return {"record_status": "live", **cells}


def _vendors(write, rows):
    write("vendors", rows)


def test_envelope_is_the_shape_every_other_pack_emits(wired):
    _vendors(wired, [_live(vendor="A", status="active", annual_cost_usd="1000")])

    env = facts.build(today=TODAY).envelope

    assert set(env) >= {"generated", "entity", "figures", "series", "tables"}
    assert env["generated"] == "2026-06-01"
    assert env["entity"]
    for key, rec in env["figures"].items():
        assert set(rec) == {"label", "value", "display", "source", "confidence"}, key
        assert rec["confidence"] in CONFIDENCE_LEVELS, key
        assert rec["label"] and rec["display"] and rec["source"], key


def test_vendor_figures_count_and_total_active_rows_only(wired):
    _vendors(wired, [
        _live(vendor="A", status="active", annual_cost_usd="24000"),
        _live(vendor="B", status="active", annual_cost_usd="18000"),
        _live(vendor="C", status="cancelled", annual_cost_usd="9000"),
        _live(vendor="D", status="pending", annual_cost_usd="5000"),
    ])

    figures = facts.build(today=TODAY).envelope["figures"]

    assert figures["vendor_count"]["value"] == 2
    assert figures["vendor_annual_spend_usd"]["value"] == 42000.0
    assert figures["vendor_annual_spend_usd"]["display"] == "$42,000"


def test_an_unpriced_active_vendor_makes_the_total_a_floor_and_says_so(wired):
    """A blank cost is not zero, so the sum is not the spend — it is the part of the spend
    somebody has priced. Publishing it as a total would understate the number by exactly the
    contracts nobody has got round to filling in."""
    _vendors(wired, [
        _live(vendor="A", status="active", annual_cost_usd="24000"),
        _live(vendor="B", status="active", annual_cost_usd=""),
    ])

    built = facts.build(today=TODAY)

    assert built.envelope["figures"]["vendor_annual_spend_usd"]["value"] == 24000.0
    assert any("annual_cost_usd" in w for w in built.warnings), built.warnings
    assert any("floor" in w for w in built.warnings), built.warnings


def test_a_total_over_no_priced_row_at_all_is_not_emitted(wired):
    """Skipping every row leaves no total to qualify — an absence, not a floor.

    `sum([])` is `0`, and `0` here goes out as value 0, display "$0", confidence CONFIRMED: the
    most confident possible statement made out of no data, which is the claim D004 already
    refuses one level up for a register nobody has written. The caveat cannot be left to
    `label` either — `ops show` prints key, display and confidence, and `EXAMPLE_SUFFIX` exists
    precisely because the machine-readable field is the easy one not to render.
    """
    _vendors(wired, [
        _live(vendor="A", status="active", annual_cost_usd=""),
        _live(vendor="B", status="active", annual_cost_usd=""),
    ])

    built = facts.build(today=TODAY)

    assert "vendor_annual_spend_usd" not in built.envelope["figures"]
    # The count still publishes: two active vendors is a fact the register does state.
    assert built.envelope["figures"]["vendor_count"]["value"] == 2
    assert any("annual_cost_usd" in w and "A, B" in w for w in built.warnings), built.warnings
    assert any("not emitted" in w for w in built.warnings), built.warnings


def test_an_insurance_premium_over_no_priced_policy_is_not_emitted(wired):
    """The same rule on the programme, because the two totals have drifted apart once already."""
    wired("insurance", [_live(policy="Cyber", status="active", annual_premium_usd="")])

    built = facts.build(today=TODAY)

    assert "insurance_annual_premium_usd" not in built.envelope["figures"]
    assert built.envelope["figures"]["insurance_active_policies"]["value"] == 1
    assert any("annual_premium_usd" in w and "Cyber" in w for w in built.warnings), built.warnings


def test_a_register_with_no_active_row_still_publishes_a_zero_total(wired):
    """The boundary of the rule above, and the reason it is scoped to unpriced rows.

    Nothing was skipped here: the register is curated, it says every vendor is cancelled, and
    zero active vendors do cost zero. The `0` is anchored by the `vendor_count: 0` beside it,
    both derived from rows that exist. That is a different thing from a total standing on rows
    nobody has priced, and from D004's zero standing on no rows at all.
    """
    _vendors(wired, [_live(vendor="Gone Co", status="cancelled", annual_cost_usd="9000")])

    figures = facts.build(today=TODAY).envelope["figures"]

    assert figures["vendor_count"]["value"] == 0
    assert figures["vendor_annual_spend_usd"]["value"] == 0
    assert figures["vendor_annual_spend_usd"]["display"] == "$0"
    assert figures["vendor_annual_spend_usd"]["label"] == "Annual vendor spend (active)"


@pytest.mark.parametrize("name,plural", [
    ("vendors", "vendors"), ("insurance", "policies"), ("entities", "entities"),
])
def test_the_empty_register_warning_pluralises_the_subject_properly(wired, name, plural):
    """D004's sentence is load-bearing prose, and it read "the company has no policys".

    `subject + "s"` is the naive plural and two of the three subjects are irregular.
    `_warn_undated` is passed "polic(ies)" and "entit(ies)" by hand for the same nouns two
    functions below, so the pack already knew; the plural belongs on the spec, where both can
    read it.
    """
    built = facts.build(today=TODAY)          # every fixture ledger is present and empty

    warned = [w for w in built.warnings if ledgers.SPECS[name].filename in w]

    assert warned, built.warnings
    assert f"has no {plural}" in warned[0], warned[0]


@pytest.mark.parametrize("name,rows,column", [
    ("vendors", [{"vendor": "A", "status": "active", "annual_cost_usd": ""}], "annual_cost_usd"),
    ("insurance", [{"policy": "P", "status": "active", "annual_premium_usd": ""}],
     "annual_premium_usd"),
])
def test_the_no_total_warning_takes_its_plural_from_the_spec_too(wired, monkeypatch, name, rows,
                                                                 column):
    """The one written-down plural has to be the only one, or it is not written down.

    `CsvLedgerSpec.plural` was added because "the company has no policys" got into D004's
    sentence. The no-total warning then hand-typed `plural="vendors"` and `plural="policies"` at
    its own two call sites — right by luck, unreachable by the spec, and free to drift the next
    time a register is added. Renaming the spec's plural here has to move the prose; if it does
    not, there are two plurals again and only one of them is under test.
    """
    spec = dataclasses.replace(ledgers.SPECS[name], plural="quaggas")
    monkeypatch.setitem(ledgers.SPECS, name, spec)
    wired(name, [_live(**r) for r in rows])

    built = facts.build(today=TODAY)

    warned = [w for w in built.warnings if column in w and "cost nothing" in w]
    assert warned, built.warnings
    assert "the active quaggas cost nothing" in warned[0], warned[0]


def test_a_bound_policy_that_does_not_say_what_requires_it_is_warned_about(wired):
    """`insurance.csv`'s own header says "Blank is not an answer" about `required_by`.

    It was not in `_INSURANCE.required` and nothing anywhere named it, so the header stated a
    rule the runtime did not have — and the column it was stated about is the one that decides
    whether a policy gets defended at renewal or quietly dropped as an unexplained cost.

    Warned rather than required: `required` is enforced by the reader, which raises and stops
    the whole ledger loading, and refusing to read the insurance register over a sentence
    nobody typed would take every figure off the board for a prose gap.
    """
    wired("insurance", [
        _live(policy="Cyber", status="active", required_by="Customer MSA",
              annual_premium_usd="14000"),
        _live(policy="Crime", status="active", required_by="", annual_premium_usd="3200"),
    ])

    built = facts.build(today=TODAY)

    assert any("required_by" in w and "Crime" in w for w in built.warnings), built.warnings
    assert not any("required_by" in w and "Cyber" in w for w in built.warnings), built.warnings


def test_live_rows_publish_as_confirmed(wired):
    _vendors(wired, [_live(vendor="A", status="active", annual_cost_usd="1000")])

    fig = facts.build(today=TODAY).envelope["figures"]["vendor_count"]

    assert fig["confidence"] == "CONFIRMED"
    assert "example" not in fig["display"]
    assert "vendors.csv" in fig["source"]


def test_example_rows_publish_as_assumption_and_say_so_in_the_display(wired):
    wired("vendors", [{"vendor": "EXAMPLE — A", "status": "active", "record_status": "example",
                       "annual_cost_usd": "24000"}])

    figures = facts.build(today=TODAY).envelope["figures"]

    assert figures["vendor_count"]["confidence"] == "ASSUMPTION"
    assert figures["vendor_count"]["display"] == "1 (example data)"
    assert figures["vendor_annual_spend_usd"]["display"] == "$24,000 (example data)"
    assert "EXAMPLE" in figures["vendor_count"]["source"]


def test_one_example_row_taints_the_whole_ledger(wired):
    """Provenance is a property of the register, not of the subset behind one figure.

    Scoping it to the rows a figure sums would let a ledger of examples publish a CONFIRMED
    zero the moment none of them happened to be active — the most confident possible statement
    made out of the least real data.
    """
    wired("vendors", [
        _live(vendor="Real Co", status="active", annual_cost_usd="24000"),
        {"vendor": "EXAMPLE — B", "status": "cancelled", "record_status": "example"},
    ])

    assert facts.build(today=TODAY).envelope["figures"]["vendor_count"]["confidence"] \
        == "ASSUMPTION"


def test_an_empty_ledger_publishes_no_figures_and_warns(wired):
    """`0` out of a register nobody has written is a claim about the company."""
    wired("vendors", [])
    wired("insurance", [_live(policy="Cyber", status="active", annual_premium_usd="1000")])

    built = facts.build(today=TODAY)

    assert not [k for k in built.envelope["figures"] if k.startswith("vendor")]
    assert built.envelope["figures"]["insurance_active_policies"]["value"] == 1
    assert any("vendors.csv" in w for w in built.warnings), built.warnings
    assert "vendors" not in built.envelope["tables"]


def test_a_missing_ledger_file_fails_the_build(wired):
    """Absence is not emptiness, and it is not something to emit a partial ledger around. The
    reader raises; `build` must not be catching it."""
    wired("insurance", absent=True)

    with pytest.raises(LedgerFileMissing):
        facts.build(today=TODAY)


def test_renewal_windows_are_measured_from_the_given_day(wired):
    wired("vendors", [
        _live(vendor="soon", status="active", contract_end="2026-07-15"),      # 44d
        _live(vendor="later", status="active", contract_end="2027-01-01"),     # 214d
        _live(vendor="none", status="active", contract_end=""),
    ])
    wired("insurance", [
        _live(policy="expiring", status="active", expiry_date="2026-08-20"),   # 80d
        _live(policy="fine", status="active", expiry_date="2027-03-01"),
        _live(policy="quoted-only", status="quoted", expiry_date="2026-06-10"),
    ])

    figures = facts.build(today=TODAY).envelope["figures"]

    assert figures["vendor_renewals_due"]["value"] == 1
    assert figures["insurance_expiring_policies"]["value"] == 1
    # A quote is not cover, so it cannot be cover that is about to lapse.
    assert figures["insurance_active_policies"]["value"] == 2


def test_insurance_premium_totals_bound_cover_only(wired):
    wired("insurance", [
        _live(policy="A", status="active", annual_premium_usd="14000"),
        _live(policy="B", status="lapsed", annual_premium_usd="3200"),
        _live(policy="C", status="quoted", annual_premium_usd="9500"),
    ])

    figures = facts.build(today=TODAY).envelope["figures"]

    assert figures["insurance_active_policies"]["value"] == 1
    assert figures["insurance_annual_premium_usd"]["value"] == 14000.0
    # Every bound policy here is priced, so the label may claim the whole programme. Pinned
    # because the label is the only place the difference between a total and a floor shows.
    assert figures["insurance_annual_premium_usd"]["label"] == \
        "Annual insurance premium (active policies)"


def test_an_unpriced_active_policy_makes_the_premium_a_floor_and_says_so(wired):
    """Cover that nobody has priced is not cover that is free — the same rule as the vendor
    book, which the insurance path was quietly not following.

    A blank `annual_premium_usd` read as `0` publishes the priced part of the programme under
    a label that claims all of it, at CONFIRMED, with nothing on screen to say a policy was
    skipped. The number is then wrong by exactly the premiums nobody has filled in.
    """
    wired("insurance", [
        _live(policy="Cyber", status="active", annual_premium_usd="14000"),
        _live(policy="Crime", status="active", annual_premium_usd=""),
    ])

    built = facts.build(today=TODAY)
    fig = built.envelope["figures"]["insurance_annual_premium_usd"]

    assert fig["value"] == 14000.0
    assert "priced only" in fig["label"]
    assert any("annual_premium_usd" in w for w in built.warnings), built.warnings
    assert any("Crime" in w for w in built.warnings), built.warnings
    assert any("floor" in w for w in built.warnings), built.warnings


@pytest.mark.parametrize("name,row,column,subject", [
    ("vendors", _live(vendor="No Term Co", status="active", contract_end=""),
     "contract_end", "No Term Co"),
    ("insurance", _live(policy="Rolling Cover", status="active", expiry_date=""),
     "expiry_date", "Rolling Cover"),
    ("entities", _live(entity="Parent", status="active", good_standing="yes",
                       annual_report_due="", franchise_tax_due="2026-07-01"),
     "annual_report_due", "Parent"),
    ("entities", _live(entity="Parent", status="active", good_standing="yes",
                       annual_report_due="2026-07-01", franchise_tax_due=""),
     "franchise_tax_due", "Parent"),
])
def test_an_active_row_with_no_renewal_date_is_warned_about(wired, name, row, column, subject):
    """A blank date cannot be late, so a row carrying one is not "not due yet" — it is invisible.

    `ledgers.expiring` can only compare dates it has. A row with none never enters the window,
    never enters `entity_filings_due` or `vendor_renewals_due`, and never appears in
    `ops renewals`; the report reads clean right up to the day the thing it was watching stops.

    The insurance path said this and the vendor and entity paths did not, which is the worse
    half: two of the three registers could go quiet and only one of them would admit it. Same
    defect, three sites, so it is now warned from one place that every ledger passes through.
    """
    wired(name, [row])

    built = facts.build(today=TODAY)

    assert any(column in w and subject in w for w in built.warnings), built.warnings


def test_entity_figures_count_filings_and_unconfirmed_standing(wired):
    wired("entities", [
        _live(entity="Parent", status="active", good_standing="yes",
              annual_report_due="2026-07-01", franchise_tax_due="2026-07-01"),
        _live(entity="Qualification", status="active", good_standing="unknown",
              annual_report_due="2027-04-30"),
        _live(entity="Old Co", status="dissolved", good_standing="no",
              annual_report_due="2026-06-15"),
    ])

    figures = facts.build(today=TODAY).envelope["figures"]

    assert figures["active_entities"]["value"] == 2
    # Two dates on the parent inside the window; the dissolved entity files nothing.
    assert figures["entity_filings_due"]["value"] == 2
    assert figures["entities_standing_unconfirmed"]["value"] == 1


def test_tables_carry_the_rows_and_survive_json(wired):
    """The tables are what a report renders; a `datetime.date` in one would blow up at
    `json.dumps` — after the figures had already been computed, so the failure would look
    like a facts bug rather than a serialisation one."""
    wired("vendors", [_live(vendor="A", status="active", contract_end="2026-12-31")])

    env = facts.build(today=TODAY).envelope
    round_tripped = json.loads(json.dumps(env))

    assert round_tripped["tables"]["vendors"][0]["contract_end"] == "2026-12-31"
    assert round_tripped["tables"]["vendors"][0]["vendor"] == "A"


def test_a_recorded_zero_notice_period_is_not_a_blank_one(wired):
    """`0` days of notice is a fact somebody checked; a blank is a question nobody asked.

    Folding the two together — the reader's `if r["renewal_notice_days"]` — costs the useful
    half: a contract that can be cancelled the day before it renews reads exactly like one
    whose notice period nobody has looked up, which is the row you most want to look up.
    """
    wired("vendors", [
        _live(vendor="Cancel anytime", status="active", contract_end="2026-07-01",
              renewal_notice_days="0"),
        _live(vendor="Nobody checked", status="active", contract_end="2026-07-02",
              renewal_notice_days=""),
    ])

    detail = {r["subject"]: r["detail"] for r in facts.renewals(today=TODAY, window=90)}

    assert detail["Cancel anytime"] == "0d notice"
    assert detail["Nobody checked"] == "—"


# ── the round trip through the shared reader ─────────────────────────────────

def test_what_we_write_is_what_dk_runtime_reads(wired):
    wired("vendors", [_live(vendor="A", status="active", annual_cost_usd="24000")])

    summary = facts.write(today=dt.date.today())
    led = facts_ledger.load(summary["path"], name="ops facts", remedy="run `ops facts`",
                            report="the ops pack", max_age_days=30)

    assert led.display("vendor_annual_spend_usd") == "$24,000"
    assert led.value("vendor_count") == 1
    assert led.confidence("vendor_count") == "CONFIRMED"
    assert led.entity()
    assert led.warnings() == []          # written today, so nothing to say about its age


def test_the_reader_still_refuses_a_ledger_we_never_wrote(wired):
    """The pack's own accessor must inherit the shared reader's loudness, not soften it."""
    with pytest.raises(facts_ledger.LedgerMissing) as exc:
        facts.ledger()

    assert "ops facts" in str(exc.value)


def test_rewriting_the_ledger_invalidates_a_reader_that_already_parsed_it(wired):
    """`facts.write` clears the shared reader's parse cache, and nothing held it to that.

    `dk_runtime.facts` caches by path, so a process that reads, rewrites and reads again
    — `ops facts` after an `ops show` in one session, or any report doing both — goes on
    quoting the register it saw first. The guard was invisible to this suite because conftest
    clears the cache around every test and no test read a ledger before rewriting it, so the
    line could be deleted with the whole suite still green.
    """
    wired("vendors", [_live(vendor="A", status="active", annual_cost_usd="1000")])
    facts.write(today=dt.date.today())
    assert facts.ledger().value("vendor_count") == 1        # parsed, and now cached by path

    wired("vendors", [_live(vendor="A", status="active", annual_cost_usd="1000"),
                      _live(vendor="B", status="active", annual_cost_usd="2000")])
    facts.write(today=dt.date.today())

    assert facts.ledger().value("vendor_count") == 2


def test_a_stale_ledger_warns_through_the_pack_accessor(wired):
    facts.write(today=dt.date.today() - dt.timedelta(days=200))
    facts_ledger.cache_clear()

    assert any("200d old" in w for w in facts.ledger().warnings())


# ── the committed ledger ─────────────────────────────────────────────────────

SHIPPED_LEDGERS = OPS_ROOT / "ledgers"
SHIPPED_FACTS = OPS_ROOT / "facts.json"


def test_the_shipped_facts_ledger_is_readable_and_flagged_as_example_data():
    """`.dk/packs/ops/facts.json` is committed, like `.dk/packs/board/facts.json`. Every figure standing on
    a ledger that still holds an example row must say so — this is the last gate before a
    placeholder gets quoted somewhere as a number about this company.

    The check is per LEDGER, not over all three at once. Curating one register does not make
    the other two real, and a gate that switches itself off the moment any ledger gains a live
    row would stop watching exactly when there is finally something to confuse a placeholder
    with. Each figure names its own ledger in `source`, so that is what decides which register
    it has to be judged against.
    """
    assert SHIPPED_FACTS.exists(), "run `ops facts` and commit the result"

    led = facts_ledger.load(SHIPPED_FACTS, name="ops facts", remedy="run `ops facts`",
                            report="the ops pack", max_age_days=30)
    shipped = {name: ledgers.read(name, ledger_dir=SHIPPED_LEDGERS) for name in ledgers.SPECS}

    for key, record in led.data["figures"].items():
        origin = [n for n, s in ledgers.SPECS.items() if s.filename in record["source"]]
        assert len(origin) == 1, f"{key} names {origin} in its source {record['source']!r}"
        if not ledgers.has_examples(shipped[origin[0]]):
            continue                     # that register is curated; its figures are real
        assert led.confidence(key) == "ASSUMPTION", key
        assert "example data" in led.display(key), key


def test_the_shipped_facts_ledger_still_agrees_with_the_ledgers_it_came_from():
    """The committed feed is only as true as its last regeneration.

    `facts.json` is what another pack quotes; the CSVs are what a human edits. Nothing forces
    the two into the same commit, so a ledger edited without a rebuild publishes the previous
    state of the register under a `generated` stamp that says otherwise — and it is invisible,
    because the stale file parses perfectly.

    The rebuild is pinned to the committed stamp rather than to today: half these figures are
    windows measured from the build date, so comparing against a fresh `today` would fail every
    time the clock moved past a renewal rather than when the ledgers moved.
    """
    committed = json.loads(SHIPPED_FACTS.read_text())
    stamp = dt.date.fromisoformat(committed["generated"])

    rebuilt = facts.build(ledger_dir=SHIPPED_LEDGERS, today=stamp).envelope

    assert rebuilt == committed, (
        "`.dk/packs/ops/facts.json` no longer matches `.dk/packs/ops/ledgers/*.csv` — run `ops facts` and "
        "commit the result alongside the ledger edit that caused this")
