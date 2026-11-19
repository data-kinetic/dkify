"""dk#724: the `dkify eval` verbs, end to end through the CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from _entries import env, git, project  # noqa: F401
from test_evals import make_suite, row, write_experiment
from dkify import evals


def dk(project, *args):
    proc = subprocess.run([sys.executable, "-m", "dkify", "--json", "eval", *args], cwd=project, env=os.environ.copy(),
                          capture_output=True, text=True, timeout=120)
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
    return proc.returncode, lines


def result(lines):
    return next(line for line in reversed(lines) if line.get("kind") == "result" or "data" in line)


def test_check_passes_a_good_suite_and_fails_a_bad_one(project):
    make_suite(project)
    code, _ = dk(project, "check", "golden")
    assert code == 0
    make_suite(project, cases=1)
    (project / ".dk/evals/cases/golden/c1.json").unlink()
    (project / ".dk/evals/cases/golden/c2.json").unlink()
    code, _ = dk(project, "check", "golden")
    assert code == 1


def test_check_with_nothing_to_check_exits_3(project):
    code, _ = dk(project, "check")
    assert code == 3


def test_run_compare_show_and_history(project):
    make_suite(project, runner=True)
    code, lines = dk(project, "run", "golden")
    assert code == 0
    run_id = evals.read_rows(project)[0]["run"]
    assert dk(project, "run", "golden", "--variant", "worse")[0] == 0
    code, lines = dk(project, "compare", "golden", "--a", "base", "--b", "worse")
    assert code == 0 and '"worse"' in json.dumps(lines)
    code, lines = dk(project, "show", run_id)
    assert code == 0 and "c0" in json.dumps(lines)
    write_experiment(project, "001-short-prompt", state="failed", reason="worse on golden")
    code, lines = dk(project, "history", "--outcome", "failed")
    assert code == 0 and "short prompt" not in json.dumps(lines) and "001" in json.dumps(lines)
    assert dk(project, "history", "--outcome", "nope")[0] == 2


def test_run_without_a_runner_exits_2(project):
    make_suite(project)
    assert dk(project, "run", "golden")[0] == 2


def test_rows_appended_by_hand_compare_the_same(project):
    make_suite(project)
    evals.append_rows(project, [row(f"c{i}", "base", 0.8) for i in range(3)])
    code, lines = dk(project, "compare", "golden", "--a", "base", "--b", "base")
    assert code == 0 and '"inconclusive"' in json.dumps(lines)
