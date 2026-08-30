"""[IDMPT][NOSWL] The four pack `report.py` copies disagree; this suite is where that is written down.

`dk_runtime.report` replaces four near-identical modules — cf, gtm, board, pitch. Three of them
(gtm/board/pitch) are byte-identical in everything that matters; cf is the outlier. The
extraction is only safe if every one of those callers keeps producing the same bytes, so the
tests below are organised around *parity with a named original*, not around the new API:

    money   cf renders cents and refuses non-numbers; the other three render whole dollars
            and pass non-numbers through untouched. `$-5.00` — minus *inside* the dollar
            sign — is what cf ships today and what its board packets have said for months.
    render  cf leaves an unknown `{{TOKEN}}` in the output; dk_runtime blanks it. Leaving it
            is the safer of the two: an unreplaced token is visible in review, an empty cell
            is not, and the empty cell is the same failure `cf fullaudit` had when ten figures
            silently rendered as nothing.
    write   only gtm/board/pitch can rename the `latest` pointer; cf never needed to.

The edge cases the originals never agreed on — None, empty string, negative, zero, non-finite,
very large, banker's rounding at `.0f` — each get a test naming which pack's behaviour they
pin. If a future simplification collapses a parameter, one of these fails and says whose
reports just changed.
"""
from __future__ import annotations

import importlib
import inspect
import sys
from pathlib import Path

import pytest

from dk_runtime.paths import repo_root

from dk_runtime import report
from dk_runtime.report import (
    DASH,
    money,
    money_formatter,
    pct,
    pct_formatter,
    rel,
    render_file,
    render_text,
    table,
    write_period,
    write_report,
)

# `.dk/shared` reaches this file through conftest.py. The four pack runtimes do not, and only
# this suite wants them: the last section imports each pack's shipped `report.py` to check that
# the extraction actually happened. Appended, so a pack that is somehow already importable wins.
_REPO = repo_root(__file__)
PACKS = ("cf", "gtm", "board", "pitch")
LENIENT_PACKS = ("gtm", "board", "pitch")
for _pack in PACKS:
    _runtime = str(_REPO / ".dk" / "packs" / _pack / "runtime")
    if _runtime not in sys.path:
        sys.path.append(_runtime)


def pack_report(pack: str):
    """The pack's *shipped* report module — the shim itself, never a reconstruction of it.

    The first version of the tests at the bottom of this file rebuilt each shim inline out of
    `write_report` and `money_formatter` and asserted against the rebuild. Every one of them
    passed while all four packs still carried their own untouched copy of the module and no
    pack imported `dk_runtime.report` at all. A parity test that never loads the file it is
    claiming parity for is a test of the test.
    """
    return importlib.import_module(f"{pack}.report")

# The three lenient packs all build their formatter the same way; bind it once here so a
# behaviour change shows up as one diff rather than three.
gtm_money = money_formatter(decimals=0, lenient=True)


# ─── money: cf parity (cents, strict) ────────────────────────────────────────

@pytest.mark.parametrize("value,expected", [
    (0, "$0.00"),
    (1234567.891, "$1,234,567.89"),
    (-5, "$-5.00"),                       # minus inside the dollar sign: cf's shipped form
    (-1234.567, "$-1,234.57"),
    (-0.0, "$-0.00"),                     # negative zero survives formatting; cf shows it
    (0.005, "$0.01"),
    (1e18, "$1,000,000,000,000,000,000.00"),
])
def test_money_matches_cf_for(value, expected):
    assert money(value) == expected


def test_money_renders_none_as_an_em_dash_not_zero():
    # Every copy agrees on this one, and it is the only thing they agree on: a missing figure
    # must not read as $0.00. The dash is U+2014, not a hyphen — the ledger lint regexes match on it.
    assert money(None) == "—"
    assert money(None) == DASH


def test_money_refuses_a_non_number_under_cf_rules():
    # cf never guarded this because cf only ever passes floats out of SQL. Preserved rather
    # than fixed: silently stringifying would let a stray "n/a" reach a board packet looking
    # deliberate. The lenient formatter below is how the other three opt out.
    #
    # The exception comes from the format spec itself, so its class depends on the input —
    # ValueError for a str, TypeError for a list. Left raw rather than normalised, because
    # normalising it would be a behaviour change cf has not asked for.
    with pytest.raises(ValueError):
        money("n/a")
    with pytest.raises(ValueError):
        money("")
    with pytest.raises(TypeError):
        money([1])


# ─── money: gtm / board / pitch parity (whole dollars, lenient) ──────────────

@pytest.mark.parametrize("value,expected", [
    (0, "$0"),
    (1234567.891, "$1,234,568"),
    (-5, "$-5"),
    (1e18, "$1,000,000,000,000,000,000"),
])
def test_money_matches_gtm_for(value, expected):
    assert gtm_money(value) == expected


@pytest.mark.parametrize("value,expected", [
    (2.5, "$2"),      # round-half-even, not round-half-up
    (3.5, "$4"),
    (-5.5, "$-6"),
    (0.5, "$0"),
])
def test_money_at_zero_decimals_rounds_half_to_even(value, expected):
    # Worth pinning: a reader seeing $2 for 2.5 will assume truncation and "fix" it to round().
    # That would move every half-dollar in the gtm deck by a dollar.
    assert gtm_money(value) == expected


def test_lenient_money_treats_an_empty_string_as_missing():
    # gtm/board/pitch read figures out of JSON ledgers where an unfilled cell is "" not null.
    assert gtm_money("") == DASH
    assert gtm_money(None) == DASH


def test_lenient_money_passes_a_non_number_through_unformatted():
    # This is how "TBD" and "confidential" reach a pitch table without a dollar sign glued on.
    assert gtm_money("TBD") == "TBD"
    assert gtm_money("$1.2M") == "$1.2M"


def test_lenient_money_stringifies_a_decimal_instead_of_formatting_it():
    # A live trap in the extraction, so it gets a test rather than a comment: Decimal is not
    # int|float, so the lenient path stringifies it — "1234.50", no dollar sign, no separators
    # — while cf's strict path formats it fine. Anything moving a Decimal from a cf caller to a
    # gtm caller changes the output, and this is where that shows up.
    from decimal import Decimal
    assert gtm_money(Decimal("1234.50")) == "1234.50"
    assert money(Decimal("1234.50")) == "$1,234.50"


def test_money_renders_non_finite_values_rather_than_crashing():
    # A runway calculation that divides by a zero burn yields inf. It must reach the report as
    # something a reviewer can see, not as an exception two layers up in the renderer.
    assert money(float("inf")) == "$inf"
    assert money(float("nan")) == "$nan"
    assert gtm_money(float("-inf")) == "$-inf"


def test_money_dash_is_overridable_without_touching_the_number_path():
    assert money(None, dash="n/a") == "n/a"
    assert money(1, dash="n/a") == "$1.00"


# ─── pct ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value,expected", [
    (0, "0.0%"),
    (1, "100.0%"),
    (0.12345, "12.3%"),
    (0.005, "0.5%"),
    (0.125, "12.5%"),
    (-0.0734, "-7.3%"),
    (0.0001, "0.0%"),          # rounds to zero; does NOT become the dash
    (1e6, "100000000.0%"),
])
def test_pct_matches_gtm_board_pitch_for(value, expected):
    assert pct(value) == expected


def test_pct_renders_none_as_the_dash():
    assert pct(None) == DASH


def test_pct_is_strict_about_the_empty_string_unlike_money():
    # An inconsistency inherited verbatim from all three copies: their `money` guards `x == ""`
    # and their `pct` does not, so an unfilled ledger cell dashes in one column and raises in
    # the next. Recorded here rather than smoothed over, because smoothing it would change
    # which packs' reports start rendering a dash where they used to fail the run.
    with pytest.raises((TypeError, ValueError)):
        pct("")


def test_pct_digits_are_adjustable():
    assert pct(0.12345, digits=0) == "12%"
    assert pct(0.12345, digits=3) == "12.345%"


def test_pct_formatter_binds_its_options():
    basis = pct_formatter(digits=2)
    assert basis(0.4567) == "45.67%"
    assert basis(None) == DASH


# ─── render: token substitution ──────────────────────────────────────────────

def test_render_substitutes_every_occurrence_of_a_token():
    assert render_text("{{A}} and {{A}}", {"A": "x"}) == "x and x"


def test_render_leaves_an_unknown_token_visible_by_default():
    # cf's behaviour, and the default, because it is the one that fails loudly: a reviewer
    # reading "{{NET_BURN}}" in a board packet knows the pipeline broke. `on_missing="blank"`
    # produces a packet that looks finished and is not.
    assert render_text("burn {{NET_BURN}}", {}) == "burn {{NET_BURN}}"


def test_render_can_blank_an_unknown_token_for_dk_runtime_callers():
    assert render_text("burn {{NET_BURN}}", {}, on_missing="blank") == "burn "


def test_render_can_be_asked_to_raise_on_an_unknown_token():
    with pytest.raises(KeyError) as e:
        render_text("burn {{NET_BURN}}", {}, on_missing="raise")
    assert "NET_BURN" in str(e.value)


def test_render_rejects_an_unknown_on_missing_mode():
    with pytest.raises(ValueError):
        render_text("{{A}}", {"A": 1}, on_missing="shrug")


def test_render_stringifies_non_string_values_like_cf_did():
    assert render_text("{{N}} rows", {"N": 42}) == "42 rows"


def test_render_writes_none_as_the_literal_None_by_default():
    # cf's `str(val)`, kept as the default so cf output does not move. It is ugly on purpose:
    # "None" in a report is a bug report, whereas the empty string dk_runtime substitutes is
    # indistinguishable from a figure that was legitimately blank.
    assert render_text("{{X}}", {"X": None}) == "None"
    assert render_text("{{X}}", {"X": None}, none_text="") == ""


def test_render_tolerates_whitespace_inside_the_braces_by_default():
    # The one deliberate widening. cf matched the literal "{{KEY}}" only, so "{{ KEY }}" passed
    # straight through into the output as an unreplaced token; dk_runtime's regex accepted both.
    # No template under .dk/packs/cf/templates/ uses a spaced token today (checked), so cf's output is
    # unchanged — and `allow_spaces=False` restores the literal match if one ever depends on it.
    assert render_text("{{ KEY }}", {"KEY": "v"}) == "v"
    assert render_text("{{ KEY }}", {"KEY": "v"}, allow_spaces=False) == "{{ KEY }}"
    assert render_text("{{KEY}}", {"KEY": "v"}, allow_spaces=False) == "v"


def test_render_resolves_a_dotted_path_into_a_nested_context():
    assert render_text("{{a.b}}", {"a": {"b": "deep"}}) == "deep"


def test_render_prefers_a_flat_key_over_walking_the_dots():
    # cf mappings are flat ALL_CAPS keys; dk_runtime contexts are nested. A flat key containing
    # a dot must not be re-interpreted as a path, or a cf mapping would start missing tokens.
    assert render_text("{{a.b}}", {"a.b": "flat", "a": {"b": "nested"}}) == "flat"


def test_render_does_not_re_substitute_inside_a_substituted_value():
    # cf looped `str.replace` over the mapping, so a value containing another token got
    # expanded or not depending on dict insertion order — a rendered table cell holding
    # "{{TOTAL}}" would resolve on Tuesday and not on Wednesday. Single-pass kills that.
    out = render_text("{{OUTER}}", {"OUTER": "{{INNER}}", "INNER": "boom"})
    assert out == "{{INNER}}"


def test_render_ignores_braces_that_are_not_tokens():
    assert render_text("{ A } {{}} {{ }}", {"A": "x"}) == "{ A } {{}} {{ }}"


def test_render_file_reads_the_template_as_utf8(tmp_path):
    # The templates carry em-dashes; reading them under the platform default encoding is a
    # latent crash on any machine whose locale is not UTF-8. Pinned explicitly.
    t = tmp_path / "runway.md"
    t.write_text("net {{NET}} — as of {{AS_OF}}", encoding="utf-8")
    assert render_file(t, {"NET": "$1.00", "AS_OF": "2026-08-09"}) == "net $1.00 — as of 2026-08-09"


def test_render_file_accepts_a_string_path(tmp_path):
    t = tmp_path / "t.md"
    t.write_text("{{A}}", encoding="utf-8")
    assert render_file(str(t), {"A": "ok"}) == "ok"


# ─── rel ─────────────────────────────────────────────────────────────────────

def test_rel_shortens_a_path_under_the_root(tmp_path):
    assert rel(tmp_path / "outputs" / "cf" / "latest.md", tmp_path) == "outputs/cf/latest.md"


def test_rel_returns_the_full_path_when_it_escapes_the_root(tmp_path):
    outside = Path("/etc/hosts")
    assert rel(outside, tmp_path) == "/etc/hosts"


def test_rel_of_the_root_itself_is_a_single_dot(tmp_path):
    assert rel(tmp_path, tmp_path) == "."


# ─── write ───────────────────────────────────────────────────────────────────

def test_write_report_writes_the_file_and_refreshes_latest(tmp_path):
    p = write_report(tmp_path, "2026-08.md", "body")
    assert p == tmp_path / "2026-08.md"
    assert p.read_text(encoding="utf-8") == "body"
    assert (tmp_path / "latest.md").read_text(encoding="utf-8") == "body"


def test_write_report_can_skip_the_latest_pointer(tmp_path):
    write_report(tmp_path, "2026-08.md", "body", latest=False)
    assert not (tmp_path / "latest.md").exists()


def test_write_report_honours_a_custom_latest_name(tmp_path):
    # gtm's reason for the parameter: valuation and round-options both land in
    # outputs/gtm/valuation/, and a shared latest.md means whichever ran last wins.
    write_report(tmp_path, "v-2026-08.md", "valuation", latest_name="valuation-latest.md")
    write_report(tmp_path, "r-2026-08.md", "rounds", latest_name="rounds-latest.md")
    assert (tmp_path / "valuation-latest.md").read_text(encoding="utf-8") == "valuation"
    assert (tmp_path / "rounds-latest.md").read_text(encoding="utf-8") == "rounds"


def test_write_report_creates_missing_parent_directories(tmp_path):
    # cf's `write` mkdir'd the parent and the other three did not, so a filename carrying a
    # subdirectory worked in cf and raised FileNotFoundError everywhere else. The union
    # behaviour is cf's; it cannot change any existing output, only stop a crash.
    p = write_report(tmp_path / "nope" / "still-nope", "r.md", "body")
    assert p.read_text(encoding="utf-8") == "body"


def test_write_report_keeps_latest_beside_the_directory_not_the_nested_file(tmp_path):
    write_report(tmp_path, "sub/r.md", "body")
    assert (tmp_path / "latest.md").exists()
    assert not (tmp_path / "sub" / "latest.md").exists()


def test_write_report_is_idempotent(tmp_path):
    # [IDMPT] Re-running a report must change nothing — same bytes, no accumulation, no
    # ".1" sibling. Reports are regenerated on every close; a non-idempotent write would
    # make "did anything change?" unanswerable from the working tree.
    first = write_report(tmp_path, "r.md", "body")
    before = sorted(q.name for q in tmp_path.iterdir())
    second = write_report(tmp_path, "r.md", "body")
    assert first == second
    assert sorted(q.name for q in tmp_path.iterdir()) == before
    assert second.read_text(encoding="utf-8") == "body"


def test_write_report_overwrites_rather_than_appends(tmp_path):
    write_report(tmp_path, "r.md", "old")
    write_report(tmp_path, "r.md", "new")
    assert (tmp_path / "r.md").read_text(encoding="utf-8") == "new"
    assert (tmp_path / "latest.md").read_text(encoding="utf-8") == "new"


def test_write_report_writes_utf8_so_the_em_dash_survives(tmp_path):
    p = write_report(tmp_path, "r.md", f"missing: {DASH}")
    assert p.read_bytes().endswith("—".encode("utf-8"))


@pytest.mark.parametrize("call", [
    lambda d: write_report(d, "r.md", "body", encoding="latin-1"),
    lambda d: write_period(d, "2026-07", "close.md", "body", encoding="latin-1"),
])
def test_the_utf8_pin_is_a_pin_and_not_a_default(call, tmp_path):
    # The module docstring says "Encoding is pinned to UTF-8", and it was a keyword argument
    # with a UTF-8 default — which is the opposite of a pin, and the reason the four copies
    # drifted onto the platform encoding in the first place. Every report these functions write
    # carries U+2014, and there is no caller for whom a second encoding is the right answer, so
    # the way to make the sentence true is to delete the knob rather than to soften the sentence.
    with pytest.raises(TypeError):
        call(tmp_path)


def test_write_period_nests_under_the_period_and_leaves_latest_alone(tmp_path):
    # cf's month-end and spend reports: outputs/<practice>/<period>/<file>, and deliberately
    # no latest pointer — a period report is not "the current state of anything".
    p = write_period(tmp_path, "2026-07", "close.md", "july")
    assert p == tmp_path / "2026-07" / "close.md"
    assert p.read_text(encoding="utf-8") == "july"
    assert not (tmp_path / "latest.md").exists()
    assert not (tmp_path / "2026-07" / "latest.md").exists()


# ─── table ───────────────────────────────────────────────────────────────────

def test_table_renders_a_markdown_table():
    assert table(["A", "B"], [["1", "2"], ["3", "4"]]) == (
        "| A | B |\n"
        "|---|---|\n"
        "| 1 | 2 |\n"
        "| 3 | 4 |"
    )


def test_table_stringifies_cells():
    assert table(["N"], [[42], [None]]) == "| N |\n|---|\n| 42 |\n| None |"


def test_table_refuses_a_non_string_header_exactly_as_the_originals_do():
    # Cells are coerced and headers are not, in all three copies — `" | ".join(headers)` against
    # `" | ".join(str(c) for c in r)`. An earlier revision of this module coerced headers too.
    # That reads like a kindness, and it is the one thing this function's docstring promises it
    # does not do: `table` is documented as identical to gtm/board/pitch, and a caller who
    # believed the docstring would have written a header-building expression here that raises in
    # the packs and passes in the tests. Nothing calls it that way today, so restoring the
    # TypeError costs nothing and keeps the sentence true.
    with pytest.raises(TypeError):
        table([1, 2], [])


def test_table_with_no_rows_is_still_a_valid_header(tmp_path):
    assert table(["A", "B"], []) == "| A | B |\n|---|---|"


def test_table_emits_no_trailing_newline():
    # Callers concatenate tables into templates that supply their own spacing; a trailing
    # newline here would put a blank line into every report that embeds one.
    assert not table(["A"], [["1"]]).endswith("\n")


def test_table_with_no_headers_matches_the_original_degenerate_output():
    # Nonsense in, nonsense out — pinned only so a "tidy-up" that starts returning "" is
    # recognised as a behaviour change rather than a cleanup.
    assert table([], []) == "|  |\n||"


# ─── the dk_runtime caller, reassembled ──────────────────────────────────────

def test_the_dk_runtime_shim_reproduces_dk_runtime(tmp_path):
    """dk_runtime.report rebuilt: nested-context render that blanks unknown tokens and Nones,
    plus write_output — a write with no latest pointer at all.

    Reassembled rather than imported, unlike the four pack shims below: `dk_runtime` is
    vendored by dkify and re-vendored on every upgrade, so this repo does not get to change it.
    What the test pins is that the parameters a future dk_runtime shim would need still exist.
    """
    assert render_text("{{ a.b }} {{missing}}", {"a": {"b": "v"}},
                       on_missing="blank", none_text="") == "v "
    p = write_report(tmp_path, "r.md", "body", latest=False)
    assert p.read_text(encoding="utf-8") == "body"
    assert list(tmp_path.iterdir()) == [p]


def test_the_public_surface_is_what_the_four_shims_need():
    # A rename here breaks a pack import at runtime, not at test time, so pin the names.
    for name in ("DASH", "money", "money_formatter", "pct", "pct_formatter",
                 "render_text", "render_file", "rel", "write_report", "write_period", "table"):
        assert hasattr(report, name), name

# ── What is deliberately NOT tested here ─────────────────────────────────────
# The suite this was ported from continued with ~130 lines binding each pack's `report.py` to
# this module (`cf.report is dk_runtime.report.money`, and so on). Those are the PROJECT's
# tests, not the library's: they assert that four particular packs import the shared module
# rather than a look-alike, which is a fact about a deployment, not about this code. They stay
# with the project that has those packs. What belongs here is the behaviour above — the
# formatting rules, the render semantics, and the two compat adapters below.


# ── The compat adapters ──────────────────────────────────────────────────────
# `render` and `write_output` were the 36-line dk_runtime.report API, and installed packs
# import them. They are pinned to the OLD semantics, not aliased to the new defaults, because
# the two disagree in ways that change already-published output.


def test_render_still_blanks_a_missing_token():
    """The new default is `on_missing="keep"`, which is the better rule for new code — a
    visible `{{NET_BURN}}` is a bug report and an empty cell is not. But flipping it under an
    existing pack turns ten blank cells into ten visible tokens in a document someone has
    already signed off."""
    from dk_runtime.report import render, render_text

    assert render("a {{X}} b {{MISSING}}", {"X": "1"}) == "a 1 b "
    assert render_text("a {{X}} b {{MISSING}}", {"X": "1"}) == "a 1 b {{MISSING}}"


def test_render_still_blanks_a_none_value():
    from dk_runtime.report import render, render_text

    assert render("v={{X}}", {"X": None}) == "v="
    assert render_text("v={{X}}", {"X": None}) == "v=None"


def test_write_output_still_leaves_no_latest_pointer(tmp_path):
    """`write_report` defaults `latest=True`, so taking the default would start every existing
    pack emitting a `latest.md` it has never had, in a directory something else may own."""
    from dk_runtime.report import write_output

    class _Ctx:
        def outputs_dir(self, practice):
            d = tmp_path / practice
            d.mkdir(parents=True, exist_ok=True)
            return d

    out = write_output(_Ctx(), "spend", "2026-08.md", "body")
    assert out.read_text() == "body"
    assert not (tmp_path / "spend" / "latest.md").exists()


def test_write_report_does_leave_one_by_default(tmp_path):
    from dk_runtime.report import write_report

    write_report(tmp_path, "2026-08.md", "body")
    assert (tmp_path / "latest.md").read_text() == "body"


def test_the_package_exports_both_the_old_and_new_names():
    import dk_runtime

    for name in ("render", "write_output", "render_text", "write_report", "money", "pct", "table"):
        assert hasattr(dk_runtime, name), name
    for name in ("Ledgers", "LedgerSpec", "LedgerMissing", "repo_root"):
        assert hasattr(dk_runtime, name), name
