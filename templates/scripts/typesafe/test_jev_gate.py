"""Tests for jev_gate, the stdlib launcher in front of `uv run --script dk_jev.py`.

No uv, no network: `shutil.which` and `subprocess.Popen` are faked. The contract under
test is the exit code — only ever 0 or 1, never 127 — for every way the launch can go.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

import dk_jev
import jev_gate


class FakePopen:
    """Stands in for `uv run --script …`: prints `lines`, exits `returncode`."""

    calls: list[list[str]] = []

    def __init__(self, lines: list[str], returncode: int) -> None:
        self.lines, self.code = lines, returncode

    def __call__(self, cmd: list[str], **kwargs: object) -> "FakePopen":
        FakePopen.calls.append(cmd)
        self.stdout = io.StringIO("".join(f"{line}\n" for line in self.lines))
        return self

    def wait(self) -> int:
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


@pytest.mark.parametrize("text", [
    "",
    "name: x\n",
    "jev:\n  mode: 'off'\n  on_error: block\n",
    "jev:\n  mode: \"enforce\"  # set by config set\n  on_error: 'open'\n",
    "mesh:\n  mode: 'off'\njev:\n  mode: false\ntelemetry:\n  mode: on\n",
    "jev: {}\n",
])
def test_launcher_and_script_read_config_alike(tmp_path: Path, text: str) -> None:
    _config(tmp_path, text)
    script = dk_jev.resolve_settings(tmp_path, env={})
    assert jev_gate.resolve(tmp_path, env={}) == (script.mode, script.on_error)


def test_the_launcher_is_stdlib_only() -> None:
    """Runs under any python3 >= 3.9 with nothing installed."""
    import ast

    source = Path(jev_gate.__file__).read_text()
    stdlib = set(getattr(sys, "stdlib_module_names", ())) or {
        "__future__", "os", "shutil", "subprocess", "sys", "pathlib"}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in stdlib | {"__future__"}, name
