"""gtm consistency gate — canonical figures ledger + output linter, on the shared `dk_runtime.verify`.

Builds the one-true-value FACTS ledger — figures, series AND tables — from config + the computed model,
then lints every current report
under outputs/gtm/ and BLOCKs on drift (superseded raise/post, non-canonical entity, headline mismatch,
latest.md report-family). Adds a cited-or-GAP **`ci_grounding`** gate — the `ci` pack's discipline applied
to the key-account motion — that fails when the universe drivers are placeholder/uncited.

Two renderings, one producer: `FACTS.md` for people and the report linters, `facts.json` for the
packs downstream (`pitch/bridge.py` reads it; so does any audit pack you point at it). Both come
from a single `canonical_facts()` call, because two writers for one ledger is two producers for
every figure in it.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from dk_runtime import verify as V

from ._ctx import config, repo_root, ctx
from . import ci, forecast, valuation, unit_econ, usefunds, round as roundmod

_ALLOW_STALE = re.compile(r"supersed|other.figures|quarantine|legacy|prior-canonical|_documents-archive", re.I)
_EXCLUDE_CTX = re.compile(r"median|comp|≈|band|need|raised|floor|sensitiv|implied", re.I)
_PLACEHOLDER = re.compile(r"\[(CONFIRM|TODO|TBD|NEEDS[- ]?\w+|ASSUMPTION|verify)\]", re.I)
_ENTITY_PAT = re.compile(r"into ([A-Z][\w .&-]+?) \(")


# ── Canonical figures ────────────────────────────────────────────────────────
def canonical_facts() -> list[dict]:
    cfg = config()
    can = cfg["raise"]["canonical"]
    f = forecast.compute()
    v = valuation.value()
    u = unit_econ.compute("base")
    scs = {s["id"]: s for s in forecast.scenarios()}
    gm = cfg["scenarios"]["blended_gross_margin"]
    em = v["entry_multiples"]

    # Confidence taxonomy (the provenance discipline): CONFIRMED — a CRM/cited actual; DERIVED — a decided
    # figure built from confirmed inputs + comps; MODELED — a forecast/valuation output; ASSUMPTION — a
    # market/pricing/margin input the model takes as given.
    # `value` is the machine rendering and `display` the human one. Both are carried on every
    # fact because the consumers differ: `FACTS.md` and the report linters read `display`, while
    # a `facts.json` consumer needs to compute. Deriving one from the other at read time means
    # parsing "$5,000,000" back to a float, and a ledger whose numbers survive a round-trip
    # through string formatting is not a ledger.
    def fact(key, label, value, display, source, runtime, confidence="MODELED"):
        return {"key": key, "label": label, "value": value, "display": display,
                "source": source, "runtime": runtime, "confidence": confidence}

    rng = can.get("range", {})
    rows = [
        fact("raise_amount_usd", "Raise amount (lead)", can["amount_usd"], f"${can['amount_usd']:,.0f}",
             "config.raise.canonical", "—", "DERIVED"),
        fact("post_money_usd", "Post-money", can["post_money_usd"], f"${can['post_money_usd']:,.0f}",
             "config.raise.canonical", "—", "DERIVED"),
        fact("dilution_pct", "Dilution (lead)", can["dilution_pct"], f"{can['dilution_pct']*100:.1f}%",
             "raise/post", "—", "DERIVED"),
        fact("entity", "Raise entity", None, can["entity"], "config.raise.canonical", "—", "CONFIRMED"),
        fact("m24_base_arr_usd", "Base M24 ARR", f["m24_realistic_arr"], f"${f['m24_realistic_arr']:,.0f}",
             "forecast Base (bottoms-up)", "forecast.compute().m24_realistic_arr"),
        fact("ntm_arr_usd", "NTM ARR (M12)", v["ntm_arr"], f"${v['ntm_arr']:,.0f}",
             "forecast Base ramp mid", "valuation.value().ntm_arr"),
        fact("ntm_entry_multiple", "Entry multiple (NTM)", em["ntm_multiple"], f"{em['ntm_multiple']}×",
             "post / NTM ARR", "valuation.value().entry_multiples"),
        fact("m24_entry_multiple", "Entry multiple (M24)", em["m24_multiple"], f"{em['m24_multiple']}×",
             "post / M24 ARR", "valuation.value().entry_multiples"),
        fact("blended_gross_margin", "Blended gross margin", gm, f"{gm*100:.1f}%",
             "config.scenarios.blended_gross_margin", "—", "ASSUMPTION"),
        # Tagged CONFIRMED, with runtime field `snapshot.summary.win_rate`, until the ledger
        # suite went in. The value has never travelled that path — it is `config.forecast.win_rate`,
        # a decided input. Nothing in the CRM is read to produce it. A tag that degrades UPWARD
        # is the one no reader thinks to check.
        fact("win_rate", "Win rate", f["win_rate"], f"{f['win_rate']*100:.1f}%",
             "config.forecast.win_rate", "—", "ASSUMPTION"),
        # `unit_econ` leads with the actuals-based CAC when the CRM snapshot supplies a won
        # count, and falls through to the modelled-customer denominator when it does not —
        # via `variants[0]`, so the substitution is invisible in the returned value. The tag
        # has to follow the basis actually used, or a modelled ratio reads as a measured one.
        fact("ltv_cac", "LTV:CAC (defensible)", u["ltv_cac_ratio"], f"{u['ltv_cac_ratio']}×",
             u["cac_basis"] or "opex ÷ customers", "unit_econ.compute().ltv_cac_ratio",
             "CONFIRMED" if u["won_customers_actual"] else "MODELED"),
        fact("fde_arr_per_account_usd", "Key-account ARR (M24)", f["arr_per_account_m24"],
             f"${f['arr_per_account_m24']:,.0f}", "Tier-1 pricing × units × use-cases",
             "forecast.compute().arr_per_account_m24"),
    ]
    # A raise quoted as a range in the outward-facing documents makes the range part of the
    # canonical set, not a presentation detail — a downstream audit that reads these keys renders
    # `[verify]` while they are absent, which looks like an unchecked figure rather than an
    # unproduced one.
    if rng:
        rows += [
            fact("raise_upside_usd", "Raise amount (upside)", rng["upside_usd"], f"${rng['upside_usd']:,.0f}",
                 "config.raise.canonical.range — full bottoms-up plan", "—", "DERIVED"),
            fact("raise_range_display", "Raise (range)", None, rng["display"],
                 "config.raise.canonical.range", "—", "DERIVED"),
            fact("dilution_upside_pct", "Dilution (upside)", rng["upside_dilution_pct"],
                 f"{rng['upside_dilution_pct']*100:.1f}%", "upside / post", "—", "DERIVED"),
        ]
    for sid in ("conservative", "aggressive"):
        if sid in scs:
            rows.append(fact(f"{sid}_arr_usd", f"{scs[sid]['label']} M24 ARR", scs[sid]["total_arr"],
                             f"${scs[sid]['total_arr']:,.0f}", "forecast.scenarios()", "—"))
    return rows


def _facts_by_key() -> dict:
    return {f["key"]: f for f in canonical_facts()}


# ── Declared inputs ──────────────────────────────────────────────────────────

class MissingInput(Exception):
    """A source the config DECLARES is absent, so the ledger is not written.

    THE INCIDENT. The first time `gtm validate` was run to emit `facts.json` in the deployment
    this pack was ported out of, the pack's `data/` directory was empty. `ci.load()` found no
    target universe, `forecast.compute()` took its un-grounded branch, and five figures
    published lower — the headline M24 ARR moved by 24% — carrying the same `MODELED` tag they
    carry when the universe is present. The gate's only signal was a WARN, and it printed
    `GATE PASSED` and exited 0. The committed `FACTS.md` was overwritten with the lower numbers,
    and the commit message asserted the PREVIOUS values had been stale. They had not been. The
    input had gone missing.

    A `[verify]` marker is visibly not a number. These were plausible numbers of the right order
    of magnitude, and they overwrote the correct ones.

    Config is what makes an input declared: `sources.customer_intelligence.enabled: true` says
    the universe is part of this model. A model that quietly runs without a declared part of
    itself is not a smaller model, it is an unannounced different one.
    """


#: What each declared source contributes, how to supply it, and which published figures move
#: when it is absent. The figure list is measured — move the artifact aside and recompute — not
#: read off the call graph, because the point is what a reader would see change.
_DECLARED_SOURCES = {
    "customer_intelligence": {
        "probe": lambda: forecast.compute().get("ci_drivers"),
        "remedy": "run `/gtm.targets` to materialise the cited target universe into the gtm "
                  "pack's `data/ci-universe-<date>.json`",
        "figures": ("m24_base_arr_usd", "ntm_arr_usd", "ntm_entry_multiple",
                    "m24_entry_multiple", "fde_arr_per_account_usd"),
    },
}


def _declared_and_absent() -> list[str]:
    """Sources the config enables that cannot currently be read. Empty is the normal answer."""
    sources = config().get("sources", {})
    out = []
    for name, spec in _DECLARED_SOURCES.items():
        if not sources.get(name, {}).get("enabled"):
            continue                      # not declared — its absence is not a defect
        if not spec["probe"]():
            out.append(name)
    return out


def _check_inputs() -> None:
    """Refuse to write the ledger when a declared source is absent.

    Deliberately before anything is written, and applied to BOTH renderings: a `FACTS.md` that
    disagrees with a refused `facts.json` is the two-producer split this ledger exists to
    prevent, arriving through a different door.
    """
    missing = _declared_and_absent()
    if not missing:
        return
    parts = []
    for name in missing:
        spec = _DECLARED_SOURCES[name]
        parts.append(
            f"`sources.{name}` is enabled in config but could not be read. "
            f"Without it these figures change value and nothing in the output says so: "
            f"{', '.join(spec['figures'])}. Supply it — {spec['remedy']} — or set "
            f"`sources.{name}.enabled: false` to state that this model does not use it."
        )
    raise MissingInput(
        "refusing to write the canonical ledger. " + " ".join(parts))


# ── Canonical series + tables (the non-scalar half of the ledger) ────────────
# `canonical_facts()` carries the figures that are ONE number. The deck and its supporting
# documents also render curves and tables — the ARR ramp, the scenario ladder, the round
# options, use of funds, hires, unit economics, the market and the target universe. Those are
# the same ledger: reconciled here, rendered downstream, never recomputed by a consumer.
#
# Every value below is PROJECTED from the module that already computes it for the markdown
# reports (`forecast`, `usefunds`, `round`, `unit_econ`, `ci`, plus `config.market`). Not one
# figure is derived a second time. A second implementation would be a second producer, and one
# producer per number is the rule this whole ledger exists to hold.

#: Table sections this model may legitimately not carry, and what makes each one absent. Their
#: absence is a statement about THIS model rather than an unfinished write, so a consumer must
#: treat them as optional and must NOT tell its reader to re-run `/gtm.validate` — that emits
#: the identical feed again. `pitch/runtime/pitch/bridge.py` mirrors this list as
#: `CONDITIONAL_TABLES`, and `tests/test_facts_ledger.py` fails if the two drift apart, because
#: a producer and a consumer disagreeing about what is optional is how a deck came to die on a
#: feed that was doing exactly what it should.
#:
#: Every OTHER section is built from a config block `gtm` cannot run without, so its absence is
#: a producer defect and re-emitting really is the fix.
CONDITIONAL_TABLES = {
    "market": "`market:` is absent from config.yaml",
    "hires": "`use_of_funds.hires` is absent from config.yaml — the plan names no funded roles",
    "target_universe": "`sources.customer_intelligence.enabled` is false. In a written ledger "
                       "it cannot be absent for any other reason: with that source enabled and "
                       "the universe unreadable, `_check_inputs` refuses to write at all.",
}


def _emit(sections: dict, name: str, value) -> None:
    """Add a DERIVED section to `sections` only when its producer actually built something.

    For a section this pack builds out of a producer's output — every list and dict in the feed —
    falsiness is the whole test. `[]` / `{}` is a producer that built the section and put nothing
    in it, and `None` is one that could not build it at all; both reach a reader as a chart with
    no data or an empty table: a claim about the business, where the truth is a fact about this
    harness.

    An absent section is the honest alternative because the consumer has to ask for it:
    `dk_runtime.facts` raises on a section the feed omits, and `has_table()` is how a builder
    says a section is optional. `[]` travels straight through a consumer's `or []`.

    Use `_emit_declared` for a value the config STATES rather than the model derives — the two
    rules differ on `0`, and that difference is the point of having both.
    """
    if value:
        sections[name] = value


def _emit_declared(sections: dict, name: str, value) -> None:
    """Add a DECLARED scalar — one the config states and this pack only passes through.

    `founder_pct_pre` is the case: `round.model()` reads `config.yaml round.founder_pct_pre`
    verbatim, and no model in this pack computes it. So a stated `0` is not a producer that
    failed to derive a share; it is the config saying the founders hold nothing pre-round, and
    it has exactly as much provenance behind it as `0.75`.

    Under `_emit`'s falsiness rule that statement was dropped from the feed, and the consumer
    reported it as an unfinished write: `pitch/bridge.py` lists `founder_pct_pre` in
    `REQUIRED_TABLES` and says "the gtm feed carries no founder ownership before the round; run
    `/gtm.validate`" — a remedy that would emit the identical feed again. Omit-when-underivable
    is right for a derived section and wrong for a declared one.

    Only `None` is withheld, meaning the producer had nothing to state. That is the sole reason
    a declared value can be absent, so it is the sole test.
    """
    if value is not None:
        sections[name] = value


def canonical_series() -> dict:
    """The quarterly ARR curves, straight off the forecast engine.

    Four views of ONE ramp — the total and the three motions that build it — so a consumer that
    wants the decomposition never subtracts one series from another and becomes the producer of
    the difference. All four are the same length (`forecast.horizon_quarters` + 1).

    Held to the same omit-never-empty rule as `canonical_tables()`: `write_facts_json` states
    that rule for BOTH halves of the feed, and a docstring that states a rule the code does not
    hold is the defect rather than the note.
    """
    f = forecast.compute()
    series: dict = {}
    for name, key in (("ramp", "ramp"), ("base", "base_series"),
                      ("partner", "partner_series"), ("fde", "fde_series")):
        _emit(series, name, f[key])
    return series


def canonical_tables() -> dict:
    """The tabular sections, projected from the modules `gtm scenarios` / `usefunds` / `round` /
    `unitecon` / `targets` already print.

    Sections that cannot be derived are OMITTED, never emitted empty — all eight of them, which
    for a long time this docstring asserted and the code did not do. `market` and
    `target_universe` had an `if`; the other six were built unconditionally from whatever their
    producer returned, and `usefunds.build()` does `uf.get("hires", [])`, so a config without
    the optional `use_of_funds.hires` key published `"hires": []` — present and empty, the exact
    shape the rule exists to forbid. Every section now goes through an emitter: `_emit` for the
    seven built from a producer's output, `_emit_declared` for the one scalar the config states
    and this module only passes through. What counts as "cannot be derived" differs between
    them — emptiness for the first, `None` alone for the second — and conflating the two
    reported a config that states a `0` founder stake as a feed nobody finished writing.

    That distinction is load-bearing: `[]` and `{}` travel through a consumer's `or []` and come
    out as a chart with no data, while an absent section is something the consumer has to ask
    for — which is how this emitter's hardcoded `"series": {}, "tables": {}` shipped a deck of
    empty charts that reported success.

    Which of these may honestly be absent, and why, is declared in `CONDITIONAL_TABLES` above —
    the rest can only go missing through a producer defect.
    """
    scs = forecast.scenarios()
    uf = usefunds.build()
    rnd = roundmod.model()
    u = unit_econ.compute("base")

    tables: dict = {}
    # the ladder `gtm scenarios` prints — the deck's scenario ladder + `docs._scenario_rows`
    _emit(tables, "scenarios",
          [{k: s[k] for k in ("id", "label", "recommended", "fde_headcount",
                              "key_accounts", "partners", "total_arr")} for s in scs])
    # `gtm usefunds` — the use-of-funds bars
    _emit(tables, "use_of_funds",
          [{"category": a["category"], "amount_usd": a["amount_usd"],
            "pct": a["pct"], "basis": a.get("basis", "")} for a in uf["allocations"]])
    _emit(tables, "hires", [{"role": h["role"], "count": h["count"]} for h in uf["hires"]])
    # `gtm round` — the financing appendix + the founder-ownership line on the ask
    _emit(tables, "round_options",
          [{k: o[k] for k in ("label", "raise_usd", "post_money_usd", "dilution_pct",
                              "founder_pct_after", "ntm_multiple", "m24_multiple")}
           for o in rnd["options"]])
    # Declared, not derived: config states it and `round.model()` passes it through, so a stated
    # `0` is published like any other stated share (see `_emit_declared`).
    _emit_declared(tables, "founder_pct_pre", rnd["founder_pct_pre"])

    # `gtm unitecon` — the NRR/CAC/LTV detail behind the `ltv_cac` figure. A fixed-shape record
    # is a non-empty dict even when every field in it is None, so falsiness alone would wave it
    # through; this section is derived only when it carries numbers.
    ue = {"gross_margin_blended": u["gross_margin_blended"], "ltv_cac": u["ltv_cac_ratio"],
          "nrr": u["nrr"], "cac": u["cac"], "ltv_blended": u["ltv_blended"]}
    _emit(tables, "unit_econ", ue if all(v is not None for v in ue.values()) else None)

    _emit(tables, "market", dict(config().get("market") or {}))

    # The universe comes from the ci pack, and `ci.drivers()` answers None when nothing has been
    # materialized. In a WRITTEN ledger that can only happen with `sources.customer_intelligence`
    # disabled — `_check_inputs` refuses to write at all when it is enabled and unreadable — so
    # the omission a consumer sees is this model saying it does not use a target universe.
    uni, drv = ci.load(), ci.drivers()
    _emit(tables, "target_universe", {
        "accounts": uni["account_count"], "molecules": uni["molecule_count"],
        "addressable": drv["addressable_accounts"], "tierA_accounts": drv["tierA_accounts"],
        "revenue_at_risk_musd": drv["total_revenue_at_risk_musd"]} if uni and drv else None)
    return tables


# ── Superseded figures (config-derived) ──────────────────────────────────────
def _superseded() -> list[float]:
    cfg = config()
    can = cfg["raise"]["canonical"]
    in_use = {can["amount_usd"], can["post_money_usd"]}
    for o in cfg.get("round", {}).get("options", []):
        in_use.add(o.get("raise_usd")); in_use.add(o.get("post_money_usd"))
    stale = set()
    for o in cfg["raise"].get("other_figures_seen", []):
        amt = o.get("amount_usd")
        if amt and amt not in in_use:
            stale.add(float(amt))
        post = o.get("post_money_usd")
        if post and post not in in_use:
            stale.add(float(post))
    return sorted(stale)


def _outputs_root():
    return repo_root() / "outputs" / "gtm"


def _current_files():
    return sorted(_outputs_root().rglob("*latest.md"))


# ── The ledger gate (reconciliation) ─────────────────────────────────────────
def lint() -> list[V.Finding]:
    cfg = config()
    facts = _facts_by_key()
    root = repo_root()
    files = _current_files()
    # Exploratory reports (the capital-allocation frontier) intentionally show many ALTERNATIVE
    # raise/ARR/valuation figures — a menu of options, not the canonical headline. Exempt them from the
    # superseded-literal + headline-drift checks; placeholder/entity/family checks still apply.
    headline_files = [f for f in files if "/allocation/" not in str(f)]
    out: list[V.Finding] = []
    out += V.scan_superseded(headline_files, _superseded(), allow_ctx=_ALLOW_STALE, root=root)
    out += V.check_entity(_outputs_root() / "use-of-funds" / "latest.md",
                          cfg["raise"]["canonical"]["entity"], _ENTITY_PAT, root=root)
    out += V.check_family(_outputs_root(), {
        "valuation/latest.md": "# Valuation",
        "valuation/round-options-latest.md": "# Round options",
        "use-of-funds/latest.md": "# Use of funds",
        "unit-economics/latest.md": "# Unit economics"})
    checks = [(re.compile(r"M24 ARR[^$]{0,18}\$([\d,]+)"), facts["m24_base_arr_usd"]["value"], "Base M24 ARR"),
              (re.compile(r"raise[^$]{0,8}\$([\d,]+)"), facts["raise_amount_usd"]["value"], "Raise"),
              (re.compile(r"[Rr]ound post[- ]?money[^$]{0,8}\$([\d,]+)"), facts["post_money_usd"]["value"], "Post-money")]
    out += V.check_headlines(headline_files, checks, exclude_ctx=_EXCLUDE_CTX, root=root)
    out += V.check_placeholders(files, _PLACEHOLDER, root=root)
    return out


# ── The cited-or-GAP grounding gate (ci-pack discipline) ─────────────────────
def check_ci_grounding(cfg) -> list[V.Finding]:
    """Apply the `ci` pack's cited-or-GAP contract to the key-account motion: the universe drivers that
    set the forecast's account count + expansion depth must be present and cited (not a placeholder cap),
    and the LoE / revenue-at-risk that the thesis rests on must not be a silent GAP."""
    d = forecast.compute().get("ci_drivers")
    if not d:
        # WARN when the model never claimed to use the universe; BLOCK when config declares it.
        # This was an unconditional WARN, ranked alongside a formatting nit — while its actual
        # meaning was that five published figures had moved by up to 24%.
        declared = config().get("sources", {}).get("customer_intelligence", {}).get("enabled")
        if declared:
            return [V.Finding(V.BLOCK,
                              "ci_grounding: `sources.customer_intelligence` is enabled but the "
                              "target universe could not be read — the key-account figures are "
                              "un-grounded. Run /gtm.targets, or disable the source in config.")]
        return [V.Finding(V.WARN, "key-account motion not universe-grounded — run /gtm.targets")]
    out: list[V.Finding] = []
    # `ci.drivers()` answers None for a driver it could not compute and a NUMBER for one it did,
    # so `0` here is the universe STATING zero — cited, and the opposite of a citation gap.
    # Falsiness conflated the two and blocked a stated zero as "missing/uncited", sending the
    # reader after a citation defect that is not there. Both still BLOCK; only the diagnosis
    # differs, because a thesis with no expansion runway is not fundable either way.
    runway = d.get("runway_molecules_per_account")
    if runway is None:
        out.append(V.Finding(V.BLOCK, "ci_grounding: expansion runway missing/uncited (cited-or-GAP)"))
    elif not runway:
        out.append(V.Finding(V.BLOCK,
                             "ci_grounding: the cited universe states an expansion runway of 0 "
                             "molecules per account — the key-account motion has no land-and-expand "
                             "surface to model. The universe states that, so there is nothing to "
                             "cite: fix the thesis or the universe, not the sourcing."))
    # Same distinction on the revenue-at-risk figure, which is a rounded sum and so legitimately
    # `0` for a universe of small exposures. `loe_present` is a key no producer in this pack
    # currently emits — `ci.drivers()` returns no such field — so today this disjunct is decided
    # entirely by the revenue figure; it is kept because the GAP it names is a real one that a
    # future universe snapshot can close, and removing it would silently narrow the check.
    at_risk = d.get("total_revenue_at_risk_musd")
    if at_risk is None and not d.get("loe_present"):
        out.append(V.Finding(V.WARN, "ci_grounding: revenue-at-risk / LoE timing is a GAP in the universe "
                                      "snapshot — materialize the cited universe to close it"))
    elif not at_risk and not d.get("loe_present"):
        out.append(V.Finding(V.WARN, "ci_grounding: the cited universe states $0M of revenue at risk — "
                                     "the LoE exposure the thesis rests on is quantified as nothing. "
                                     "Nothing to source; check the universe's revenue fields."))
    return out


GATES = {"ledger": [lambda cfg: lint()], "ci_grounding": [check_ci_grounding]}


def run() -> list[V.Finding]:
    """Run every gate and return the merged findings (used by `gtm validate`)."""
    _, results = V.run_all(GATES, config())
    return [f for fs in results.values() for f in fs]


# ── canonical ledger — two renderings, one producer ──────────────────────────
# `FACTS.md` is for people and the report linters; `facts.json` is the cross-pack feed.
# Both are built from a single `canonical_facts()` call, deliberately: two writers for one
# ledger is two producers for every figure in it.
def write_facts_md():
    _check_inputs()
    md = V.facts_ledger_md(
        canonical_facts(),
        title="FACTS — canonical figures ledger",
        intro=("Generated by `gtm validate` alongside `facts.json`. ONE true value per load-bearing "
               "figure; every gtm output must agree.\n"
               "> Do not hand-edit — change `config.yaml` / the model and re-run `/gtm.validate`.\n"
               ">\n"
               "> **Confidence:** `CONFIRMED` — a CRM/cited actual · `DERIVED` — decided from confirmed "
               "inputs + comps · `MODELED` — a forecast/valuation output · `ASSUMPTION` — a "
               "market/pricing input."))
    path = ctx().root / "FACTS.md"
    path.write_text(md)
    return path


def write_facts_json():
    """Emit `facts.json` — the machine rendering the downstream packs read.

    `pitch/bridge.py` consumes this file, and so does any audit or board pack pointed at it. In
    the deployment this pack came from it went unwritten for long enough that ten figures in a
    financial audit degraded to `[verify]` — the readers default a missing key rather than
    failing, so nothing said the feed had never existed.

    The `generated` stamp is load-bearing, not decoration: `pitch` declares
    `bridge: {max_age_days: 7}` and cannot warn on a stale feed without it.

    `series` and `tables` were hardcoded to `{}` here from the day this emitter was added, and
    never filled in. The figures were published; the ARR ramp, scenario ladder, round options,
    use of funds, hires, unit economics, market and target universe were not — and the readers
    defaulted an absent section rather than failing, so the deck rendered empty charts and empty
    tables and reported success. Both sections are now built by their own producers above,
    which OMIT anything they cannot derive rather than emitting it empty.
    """
    _check_inputs()
    facts = canonical_facts()
    payload = {
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "entity": config()["raise"]["canonical"]["entity"],
        "figures": {f["key"]: {k: f[k] for k in ("label", "value", "display", "source", "confidence")}
                    for f in facts},
        "series": canonical_series(),
        "tables": canonical_tables(),
    }
    path = ctx().root / "facts.json"
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path
