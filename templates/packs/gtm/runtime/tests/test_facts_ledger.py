"""The canonical ledger is emitted in every form its readers consume.

**The defect this pins.** `gtm validate` built `canonical_facts()` and rendered it to `FACTS.md`
— markdown, for humans. The consumers that matter read the *machine* rendering, `facts.json`:
the pitch pack's `bridge.py` (the deck and every supporting document), and whatever audit or
board pack a project points at the same feed.

Nothing wrote it. Every reader was coded to shrug — a missing file parsed as `{}` — so ten
figures rendered as `[verify]` and the report still claimed to be complete.

That is the defect class exactly: a missing input degrading quietly instead of failing loudly.
The figures were never wrong; they were never *published*.

**The same defect, one layer down.** The emitter that closed the first hole opened a smaller
one: it wrote the `figures` section and hardcoded

    "series": {},
    "tables": {},

and never filled them in. So the deck's ARR ramp, scenario ladder, round-options appendix, use
of funds, hires, unit economics, market and target universe were all published as *present and
empty* — and `pitch/bridge.py` answered `[]` / `None` for each, which `deck.py` swallowed with
`b.tbl(...) or []`. Nine sections, no data, and a deck that rendered and reported success. Every
one of those numbers was already computed for the markdown reports; none reached the feed.

The cross-pack test at the bottom is the one that matters. It reads the section names the pitch
builders actually ask for out of their own source and asserts the producer produces them — so a
consumer adding a section, or a producer dropping one, fails here rather than in a deck going
to investors with an empty chart on it.
"""
from __future__ import annotations

import json
import re

import pytest

from gtm import validate

#: Envelope keys every consumer loads. Renaming one is a breaking change.
ENVELOPE = {"generated", "entity", "figures"}


def _facts_by_key() -> dict:
    return {f["key"]: f for f in validate.canonical_facts()}


def _pitch_source() -> tuple[str, "object"]:
    """The pitch pack's builder source and its `bridge` module path, or a skip.

    Resolved through `dk_runtime.config.find_pack_root`, not by joining `.dk/packs/pitch` onto
    the repo root: a project may be on either the nested (`.dk/packs/<slug>/`) or the sibling
    (`.dk-<slug>/`) layout, and a hardcoded path silently reads nothing in the other one — a
    cross-pack contract test that quietly checks an empty string is worse than one that skips.

    A project can also install gtm WITHOUT pitch, which is not a defect in either pack; that is
    what the skip is for. It is deliberately narrow — the pack being absent — so a pitch that IS
    installed can never make this contract go unchecked.
    """
    from dk_runtime.config import find_pack_root

    try:
        root = find_pack_root("pitch", __file__)
    except RuntimeError:
        pytest.skip("the pitch pack is not installed in this project")
    builders = sorted((root / "runtime" / "pitch").glob("*.py"))
    if not builders:
        pytest.skip("the pitch pack is installed without its runtime")
    bridge = root / "runtime" / "pitch" / "bridge.py"
    # `bridge.py` is excluded from the builder source — it is the READER, and the names in its
    # own registries are not builder demands.
    return "\n".join(p.read_text() for p in builders if p.name != "bridge.py"), bridge


def _pitch_registry(bridge, name: str) -> set[str]:
    """The section names in one of `bridge.py`'s registries, read out of its source.

    The consumer's list is read rather than restated here, so the two cannot drift apart and
    then agree with themselves.
    """
    block = re.search(rf"^{name} = \{{(.*?)^\}}", bridge.read_text(), re.S | re.M)
    assert block, f"no `{name}` registry in {bridge} — the regex has drifted from the source"
    return set(re.findall(r'^\s{4}"(\w+)":', block.group(1), re.M))


# ─── the emitter exists ──────────────────────────────────────────────────────

def test_validate_emits_facts_json(sandboxed):
    """The machine rendering is written, next to the markdown one."""
    path = validate.write_facts_json()

    assert path == sandboxed / "facts.json"
    assert path.exists()


def test_facts_json_carries_the_envelope_its_readers_expect(sandboxed):
    data = json.loads(validate.write_facts_json().read_text())

    assert ENVELOPE <= set(data), f"missing envelope keys: {ENVELOPE - set(data)}"
    assert isinstance(data["figures"], dict)


def test_generated_stamp_is_present_and_parseable(sandboxed):
    """`pitch` warns when the feed is older than `max_age_days: 7`. It cannot do that without a
    stamp — and a staleness guard that silently never fires is worse than none."""
    import datetime as dt

    data = json.loads(validate.write_facts_json().read_text())

    assert data["generated"], "no generated stamp — the pitch staleness guard cannot fire"
    dt.datetime.fromisoformat(data["generated"])


# ─── one producer, two renderings ────────────────────────────────────────────

def test_json_and_markdown_agree_key_for_key(sandboxed):
    """Both renderings come from one `canonical_facts()` call. If they can disagree, one of
    them is a second producer, and two producers for one figure is how a `$0` reaches a live
    dashboard while the engine holds the real number."""
    figures = json.loads(validate.write_facts_json().read_text())["figures"]
    md = validate.write_facts_md().read_text()

    assert set(figures) == set(_facts_by_key())
    for key, fig in figures.items():
        assert f"`{key}`" in md, f"{key} is in the JSON but not the markdown"
        assert fig["display"] in md, f"{key} display {fig['display']!r} differs between renderings"


@pytest.mark.parametrize("field", ["label", "display", "source", "confidence"])
def test_every_figure_carries_its_provenance(sandboxed, field):
    figures = json.loads(validate.write_facts_json().read_text())["figures"]

    missing = [k for k, f in figures.items() if not f.get(field)]
    assert not missing, f"figures with no {field}: {missing}"


def test_confidence_uses_the_agreed_vocabulary(sandboxed):
    """Four levels, shared across every pack's ledger. A fifth invented locally makes the
    packs' ledgers incomparable, which is the point of having one vocabulary."""
    allowed = {"CONFIRMED", "DERIVED", "MODELED", "ASSUMPTION"}
    figures = json.loads(validate.write_facts_json().read_text())["figures"]

    assert {f["confidence"] for f in figures.values()} <= allowed


#: Figures whose *display is* the value — a name and a range, neither of which is one number.
#: Everything else must carry a number, so a consumer never has to parse "$5,000,000" back.
NON_NUMERIC = {"entity", "raise_range_display"}


def test_money_and_ratio_figures_carry_a_numeric_value(sandboxed):
    """`display` is a formatted string; a consumer that needs to compute needs the number."""
    figures = json.loads(validate.write_facts_json().read_text())["figures"]

    missing = [k for k, f in figures.items()
               if k not in NON_NUMERIC and not isinstance(f.get("value"), (int, float))]
    assert not missing, f"figures with no numeric value: {missing}"


def test_the_non_numeric_exemption_is_not_a_loophole(sandboxed):
    """Named individually so widening it is a visible decision rather than a quiet one — the
    exemption is the obvious place to hide a figure that failed to compute.

    The deployment asserted every exempt name is produced. Here it is asserted over the
    intersection, because `raise_range_display` is emitted only when `raise.canonical.range` is
    configured and the shipped example config does not set one. `entity` is checked outright:
    a ledger that names nobody is the case `pitch.bridge.entity()` was written around.
    """
    figures = json.loads(validate.write_facts_json().read_text())["figures"]

    assert "entity" in figures, "the ledger names no entity at all"
    exempt = NON_NUMERIC & set(figures)
    assert exempt, "exemption names no figure that exists — it is guarding nothing"
    for key in exempt:
        assert figures[key]["display"], f"{key} is exempt from `value` and has no display either"


# ─── CONFIRMED has to mean confirmed ─────────────────────────────────────────
# The confidence tag is the only thing separating a measured figure from a modelled one once
# it reaches a reader, and these figures end up in documents that go to counsel and to
# investors. A figure that keeps its CONFIRMED tag when the source that would confirm it is
# absent is unearned confidence in the most literal sense — and it degrades *upward*, which no
# reader would ever suspect.

def test_win_rate_is_not_claimed_as_a_crm_actual(sandboxed):
    """`win_rate` reads `config.forecast.win_rate` — a decided input, not an observation.

    It was tagged CONFIRMED with runtime field `snapshot.summary.win_rate`, a path the value
    has never travelled. Nothing in the CRM is consulted to produce it.
    """
    fact = _facts_by_key()["win_rate"]

    assert fact["confidence"] == "ASSUMPTION", "a config input is not a CRM actual"
    assert "config" in fact["source"].lower()


def test_ltv_cac_is_only_confirmed_when_it_rests_on_actuals(sandboxed):
    """`unit_econ` drops the actuals-based CAC variant when the CRM snapshot is absent and
    falls through to the modelled-customer denominator — silently, because the fallback is
    `variants[0]`. The ratio moved by a factor of two and a half that way while still reading
    CONFIRMED.

    Whichever basis it lands on, the tag must describe it.
    """
    from gtm import unit_econ

    fact = _facts_by_key()["ltv_cac"]
    on_actuals = bool(unit_econ.compute("base")["won_customers_actual"])

    assert fact["confidence"] == ("CONFIRMED" if on_actuals else "MODELED")
    if not on_actuals:
        # NOT `"model" in source` — that assumed the modelled-customer denominator is the only
        # fallback. There is a third: with no spend store at all, `unit_econ` reaches
        # `[ASSUMPTION] — no spend store`, which is what a fresh clone gets and what CI found.
        # The invariant is not which fallback was taken; it is that none of them may claim to
        # rest on actuals.
        assert "actual" not in fact["source"].lower(), (
            f"no CRM actuals available, but the source claims them: {fact['source']!r}")


def test_no_figure_claims_a_runtime_field_it_does_not_come_from(sandboxed):
    """The `runtime` column is the audit trail — it tells a reviewer where to go and check.
    A figure sourced from config must say `—`, not name a runtime path it never touches."""
    offenders = [f["key"] for f in validate.canonical_facts()
                 if f["source"].lower().startswith("config") and f["runtime"] != "—"]

    assert not offenders, f"config-sourced figures naming a runtime path: {offenders}"


# ─── the rest of the feed: series and tables ─────────────────────────────────
# The second half of the same defect. `write_facts_json` hardcoded `"series": {}, "tables": {}`
# from the day the emitter was added. Every figure was published and every *curve and table* was
# not — and the consumer answered `[]` / `None` for a section the feed omits, so the deck
# rendered charts with no data and tables with no rows and reported success.


def test_the_ramp_series_is_published(sandboxed):
    """`deck.build_spec` charts `series("ramp")` and reads `ramp[0]` for the 'ARR today' stat."""
    series = json.loads(validate.write_facts_json().read_text())["series"]

    assert series.get("ramp"), "the feed publishes no ARR ramp — the deck's growth chart has no data"


def test_the_motion_series_decompose_the_same_ramp(sandboxed):
    """base + partner + key-account are the ramp's three components, not three independent
    curves. Publishing them means no consumer ever subtracts one series from another and
    becomes a second producer for the difference."""
    series = json.loads(validate.write_facts_json().read_text())["series"]

    for name in ("base", "partner", "fde"):
        assert series.get(name), f"series `{name}` is absent or empty"
        assert len(series[name]) == len(series["ramp"])
    for q, total in enumerate(series["ramp"]):
        parts = series["base"][q] + series["partner"][q] + series["fde"][q]
        assert abs(parts - total) <= 3, (            # ≤3 = the three per-series round()s
            f"quarter {q}: base+partner+fde {parts} does not reconcile to ramp {total}")


def test_the_series_are_the_forecast_engine_output_not_a_second_copy(sandboxed):
    """One producer per number. If the ledger recomputed the ramp it would be a second
    implementation of the forecast, free to drift from `gtm forecast` and the memo."""
    from gtm import forecast

    f = forecast.compute()
    series = validate.canonical_series()

    assert series["ramp"] == f["ramp"]
    assert series["base"] == f["base_series"]
    assert series["partner"] == f["partner_series"]
    assert series["fde"] == f["fde_series"]


def test_the_scenario_ladder_is_published_and_matches_the_engine(sandboxed):
    """The deck's ladder and `docs._scenario_rows` iterate this table; `total_arr` must be the
    same number `gtm scenarios` prints, not a restatement of it."""
    tables = json.loads(validate.write_facts_json().read_text())["tables"]
    from gtm import forecast

    rows = tables.get("scenarios")
    assert rows, "no scenario ladder in the feed — the deck's ladder chart renders empty"
    assert {r["id"]: r["total_arr"] for r in rows} == \
           {s["id"]: s["total_arr"] for s in forecast.scenarios()}


def test_the_round_options_are_published_and_match_the_round_model(sandboxed):
    """The financing appendix is this table. An empty one is a financing appendix with no
    financing in it."""
    tables = json.loads(validate.write_facts_json().read_text())["tables"]
    from gtm import round as roundmod

    rows = tables.get("round_options")
    assert rows, "no round options in the feed"
    assert [r["raise_usd"] for r in rows] == [o["raise_usd"] for o in roundmod.model()["options"]]


def test_use_of_funds_and_hires_are_published_and_match_the_plan(sandboxed):
    """The use-of-funds slide charts the allocations and the team slide lists the funded roles."""
    tables = json.loads(validate.write_facts_json().read_text())["tables"]
    from gtm import usefunds

    uf = usefunds.build()
    assert [a["amount_usd"] for a in tables.get("use_of_funds", [])] == \
           [a["amount_usd"] for a in uf["allocations"]]
    assert [h["role"] for h in tables.get("hires", [])] == [h["role"] for h in uf["hires"]]


def test_unit_econ_and_founder_stake_are_published(sandboxed):
    """The NRR line and the founder-pre figure the docs quote. Both are already computed for
    the markdown reports; neither was reaching the feed."""
    tables = json.loads(validate.write_facts_json().read_text())["tables"]
    from gtm import round as roundmod, unit_econ

    u = unit_econ.compute("base")
    assert tables.get("unit_econ", {}).get("nrr") == u["nrr"]
    assert tables["unit_econ"]["ltv_cac"] == u["ltv_cac_ratio"]
    assert tables.get("founder_pct_pre") == roundmod.model()["founder_pct_pre"]


def _says_nothing(value) -> bool:
    """Does this published section carry no statement at all?

    Two shapes, two answers, which is the distinction `_emit` / `_emit_declared` draw upstream.
    A section BUILT from a producer's output says nothing when it is empty — `[]` / `{}` is a
    producer that built the section and put no rows in it. A DECLARED scalar says nothing only
    when it is `null`: `0` is what `config.yaml` states, and a producer republishing a stated
    `0` has derived exactly as much as one republishing `0.75`.

    Collapsing the two is a defect in either direction. Testing `hasattr(v, "__len__")` skipped
    every scalar, so this check never looked at them at all; testing plain falsiness would call
    a config that states `0` an unfinished write.
    """
    if isinstance(value, (list, dict, str)):
        return not value
    return value is None


def test_no_section_is_ever_emitted_empty(sandboxed):
    """The rule the hardcoded `{}` broke, stated once.

    An absent section a consumer must ask for is honest; an empty one it silently renders is
    not — `[]` and `{}` travel through `b.tbl(...) or []` and come out the far side as a chart
    with no data. Whatever the producer cannot derive, it omits.

    This runs against the project's own config, where every section happens to be populated, so
    on its own it can only catch a regression that empties one of them; the constructed cases
    below are what actually exercise the guard.
    """
    payload = json.loads(validate.write_facts_json().read_text())

    for kind in ("series", "tables"):
        empty = [n for n, v in payload[kind].items() if _says_nothing(v)]
        assert not empty, f"{kind} emitted empty rather than omitted: {empty}"


# ─── a stated `0` is a statement, not a producer that failed ─────────────────
# `_emit`'s falsiness test is the right rule for a section built from rows and the wrong one
# for a scalar the config states verbatim. `founder_pct_pre` is the second kind: `round.model()`
# reads `config.yaml round.founder_pct_pre` and passes it through — no model in this pack
# computes it. Under falsiness a config that STATES `0` was dropped from the feed, and
# `pitch/bridge.py` then reported "the gtm feed carries no founder ownership before the round;
# run `/gtm-validate`" — a diagnosis of an unfinished write, about a feed that said exactly what
# it was told to say, with a remedy that would emit it again unchanged.


def test_a_declared_scalar_stating_zero_is_published_rather_than_omitted(declared_inputs, monkeypatch):
    """The reproduction: a cap table with no founder stake left pre-round."""
    from gtm import round as roundmod

    rnd = {**roundmod.model(), "founder_pct_pre": 0}
    monkeypatch.setattr(roundmod, "model", lambda: rnd)

    tables = validate.canonical_tables()

    assert "founder_pct_pre" in tables, (
        "a config that states a 0 founder stake is reported as a feed that could not derive one")
    assert tables["founder_pct_pre"] == 0
    assert tables["round_options"], "publishing the stated scalar must not disturb the rest"


def test_the_declared_scalar_emitter_holds_for_any_such_section(sandboxed):
    """The class rather than the one section: the emitter, applied to scalars this pack does
    not carry today.

    `0`, `0.0` and `False` are all statements a config can make; only "nothing was stated" is
    withheld. If a later section publishes, say, an option-pool share or a debt flag straight
    out of `config.yaml`, it must not need this defect found again.
    """
    sections: dict = {}

    validate._emit_declared(sections, "founder_pct_pre", 0.0)
    validate._emit_declared(sections, "option_pool_pct_pre", 0)
    validate._emit_declared(sections, "has_debt", False)
    validate._emit_declared(sections, "never_stated", None)

    assert sections == {"founder_pct_pre": 0.0, "option_pool_pct_pre": 0, "has_debt": False}


def test_the_derived_sections_keep_the_falsiness_rule(sandboxed):
    """The other half — widening the scalar rule to the row-built sections would republish the
    `[]` that renders as a chart with no data. `_emit` is unchanged and stays the emitter for
    every section built from a producer's output."""
    sections: dict = {}

    validate._emit(sections, "rows", [])
    validate._emit(sections, "record", {})
    validate._emit(sections, "kept", [{"id": "base"}])

    assert sections == {"kept": [{"id": "base"}]}


def test_a_section_that_cannot_be_derived_is_omitted_rather_than_stubbed(sandboxed, monkeypatch):
    """`target_universe` needs a materialized ci universe (`/gtm-targets`). With none, the
    honest feed has no such key — so the consumer can tell "not produced" from "produced, and
    it is empty", which is the whole distinction this ledger exists to keep."""
    from gtm import ci

    monkeypatch.setattr(ci, "load", lambda: None)
    monkeypatch.setattr(ci, "drivers", lambda universe=None: None)

    tables = validate.canonical_tables()

    assert "target_universe" not in tables
    assert tables["scenarios"], "omitting one section must not drop the others"


# ─── the guard has to exist for EVERY section, not the two with an `if` ──────
# `canonical_tables()` guarded `market` and `target_universe` and built the other six
# unconditionally, while its docstring stated omission-not-emptiness as a fact about all of
# them. The test above could never notice, because it only ever ran against the live config —
# where all eight producers happen to answer. So starve them, one at a time.

_TABLE_SECTIONS = ("scenarios", "use_of_funds", "hires", "round_options",
                   "founder_pct_pre", "unit_econ", "market", "target_universe")


def _starve(monkeypatch, section):
    """Make exactly ONE table section underivable, leaving the other seven alone.

    Each producer is run for real first and re-published with only the field that feeds this
    section blanked, so a section that disappears did so because of its own guard rather than
    because its whole producer stopped answering.
    """
    from gtm import ci, forecast, round as roundmod, unit_econ, usefunds

    if section == "scenarios":
        # `round.model()` and `unit_econ.compute()` read the same producer, so pin their real
        # output first — starving it outright would collapse three sections at once and the
        # test could not tell an omission from a cascade.
        rnd, ue = roundmod.model(), unit_econ.compute("base")
        monkeypatch.setattr(roundmod, "model", lambda: rnd)
        monkeypatch.setattr(unit_econ, "compute", lambda _sid=None: ue)
        monkeypatch.setattr(forecast, "scenarios", list)
    elif section in ("use_of_funds", "hires"):
        field = "allocations" if section == "use_of_funds" else "hires"
        uf = {**usefunds.build(), field: []}
        monkeypatch.setattr(usefunds, "build", lambda: uf)
    elif section in ("round_options", "founder_pct_pre"):
        # `founder_pct_pre` is starved with None, not 0. It is a value the config STATES and
        # `round.model()` passes through, so `0` is a founder stake of nothing rather than a
        # producer that answered nothing — publishing it is correct, and the case here is about
        # a producer with nothing to publish.
        field, blank = ("options", []) if section == "round_options" else ("founder_pct_pre", None)
        rnd = {**roundmod.model(), field: blank}
        monkeypatch.setattr(roundmod, "model", lambda: rnd)
    elif section == "unit_econ":
        # A fixed-shape record is a non-empty dict even when every field in it is None, so
        # emptiness alone would wave it through — the section is derived only when it carries
        # numbers, and `docs.py` prints this one as the NRR line.
        u = {**unit_econ.compute("base"), "ltv_cac_ratio": None, "nrr": None,
             "cac": None, "ltv_blended": None, "gross_margin_blended": None}
        monkeypatch.setattr(unit_econ, "compute", lambda _sid=None: u)
    elif section == "market":
        cfg = {k: v for k, v in validate.config().items() if k != "market"}
        monkeypatch.setattr(validate, "config", lambda: cfg)
    elif section == "target_universe":
        monkeypatch.setattr(ci, "load", lambda: None)
        monkeypatch.setattr(ci, "drivers", lambda universe=None: None)
    else:                                    # pragma: no cover — a new section with no starver
        raise AssertionError(f"no way to starve `{section}` — add one rather than skipping it")


@pytest.mark.parametrize("section", _TABLE_SECTIONS)
def test_each_table_section_is_omitted_when_its_producer_yields_nothing(
        monkeypatch, declared_inputs, section):
    """Every one of the eight, individually. A section whose producer answered nothing —
    `[]` / `{}` for the seven built from rows, `None` for the one scalar the config declares —
    reaching a consumer is a chart with no data or an empty table: a claim about the business,
    where the truth is a fact about this harness."""
    assert set(validate.canonical_tables()) == set(_TABLE_SECTIONS), (
        "premise: this config derives all eight sections")

    _starve(monkeypatch, section)
    tables = validate.canonical_tables()

    assert section not in tables, (
        f"`{section}` was emitted as {tables[section]!r} rather than omitted")
    assert set(tables) == set(_TABLE_SECTIONS) - {section}, "omitting one section dropped others"


def test_a_config_without_the_optional_hires_key_omits_the_section(sandboxed, monkeypatch):
    """The concrete route the unguarded sections took, at the config level rather than the
    producer's.

    `usefunds.build()` does `uf.get("hires", [])`, so a gtm config that never named any funded
    roles published `"hires": []` — present and empty, which is exactly the shape the omission
    rule exists to make impossible, and which the team slide renders as a funded plan hiring
    nobody.
    """
    import copy

    from gtm import usefunds
    from gtm._ctx import config as live_config

    cfg = copy.deepcopy(live_config())
    cfg["use_of_funds"].pop("hires", None)
    monkeypatch.setattr(usefunds, "config", lambda: cfg)

    tables = validate.canonical_tables()

    assert "hires" not in tables, f"hires emitted as {tables['hires']!r} rather than omitted"
    assert tables["use_of_funds"], "omitting hires must not drop the rest of the plan"


def test_a_series_the_forecast_cannot_produce_is_omitted_too(sandboxed, monkeypatch):
    """`write_facts_json` states the omit-never-empty rule for `series` as well as `tables`,
    and a rule stated in a docstring that the code does not hold is the defect, not the note."""
    from gtm import forecast

    starved = {**forecast.compute(), "partner_series": []}
    monkeypatch.setattr(forecast, "compute", lambda *a, **k: starved)

    series = validate.canonical_series()

    assert "partner" not in series, f"partner emitted as {series.get('partner')!r}"
    assert series["ramp"], "omitting one series must not drop the others"


# ─── the cross-pack contract ─────────────────────────────────────────────────

def test_every_section_the_pitch_builders_read_is_produced(sandboxed):
    """The check that would have caught the empty-deck defect.

    `pitch/deck.py` and `docs.py` name the series and tables they need directly. Read those
    names out of their source and assert the producer covers them, so a builder adding a
    section — or this emitter dropping one — fails here rather than in a deck going to
    investors with an empty chart on it.
    """
    src, _bridge = _pitch_source()
    payload = json.loads(validate.write_facts_json().read_text())
    want_series = set(re.findall(r'\.series\(\s*["\'](\w+)["\']', src))
    want_tables = set(re.findall(r'\.tbl\(\s*["\'](\w+)["\']', src))

    assert want_series and want_tables, "read no sections out of the pitch builders — the regex drifted"
    assert want_series <= set(payload["series"]), (
        f"pitch charts series gtm does not produce: {sorted(want_series - set(payload['series']))}")
    assert want_tables <= set(payload["tables"]), (
        f"pitch renders tables gtm does not produce: {sorted(want_tables - set(payload['tables']))}")


def test_producer_and_consumer_agree_on_which_table_sections_are_optional(sandboxed):
    """The other half of the cross-pack contract: not "is it produced today" but "may it ever
    legitimately be absent".

    `pitch/bridge.py` listed `target_universe`, `market` and `hires` as REQUIRED. Which registry
    a name sits in does not decide whether a read raises — `tbl()` raises for ANY name the feed
    omits, before this split and after it. What the split decides is what the reader is TOLD:
    while all three were REQUIRED, the gate's warning and the accessor's own error each said
    "re-emit the ledger" and pointed at `/gtm-validate`, a command that emits the identical feed
    again. A remedy that cannot work is worse than none, because it reads as a diagnosis.

    `target_universe` in particular can be absent for exactly one reason:
    `sources.customer_intelligence.enabled` is false. With it enabled and the universe
    unreadable, `_check_inputs` refuses to write the ledger at all. So its absence is this model
    saying it does not use a target universe, and a consumer demanding it back is demanding
    something the producer has stated it does not have.
    """
    _src, bridge = _pitch_source()
    required = _pitch_registry(bridge, "REQUIRED_TABLES")
    conditional = _pitch_registry(bridge, "CONDITIONAL_TABLES")

    assert required, "read no REQUIRED_TABLES out of pitch/bridge.py — the regex has drifted"
    assert conditional == set(validate.CONDITIONAL_TABLES), (
        f"pitch treats {sorted(conditional)} as conditional; gtm declares "
        f"{sorted(validate.CONDITIONAL_TABLES)}")
    assert not (required & set(validate.CONDITIONAL_TABLES)), (
        f"pitch requires sections gtm may legitimately omit: "
        f"{sorted(required & set(validate.CONDITIONAL_TABLES))}")
