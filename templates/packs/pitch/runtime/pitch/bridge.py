"""bridge.py — the ONLY read of upstream truth, through the shared ledger reader.

Reads the gtm canonical ledger feed (`facts.json`, emitted by `/gtm.validate`) and exposes it to
every builder. No builder recomputes a number or imports the gtm package — they all go through here, so
the pitch outputs can only ever carry figures that gtm already reconciled. Reading one committed,
version-stamped JSON artifact (vs a cross-venv import or markdown parsing) is the honest, robust feed.

The JSON plumbing underneath used to live here, and it was wrong in a way only visible from
outside the pack: the staleness guard parsed the `generated` stamp with `date.fromisoformat`
inside `except ValueError: pass`, so once `gtm validate` started emitting a full timestamp
(`2026-08-09T17:18:14`) the guard raised on every run and swallowed its own failure. Other packs
had each written the same reader and broken it differently. That reader now lives once, in
`dk_runtime.facts`, and this module is the pitch-shaped face of it: it names the feed, the
command that produces it, and the document that cannot be rendered without it, and it keeps the
accessor names the rest of the pack already calls.

(`dk_runtime.facts` is the READER for the machine-readable `facts.json`. `dk_runtime.verify.
facts_ledger_md` is the WRITER for the human `FACTS.md`. Two related artefacts, two modules;
do not reach for the second one here.)

**`series` and `tbl` raise.** They used to answer `[]` and `None` for a section the ledger did
not carry, and the call sites compounded it — `deck.py` and `docs.py` write `b.tbl(...) or []` at
a dozen places between them. Meanwhile `gtm validate` emitted `"series": {}, "tables": {}`,
hardcoded, from the day its JSON emitter was added. The two halves met in the middle: the deck
rendered a growth chart with no ramp, a ladder with no scenarios, a financing appendix with no
options and a use-of-funds chart with no bars — and `pitch validate` reported GATE PASSED,
because it reconciles the money literals in the outputs and an empty chart contains none.

So these lookups now follow the same rule as `fig()`: a section the feed does not carry is a
hole in the feed, and a hole raises. A figure and a table are the same kind of claim about
upstream truth, and there is no defensible reason one fails loudly while the other returns a
shape that renders as a blank. `has_series()` / `has_table()` are the sanctioned way to ask
about a section that is genuinely optional, and they stay total. The `or []` at the existing
call sites is now dead — the raise happens before the `or` is reached — and converting those
sites to `has_*()` guards belongs to whoever owns `deck.py` / `docs.py`; until then a builder
whose section is missing refuses to render rather than rendering a hole.

`confidence`, `entity` and `generated` keep their pack defaults ('—', '', ''). None of them is a
swallowed exception: `confidence` and `generated` ask an explicit question, and `entity` catches
`LedgerKeyMissing` — the single error meaning "this ledger names nobody" — so a missing or
damaged feed still propagates. See the notes on those functions.

Absence is also reported, not only raised: `warnings()` names every builder-read section the
feed lacks, so `pitch validate` and `pitch facts` show the real state of the feed in one pass
instead of dying on whichever section a builder happened to reach first. Two registries, not
one: `REQUIRED_TABLES` is what gtm always produces, so its absence is an unfinished write;
`CONDITIONAL_TABLES` is what gtm produces only when its model carries it, so its absence is a
statement about that model and the remedy is upstream config, not a re-run. Listing all of them
as required told the reader to fix a feed that was doing exactly what it should.

That split reaches the ACCESSORS too, through `_section_note`. It was applied to `warnings()`
alone at first, which left it out of the raise that actually stops the render — and the raise is
what a user meets first, because deck and docs die on the read with or without the gate. Both
doors now quote one registry.

The one contract that moves: `figval` answers None for a figure record that omits `value`
altogether, where it used to raise a bare `KeyError`. `gtm validate` writes an explicit
`"value": null` on its display-only figures (`raise_range_display`, `entity`), so nothing this
pack reads changes — but "the ledger has no number for this" and "the ledger has never heard of
this" are different facts, and only the second one is an error. An unknown key still raises.
"""
from __future__ import annotations

from dk_runtime.facts import (
    DEFAULT_MAX_AGE_DAYS,
    Ledger,
    LedgerError,
    LedgerKeyMissing,
    LedgerSpec,
    cache_clear,
)

from ._ctx import config, resolve

#: The pack's historical exception name. Every shared ledger failure — missing file, truncated
#: JSON, unknown figure — derives from `LedgerError`, so callers that already wrote
#: `except BridgeError` (notably `validate.gate`, which turns a bad feed into a BLOCK line)
#: keep catching every one of them, including the truncated-file case that used to escape as a
#: bare `json.JSONDecodeError`.
BridgeError = LedgerError

_REMEDY = ("run `/gtm.validate` (or `.dk/.venv/bin/python -m gtm validate`) to emit facts.json")

#: The series and tables this pack's builders read WITHOUT guarding, each paired with what stops
#: rendering when the feed omits it — a warning that names only the key tells a reader which
#: string is missing, not which slide. Hand-declared so the "what breaks" note can exist;
#: `tests/test_bridge.py` reads the names back out of `deck.py` / `docs.py` and fails if these
#: registries and the builders disagree, because a section nobody checks for is the
#: silent-empty-render hole reopening under another name.
#:
#: REQUIRED means gtm always produces it — each is built from a config block `gtm validate`
#: cannot run without — so a feed that lacks one is an unfinished write and re-emitting is the
#: fix.
REQUIRED_SERIES = {
    "ramp": "the quarterly ARR chart and the 'ARR today' cover stat",
}
REQUIRED_TABLES = {
    "scenarios": "the scenario ladder and the Base-case growth figures",
    "round_options": "the ask slide and appendix A, every financing option",
    "use_of_funds": "the use-of-funds bars",
    "unit_econ": "the NRR line on unit economics",
    "founder_pct_pre": "founder ownership before the round",
}

#: Tables `gtm.validate.canonical_tables()` emits only when the model carries them — mirroring
#: its own `CONDITIONAL_TABLES` declaration, which the gtm suite checks this list against. Their
#: absence is a statement about the upstream model, not a hole in the feed, so each names the
#: remedy that actually applies.
#:
#: All three sat in REQUIRED_TABLES, next to a warning that said "run `/gtm.validate`" — a
#: command that would emit the identical feed again. `target_universe` is the sharp case:
#: `gtm.validate._check_inputs` REFUSES to write the ledger when
#: `sources.customer_intelligence` is enabled and the universe cannot be read, so the section
#: can only be missing when that source is DISABLED upstream. Demanding it back is demanding
#: something the producer has stated this model does not have.
#:
#: The accessors still RAISE on read for these, exactly as for the required ones — `tbl()`
#: returning a renderable blank is the defect this pack removed. `has_table()` is the guard, and
#: converting `deck.py` / `docs.py`'s `b.tbl(...) or {}` call sites to use it belongs to whoever
#: owns those files; until then a deck whose model carries no universe refuses to render rather
#: than rendering a slide about an empty one. What DOES change with this list is what that raise
#: SAYS: `_read_section` re-states the miss in these terms, so the reader meets the applicable
#: remedy at the read as well as at the gate (see `_section_note`).
CONDITIONAL_TABLES = {
    "hires": (
        "the funded roles on the team slide",
        "gtm builds it from `use_of_funds.hires` in the gtm pack's config.yaml and omits the "
        "section when that key is absent, i.e. the plan names no funded roles. Name them "
        "upstream, or stop rendering the funded-roles list."),
    "market": (
        "the TAM paragraph in the exec summary and teaser",
        "gtm derives it from the `market:` block in the gtm pack's config.yaml and omits the "
        "section when that block is absent — re-emitting the feed cannot conjure it. Add the "
        "block upstream, or stop rendering the TAM paragraph."),
    "target_universe": (
        "the target universe on the why-now and go-to-market slides",
        "gtm omits it only when `sources.customer_intelligence` is disabled in the gtm pack's "
        "config.yaml — with that source enabled and the universe unreadable, gtm refuses to "
        "write the ledger at all rather than publishing one without it. So this feed is stating "
        "that the upstream model does not use a target universe. Materialise it with "
        "`/gtm.targets` and enable the source upstream, or stop rendering the slides that need "
        "it."),
}


#: The series counterpart of `CONDITIONAL_TABLES`, empty today: the only series any builder
#: reads is `ramp`, which gtm derives from the forecast engine it cannot run without. Declared
#: anyway so series and tables go through one rule — the previous split lived only in the table
#: half, which is how the accessors came to be left out of it entirely.
CONDITIONAL_SERIES: dict[str, tuple[str, str]] = {}

#: {kind: (required, conditional)} — the single place the split is written down. `kind` is the
#: singular noun the shared reader uses (`series` / `table`), so it also spells the guard name:
#: `has_series` / `has_table`.
_REGISTRIES = {"series": (REQUIRED_SERIES, CONDITIONAL_SERIES),
               "table": (REQUIRED_TABLES, CONDITIONAL_TABLES)}


def _section_note(kind: str, name: str) -> tuple[str, str] | None:
    """(what the section feeds, the remedy that applies), or None for a name this pack never reads.

    The one decision point for the REQUIRED/CONDITIONAL split, because it has to be made in two
    places that must not disagree: `missing_sections()`, which the gate prints, and
    `_read_section`, which is what actually stops a render. The split was applied only to the
    first, so a builder reading a legitimately-absent `target_universe` still got
    `dk_runtime.facts`'s generic "Re-emit the ledger, or use `has_table(...)`" — the same
    misdirection the split exists to remove, on the path a user hits FIRST, since `deck.py` /
    `docs.py` die at the read whether or not the gate ever ran.
    """
    required, conditional = _REGISTRIES[kind]
    if name in required:
        return required[name], _REMEDY
    if name in conditional:
        return conditional[name]
    return None


def _ledger() -> Ledger:
    """The gtm feed, described fresh on every call.

    Built per call rather than cached: `dk_runtime.facts` already caches the parse by path, and
    `Ledger.data` re-checks existence on every access, so a feed deleted after the first read
    starts failing instead of being served from memory. Constructing the spec here also means a
    test that repoints `resolve` is honoured without a separate reset.
    """
    cfg = config()["bridge"]
    return Ledger(LedgerSpec(
        name="gtm facts",
        path=resolve(cfg["gtm_facts"]),
        remedy=_REMEDY,
        report="the pitch deck and its supporting fundraise documents",
        max_age_days=cfg.get("max_age_days", DEFAULT_MAX_AGE_DAYS)))


def load() -> dict:
    """The whole ledger envelope, as the dict `__main__` and `validate` already index into."""
    return _ledger().data


#: `bridge.load.cache_clear()` is what the pack and its tests call to drop the parsed feed.
#: It stayed a `load` attribute through the move so no caller had to learn a new name for it.
load.cache_clear = cache_clear


def warnings() -> list[str]:
    """Non-fatal feed checks surfaced by the gate: a stale ledger, and a feed missing sections.

    Every branch that cannot establish the feed's age says so out loud, including a stamp that
    will not parse and one dated in the future — a guard that quietly stops guarding is worse
    than no guard, because downstream reads its silence as "the feed is fresh".

    The missing-section lines are the same principle applied to content rather than age.
    `pitch validate` and `pitch facts` both print this list, and while `gtm validate` emitted
    `"series": {}, "tables": {}` both of them printed nothing — the only way to discover the
    deck had no data in it was to open the deck.
    """
    return _ledger().warnings() + [
        f"the gtm feed carries no {m}" for m in missing_sections()]


def missing_sections() -> list[str]:
    """Builder-read series/tables the feed omits — each named with what it feeds, and with the
    remedy that would actually restore it.

    Reported as a list rather than raised so the gate shows the whole hole at once. The
    accessors still raise on read, so nothing renders from a section that is not there.

    Every line used to end in `_REMEDY`, which is right only for the sections gtm always
    produces. For a `CONDITIONAL_TABLES` section the feed is not unfinished — the upstream model
    does not carry it — and "run `/gtm.validate`" sends the reader to the command that produced
    this very feed. A remedy that cannot work is worse than none: it reads as a diagnosis.

    Both the wording and the split come from `_section_note`, the same source `_read_section`
    quotes, so the gate and the raise cannot tell a reader two different things.
    """
    led = _ledger()
    carried = {"series": led.has_series, "table": led.has_table}
    out: list[str] = []
    for kind, (required, conditional) in _REGISTRIES.items():
        for name in (*required, *conditional):
            if carried[kind](name):
                continue
            why, remedy = _section_note(kind, name)
            out.append(f"{kind} `{name}` — {why}; {remedy}")
    return out


# ── Figure accessors (every number a builder renders comes from one of these) ──
def fig(key: str) -> str:
    """The ledger's formatted display string (e.g. '$5,000,000')."""
    return _ledger().display(key)


def figval(key: str):
    """The raw numeric value, legitimately None on the ledger's display-only figures."""
    return _ledger().value(key)


def confidence(key: str) -> str:
    """The provenance tag. An em-dash only when the ledger carries the figure but no tag —
    an unknown figure still raises, because that is a hole in the feed, not a missing label.

    Read off the record rather than through `Ledger.confidence()`, so an explicitly empty tag
    stays empty. `or "—"` collapsed a tag the producer emitted and cleared into the same em-dash
    it uses for a tag the producer never wrote, and those are different defects upstream — only
    the second is what the em-dash claims.
    """
    return _ledger().figure(key).get("confidence", "—")


def has(key: str) -> bool:
    return _ledger().has(key)


def entity() -> str:
    """The raise entity the ledger names, or '' when it names none.

    `Ledger.entity()` raises on a ledger that names nobody, which is the better rule — a deck
    built from a feed for the wrong entity, or for no entity, should not render. The empty
    string stays because five call sites interpolate this straight into text and not one of
    them guards: the deck's cover (`deck.py`), the docs front-matter (`docs.py`), `pitch facts`,
    and two inside `pitch/validate.py` — the BLOCK line and the FACTS.md echo. The two in
    `validate.py` are the reason it cannot simply be flipped: they sit AFTER the gate's one
    `try` (which wraps `bridge.load()` only), so raising here would turn a reported finding into
    a traceback out of the gate.

    It used to be produced by testing `data["entity"]`, the top-level envelope key, and that
    read less of the ledger than the ledger writes. `Ledger.entity()` falls back to the `entity`
    FIGURE's `display` — which `gtm validate` emits — so a feed naming its entity only that way
    answered '', and `validate.gate` printed `raise entity must be , not the product brand X`:
    a BLOCK that names no entity at all and points the reader at nothing.

    Catching is narrowed to `LedgerKeyMissing`, the one error that means "this ledger names
    nobody". `LedgerMissing` / `LedgerMalformed` keep propagating, so an absent or damaged feed
    still fails loudly instead of quietly reading as an unnamed one.
    """
    try:
        return _ledger().entity()
    except LedgerKeyMissing:
        return ""


def _read_section(kind: str, name: str):
    """One section, with a miss re-stated in this pack's terms.

    `dk_runtime.facts` raises a generic `LedgerKeyMissing` — "Re-emit the ledger, or use
    `has_table(...)`" — which is right for a section gtm always produces and actively wrong for
    one gtm produces only when its model carries it. This is the FIRST place a reader meets an
    absent section (deck and docs die on the read; the gate is a separate command), so it gets
    the same REQUIRED/CONDITIONAL answer `missing_sections()` gives, from the same registry.

    A name in neither registry is not a section this pack has anything to say about, so the
    shared message stands rather than being dressed up in an invented remedy.
    """
    led = _ledger()
    try:
        return led.series(name) if kind == "series" else led.table(name)
    except LedgerKeyMissing as exc:
        note = _section_note(kind, name)
        if note is None:
            raise
        why, remedy = note
        raise LedgerKeyMissing(
            f"{kind} `{name}` is not in the gtm facts ledger — it feeds {why}. "
            f"{remedy.rstrip('.')}. Guard the read with `has_{kind}({name!r})` if this builder "
            f"can render without it; do not render a blank, which reads as a fact about the "
            f"business rather than a fact about this feed.") from exc


def series(name: str) -> list:
    """A published curve (e.g. the quarterly ARR `ramp`). Raises for a name the feed omits.

    It used to answer `[]`, which `deck.build_spec` charts as a line with no points. Ask with
    `has_series()` when a series is genuinely optional.
    """
    return _read_section("series", name)


def tbl(name: str) -> object:
    """A published table or scalar section. Raises for a name the feed omits.

    It used to answer `None`, which every `b.tbl(...) or []` call site turns into a table with
    no rows. Ask with `has_table()` when a section is genuinely optional.
    """
    return _read_section("table", name)


def has_series(name: str) -> bool:
    return _ledger().has_series(name)


def has_table(name: str) -> bool:
    return _ledger().has_table(name)


def generated() -> str:
    """The stamp a report prints. '' rather than None when there is nothing readable, because
    every caller interpolates this straight into markdown."""
    return _ledger().generated() or ""
