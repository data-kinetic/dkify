"""The recorder's redaction covers the common token shapes (hotfix 3, M3). [NOLOG]"""

from __future__ import annotations

import pytest

from dkd.telemetry.recorder import redact


@pytest.mark.parametrize("secret", [
    "ghp_" + "a" * 36, "github_pat_" + "b" * 60, "AKIA" + "ABCDEFGHIJKLMNOP",
    "xoxb-" + "123456789012-abcdefghijkl",
])
def test_token_shapes_are_redacted(secret: str) -> None:
    assert secret not in redact(f"x {secret} y")


def test_url_credentials_and_secret_env_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERVICE_API_KEY", "value-abcdef-123")
    out = redact("https://bob:pa55word@host/x and value-abcdef-123")
    assert "https://bob:***@host/x" in out
    assert "value-abcdef-123" not in out
