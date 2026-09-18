"""Packs ported from a real deployment must not carry that company's records.

`cap` and `ops` were lifted out of a working repo, where their ledgers held real vendors,
real policies and real investors, and their fixtures named a real founder. What makes them
worth shipping is the engine and the discipline in the comments; what must not ship is
anybody's data.

SCOPED TO THE PORTED PACKS ON PURPOSE. Twenty-one files already under `templates/` mention the
originating company — `packs/pitch/**`, `packs/ci/runtime/ci/reference/case-studies.json`,
`scaffold/principles.md`, `scaffold/attribution.md`, `commands/dk-sweep.md`. Widening this glob
is a separate cleanup with its own allowlist, and a gate that fails on arrival is a gate
somebody deletes rather than fixes.
"""

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

#: The packs this gate covers. Add a pack here when it is ported, not before.
PORTED = ("cap", "cf", "gtm", "ops", "pitch")

#: Names and marks that belong to the originating deployment, its people, or its counterparties.
#:
#: Two tokens are deliberately NOT here, having been tried and removed:
#:
#:   "Eqvista"       — a commercial registrar, named in the docs alongside Carta as an example
#:                     of what a system of record might be. Naming a product is documentation;
#:                     what would be a leak is stating which one this company uses, and the
#:                     template's `system_of_record.name` is `TODO`.
#:   "dk-cap-table"  — the SCHEMA ID (`dk-cap-table/scenario@1`), stamped in every scenario file
#:                     and checked by the loader. It is the format's name, not a repository's;
#:                     changing it would break every scenario anyone has written.
FORBIDDEN = (
    "Data Kinetic",
    "Behavior Labs",
    "Nicholas King",
    "Sanofi",
    "Day One",
    "data-kinetic",
)

#: Binary or bulk artefacts that are somebody's records rather than a template.
FORBIDDEN_SUFFIXES = (".pdf", ".docx", ".xlsx", ".zip", ".db", ".sqlite")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
#: A currency figure over six digits — the shape of a real financing amount rather than the
#: round numbers a worked example uses.
_BIG_MONEY = re.compile(r"\$\s?\d{1,3}(?:,\d{3}){2,}")

#: The email domains a template may legitimately name (documentation links, not people).
_ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org")


def _files(slug: str) -> list[Path]:
    root = TEMPLATES / "packs" / slug
    return [
        p
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc")
    ]


@pytest.mark.parametrize("slug", PORTED)
def test_no_company_or_personal_names(slug):
    offenders = []
    for p in _files(slug):
        try:
            text = p.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        for token in FORBIDDEN:
            if token in text:
                offenders.append((str(p.relative_to(TEMPLATES)), token))
    assert not offenders, f"ported pack still names the originating deployment: {offenders}"


@pytest.mark.parametrize("slug", PORTED)
def test_no_documents_or_databases(slug):
    """Executed SAFEs, signed contracts, spreadsheets and stores are records, not templates."""
    offenders = [
        str(p.relative_to(TEMPLATES))
        for p in _files(slug)
        if p.suffix.lower() in FORBIDDEN_SUFFIXES
    ]
    assert not offenders, f"binary records shipped in a template: {offenders}"


@pytest.mark.parametrize("slug", PORTED)
def test_no_real_email_addresses(slug):
    offenders = []
    for p in _files(slug):
        try:
            text = p.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        for match in set(_EMAIL.findall(text)):
            if not match.lower().endswith(_ALLOWED_EMAIL_DOMAINS):
                offenders.append((str(p.relative_to(TEMPLATES)), match))
    assert not offenders, f"an email address that is not example.com: {offenders}"


@pytest.mark.parametrize("slug", PORTED)
def test_every_shipped_ledger_row_is_marked_as_an_example(slug):
    """A shipped ledger may carry rows — but only rows that say they are examples.

    This gate first said "no data rows at all", written on the assumption that the ported
    ledgers held real records. They did not: they were already example-only, and the
    `record_status` column is load-bearing — the facts emitter marks any figure standing on an
    example row as an ASSUMPTION and suffixes its display "(example data)", so a placeholder
    cannot be quoted as a fact about the company. Stripping the rows deleted the demonstration
    of the very mechanism, and broke the pack's own tests.

    So the invariant is the one the pack already enforces on itself: every shipped row is
    marked. That catches the thing actually worth catching — a real row added later.
    """
    import csv
    import io

    for p in _files(slug):
        if p.suffix != ".csv":
            continue
        body = "\n".join(
            line for line in p.read_text().splitlines() if not line.startswith("#")
        )
        rows = list(csv.DictReader(io.StringIO(body)))
        if not rows:
            continue
        assert "record_status" in rows[0], (
            f"{p.relative_to(TEMPLATES)} ships rows but has no `record_status` column, so "
            f"nothing marks them as examples"
        )
        live = [r for r in rows if (r.get("record_status") or "").strip() != "example"]
        assert not live, (
            f"{p.relative_to(TEMPLATES)} carries {len(live)} row(s) not marked "
            f"`record_status: example` — a template must not ship somebody's records"
        )
        # The name says so too, so a reader scanning the file sees it without the header.
        first_col = list(rows[0])[0]
        unmarked = [r[first_col] for r in rows if not str(r[first_col]).startswith("EXAMPLE")]
        assert not unmarked, f"{p.relative_to(TEMPLATES)}: rows not named EXAMPLE: {unmarked}"


@pytest.mark.parametrize("slug", PORTED)
def test_no_large_currency_figures(slug):
    """A round `$500,000` in a worked example is fine; `$1,540,000` is somebody's SAFE total."""
    offenders = []
    for p in _files(slug):
        if p.suffix not in (".md", ".yaml", ".yml", ".csv"):
            continue
        for match in set(_BIG_MONEY.findall(p.read_text())):
            offenders.append((str(p.relative_to(TEMPLATES)), match))
    assert not offenders, f"a figure that looks like a real financing amount: {offenders}"


@pytest.mark.parametrize("slug", PORTED)
def test_the_pack_is_installable(slug):
    """Manifest present, parseable, and every declared command has a body."""
    import yaml

    root = TEMPLATES / "packs" / slug
    manifest = yaml.safe_load((root / "pack.yaml").read_text())
    assert manifest["slug"] == slug
    assert manifest.get("summary"), "the picker needs a one-line summary"
    missing = [
        c["name"]
        for c in manifest["commands"]
        if not (root / "commands" / f"{c['name']}.md").exists()
    ]
    assert not missing, f"{slug} declares commands with no body: {missing}"


@pytest.mark.parametrize("slug", PORTED)
def test_the_pack_ships_its_tests(slug):
    """`suites.mk` exists to make an unrun suite loud; shipping a runtime with no suite for it
    to run would be the same defect one level up."""
    assert (TEMPLATES / "packs" / slug / "runtime" / "tests").is_dir()
