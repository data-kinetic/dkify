"""Tiny mock of the OpenAI Chat Completions streaming API for loop tests."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class _Delta:
    content: str | None = None
    tool_calls: list[Any] = field(default_factory=list)
    reasoning_content: str | None = None


@dataclass
class _Choice:
    delta: _Delta
    finish_reason: str | None = None


@dataclass
class _Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0


@dataclass
class _Chunk:
    choices: list[_Choice] = field(default_factory=list)
    usage: _Usage | None = None


@dataclass
class _ToolCallDelta:
    index: int
    id: str | None = None
    function: Any = None


@dataclass
class _Fn:
    name: str | None = None
    arguments: str | None = None


def text_chunk(text: str, finish: str | None = None) -> _Chunk:
    return _Chunk(choices=[_Choice(delta=_Delta(content=text), finish_reason=finish)])


def tool_call_chunk(
    *, index: int = 0, id: str | None = None, name: str | None = None, args: str | None = None
) -> _Chunk:
    return _Chunk(
        choices=[
            _Choice(
                delta=_Delta(
                    content=None,
                    tool_calls=[
                        _ToolCallDelta(
                            index=index,
                            id=id,
                            function=_Fn(name=name, arguments=args),
                        )
                    ],
                )
            )
        ]
    )


def usage_chunk(prompt: int, completion: int, reasoning: int = 0) -> _Chunk:
    return _Chunk(
        usage=_Usage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            reasoning_tokens=reasoning,
            total_tokens=prompt + completion + reasoning,
        )
    )


@dataclass
class _Response:
    choices: list[Any]
    id: str = "resp_mock_1"


@dataclass
class _NonStreamMessage:
    content: str


@dataclass
class _NonStreamChoice:
    message: _NonStreamMessage


def make_non_stream_response(content: str) -> _Response:
    return _Response(choices=[_NonStreamChoice(message=_NonStreamMessage(content=content))])


class MockChatCompletions:
    def __init__(self, scripted_streams: list[list[_Chunk]]) -> None:
        self._streams = list(scripted_streams)
        self.calls: list[dict[str, Any]] = []
        self.non_stream_response: _Response | None = None

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not kwargs.get("stream"):
            assert self.non_stream_response is not None, "no non-stream response queued"
            return self.non_stream_response
        if not self._streams:
            raise RuntimeError("MockChatCompletions: no more scripted streams")
        return iter(self._streams.pop(0))


class MockChat:
    def __init__(self, completions: MockChatCompletions) -> None:
        self.completions = completions


class MockClient:
    def __init__(self, scripted_streams: Iterable[list[_Chunk]]) -> None:
        self.completions_obj = MockChatCompletions(list(scripted_streams))
        self.chat = MockChat(self.completions_obj)

    def queue_non_stream(self, content: str) -> None:
        self.completions_obj.non_stream_response = make_non_stream_response(content)
