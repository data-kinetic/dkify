"""Budgets are gates (principle 8): a regression fails the build, it does not get a ticket."""

from __future__ import annotations

import pytest

import ast
import statistics
import subprocess
import sys

from conftest import REPO, SLACK, agents_block

SRC = REPO / "src" / "dkify"
VERSION_MEDIAN_MS = 60
CORE_LINES = 30500  # raised 2026-12-24 for 859 T008: dkify auth login (PKCE/session/admission), requested by owner;
#   the 20,000 ladder left 10 lines of headroom on main and a 41-line change could not land under it)
# 8k core + plugins/harness/marketplace + adopt/connect (owner ruling 2026-09-28);
# raised to 11,500 (2026-10-05), 11,700 and 12,000 (2026-10-06) for the 3.5 epic, and 12,100 (2026-10-07) for
# the gate budget / process-group / teardown stack (#607, #609, #610), and 12,500 (2026-10-13) for the
# 3.8.0 queue (#646/#651 signals, #658/#661 config, #650 adopt) and its fixes, and 13,000 (2026-10-13) for
# 3.8.1 (#665 nudge, #666 swarm verify wait, #445 legacy renders), and 13,250 (2026-10-13) for the
# swarm signal-hang fix (#697) beside #665, and 13,500 (2026-10-13) for the fail-closed plan-gate
# shell lexer (#700, #673), and 15,000 (2026-10-18) for v3.9.0 (005: #615 usage capture in core, the
# constitution, heal, trace, grounding and model, the 7-day backlog; adopt.py retired) (owner rulings), paid back by
# moving Jev (dkify#546, ~830 lines) and the gh code (#547) to connectors; 4.0 brings it back down (#740);
# 15,100 (2026-10-19) for dk-os's #760-#765 (check sync leg, doctor CI/AGENTS.md/release checks) and Codex lanes (owner);
# 15,350 (2026-10-20) for C8 (#792): `dkify app check`, dkav3.app.v1 in core so every app's CI has it (owner)
# 17,350 (2026-10-21) for guided upgrade 821, at most +2,000 lines; explicitly approved by Nick after Stage 1 evidence.
# 18,350 (2026-10-21) for the remaining guided upgrade work, +1,000 approved by Nick on the concrete T022 proposal.
AGENTS_BLOCK_BYTES = 8 * 1024


@pytest.mark.timing
def test_version_is_fast(dk, tmp_path):
    dk.ok("--version", cwd=tmp_path)  # warm
    times = [dk.ok("--version", cwd=tmp_path).elapsed * 1000 for _ in range(10)]
    median = statistics.median(times)
    assert median < VERSION_MEDIAN_MS * SLACK, f"--version median {median:.1f} ms; runs {sorted(times)}"


def test_version_output(dk, tmp_path):
    out = dk.ok("--version", cwd=tmp_path).stdout
    assert out.startswith("dkify 3.")


def test_core_line_budget():
    lines = sum(1 for path in SRC.rglob("*.py") for line in path.read_text().splitlines() if line.strip())
    assert lines <= CORE_LINES, f"src/dkify is {lines} non-blank Python lines (budget {CORE_LINES})"


def test_agents_block_budget(dk, make_repo):
    repo = make_repo("uv-workspace")
    dk.init(repo)
    size = len(agents_block(repo).encode())
    assert size < AGENTS_BLOCK_BYTES, f"AGENTS.md block is {size} bytes (budget {AGENTS_BLOCK_BYTES})"


def _module_level_imports(tree: ast.AST):
    """Import nodes that run at import time: everything not inside a function body."""
    stack = list(ast.iter_child_nodes(tree))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield node
        stack.extend(ast.iter_child_nodes(node))


def test_no_module_level_yaml_import():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        for node in _module_level_imports(ast.parse(path.read_text(), str(path))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            if any(n == "yaml" or n.startswith("yaml.") for n in names):
                offenders.append(f"{path.relative_to(REPO)}:{node.lineno}")
    assert not offenders, "import yaml inside the function that needs it: " + ", ".join(offenders)


def test_hook_and_version_paths_never_import_yaml(dk, tmp_path):
    """The fast paths must not pay for PyYAML even indirectly."""
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import sys\nfrom dkify import cli, hooks, config, paths, emit\n"
        "cli.build_parser()\nprint('yaml' in sys.modules, 'importlib.metadata' in sys.modules)\n"
    )
    out = subprocess.run([sys.executable, str(probe)], capture_output=True, text=True,
                         env=dk.env, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False False"  # extensions (entry points) load only when a command needs one


def test_doctor_self_prints_the_ledger(dk, tmp_path):
    res = dk("--json", "doctor", "--self", cwd=tmp_path)
    rows = {e["capability"]: e for e in res.events() if e.get("event") == "doctor.capability"}
    assert rows["scaffold"]["status"] == "green" and rows["scaffold"]["tests"]
    summary = res.result()
    assert summary["green"] >= 1
    assert res.returncode == (1 if summary["red"] else 0)
