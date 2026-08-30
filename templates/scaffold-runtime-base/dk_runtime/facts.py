"""[NOSWL][TYPED] Reading the JSON facts ledgers packs publish to each other.

NAMED `facts`, NOT `facts_ledger`, on purpose: `dk_runtime.verify.facts_ledger_md` already
means the rendered *markdown* ledger a pack commits for humans. This module is the READER for
the machine-readable `facts.json` envelope. Two names one letter apart, for a writer and a
reader of related-but-different artefacts, is a coin-flip every time someone imports one.

Every pack that renders numbers reads the same shape of file: a JSON envelope emitted by an
upstream harness (`.dk/packs/gtm/facts.json` from `gtm validate`, `.dk/packs/board/facts.json` from
`board facts`), holding a `generated` stamp and a table of reconciled figures. Three packs each
wrote their own reader for it, and each one had a different way of turning "the feed is not
there" into something that renders:

  • `.dk/packs/cf/runtime/cf/fullaudit.py` returned `{}` when the ledger file was absent, so
    FINANCIAL-AUDIT.md rendered `[verify]` in ten places and reported success. `[verify]` reads
    as "someone should check this number"; what it meant was "this harness never produced it".
  • `.dk/packs/pitch/runtime/pitch/bridge.py` parsed the `generated` stamp with `date.fromisoformat`
    inside `except ValueError: pass`. When `gtm validate` began emitting a full ISO timestamp
    (`2026-08-09T17:18:14`) instead of a bare date, the staleness guard raised on every single
    run and the guard swallowed its own failure. It never warned that it could not check —
    and no warning is exactly what every caller downstream reads as "the feed is fresh".
  • `.dk/packs/board/runtime/board/bridge.py` returned `{"figures": {}}` for a missing ledger and an
    em-dash for a missing key, and had no staleness check at all despite a docstring claiming
    to mirror the pitch bridge. An em-dash is worse than `[verify]`: it reads as "not
    applicable" rather than "never produced".

So the rules this module exists to hold, once:

  1. A ledger that is absent, unreadable, not a JSON object, or carrying no `figures` section
     raises. There is no code path that answers an empty ledger — a caller cannot tell an empty
     ledger from a fresh one. `{}` is the case that had to be spelled out: the envelope check
     once rejected only a section that was PRESENT and wrongly typed, so a sectionless file
     parsed, every accessor politely answered "no", and cf read ten `[verify]` markers off it.
     An explicitly empty `figures: {}` is the one thing that does load — that is a producer
     saying "no figures", which the board ledger legitimately does when it contributes only
     series and tables, and it is a different claim from a producer that never wrote the
     section at all.
  2. A figure/series/table the ledger does not carry raises, naming the key. No default, no
     placeholder. `has()` / `has_series()` / `has_table()` are the sanctioned way to ask about
     something genuinely optional, and they stay total.
  3. The staleness check parses both stamp forms the producers actually emit, and an absent or
     unparseable stamp WARNS. A guard that stops guarding must say so out loud.
  4. Multi-ledger lookup with precedence is a first-class feature (the board reads its own
     ledger first, then gtm), not a per-pack hack — and every ledger in the chain must load,
     even when an earlier one already answered, so a missing feed cannot hide behind a hit.

Envelope:

    {"generated": "2026-08-09T17:18:14" | "2026-06-28",
     "entity":    "Example Corp",
     "figures":   {key: {label, value, display, source, confidence}},   # required, may be {}
     "series":    {name: [...]},                                        # optional
     "tables":    {name: [...] | {...}}}                                # optional

`value` is legitimately absent on display-only figures (`raise_range_display`, `cash_out_date`);
that is why `value()` answers `None` for a key the ledger carries and RAISES for one it does
not — the two are different facts and must not share a return value.

Usage — one ledger:

    led = load(path, name="gtm facts", remedy="run `gtm validate`",
               report="the pitch deck", max_age_days=7)
    led.display("post_money_usd")     # '$77,000,000'
    led.warnings()                    # [] when fresh, a sentence when not

Usage — a precedence chain (first spec wins on a key collision):

    feeds = Ledgers(
        LedgerSpec("board facts", board_path, remedy="run `board facts`",
                   report="the board pack", max_age_days=30),
        LedgerSpec("gtm facts", gtm_path, remedy="run `gtm validate`",
                   report="the board pack", max_age_days=30))
    feeds.display("post_money_usd")           # board's restatement, else gtm's
    feeds.ledger("gtm facts").table("scenarios")   # scoped to one feed
"""
from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

#: The provenance tags a figure may carry. Packs qualify them ("MODELED (illustrative)"), so
#: this is documentation for readers and writers, not a validated enum — rejecting a tag here
#: would fail a report over a parenthetical.
CONFIDENCE_LEVELS = ("CONFIRMED", "DERIVED", "MODELED", "ASSUMPTION")

#: Conservative default: a week is one working cycle. Packs on a monthly cadence pass their own.
DEFAULT_MAX_AGE_DAYS = 7

#: `figures` is the section every producer emits and every consumer reads, so an envelope
#: without it is an unfinished write rather than a ledger with nothing to say. `series` and
#: `tables` are genuinely optional — cf never reads either.
_REQUIRED_SECTION = "figures"
_SECTIONS = (_REQUIRED_SECTION, "series", "tables")


class LedgerError(RuntimeError):
    """Base for every failure this module reports, so a caller can catch one type."""


class LedgerMissing(LedgerError):
    """The ledger file is not there.

    Raised in place of the empty ledger that cf, pitch and board each returned. The message
    names the path, the command that produces it, and the report that cannot be rendered
    without it — those three together are what turns a stack trace into a fix.
    """


class LedgerMalformed(LedgerError):
    """The ledger exists but cannot be read as a JSON object with the expected sections.

    `cf.fullaudit._facts` did `data.get("figures", {}) if isinstance(data, dict) else {}` —
    a truncated or half-written file therefore produced the same silent empty result as a
    missing one.

    Covers the whole "there is something at that path and it is not a ledger" family: bytes
    that will not read, JSON that will not parse, a top level that is not an object, a section
    of the wrong shape, and an envelope with no `figures` section. Distinct from `LedgerMissing`
    because the remedies differ — running the producer again fixes an absent feed and does
    nothing at all for a directory sitting where the file should be.
    """


class LedgerKeyMissing(LedgerError, KeyError):
    """A figure / series / table the ledger does not carry.

    Inherits `KeyError` as well as `LedgerError` because that is what a lookup miss is, and
    callers already write `except KeyError`. `KeyError.__str__` reprs its argument, which turns
    a sentence into a quoted blob, so `__str__` is restored to the plain message.
    """

    def __str__(self) -> str:
        return self.args[0] if self.args else ""


# ── Reading the file ─────────────────────────────────────────────────────────
@lru_cache(maxsize=None)
def _read(path_str: str) -> dict:
    """Parse one ledger, or raise `LedgerMalformed` naming what is wrong with it.

    Cached by path: a report reads the same feed from a dozen builders. Existence is checked by
    the caller on every load, NOT here, so a cached ledger whose file has since been deleted
    still fails loudly.

    Every step from the read to the sections is inside the one exception type, and every step
    that is not is a hole a caller falls through — the checks below are each a way a feed has
    actually reached a report as `{}`.
    """
    try:
        text = Path(path_str).read_text()
    except (OSError, UnicodeDecodeError) as e:
        # The caller's `exists()` already passed, so SOMETHING is at that path — a directory,
        # a file with no read bit, a binary blob. Wrapped because one `except LedgerError`
        # catching every way a feed can fail is this module's promise, and a bare OSError from
        # here walks straight through `pitch.validate.gate`, whose whole job is turning a bad
        # feed into a BLOCK line rather than a traceback.
        raise LedgerMalformed(
            f"the ledger at `{path_str}` exists but could not be read "
            f"({type(e).__name__}: {e}). Check that the path is a readable file rather than a "
            f"directory, and that this process owns the read bit."
        ) from e
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LedgerMalformed(
            f"the ledger at `{path_str}` is not valid JSON ({e}); it was probably truncated "
            f"mid-write. Re-emit it rather than reading round the damage."
        ) from e
    if not isinstance(data, dict):
        raise LedgerMalformed(
            f"the ledger at `{path_str}` holds a {type(data).__name__}, not the expected JSON "
            f"object with `generated` / `figures` sections."
        )
    if _REQUIRED_SECTION not in data:
        # Rule 1. Checking only the shape of a section that happened to be present let `{}`
        # through as a readable ledger, and a readable ledger with nothing in it is exactly
        # what a caller cannot distinguish from a fresh one.
        raise LedgerMalformed(
            f"the ledger at `{path_str}` carries no `{_REQUIRED_SECTION}` section "
            f"(it holds {sorted(data) or 'nothing'}), so a report reading it would render a "
            f"placeholder for every figure and call itself complete. A producer that wrote "
            f"this envelope did not finish; re-emit the ledger. An explicitly empty "
            f"`{_REQUIRED_SECTION}: {{}}` is a different, legitimate answer and loads.")
    for section in _SECTIONS:
        if section in data and not isinstance(data[section], dict):
            raise LedgerMalformed(
                f"the ledger at `{path_str}` has a `{section}` section that is a "
                f"{type(data[section]).__name__}, not an object keyed by name.")
    return data


def cache_clear() -> None:
    """Drop every parsed ledger. Tests swap fixtures under a reader; call this after writing."""
    _read.cache_clear()


# ── Stamps ───────────────────────────────────────────────────────────────────
def parse_stamp(stamp: Any) -> _dt.date | None:
    """The `generated` stamp as a date, or None when it cannot be read.

    Both forms the producers emit are valid ISO 8601 — `gtm validate` writes
    `2026-08-09T17:18:14`, the board ledger writes `2026-06-28` — but `date.fromisoformat`
    accepts only the second. Parsing as a datetime and taking `.date()` accepts both. Returning
    None rather than raising is deliberate: the caller has to decide what to say about a stamp
    it cannot read, and the one thing it must not do is say nothing.
    """
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    try:
        return _dt.datetime.fromisoformat(stamp.strip()).date()
    except ValueError:
        return None


@dataclass(frozen=True)
class LedgerSpec:
    """Where a ledger lives, what makes it, and what breaks without it.

    `remedy` and `report` exist only to be quoted in the error. A message that says a file is
    missing costs the reader a search; one that says which command writes it and which document
    is blocked costs them nothing.
    """

    name: str
    path: Path
    remedy: str = "regenerate it"
    report: str = "this report"
    max_age_days: int = DEFAULT_MAX_AGE_DAYS

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path))


class _Reader:
    """Accessors shared by a single ledger and a precedence chain of them.

    Subclasses supply `_merged(section)` (the effective view of one section) and `_envelopes()`
    (each loaded ledger, in precedence order). Everything a caller renders is defined once here
    so a chain and a lone ledger cannot drift apart in behaviour — which is how the board bridge
    came to have no staleness check while claiming to mirror the pitch one.
    """

    # -- to implement --
    def _merged(self, section: str) -> dict:
        raise NotImplementedError

    def _envelopes(self) -> list[tuple[LedgerSpec, dict]]:
        raise NotImplementedError

    def _where(self) -> str:
        """Human phrase naming the ledger(s) searched, for a key-miss message."""
        names = [spec.name for spec, _ in self._envelopes()]
        return names[0] if len(names) == 1 else " or ".join((", ".join(names[:-1]), names[-1]))

    # -- figures --
    def figure(self, key: str) -> dict:
        """The whole figure record. Raises rather than returning a placeholder."""
        figures = self._merged("figures")
        if key not in figures:
            raise LedgerKeyMissing(
                f"figure {key!r} is not in the {self._where()} ledger. Re-emit the ledger, or "
                f"use `has({key!r})` if the figure is genuinely optional — do not render a "
                f"placeholder for it, because a placeholder reads as a fact about the business "
                f"rather than a fact about this harness.")
        record = figures[key]
        if not isinstance(record, dict):
            raise LedgerMalformed(
                f"figure {key!r} is a {type(record).__name__}, not a record with "
                f"label/value/display/source/confidence.")
        return record

    def has(self, key: str) -> bool:
        """Total over keys — but not over ledgers: a missing FEED still raises here, because
        "the file was never written" is not an answer to "does this ledger carry that key"."""
        return key in self._merged("figures")

    def display(self, key: str) -> str:
        """The formatted string the ledger settled on (e.g. '$8,300,000').

        A figure with no `display` raises: cf treated an empty display as a missing figure and
        printed `[verify]`, which is the same silent degradation one level down.
        """
        text = self.figure(key).get("display")
        if not text:
            raise LedgerMalformed(
                f"figure {key!r} carries no `display` string, so there is nothing to render "
                f"for it; the producer emitted a figure it never formatted.")
        return str(text)

    def value(self, key: str) -> Any:
        """The raw value, which is legitimately None on a display-only figure.

        Distinct from `figure()` raising on an unknown key: "the ledger has no number for this"
        and "the ledger has never heard of this" are different facts.
        """
        return self.figure(key).get("value")

    def label(self, key: str) -> str | None:
        return self.figure(key).get("label")

    def confidence(self, key: str) -> str | None:
        """The provenance tag, or None when the producer did not set one.

        None rather than an em-dash: an untagged figure is a gap in the producer, and only the
        caller knows whether its output has somewhere honest to put that.
        """
        return self.figure(key).get("confidence")

    def source(self, key: str) -> str | None:
        return self.figure(key).get("source")

    # -- series / tables --
    def series(self, name: str) -> Any:
        return self._section_entry("series", name)

    def table(self, name: str) -> Any:
        return self._section_entry("tables", name)

    def has_series(self, name: str) -> bool:
        return name in self._merged("series")

    def has_table(self, name: str) -> bool:
        return name in self._merged("tables")

    def _section_entry(self, section: str, name: str) -> Any:
        entries = self._merged(section)
        if name not in entries:
            raise LedgerKeyMissing(
                f"{section[:-1]} {name!r} is not in the {self._where()} ledger. Re-emit the "
                f"ledger, or use `has_{section[:-1]}({name!r})` if it is optional — an empty "
                f"table renders as 'there is nothing to report', which is a claim.")
        return entries[name]

    # -- envelope --
    def entity(self) -> str:
        """The named entity, from the first ledger that carries one.

        Raises when none does. The board bridge fell back to a hardcoded company name, which
        means a deck built from a ledger for the wrong entity, or from no entity at all, still
        printed the right-looking name.
        """
        for _, data in self._envelopes():
            named = data.get("entity")
            if named:
                return str(named)
            figure = (data.get("figures") or {}).get("entity")
            if isinstance(figure, dict) and figure.get("display"):
                return str(figure["display"])
        raise LedgerKeyMissing(
            f"no `entity` in the {self._where()} ledger, so this report cannot name whose "
            f"figures it carries.")

    def stamps(self) -> dict[str, Any]:
        """{ledger name: raw `generated` stamp}. Absent stamps are present as None."""
        return {spec.name: data.get("generated") for spec, data in self._envelopes()}

    def generated(self) -> Any:
        """The raw stamp a report should print: the OLDEST readable one in the chain.

        A report is only as current as its stalest feed, so quoting the freshest would overstate
        it. With nothing readable, the first ledger's raw stamp is returned as-is (possibly
        None) — `warnings()` is what says it could not be read.
        """
        readable = [(parse_stamp(s), s) for s in self.stamps().values() if parse_stamp(s)]
        if readable:
            return min(readable, key=lambda pair: pair[0])[1]
        first = list(self.stamps().values())
        return first[0] if first else None

    # -- staleness --
    def warnings(self, *, today: _dt.date | None = None) -> list[str]:
        """Non-fatal feed checks, one ledger at a time, in precedence order.

        Every branch that cannot establish the age says so. That is the whole correction to the
        pitch bridge: it is not enough for the guard to be right when it runs, it has to be
        audible when it cannot run.
        """
        today = today or _dt.date.today()
        out: list[str] = []
        for spec, data in self._envelopes():
            raw = data.get("generated")
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                out.append(f"the {spec.name} ledger carries no `generated` stamp, so its age "
                           f"cannot be checked; {spec.remedy}.")
                continue
            stamp = parse_stamp(raw)
            if stamp is None:
                out.append(f"the {spec.name} ledger has an unreadable `generated` stamp "
                           f"({raw!r}), so its age cannot be checked; {spec.remedy}.")
                continue
            age = (today - stamp).days
            if age < 0:
                # A feed stamped in the future means the producer's clock or its stamp is
                # wrong; the age arithmetic below would then read as comfortably fresh forever.
                out.append(f"the {spec.name} ledger is stamped {abs(age)}d in the future "
                           f"(generated {raw}), so its age cannot be trusted; {spec.remedy}.")
            elif age > spec.max_age_days:
                out.append(f"the {spec.name} ledger is {age}d old (generated {raw}), past the "
                           f"{spec.max_age_days}d freshness window; {spec.remedy}.")
        return out


class Ledger(_Reader):
    """One facts ledger, read through its spec.

    The file is re-consulted on every access (through the parse cache), so a fixture swapped
    under a long-lived reader is picked up after `cache_clear()`, and a ledger deleted after
    first read starts failing instead of serving a stale copy.
    """

    def __init__(self, spec: LedgerSpec):
        self.spec = spec

    def __repr__(self) -> str:
        return f"Ledger({self.spec.name!r}, {str(self.spec.path)!r})"

    @property
    def data(self) -> dict:
        path = self.spec.path
        if not path.exists():
            raise LedgerMissing(
                f"the {self.spec.name} ledger is missing at `{path}`, so {self.spec.report} "
                f"cannot be rendered — {self.spec.remedy}. Every figure it feeds would "
                f"otherwise render as a placeholder, which reads as a fact about the business "
                f"rather than a fact about this harness.")
        return _read(str(path))

    def _merged(self, section: str) -> dict:
        return self.data.get(section) or {}

    def _envelopes(self) -> list[tuple[LedgerSpec, dict]]:
        return [(self.spec, self.data)]


class Ledgers(_Reader):
    """A precedence chain: the first spec that carries a key wins.

    Every ledger in the chain is loaded on every lookup, deliberately. Short-circuiting on the
    first hit would let a missing second feed go unnoticed for as long as the first one happened
    to answer — and then surface on whichever figure it did not.
    """

    def __init__(self, *specs: LedgerSpec):
        if not specs:
            raise ValueError("Ledgers() needs at least one LedgerSpec")
        names = [s.name for s in specs]
        if len(set(names)) != len(names):
            # Names address a feed (`ledger("gtm facts")`) and label its warnings; two feeds
            # sharing one would make both ambiguous, and silently so.
            raise ValueError(f"ledger names must be unique within a chain, got {names}")
        self.ledgers = [Ledger(s) for s in specs]

    def __repr__(self) -> str:
        return f"Ledgers({', '.join(l.spec.name for l in self.ledgers)})"

    def ledger(self, name: str) -> Ledger:
        """One named feed, for the lookups that must not fall through — the board's ARR ramp
        comes from gtm specifically, not from 'whichever ledger happens to have a series
        called arr_ramp'."""
        for led in self.ledgers:
            if led.spec.name == name:
                return led
        raise LedgerKeyMissing(
            f"no ledger named {name!r} in this chain "
            f"({', '.join(l.spec.name for l in self.ledgers)}).")

    def _merged(self, section: str) -> dict:
        merged: dict = {}
        for led in reversed(self.ledgers):      # lowest precedence first, so the first spec wins
            merged.update(led.data.get(section) or {})
        return merged

    def _envelopes(self) -> list[tuple[LedgerSpec, dict]]:
        return [(led.spec, led.data) for led in self.ledgers]


def load(path: str | Path, *, name: str = "facts", remedy: str = "regenerate it",
         report: str = "this report", max_age_days: int = DEFAULT_MAX_AGE_DAYS) -> Ledger:
    """Open one ledger, failing here and now if it is absent or unreadable.

    Eager on purpose: the caller's stack is where the path, the remedy and the blocked report
    still make sense together. `Ledgers(...)` is the lazy counterpart, so a module can build a
    chain at import time without a missing feed breaking the import.
    """
    ledger = Ledger(LedgerSpec(name=name, path=Path(path), remedy=remedy, report=report,
                               max_age_days=max_age_days))
    ledger.data          # raises LedgerMissing / LedgerMalformed here rather than at render time
    return ledger
