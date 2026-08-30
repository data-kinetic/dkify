"""[IDMPT][NOSWL] One report-formatting module for every pack in a project.

Four packs shipped a `report.py` — cf, gtm, board, pitch — and three of them are the same file
(board vs pitch 96.6%). The fourth, cf, disagrees on almost every default. That is not a tidiness
problem; it is a correctness one. `money` alone had two rounding rules, two ideas about what an
empty cell means, and two answers for a value that is not a number, and nothing recorded which
was deliberate. A figure formatted by the wrong copy is still a published figure.

So this module is a *superset*, not a merge. Where the copies disagreed, the disagreement is a
parameter with a default, and the comment beside it names which pack the default reproduces:

    money       cf: `$1,234.57`, cents, and a hard failure on anything that is not a number.
                gtm/board/pitch: `$1,235`, whole dollars, `""` treated as missing, and any
                non-number passed through so "TBD" reaches the table intact.
    pct         gtm/board/pitch only; cf has no percent formatter.
    render      cf leaves an unresolved `{{TOKEN}}` in the output and writes `None` for a None
                value; dk_runtime blanks both. cf's is the default because a visible token is a
                bug report and an empty cell is not — the same distinction that made
                `cf fullaudit` render ten figures as nothing and call it a success.
    write       gtm/board/pitch can rename the `latest` pointer so two report families can
                share a practice directory; cf always writes `latest.md`.

Two behaviours are deliberately *not* preserved, because preserving them would carry a defect
across the extraction. Both are called out at the site and neither changes any current output:

  * cf rendered by looping `str.replace` over the mapping, so a substituted value that itself
    contained a token got expanded or not depending on dict insertion order. The single-pass
    regex here never re-enters a substitution.
  * every copy read and wrote with the platform default encoding while emitting U+2014 em-dashes.
    Encoding is pinned to UTF-8.

Path resolution stays out of this module on purpose. Each pack resolves its own practice
directory (`cf.config.practice_dir`, `gtm._ctx.outputs_dir`, …) and hands the resulting `Path`
in, so nothing here has to know how a pack is laid out — which is what let the four copies
diverge in the first place.

Lives in `.dk/shared/`, not `.dk/runtime-base/`: runtime-base is vendored by dkify and deleted
on every `dkify pack add` / `dkify upgrade`, which would take this file with it and leave no
diff explaining why the reports broke.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

#: U+2014 EM DASH — the agreed rendering of a missing figure. Not a hyphen: the ledger lint
#: regexes and the pack tests match on this exact codepoint.
DASH = "—"

_TOKEN_SPACED = re.compile(r"\{\{\s*([A-Za-z0-9_.]+)\s*\}\}")
_TOKEN_TIGHT = re.compile(r"\{\{([A-Za-z0-9_.]+)\}\}")

_ON_MISSING = ("keep", "blank", "raise")


# ─── money ───────────────────────────────────────────────────────────────────

def money(x: Any, *, decimals: int = 2, dash: str = DASH, lenient: bool = False) -> str:
    """Format a currency figure.

    `decimals` is the whole disagreement between cf (2, accounting output where the cents are
    reconciled against the bank) and gtm/board/pitch (0, narrative decks where cents are noise).
    The default is cf's because cf is the pack that has to tie to a statement.

    `lenient` is the other three packs' tolerance for ledger cells that are not numbers. Off,
    a non-number raises out of the format spec — cf only ever passes floats from SQL, and a
    stray "n/a" silently becoming a string in a board packet is worse than a traceback. On,
    `""` reads as missing and anything that is not `int`/`float` is passed through unformatted,
    which is how "TBD" and "confidential" reach a pitch table without a dollar sign glued on.

    Note that `lenient` keys off `isinstance(x, (int, float))` exactly as the originals did, so
    a `Decimal` is stringified rather than formatted. Kept, not fixed: widening it here would
    change gtm output the moment any figure arrived as a Decimal.
    """
    if x is None:
        return dash
    if lenient:
        if x == "":
            return dash
        if not isinstance(x, (int, float)):
            return str(x)
    # Minus lands inside the dollar sign — "$-5.00", not "-$5.00". That is what every copy has
    # emitted since the first close, so it is what the reconciled packets say.
    return f"${x:,.{decimals}f}"


def money_formatter(*, decimals: int = 2, dash: str = DASH,
                    lenient: bool = False) -> Callable[[Any], str]:
    """Bind `money`'s options into a one-argument callable.

    This is what lets a pack keep its call sites untouched: gtm's `report.py` becomes
    `money = money_formatter(decimals=0, lenient=True)` and every `money(v)` in the pack goes
    on meaning exactly what it meant before.
    """
    def _money(x: Any) -> str:
        return money(x, decimals=decimals, dash=dash, lenient=lenient)

    return _money


# ─── percent ─────────────────────────────────────────────────────────────────

def pct(x: Any, *, digits: int = 1, dash: str = DASH, scale: float = 100) -> str:
    """Format a fraction as a percentage. `pct(0.317) -> '31.7%'`.

    All three copies that have this function are identical, so `digits=1` is not a choice
    between packs — it is their shared behaviour, exposed because a basis-point figure needs 2.

    Unlike `money`, this does not guard `x == ""`: the originals did not, so an unfilled ledger
    cell dashes in a money column and raises in the percent column beside it. That inconsistency
    is inherited on purpose. Smoothing it would start rendering a dash where a run used to fail,
    which is a change to what the packs report, not a cleanup.
    """
    return dash if x is None else f"{x * scale:.{digits}f}%"


def pct_formatter(*, digits: int = 1, dash: str = DASH,
                  scale: float = 100) -> Callable[[Any], str]:
    """Bind `pct`'s options into a one-argument callable. See `money_formatter`."""
    def _pct(x: Any) -> str:
        return pct(x, digits=digits, dash=dash, scale=scale)

    return _pct


# ─── template rendering ──────────────────────────────────────────────────────

def _lookup(mapping: Mapping[str, Any], path: str) -> tuple[bool, Any]:
    """Resolve `path` against `mapping`, returning (found, value).

    A flat key wins over a dotted walk. cf mappings are flat `ALL_CAPS` keys and dk_runtime
    contexts are nested; checking the literal key first means a flat key that happens to contain
    a dot is never re-read as a path into somewhere it does not live.
    """
    if path in mapping:
        return True, mapping[path]
    cur: Any = mapping
    for part in path.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def render_text(template_text: str, mapping: Mapping[str, Any], *,
                on_missing: str = "keep", none_text: str = "None",
                allow_spaces: bool = True) -> str:
    """Substitute `{{TOKEN}}` / `{{ a.b }}` placeholders from `mapping`.

    `on_missing` is the cf / dk_runtime disagreement:

      "keep"  — leave the token in the output (cf, and the default). An unreplaced
                `{{NET_BURN}}` in a board packet tells a reviewer the pipeline broke.
      "blank" — replace with "" (dk_runtime). The packet then looks finished and is not.
      "raise" — refuse to render at all; for callers that would rather fail the run.

    `none_text` is the same argument one level down: cf's `str(val)` writes the literal "None"
    for a None value, dk_runtime writes "". "None" is the default for the same reason — it is
    ugly, and being ugly is the point.

    `allow_spaces` is the one deliberate widening. cf matched the literal `"{{KEY}}"` only, so
    `{{ KEY }}` fell through into the output unreplaced; dk_runtime's regex accepted both. No
    template under `.dk/packs/cf/templates/` uses a spaced token today, so cf's output does not move —
    and `allow_spaces=False` restores the literal match if one ever comes to depend on it.

    Substitution is a single pass. cf looped `str.replace` over the mapping, which meant a
    substituted value containing another token was expanded or not depending on dict insertion
    order; a rendered table cell holding `{{TOTAL}}` resolved on one run and not the next.
    """
    if on_missing not in _ON_MISSING:
        raise ValueError(f"on_missing must be one of {_ON_MISSING}, got {on_missing!r}")

    pattern = _TOKEN_SPACED if allow_spaces else _TOKEN_TIGHT

    def substitute(m: re.Match[str]) -> str:
        path = m.group(1)
        found, value = _lookup(mapping, path)
        if not found:
            if on_missing == "raise":
                raise KeyError(f"template token {path!r} has no value in the mapping")
            return m.group(0) if on_missing == "keep" else ""
        return none_text if value is None else str(value)

    return pattern.sub(substitute, template_text)


def render_file(template_path: Path | str, mapping: Mapping[str, Any], *,
                on_missing: str = "keep", none_text: str = "None",
                allow_spaces: bool = True) -> str:
    """`render_text` against a template read from disk.

    cf calls this with `<pack root>/templates/<name>`; resolving that directory is the pack's
    job, not this module's. Read as UTF-8 explicitly — the templates carry em-dashes, and the
    platform default encoding is a latent crash on any machine whose locale is not UTF-8.
    """
    text = Path(template_path).read_text(encoding="utf-8")
    return render_text(text, mapping, on_missing=on_missing, none_text=none_text,
                       allow_spaces=allow_spaces)


# ─── paths ───────────────────────────────────────────────────────────────────

def rel(path: Path | str, root: Path | str) -> str:
    """Repo-root-relative path string for printing. Identical in all four copies.

    A path outside `root` is returned absolute rather than raising or climbing out with `..`:
    the caller is printing a location for a human, and a wrong-but-short path is worse than a
    long one.
    """
    p = Path(path)
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


# ─── writing ─────────────────────────────────────────────────────────────────

def write_report(out_dir: Path | str, filename: str, content: str, *,
                 latest: bool = True, latest_name: str = "latest.md") -> Path:
    """Write `<out_dir>/<filename>` and refresh the `latest` pointer beside it.

    [IDMPT] Whole-file overwrite, never append: regenerating a report must leave the working
    tree byte-identical, or "did anything change?" stops being answerable from `git status`.

    There is no `encoding` argument. Every report these functions write carries U+2014, the
    module docstring calls the encoding pinned, and a keyword argument with a UTF-8 default is
    not a pin — it is the same default the four copies had before one of them ran on a machine
    whose locale was not UTF-8. A knob nobody needs is a knob that eventually gets turned.

    `latest_name` is gtm/board/pitch's addition — valuation and round-options both land in
    `outputs/gtm/valuation/`, and one shared `latest.md` means whichever ran last wins. cf never
    needed it, and the default keeps cf's fixed `latest.md`.

    The parent directory is created (cf's behaviour; the other three assumed their `outputs_dir`
    had already done it, so a `filename` carrying a subdirectory worked in cf and raised
    `FileNotFoundError` everywhere else). The `latest` pointer stays in `out_dir` even when
    `filename` nests, because it points at the practice, not at the file.
    """
    d = Path(out_dir)
    path = d / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if latest:
        (d / latest_name).write_text(content, encoding="utf-8")
    return path


def write_period(out_dir: Path | str, period: str, filename: str, content: str) -> Path:
    """Write `<out_dir>/<period>/<filename>` — cf's month-end and spend reports.

    No `latest` pointer, deliberately: a period report is a record of one closed month, not the
    current state of anything, and pointing `latest.md` at it would make a re-run of an old
    period look like the newest close.
    """
    return write_report(Path(out_dir) / period, filename, content, latest=False)


# ─── tables ──────────────────────────────────────────────────────────────────

def table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    """Render a Markdown table. Identical in gtm, board and pitch; cf has no equivalent.

    Cells are coerced and headers are not, which is the asymmetry all three copies have —
    `" | ".join(headers)` beside `" | ".join(str(c) for c in r)` — so `table([1, 2], [])` raises
    `TypeError` here exactly as it does in the packs. An earlier revision of this function
    wrapped the headers in `str()` too. That reads like a kindness, and it was the only silent
    divergence in the module: the two behaviours this extraction does not preserve are named in
    the module docstring and at their sites, and a third one hidden inside the function whose
    docstring says "identical" is how a reader stops trusting the other two.

    No trailing newline — callers concatenate these into templates that supply their own
    spacing, and a newline here would put a blank line into every report that embeds one.
    """
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


# ── Backward compatibility ───────────────────────────────────────────────────
# `render` and `write_output` are the API the 36-line dk_runtime.report shipped, and installed
# packs import them. They are kept as adapters PINNED TO THE OLD SEMANTICS, not aliases to the
# new defaults, because the two disagree in ways that change published output:
#
#   render      old: a missing token becomes "" and a None value becomes "". The new default is
#               `on_missing="keep"` (cf's), which leaves `{{NET_BURN}}` visible. Visible is the
#               better default for new code — a token in a board packet is a bug report, an
#               empty cell is not — but flipping it under an existing pack would turn ten blank
#               cells into ten visible tokens in a document someone already signed off.
#   write_output old: writes the file and nothing else. `write_report` defaults `latest=True`,
#               so taking the default would start every existing pack emitting a `latest.md`
#               it has never had, in a directory something else may already own.
#
# New code should call `render_text` / `write_report` directly and choose deliberately.

def render(template_text: str, context) -> str:
    """Deprecated: use `render_text`. Pinned to the old blank-on-missing behaviour."""
    return render_text(template_text, context, on_missing="blank", none_text="")


def write_output(ctx, practice: str, filename: str, content: str) -> Path:
    """Deprecated: use `write_report`. Pinned to the old no-`latest.md` behaviour."""
    return write_report(ctx.outputs_dir(practice), filename, content, latest=False)
