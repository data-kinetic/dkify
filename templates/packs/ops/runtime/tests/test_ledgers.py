"""[FALSF][AUDIT] The CSV reader refuses what it cannot read, instead of reading it as zero.

These ledgers are typed by hand into a spreadsheet and committed. Every defect that gets in
therefore gets in silently, and the two that matter are the ones a permissive reader turns
into a number:

  * a blank cost cell read as `0` — an unpriced contract that makes the spend total look
    complete when it is a floor;
  * a status typo (`Active`, `active `) read as "not active" — a vendor or a policy that
    quietly drops out of every count, with nothing anywhere saying so.

Both are cheaper to catch at the row than at the report, so the reader raises with the file,
the row and the column named, and the figures layer never sees a value it has to guess about.
"""
from __future__ import annotations

import datetime as dt

import pytest

from ops import ledgers
from ops.ledgers import LedgerFileMissing, LedgerMalformed, OpsLedgerError

from conftest import REPO

# The pack root comes from the pack's own resolver, not from `REPO / ".dk/packs/ops"`.
# `find_pack_root` handles both the nested (`.dk/packs/<slug>/`) and sibling (`.dk-<slug>/`)
# layouts; a hardcoded path passes in whichever tree it was written in and fails in the other,
# which is exactly the class of defect `find_pack_root` exists to end.
from ops.config import ops_root as _ops_root

OPS_ROOT = _ops_root()

_VENDOR_HEADER = ",".join(ledgers.SPECS["vendors"].columns)


def _raw_vendor_row(vendor: str, note: str = "") -> str:
    """One vendor line with every column present, so a test can vary only what it is about."""
    return (f"{vendor},saas,hosting,nick,active,live,24000,annual,"
            f"2025-01-01,2026-12-31,30,yes,yes,{note}\n")


def test_reads_rows_skipping_comments_and_blank_lines(ledger_dir):
    path = ledger_dir("vendors", [{"vendor": "A", "category": "saas", "status": "active",
                                   "record_status": "live"}])
    # A hand-edited ledger grows comments between rows, not only at the top.
    text = path.read_text().replace("A,saas", "\n# a note someone left mid-file\nA,saas")
    path.write_text(text)

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["A"]


def test_a_comment_line_inside_a_quoted_cell_does_not_swallow_the_rows_below_it(ledger_dir):
    """The comment filter must run on RECORDS, not on physical lines.

    Filtering physical lines before the CSV parser sees them is only equivalent while no cell
    contains a newline, and a `note` typed into Excel with a line break in it is the ordinary
    way that stops being true. A continuation line that happens to begin `#` — the second line
    of a two-line note — was then deleted out of the middle of a quoted cell, which left the
    opening quote unterminated, and the parser ran on and ate every following row into that
    cell. Two vendors on the register, one row read, no error anywhere: the silent subtraction
    this whole module exists to refuse, performed by the reader itself.
    """
    ledger_dir("vendors", raw=(
        f"# fixture vendors ledger\n{_VENDOR_HEADER}\n"
        + _raw_vendor_row("Acme Ltd", '"reviewed 2026-01\n# renewal owner not yet assigned"')
        + _raw_vendor_row("Beta Inc")))

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["Acme Ltd", "Beta Inc"]
    assert rows[0]["note"] == "reviewed 2026-01\n# renewal owner not yet assigned"


def test_a_blank_line_inside_a_quoted_cell_is_kept_as_part_of_the_cell(ledger_dir):
    """The other half of the same defect, quieter: the blank-line filter edits the note.

    Nothing is lost from the register here — the row count is right and the next row survives
    — so there is no symptom at all. The cell simply comes back saying something slightly
    different from what the curator typed, which for a `note` is the one column whose entire
    job is to say exactly what somebody meant.
    """
    ledger_dir("vendors", raw=(
        f"# fixture vendors ledger\n{_VENDOR_HEADER}\n"
        + _raw_vendor_row("Acme Ltd", '"reviewed 2026-01\n\nrenewal pending"')
        + _raw_vendor_row("Beta Inc")))

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert rows[0]["note"] == "reviewed 2026-01\n\nrenewal pending"
    assert [r["vendor"] for r in rows] == ["Acme Ltd", "Beta Inc"]


def test_a_quoted_first_cell_that_opens_with_a_hash_is_a_row_not_a_comment(ledger_dir):
    """A guard on the fix above, not on the defect it fixed.

    Moving the filter to the record level invites the obvious wrong implementation — deciding
    `#` from the parsed first CELL — which would drop `"#1 Supplier Ltd"` as a comment and take
    a vendor off the register to fix a bug about not taking vendors off the register.
    """
    ledger_dir("vendors", raw=(
        f"# fixture vendors ledger\n{_VENDOR_HEADER}\n"
        + _raw_vendor_row('"#1 Supplier Ltd"')))

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["#1 Supplier Ltd"]


def test_an_unquoted_first_cell_that_opens_with_a_hash_is_a_row_not_a_comment(ledger_dir):
    """The same guard on the form real tools actually emit — the one that was failing.

    The test above passes on a shape nothing produces. `#1 Supplier Ltd` needs no quoting, so
    `csv.DictWriter` and Excel both write it bare, and a filter that asks the raw line whether
    it starts with `#` then drops the row: one vendor off the register, no error raised, and
    the spend total short by exactly that contract. Written through the fixture's `DictWriter`
    on purpose — a hand-built `raw=` string would let the test choose a quoting a spreadsheet
    would not.
    """
    ledger_dir("vendors", [
        {"vendor": "#1 Supplier Ltd", "status": "active", "record_status": "live",
         "annual_cost_usd": "24000"},
        {"vendor": "Acme Ltd", "status": "active", "record_status": "live",
         "annual_cost_usd": "18000"},
    ])

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["#1 Supplier Ltd", "Acme Ltd"]


def test_a_comment_line_that_carries_a_comma_is_still_a_comment(ledger_dir):
    """The other side of the same ambiguity, and what rules out the cheap fix for it.

    "A `#` line is only a comment when it holds one field" would read the row above correctly
    and then read half the committed preamble as data: every one of these ledgers has a comment
    line with a comma in it. The marker is `#` followed by a space, which is what all of them
    use and what `#1 Supplier Ltd` does not.
    """
    ledger_dir("vendors", raw=(
        "# note   anything a reader needs, including exclusions worth remembering\n"
        f"{_VENDOR_HEADER}\n"
        + _raw_vendor_row("Acme Ltd")
        + "# renewal owner, and the escalation path, still to be assigned\n"
        + _raw_vendor_row("Beta Inc")))

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["Acme Ltd", "Beta Inc"]


def test_a_hash_comment_written_without_a_space_is_still_a_comment(ledger_dir):
    """`#deprecated` is a comment too, and a one-field line cannot be a row of this ledger.

    Every spec here has eleven columns or more, so a record that parses to a single field is
    never a record. That second clause is what keeps the space rule from being pedantry about
    a keystroke — it only bites on a `#` line that has both no space and a comma, and that one
    fails loudly as a short row rather than vanishing.
    """
    ledger_dir("vendors", raw=(
        f"#deprecated preamble\n{_VENDOR_HEADER}\n" + _raw_vendor_row("Acme Ltd")))

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["Acme Ltd"]


def test_the_row_number_in_an_error_still_counts_physical_lines_past_a_multi_line_cell(
        ledger_dir):
    """`vendors.csv row 4` has to be row 4 as the curator's editor numbers it.

    Row numbers were derived by indexing the surviving lines one per row, so a cell with a
    newline in it put every later number one line short — and a line number that is close but
    wrong is worse than none: it sends the reader to a row that parses perfectly, and the
    conclusion they draw is that the checker is confused rather than the file.
    """
    ledger_dir("vendors", raw=(
        f"# fixture vendors ledger\n{_VENDOR_HEADER}\n"          # lines 1-2
        + _raw_vendor_row("Acme Ltd", '"note line one\nnote line two"')   # lines 3-4
        + "Beta Inc,saas,hosting,nick,active,live,about 20k,annual,,,,yes,yes,\n"))  # line 5

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "row 5" in str(exc.value)
    assert "Beta Inc" in str(exc.value)


def test_a_ledger_that_cannot_be_opened_raises_an_ops_error_not_an_oserror(ledger_dir):
    """Every failure this reader can have must arrive as `OpsLedgerError`, or the CLI's
    documented "print the message, exit 1" is a lie for the cases it does not cover.

    `ops` catches `OpsLedgerError` and nothing else, so an `IsADirectoryError` out of `open`
    came back as a traceback — the one outcome the handler's own comment says is not how this
    pack reports a hand-edited file being wrong.
    """
    path = ledger_dir.path / "vendors.csv"
    path.unlink()
    path.mkdir()                                   # `exists()` is True, `open()` is not

    with pytest.raises(OpsLedgerError) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "vendors.csv" in str(exc.value)


def test_a_ledger_that_is_not_utf8_raises_an_ops_error_naming_the_encoding(ledger_dir):
    """A spreadsheet saved as "CSV (Windows)" is cp1252, and `é` in a carrier name is enough.

    Same hierarchy point as the case above — `UnicodeDecodeError` escaped `OpsLedgerError` —
    and the message has to name the encoding, because "invalid start byte 0xe9 in position 41"
    tells a curator nothing about which Save As they should have used.
    """
    (ledger_dir.path / "vendors.csv").write_bytes(
        _VENDOR_HEADER.encode("utf-8") + "\nCaf\xe9 Ltd".encode("cp1252") + b",saas\n")

    with pytest.raises(OpsLedgerError) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "vendors.csv" in str(exc.value)
    assert "UTF-8" in str(exc.value)


def test_an_unterminated_quote_raises_an_ops_error_rather_than_a_csv_error(ledger_dir):
    """The third escape from the hierarchy, and the one the newline fix makes reachable.

    An opening quote with no pair makes the parser read to EOF looking for one, so the rest of
    the file becomes a single cell — and past 128KB that is a bare `_csv.Error` out of the
    C extension, which `ops` does not catch. A ledger big enough to trip it is a ledger nobody
    is going to find the stray quote in by eye, so the message has to name the cause.
    """
    ledger_dir("vendors", raw=(
        f"# fixture vendors ledger\n{_VENDOR_HEADER}\n"
        + _raw_vendor_row("Acme Ltd", '"reviewed 2026-01')          # never closed
        + _raw_vendor_row("Beta Inc", "x" * 200_000)))

    with pytest.raises(OpsLedgerError) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "vendors.csv" in str(exc.value)
    assert "quote" in str(exc.value)


def test_an_excel_byte_order_mark_is_not_read_into_the_first_column_name(ledger_dir):
    """Excel writes a BOM in front of the header, and `utf-8` hands it to the reader as text.

    The header check then reported `missing vendor; unexpected ﻿vendor` — which a terminal
    renders as the same word twice, so the message reads as a bug in the checker and the actual
    fix (re-save without the BOM) is nowhere in it. Loud, and worse than useless.
    """
    body = f"# fixture vendors ledger\n{_VENDOR_HEADER}\n" + _raw_vendor_row("Acme Ltd")
    (ledger_dir.path / "vendors.csv").write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))

    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in rows] == ["Acme Ltd"]


def test_numeric_and_date_columns_are_typed(ledger_dir):
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live",
                            "annual_cost_usd": "24,000", "contract_end": "2026-12-31"}])

    row = ledgers.read("vendors", ledger_dir=ledger_dir.path)[0]

    # Thousands separators and a leading $ are what a spreadsheet exports; they are not a
    # reason to reject a row, and they are not a reason to read 24,000 as the string "24".
    assert row["annual_cost_usd"] == 24000.0
    assert row["contract_end"] == dt.date(2026, 12, 31)


def test_blank_cost_reads_as_none_never_zero(ledger_dir):
    """`0` is a claim that the contract is free. `None` is the truth: nobody has priced it."""
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live",
                            "annual_cost_usd": ""}])

    assert ledgers.read("vendors", ledger_dir=ledger_dir.path)[0]["annual_cost_usd"] is None


def test_unreadable_number_raises_naming_the_row_and_column(ledger_dir):
    ledger_dir("vendors", [{"vendor": "Acme Ltd", "status": "active", "record_status": "live",
                            "annual_cost_usd": "about 20k"}])

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "annual_cost_usd" in str(exc.value)
    assert "Acme Ltd" in str(exc.value)
    assert "about 20k" in str(exc.value)


def test_unreadable_date_raises(ledger_dir):
    ledger_dir("insurance", [{"policy": "Cyber", "status": "active", "record_status": "live",
                              "expiry_date": "31/12/2026"}])

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("insurance", ledger_dir=ledger_dir.path)

    assert "expiry_date" in str(exc.value)
    assert "ISO" in str(exc.value)


def test_a_dropped_column_raises_rather_than_reading_as_blank(ledger_dir):
    """Deleting a column in a spreadsheet is one keystroke, and every cell it held then reads
    as empty — a whole ledger's worth of renewal dates gone, with no error anywhere."""
    cols = [c for c in ledgers.SPECS["vendors"].columns if c != "contract_end"]
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live"}],
               columns=cols)

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "contract_end" in str(exc.value)


def test_whitespace_around_a_header_name_is_forgiven_in_the_rows_too(ledger_dir):
    """The header check strips a column name before comparing it, so the ROWS have to be read
    under the same forgiveness.

    A ` contract_end` header that passes the check and then misses every lookup is the dropped
    column in disguise: the ledger loads clean, every term reads blank, and `ops renewals`
    prints "nothing falls due" — the exact third failure the module docstring says the header
    check exists to prevent. On a required column it is worse still: the read raises, naming a
    row whose cell is perfectly well filled in.
    """
    cols = [" contract_end" if c == "contract_end" else c
            for c in ledgers.SPECS["vendors"].columns]
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live",
                            " contract_end": "2026-12-31"}], columns=cols)

    row = ledgers.read("vendors", ledger_dir=ledger_dir.path)[0]

    assert row["contract_end"] == dt.date(2026, 12, 31)


def test_a_row_with_fewer_cells_than_the_header_raises(ledger_dir):
    """A truncated row is not a row of blanks.

    `restkey` already refuses the too-many direction. Too-few is the damaging one and was
    unguarded: `DictReader` fills every column past the truncation with nothing, so a term, a
    premium and a notice period vanish together and the only symptom is a total that is quietly
    too small.
    """
    header = ",".join(ledgers.SPECS["vendors"].columns)
    ledger_dir("vendors", raw=f"# fixture vendors ledger\n{header}\nA,saas,,,active,live\n")

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "fewer cells" in str(exc.value)
    assert "A" in str(exc.value)


def test_a_row_with_more_cells_than_the_header_raises(ledger_dir):
    """The other direction, and untested until the padding was reimplemented.

    `DictReader`'s `restkey`/`restval` pair used to supply both guards for free; feeding the
    parser records instead of lines means this module supplies them itself, so the behaviour
    that used to come from the standard library needs holding down here. An unquoted comma
    inside a note is the way it happens — the cells after it all shift one column left, and a
    contract_start becomes a contract_end.
    """
    header = ",".join(ledgers.SPECS["vendors"].columns)
    ledger_dir("vendors", raw=(f"# fixture vendors ledger\n{header}\n"
                               "Acme Ltd,saas,,,active,live,,,,,,,,a note, with a comma\n"))

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "more cells" in str(exc.value)
    assert "Acme Ltd" in str(exc.value)


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "NaN", "Infinity"])
def test_a_non_finite_number_is_refused_because_json_cannot_carry_it(ledger_dir, bad):
    """`float()` accepts `nan` and `inf`; JSON does not.

    `json.dumps` writes them out as the bare tokens `NaN` and `Infinity`, so one such cell
    turns `.dk/packs/ops/facts.json` — this pack's only cross-pack output — into something a strict
    parser refuses whole. Caught at the row, where the file and the cell can be named.
    """
    ledger_dir("vendors", [{"vendor": "Acme Ltd", "status": "active", "record_status": "live",
                            "annual_cost_usd": bad}])

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "annual_cost_usd" in str(exc.value)
    assert bad in str(exc.value)


def test_a_duplicated_header_column_raises_naming_it(ledger_dir):
    """A column pasted twice in a spreadsheet, which is one drag of a mouse.

    `dict(zip(...))` keeps the last of the two and discards the first in silence, so the ledger
    loads and one column's worth of cells is quietly the other's. The check that catches this
    was written and then held by nothing: deleting it leaves the missing/unexpected check to
    raise about the column the duplicate displaced, which is a true sentence about the wrong
    defect — so this pins the message, not merely the raise.
    """
    cols = ["vendor" if c == "note" else c for c in ledgers.SPECS["vendors"].columns]
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live"}],
               columns=cols)

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "repeats" in str(exc.value)
    assert "vendor" in str(exc.value)


def test_a_file_of_nothing_but_comments_raises_an_ops_error_not_a_typeerror(ledger_dir):
    """A preamble with the header line deleted under it — the shape of a half-finished edit.

    There are no records at all, so there is no header to check. Without the guard for it,
    `_check_header` iterates `None` and the `TypeError` escapes `OpsLedgerError` entirely,
    reaching the CLI as a traceback — the one outcome its handler's own comment says this pack
    does not use for a hand-edited file being wrong.
    """
    ledger_dir("vendors", raw="# vendors.csv — the vendor book\n#\n\n# nothing below this\n")

    with pytest.raises(OpsLedgerError) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "no header" in str(exc.value)
    assert "comment or blank" in str(exc.value)


def test_an_unexpected_column_raises(ledger_dir):
    """An added column is either a real schema change (which belongs in SPECS, so the runtime
    reads it) or a typo'd rename of one the runtime needs. Both want saying out loud."""
    cols = list(ledgers.SPECS["vendors"].columns) + ["renewal_owner"]
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live"}],
               columns=cols)

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "renewal_owner" in str(exc.value)


@pytest.mark.parametrize("bad", ["Active", " active", "activ"])
def test_status_is_validated_not_guessed(ledger_dir, bad):
    """Case and whitespace are forgiven — a spreadsheet adds both. A value that is not a
    status at all is not, because the figures branch on it and a typo silently subtracts."""
    ledger_dir("vendors", [{"vendor": "A", "status": bad, "record_status": "live"}])

    if bad.strip().lower() in ledgers.SPECS["vendors"].enums["status"]:
        assert ledgers.read("vendors", ledger_dir=ledger_dir.path)[0]["status"] == "active"
    else:
        with pytest.raises(LedgerMalformed) as exc:
            ledgers.read("vendors", ledger_dir=ledger_dir.path)
        assert "status" in str(exc.value) and bad.strip() in str(exc.value)


def test_unknown_record_status_raises(ledger_dir):
    """`record_status` decides whether a figure is published as fact or as example data, so
    an unrecognised value cannot be allowed to fall through to either reading."""
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "draft"}])

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "record_status" in str(exc.value)
    assert "example" in str(exc.value)          # the message lists what is allowed


def test_a_row_missing_its_required_status_raises(ledger_dir):
    ledger_dir("insurance", [{"policy": "Cyber", "status": "", "record_status": "live"}])

    with pytest.raises(LedgerMalformed) as exc:
        ledgers.read("insurance", ledger_dir=ledger_dir.path)

    assert "status" in str(exc.value)


def test_missing_file_raises_naming_the_path_and_the_fix(ledger_dir):
    """The absence of a curated ledger is not an empty ledger. An empty register says "we
    have no vendors"; an absent file says nobody has written the register down yet."""
    ledger_dir("vendors", absent=True)

    with pytest.raises(LedgerFileMissing) as exc:
        ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert "vendors.csv" in str(exc.value)
    assert "curate" in str(exc.value).lower()


def test_header_only_ledger_reads_as_no_rows(ledger_dir):
    """Distinct from the case above, and legitimately fine at the reader: a register with no
    rows parses. Refusing to PUBLISH figures from it is the facts layer's job, not this one's."""
    ledger_dir("entities", [])

    assert ledgers.read("entities", ledger_dir=ledger_dir.path) == []


def test_active_and_expiring_are_computed_once_not_per_caller(ledger_dir):
    today = dt.date(2026, 6, 1)
    ledger_dir("vendors", [
        {"vendor": "soon", "status": "active", "record_status": "live",
         "contract_end": "2026-07-15"},
        {"vendor": "later", "status": "active", "record_status": "live",
         "contract_end": "2027-01-01"},
        {"vendor": "overdue", "status": "active", "record_status": "live",
         "contract_end": "2026-05-01"},
        {"vendor": "gone", "status": "cancelled", "record_status": "live",
         "contract_end": "2026-07-15"},
    ])
    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    assert [r["vendor"] for r in ledgers.active(rows)] == ["soon", "later", "overdue"]
    due = ledgers.expiring(ledgers.active(rows), "contract_end", today=today, within_days=90)
    # A term that has already ended on a vendor still marked active is overdue, not expired
    # and therefore uninteresting — it is the most urgent row in the book.
    assert [r["vendor"] for r in due] == ["overdue", "soon"]


def test_expiring_on_a_column_the_rows_do_not_carry_raises(ledger_dir):
    """`expiring` and `facts._entity_figures` do the same job and must fail the same way.

    Reading the date with `.get` made a column that no longer exists — renamed in SPECS,
    mistyped at the call site — indistinguishable from a ledger where nothing is due. One
    caller would raise and the other would print "nothing falls due"; the quiet one is the
    answer nobody questions.
    """
    ledger_dir("vendors", [{"vendor": "A", "status": "active", "record_status": "live",
                            "contract_end": "2026-07-15"}])
    rows = ledgers.read("vendors", ledger_dir=ledger_dir.path)

    with pytest.raises(KeyError):
        ledgers.expiring(rows, "contract_ends", today=dt.date(2026, 6, 1), within_days=90)


# ── the committed ledgers ────────────────────────────────────────────────────

def test_the_shipped_ledgers_parse():
    """The scaffolded files are input to the runtime, not decoration. If they stop parsing,
    `ops facts` stops working on a fresh clone."""
    for name in ledgers.SPECS:
        ledgers.read(name, ledger_dir=OPS_ROOT / "ledgers")


def test_shipped_example_rows_say_so_in_their_name():
    """Defence in depth on "do not present example data as real".

    `record_status` is what the runtime reads; the `EXAMPLE — ` prefix is what a human reads
    if a row is ever pasted somewhere the column does not travel with it. The two must agree
    in both directions — a row that loses its prefix when it goes live, and a row that keeps
    the prefix after being marked live, are both wrong.
    """
    for name, spec in ledgers.SPECS.items():
        for row in ledgers.read(name, ledger_dir=OPS_ROOT / "ledgers"):
            labelled = row[spec.label_column].startswith("EXAMPLE")
            assert labelled == (row["record_status"] == "example"), (
                f"{name}: {row[spec.label_column]!r} is marked "
                f"{row['record_status']!r} but is {'' if labelled else 'not '}labelled EXAMPLE")


def test_the_vendor_header_says_what_the_runtime_does_about_a_blank_notice_period():
    """A header that documents the opposite of the runtime is worse than an undocumented one.

    `renewal_notice_days` read "blank if none" — blank ASSERTS that no notice is required.
    `facts.renewals` and `processes/renewals.md` say the opposite about the same cell: 0 is a
    contract cancellable up to the day it renews, blank is a period nobody has looked up, and
    the process tells the reader to go and look it up. The curator types into the file, so the
    file's own wrong answer is the one that wins — and it wins in the direction where an
    auto-renewing contract renews itself with nothing on any report to say it was coming.
    """
    preamble = (OPS_ROOT / "ledgers" / "vendors.csv").read_text().split("\nvendor,")[0]
    described = [ln for ln in preamble.splitlines() if "renewal_notice_days" in ln]
    assert described, preamble

    start = preamble.splitlines().index(described[0])
    note = "\n".join(preamble.splitlines()[start:start + 6])

    assert "blank if none" not in note, note
    assert "looked up" in note, note                 # what a blank actually means
    assert "0 " in note or "`0`" in note or "0 and blank" in note, note


def test_shipped_ledgers_carry_no_identifiers_that_should_not_be_committed():
    """These files are committed. The columns that would invite an EIN, a policy number or an
    account number into the repo are deliberately absent, and this is what keeps them absent.

    The header comes from `ledgers._records`, which is the runtime's own answer to "which lines
    in this file are records?". This test used to re-derive it as `not
    line.lstrip().startswith("#")` — the exact predicate D012 replaced, surviving in the file
    that documents the correction. Harmless on today's ledgers, where the first record is the
    header, and wrong on the same input D012 was about: a first column reading `#1 Supplier
    Ltd` is a record, and a private copy of a superseded rule is how the rule comes back.
    """
    banned = ("ein", "tax_id", "taxid", "policy_number", "account_number", "ssn", "file_number")
    for name, spec in ledgers.SPECS.items():
        path = OPS_ROOT / "ledgers" / spec.filename
        with open(path, newline="", encoding="utf-8-sig") as fh:
            header = ledgers._records(fh)[0][1]
        assert not [c for c in header if c.strip().lower() in banned]


# ─── a full-width line is a row, whatever it starts with ─────────────────────

_HDR = ("vendor,category,owner,contract_start,status,lifecycle,annual_cost_usd,currency,"
        "renewal_notice_days,auto_renew,contract_end,data_processor,dpa_on_file,note")


@pytest.mark.parametrize("first_cell", [
    "#1 Supplier Ltd",      # hash, no space — was already handled
    "# 1 Supplier Ltd",     # hash then SPACE — was silently eaten
    "#\t1 Supplier Ltd",    # hash then TAB — likewise
])
def test_a_full_width_row_is_never_read_as_a_comment(tmp_path, first_cell):
    """`_is_noise` treated `#` + whitespace as the marker, so a vendor named `# 1 Supplier Ltd`
    — written BARE by `csv.DictWriter` and Excel, because the cell needs no quoting — vanished
    off the register in silence.

    The docstring reserved `# ` for markers and simultaneously promised the ambiguity was
    resolved "in the direction where a mistake is LOUD rather than quiet". For this form it was
    quiet, which is the half that matters. The header's column count is the discriminator: a
    line carrying it is a record, whatever character it opens with.
    """
    pad = "," * (len(_HDR.split(",")) - 1)
    path = tmp_path / "vendors.csv"
    path.write_text(f"# a comment, with commas in it\n{_HDR}\n{first_cell}{pad}\nAcme Ltd{pad}\n")

    with open(path, newline="") as fh:
        records = ledgers._records(fh)

    assert len(records) == 3, f"expected header + 2 rows, got {len(records)}"
    assert records[1][1][0] == first_cell, "the row was rewritten or dropped"


def test_a_comment_is_still_dropped_even_when_it_carries_commas(tmp_path):
    """The other half. Widening the row rule must not turn every comment into a short row."""
    pad = "," * (len(_HDR.split(",")) - 1)
    path = tmp_path / "vendors.csv"
    path.write_text(f"# name, cost, status — a comment with commas\n{_HDR}\nAcme Ltd{pad}\n")

    with open(path, newline="") as fh:
        records = ledgers._records(fh)

    assert len(records) == 2, "the comment line was read as a record"
