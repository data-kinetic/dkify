"""T314 — StreakDetector + canonical-form signature."""

from __future__ import annotations

import pytest

from dkd.agent.streak import (
    SIGNATURE_PREFIX_LEN,
    StreakDetector,
    signature_for,
)

# --- canonical-form normalization (FR-010) ---


def test_signature_is_first_120_chars() -> None:
    raw = "x" * 200
    assert len(signature_for(raw)) == SIGNATURE_PREFIX_LEN


def test_signature_strips_run_id_shaped_strings() -> None:
    raw = "PATCH_FAILED for run 2026-05-01T17-09-10Z-T999-7d963f65: corrupt patch"
    sig = signature_for(raw)
    assert "7d963f65" not in sig
    assert "<RID>" in sig


def test_signature_strips_iso_timestamps() -> None:
    raw = "started at 2026-05-01T17:09:10.123Z error happened"
    sig = signature_for(raw)
    assert "17:09:10" not in sig
    assert "<TS>" in sig


def test_signature_strips_tmp_paths() -> None:
    raw = "could not write /tmp/foo/bar/baz.txt: permission"
    sig = signature_for(raw)
    assert "/tmp/foo" not in sig
    assert "<TMP>" in sig


def test_signature_strips_private_tmp_paths_too() -> None:
    """macOS resolves /tmp via /private/tmp; both must normalize."""
    raw1 = "could not write /tmp/foo: error"
    raw2 = "could not write /private/tmp/foo: error"
    assert signature_for(raw1) == signature_for(raw2)


def test_signature_byte_equal_after_normalization() -> None:
    """Two errors that differ only in run_id + timestamp + tmp_path become equal."""
    raw1 = (
        "PATCH_FAILED at 2026-05-01T17:09:10Z run "
        "2026-05-01T17-09-10Z-T999-aaaaaaaa: corrupt patch at line 6"
    )
    raw2 = (
        "PATCH_FAILED at 2026-05-02T18:11:22Z run "
        "2026-05-02T18-11-22Z-T999-bbbbbbbb: corrupt patch at line 6"
    )
    assert signature_for(raw1) == signature_for(raw2)


# --- StreakDetector behavior ---


def test_threshold_below_one_rejected() -> None:
    with pytest.raises(ValueError, match="threshold must be >= 1"):
        StreakDetector(threshold=0)


def test_not_stuck_when_buffer_below_threshold() -> None:
    sd = StreakDetector(threshold=3)
    sd.record("apply_patch", "PATCH_FAILED line 6")
    sd.record("apply_patch", "PATCH_FAILED line 6")
    assert sd.is_stuck() is False


def test_stuck_when_three_identical() -> None:
    sd = StreakDetector(threshold=3)
    err = "PATCH_FAILED corrupt patch at line 6"
    for _ in range(3):
        sd.record("apply_patch", err)
    assert sd.is_stuck() is True


def test_not_stuck_when_signatures_differ() -> None:
    sd = StreakDetector(threshold=3)
    sd.record("apply_patch", "PATCH_FAILED corrupt at line 6")
    sd.record("apply_patch", "PATCH_FAILED corrupt at line 7")  # different
    sd.record("apply_patch", "PATCH_FAILED corrupt at line 6")
    assert sd.is_stuck() is False


def test_not_stuck_when_tools_differ() -> None:
    sd = StreakDetector(threshold=3)
    sd.record("apply_patch", "PATCH_FAILED")
    sd.record("read_file", "PATCH_FAILED")  # same sig but different tool
    sd.record("apply_patch", "PATCH_FAILED")
    assert sd.is_stuck() is False


def test_buffer_drops_oldest_past_threshold() -> None:
    """Once buffer is full, oldest entries roll off — so a sequence of
    bad-bad-bad-good has buffer = (bad, bad, good) and is_stuck=False."""
    sd = StreakDetector(threshold=3)
    bad = "PATCH_FAILED"
    good = "PATCH_APPLIED"
    sd.record("apply_patch", bad)
    sd.record("apply_patch", bad)
    sd.record("apply_patch", bad)
    assert sd.is_stuck() is True
    sd.record("apply_patch", good)
    # Buffer is now (bad, bad, good) — not stuck anymore.
    assert sd.is_stuck() is False


def test_top_pattern_returns_most_recent() -> None:
    sd = StreakDetector(threshold=3)
    assert sd.top_pattern() is None
    sd.record("apply_patch", "first error")
    sd.record("apply_patch", "second error")
    assert sd.top_pattern() is not None
    assert "second" in sd.top_pattern()  # type: ignore[operator]


def test_threshold_one_fires_on_first_error() -> None:
    """threshold=1 is documented as 'debug only' — first error halts immediately."""
    sd = StreakDetector(threshold=1)
    sd.record("apply_patch", "any error")
    assert sd.is_stuck() is True


def test_signature_preserves_short_text() -> None:
    """Errors shorter than SIGNATURE_PREFIX_LEN are returned in full (after strip)."""
    raw = "short error"
    assert signature_for(raw) == "short error"
