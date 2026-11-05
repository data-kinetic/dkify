"""`dkify intent sweep` and `dkify intent status` through the real binary, on the 2026-11-04 folder in miniature
(`tests/unit/fixtures/intents-sweep/tree`) made into a git repository (FR-011, SC-002, SC-004): `--help` lists the flags,
`--dry-run` exits 1 with the plan and changes no file, `status --write` twice is byte-equal, and `--json` is one result line.
No network: the harness's socket guard would fail the test if `gh` or anything else were reached."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "unit" / "fixtures" / "intents-sweep" / "tree"
BOARD = Path(".dk") / "intents" / "STATUS.md"


def snapshot(root: Path) -> dict[str, bytes]:
    # `.dk/runs/` is the machine-local event log (gitignored): writing an event there is not a change to the tree
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.parts and not str(p.relative_to(root)).startswith(".dk/runs/")}


def make_repo(dk, tmp_path: Path) -> Path:
    root = tmp_path / "project"
    shutil.copytree(FIXTURE, root)
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "the tree of 2026-11-04"]):
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env=dk.env)
        assert done.returncode == 0, done.stderr
    return root


def test_help_lists_the_two_verbs_and_their_flags(dk, tmp_path: Path) -> None:
    root = make_repo(dk, tmp_path)
    sweep = dk.ok("intent", "sweep", "--help", cwd=root)
    assert "--dry-run" in sweep.stdout and "write nothing" in sweep.stdout
    status = dk.ok("intent", "status", "--help", cwd=root)
    assert "--write" in status.stdout and "STATUS.md" in status.stdout
    group = dk.ok("intent", "--help", cwd=root)
    assert "sweep" in group.stdout and "status" in group.stdout, "the group lists both verbs"
    assert "status: and updated:" in group.stdout and "STATUS.md" in group.stdout, "with what each does"


def test_a_dry_run_exits_one_with_the_plan_and_changes_no_file(dk, tmp_path: Path) -> None:
    root = make_repo(dk, tmp_path)
    before = snapshot(root)
    res = dk("intent", "sweep", "--dry-run", cwd=root)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "would change" in res.stdout and "003 draft → complete" in res.stdout and "nothing written" in res.stdout
    assert "intent 005 → feature 006-replay-under-six" in res.stdout
    assert snapshot(root) == before


def test_json_is_one_result_line_per_run(dk, tmp_path: Path) -> None:
    root = make_repo(dk, tmp_path)
    res = dk("--json", "intent", "sweep", "--dry-run", cwd=root)
    assert res.returncode == 1
    lines = [line for line in res.stdout.splitlines() if line.strip()]
    assert all(line.startswith("{") for line in lines), "NDJSON: every line is an event"
    results = [json.loads(line) for line in lines if json.loads(line).get("event") == "result"]
    assert len(results) == 1
    result = results[0]
    assert result["dry_run"] is True and "003" in result["changes"] and len(result["states"]) == 13
    board = dk.ok("--json", "intent", "status", cwd=root).result()
    assert board["schema"] == "dk.intent-board.v1" and board["written"] is None and len(board["intents"]) == 13
    assert not (root / BOARD).exists(), "`status` without --write writes nothing"


def test_status_write_twice_is_byte_equal_and_the_sweep_settles_to_zero(dk, tmp_path: Path) -> None:
    root = make_repo(dk, tmp_path)
    assert dk("intent", "sweep", cwd=root).returncode == 1, "the first sweep changes twelve files"
    assert dk("intent", "sweep", "--dry-run", cwd=root).returncode == 0, "and the second finds nothing to change"
    first = dk.ok("intent", "status", "--write", cwd=root)
    assert "written" in first.stdout
    written = (root / BOARD).read_bytes()
    assert b"## Intents" in written and b"## Resume" in written and b"<!-- dk:generated:start -->" in written
    second = dk.ok("intent", "status", "--write", cwd=root)
    assert "unchanged" in second.stdout and (root / BOARD).read_bytes() == written
