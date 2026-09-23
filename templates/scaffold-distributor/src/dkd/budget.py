"""Concurrent run-wide reservations for every provider call. [NOLOG]

Unknown prices fail closed under a configured cap. Lost usage retains the full
reservation: an interrupted response is not evidence that a call was free.
"""
from __future__ import annotations

import json
import math
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from dkd.agent.loop import LoopHalt

#: Characters of ASCII text per token. No tokenizer is used: `tiktoken` is a dependency
#: but downloads its vocabulary on first use (a network call), and its vocabulary is
#: OpenAI's, not the Anthropic/DeepSeek/Gemini one the call will actually be billed on.
#:
#: Measured against a real tokenizer (o200k_base), this alone over-counts prose, code,
#: CJK and tool-call schemas (safe: an over-count only refuses a call that would have
#: fitted) but UNDER-counts dense, low-entropy content — emoji, short-key JSON, numeric
#: arrays, digit CSV, hex hashes, base64 — by up to ~2x. That is exactly the shape of
#: tool output a coding agent reads, so `estimate_tokens` below does not rely on this
#: constant alone; see its docstring for the floor that covers that gap.
CHARS_PER_TOKEN = 3.0
#: Per-request overhead the JSON dump does not show: role markers, tool-call framing.
FRAMING_TOKENS = 256


def estimate_tokens(text: str) -> int:
    """A conservative token count for `text`, the larger of two independent estimates:

    - the character heuristic: ASCII at CHARS_PER_TOKEN, anything else at one token
      per character (CJK and emoji tokenize at >= 1 token per char, so dividing them
      by CHARS_PER_TOKEN would under-count them).
    - a byte floor: ceil(UTF-8 bytes / 2), which raises the estimate for dense,
      low-entropy content (hex, base64, digit-heavy JSON/CSV, emoji) that the character
      heuristic alone under-counts by up to ~2x against a real tokenizer. Because UTF-8
      bytes equal character count for any ASCII text, this floor applies uniformly to
      ALL ASCII content, prose and code included, not only to dense payloads — length
      alone cannot tell "dense" from "prose" apart. That only ever pushes the estimate
      up, never down, so it stays a safe (over-counting) bound.

    Neither term is an exact token count for any specific tokenizer; this is a
    deliberately conservative bound, not a prediction."""
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other = len(text) - ascii_chars
    char_heuristic = math.ceil(ascii_chars / CHARS_PER_TOKEN) + other
    byte_floor = math.ceil(len(text.encode("utf-8")) / 2)
    return max(char_heuristic, byte_floor)


class Budget:
    def __init__(self, limit=None, prices=None, state_path=None):
        if limit is not None and (not math.isfinite(limit) or limit < 0):
            raise ValueError("budget must be nonnegative")
        self.limit = limit
        self.prices = prices or {}
        self.spent = 0.0
        self.reserved = 0.0
        self.lock = threading.Lock()
        self.state_path = Path(state_path) if state_path is not None else None

    @contextmanager
    def _locked(self):
        """Serialize reservations across threads and process siblings. [NOLOG]"""
        with self.lock:
            if self.state_path is None:
                yield
                return
            import fcntl
            import os
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            with self.state_path.open('a+', encoding='utf-8') as state:
                fcntl.flock(state.fileno(), fcntl.LOCK_EX)
                try:
                    state.seek(0)
                    raw = state.read()
                    if raw:
                        try:
                            saved = json.loads(raw)
                            values = (saved['spent'], saved['reserved'])
                            if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values):
                                raise ValueError('invalid usage')
                            saved_limit = saved['limit']
                            if saved_limit is not None:
                                if not math.isfinite(saved_limit) or saved_limit < 0:
                                    raise ValueError('invalid limit')
                                self.limit = min(self.limit, saved_limit) if self.limit is not None else saved_limit
                            self.spent, self.reserved = values
                        except (ValueError, KeyError, TypeError) as exc:
                            raise LoopHalt('budget_halt', 'Invalid shared budget state; refusing spend') from exc
                    yield
                    state.seek(0)
                    state.truncate()
                    json.dump({'schema':'dk.budget.v1','limit':self.limit,
                               'spent':self.spent,'reserved':self.reserved}, state)
                    state.flush()
                    os.fsync(state.fileno())
                finally:
                    fcntl.flock(state.fileno(), fcntl.LOCK_UN)

    def reserve(self, alias, prompt, output):
        with self._locked():
            price = self.prices.get(alias)
            if price is None:
                if self.limit is not None:
                    raise LoopHalt("budget_halt", f"Unknown price for {alias}; cannot enforce budget")
                return None
            if any(not math.isfinite(v) or v < 0 for v in (price.prompt, price.completion, price.thinking, prompt, output)):
                raise LoopHalt("budget_halt", "Invalid price or usage bound")
            bound = (prompt * price.prompt + output * max(price.completion, price.thinking)) / 1_000_000
            if self.limit is not None and self.spent + self.reserved + bound > self.limit:
                raise LoopHalt("budget_halt", "Insufficient remaining budget for bounded provider call")
            self.reserved += bound
            return bound

    def settle(self, reservation, alias, usage):
        if reservation is None:
            return
        cost = reservation
        if usage is not None:
            price = self.prices[alias]
            prompt = getattr(usage, 'prompt_tokens', None)
            completion = getattr(usage, 'completion_tokens', None)
            if (type(prompt) is int and type(completion) is int and prompt >= 0 and completion >= 0):
                # Completion includes reasoning tokens in OpenAI-compatible usage.
                cost = (prompt * price.prompt + completion * max(price.completion, price.thinking)) / 1_000_000
        with self._locked():
            self.reserved = max(0.0, self.reserved - reservation)
            self.spent += cost
        return cost

    def client(self, client, model):
        accounting = SimpleNamespace(cost_usd=0.0, complete=True)
        def settle(reservation, usage):
            cost = self.settle(reservation, model.alias, usage)
            observed = (getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None))
            if cost is None or any(type(n) is not int or n < 0 for n in observed):
                accounting.complete = False
            if cost is not None:
                accounting.cost_usd += cost
        def create(**kwargs):
            output = kwargs.get('max_tokens', kwargs.get('max_completion_tokens', 8192))
            if type(output) is not int or output < 1:
                raise LoopHalt('budget_halt', 'Output limit must be a positive integer')
            kwargs['max_tokens'] = output
            if kwargs.get('stream'):
                kwargs['stream_options'] = {**kwargs.get('stream_options', {}), 'include_usage': True}
            # Tokens, not bytes: ctx is a token count. The whole payload is measured, so
            # tool schemas and extra_body count, not only the prose.
            prompt = estimate_tokens(json.dumps(kwargs, ensure_ascii=False)) + FRAMING_TOKENS
            if prompt + output > model.ctx:
                raise LoopHalt('model_error',
                               f'Context budget exceeded for {model.alias}: ~{prompt} prompt '
                               f'tokens + {output} max_tokens > ctx {model.ctx} tokens')
            reservation = self.reserve(model.alias, prompt, output)
            try:
                response = client.chat.completions.create(**kwargs)
            except BaseException as exc:
                # An integer HTTP `status_code` means the provider rejected the request
                # before generating anything — a 429, a 400, an auth failure — so no
                # tokens were ever billed and the reservation settles at 0. Anything
                # else (a dropped connection, a timeout, no response at all) is not
                # evidence the call was free; keep the conservative full charge.
                status = getattr(exc, "status_code", None)
                if type(status) is int:
                    settle(reservation, SimpleNamespace(prompt_tokens=0, completion_tokens=0))
                else:
                    settle(reservation, None)
                raise
            if not kwargs.get('stream'):
                settle(reservation, getattr(response, 'usage', None))
                return response
            def chunks():
                usage = None
                try:
                    for chunk in response:
                        usage = getattr(chunk, 'usage', None) or usage
                        yield chunk
                finally:
                    settle(reservation, usage)
                    close = getattr(response, 'close', None)
                    if close:
                        close()
            return chunks()
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)), accounting=accounting)
