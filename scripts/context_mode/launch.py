"""Launch one Claude session with or without Context Mode (feature 002-context-mode-36, FR-018, FR-020, FR-023; P-5, P-7, P-8).

Per session and repo-only (R2 = C): everything is written under `<project>/.dk/runs/context-mode/<session>/`;
the project's own settings and dkify core's rendered surfaces are never touched.
"""

from __future__ import annotations

import json
import os
import select
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from pathlib import Path

from dkify import context, emit

from . import runtime, wiring

PROBE_TIMEOUT = 20.0  # P-8: the server must answer `initialize` within this
KILL_GRACE = 5.0
REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "dkify-context-mode-probe", "version": "1"},
    },
}
SETTINGS_FILES = ("settings.json", "settings.local.json")


class LaunchError(Exception):
    """A refusal before Claude starts (exit 2)."""


def _flip_date(data: object) -> str | None:
    """`flip.on_from` of the file, or of the first lane that has one (the lane's name is not checked)."""
    if not isinstance(data, dict):
        return None
    flip = data.get("flip")
    if isinstance(flip, dict) and isinstance(flip.get("on_from"), str):
        return flip["on_from"]
    lanes = data.get("lanes", data)
    for lane in lanes.values() if isinstance(lanes, dict) else lanes if isinstance(lanes, list) else []:
        found = _flip_date(lane) if isinstance(lane, dict) else None
        if found:
            return found
    return None


def resolve_arm(arm: str | None, lanes: Path | None, today: date) -> str:
    if arm is not None:
        if arm not in ("on", "off"):
            raise LaunchError(f"--arm must be `on` or `off`, not {arm!r}")
        return arm
    if lanes is None:
        raise LaunchError("no arm: pass --arm on|off, or --lanes <pilot/lanes.json> to choose by its flip.on_from date")
    try:
        data = json.loads(Path(lanes).read_text())
    except (OSError, ValueError) as exc:
        raise LaunchError(f"--lanes {lanes}: cannot read it as JSON: {exc}") from exc
    raw = _flip_date(data)
    if raw is None:
        raise LaunchError(f"--lanes {lanes}: no flip.on_from; pass --arm on|off")
    try:
        flip = date.fromisoformat(raw)
    except ValueError as exc:
        raise LaunchError(f"--lanes {lanes}: flip.on_from {raw!r} is not YYYY-MM-DD") from exc
    return "on" if today >= flip else "off"


def ask_rules(project: Path) -> list[str]:
    """`permissions.ask` entries of the project's settings files, each named with its file (P-7)."""
    found: list[str] = []
    for name in SETTINGS_FILES:
        path = Path(project) / ".claude" / name
        try:
            data = json.loads(path.read_text())
            rules = data["permissions"]["ask"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(rules, list):
            found.extend(f"{path}: {rule}" for rule in rules if isinstance(rule, str))
    return found


def _stop(proc: subprocess.Popen) -> None:
    """Terminate the whole process group, SIGKILL after the grace period, and reap."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=KILL_GRACE)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)  # stragglers of the group, even when the leader has gone
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def _answered(buf: bytes) -> bool:
    for line in buf.split(b"\n"):
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict) and msg.get("id") == 1 and "result" in msg:
            return True
    return False


def probe(entry: dict, *, timeout: float = PROBE_TIMEOUT, popen=subprocess.Popen) -> bool:
    """P-8: start the server as `entry` says, require an MCP `initialize` answer within `timeout`, stop it."""
    env = {**os.environ, **entry.get("env", {})}
    proc = popen(
        [entry["command"], *entry.get("args", [])],
        env=env,
        start_new_session=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        try:
            proc.stdin.write((json.dumps(REQUEST) + "\n").encode())
            proc.stdin.flush()
        except OSError:
            return False  # the server is already gone
        fd = proc.stdout.fileno()
        deadline = time.monotonic() + timeout
        buf = b""
        while (left := deadline - time.monotonic()) > 0:
            ready, _, _ = select.select([fd], [], [], left)
            if not ready:
                break
            chunk = os.read(fd, 65536)
            if not chunk:
                return False  # EOF: the server exited
            buf += chunk
            if _answered(buf):
                return True
        return False
    finally:
        _stop(proc)
        for stream in (proc.stdin, proc.stdout):
            try:
                stream.close()
            except OSError:
                pass
        sentinel = entry.get("env", {}).get(runtime.SENTINEL_VAR)
        if sentinel:
            try:
                (Path(sentinel) / f"{runtime.SENTINEL_PREFIX}{proc.pid}").unlink()
            except OSError:
                pass


def _resume_id(args: list[str]) -> str | None:
    for i, arg in enumerate(args):
        if arg in ("--resume", "-r") and i + 1 < len(args) and not args[i + 1].startswith("-"):
            return args[i + 1]
        if arg.startswith("--resume="):
            return arg.split("=", 1)[1] or None
    return None


def _shim_missing(env: Mapping[str, str]) -> str | None:
    parts = shlex.split(context.hook_bin())
    path = parts[0].replace("$HOME", env.get("HOME") or str(Path.home())) if parts else ""
    return None if path and os.path.exists(path) else path


def launch(
    project: Path,
    claude_args: list[str],
    *,
    arm: str | None,
    lanes: Path | None,
    no_capture: bool,
    env: Mapping[str, str] = os.environ,
    today: date | None = None,
    which: Callable[[str], str | None] = shutil.which,
    probe: Callable[..., bool] = probe,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    capture: Callable[..., int] | None = None,
) -> int:
    claude_args = list(claude_args)
    try:
        arm = resolve_arm(arm, lanes, today or datetime.now(timezone.utc).date())
        claude = which("claude")
        if not claude:
            raise LaunchError("claude is not on PATH")
        resumed = _resume_id(claude_args)
        sid = resumed or str(uuid.uuid4())
        node = None
        pkg_runtime = Path()
        hooks_json: dict = {}
        if arm == "on":
            problems = runtime.check()
            if problems:
                raise LaunchError("Context Mode's runtime is not ready, refusing to launch:\n  " + "\n  ".join(problems))
            node_path = which("node")
            facts = runtime.node_facts(node_path)
            found = runtime.marker(facts["abi"])
            if not found or not found.get("node_path"):
                raise LaunchError(f"no runtime marker: run `{runtime.BOOTSTRAP_CMD}`")
            node = found["node_path"]
            pkg_runtime = runtime.runtime_dir(facts["abi"])
            try:
                hooks_json = json.loads((runtime.package_dir(pkg_runtime) / "hooks" / "hooks.json").read_text())
            except (OSError, ValueError) as exc:
                raise LaunchError(f"the runtime's hooks/hooks.json is unreadable: {exc}") from exc
        try:
            state = wiring.write_session(
                project, sid, arm, node=node or "node", runtime=pkg_runtime, hooks_json=hooks_json,
                now=datetime.now(timezone.utc),
            )
        except wiring.WiringError as exc:
            raise LaunchError(f"cannot wire the session: {exc}") from exc
        if arm == "on":
            entry = wiring.server_entry(state, node, pkg_runtime)
            if not probe(entry):
                raise LaunchError(
                    "Context Mode's server did not answer initialize; refusing to launch: "
                    "its hooks would steer subagents to tools that do not exist"
                )
    except (LaunchError, subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        emit.warn(f"context-mode run: {exc}")
        return 2

    for rule in ask_rules(project):
        emit.warn(f"permissions.ask rule {rule}: an `ask` prompt blocks an unattended session, and the replay refuses it (P-7)")
    if arm == "on" and (missing := _shim_missing(env)):
        emit.warn(f"the dkify shim {missing} does not exist: the guard-parity hooks (plan-gate, tag-gate) would fail to run; run `dkify setup`")

    argv = [claude]
    if not resumed:
        argv += ["--session-id", sid]
    argv += ["--mcp-config", str(state / "mcp.json"), "--settings", str(state / "settings.json"), *claude_args]
    emit.say(f"context-mode run: arm {arm}, session {sid}")
    code = run(argv, env=wiring.claude_env(env, state)).returncode

    if not no_capture:
        if capture is None:
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from run_usage import capture as run_capture  # noqa: PLC0415

            capture = run_capture.capture
        capture(project, session=sid)  # prints its own closing line
    return code
