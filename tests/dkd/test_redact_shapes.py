"""The recorder's redaction covers the common token shapes (hotfix 3, M3). [NOLOG]"""

from __future__ import annotations

import pytest

from dkd.telemetry.recorder import redact, redact_text


@pytest.mark.parametrize("secret", [
    "ghp_" + "a" * 36, "github_pat_" + "b" * 60, "AKIA" + "ABCDEFGHIJKLMNOP",
    "xoxb-" + "123456789012-abcdefghijkl",
])
def test_token_shapes_are_redacted(secret: str) -> None:
    assert secret not in redact(f"x {secret} y")


def test_url_credentials_and_secret_env_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERVICE_API_KEY", "value-abcdef-123")
    out = redact_text("https://bob:pa55word@host/x and value-abcdef-123")
    assert "https://bob:***@host/x" in out
    assert "value-abcdef-123" not in out


def test_env_values_never_touch_serialized_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """`redact` (used on whole JSON documents) scrubs shapes only; env values are for
    free text (`redact_text`), where they cannot corrupt a number or a path."""
    monkeypatch.setenv("SERVICE_API_KEY", "value-abcdef-123")
    assert redact('{"x": "value-abcdef-123"}') == '{"x": "value-abcdef-123"}'
    monkeypatch.setenv("X_API_TOKEN", "1048576")
    assert redact_text("turns 1048576") == "turns 1048576"
