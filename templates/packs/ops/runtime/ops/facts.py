"""[FALSF][AUDIT] Emit `.dk/packs/ops/facts.json` from the curated ledgers, and read it back.

The envelope is the one every pack in this repo emits — `{generated, entity, figures{key:
{label, value, display, source, confidence}}, series, tables}` — which is exactly why the two
rules below are not optional. Anything on that envelope can be quoted by any report here
without the reader knowing where it came from, so a figure has to carry the truth about its
own provenance or the provenance is lost at the first hop.

**Rule 1 — an example row never becomes a fact.** The pack ships with example rows so the
shape of a vendor register is legible before anyone has curated one. Every figure derived from
a ledger that contains an example row is published with confidence `ASSUMPTION`, a `source`
that opens with `EXAMPLE ROWS`, and a display suffixed `(example data)`. A deck that quotes it
is then visibly quoting a placeholder, instead of telling a board we spend $42,000 a year on
software nobody has bought.

Provenance is taken over the WHOLE ledger, not over the rows behind a given figure. Scoping it
per figure would let a register of examples publish a CONFIRMED `0` the moment none of them
happened to be active — the most confident possible statement made out of the least real data.

**Rule 2 — an empty ledger publishes nothing.** `vendor_count: 0` out of a register nobody has
written yet is a claim that the company has no vendors. The figures are omitted, the table is
omitted, and a warning names the file. This is the same distinction `dk_runtime.facts`
draws one level up between a ledger that is absent and one that is merely empty; the reason it
has to be redrawn here is that a CSV cannot express "not yet curated" any other way.

A third, smaller rule falls out of the first two: a total that had to skip rows says so. An
active vendor with no `annual_cost_usd` is left out of the spend sum — there is nothing to add
— which makes the sum a floor, and `build().warnings` carries the sentence that says which
rows and why. Silently summing what is priced and calling it the total is how a number ends up
understated by exactly the contracts nobody got round to filling in.

And where the skipping takes every row, rule 2 applies again one field further in: `sum([])` is
`0`, so a register whose active rows are none of them priced published `$0` at CONFIRMED. That
is not a floor, it is an absence, and it is omitted the same way an empty register's figures
are. `money_total` carries that argument, and it is a function rather than a paragraph because
`ops vendors` and `ops insurance` ask the same question of the same register and were answering
it the other way — printing `$0/yr across 0 priced` beside a zero exit code while `build()`
omitted the figure. A rule the emitter enforces and the CLI does not is a rule the reader meets
in whichever of the two they happened to run.

The read side is four lines at the bottom and deliberately thin: `dk_runtime.facts` is
the reader, this module only knows where the file is and what to say when it is not there.
There is no `bridge.py` here because there is nothing to bridge — one feed, no precedence
chain. When ops figures start being read alongside cf's or board's, that chain belongs in the
report that needs it, built from `Ledgers(...)`, not in a per-pack copy.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from . import config, ledgers
from .ledgers import Row

config.bootstrap_shared()

from dk_runtime import facts as facts_ledger                                            # noqa: E402
from dk_runtime.facts import Ledger, LedgerSpec                         # noqa: E402

#: Confidence for a figure out of a fully curated ledger. A hand-kept legal or insurance
#: register IS the record — there is no upstream system it could be derived from — so
#: CONFIRMED is the honest tag, not an optimistic one.
CONFIDENCE_CURATED = "CONFIRMED"

#: Confidence for a figure out of a ledger containing any example row. ASSUMPTION rather than
#: MODELED: nothing has been modelled, the number is simply standing in for one.
CONFIDENCE_EXAMPLE = "ASSUMPTION"

#: Appended to the display of every example-derived figure. Visible in any table that renders
#: `display`, which is the point — `confidence` is machine-readable and easy not to print.
EXAMPLE_SUFFIX = " (example data)"


@dataclass
class Build:
    """The emitted envelope plus everything the run could not say.

    Warnings are returned rather than embedded in the envelope: they are facts about this
    harness, not about the company, and the envelope is the place for the second kind only.
    The CLI prints them; `ops facts` is not honest without them on screen.
    """

    envelope: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


def build(*, ledger_dir: Path | str | None = None, today: dt.date | None = None) -> Build:
    """Aggregate the ledgers into the facts envelope.

    `today` sets both the renewal windows and the `generated` stamp, so a build is fully
    determined by its inputs and a test can pin it. They are the same date by construction:
    a ledger stamped one day and measured against another would answer "what is expiring?"
    for a day it does not claim to describe.
    """
    today = today or dt.date.today()
    window = config.expiring_days()
    rows = ledgers.read_all(ledger_dir=ledger_dir)      # raises on an absent or broken ledger
    directory = Path(ledger_dir) if ledger_dir is not None else config.ledgers_dir()

    figures: dict[str, dict] = {}
    tables: dict[str, list] = {}
    warnings: list[str] = []

    for name, builder in (("vendors", _vendor_figures), ("insurance", _insurance_figures),
                          ("entities", _entity_figures)):
        spec = ledgers.SPECS[name]
        if not rows[name]:
            warnings.append(
                f"the {spec.subject} ledger at `{directory / spec.filename}` carries no rows, "
                f"so no {spec.subject} figures were emitted. A zero here would say the "
                f"company has no {spec.plural}, which is a different claim from nobody "
                f"having written the register down yet.")
            continue
        emit = _Emitter(rows[name], spec.filename, spec.subject)
        # The spec goes in rather than the three strings off it. `subject`, `plural` and
        # `label_column` were all hand-typed at these call sites, which is how `plural` came to
        # be written down once on `CsvLedgerSpec` and then typed out again two functions later:
        # the one written-down copy stopped being the only one, and nothing noticed.
        builder(rows[name], emit, spec=spec, today=today, window=window, warnings=warnings)
        figures.update(emit.figures)
        tables[name] = [_jsonable(r) for r in rows[name]]
        if ledgers.has_examples(rows[name]):
            warnings.append(
                f"the {spec.subject} ledger still contains example rows, so its figures are "
                f"published as {CONFIDENCE_EXAMPLE} and display as '{EXAMPLE_SUFFIX.strip()}'. "
                f"Curate `{directory / spec.filename}` and delete the examples to publish "
                f"them as facts.")

    envelope = {
        "generated": today.isoformat(),
        "entity": config.entity(),
        "figures": figures,
        # No series today — nothing here is a time series yet. The key is emitted anyway so
        # the envelope is the same shape every pack's is, and a reader never has to branch on
        # whether this producer bothered.
        "series": {},
        "tables": tables,
    }
    return Build(envelope=envelope, warnings=warnings)


def write(*, ledger_dir: Path | str | None = None, today: dt.date | None = None,
          path: Path | str | None = None) -> dict[str, Any]:
    """Build and write the ledger. Returns a summary for the CLI to print.

    Whole-file overwrite with a trailing newline, so re-running over unchanged ledgers leaves
    the working tree byte-identical and `git status` stays the answer to "did anything move?".
    """
    built = build(ledger_dir=ledger_dir, today=today)
    out = Path(path) if path is not None else config.facts_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(built.envelope, indent=1) + "\n", encoding="utf-8")
    facts_ledger.cache_clear()          # a reader in this process must not serve the old parse
    return {"path": str(out), "figures": len(built.envelope["figures"]),
            "tables": len(built.envelope["tables"]), "warnings": built.warnings}


def spec() -> LedgerSpec:
    """How the ops feed identifies itself to `dk_runtime.facts`.

    `remedy` and `report` are quoted verbatim in the reader's error messages, which is the
    whole reason they exist: a message that says a file is missing costs the reader a search,
    one that names the command that writes it costs them nothing.
    """
    return LedgerSpec(
        name="ops facts",
        path=config.facts_path(),
        remedy="run `ops facts`, which rebuilds it from `.dk/packs/ops/ledgers/*.csv`",
        report="the ops corporate-records report",
        max_age_days=config.facts_max_age_days(),
    )


def ledger() -> Ledger:
    """The emitted ledger, read back through the shared reader.

    Eager: `load` raises here if the file is absent or unreadable, where the path and the
    remedy still make sense together, rather than at the first figure someone tried to render.
    """
    return facts_ledger.load(
        spec().path, name=spec().name, remedy=spec().remedy, report=spec().report,
        max_age_days=spec().max_age_days)


# ── figures ──────────────────────────────────────────────────────────────────

class _Emitter:
    """Builds figures for one ledger with that ledger's provenance already decided.

    Exists so no figure can be written without its confidence and source, which is how a
    `CONFIRMED` example figure would get out: not by anyone deciding to, but by a new figure
    being added a few months later and the provenance argument being forgotten at that one
    call site.
    """

    def __init__(self, rows: Sequence[Row], filename: str, subject: str):
        example = ledgers.has_examples(rows)
        self.confidence = CONFIDENCE_EXAMPLE if example else CONFIDENCE_CURATED
        self.suffix = EXAMPLE_SUFFIX if example else ""
        self.source = (f"EXAMPLE ROWS in .dk/packs/ops/ledgers/{filename} — not the real {subject} "
                       f"register" if example else f".dk/packs/ops/ledgers/{filename} (curated)")
        self.figures: dict[str, dict] = {}

    def __call__(self, key: str, label: str, value: Any, display: str) -> None:
        self.figures[key] = {"label": label, "value": value,
                             "display": display + self.suffix,
                             "source": self.source, "confidence": self.confidence}


def _warn_undated(warnings, rows, *, label, column, subject, tail) -> None:
    """Warn when an active row carries no date in a column the renewal window reads.

    A blank date cannot be late. `ledgers.expiring` compares only the dates it actually has, so
    a row with none is not "not due yet" — it is outside every window, missing from
    `vendor_renewals_due`, `insurance_expiring_policies` and `entity_filings_due` alike, and
    absent from `ops renewals`. The report reads clean right up to the day the thing it was
    watching stops, which is the one failure mode a renewal register has.

    One function, not the three copies this began as — of which only the insurance one had
    ever been written. That asymmetry was the worse half of the defect: two of the three
    registers could go silently unwatched and only the third would say so.

    Warned, never refused, and `tail` is why. A blank date here is genuinely two answers — a
    month-to-month contract and a term nobody looked up; a jurisdiction with no annual report
    and an annual report nobody has dated — and a CSV column has no way to tell them apart. A
    warning is the right register for that; raising would reject a legitimately blank cell, and
    saying nothing is how the second reading hides behind the first.
    """
    blank = sorted(r[label] for r in rows if r[column] is None)
    if not blank:
        return
    warnings.append(
        f"{len(blank)} active {subject} carry no `{column}` ({', '.join(blank)}), so they can "
        f"never appear in the renewal window — {tail}")


def _warn_unstated(warnings, rows, *, label, column, subject, tail) -> None:
    """Warn when an active row leaves blank a prose column the ledger's header calls mandatory.

    Separate from `_warn_undated` because the consequence is different — nothing drops out of a
    window here — and because the cell is a string, so blank is `""` and not `None`.

    Warned, and deliberately not added to `spec.required`. `required` is enforced by the reader,
    which raises and stops the whole ledger loading: refusing to read the insurance register
    because one row does not say which MSA obliges it would take every insurance figure off
    every report over a sentence nobody typed. But the ledger header states the rule ("Blank is
    not an answer"), so the runtime has to state it somewhere or the header is describing a
    check that does not exist. A warning is the proportionate place, and the same one
    `_warn_undated` uses for the same reason.
    """
    blank = sorted(r[label] for r in rows if not r[column])
    if not blank:
        return
    warnings.append(
        f"{len(blank)} active {subject} carry no `{column}` ({', '.join(blank)}) — {tail}")


def money_total(active: Sequence[Row], *, column: str,
                label_column: str) -> tuple[float | None, list[Row], list[str]]:
    """What the active rows record under a money column, and what the answer stands on.

    Returns `(total, priced, unpriced)`, where `priced` is the rows carrying a figure and
    `unpriced` names the ones that do not. `total` is `None` — never `0` — in exactly one case:
    there ARE active rows and not one of them carries a figure. `sum([])` is `0`, and `0`
    published there is the claim that the active rows cost nothing, which is the most confident
    possible statement made out of no data and the same 0-from-no-data D004 refuses one level
    up for a register nobody has written.

    Three answers, and the middle one is why `total` alone is not enough for a caller:

      * every active row priced — a total, and it may be labelled as one.
      * some priced, some not — a FLOOR. `unpriced` is non-empty, the label has to say so, and
        the caller warns and names the rows.
      * none priced — an absence. There is no figure left to qualify as a floor, so there is no
        figure: `facts.build` omits the key and `ops vendors` prints a dash.

    An EMPTY active set keeps its `0`, and that is the boundary of the rule rather than a hole
    in it: nothing was skipped, the register is curated and says every row is cancelled, and the
    `0` is anchored by the count figure emitted beside it. A recorded `0` likewise counts as
    priced — `ledgers._number` reads a blank cell as unpriced and a typed `0` as "this genuinely
    costs nothing", and the two are different answers everywhere in this pack.

    A function rather than a rule written twice, because it WAS a rule written twice and the two
    copies disagreed. `facts.build` omitted the figure and warned, while `ops vendors` and
    `ops insurance` summed `priced` unconditionally and printed "$0/yr across 0 priced" with a
    zero exit code — one register, two commands, opposite answers, and the reassuring one on
    screen where a human was actually looking.
    """
    priced = [r for r in active if r[column] is not None]
    unpriced = sorted(r[label_column] for r in active if r[column] is None)
    if active and not priced:
        return None, priced, unpriced
    return sum(r[column] for r in priced), priced, unpriced


def no_total_warning(unpriced, *, column: str, subject: str, plural: str,
                     consequence: str) -> str:
    """The sentence that goes with `money_total` returning None. One copy, two callers.

    `consequence` is the only part that differs between them — the emitter drops a key, the CLI
    has no headline figure to print — and the argument for why is identical, so it is written
    once. A caveat cannot be shipped on the figure instead: it would have to live in `display`
    (`label` is the field nothing renders, which is why `EXAMPLE_SUFFIX` goes where it does),
    and a displayed "$0 (nothing priced)" still hands a machine reader a `value` of 0. Omitted,
    `dk_runtime.facts` raises for anyone who quotes the key, naming it.
    """
    return (f"no active {subject} carries an `{column}` ({', '.join(unpriced)}), so "
            f"{consequence}. A $0 total would say the active {plural} cost nothing, which is a "
            f"different claim from nobody having priced them — and unlike a total that skipped "
            f"some rows, there is no figure here to label as a floor.")


def _vendor_figures(rows, emit, *, spec, today, window, warnings) -> None:
    live = ledgers.active(rows)
    emit("vendor_count", "Active vendors", len(live), f"{len(live)}")

    total, _priced, unpriced = money_total(live, column="annual_cost_usd",
                                           label_column=spec.label_column)
    if total is None:
        warnings.append(no_total_warning(
            unpriced, column="annual_cost_usd", subject=spec.subject, plural=spec.plural,
            consequence="vendor_annual_spend_usd was not emitted at all"))
    else:
        emit("vendor_annual_spend_usd",
             "Annual vendor spend (active" + (", priced only)" if unpriced else ")"),
             total, f"${total:,.0f}")
        if unpriced:
            warnings.append(
                f"{len(unpriced)} active vendor(s) carry no `annual_cost_usd` "
                f"({', '.join(unpriced)}), so vendor_annual_spend_usd is a floor, not "
                f"a total. Price them in the ledger, or leave the cell empty knowingly — it is "
                f"read as unpriced, never as free.")

    due = ledgers.expiring(live, "contract_end", today=today, within_days=window)
    emit("vendor_renewals_due", f"Vendor contracts ending within {window} days",
         len(due), f"{len(due)}")

    _warn_undated(
        warnings, live, label="vendor", column="contract_end", subject="vendor(s)",
        tail="a contract with no end date is either month-to-month or a term nobody has "
             "recorded, and an auto-renewing one in the second case renews itself past the "
             "notice period with nothing on any report to say it was coming.")


def _insurance_figures(rows, emit, *, spec, today, window, warnings) -> None:
    bound = ledgers.active(rows)                 # `quoted` is not cover; see ledgers.SPECS
    emit("insurance_active_policies", "Active insurance policies", len(bound), f"{len(bound)}")

    # Same rule as the vendor book, through the same function, and for the same reason: a blank
    # premium is a policy nobody has priced, not one that costs nothing. Summed as 0 it
    # publishes the priced part of the programme under a label claiming all of it, at
    # CONFIRMED, with nothing said. The two books have drifted apart once already.
    premium, _priced, unpriced = money_total(bound, column="annual_premium_usd",
                                             label_column=spec.label_column)
    if premium is None:
        warnings.append(no_total_warning(
            unpriced, column="annual_premium_usd", subject=spec.subject, plural=spec.plural,
            consequence="insurance_annual_premium_usd was not emitted at all"))
    else:
        emit("insurance_annual_premium_usd",
             "Annual insurance premium (active policies"
             + (", priced only)" if unpriced else ")"), premium, f"${premium:,.0f}")
        if unpriced:
            warnings.append(
                f"{len(unpriced)} active polic(ies) carry no `annual_premium_usd` "
                f"({', '.join(unpriced)}), so insurance_annual_premium_usd is a floor, "
                f"not a total. Price them in the ledger, or leave the cell empty knowingly — "
                f"it is read as unpriced, never as free.")

    expiring = ledgers.expiring(bound, "expiry_date", today=today, within_days=window)
    emit("insurance_expiring_policies", f"Policies expiring within {window} days",
         len(expiring), f"{len(expiring)}")

    _warn_undated(
        warnings, bound, label="policy", column="expiry_date", subject="policy(ies)",
        tail="cover that lapses silently is the failure this ledger exists to prevent.")

    _warn_unstated(
        warnings, bound, label="policy", column="required_by", subject="polic(ies)",
        tail="insurance.csv's header says a blank is not an answer here: a policy nobody can "
             "say why we hold is a policy nobody will defend at renewal, and the first time "
             "anyone asks is the budget round where it gets cut.")


def _entity_figures(rows, emit, *, spec, today, window, warnings) -> None:
    live = ledgers.active(rows)
    emit("active_entities", "Active legal entities and qualifications", len(live), f"{len(live)}")

    cutoff = today + dt.timedelta(days=window)
    filings = [(r, column) for r in live
               for column in ("annual_report_due", "franchise_tax_due")
               if r[column] is not None and r[column] <= cutoff]
    emit("entity_filings_due", f"Corporate filings due within {window} days",
         len(filings), f"{len(filings)}")

    unconfirmed = [r["entity"] for r in live if r["good_standing"] != "yes"]
    emit("entities_standing_unconfirmed", "Entities whose good standing is unconfirmed",
         len(unconfirmed), f"{len(unconfirmed)}")

    # Per column, not "carries neither date": the two filings are separate obligations with
    # separate deadlines, and an entity that has one of them recorded is exactly the one whose
    # missing second date looks handled.
    for column, filing in (("annual_report_due", "annual report"),
                           ("franchise_tax_due", "franchise tax")):
        _warn_undated(
            warnings, live, label="entity", column=column, subject="entit(ies)",
            tail=f"an undated {filing} is one nobody is watching, and the penalty for missing "
                 f"it is loss of good standing. Where a jurisdiction genuinely has no "
                 f"{filing}, say so in `note` — the date column cannot.")


# ── helpers ──────────────────────────────────────────────────────────────────

def _jsonable(row: Row) -> dict[str, Any]:
    """A parsed row back to JSON types. Dates become ISO strings.

    Without this, `json.dumps` fails on a `datetime.date` AFTER every figure has been computed,
    so the traceback points at serialisation and the reader goes looking for a bug in the
    arithmetic.
    """
    return {k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in row.items()}


def renewals(*, ledger_dir: Path | str | None = None, today: dt.date | None = None,
             window: int | None = None,
             rows: dict[str, list[Row]] | None = None) -> list[dict[str, Any]]:
    """Everything falling due across all three ledgers, soonest first.

    One list rather than three, because the question a human actually has is "what needs
    doing in the next quarter", and three separate reports is how the one in the middle gets
    skipped.

    `rows` takes an already-read set of ledgers. It exists because the returned list carries
    the dates and not their provenance, so a caller that has to say "these dates are example
    rows" needs the registers themselves — and reading all three a second time to ask that
    would let the answer be about a different state of the files than the list is.
    """
    today = today or dt.date.today()
    window = window if window is not None else config.expiring_days()
    rows = rows if rows is not None else ledgers.read_all(ledger_dir=ledger_dir)
    out: list[dict[str, Any]] = []

    for r in ledgers.expiring(ledgers.active(rows["vendors"]), "contract_end",
                              today=today, within_days=window):
        detail = []
        # `is not None`, because a recorded 0 and an unrecorded blank are different answers:
        # "cancellable up to the day it renews" and "nobody has looked the notice period up".
        # Truthiness prints the second over the first, losing the row most worth checking.
        if r["renewal_notice_days"] is not None:
            detail.append(f"{int(r['renewal_notice_days'])}d notice")
        if r["auto_renew"] == "yes":
            detail.append("auto-renews")
        out.append({"due": r["contract_end"], "kind": "vendor contract",
                    "subject": r["vendor"], "detail": ", ".join(detail) or "—"})

    for r in ledgers.expiring(ledgers.active(rows["insurance"]), "expiry_date",
                              today=today, within_days=window):
        out.append({"due": r["expiry_date"], "kind": "insurance", "subject": r["policy"],
                    "detail": f"{r['carrier']}" + (f" · {r['broker']}" if r["broker"] else "")})

    for column, label in (("annual_report_due", "annual report"),
                          ("franchise_tax_due", "franchise tax")):
        for r in ledgers.expiring(ledgers.active(rows["entities"]), column,
                                  today=today, within_days=window):
            out.append({"due": r[column], "kind": label, "subject": r["entity"],
                        "detail": r["jurisdiction"]})

    return sorted(out, key=lambda item: item["due"])
