"""T100 / T101 — `dkd route --json <id>` and `dkd route --list-models --json` shapes."""

from __future__ import annotations

import pytest

import json
import os
import subprocess
import pathlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
def _dkd() -> "pathlib.Path | None":
    """Where `dkd` actually is, rather than one hardcoded venv.

    This named `.dk/distributor/.venv/bin/dkd` outright — the bootstrap venv. That is one of
    the two places it can be, and no longer the usual one: `.dk/scripts/bash/setup-runtime.sh`
    builds ONE interpreter at `.dk/.venv` and installs every pack runtime and vendored tree
    into it, so on a project built that way `dkd` is at `.dk/.venv/bin/dkd` and this test failed
    with `FileNotFoundError` on a perfectly working install.

    Hardcoding a second venv path is the exact defect the single-interpreter migration ended,
    so the fix is to look rather than to assume. Shared venv first, because that is what the
    shipped setup script produces; then the bootstrap venv, for a project that ran
    `distributor-bootstrap.sh` instead; then PATH.
    """
    import shutil

    for candidate in (
        REPO_ROOT / ".dk" / ".venv" / "bin" / "dkd",
        REPO_ROOT / ".dk" / "distributor" / ".venv" / "bin" / "dkd",
    ):
        if candidate.is_file():
            return candidate
    found = shutil.which("dkd")
    return pathlib.Path(found) if found else None


DKD = _dkd()

#: The feature these two cases route against. It is the originating deployment's OWN spec —
#: dkify ships no `.dk/specs/001-distributor/`, so on a generated project `dkd route --feature
#: 001-distributor` fails with `no tasks.md`, which says nothing about whether `--json` emits
#: the right shape. Skipped rather than fabricated: a synthetic tasks.md would make these pass
#: by testing a fixture this module invented, and the shape they pin is only meaningful against
#: a real task list.
FIXTURE_FEATURE = REPO_ROOT / ".dk" / "specs" / "001-distributor" / "tasks.md"

pytestmark = [
    pytest.mark.skipif(
        DKD is None,
        reason="no `dkd` executable — run `bash .dk/scripts/bash/setup-runtime.sh` "
               "(or `.dk/scripts/bash/distributor-bootstrap.sh`) first",
    ),
    pytest.mark.skipif(
        not FIXTURE_FEATURE.is_file(),
        reason=f"needs the feature spec at {FIXTURE_FEATURE.relative_to(REPO_ROOT) if FIXTURE_FEATURE.is_relative_to(REPO_ROOT) else FIXTURE_FEATURE} "
               "— dkify ships none, so this asserts against the originating deployment's own tasks.md",
    ),
]


def _run(cmd: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={**os.environ, "NO_COLOR": "1"},
    )
    return proc.returncode, proc.stdout, proc.stderr


def test_dkd_route_json_per_task() -> None:
    code, out, err = _run(
        [str(DKD), "route", "--feature", "001-distributor", "--json", "T010"]
    )
    assert code == 0, err
    payload = json.loads(out)
    # Schema lock — these keys are part of the public contract.
    for k in ("task_id", "feature", "phase_label", "kind", "implementer"):
        assert k in payload, f"missing key {k!r}"
    impl = payload["implementer"]
    for k in ("alias", "id", "provider", "predicate", "explanation"):
        assert k in impl, f"missing implementer.{k!r}"
    assert payload["task_id"] == "T010"


def test_dkd_route_explain_human_text() -> None:
    code, out, err = _run(
        [str(DKD), "route", "--feature", "001-distributor", "--explain", "T010"]
    )
    assert code == 0, err
    # Explain mode adds "via" lines for both implementer and reviewer.
    assert "via " in out
