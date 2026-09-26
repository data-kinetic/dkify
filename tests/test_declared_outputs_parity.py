"""#435: the engine and dkd apply ONE declared-output rule, and decide identically.

The rule lives in `templates/scaffold-distributor/src/dkd/declared_outputs.py` (standard
library only). dkd imports it as `dkd.declared_outputs`; the engine loads the same packaged
file (`dkify.pipeline.retry_policy.declared_outputs()`). These tests pin that there is one
file, that it runs without dkify, and that a task judged by the engine gets the verdict
dkd's copy of the rule gives for the same declared outputs and touched files.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from dkify.pipeline.implement import _declared_satisfied, implement_feature
from dkify.pipeline.retry_policy import declared_outputs, packaged_dkd_path
from tests.test_implement_engine import (  # noqa: F401
    FakeAgent,
    _gates_committed,
    project,
)

SRC = Path(__file__).resolve().parents[1] / "templates" / "scaffold-distributor" / "src"


def test_the_rule_is_standard_library_only_and_runs_without_dkify():
    path = packaged_dkd_path("declared_outputs")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not node.level
            imported.add((node.module or "").split(".")[0])
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}, imported
    code = (f"import importlib.util as u; s=u.spec_from_file_location('d', {str(path)!r}); "
            "m=u.module_from_spec(s); s.loader.exec_module(m); "
            "print(m.rejects(['a', 'b'], ['c']), m.untouched(['a', 'b'], ['a']))")
    out = subprocess.run([sys.executable, "-S", "-I", "-c", code], capture_output=True,
                         text=True, check=False)
    assert out.returncode == 0 and out.stdout.strip() == "True ['b']", out.stderr


def test_the_engine_and_dkd_read_one_rule_file():
    dkd_rule = pytest.importorskip("dkd.declared_outputs")
    shipped = packaged_dkd_path("declared_outputs").read_bytes()
    assert Path(dkd_rule.__file__).read_bytes() == shipped
    assert (SRC / "dkd" / "declared_outputs.py").read_bytes() == shipped
    assert Path(declared_outputs().__file__).read_bytes() == shipped


_PATHS = [
    ("src/a.ts", ["src/a.ts"]), ("src/a.ts", ["src/b.ts"]), ("src/a", ["src/ab.ts"]),
    ("src/ui/", ["src/ui/table.tsx"]), ("src/ui", ["src/ui/table.tsx"]),
    ("src/ui/", ["src/uix/t.tsx"]), ("src/ui/", []),
]


@pytest.mark.parametrize("declared, touched", _PATHS)
def test_dkd_rollback_scope_and_the_engine_agree_on_a_declared_path(declared, touched):
    rollback = pytest.importorskip("dkd.git.rollback")
    for rel in touched or ["src/ui/x"]:
        assert rollback._declared(rel, (declared,)) == _declared_satisfied(declared, [rel])


ROW = "- [ ] T107 Add the client — `src/client.ts`, `package.json`, `src/lib/`\n"


@pytest.mark.parametrize("writes", [
    {"src/client.ts": "x\n"},                                   # T107: no new dependency
    {"src/lib/util.ts": "x\n"},                                  # a directory output only
    {"src/client.ts": "x\n", "package.json": "{}\n", "src/lib/u.ts": "x\n"},  # all of them
    {"src/elsewhere.ts": "x\n"},                                 # none: G3
])
def test_the_engine_decides_what_dkds_rule_decides(project, writes):  # noqa: F811
    dkd_rule = pytest.importorskip("dkd.declared_outputs")
    d = project / ".dk/specs/001-x"
    (d / "tasks.md").write_text(ROW)
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    _gates_committed(project, "true")

    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                       only=["T107"], invoke=FakeAgent(writes=writes))
    declared = ["src/client.ts", "package.json", "src/lib/"]
    touched = list(writes)
    engine = outcomes[0]
    if dkd_rule.rejects(declared, touched):
        assert engine.status == "rejected", engine.detail
        assert "declared output(s) not touched" in engine.detail
    else:
        assert engine.status == "done", engine.detail
        assert engine.untouched_declared == dkd_rule.untouched(declared, touched)
        if engine.untouched_declared:
            assert engine.detail == dkd_rule.warning("T107", engine.untouched_declared)
