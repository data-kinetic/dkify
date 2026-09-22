"""`--json` must parse no matter what the environment says about colour. Issue #179.

Rich honours `FORCE_COLOR` even when stdout is not a TTY. Any `--json` payload that
went through a styled console therefore came back wrapped in ANSI escapes and syntax
highlighting, and `json.loads` raised `Expecting value: line 1 column 1 (char 0)` —
which reads like empty output, not coloured output, so the error pointed nowhere near
the cause. CI never saw it (nothing there sets the variable); a Makefile, a CI wrapper
or a coding-agent harness that exports `FORCE_COLOR` saw it every time.

These tests run the CLI in REAL SUBPROCESSES that export `FORCE_COLOR` for themselves,
because `tests/conftest.py` pins colour off for the in-process suite and because rich
caches its colour verdict at `Console` construction — an in-process monkeypatch would
land after every CLI module has already built its console, and would prove nothing.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

#: The exact variable from the issue, plus a TERM that rich will not treat as dumb.
#: `NO_COLOR` is dropped so nothing downstream can quietly opt out on our behalf.
COLOUR_FORCED = {"FORCE_COLOR": "3", "TERM": "xterm-256color", "CLICOLOR_FORCE": "1"}

ANSI = re.compile(r"\x1b\[")

SRC = Path(__file__).resolve().parents[1] / "src" / "dkify"


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, **COLOUR_FORCED}
    env.pop("NO_COLOR", None)
    return subprocess.run(
        [sys.executable, "-m", "dkify", *args],
        cwd=cwd, env=env, capture_output=True, text=True, timeout=180, check=False,
    )


def _parse(result: subprocess.CompletedProcess, label: str):
    """Parse the payload. Deliberately indifferent to the exit code: a `--json` document
    has to be readable on the failure path too, which is exactly when the caller needs
    to read the reason out of it."""
    assert not ANSI.search(result.stdout), f"{label} emitted ANSI escapes: {result.stdout[:200]!r}"
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:  # pragma: no cover — the regression itself
        pytest.fail(f"{label} is not parseable under FORCE_COLOR: {exc}\n{result.stdout[:400]!r}")


def _repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True, check=False)
    return tmp_path


def test_upgrades_scan_json_parses_with_force_color(tmp_path):
    """The command the issue names first, and the one the 40 phantom failures ran."""
    scanned = tmp_path / "deployment"
    scanned.mkdir()
    payload = _parse(_run(["upgrades", "scan", str(scanned), "--json"], _repo(tmp_path)),
                     "dkify upgrades scan --json")
    assert payload["schema"] == "dk.upgrade-proposals.v1"
    # An unscaffolded checkout reports a row rather than no rows — the refusal is part
    # of the document, so it has to survive the colour setting like anything else.
    assert [row["path"] for row in payload["repositories"]] == [str(scanned)]


def test_graph_waves_json_parses_with_force_color(tmp_path):
    """A different failure to `print_json`'s: rich read `[["T001"], ["T002"]]` as markup
    and ate the brackets, so the wave plan came back as prose."""
    root = _repo(tmp_path)
    feature = root / ".dk" / "specs" / "001-x"
    feature.mkdir(parents=True)
    (feature / "tasks.md").write_text("- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    assert _run(["graph", "build"], root).returncode == 0
    assert _parse(_run(["graph", "waves", "--json"], root), "dkify graph waves --json") == [["T001"], ["T002"]]


def test_store_repair_json_parses_with_force_color(tmp_path):
    payload = _parse(_run(["store", "repair", "--json"], _repo(tmp_path)), "dkify store repair --json")
    assert set(payload) == {"missing", "divergent", "repaired"}


def test_no_machine_output_is_written_through_a_styled_console():
    """The property, pinned at the source: a new `--json` path cannot reach for
    `console.print_json` again. `dkify.output.emit_json` is the only writer."""
    offenders = [
        f"{path.relative_to(SRC.parent.parent)}:{n}"
        for path in SRC.rglob("*.py")
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if re.search(r"\.print_json\s*\(", line)
        or re.search(r"console\.print\s*\(\s*(_?json\.dumps|render_json)\b", line)
    ]
    assert offenders == [], "machine-readable output must go through dkify.output.emit_json: " + ", ".join(offenders)


def test_emit_json_is_plain_text_even_with_colour_forced(monkeypatch, capsys):
    """The unit-level guarantee, independent of any one command."""
    from dkify.output import emit_json, render_json

    monkeypatch.setenv("FORCE_COLOR", "3")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    emit_json(data={"schema": "dk.v1", "rows": [1, 2], "note": "héllo"})
    out = capsys.readouterr().out
    assert not ANSI.search(out)
    assert json.loads(out) == {"schema": "dk.v1", "rows": [1, 2], "note": "héllo"}
    assert out.endswith("\n")
    # A pre-serialized string re-formats rather than being echoed through a console.
    assert json.loads(render_json('[{"a":1}]')) == [{"a": 1}]
