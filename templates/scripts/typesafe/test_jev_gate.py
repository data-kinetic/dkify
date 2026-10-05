"""Tests for jev_gate, the stdlib launcher in front of `uv run --script dk_jev.py`.

No uv, no network: `shutil.which` and `subprocess.Popen` are faked. The contract under
test is the exit code — only ever 0 or 1, never 127 — for every way the launch can go.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import dk_jev
import jev_gate


class FakePopen:
    """Stands in for `uv run --script …`: prints `lines`, exits `returncode`."""

    calls: list[list[str]] = []

    def __init__(self, lines: list, returncode: int) -> None:
        self.lines, self.code = lines, returncode

    def __call__(self, cmd: list[str], **kwargs: object) -> "FakePopen":
        FakePopen.calls.append(cmd)
        self.pid = 0
        self.stdout = io.BytesIO(b"".join(
            (line if isinstance(line, bytes) else line.encode()) + b"\n" for line in self.lines))
        return self

    def wait(self, timeout: float | None = None) -> int:
        return self.code

    def poll(self) -> int:
        return self.code


@pytest.fixture
def launcher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A project root with no config, uv on PATH, and no real subprocess allowed."""
    monkeypatch.chdir(tmp_path)
    for var in ("DK_JEV_MODE", "DK_JEV_ON_ERROR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(jev_gate.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(jev_gate, "config_root", lambda: tmp_path)
    FakePopen.calls = []

    def forbid(*a: object, **k: object) -> None:
        pytest.fail("no subprocess may run")

    monkeypatch.setattr(jev_gate.subprocess, "Popen", forbid)

    def run(lines: list[str] | None = None, code: int = 0) -> int:
        if lines is not None:
            monkeypatch.setattr(jev_gate.subprocess, "Popen", FakePopen(lines, code))
        return jev_gate.main([])

    return run


def _config(root: Path, text: str) -> None:
    (root / ".dk").mkdir(exist_ok=True)
    (root / ".dk" / "config.yaml").write_text(text)


def _rows(root: Path) -> list[dict]:
    import json

    log = root / ".dk" / "telemetry" / "jev" / "gate.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []


def test_off_exits_0_without_uv_or_any_subprocess(launcher, tmp_path, monkeypatch, capsys) -> None:
    _config(tmp_path, "jev:\n  mode: 'off'\n")
    monkeypatch.setattr(jev_gate.shutil, "which", lambda n: pytest.fail("uv looked up"))
    assert launcher() == 0
    assert capsys.readouterr().out.startswith("jev: off")


def test_env_mode_off_beats_config(launcher, tmp_path, monkeypatch) -> None:
    _config(tmp_path, "jev:\n  mode: enforce\n")
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert launcher() == 0


@pytest.mark.parametrize(("on_error", "code"), [("open", 0), ("block", 1)])
def test_uv_missing_applies_on_error(launcher, tmp_path, monkeypatch, capsys, on_error, code) -> None:
    _config(tmp_path, f"jev:\n  mode: enforce\n  on_error: {on_error}\n")
    monkeypatch.setattr(jev_gate.shutil, "which", lambda n: None)
    assert launcher() == code
    assert f"jev: uv not found; skipping (on_error={on_error})" in capsys.readouterr().out


@pytest.mark.parametrize(("on_error", "code"), [("open", 0), ("block", 1)])
def test_uv_failing_before_the_script_runs_applies_on_error(
    launcher, tmp_path, monkeypatch, capsys, on_error, code
) -> None:
    monkeypatch.setenv("DK_JEV_ON_ERROR", on_error)
    lines = ["error: Failed to fetch: `https://pypi.org/simple/typesafe-sdk/`", "  Caused by: dns"]
    assert launcher(lines, 2) == code
    out = capsys.readouterr().out
    assert "jev: could not start (uv): error: Failed to fetch" in out
    assert "Caused by" in out, "uv's own output is streamed, not swallowed"


@pytest.mark.parametrize("uv_code", [127, 126, 2, 1, -9])
def test_127_or_any_other_code_is_never_returned(launcher, uv_code) -> None:
    assert launcher([], uv_code) in (0, 1)
    assert launcher([f"{dk_jev.SENTINEL} (exit {uv_code})"], uv_code) in (0, 1)


def test_a_script_that_passes_passes(launcher, capsys) -> None:
    lines = ["jev[shadow] T004: fail — P(implements task)=0.02", f"{dk_jev.SENTINEL} (exit 0)"]
    assert launcher(lines, 0) == 0
    assert "jev[shadow] T004: fail" in capsys.readouterr().out
    cmd = FakePopen.calls[-1]
    assert cmd[:4] == ["uv", "run", "--quiet", "--script"]
    assert cmd[4].endswith("dk_jev.py") and cmd[5] == "gate"


def test_an_enforce_failure_is_passed_through(launcher) -> None:
    lines = ["jev[enforce] T004: fail — completeness=unrelated", f"{dk_jev.SENTINEL} (exit 1)"]
    assert launcher(lines, 1) == 1


def test_a_script_exit_1_with_on_error_open_is_still_a_verdict(launcher, monkeypatch) -> None:
    """Once the script ran, its code is the verdict; on_error is for launch failures."""
    monkeypatch.setenv("DK_JEV_ON_ERROR", "open")
    assert launcher([f"{dk_jev.SENTINEL} (exit 1)"], 1) == 1


def test_arguments_are_forwarded(launcher, monkeypatch) -> None:
    monkeypatch.setattr(jev_gate.subprocess, "Popen", FakePopen([dk_jev.SENTINEL], 0))
    assert jev_gate.main(["--task-id", "T004"]) == 0
    assert FakePopen.calls[-1][-2:] == ["--task-id", "T004"]


def test_the_script_prints_the_sentinel_on_every_path(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert dk_jev.main(["gate"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == f"{dk_jev.SENTINEL} (exit 0)"


#: (config.yaml text, expected (mode, on_error), a "could not parse" note expected?)
CONFIG_TABLE = [
    ("", ("shadow", "open"), False),
    ("name: x\n", ("shadow", "open"), False),
    ("jev:\n  mode: 'off'\n  on_error: block\n", ("off", "block"), False),
    ("jev:\n  mode: \"enforce\"  # set by config set\n  on_error: 'open'\n", ("enforce", "open"), False),
    ("mesh:\n  mode: 'off'\njev:\n  mode: false\ntelemetry:\n  mode: on\n", ("off", "open"), False),
    ("jev: {}\n", ("shadow", "open"), False),
    ("jev: null\n", ("shadow", "open"), False),
    # a comment after the key opens the block, it is not a scalar value
    ("jev:   # the gate\n  mode: enforce\n", ("enforce", "open"), False),
    ("jev:# tight\n  mode: enforce\n", ("enforce", "open"), False),
    # one-line flow mappings
    ("jev: {mode: off, on_error: block}\n", ("off", "block"), False),
    ("jev: {mode: 'enforce', model: \"a/b\"}  # flow\n", ("enforce", "open"), False),
    # case-insensitive values, YAML-false spellings of off
    ("jev:\n  mode: Off\n  on_error: BLOCK\n", ("off", "block"), False),
    ("jev:\n  mode: OFF\n", ("off", "open"), False),
    ("jev:\n  mode: no\n", ("off", "open"), False),
    ("jev:\n  mode: False\n", ("off", "open"), False),
    ("jev:\n  mode: Enforce\n", ("enforce", "open"), False),
    # nested sub-mappings never overwrite the block's own keys
    ("jev:\n  mode: enforce\n  extra:\n    mode: off\n", ("enforce", "open"), False),
    ("jev:\n  extra:\n    mode: off\n    on_error: block\n  on_error: block\n", ("shadow", "block"), False),
    # quoted '#' is a value, not a comment; CRLF files
    ("jev:\n  model: 'a#b'\n  mode: enforce\n", ("enforce", "open"), False),
    ("jev:\r\n  mode: enforce\r\n  on_error: block\r\n", ("enforce", "block"), False),
    # invalid values fall back per key
    ("jev:\n  mode: loud\n  on_error: block\n", ("shadow", "block"), False),
    # present but unparseable: one note, then the defaults
    ("jev: off\n", ("shadow", "open"), True),
    ("jev:\n  - mode\n", ("shadow", "open"), True),
    ("jev: {mode off}\n", ("shadow", "open"), True),
    ("jev: {mode: off\n", ("shadow", "open"), True),
]


@pytest.mark.parametrize(("text", "expected", "noted"), CONFIG_TABLE)
def test_launcher_and_script_read_config_alike(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, expected: tuple, noted: bool
) -> None:
    _config(tmp_path, text)
    assert jev_gate.resolve(tmp_path, env={}) == expected
    launcher_out = capsys.readouterr().out
    script = dk_jev.resolve_settings(tmp_path, env={})
    script_out = capsys.readouterr().out
    assert (script.mode, script.on_error) == expected
    for out in (launcher_out, script_out):
        assert ("could not parse the `jev:` block" in out) is noted, out


def test_the_two_parsers_are_the_same_code() -> None:
    """jev_gate.py cannot import dk_jev.py (3.9 floor, no local imports), so the parser is
    duplicated — and must stay identical."""
    import inspect

    for name in ("_strip_comment", "_scalar", "_flow_mapping", "_parse_jev_block", "_normalise"):
        assert inspect.getsource(getattr(jev_gate, name)) == inspect.getsource(getattr(dk_jev, name)), name


def test_config_is_read_with_undecodable_bytes(tmp_path: Path) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_bytes(b"name: \xff\xfe\njev:\n  mode: enforce\n")
    assert jev_gate.resolve(tmp_path, env={})[0] == "enforce"
    assert dk_jev.resolve_settings(tmp_path, env={}).mode == "enforce"


def test_the_launcher_is_stdlib_only() -> None:
    """Runs under any python3 >= 3.9 with nothing installed."""
    import ast

    source = Path(jev_gate.__file__).read_text()
    stdlib = set(getattr(sys, "stdlib_module_names", ())) or {
        "__future__", "os", "re", "shutil", "signal", "subprocess", "sys", "threading",
        "pathlib"}  # Python 3.9 has no sys.stdlib_module_names
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in stdlib | {"__future__"}, name


# --- M5: the sentinel's code is the verdict -----------------------------------------

@pytest.mark.parametrize(("reported", "uv_code", "expected"), [(1, 0, 1), (0, 1, 0)])
def test_the_sentinel_code_wins_over_uvs(launcher, reported, uv_code, expected) -> None:
    assert launcher([f"{dk_jev.SENTINEL} (exit {reported})"], uv_code) == expected


def test_an_unexpected_launcher_error_applies_on_error(launcher, monkeypatch) -> None:
    def broken(*a: object, **k: object) -> None:
        raise ValueError("boom")

    monkeypatch.setattr(jev_gate.subprocess, "Popen", broken)
    monkeypatch.setenv("DK_JEV_ON_ERROR", "block")
    assert launcher() == 1
    monkeypatch.setenv("DK_JEV_ON_ERROR", "open")
    assert launcher() == 0


def test_undecodable_child_output_is_replaced_not_fatal(launcher, monkeypatch, capsys) -> None:
    monkeypatch.setattr(jev_gate.subprocess, "Popen",
                        FakePopen([b"\xff\xfe bad", dk_jev.SENTINEL.encode() + b" (exit 0)"], 0))
    assert launcher() == 0
    assert "bad" in capsys.readouterr().out


# --- I1: the deadline, the process group, signals (real processes, fake uv) ---------

posix_only = pytest.mark.skipif(not hasattr(os, "killpg"), reason="process groups are POSIX")


def _fake_uv(bin_dir: Path, pids: Path, body: str = "sleep 60 &\necho $! >> {pids}\nwait\n") -> None:
    bin_dir.mkdir(exist_ok=True)
    uv = bin_dir / "uv"
    uv.write_text("#!/bin/sh\necho $$ >> {pids}\n".format(pids=pids) + body.format(pids=pids))
    uv.chmod(0o755)


def _gone(pid: int, within: float = 5.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        # A zombie still answers kill(0); ask ps whether it is really alive.
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
        if not state.stdout.strip() or state.stdout.strip().startswith("Z"):
            return True
        time.sleep(0.05)
    return False


@posix_only
@pytest.mark.parametrize(("on_error", "code"), [("open", 0), ("block", 1)])
def test_the_deadline_kills_the_whole_group_and_applies_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    on_error: str, code: int,
) -> None:
    pids = tmp_path / "pids"
    _fake_uv(tmp_path / "bin", pids)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(jev_gate, "config_root", lambda: tmp_path)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("DK_JEV_TIMEOUT_S", "1")
    monkeypatch.setenv("DK_JEV_ON_ERROR", on_error)
    monkeypatch.delenv("DK_JEV_MODE", raising=False)

    started = time.monotonic()
    assert jev_gate.main([]) == code
    assert time.monotonic() - started < 6
    assert "jev: timed out after 1s" in capsys.readouterr().out
    (row,) = _rows(tmp_path)
    assert row["decision"] == "error" and row["reason"] == "timeout"
    for pid in map(int, pids.read_text().split()):
        assert _gone(pid), f"pid {pid} (uv or its child) survived the deadline"


def test_the_default_deadline_sits_below_the_gate_timeout(monkeypatch) -> None:
    monkeypatch.delenv("DK_JEV_TIMEOUT_S", raising=False)
    assert jev_gate.deadline_s() == 80
    for bad in ("0", "-5", "soon", ""):
        monkeypatch.setenv("DK_JEV_TIMEOUT_S", bad)
        assert jev_gate.deadline_s() == 80
    monkeypatch.setenv("DK_JEV_TIMEOUT_S", "12.5")
    assert jev_gate.deadline_s() == 12.5


@posix_only
@pytest.mark.parametrize(("sig", "on_error", "code"), [
    ("SIGTERM", "open", 0), ("SIGTERM", "block", 1), ("SIGINT", "open", 0),
])
def test_a_signal_to_the_launcher_kills_the_child_and_exits_0_or_1(
    tmp_path: Path, sig: str, on_error: str, code: int
) -> None:
    import signal

    pids = tmp_path / "pids"
    _fake_uv(tmp_path / "bin", pids)
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
           "DK_JEV_ON_ERROR": on_error, "DK_JEV_TIMEOUT_S": "30"}
    env.pop("DK_JEV_MODE", None)
    proc = subprocess.Popen([sys.executable, jev_gate.__file__], cwd=tmp_path, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    deadline = time.monotonic() + 10
    while (not pids.exists() or len(pids.read_text().split()) < 2) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert pids.exists(), "the fake uv never started"
    proc.send_signal(getattr(signal, sig))
    out, _ = proc.communicate(timeout=10)
    assert proc.returncode == code, out
    assert "jev: interrupted" in out
    for pid in map(int, pids.read_text().split()):
        assert _gone(pid), f"pid {pid} survived the launcher's {sig}"


# DKOSPLAT-99. A signal that lands after Popen has started uv but before `_launch` records
# it found no process, so the launcher printed "interrupted" and exited while uv's group
# (its own session) ran on. The test above only hit that window by luck under CI load.
# Here a Popen subclass, injected into the launcher's process, waits until the fake uv has
# recorded both pids and then raises the signal inside Popen.__init__, before `_launch`
# can record anything: the window, every run, with no timing involved.
_MID_LAUNCH = """\
import signal, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, {gate_dir!r})
import jev_gate

_Popen = subprocess.Popen


class SignalledMidLaunch(_Popen):
    def __init__(self, cmd, *args, **kwargs):
        super().__init__(cmd, *args, **kwargs)
        if list(cmd)[:1] != ["uv"]:   # config_root's `git rev-parse` also comes through here
            return
        pids = Path({pids!r})
        deadline = time.monotonic() + 10
        while (not pids.exists() or len(pids.read_text().split()) < 2) and time.monotonic() < deadline:
            time.sleep(0.01)
        signal.raise_signal(signal.{sig})


jev_gate.subprocess.Popen = SignalledMidLaunch
sys.exit(jev_gate.main())
"""


@posix_only
@pytest.mark.parametrize(("sig", "on_error", "code"), [
    ("SIGTERM", "open", 0), ("SIGTERM", "block", 1), ("SIGINT", "open", 0),
])
def test_a_signal_before_the_launcher_records_uv_still_kills_it(
    tmp_path: Path, sig: str, on_error: str, code: int
) -> None:
    pids = tmp_path / "pids"
    _fake_uv(tmp_path / "bin", pids)
    runner = tmp_path / "mid_launch.py"
    runner.write_text(_MID_LAUNCH.format(gate_dir=str(Path(jev_gate.__file__).parent),
                                         pids=str(pids), sig=sig))
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
           "DK_JEV_ON_ERROR": on_error, "DK_JEV_TIMEOUT_S": "30"}
    env.pop("DK_JEV_MODE", None)
    proc = subprocess.run([sys.executable, str(runner)], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=30)
    out = proc.stdout + proc.stderr
    recorded = list(map(int, pids.read_text().split())) if pids.exists() else []
    try:
        assert len(recorded) == 2, f"the fake uv should record itself and its child: {out}"
        assert proc.returncode == code, out
        assert "jev: interrupted" in out
        for pid in recorded:
            assert _gone(pid), f"pid {pid} survived a {sig} that arrived before uv was recorded"
    finally:
        for pid in recorded:   # a failing run must not leave `sleep 60` behind
            try:
                os.kill(pid, 9)
            except OSError:
                pass


# --- dkify#357: a gate that never got to run still leaves a row -------------------------

def test_uv_missing_writes_an_error_row(launcher, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(jev_gate.shutil, "which", lambda n: None)
    monkeypatch.setenv("DK_TASK_ID", "T003")
    monkeypatch.setenv("DK_FEATURE", "001-probe")
    assert launcher() == 0
    (row,) = _rows(tmp_path)
    assert row["decision"] == "error" and row["reason"] == "gate_failed_to_start"
    assert row["task_id"] == "T003" and row["feature"] == "001-probe"
    assert row["mode"] == "shadow" and row["on_error"] == "open" and row["ts"]


def test_uv_failing_before_the_script_runs_writes_an_error_row(launcher, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("DK_TASK_ID", raising=False)
    monkeypatch.setattr(jev_gate.subprocess, "Popen", FakePopen(["error: Failed to fetch"], 2))
    assert jev_gate.main(["--task-id", "T009", "--feature=002-x"]) == 0
    (row,) = _rows(tmp_path)
    assert row["reason"] == "gate_failed_to_start" and "Failed to fetch" in row["error"]
    assert row["task_id"] == "T009" and row["feature"] == "002-x"


def test_a_script_that_ran_leaves_the_row_to_the_script(launcher, tmp_path) -> None:
    assert launcher([f"{dk_jev.SENTINEL} (exit 0)"], 0) == 0
    assert _rows(tmp_path) == []


def test_a_launcher_error_writes_an_error_row(launcher, tmp_path, monkeypatch) -> None:
    def broken(*a: object, **k: object) -> None:
        raise ValueError("boom")

    monkeypatch.setattr(jev_gate.subprocess, "Popen", broken)
    assert launcher() == 0
    (row,) = _rows(tmp_path)
    assert row["reason"] == "launcher_error" and "boom" in row["error"]


def test_off_writes_no_row(launcher, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert launcher() == 0
    assert _rows(tmp_path) == []


def test_an_unwritable_log_never_changes_the_exit_code(launcher, tmp_path, monkeypatch) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "telemetry").write_text("a file where the directory should be")
    monkeypatch.setattr(jev_gate.shutil, "which", lambda n: None)
    monkeypatch.setenv("DK_JEV_ON_ERROR", "block")
    assert launcher() == 1
