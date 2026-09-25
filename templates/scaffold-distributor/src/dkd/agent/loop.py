"""Tool-use loop — drive a model through tool calls until it emits the sentinel."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from dkd.agent.streak import StreakDetector
from dkd.agent.streaming import (
    AccumulatedToolCall,
    DrainedResponse,
    drain_stream,
    loop_should_terminate,
)
from dkd.agent.thinking import kwargs_for
from dkd.agent.tools import TOOL_SCHEMAS, ToolContext, cap_tool_result, dispatch
from dkd.providers.preferences import with_provider_preferences
from dkd.registry import ModelAlias
from dkd.telemetry.recorder import TelemetryRecorder
from dkd.telemetry.schema import TokenUsage, ToolCallRecord

# 003: prefixes that mark a tool result as a failure for streak detection.
# Successful results (PATCH_APPLIED, STR_REPLACED, file content, "EXIT 0\n...")
# are NOT recorded into the streak detector — the loop is only "stuck" when
# the same FAILURE keeps recurring.
_FAILURE_PREFIXES = (
    "PATCH_FAILED",
    "OLD_STR_NOT_FOUND",
    "OLD_STR_AMBIGUOUS",
    "FILE_NOT_FOUND",
    "TOOL_ERROR:",
    "TOOL_ARG_PARSE_ERROR:",
)


def _is_failure_result(text: str, ok: bool) -> bool:
    """True iff a tool result should count toward the stuck-loop streak."""
    if not ok:
        return True
    if any(text.startswith(p) for p in _FAILURE_PREFIXES):
        return True
    # run_bash returns "EXIT <code>\n<output>"; nonzero exit codes are failures
    # but we have to inspect the prefix structure.
    if text.startswith("EXIT "):
        try:
            code = int(text[5:].split("\n", 1)[0].strip())
            return code != 0
        except (ValueError, IndexError):
            return False
    return False


class ChatClient(Protocol):
    """Protocol for openai.OpenAI-compatible clients (real or mock)."""

    @property
    def chat(self) -> Any: ...


@dataclass(frozen=True)
class LoopProgress:
    """What a loop had used when it stopped: turns started and tokens billed."""

    turns: int
    tokens: TokenUsage


class LoopHalt(RuntimeError):
    """Raised when the loop must abort cleanly (budget, timeout, sandbox).

    `run_loop` attaches `loop_progress` to ANY exception leaving it — a halt or a provider
    error alike — so a record of a run that did not finish still says how many turns and
    tokens it took. Without it every stuck_loop record read `turns: 0` (the detector had
    fired at turn 17).
    """

    def __init__(self, outcome: str, message: str) -> None:
        super().__init__(message)
        self.outcome = outcome
        self.loop_progress: LoopProgress | None = None

    @property
    def turns(self) -> int:
        return self.loop_progress.turns if self.loop_progress else 0

    @property
    def tokens(self) -> TokenUsage:
        return self.loop_progress.tokens if self.loop_progress else TokenUsage()


@dataclass
class LoopConfig:
    max_turns: int = 30
    timeout_s: int = 600
    temperature: float = 0.2
    max_tokens: int = 8192
    # 003: stuck-loop early-exit threshold. 0 disables the detector entirely;
    # 1 fires on first tool error (debug only); 3 is the default per FR-008.
    stuck_loop_streak_threshold: int = 3


@dataclass
class LoopResult:
    turns: int
    tool_calls: list[ToolCallRecord]
    tokens: TokenUsage
    final_message: str
    sentinel_seen: bool
    # 003: when the loop halts via stuck_loop, this is the canonical signature
    # of the repeating error so the next attempt's prompt can include it.
    top_error_pattern: str | None = None


def _tool_call_to_message(tc: AccumulatedToolCall) -> dict[str, Any]:
    return {
        "id": tc.id,
        "type": "function",
        "function": {"name": tc.name, "arguments": tc.arguments or "{}"},
    }


def _is_unsigned_gemini_text(item: dict[str, Any]) -> bool:
    return (
        item.get("format") == "google-gemini-v1"
        and item.get("type") == "reasoning.text"
        and not item.get("signature")
    )


def echo_reasoning_details(details: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The `reasoning_details` to send back: every item unchanged and in order, EXCEPT
    unsigned Gemini thought text (`google-gemini-v1` + `reasoning.text` + no signature),
    which is dropped. OpenRouter's own SDK strips exactly these on the way back
    (@openrouter/ai-sdk-provider #418 / PR #468): sent back, they cause "Corrupted thought
    signature". Gemini's continuity lives in its `reasoning.encrypted` items, which are
    always kept. Returns a NEW list; the accumulated one (telemetry) is never mutated."""
    return [d for d in details if not _is_unsigned_gemini_text(d)]


def _serialize_assistant(resp: DrainedResponse) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": resp.content or ""}
    if resp.tool_calls:
        msg["tool_calls"] = [_tool_call_to_message(tc) for tc in resp.tool_calls]
    echoed = echo_reasoning_details(resp.reasoning_details)
    if echoed:
        # Echoed back on the next turn's request, unchanged apart from the Gemini rule in
        # `echo_reasoning_details`: Gemini needs its function-call thought signatures,
        # DeepSeek needs thinking-mode continuity, and Anthropic drops thinking without
        # it. The key is omitted entirely when there's nothing to carry.
        msg["reasoning_details"] = echoed
    return msg


@dataclass
class _LoopAccumulator:
    turns: int = 0
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    tokens: TokenUsage = field(default_factory=TokenUsage)


def _add_usage(accum: TokenUsage, delta: TokenUsage) -> TokenUsage:
    return TokenUsage(
        prompt=accum.prompt + delta.prompt,
        completion=accum.completion + delta.completion,
        thinking=accum.thinking + delta.thinking,
        total=accum.total + delta.total,
    )


def run_loop(
    *,
    client: ChatClient,
    model: ModelAlias,
    system_prompt: str,
    user_prompt: str,
    tool_ctx: ToolContext,
    recorder: TelemetryRecorder,
    config: LoopConfig | None = None,
) -> LoopResult:
    """Run the tool-use loop until sentinel/finish or halt condition."""
    cfg = config or LoopConfig()
    deadline = time.monotonic() + cfg.timeout_s

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    thinking_kwargs = kwargs_for(model, effort=model.reasoning_effort)
    extra = with_provider_preferences(thinking_kwargs, model)
    # Controller ruling (DK-OS PR 3, item 9): Anthropic via OpenRouter rejects
    # `temperature` alongside `reasoning`. `thinking_kwargs` is non-empty exactly when
    # this model's reasoning/thinking kwarg is actually being sent, so that's the gate.
    reasoning_enabled = bool(thinking_kwargs)
    # Fix round 1: at effort medium, OpenRouter gives thinking about half of `max_tokens`,
    # leaving ~4k of the 8192 default for output and tool arguments. Tokens are billed on
    # use, not on the budget, and every roster window is ~1M, so doubling the ceiling when
    # reasoning is enabled is cheap insurance against truncated tool calls.
    # Fix round 2: max(), not an unconditional 16384 — a caller-set `cfg.max_tokens`
    # above 16384 must be kept, not silently lowered.
    # Fix round 3 (Minor 5): only raise when the context window can actually afford
    # it — `16384 <= ctx // 4` mirrors the same headroom fix round 1 assumed (thinking
    # taking roughly half of max_tokens, prompt/tools needing the rest of that quarter).
    # Forcing 16384 unconditionally refused EVERY call on a reasoning alias with
    # ctx <= ~18.6k (16384 alone left no room for the prompt) and silently starved a
    # 32k-ctx model by reserving half its whole window for output before a single
    # prompt token was counted.
    if reasoning_enabled and 16384 <= model.ctx // 4:
        max_tokens = max(16384, cfg.max_tokens)
    else:
        max_tokens = cfg.max_tokens
    #: True exactly when the bump above actually raised max_tokens past what the
    #: caller configured — used to annotate a context-budget LoopHalt so it reads as
    #: this fix's own headroom bump eating the window, not the prompt being too big.
    max_tokens_raised_for_reasoning = max_tokens > cfg.max_tokens
    accum = _LoopAccumulator()
    last_resp: DrainedResponse = DrainedResponse()
    # 003: streak detector for stuck-loop early exit. Disabled when threshold == 0.
    streak: StreakDetector | None = (
        StreakDetector(threshold=cfg.stuck_loop_streak_threshold)
        if cfg.stuck_loop_streak_threshold > 0
        else None
    )

    # Turns actually STARTED (a `turn_start` was recorded). A halt checked at the top of
    # an iteration fires after `accum.turns` was bumped for a turn that never ran, so this
    # — not `accum.turns` — is what a halted run reports.
    turns_started = 0
    try:
        while True:
            accum.turns += 1
            # 003: stuck-loop check FIRST (per R4). A stuck loop is a stronger
            # failure signal than running out of turns or time.
            if streak is not None and streak.is_stuck():
                raise LoopHalt(
                    "stuck_loop",
                    f"streak detector fired at turn {accum.turns - 1}: "
                    f"signature={streak.top_pattern()!r}",
                )
            if accum.turns > cfg.max_turns:
                # Not `budget_halt` — that outcome means money (`dkd.budget`'s own
                # LoopHalt raises). Running out of turns is a distinct, pre-existing
                # outcome in the engine's vocabulary (`dkify.ledger.schema.Outcome`:
                # "turn_halt — ran out of turns, which is NOT the same thing") and is
                # already valid on the wire enum. Mislabeling this as `budget_halt` is
                # what made a live max_turns halt read as a spend problem it never was.
                raise LoopHalt("turn_halt", f"exceeded max_turns={cfg.max_turns}")
            if time.monotonic() > deadline:
                raise LoopHalt("timeout", f"timeout (wall): exceeded timeout_s={cfg.timeout_s}")

            recorder.event("turn_start", turn=accum.turns)
            turns_started = accum.turns

            create_kwargs: dict[str, Any] = {
                "model": model.id,
                "messages": messages,
                "tools": TOOL_SCHEMAS,
                "tool_choice": "auto",
                "max_tokens": max_tokens,
                "stream": True,
                "stream_options": {"include_usage": True},
                **extra,
            }
            if not reasoning_enabled:
                create_kwargs["temperature"] = cfg.temperature
            try:
                stream = client.chat.completions.create(**create_kwargs)
            except LoopHalt as halt:
                if max_tokens_raised_for_reasoning and halt.outcome == "model_error":
                    raise LoopHalt(
                        halt.outcome, f"{halt} (max_tokens raised to 16384 for reasoning)"
                    ) from halt
                raise

            def _on_delta(text: str) -> None:
                recorder.event("assistant_delta", text=text)

            def _on_thinking(text: str) -> None:
                recorder.event("thinking_delta", text=text)

            resp = drain_stream(stream, on_delta=_on_delta, on_thinking=_on_thinking)
            accum.tokens = _add_usage(accum.tokens, resp.usage)
            last_resp = resp

            recorder.event(
                "assistant_message",
                content=resp.content,
                tool_calls=[
                    {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                    for tc in resp.tool_calls
                ],
                finish_reason=resp.finish_reason,
            )

            messages.append(_serialize_assistant(resp))

            if loop_should_terminate(resp):
                recorder.event(
                    "loop_termination",
                    reason="sentinel" if resp.sentinel_seen else "finish_stop",
                )
                break

            # Execute each tool call sequentially.
            for tc in resp.tool_calls:
                try:
                    args = json.loads(tc.arguments) if tc.arguments else {}
                except json.JSONDecodeError as e:
                    tool_result = f"TOOL_ARG_PARSE_ERROR: {e}"
                    ok = False
                else:
                    started = time.monotonic()
                    try:
                        tool_result = dispatch(tool_ctx, tc.name, args)
                        ok = True
                    except Exception as e:
                        tool_result = f"TOOL_ERROR: {type(e).__name__}: {e}"
                        ok = False
                    elapsed_ms = int((time.monotonic() - started) * 1000)
                    # Cap HERE, where the tool's result is returned to the loop: the
                    # capped text is both what re-enters the conversation (so it isn't
                    # re-sent at full size on every later turn) and what the streak
                    # detector and telemetry see. `result_size` records the PRE-cap
                    # length, so a truncation still shows how big the real result was.
                    result_size = len(tool_result)
                    tool_result, truncated = cap_tool_result(tool_result)
                    accum.tool_calls.append(ToolCallRecord(name=tc.name, ms=elapsed_ms, ok=ok))
                    recorder.event(
                        "tool_call" if ok else "tool_error",
                        name=tc.name,
                        arguments=tc.arguments,
                        result=tool_result[:4096],
                        elapsed_ms=elapsed_ms,
                        result_size=result_size,
                        truncated=truncated,
                    )
                    # 003: feed the streak detector when this tool call is a failure.
                    if streak is not None and _is_failure_result(tool_result, ok):
                        streak.record(tc.name, tool_result)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": tool_result,
                    }
                )
    except Exception as exc:
        if getattr(exc, "loop_progress", None) is None:
            try:
                exc.loop_progress = LoopProgress(turns=turns_started, tokens=accum.tokens)  # type: ignore[attr-defined]
            except AttributeError:  # pragma: no cover — an exception type without a __dict__
                pass
        raise

    return LoopResult(
        turns=accum.turns,
        tool_calls=accum.tool_calls,
        tokens=accum.tokens,
        final_message=last_resp.content,
        sentinel_seen=last_resp.sentinel_seen,
        top_error_pattern=streak.top_pattern() if streak is not None else None,
    )


def assemble_user_prompt(
    task_description: str,
    *,
    repo_root: Path,
    prior_attempts: tuple[Any, ...] = (),
) -> str:
    """Task description + repo-root hint + (003) optional 'What went wrong on
    prior attempts' section drawn from PriorAttemptSummary entries.

    `prior_attempts` is intentionally typed loosely (`tuple[Any, ...]`) so this
    module doesn't have to import telemetry.schema at the top level — the
    rendering is delegated to dkd.agent.prompts._render_prior_attempts which
    does the typed work.
    """
    from dkd.agent.prompts import _render_prior_attempts

    parts = [
        f"Repository root: {repo_root}",
        "",
    ]
    if prior_attempts:
        parts.append(_render_prior_attempts(prior_attempts))
    parts += [
        "Task description follows. Complete it and emit the sentinel when done.",
        "",
        "---",
        task_description,
        "---",
    ]
    return "\n".join(parts) + "\n"
