"""Runtime-only direct API adapter; scaffold agent surfaces remain unchanged. [NOLOG]"""
from __future__ import annotations
import json
from dataclasses import replace
import hashlib
from pathlib import Path
import sys

from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, Tier, UnsupportedInvocation


class DirectIntegration:
    capabilities = Capabilities(tier=Tier.B, headless=True, structured_stdout=True, budget_flag=True)
    cli_binary = "dkd"
    #: #373: no idle stop, even when `execution.idle_timeout_s` is set. The child runs
    #: dkd's provider loop in-process, bounded by its own per-task wall clock.
    idle_timeout_supported = False

    def headless_invoke(self, spec):
        from dkify.distributor import _engine_env, validate_runtime_abi
        from dkify.dkd_runtime import ready
        root = spec.cwd or Path.cwd()
        from dkify.pin import require

        require(root)
        venv = ready()
        if venv is None:
            raise UnsupportedInvocation("Direct API runtime is not bootstrapped; run dkify distributor bootstrap")
        python = venv / "bin/python"
        try:
            validate_runtime_abi(venv)
        except ValueError as exc:
            raise UnsupportedInvocation(str(exc)) from exc
        if not spec.model:
            raise UnsupportedInvocation("Direct API execution requires an explicit model alias")
        env = _engine_env(venv)
        payload = {"command": spec.command, "body": spec.body, "arguments": spec.arguments,
                   "model": spec.model, "run_id": spec.run_id, "budget_usd": spec.budget_usd,
                   "result_path": str(spec.result_path), "timeout_s": spec.timeout_s,
                   "result_schema": spec.result_schema}
        payload["budget_scope"] = spec.budget_scope or spec.run_id
        return ArgvSpec([str(python), "-P", "-m", "dkify.runtime.direct"], cwd=root,
                        env={k: env[k] for k in ("PYTHONPATH", "DKIFY_ENGINE_PATHS", "DKIFY_PYTHON")},
                        stdin=json.dumps(payload))

    def parse_envelope(self, stdout, stderr, returncode):
        try:
            data = json.loads(stdout.splitlines()[-1])
            return Envelope(ok=returncode == 0, exit_code=returncode,
                            total_cost_usd=data.get("cost_usd"), prompt_tokens=data.get("prompt_tokens"),
                            completion_tokens=data.get("completion_tokens"), turns=data.get("turns"))
        except (ValueError, IndexError, AttributeError):
            return Envelope(ok=False, exit_code=returncode, note="direct provider usage unavailable")

    def tool_calls(self, record, project_root):
        """This run's tool calls, from dkd's own transcript (DKOSPLAT-87).

        dkd's provider loop appends one `tool_call` or `tool_error` event per call to
        `.dk/telemetry/runs/<run_id>.transcript.jsonl`, carrying the raw arguments and
        the first 4KB of the result. The reader keeps the tool's name and, for a read
        (`read_file`), its `path` and integer `start`/`end`. A `run_bash` command goes
        through `shell_reads` for the plain reads in it. Everything else is dropped as it
        is parsed. [PRIVY] [NOLOG]
        """
        from dkify.agents.runtime import ToolCall, ToolLog, Unmeasured, line_span
        from dkify.agents.shell_reads import shell_reads

        name = f"{record.get('run_id')}.transcript.jsonl"
        path = Path(project_root) / ".dk/telemetry/runs" / name
        if not path.is_file():
            raise Unmeasured(f"dkd's transcript .dk/telemetry/runs/{name} is not in this project")
        calls = []
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict) or event.get("type") not in ("tool_call", "tool_error"):
                    continue
                data = event.get("data") if isinstance(event.get("data"), dict) else {}
                tool = str(data.get("name") or "")
                try:
                    args = json.loads(data.get("arguments") or "{}")
                except (TypeError, ValueError):
                    args = {}
                target = args.get("path") if isinstance(args, dict) else None
                if "read" in tool.lower() and isinstance(target, str) and target:
                    calls.append(ToolCall(tool, target, line_span(args.get("start"), args.get("end"))))
                elif tool == "run_bash":
                    # Run from the repo root, so its relative paths match `read_file`'s.
                    command = args.get("cmd") if isinstance(args, dict) else None
                    found = shell_reads(command if isinstance(command, str) else "")
                    calls.append(ToolCall(tool, shell=True, shell_reads=found.reads,
                                          shell_partial=found.partial,
                                          classified=found.classified))
                else:
                    calls.append(ToolCall(tool))
        return ToolLog("dkd transcript", tuple(calls))


def main():
    from dkify.pin import require

    require(Path.cwd())
    from dkd.budget import Budget
    from dkd.config import DistributorConfig
    from dkd.pipeline_adapter import ProviderInvocation
    from dkd.router import RouteDecision
    from dkd.score import load_default_prices
    from dkd.tasks import Task
    from dkify.runtime.result import result_instruction
    from dkify.agents.runtime import InvocationSpec
    from dkify.distributor import distributor_config
    data = json.load(sys.stdin)
    root = Path.cwd()
    config = DistributorConfig.load(root / distributor_config(root)["config_path"])
    # 0 (or none) is `execution.timeout_s: 0`, the wall clock disabled (#373): the loop
    # keeps dkd's own per-task cap rather than stopping at once.
    timeout = data.get("timeout_s") or config.policy.per_task_timeout_s
    if type(timeout) is not int or timeout < 1:
        raise ValueError("Direct timeout must be a positive integer")
    config = replace(config, policy=replace(config.policy, per_task_timeout_s=min(timeout, config.policy.per_task_timeout_s)))
    spec = InvocationSpec(command=data["command"], body=data["body"], run_id=data["run_id"],
                          result_path=Path(data["result_path"]), cwd=root, model=data["model"],
                          result_schema=data.get("result_schema"), arguments=data["arguments"],
                          timeout_s=timeout, budget_scope=data["budget_scope"])
    body = spec.body + "\n" + spec.arguments + "\n" + result_instruction(spec)
    task = Task(task_id="PHASE", feature="direct", kind="code", phase_label=spec.command,
                parallelizable=False, description=body)
    route = RouteDecision(task.task_id, spec.model, "marker", spec.model, "shared routing decision")
    limit = data["budget_usd"] if data["budget_usd"] is not None else config.policy.budget_usd_per_run
    scope = hashlib.sha256(data["budget_scope"].encode()).hexdigest()
    budget = Budget(limit, load_default_prices(root), state_path=root / ".dk/telemetry/budgets" / f"{scope}.json")
    # A review invocation here is a normal structured prompt. ProviderInvocation's
    # special reviewer is for dkd's independently selected family reviewer only.
    invocation = ProviderInvocation(config, task, budget, route, route)
    result = invocation("dkd", spec.command, project_root=root, body=body, run_id=spec.run_id, raw_prompt=True)
    print(json.dumps({"cost_usd": result.run.cost_actual_usd,
                      "budget": {"scope": data["budget_scope"], "limit_usd": limit, "enforcement": "metered-reservations"},
                      "prompt_tokens": result.run.tokens.prompt,
                      "completion_tokens": result.run.tokens.completion,
                      "turns": result.run.turns}))
    return 0 if result.run.outcome in {"done", "blocked", "deferred"} else 1


def report_failure(exc: BaseException) -> None:
    """What the child says on stderr when it dies. A function so it can be tested.

    TWO CASES, and the split is the point:

    * A MISSING IMPORT is named. It is an environment fault, not a provider one
      (D025 draws the same line for gates): the child runs in
      the central dkd runtime, and if `distributor bootstrap` has not installed the
      provider SDKs it dies here. A module name is a package name — it carries none
      of the credential or request content the redaction protects. Reported bare
      this was indistinguishable from a provider failure: the parent recorded
      `model_error`, stderr said `ModuleNotFoundError` and nothing else.
    * ANYTHING ELSE is redacted to its type. Provider errors can contain credentials
      or request content, and the type alone cannot. [NOLOG]
    """
    from dkify.pin import PinRefusal

    if isinstance(exc, PinRefusal):
        print(str(exc), file=sys.stderr)
        return
    if isinstance(exc, ModuleNotFoundError):
        print(f"ModuleNotFoundError: {exc.name} — is the central dkd runtime "
              f"bootstrapped? (dkify distributor bootstrap)", file=sys.stderr)
        return
    print(type(exc).__name__, file=sys.stderr)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        from dkify.pin import PinRefusal

        report_failure(exc)
        raise SystemExit(3 if isinstance(exc, PinRefusal) else 1)
