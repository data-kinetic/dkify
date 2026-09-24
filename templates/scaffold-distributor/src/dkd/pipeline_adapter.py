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
from dkd.errors import MAX_ERROR_CHARS, classify_outcome, describe_error
from dkd.retry import with_retry
from dkd.telemetry.recorder import open_recorder, redact
from dkd.verify.reviewer import ReviewerContractError, ReviewTrace, review

#: The saved reviewer reply is model output, not a secret, but it is still redacted and
#: capped: a judge that echoes the whole diff back must not grow `.dk/runs` unbounded.
RAW_RESPONSE_CAP = 16_384
RAW_RESPONSE_NAME = 'reviewer-response.txt'


def _save_raw_responses(root: Path, rid: str, trace: ReviewTrace) -> str | None:
    """Write every raw reviewer reply to the review run's directory; return its
    project-relative path, or None when there was no reply to save."""
    if not trace.raw_responses:
        return None
    parts = []
    contract = [a for a in trace.attempts if a.get('kind') == 'contract']
    for i, text in enumerate(trace.raw_responses, 1):
        mode = contract[i - 1]['mode'] if i <= len(contract) else 'unknown'
        parts.append(f'--- attempt {i} ({mode}) ---\n{text}\n')
    body = redact(''.join(parts))
    if len(body) > RAW_RESPONSE_CAP:
        body = body[:RAW_RESPONSE_CAP] + f'\n[truncated to {RAW_RESPONSE_CAP} chars]\n'
    rel = f'.dk/runs/{rid}/{RAW_RESPONSE_NAME}'
    (root / rel).write_text(body, encoding='utf-8')
    return rel


class ProviderInvocation:
    def __init__(self, config, task, budget, impl_decision, reviewer_decision, prior_attempts=()):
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
        trace = ReviewTrace() if is_review else None
        cause = None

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
                self.verdict = review(client, reviewer_model=model, trace=trace,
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
                        user_prompt=prompt, tool_ctx=ToolContext(repo_root=root, sandbox=self.config.sandbox),
                        recorder=recorder, config=LoopConfig(timeout_s=self.config.policy.per_task_timeout_s,
                            stuck_loop_streak_threshold=self.config.policy.stuck_loop_streak_threshold))
                result = read_result(result_path, lr.final_message, run_id=rid, command=command)
                run.tokens = TokenUsage(prompt=lr.tokens.prompt, completion=lr.tokens.completion, thinking=lr.tokens.thinking)
                run.turns = lr.turns
            else:
                raise ValueError(f'Unsupported provider command: {command}')
            run.outcome = result.outcome
            run.blockers = result.blockers
        except LoopHalt as exc:
            run.outcome, run.error = exc.outcome, str(exc)
            result = Result(run_id=rid, command=command, ok=False, outcome=exc.outcome,
                            summary=f"Provider execution stopped: {exc.outcome}", channel="file")
        except ReviewerContractError as exc:
            # The reviewer answered, but not with a usable verdict (twice). That is not a
            # provider outage, so it is not `model_error`: the run reports `no_result`
            # ("ran, reported nothing recognisable") and the cause says why.
            cause = exc.cause
            run.outcome = 'no_result'
            run.error = f'{cause}: ' + redact(' '.join(str(exc).split()))[:MAX_ERROR_CHARS]
            result = Result(run_id=rid, command=command, ok=False, outcome='no_result',
                            summary=f'Reviewer contract error: {run.error}', channel='file')
        except Exception as exc:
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
        review_record = None
        if trace is not None:
            if cause is None and run.outcome != 'done':
                cause = run.outcome
            review_record = {**trace.to_dict(), 'cause': cause, 'message': run.error,
                             'raw_response_path': _save_raw_responses(root, rid, trace)}
            if not result.ok:
                result.payload = {'reviewer_failure': review_record}
        run.result = asdict(result)
        if review_record is not None:
            run.result['review'] = review_record
        result_path.write_text(result.to_json())
        if not is_review:
            self.last_run = run
        return Completed(run=run, result=result, argv=[])
