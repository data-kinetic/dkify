"""[FALSF][TYPED] The CSV reader for the curated ops ledgers — strict, because nothing else is.

These files are typed into a spreadsheet by a human and committed. There is no upstream system
to validate them and no second copy to reconcile against, so every defect that gets in gets in
silently — and the ones that matter are the ones a permissive reader turns into a number:

  * a blank cost cell read as `0`. The contract is not free; nobody has priced it. Summed into
    a spend total, `0` is indistinguishable from a priced contract that happens to cost
    nothing, and the total then looks complete when it is a floor.
  * a status typo — `Active`, `active `, `activ` — read as "not active". The vendor or the
    policy drops out of every count, no error is raised anywhere, and the only symptom is a
    number that is quietly too small.
  * a column deleted in the spreadsheet. `DictReader` reads every cell it held as empty, so an
    entire ledger's worth of renewal dates disappears and the renewal report goes clean. A
    column merely RENAMED — or given a leading space — is the same failure wearing a disguise,
    so the header is checked and the rows are then read under the check's own normalisation.
  * a row that stops early. One dropped comma and every column after it reads as an empty
    cell, so a term, a premium and a notice period vanish together with nothing raised.

So: the header must match the spec exactly, a value the runtime BRANCHES on must be one of the
values it knows, and anything unparseable raises with the file, the row, the record and the
offending cell named. Values only a human reads — `category`, `note`, `broker` — are not
enumerated, because rejecting a legitimate new vendor category would be the reader inventing a
policy it has no standing to have.

Case and surrounding whitespace ARE forgiven on the enumerated columns. A spreadsheet adds
both, and refusing `Active ` would be pedantry with a cost and no benefit — unlike `activ`,
which is a genuine ambiguity.

Comment and blank lines are dropped, and the comment marker is `#` followed by a space, not
`#` alone: `#1 Supplier Ltd` is a vendor and `# renewal owner, tbc` is a comment. `_is_noise`
carries that argument, including which way it resolves the cases neither rule covers.

What this module does NOT decide is whether a parsed ledger is fit to publish. An empty
register parses fine here; refusing to emit `vendor_count: 0` out of one is `facts.py`'s job.
That split is the same one `dk_runtime.facts` draws one level up: reading is one
question, and what an absence licenses you to say is another.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

#: What a row claims to be. `example` rows exist so the shape of a register is legible before
#: anyone has curated one; `facts.py` publishes every figure derived from a ledger containing
#: one as ASSUMPTION. Nothing else in the runtime may treat the two the same.
RECORD_STATUSES = ("example", "live")


class OpsLedgerError(RuntimeError):
    """Base for every failure this module reports, so a caller can catch one type."""


class LedgerFileMissing(OpsLedgerError):
    """The CSV is not there.

    Distinct from a ledger with no rows, and the distinction is the point: an empty register
    asserts "we have no vendors", an absent file says nobody has written the register down.
    Only one of those is a fact about the company.
    """


class LedgerMalformed(OpsLedgerError):
    """The CSV is there but cannot be read as the ledger it claims to be.

    The message always names the file, and where the defect is in a row, the row number and
    the record — a reader who has to grep for `about 20k` across three ledgers to find what
    the runtime objected to will edit around the check instead of fixing the row.
    """


@dataclass(frozen=True)
class CsvLedgerSpec:
    """The shape of one CSV ledger, and the only place that shape is written down.

    Named `CsvLedgerSpec` rather than `LedgerSpec` because `facts.py` imports this module
    alongside `dk_runtime.facts`, which has a `LedgerSpec` of its own describing the
    JSON feed this pack emits. Two specs, two different files, one obvious trip hazard.

    `columns` is exhaustive and ordered as the file is. `enums` covers exactly the columns the
    runtime branches on; see the module docstring for why it covers no more.
    """

    name: str
    filename: str
    subject: str                        # "vendor" / "policy" / "entity", for prose in errors
    #: The plural of `subject`, written down rather than derived. Two of the three are
    #: irregular, and `subject + "s"` put "the company has no policys" into the sentence that
    #: explains why an empty register publishes nothing — the load-bearing prose of D004.
    plural: str
    label_column: str                   # the column that names a record, for prose in errors
    columns: tuple[str, ...]
    numeric: tuple[str, ...] = ()
    dates: tuple[str, ...] = ()
    enums: dict[str, tuple[str, ...]] = field(default_factory=dict)
    required: tuple[str, ...] = ()      # cells that may not be blank


_VENDORS = CsvLedgerSpec(
    name="vendors",
    filename="vendors.csv",
    subject="vendor",
    plural="vendors",
    label_column="vendor",
    columns=("vendor", "category", "service", "owner", "status", "record_status",
             "annual_cost_usd", "billing_period", "contract_start", "contract_end",
             "renewal_notice_days", "auto_renew", "dpa_signed", "note"),
    numeric=("annual_cost_usd", "renewal_notice_days"),
    dates=("contract_start", "contract_end"),
    enums={"status": ("active", "cancelled", "pending"),
           "record_status": RECORD_STATUSES,
           "auto_renew": ("yes", "no")},
    required=("vendor", "status", "record_status"),
)

_INSURANCE = CsvLedgerSpec(
    name="insurance",
    filename="insurance.csv",
    subject="policy",
    plural="policies",
    label_column="policy",
    columns=("policy", "carrier", "policy_type", "status", "record_status",
             "coverage_limit_usd", "deductible_usd", "annual_premium_usd",
             "effective_date", "expiry_date", "broker", "required_by", "note"),
    numeric=("coverage_limit_usd", "deductible_usd", "annual_premium_usd"),
    dates=("effective_date", "expiry_date"),
    # `quoted` is a status because a quote is a real thing to track and emphatically not
    # cover. Folding it into `pending` would let an unbound quote be counted as a policy.
    enums={"status": ("active", "lapsed", "pending", "quoted"),
           "record_status": RECORD_STATUSES},
    required=("policy", "status", "record_status"),
)

_ENTITIES = CsvLedgerSpec(
    name="entities",
    filename="entities.csv",
    subject="entity",
    plural="entities",
    label_column="entity",
    columns=("entity", "jurisdiction", "entity_type", "status", "record_status",
             "formation_date", "registered_agent", "annual_report_due", "franchise_tax_due",
             "good_standing", "note"),
    dates=("formation_date", "annual_report_due", "franchise_tax_due"),
    # `unknown` is a first-class answer. A register that can only say yes or no gets `yes`
    # typed into it by someone who has not seen a certificate, which is worse than a gap.
    enums={"status": ("active", "dissolved", "pending", "withdrawn"),
           "record_status": RECORD_STATUSES,
           "good_standing": ("yes", "no", "unknown")},
    required=("entity", "status", "record_status"),
)

SPECS: dict[str, CsvLedgerSpec] = {s.name: s for s in (_VENDORS, _INSURANCE, _ENTITIES)}

Row = dict[str, Any]

_EXTRA = "__extra__"


def read(name: str, *, ledger_dir: Path | str | None = None) -> list[Row]:
    """Parse one ledger into typed rows. Raises on anything it cannot read as written.

    `ledger_dir` defaults to the pack's own `ledgers/`; it is a parameter so tests can point
    at a fixture directory without redirecting the whole pack, and so a future `ops` command
    can diff a proposed register against the committed one.
    """
    spec = SPECS[name]
    directory = Path(ledger_dir) if ledger_dir is not None else _default_dir()
    path = directory / spec.filename
    if not path.exists():
        raise LedgerFileMissing(
            f"the {spec.subject} ledger is missing at `{path}`. It is a hand-curated CSV, so "
            f"nothing regenerates it — curate it (start from the committed "
            f"`.dk/packs/ops/ledgers/{spec.filename}`, which carries the header and example rows). "
            f"An absent ledger is not an empty register: publishing zero {spec.subject}s out "
            f"of a file nobody has written would be a claim about the company.")

    # `utf-8-sig`, not `utf-8`: Excel writes a BOM in front of the header, and read as text it
    # becomes part of the first column's name. The header check then said `missing vendor;
    # unexpected ﻿vendor`, which a terminal renders as the same word twice — a message
    # loud enough to stop the run and useless for fixing it.
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            records = _records(fh)
    # Every way this read can fail arrives as an `OpsLedgerError`. `ops` catches that and
    # nothing else, so a failure outside the hierarchy comes out of the CLI as a traceback —
    # the one outcome its handler's own comment says this pack does not use for a hand-edited
    # file being wrong. Three ways out of `open`/`csv` were escaping it.
    except UnicodeDecodeError as e:
        # A spreadsheet saved as "CSV (Windows)" is cp1252, and one `é` in a carrier name is
        # enough. The encoding is named because "invalid start byte 0xe9 at position 41" tells
        # a curator nothing about which Save As they should have picked.
        raise LedgerMalformed(
            f"the {spec.subject} ledger at `{path}` is not valid UTF-8 "
            f"(byte {e.object[e.start]:#04x} at position {e.start}). A spreadsheet saved as "
            f"'CSV (Windows)' or 'CSV (Mac)' is cp1252 or mac-roman; re-save it as 'CSV UTF-8'. "
            f"Guessing an encoding here would turn one mangled character into a vendor name "
            f"that silently no longer matches.") from None
    except OSError as e:
        raise LedgerMalformed(
            f"the {spec.subject} ledger at `{path}` could not be opened: "
            f"{e.strerror or e}.") from None
    except csv.Error as e:
        # Reached mainly by an unterminated quote: the parser runs to EOF looking for the
        # closing one and the rest of the file becomes a single field, which past 128KB trips
        # the size limit. So the likeliest cause is named — it is a defect in the file, not an
        # exotic parser condition, and it is the one a curator can actually go and find.
        raise LedgerMalformed(
            f"the {spec.subject} ledger at `{path}` could not be parsed as CSV: {e}. Usually an "
            f"unterminated double quote — the parser then reads to the end of the file looking "
            f"for its pair, and everything after it becomes one cell.") from None

    # An all-comment file has no records at all, which `_check_header` already has the right
    # sentence for — passing None keeps that sentence in one place.
    header = records[0][1] if records else None
    body = records[1:]
    _check_header(spec, header, path)
    # The header check forgives surrounding whitespace on a column name, so the rows have to be
    # read under the same forgiveness or the two disagree: ` contract_end` would pass the check
    # and then miss every lookup, which is the dropped column of the module docstring wearing a
    # disguise — the ledger loads clean and every term in it reads blank.
    fieldnames = [f.strip() for f in header]
    return [_row(spec, _as_dict(fieldnames, cells), path, lineno) for lineno, cells in body]


def active(rows: Iterable[Row]) -> list[Row]:
    """The rows whose `status` is `active`. One definition, so three reports cannot drift.

    Everything else — cancelled, lapsed, quoted, dissolved — is kept in the ledger and out of
    the totals. A cancelled vendor still matters (its DPA and its term govern a data-deletion
    request); it is simply not forward spend.
    """
    return [r for r in rows if r["status"] == "active"]


def expiring(rows: Iterable[Row], column: str, *, today: dt.date,
             within_days: int) -> list[Row]:
    """Rows whose `column` date falls on or before `today + within_days`, soonest first.

    Dates already in the past are INCLUDED, not filtered out. A term that ended last month on
    a contract still marked active is the most urgent row in the book, and a window that only
    looks forward is exactly how it stays invisible.

    `r[column]`, not `r.get(column)`: a column no row carries is a bug at the call site, and
    `facts._entity_figures` does the identical job by subscript. With `.get`, one of the two
    would raise on a renamed column and the other would report nothing falling due — and the
    quiet answer is the one nobody goes looking behind.
    """
    cutoff = today + dt.timedelta(days=within_days)
    due = [r for r in rows if r[column] is not None and r[column] <= cutoff]
    return sorted(due, key=lambda r: r[column])


def has_examples(rows: Iterable[Row]) -> bool:
    """Whether any row in this ledger is an example. See `facts._provenance` for why this is
    asked of the whole register rather than of the rows behind a given figure."""
    return any(r["record_status"] == "example" for r in rows)


def read_all(*, ledger_dir: Path | str | None = None) -> dict[str, list[Row]]:
    """Every ledger, keyed by name. Each one is read even when an earlier one has already
    failed to be interesting — a missing insurance file must not be able to hide behind a
    vendor register that happened to load."""
    return {name: read(name, ledger_dir=ledger_dir) for name in SPECS}


# ── internals ────────────────────────────────────────────────────────────────

def _default_dir() -> Path:
    from . import config                       # deferred: keeps `read(ledger_dir=...)` usable
    return config.ledgers_dir()                # in a checkout with no config.yaml (tests)


def _records(fh) -> list[tuple[int, list[str]]]:
    """Every CSV record in the file, paired with the physical line it starts on, with comment
    and blank lines dropped.

    Dropped at the RECORD level, which is the whole point of this function existing. The
    filter used to run over physical lines before `csv` saw any of them, and that is equivalent
    only while no cell contains a newline — a `note` typed into Excel with a line break in it
    is the ordinary way that stops being true, and hand-edited CSV out of a spreadsheet is
    exactly where one comes from. A continuation line beginning `#` was then deleted from the
    middle of a quoted cell, the opening quote was left unterminated, and the parser ran on and
    swallowed every row below into that cell: two vendors on the register, one row read,
    nothing raised. A blank line inside a note was quieter still — the register survived and
    the cell just came back saying something other than what was typed.

    A line counts as a comment or a blank only when the parser agrees it is a whole record by
    itself, so a `#` inside a quoted note stays text — see `_is_noise` for which single lines
    then count, and why `#` alone is not the answer.

    Start lines rather than a running count, because `csv` numbers what it consumed and a
    multi-line cell puts every later row one or more lines out. A row number that is close but
    wrong sends the curator to a row that parses perfectly, and what they conclude is that the
    checker is confused rather than the file.
    """
    line = ""

    def tapped():
        nonlocal line
        for line in fh:                        # the last physical line the parser has taken
            yield line

    reader = csv.reader(tapped())
    out: list[tuple[int, list[str]]] = []
    consumed = 0
    #: The header's column count, learned from the first record accepted. A later line carrying
    #: that many cells is a row whatever it starts with — which is what stops a first cell
    #: written bare as `# 1 Supplier Ltd` from being eaten as a comment marker. Unknown while
    #: the header itself is being judged, and that is correct: nothing can be full-width before
    #: the width exists.
    width: int | None = None
    for cells in reader:
        first, consumed = consumed + 1, reader.line_num
        if consumed == first and _is_noise(line, cells, width):
            continue                           # one physical line, and it is noise
        if width is None:
            width = len(cells)
        out.append((first, cells))
    return out


def _is_noise(line: str, cells: Sequence[str], width: int | None = None) -> bool:
    """Whether one physical line is a comment or a blank rather than a record.

    `#` is genuinely ambiguous in a CSV: it opens every comment in these ledgers, and it also
    opens a vendor called `#1 Supplier Ltd` — which `csv.DictWriter` and Excel both write BARE,
    because the cell needs no quoting. So `line.startswith("#")`, the obvious rule and the one
    this had, dropped that vendor off the register in silence: the exact subtraction this module
    exists to refuse, performed by the reader. Only the quoted form `"#1 Supplier Ltd"` was ever
    tested, and no writer produces it.

    The marker is therefore `#` FOLLOWED BY WHITESPACE, or a `#` line that ends there, or a `#`
    line the parser reads as a single field. Every comment in the committed ledgers is one of
    those — prose after a space, commas and all — and every data row carries the full column
    count, so no row can look like a marker. `#1 Supplier Ltd,,,,active,…` is a row.

    Two consequences, both deliberate, and the ambiguity is resolved in the direction where a
    mistake is LOUD rather than quiet:

      * `#TODO chase Acme, Beta` — no space, and a comma, so not a marker — is read as a record
        and fails as a short row, naming the line. A comment can be reported as a bad row; a row
        can no longer be silently deleted as a comment.
      * a vendor whose name genuinely begins `# ` (hash then space) cannot be written unquoted.
        That form is reserved for the marker, which is what the three ledgers already use on
        every comment line, and quoting it still works.
    """
    text = line.lstrip()
    if not text.strip():
        return True
    if not text.startswith("#"):
        return False
    if width is not None and len(cells) >= width:
        # A line carrying the full column count is a record, whatever it starts with. Without
        # this, a first cell written bare as `# 1 Supplier Ltd` — hash, space — was read as a
        # marker and the row vanished, which is the one case the "LOUD rather than quiet"
        # promise below did not actually cover. Reserving `# ` for markers is fine; reserving
        # it in a way that silently eats a full row is not.
        return False
    rest = text[1:]
    return not rest.strip() or rest[0].isspace() or len(cells) < 2


def _as_dict(fieldnames: Sequence[str], cells: Sequence[str]) -> dict:
    """One record's cells against the header, on `csv.DictReader`'s own padding rules.

    `_EXTRA` collects a row with too many cells; a row with too few is padded with None rather
    than "". That asymmetry is load-bearing and `_row` depends on it: a cell that is present is
    always a string, so None can only mean the row stopped early. Padding with "" would turn a
    truncated row back into a row of blanks, which is the failure the padding exists to catch.
    """
    raw = dict(zip(fieldnames, cells))
    if len(cells) > len(fieldnames):
        raw[_EXTRA] = list(cells[len(fieldnames):])
    for name in fieldnames[len(cells):]:
        raw[name] = None
    return raw


def _check_header(spec: CsvLedgerSpec, fieldnames: Sequence[str] | None, path: Path) -> None:
    if not fieldnames:
        raise LedgerMalformed(
            f"the {spec.subject} ledger at `{path}` has no header row — every line is a "
            f"comment or blank. Expected: {', '.join(spec.columns)}.")
    names = [f.strip() for f in fieldnames]
    if len(set(names)) != len(names):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise LedgerMalformed(
            f"the {spec.subject} ledger at `{path}` repeats {', '.join(dupes)} in its header; "
            f"a duplicated column means one of the two is silently discarded.")
    missing = [c for c in spec.columns if c not in names]
    unexpected = [c for c in names if c not in spec.columns]
    if missing or unexpected:
        parts = []
        if missing:
            # Named first because this is the damaging direction: a dropped column reads as a
            # blank cell in every row rather than as an error.
            parts.append(f"missing {', '.join(missing)}")
        if unexpected:
            parts.append(f"unexpected {', '.join(unexpected)}")
        raise LedgerMalformed(
            f"the {spec.subject} ledger at `{path}` does not have the columns this runtime "
            f"reads ({'; '.join(parts)}). Expected exactly: {', '.join(spec.columns)}. If the "
            f"schema really is changing, change `ops.ledgers.SPECS` with it — a column the "
            f"runtime does not know about is a column nothing reads.")


def _row(spec: CsvLedgerSpec, raw: dict, path: Path, lineno: int) -> Row:
    if raw.get(_EXTRA):
        raise LedgerMalformed(
            f"{_where(spec, raw, path, lineno)} has more cells than the header has columns "
            f"({raw[_EXTRA]!r} is left over) — usually an unquoted comma inside a note.")

    out: Row = {}
    for column in spec.columns:
        cell = raw.get(column)
        if cell is None:
            # `DictReader` pads a short row with `restval`, which is None — the one value a
            # cell that is actually present can never take, since a blank one is "". So this
            # is the too-few-cells direction, the mirror of the `_EXTRA` check above and the
            # damaging one: unguarded, every column past the truncation reads as an empty
            # cell, and a term, a premium and a notice period disappear together in silence.
            raise LedgerMalformed(
                f"{_where(spec, raw, path, lineno)} has fewer cells than the header has "
                f"columns — the row stops before `{column}`. A short row is not a row of "
                f"blanks; if those columns really are empty for this record, leave the commas "
                f"in so the file says so.")
        value = cell.strip()
        if column in spec.enums:
            value = value.lower()
        if not value and column in spec.required:
            raise LedgerMalformed(
                f"{_where(spec, raw, path, lineno)} has no `{column}`, and the runtime reads "
                f"that column — a blank cannot be guessed at without inventing the answer.")
        if column in spec.enums and value:
            allowed = spec.enums[column]
            if value not in allowed:
                raise LedgerMalformed(
                    f"{_where(spec, raw, path, lineno)} has `{column}` = "
                    f"{(raw.get(column) or '').strip()!r}, which is not one of "
                    f"{', '.join(allowed)}. The runtime branches on this column, so a value "
                    f"it does not recognise would silently subtract the row from every count "
                    f"that reads it.")
        out[column] = (_number(spec, column, value, raw, path, lineno) if column in spec.numeric
                       else _date(spec, column, value, raw, path, lineno) if column in spec.dates
                       else value)
    return out


def _number(spec, column, value, raw, path, lineno) -> float | None:
    """A currency or count cell. Blank is None, never 0 — see the module docstring.

    `$` and thousands separators are accepted because that is what a spreadsheet exports, and
    rejecting `24,000` would push curators towards a bare `24000` that is easier to mistype by
    an order of magnitude.
    """
    if not value:
        return None
    cleaned = value.replace(",", "").replace("$", "").replace("_", "").strip()
    try:
        parsed = float(cleaned)
    except ValueError:
        raise LedgerMalformed(
            f"{_where(spec, raw, path, lineno)} has `{column}` = {value!r}, which is not a "
            f"number. Leave the cell EMPTY if the figure is unknown — the runtime reports an "
            f"unpriced row as unpriced, and reads 0 as 'this genuinely costs nothing'."
        ) from None
    if not math.isfinite(parsed):
        # `float()` takes `nan`, `inf` and `-inf`; `json.dumps` writes them straight back out
        # as the bare tokens `NaN` and `Infinity`, which are not JSON. One such cell makes
        # `.dk/packs/ops/facts.json` — the pack's only cross-pack output — unreadable to a strict
        # parser in its entirety, and the error surfaces in somebody else's report.
        raise LedgerMalformed(
            f"{_where(spec, raw, path, lineno)} has `{column}` = {value!r}. `float()` accepts "
            f"it and JSON cannot carry it, so it would be written into `.dk/packs/ops/facts.json` "
            f"as a token no strict reader will parse. Leave the cell EMPTY if the figure is "
            f"unknown.")
    return parsed


def _date(spec, column, value, raw, path, lineno) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise LedgerMalformed(
            f"{_where(spec, raw, path, lineno)} has `{column}` = {value!r}, which is not an "
            f"ISO date (YYYY-MM-DD). `31/12/2026` and `12/31/2026` are the same eight "
            f"characters and different days, so the reader will not guess between them."
        ) from None


def _where(spec: CsvLedgerSpec, raw: dict, path: Path, lineno: int) -> str:
    """`vendors.csv row 4 (Acme Ltd)` — the phrase every row-level error opens with."""
    label = (raw.get(spec.label_column) or "").strip()
    named = f" ({label})" if label else ""
    return f"{path.name} row {lineno}{named}"
