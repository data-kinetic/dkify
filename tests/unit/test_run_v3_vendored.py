"""schemas/dk.run.v3.json is vendored, never redefined (feature 002, FR-015, D008).

The bytes come from the 017 branch commit 058858bb (`git show 058858bb:schemas/dk.run.v3.json`), the same
bytes dkify-ops vendors (.dk/specs/002-context-mode-36/contracts/run-usage-export.md §8). When 017's
contract PR merges to release/3.0 (X-A), both sides re-pin to that merge commit together (task T030),
and a CI step then compares the file with the merge commit's.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "dk.run.v3.json"
SOURCE_COMMIT = "058858bbefdeaf179373f56e6a39f2f8c94810f9"  # 017 branch; provisional until X-A's merge commit
PINNED_SHA256 = "27421396688d0a532d1b7a00ed3d7cc8f0b9b22e7624846a8b673dfa8383467d"


def digest_problem(data: bytes) -> str | None:
    """None when `data` is the pinned file, byte for byte; else what differs."""
    found = hashlib.sha256(data).hexdigest()
    if found != PINNED_SHA256:
        return f"dk.run.v3.json sha256 {found} != pinned {PINNED_SHA256} (vendored from {SOURCE_COMMIT[:8]})"
    return None


def test_vendored_schema_is_byte_equal_to_the_pinned_source() -> None:
    assert digest_problem(SCHEMA.read_bytes()) is None


@pytest.mark.parametrize("offset", [0, 1000, -2])
def test_one_flipped_byte_fails_the_digest(offset: int) -> None:
    """Planted violation: change one byte anywhere and the vendored copy is no longer the contract."""
    data = bytearray(SCHEMA.read_bytes())
    data[offset] ^= 0x01
    assert digest_problem(bytes(data)) is not None


def test_the_vendored_schema_is_the_v3_run_contract() -> None:
    doc = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert doc["title"] == "dk.run.v3" and doc["properties"]["schema"] == {"const": "dk.run.v3"}
    assert doc["additionalProperties"] is False
    assert set(doc["required"]) == {"schema", "run_id", "command", "kind", "outcome", "dry_run", "revision", "attempt",
                                    "files_touched_count", "gates", "compactions", "extensions", "agent_profile"}
    assert len(doc["properties"]) == 33
