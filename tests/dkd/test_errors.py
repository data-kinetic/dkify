"""Item 8 — a provider error keeps its status and message. [NOLOG]"""

from __future__ import annotations

import openai

from dkd.errors import MissingCredentialError, classify_outcome, describe_error


class _StatusError(Exception):
    """Duck-typed like openai.APIStatusError: `status_code` + `message`."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def test_status_and_message_survive() -> None:
    text = describe_error(_StatusError(429, "Rate limit exceeded: free-models-per-day"))
    assert text == "_StatusError (HTTP 429): Rate limit exceeded: free-models-per-day"


def test_connection_error_without_status_keeps_its_message() -> None:
    assert describe_error(openai.APIConnectionError(request=None)) == (
        "APIConnectionError: Connection error."
    )


def test_secrets_in_the_message_are_redacted() -> None:
    text = describe_error(_StatusError(401, "bad key sk-or-v1-abcdefghijklmnopqrstuvwx"))
    assert "abcdefghijklmnop" not in text
    assert "REDACTED" in text
    assert "HTTP 401" in text


def test_whitespace_is_collapsed_and_length_is_capped() -> None:
    text = describe_error(RuntimeError("line one\n\n  line two " + "y" * 2000))
    assert "\n" not in text
    assert text.startswith("RuntimeError: line one line two ")
    assert len(text) == 500


def test_an_exception_with_no_message_is_its_class_name() -> None:
    assert describe_error(KeyError()) == "KeyError"


# --- Minor 8: config/auth failures classify separately from a model failure. ---


def test_a_missing_credential_classifies_as_config_error() -> None:
    """`MissingCredentialError` is how the provider factories report a
    missing/unset API key env var — a project problem, not the model's."""
    assert classify_outcome(MissingCredentialError("missing env var OPENROUTER_API_KEY")) == "config_error"


def test_401_402_403_classify_as_auth_error() -> None:
    for status in (401, 402, 403):
        assert classify_outcome(_StatusError(status, "nope")) == "auth_error"


def test_a_500_still_classifies_as_model_error() -> None:
    assert classify_outcome(_StatusError(500, "server exploded")) == "model_error"


def test_a_429_still_classifies_as_model_error() -> None:
    """Only 401/402/403 are auth failures; a rate limit is the model's own problem."""
    assert classify_outcome(_StatusError(429, "slow down")) == "model_error"


def test_an_exception_with_no_status_and_not_a_runtime_error_is_model_error() -> None:
    assert classify_outcome(KeyError("boom")) == "model_error"


def test_a_plain_runtime_error_is_not_a_config_error() -> None:
    """`config_error` must not catch every `RuntimeError` — only the provider factories'
    own `MissingCredentialError`. A bug that happens to raise `RuntimeError("bug")` keeps
    escalating like any other `model_error`, instead of failing once and stopping."""
    assert classify_outcome(RuntimeError("bug")) == "model_error"


def test_not_implemented_error_is_not_a_config_error() -> None:
    """`NotImplementedError` is a `RuntimeError` subclass; it must keep escalating too."""
    assert classify_outcome(NotImplementedError()) == "model_error"


def test_missing_credential_error_is_a_runtime_error() -> None:
    """Callers that only know how to handle `RuntimeError` still catch this."""
    assert isinstance(MissingCredentialError("x"), RuntimeError)


def test_provider_factories_raise_missing_credential_error(monkeypatch) -> None:
    """Item 8 (narrowing): each provider factory raises `MissingCredentialError`, not a
    plain `RuntimeError`, when its API key env var is unset — that is what makes
    `classify_outcome` able to tell a bad key apart from an ordinary bug."""
    import pytest

    from dkd.providers import nvidia, openai, openrouter
    from dkd.registry import ProviderConfig

    for module in (nvidia, openai, openrouter):
        monkeypatch.delenv("SOME_UNSET_KEY_VAR", raising=False)
        config = ProviderConfig(name="p", api_key_env="SOME_UNSET_KEY_VAR")
        with pytest.raises(MissingCredentialError):
            module.make_client(config)
