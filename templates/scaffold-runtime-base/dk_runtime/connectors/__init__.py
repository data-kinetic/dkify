"""dk_runtime.connectors — shared, read-only data connectors usable by any dkify pack.

A connector owns *transport* (where the data comes from, with provenance) but NOT the domain mapping —
each pack adapts the raw payload into its own model. First connector: `customer_intelligence` (the named
patent-cliff / target-universe backend the `ci` pack produces and `gtm` grounds its forecast in).

Also home to `SyncResult`, the shared contract every incremental sync returns. See below for why
that lives here rather than in any one pack.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

__all__ = ["SyncResult", "advance_cursor_if", "CursorNotAdvanced"]


class CursorNotAdvanced(Exception):
    """Raised when a caller tries to advance a cursor past a read it could not understand."""


@dataclass(frozen=True)
class SyncResult:
    """The outcome of one incremental read: what came back, and whether it was understood.

    **The defect this type exists to make unrepresentable.** Every connector here shares one
    shape — a parse returns a list, and the caller advances a cursor past it. When the parse
    could not read the reply and returned `[]`, the caller advanced anyway, because `[]` also
    means "the source reports no changes". The window was then permanently skipped.

    That cost 25 records in the QuickBooks change feed, unrecoverably: CDC retains roughly 30
    days, so by the time anyone noticed, the data was gone from the source too. There was
    nothing to re-read.

    Wave one fixed it at the one call site by raising `CDCShapeError`. That leaves the shape
    intact for the next connector to reproduce — and there are three of them. A type puts the
    distinction in the return value itself, so a caller has to decide what to do about it.

    Fields:
        rows        what was read. Empty is a legitimate answer *only* when `parsed_ok`.
        parsed_ok   the response was understood. False means: do not advance anything.
        watermark   highest source-modified stamp observed, for cursor advancement.
        note        why parsing failed, when it did. Never empty on a failure.
    """

    rows: list[dict] = field(default_factory=list)
    parsed_ok: bool = True
    watermark: str | None = None
    note: str = ""

    def __post_init__(self) -> None:
        # A failure with no explanation is most of the way back to a silent one: whoever reads
        # the log needs to know *what* could not be read, not merely that something could not.
        if not self.parsed_ok and not self.note:
            raise ValueError("a SyncResult with parsed_ok=False must carry a note saying why")
        if not self.parsed_ok and self.rows:
            # Half a response is not a smaller response. FR-027: a partial read is a failure,
            # and rows carried alongside it invite a caller to use them.
            raise ValueError(
                "a SyncResult with parsed_ok=False must not carry rows — a partial read is a "
                "failure, not a shorter success"
            )

    @classmethod
    def failed(cls, note: str, watermark: str | None = None) -> "SyncResult":
        """An unreadable response. Deliberately the only way to build one."""
        return cls(rows=[], parsed_ok=False, watermark=watermark, note=note)

    @classmethod
    def no_changes(cls, watermark: str | None = None) -> "SyncResult":
        """The source was read and reports nothing new — a common, legitimate outcome."""
        return cls(rows=[], parsed_ok=True, watermark=watermark)

    @property
    def is_empty(self) -> bool:
        """True when the source genuinely reported nothing. Never true for a failed read."""
        return self.parsed_ok and not self.rows

    def __len__(self) -> int:
        return len(self.rows)

    def __iter__(self):
        """Iterating a failed read yields nothing — and `parsed_ok` is what a caller must
        check. Provided so existing loops keep working; it is not a licence to ignore the flag,
        which is why `advance_cursor_if` exists."""
        return iter(self.rows)


def advance_cursor_if(result: SyncResult, advance: Callable[[str], Any],
                      *, strict: bool = True) -> bool:
    """Advance a cursor only if the read was understood. The one sanctioned path.

    Written so the safe route is the shorter one. A caller who reaches for the cursor directly
    is doing something this function would have refused, and that is visible in review; a
    caller who uses this cannot make the wave-one mistake at all.

    Returns True when the cursor moved. With `strict`, a refusal raises rather than returning
    False quietly — because "the cursor did not move" is exactly the outcome that went
    unnoticed for a month.
    """
    if not result.parsed_ok:
        if strict:
            raise CursorNotAdvanced(
                f"refusing to advance the cursor past a response that was not understood: "
                f"{result.note}"
            )
        return False
    if result.watermark is None:
        return False            # nothing new to record; not a failure
    advance(result.watermark)
    return True
