"""Proves the [CHEAP] skip in `test_default_routes_are_cost_first.py` actually does its job.

Two things must both be true, and neither is provable by reading the source:

  1. In THIS suite (the dkify source tree, where `templates/scaffold/distributor.yaml`
     exists) the two shipped-default invariant tests run for real and assert something.
  2. In a GENERATED project's vendored `.dk/distributor/tests/` (no
     `templates/scaffold/...` tree — only the project's own `.dk/distributor.yaml`), the
     same two tests skip rather than fail, even when the project retuned a price so badly
     the invariant would otherwise trip.

`_config.IS_SOURCE_LAYOUT` is computed once from `__file__`'s position on disk, so the only
honest way to prove (2) is to actually put a copy of the test file at the vendored depth and
run it — a mock or monkeypatch would just be re-asserting the constant.

THIS FILE ITSELF is vendored wholesale into every generated project (`.dk/distributor/tests/`
mirrors the whole `templates/scaffold-distributor/tests/` tree). It has nothing to prove
there — a real generated project has no `templates/scaffold-distributor/src` to point the
subprocess at, and IS_SOURCE_LAYOUT is correctly False there, which is exactly what would
make `test_the_source_tree_itself_is_the_source_layout` fail if it ran. So the whole module
skips outside dkify's own source tree, the same way the tests it is proving a claim about do.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.dkd._config import IS_SOURCE_LAYOUT, ROOT

pytestmark = pytest.mark.skipif(
    not IS_SOURCE_LAYOUT,
    reason="proves a dkify-source-tree-only invariant; not applicable inside a vendored project",
)

_TESTS_DIR = Path(__file__).resolve().parent


def test_the_source_tree_itself_is_the_source_layout() -> None:
    """Sanity check on the fixture, not the feature: if this ever goes False, every other
    test in this file (and `test_default_routes_are_cost_first.py`, run right here) is
    running against a layout other than the one it claims to be."""
    assert IS_SOURCE_LAYOUT, (
        "expected templates/scaffold/distributor.yaml to exist from this checkout; "
        "test_default_routes_are_cost_first.py's invariant tests would not be exercising "
        "anything if this were False"
    )


def test_the_invariant_tests_skip_in_a_vendored_project_with_a_broken_price(
    tmp_path: Path,
) -> None:
    # Reproduce the vendored depth exactly: `<project>/.dk/distributor/tests/...`, four
    # levels under the project root — the same depth `_config.ROOT = parents[3]` expects.
    project = tmp_path / "project"
    dest_tests = project / ".dk" / "distributor" / "tests"
    dest_tests.mkdir(parents=True)
    (dest_tests / "__init__.py").write_text("")
    # Exercise the historical generated layout explicitly. The source tests now
    # live at tests/dkd and import tests.dkd; the old consumer layout used tests.
    (dest_tests / "_config.py").write_text(
        (_TESTS_DIR / "_config.py").read_text().replace("parents[2]", "parents[3]")
    )
    (dest_tests / "test_default_routes_are_cost_first.py").write_text(
        (_TESTS_DIR / "test_default_routes_are_cost_first.py").read_text()
        .replace("from tests.dkd.", "from tests.")
    )

    dk_dir = project / ".dk"
    shutil.copy(ROOT / "templates" / "scaffold" / "distributor.yaml", dk_dir / "distributor.yaml")
    prices_src = (ROOT / "templates" / "scaffold" / "prices.yaml").read_text()
    # Break the invariant on purpose: if the skip were NOT firing, this would fail the run
    # rather than pass it — proving the skip, not merely that nothing happened to trip it.
    broken_prices = prices_src.replace("completion_per_mtok: 10.00", "completion_per_mtok: 0.01")
    assert broken_prices != prices_src, "fixture didn't actually change anything"
    (dk_dir / "prices.yaml").write_text(broken_prices)

    env = dict(os.environ)
    dkd_src = str(ROOT / "templates" / "scaffold-distributor" / "src")
    env["PYTHONPATH"] = dkd_src + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rs",
            "tests/test_default_routes_are_cost_first.py",
        ],
        cwd=project / ".dk" / "distributor",
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 skipped" in result.stdout, result.stdout
    assert (
        "invariant of dkify's shipped default roster; this project's .dk/distributor.yaml "
        "is its own"
    ) in result.stdout
    # The non-skipped invariants (bulk kinds route cheap, chain shape, the clear-message unit
    # test) still ran and passed — the skip is scoped to exactly the two shipped-default
    # tests, not the whole file.
    assert "4 passed" in result.stdout, result.stdout
