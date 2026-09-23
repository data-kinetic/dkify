"""Item 8 — a provider error keeps its status and message. [NOLOG]"""

from __future__ import annotations

import openai

from dkd.errors import describe_error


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
