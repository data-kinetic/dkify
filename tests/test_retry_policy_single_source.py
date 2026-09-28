"""The retry/escalation policy has ONE copy, and both execution paths run it.

`templates/scaffold-distributor/src/dkd/retry_policy.py` is imported by dkd as
`dkd.retry_policy` and loaded by the dkify engine from the templates tree dkify ships
(`dkify.pipeline.retry_policy.policy()`). These tests are the drift guard for that
arrangement: they fail if a second copy of a rule appears on either side, if the file
stops being loadable without dkd's package and venv, or if a scaffolded project's
vendored copy differs from the one dkify ships.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.pipeline.retry_policy import packaged_dkd_path, policy

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "templates" / "scaffold-distributor" / "src"


@pytest.fixture(autouse=True)
def shipped_dkd_import(monkeypatch):
    """Use the current shipped dkd even if another test imported an older vendored one."""
    previous = {name: module for name, module in sys.modules.items()
                if name == "dkd" or name.startswith("dkd.")}
    for name in previous:
        del sys.modules[name]
    monkeypatch.syspath_prepend(str(SRC))
    try:
        yield
    finally:
        for name in list(sys.modules):
            if name == "dkd" or name.startswith("dkd."):
                del sys.modules[name]
        sys.modules.update(previous)

runner = CliRunner()


def test_the_engine_loads_the_same_file_dkd_imports():
    """Compared by content: in an editable install they are one path; against an installed
    wheel the engine reads the wheel's copy of the same tree; and another test in the same
    process may have imported `dkd` from a scaffolded project's vendored copy."""
    dkd_policy = pytest.importorskip("dkd.retry_policy")
    shipped = packaged_dkd_path("retry_policy").read_bytes()
    assert Path(policy().__file__).resolve() == packaged_dkd_path("retry_policy").resolve()
    assert Path(dkd_policy.__file__).read_bytes() == shipped
    assert (SRC / "dkd" / "retry_policy.py").read_bytes() == shipped
    assert policy().RETRYABLE_OUTCOMES == dkd_policy.RETRYABLE_OUTCOMES


def test_the_policy_imports_only_the_standard_library():
    """What lets the engine run it without dkd's venv, and dkd run it without dkify."""
    tree = ast.parse(packaged_dkd_path("retry_policy").read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                pytest.fail("a relative import ties the policy to dkd's package")
            imported.add((node.module or "").split(".")[0])
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}, imported


def test_the_policy_runs_in_a_bare_interpreter():
    """No dkd package, no dkify, no site-packages: `-S -I` and the file alone."""
    path = packaged_dkd_path("retry_policy")
    code = ("import importlib.util, sys\n"
            f"s = importlib.util.spec_from_file_location('p', {str(path)!r})\n"
            "m = importlib.util.module_from_spec(s); sys.modules['p'] = m\n"
            "s.loader.exec_module(m)\n"
            "print(sorted(m.RETRYABLE_OUTCOMES))\n")
    out = subprocess.run([sys.executable, "-S", "-I", "-c", code], capture_output=True,
                         text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    assert "gate_failed" in out.stdout


def test_dkd_keeps_no_private_copy_of_a_shared_rule():
    escalation = pytest.importorskip("dkd.escalation")
    from dkd import retry_policy
    from dkd.agent import executor, prompts, streak

    assert escalation._RETRYABLE_OUTCOMES is retry_policy.RETRYABLE_OUTCOMES
    assert escalation.escalation_targets is retry_policy.escalation_targets
    assert executor._ESCALATING_CAUSES is retry_policy.ESCALATING_CAUSES
    assert streak.signature_for is retry_policy.signature_for
    assert prompts.PRIOR_DIFF_MAX_CHARS == retry_policy.PRIOR_DIFF_MAX_CHARS
    sample = [retry_policy.PriorAttempt(1, "a", "gate_failed", ("b",), diff="+x\n",
                                        tree_reset=True, snapshot_ref="refs/x")]
    assert prompts._render_prior_attempts(sample) == retry_policy.render_prior_attempts(sample)


def _string_sets(path: Path) -> list[frozenset[str]]:
    """Every set/frozenset/tuple/list literal of string constants in `path`."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.Set, ast.Tuple, ast.List)) and node.elts and all(
                isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
            found.append(frozenset(e.value for e in node.elts))
    return found


@pytest.mark.parametrize("root", [REPO / "src" / "dkify", SRC / "dkd"])
def test_no_second_literal_of_a_shared_outcome_set(root):
    """A copy-pasted `{"gate_failed", "reviewer_rejected", …}` is how two paths drift. The
    one literal of each shared set lives in `dkd/retry_policy.py`."""
    shared = {policy().RETRYABLE_OUTCOMES, policy().ESCALATING_CAUSES}
    copies = [str(p.relative_to(REPO)) for p in root.rglob("*.py")
              if p.name != "retry_policy.py" and shared & set(_string_sets(p))]
    assert copies == []


def test_a_scaffolded_project_uses_packaged_policy_without_vendoring(tmp_path, monkeypatch):
    """The vendored copy is the packaged one, byte for byte, when `init` writes it (and
    `dkify upgrade` refreshes it the same way)."""
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True, check=False)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full",
                                 "--no-git", "--no-interactive", "--distributor", "on"])
    assert result.exit_code == 0, result.output
    vendored = tmp_path / ".dk" / "distributor" / "src" / "dkd" / "retry_policy.py"
    assert not vendored.exists()
    assert Path(policy().__file__).read_bytes() == packaged_dkd_path("retry_policy").read_bytes()
