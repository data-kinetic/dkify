"""A direct-provider (dkd) run keeps its thinking tokens on the way up (DKOSPLAT-89).

dkd tracks reasoning per run. `dkd.agent.streaming._usage_from` splits an OpenAI-shaped
`completion_tokens_details.reasoning_tokens` out of `completion_tokens`, so its buckets are
already disjoint (`completion` excludes `thinking`, the ledger's rule, see `TokenUsage`).
The direct child (`python -m dkify.runtime.direct`) reported only `prompt_tokens` and
`completion_tokens`, and `DirectIntegration.parse_envelope` rebuilt the `Envelope` from
those two. The parent's ledger record therefore held the visible-only completion with
`thinking=None`, which `TokenUsage` reads as "split unknown, completion is the whole
output", and the reasoning was lost.

Only the provider client is faked. The streaming drain, `_usage_from`, the budget, the
child's report line, the parent's parser and the ledger are all real.

Tags: `[NOLOG]`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import dkify
from dkify.ledger import Ledger
from dkify.ledger.schema import TokenUsage, output_tokens
from dkify.runtime.direct import DirectIntegration

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "templates/scaffold-distributor/src"

PROMPT, VISIBLE, REASONING = 1000, 200, 300
#: OpenAI/OpenRouter usage, the shape dkd's providers stream: `completion_tokens` INCLUDES
#: the reasoning reported beside it.
PROVIDER_USAGE = {
    "prompt_tokens": PROMPT,
    "completion_tokens": VISIBLE + REASONING,
    "completion_tokens_details": {"reasoning_tokens": REASONING},
    "total_tokens": PROMPT + VISIBLE + REASONING,
}

#: Runs the real direct child with one fake provider call that streams a done result and
#: then the usage in argv[1]. Everything below `_client_for` is dkd's own code.
FAKE_PROVIDER = r'''
import json, runpy, sys
from types import SimpleNamespace
import dkd.agent.executor as executor

usage = SimpleNamespace(**json.loads(sys.argv[1]))
answer = "DK_RESULT_V1:" + json.dumps({"ok": True, "outcome": "done", "summary": "planned"})


class Completions:
    def create(self, **kwargs):
        assert kwargs.get("stream"), "dkd streams every provider call"
        delta = SimpleNamespace(content=answer + "\n<<DKD_COMPLETE>>", tool_calls=[],
                                reasoning_content=None)
        return iter([SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")],
                                     usage=None),
                     SimpleNamespace(choices=[], usage=usage)])


executor._client_for = lambda config, provider: SimpleNamespace(
    chat=SimpleNamespace(completions=Completions()))
sys.argv = ["dkify.runtime.direct"]
runpy.run_module("dkify.runtime.direct", run_name="__main__", alter_sys=True)
'''


def _direct_project(tmp_path: Path) -> Path:
    (tmp_path / ".dk").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "templates/scaffold/distributor.yaml", tmp_path / ".dk/distributor.yaml")
    # A priced lane, so the metered budget lets the one call through.
    shutil.copyfile(ROOT / "templates/scaffold/prices.yaml", tmp_path / ".dk/prices.yaml")
    return tmp_path


def _central_runtime(tmp_path: Path, monkeypatch) -> Path:
    import venv

    generation = tmp_path / "central-generation"
    venv.EnvBuilder(with_pip=False, symlinks=True, system_site_packages=True).create(generation)
    site = next((generation / "lib").glob("python*/site-packages"))
    shutil.copytree(SRC / "dkd", site / "dkd")
    monkeypatch.setattr("dkify.dkd_runtime.ready", lambda: generation)
    return generation


def _offline_keys(monkeypatch) -> None:
    for name in ("OPENROUTER_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(name, "offline-test-value")


# ---------- child → parent: the report line ----------

def test_the_direct_child_reports_the_thinking_dkd_tracked(tmp_path, monkeypatch):
    _direct_project(tmp_path)
    _offline_keys(monkeypatch)
    payload = {"command": "dk-plan", "body": "Make a plan", "arguments": "", "run_id": "child",
               "result_path": str(tmp_path / ".dk/runs/child/result.json"), "model": "mid",
               "budget_usd": 1, "budget_scope": "child", "timeout_s": 30, "result_schema": None}
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        [str(Path(dkify.__file__).resolve().parents[1]), str(SRC)])}

    child = subprocess.run([sys.executable, "-P", "-c", FAKE_PROVIDER, json.dumps(PROVIDER_USAGE)],
                           input=json.dumps(payload), text=True, capture_output=True,
                           cwd=tmp_path, env=env, timeout=60)

    assert child.returncode == 0, child.stderr
    report = json.loads(child.stdout.splitlines()[-1])
    assert (report["prompt_tokens"], report["completion_tokens"], report["thinking_tokens"]) == (
        PROMPT, VISIBLE, REASONING)


# ---------- parent: the envelope ----------

def test_the_envelope_carries_the_child_thinking():
    line = json.dumps({"cost_usd": 0.007, "prompt_tokens": PROMPT, "completion_tokens": VISIBLE,
                       "thinking_tokens": REASONING, "turns": 1})

    envelope = DirectIntegration().parse_envelope("noise\n" + line, "", 0)

    assert envelope.ok
    assert (envelope.prompt_tokens, envelope.completion_tokens, envelope.thinking_tokens) == (
        PROMPT, VISIBLE, REASONING)


def test_a_report_without_thinking_leaves_it_unknown():
    """A report line with no `thinking_tokens` (one written before this field) parses as
    it always did: the counts it has, and thinking unknown rather than zero."""
    line = json.dumps({"cost_usd": 0.0, "prompt_tokens": PROMPT, "completion_tokens": VISIBLE,
                       "turns": 1})

    envelope = DirectIntegration().parse_envelope(line, "", 0)

    assert (envelope.prompt_tokens, envelope.completion_tokens) == (PROMPT, VISIBLE)
    assert envelope.thinking_tokens is None


# ---------- through invoke, into the ledger ----------

def test_a_direct_run_records_its_thinking_in_the_ledger(tmp_path, monkeypatch):
    """The real `DirectIntegration` argv, environment and stdin, run by the central
    runtime's interpreter; only the provider call is faked."""
    from dkify.runtime.invoke import run_headless

    _direct_project(tmp_path)
    _central_runtime(tmp_path, monkeypatch)
    _offline_keys(monkeypatch)
    real = DirectIntegration.headless_invoke

    def with_fake_provider(self, spec):
        argv = real(self, spec)
        assert argv.argv[1:] == ["-P", "-m", "dkify.runtime.direct"]
        return replace(argv, argv=[argv.argv[0], "-P", "-c", FAKE_PROVIDER, json.dumps(PROVIDER_USAGE)])

    monkeypatch.setattr(DirectIntegration, "headless_invoke", with_fake_provider)

    done = run_headless("dkd", "dk-plan", project_root=tmp_path, body="Prepare a plan",
                        model="mid", budget_usd=1, timeout_s=60, finalize_export=False)

    assert done.run.outcome == "done", done.stderr
    assert done.run.tokens == TokenUsage(prompt=PROMPT, completion=VISIBLE, thinking=REASONING)
    # Every token once: the provider's total, and its billed output.
    assert done.run.tokens.total == PROVIDER_USAGE["total_tokens"]
    stored = Ledger(tmp_path).load(done.run.run_id)
    assert stored["tokens"] == {"prompt": PROMPT, "completion": VISIBLE, "thinking": REASONING}
    assert output_tokens(stored["tokens"]) == PROVIDER_USAGE["completion_tokens"]
