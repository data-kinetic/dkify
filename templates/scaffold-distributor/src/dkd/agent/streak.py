"""Streak detector — fires LoopHalt when N consecutive (tool, error_signature)
pairs are identical. Canonical-form normalization strips run-id-shaped strings,
ISO timestamps, and `/tmp/` paths so transient artifacts don't break the match.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field

# Canonicalization patterns (per FR-010 / R1).
_RUN_ID_RE = re.compile(r"\d{4}-\d{2}-\d{2}T[\d-]+Z-T\d+-[a-f0-9]{8}")
_ISO_TS_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
# /private/tmp comes first on macOS; both must collapse to the same placeholder.
_TMP_PATH_RE = re.compile(r"/private/tmp/\S+|/tmp/\S+")

# First-N chars of error/result text used for the signature. 120 was chosen
# to span typical exception headers (`<Type>: <message>` of ≤100 chars) without
# pulling in transient stack-trace detail.
SIGNATURE_PREFIX_LEN = 120


def signature_for(raw_text: str) -> str:
    """Return the canonical signature for a tool error/result.

    Pipeline: take first SIGNATURE_PREFIX_LEN chars; strip run-id-shaped
    strings; strip ISO timestamps; strip /tmp/ absolute paths. Two pieces of
    raw text yield equal signatures iff they are byte-identical after the
    pipeline.
    """
    head = raw_text[:SIGNATURE_PREFIX_LEN]
    head = _RUN_ID_RE.sub("<RID>", head)
    head = _ISO_TS_RE.sub("<TS>", head)
    head = _TMP_PATH_RE.sub("<TMP>", head)
    return head


@dataclass
class StreakDetector:
    """Ring buffer of (tool_name, signature) tuples. `is_stuck()` is True
    iff the buffer is full and all entries are byte-identical.

    `threshold` MUST be >= 1. capacity equals threshold (we only need the last
    threshold entries). Reset by re-instantiation; instances are not reused
    across attempts."""

    threshold: int = 3
    entries: deque[tuple[str, str]] = field(default_factory=deque)

    def __post_init__(self) -> None:
        if self.threshold < 1:
            raise ValueError(f"threshold must be >= 1, got {self.threshold}")
        # rebind with maxlen so the deque self-truncates
        self.entries = deque(self.entries, maxlen=self.threshold)

    def record(self, tool_name: str, raw_text: str) -> None:
        """Append an observation. Drops the oldest entry once threshold reached."""
        self.entries.append((tool_name, signature_for(raw_text)))

    def is_stuck(self) -> bool:
        if len(self.entries) < self.threshold:
            return False
        first = self.entries[0]
        return all(e == first for e in self.entries)

    def top_pattern(self) -> str | None:
        """Most-recent signature, or None if buffer is empty.
        Used to populate PriorAttemptSummary.top_error_pattern when the
        attempt halts via stuck_loop.
        """
        if not self.entries:
            return None
        return self.entries[-1][1]
