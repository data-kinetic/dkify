"""Direct-provider invocation under dkify's verified lifecycle. [NOLOG]

This adapter never commits, rolls back, ticks tasks, or runs gates.
"""
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from dkd.agent.loop import LoopConfig, LoopHalt, assemble_user_prompt, run_loop
from dkd.agent.prompts import system_prompt
from dkd.agent.tools import ToolContext
from dkd.errors import classify_outcome, describe_error
from dkd.retry import with_retry
from dkd.telemetry.recorder import open_recorder
from dkd.verify.reviewer import review


def _record_progress(run, exc, token_usage) -> None:
    """A run that ended in a halt or an error still records the turns and tokens it used.

    `run_loop` attaches `loop_progress` to whatever leaves it; before, only a completed
    loop set `run.turns`/`run.tokens`, so every stuck_loop, budget_halt, timeout and
    model_error record read `turns: 0` and no tokens. An error raised before the loop
    started (client creation, the review path) carries none and is left as it was.
    """
    progress = getattr(exc, "loop_progress", None)
    if progress is None:
        return
    run.turns = progress.turns
    run.tokens = token_usage(prompt=progress.tokens.prompt, completion=progress.tokens.completion,
                             thinking=progress.tokens.thinking)


class ProviderInvocation:
    def __init__(self, config, task, budget, impl_decision, reviewer_decision, prior_attempts=(),
                 gate_root=None):
        # A worktree task's tools borrow the main checkout's venv, as its gates do.
        self.gate_root = gate_root
        self.config, self.task, self.budget = config, task, budget
        self.impl_decision, self.reviewer_decision = impl_decision, reviewer_decision
        self.prior_attempts = prior_attempts
        self.last_run = None
        self.verdict = None

    def __call__(self, agent, command, *, project_root, **kwargs):
        from dkify.ledger import Run, TokenUsage, make_run_id, utc_now
        from dkify.runtime.invoke import Completed
        from dkify.runtime.result import Result, read_result
        from dkd.agent.executor import _client_for, _diff_since
        root = Path(project_root)
        is_review = command == 'dk.review' and not kwargs.get('raw_prompt')
        decision = self.reviewer_decision if is_review else self.impl_decision
        model = self.config.registry.get(decision.alias)
        rid = kwargs.get('run_id') or make_run_id(command, agent)
        run = Run(run_id=rid, command=command, agent=agent, model_alias=model.alias,
                  model_id=model.id, started_at=utc_now(), parent_run_id=kwargs.get('parent_run_id'))
        result = Result(run_id=rid, command=command)
        result_path = root / '.dk/runs' / rid / 'result.json'
        result_path.parent.mkdir(parents=True, exist_ok=True)
        client = None
        # A retry happens before `open_recorder` below is entered (client creation and
        # its retries both precede the recorder for the review path, which has none at
        # all). This box lets `_on_retry` find whichever recorder is live when a retry
        # actually fires, without forcing recorder-open earlier than it is today.
        recorder_box = SimpleNamespace(recorder=None)

        def _on_retry(kind: str, attempt: int, error_text: str) -> None:
            if recorder_box.recorder is not None:
                recorder_box.recorder.event("retry", kind=kind, attempt=attempt, error=error_text)

        try:
            # Retry sits INSIDE the budget wrapper: one logical call, one reservation,
            # however many transient failures it took to get an answer.
            client = self.budget.client(
                with_retry(_client_for(self.config, model.provider), self.config.policy.retry,
                           on_retry=_on_retry),
                model)
            if is_review:
                body = kwargs.get('body', '')
                context = json.loads(body.split('\n\nTask context:\n', 1)[1])
                self.verdict = review(client, reviewer_model=model,
                    prompt=body + '\nObserved task-owned diff:\n' + _diff_since(root, context['base_revision'], context['files']))
                result = Result(run_id=rid, command=command, ok=True, outcome='done',
                                payload={k:v for k,v in asdict(self.verdict).items()
                                         if k in ('score','approved','blockers','nits')}, channel='file')
            elif command == 'dk-implement' or kwargs.get('body'):
                prompt = assemble_user_prompt(kwargs.get("body") or self.task.description, repo_root=root,
                                              prior_attempts=self.prior_attempts)
                prompt += ('\nDo not commit or tick tasks. Before the completion sentinel, write '
                           f'{result_path} as JSON with schema="dk.result.v1", ok boolean, '
                           'outcome="done" or "blocked", summary string, blockers string array. '
                           'Report blocked work honestly; never infer success from partial work.')
                with open_recorder(root / '.dk/telemetry/runs', rid) as recorder:
                    recorder_box.recorder = recorder
                    lr = run_loop(client=client, model=model,
                        system_prompt=system_prompt(self.task, principles_path=root/'.dk/memory/principles.md'),
                        user_prompt=prompt, tool_ctx=ToolContext(repo_root=root, sandbox=self.config.sandbox,
                                                             gate_root=self.gate_root),
                        recorder=recorder, config=LoopConfig(timeout_s=self.config.policy.per_task_timeout_s,
                            stuck_loop_streak_threshold=self.config.policy.stuck_loop_streak_threshold))
                # Recorded BEFORE the result is read: the loop's turns and tokens are real
                # even when reading or coercing its result then fails.
                run.tokens = TokenUsage(prompt=lr.tokens.prompt, completion=lr.tokens.completion,
                                        thinking=lr.tokens.thinking)
                run.turns = lr.turns
                result = read_result(result_path, lr.final_message, run_id=rid, command=command)
            else:
                raise ValueError(f'Unsupported provider command: {command}')
            run.outcome = result.outcome
            run.blockers = result.blockers
        except LoopHalt as exc:
            _record_progress(run, exc, TokenUsage)
            run.outcome, run.error = exc.outcome, str(exc)
            result = Result(run_id=rid, command=command, ok=False, outcome=exc.outcome,
                            summary=f"Provider execution stopped: {exc.outcome}", channel="file")
        except Exception as exc:
            _record_progress(run, exc, TokenUsage)
            detail = describe_error(exc)
            # Minor 8: a missing credential or a 401/402/403 is a config/auth problem, not
            # the model's — `classify_outcome` keeps those out of `model_error` so escalation
            # (which retries `model_error` on a pricier model) doesn't burn the whole chain
            # on a bad key no model swap fixes. `describe_error`'s text is unaffected.
            outcome = classify_outcome(exc)
            run.outcome, run.error = outcome, detail
            result = Result(run_id=rid, command=command, ok=False, outcome=outcome,
                            summary=f'Provider execution failed: {detail}', channel='file')
        if client is not None:
            run.cost_actual_usd = client.accounting.cost_usd if client.accounting.complete else None
            run.cost_estimate_usd = client.accounting.cost_usd if not client.accounting.complete else None
        run.ended_at = utc_now()
        run.result = asdict(result)
        result_path.write_text(result.to_json())
        if not is_review:
            self.last_run = run
        return Completed(run=run, result=result, argv=[])
