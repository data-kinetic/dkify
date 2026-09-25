"""Streak detector — fires LoopHalt when N consecutive (tool, error_signature)
pairs are identical. Canonical-form normalization strips run-id-shaped strings,
ISO timestamps, and `/tmp/` paths so transient artifacts don't break the match.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

# Canonicalization (per FR-010 / R1) is the shared policy's, so the engine's
# environment-failure signatures normalise exactly as these streak signatures do.
from dkd.retry_policy import SIGNATURE_PREFIX_LEN, canonicalize, signature_for  # noqa: F401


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
