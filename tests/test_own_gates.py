"""dkify's own `.dk/gates.yaml` — the gate `dkify implement` runs on THIS repo (#261).

The #244 pilot ran dkify's pipeline on dkify and the shipped pytest gate failed every task
for reasons that had nothing to do with the change: it resolved pytest through a `.dk/.venv`
that does not exist here, stopped at the first failure (`-x`), and timed out at 300s against
a ~430s suite. These pin the shape that can actually go green.
"""

from pathlib import Path

import pytest

from dkify.pipeline import gates as gates_mod

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def pytest_gate():
    if not (ROOT / ".dk" / "gates.yaml").is_file():
        pytest.skip("not running from a dkify checkout")
    specs = gates_mod.load_gates(ROOT)
    [gate] = [g for g in specs if g.name == "pytest"]
    return gate


def test_the_gate_runs_the_whole_suite_in_parallel(pytest_gate):
    argv = pytest_gate.command.split()
    assert "-x" not in argv, "one known failure must not hide every other result"
    assert "-n" in argv and "auto" in argv
    assert "tests" in argv


def test_the_gate_includes_distributor_once_through_the_unified_tree(pytest_gate):
    """tests/dkd is collected by the one recursive tests invocation. [NOLOG]"""
    import shlex

    argv = shlex.split(pytest_gate.command)
    assert argv.count("pytest") == 1
    assert argv.count("tests") == 1
    assert "tests/dkd" not in argv
    assert (ROOT / "tests/dkd/conftest.py").is_file()


def test_the_timeout_covers_the_suite(pytest_gate):
    assert pytest_gate.timeout_s >= 900


def test_the_gate_does_not_depend_on_a_venv_this_repo_never_builds(pytest_gate):
    """`.dk/.venv` is not built here and setup-runtime.sh never installs dkify into it."""
    assert gates_mod.venv_findings([pytest_gate], ROOT, env={}) == []
    assert "uv run" in pytest_gate.command


def test_the_gate_uses_the_ci_parity_settings(pytest_gate):
    assert "COLUMNS=80" in pytest_gate.command
    assert "< /dev/null" in pytest_gate.command
