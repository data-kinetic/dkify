"""The judge on OpenRouter: structured outputs, one fallback, one contract retry. [TESTE]

Live run on dkify 6d0953b: T001 passed every gate, then the OpenRouter judge returned
JSON with no `score`. `review()` raised `KeyError: 'score'`, the adapter recorded it as
`model_error`, and the task ended `reviewer_unavailable` with no trace of why. No test
here reaches a network: the client is a scripted stand-in.
"""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import pytest

from dkd.providers.preferences import DEFAULT_OPENROUTER_PREFERENCES
from dkd.registry import ModelAlias
from dkd.verify.reviewer import (
    REVIEWER_CONTRACT_ERROR,
    REVIEWER_JSON_SCHEMA,
    ReviewerContractError,
    ReviewTrace,
    review,
)
from tests.dkd._roster import roster

GOOD = json.dumps({"score": 4, "approved": True, "blockers": [], "nits": ["tidy"]})
NO_SCORE = json.dumps({"approved": True, "blockers": [], "nits": []})


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class Scripted:
    """chat.completions.create returns (or raises) each scripted item in turn."""

    def __init__(self, *items: Any) -> None:
        self.items = list(items)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(copy.deepcopy(kwargs))
        item = self.items.pop(0)
        if isinstance(item, BaseException):
            raise item
        message = SimpleNamespace(content=item)
        return SimpleNamespace(id=f"resp_{len(self.calls)}",
                               choices=[SimpleNamespace(message=message)])


def _judge() -> ModelAlias:
    return roster().registry.get("judge")


def _openai() -> ModelAlias:
    return ModelAlias(alias="rev-openai", provider="openai", id="gpt-x", thinking=False,
                      ctx=8192, tags=("review", "judge", "family:openai"))


def test_openrouter_reviewer_sends_json_schema_and_requires_parameters() -> None:
    model = _judge()
    assert model.provider == "openrouter"
    client = Scripted(GOOD)
    verdict = review(client, reviewer_model=model, prompt="diff")
    assert verdict.score == 4 and verdict.approved
    call = client.calls[0]
    assert call["response_format"] == {"type": "json_schema", "json_schema": REVIEWER_JSON_SCHEMA}
    provider = call["extra_body"]["provider"]
    assert provider["require_parameters"] is True
    # Everything else is still the model's own routing preferences.
    assert {k: v for k, v in provider.items() if k != "require_parameters"} == {
        k: v for k, v in DEFAULT_OPENROUTER_PREFERENCES.items() if k != "require_parameters"
    }
    # gpt-6-sol does not list `temperature`; with require_parameters it would leave no host.
    assert "temperature" not in call


def test_the_per_call_override_leaves_the_global_default_alone() -> None:
    model = _judge()
    before = copy.deepcopy(model.provider_preferences)
    review(Scripted(GOOD), reviewer_model=model, prompt="diff")
    assert model.provider_preferences == before
    assert DEFAULT_OPENROUTER_PREFERENCES["require_parameters"] is False


def test_no_endpoints_falls_back_to_the_json_block_once() -> None:
    client = Scripted(
        _StatusError(404, "No endpoints found that can handle the requested parameters."),
        '<json>{"score":5,"approved":true,"blockers":[],"nits":[]}</json>',
    )
    trace = ReviewTrace()
    verdict = review(client, reviewer_model=_judge(), prompt="diff", trace=trace)
    assert verdict.score == 5
    assert len(client.calls) == 2
    assert "response_format" in client.calls[0]
    fallback_call = client.calls[1]
    assert "response_format" not in fallback_call
    assert "<json>" in fallback_call["messages"][-1]["content"]
    assert fallback_call["extra_body"]["provider"]["require_parameters"] is False
    assert fallback_call["temperature"] == 0.0
    assert trace.fallback and "No endpoints found" in trace.fallback
    assert trace.to_dict()["fallback"] == trace.fallback


def test_a_second_no_endpoints_error_is_not_retried_again() -> None:
    client = Scripted(
        _StatusError(404, "No endpoints found that can handle the requested parameters."),
        _StatusError(404, "No endpoints found matching your data policy."),
    )
    with pytest.raises(_StatusError):
        review(client, reviewer_model=_judge(), prompt="diff")
    assert len(client.calls) == 2


def test_other_provider_errors_do_not_trigger_the_fallback() -> None:
    client = Scripted(_StatusError(500, "upstream exploded"))
    with pytest.raises(_StatusError):
        review(client, reviewer_model=_judge(), prompt="diff")
    assert len(client.calls) == 1


def test_missing_score_is_a_contract_error_then_one_retry_that_approves() -> None:
    client = Scripted(NO_SCORE, GOOD)
    trace = ReviewTrace()
    verdict = review(client, reviewer_model=_judge(), prompt="diff", trace=trace)
    assert verdict.approved and verdict.score == 4
    assert len(client.calls) == 2
    # The retry stays on the structured path.
    assert all("response_format" in c for c in client.calls)
    summary = trace.to_dict()
    assert summary["retried"] is True
    assert "score" in summary["attempts"][0]["error"]
    assert summary["attempts"][1]["error"] is None


def test_missing_score_then_a_rejection_is_a_rejection() -> None:
    rejection = json.dumps({"score": 2, "approved": False, "blockers": ["no tests"], "nits": []})
    verdict = review(Scripted(NO_SCORE, rejection), reviewer_model=_judge(), prompt="diff")
    assert verdict.approved is False and verdict.blockers == ["no tests"]


def test_two_contract_failures_raise_a_contract_error_with_the_raw_text() -> None:
    client = Scripted(NO_SCORE, "I think it's fine!")
    trace = ReviewTrace()
    with pytest.raises(ReviewerContractError) as info:
        review(client, reviewer_model=_judge(), prompt="diff", trace=trace)
    assert len(client.calls) == 2
    assert info.value.cause == REVIEWER_CONTRACT_ERROR
    assert "score" in str(info.value) or "JSON" in str(info.value)
    assert trace.raw_responses == [NO_SCORE, "I think it's fine!"]
    assert trace.to_dict()["retried"] is True


@pytest.mark.parametrize("payload, needle", [
    ({"score": "4", "approved": True, "blockers": [], "nits": []}, "score"),
    ({"score": 9, "approved": False, "blockers": [], "nits": []}, "score"),
    ({"score": True, "approved": False, "blockers": [], "nits": []}, "score"),
    ({"score": 4, "approved": "yes", "blockers": [], "nits": []}, "approved"),
    ({"score": 4, "approved": False, "blockers": "none", "nits": []}, "blockers"),
    ({"score": 4, "approved": False, "blockers": []}, "nits"),
    ({"score": 4, "approved": True, "blockers": ["broken"], "nits": []}, "blockers"),
    ([1, 2, 3], "object"),
])
def test_strict_validation_never_crashes(payload: Any, needle: str) -> None:
    client = Scripted(json.dumps(payload), json.dumps(payload))
    with pytest.raises(ReviewerContractError, match=needle):
        review(client, reviewer_model=_judge(), prompt="diff")


def test_openai_provider_path_still_uses_structured_outputs_without_openrouter_prefs() -> None:
    client = Scripted(NO_SCORE, GOOD)
    verdict = review(client, reviewer_model=_openai(), prompt="diff")
    assert verdict.score == 4
    for call in client.calls:
        assert call["response_format"]["type"] == "json_schema"
        assert "extra_body" not in call
        assert call["temperature"] == 0.0


def test_nvidia_path_retries_a_contract_error_on_the_json_block_path() -> None:
    model = ModelAlias(alias="rev-nvidia", provider="nvidia", id="z-ai/glm-x", thinking=True,
                       ctx=8192, tags=("review", "judge", "family:glm"))
    client = Scripted(
        "<json>{}</json>",
        '<json>{"score":3,"approved":true,"blockers":[],"nits":[]}</json>',
    )
    verdict = review(client, reviewer_model=model, prompt="diff")
    assert verdict.score == 3
    assert all("response_format" not in c for c in client.calls)


# --- Fix round 1 ------------------------------------------------------------------

KEY = "sk-or-v1-" + "a1b2c3d4e5f6g7h8i9j0" * 2


def test_an_approval_with_a_low_score_is_a_contract_error_and_is_retried() -> None:
    # `approved` requires score >= 3: the engine's validate_verdict and both review
    # prompts say so, and dkd agrees rather than handing the engine a verdict it refuses.
    contradictory = json.dumps({"score": 2, "approved": True, "blockers": [], "nits": []})
    client = Scripted(contradictory, GOOD)
    trace = ReviewTrace()
    verdict = review(client, reviewer_model=_judge(), prompt="diff", trace=trace)
    assert verdict.score == 4 and verdict.approved
    assert len(client.calls) == 2
    assert "contradicts" in trace.attempts[0]["error"]
    assert trace.to_dict()["retried"] is True

    client = Scripted(contradictory, contradictory)
    trace = ReviewTrace()
    with pytest.raises(ReviewerContractError, match="contradicts"):
        review(client, reviewer_model=_judge(), prompt="diff", trace=trace)
    assert trace.raw_responses == [contradictory, contradictory]


def test_trace_errors_never_carry_a_key_shaped_string() -> None:
    reply = f"no verdict here, but {KEY} leaked"
    trace = ReviewTrace()
    with pytest.raises(ReviewerContractError) as info:
        review(Scripted(reply, reply), reviewer_model=_judge(), prompt="diff", trace=trace)
    blob = json.dumps(trace.to_dict()) + str(info.value)
    assert KEY not in blob
    assert "REDACTED" in blob


def test_each_saved_attempt_is_capped_so_the_last_reply_survives(tmp_path) -> None:
    from dkd.pipeline_adapter import RAW_ATTEMPT_CAP, _save_raw_responses

    trace = ReviewTrace(
        attempts=[{"mode": "structured", "kind": "contract", "error": "x"},
                  {"mode": "structured", "kind": "contract", "error": "y"}],
        raw_responses=["A" * 50_000, "FINAL-REPLY"],
    )
    (tmp_path / ".dk/runs/rid").mkdir(parents=True)
    rel, err = _save_raw_responses(tmp_path, "rid", trace)
    assert err is None
    body = (tmp_path / rel).read_text()
    assert "FINAL-REPLY" in body
    assert body.count("A") <= RAW_ATTEMPT_CAP + 100


def test_a_failed_raw_write_is_reported_not_raised(tmp_path) -> None:
    from dkd.pipeline_adapter import _save_raw_responses

    trace = ReviewTrace(attempts=[{"mode": "structured", "kind": "contract", "error": None}],
                        raw_responses=["reply"])
    # No `.dk/runs/rid` directory: the write fails with FileNotFoundError (an OSError).
    rel, err = _save_raw_responses(tmp_path, "rid", trace)
    assert rel is None
    assert err and "could not save" in err and "reviewer-response.txt" in err
