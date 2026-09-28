"""#435: the declared-output rule dkd shares with the dkify engine, standalone.

dkd reads the engine's verdict (`untouched_declared` on the run it executed) and prints the
same warning the engine's `implement run` does. The rule itself (`dkd.declared_outputs`)
must work with dkd installed alone, so nothing here imports dkify.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import dkd.cli as cli_mod
from dkd import declared_outputs as rule
from dkd.agent.executor import ExecuteResult
from dkd.router import RouteDecision
from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now

SRC = Path(__file__).resolve().parents[2] / "templates" / "scaffold-distributor" / "src"


def test_the_rule_and_its_dkd_callers_import_without_dkify():
    """dkify is blocked outright: the rule, the rollback scope and the CLI must still load."""
    code = ("import sys; sys.modules['dkify'] = None; "
            "import dkd.declared_outputs, dkd.git.rollback, dkd.cli; "
            "print(dkd.declared_outputs.rejects(['a'], ['b']))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=False, env={**os.environ, "PYTHONPATH": str(SRC)})
    assert out.returncode == 0 and out.stdout.strip() == "True", out.stderr


@pytest.mark.parametrize("declared, touched, rejects, untouched", [
    (["src/env.ts", "package.json"], ["src/env.ts"], False, ["package.json"]),   # T107
    (["src/env.ts", "package.json"], ["src/other.ts"], True, ["src/env.ts", "package.json"]),
    (["src/env.ts", "package.json"], ["src/env.ts", "package.json"], False, []),
    (["src/ui/"], ["src/ui/table.tsx"], False, []),
    (["src/a"], ["src/ab.ts"], True, ["src/a"]),
    ([], ["src/anything.ts"], False, []),
])
def test_reject_only_when_no_declared_output_was_touched(declared, touched, rejects, untouched):
    assert rule.rejects(declared, touched) is rejects
    assert rule.untouched(declared, touched) == untouched


def test_the_warning_line():
    assert rule.warning("T088", ["test/support/env.ts"]) == \
        "T088 landed; declared but unchanged: test/support/env.ts"


def _result(outcome: str, untouched: list[str]) -> ExecuteResult:
    now = utc_now()
    run = Run(run_id="r-T088", task_id="T088", feature="x",
              model=ModelRef(alias="mid", id="v/mid", provider="openrouter"),
              started_at=now, ended_at=now, turns=1, tool_calls=[], tokens=TokenUsage(),
              files_touched=[], gates=[], outcome=outcome, untouched_declared=untouched)
    decision = RouteDecision(task_id="T088", alias="mid", predicate="kind",
                             matched_value=None, explanation="test")
    return ExecuteResult(run_id=run.run_id, run=run, outcome=outcome, commit_sha=None,
                         impl_decision=decision, reviewer_decision=decision)


def test_dkd_prints_the_warning_for_a_done_run(capsys, monkeypatch):
    from rich.console import Console
    monkeypatch.setattr(cli_mod, "console", Console(width=200, force_terminal=False))
    cli_mod._print_untouched_declared(_result("done", ["test/support/env.ts"]))
    cli_mod._print_untouched_declared(_result("done", []))
    cli_mod._print_untouched_declared(_result("gate_failed", ["x.ts"]))
    out = capsys.readouterr().out
    assert out.count("warning:") == 1
    assert "T088 landed; declared but unchanged: test/support/env.ts" in out


def test_a_run_record_without_the_field_still_loads():
    """Records written before #435 have no `untouched_declared`; the default keeps them valid."""
    now = utc_now()
    run = Run(run_id="r", task_id="T1", feature="x",
              model=ModelRef(alias="mid", id="v/mid", provider="openrouter"),
              started_at=now, ended_at=now, turns=0, tool_calls=[], tokens=TokenUsage(),
              files_touched=[], gates=[], outcome="done")
    assert run.to_json_dict()["untouched_declared"] == []
