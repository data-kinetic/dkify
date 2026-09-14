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
            # UTF-8 byte count plus framing is a conservative token upper bound;
            # include schemas/tool definitions, not only prose.
            payload = kwargs
            prompt = len(json.dumps(payload, ensure_ascii=False).encode()) + 256
            if prompt + output > model.ctx:
                raise LoopHalt('model_error', f'Context budget exceeded for {model.alias}')
            reservation = self.reserve(model.alias, prompt, output)
            try:
                response = client.chat.completions.create(**kwargs)
            except BaseException:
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
