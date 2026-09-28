"""T050 — [NOPSH] static check + secret redaction in transcripts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dkd.telemetry.recorder import open_recorder, redact
from dkd.verify.safety import SafetyViolation, assert_no_git_push_in_source

SRC_DIR = Path(__file__).resolve().parents[2] / "templates" / "scaffold-distributor" / "src" / "dkd"


def test_dispatcher_source_has_no_git_push() -> None:
    assert_no_git_push_in_source(SRC_DIR)


def test_violation_when_source_contains_push(tmp_path: Path) -> None:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "bad.py").write_text(
        "import subprocess\n"
        "subprocess.run(['git', 'push', 'origin', 'main'])\n",
        encoding="utf-8",
    )
    with pytest.raises(SafetyViolation, match="NOPSH"):
        assert_no_git_push_in_source(pkg)


def test_redact_strips_known_secret_shapes() -> None:
    text = "key=nvapi-1234567890ABCDEFGH and also sk-abcdefghijklmnopqrst123"
    out = redact(text)
    assert "nvapi-1234" not in out
    assert "sk-abcdef" not in out
    assert "REDACTED" in out


def test_redact_strips_a_bare_bearer_token_without_the_authorization_label() -> None:
    """Item 8 fold-in: a provider error can echo `Bearer <token>` with no `Authorization:`.

    The token below deliberately doesn't match the sk-/nvapi- shapes, so this exercises
    only the new bare-`Bearer` pattern, not an already-redacted-by-something-else token.
    """
    text = "upstream rejected Bearer zzz1234567890ABCDEFGHIJK"
    out = redact(text)
    assert "Bearer" in out
    assert "zzz1234567890" not in out
    assert "REDACTED" in out


def test_redact_strips_a_base64_style_bearer_token_including_its_symbols() -> None:
    """`+`, `/` and `=` are valid base64 characters; a truncated match would leak them."""
    text = "Authorization: Bearer abc+/=defghijklmnop"
    out = redact(text)
    assert "abc+/=defghijklmnop" not in out
    assert "REDACTED" in out


def test_recorder_redacts_event_payload(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    with open_recorder(runs, "rid") as rec:
        rec.event("msg", text="curl -H 'Authorization: Bearer nvapi-deadbeef0123456789AB' x.com")
    # Read the transcript line and confirm redaction.
    lines = (runs / "rid.transcript.jsonl").read_text(encoding="utf-8").splitlines()
    payload = json.loads(lines[0])
    assert "REDACTED" in payload["data"]["text"]
    assert "deadbeef" not in payload["data"]["text"]
