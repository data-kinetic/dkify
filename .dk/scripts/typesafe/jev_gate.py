"""jev_gate — the stdlib launcher `.dk/gates.yaml` runs in front of dk_jev.py.

    python3 .dk/scripts/typesafe/jev_gate.py [dk_jev gate args…]

WHY IT EXISTS. dk_jev.py is a PEP 723 script: `uv run --script` resolves its dependency
(`typesafe-sdk`) before a line of it runs. Called directly from gates.yaml, that made uv
itself a failure point the script could not guard against: no uv on PATH is a shell 127,
which dkify reads as `gate_unavailable` and parks the task; a cold cache with PyPI
unreachable is a uv error, which blocked the task even in `shadow`. This launcher needs
nothing but python3 >= 3.9 and turns every such case into an `on_error` decision.

Exit codes are 0 or 1, always:
  * mode off (DK_JEV_MODE, else `jev.mode` in .dk/config.yaml)   -> 0, no uv, no network
  * uv not on PATH                                              -> on_error (open 0 / block 1)
  * uv ran the script (it printed dk_jev.SENTINEL)              -> the code the sentinel reports
  * uv failed before the script ran (no sentinel)               -> on_error
  * past the deadline (DK_JEV_TIMEOUT_S, default 80s)           -> on_error
  * SIGTERM / SIGINT, or the launcher itself breaking           -> on_error

EVERY ONE OF THOSE on_error PATHS LEAVES A ROW. dk_jev.py writes its own row to
.dk/telemetry/jev/gate.jsonl whenever it runs; when it never ran, or was cut off, this
launcher writes `{"decision": "error", "reason": …}` there instead (best effort: a row it
cannot write never changes the exit code), so a gate that failed to start is visible.

THE DEADLINE sits below the gate's `timeout_s: 90` on purpose. dkify's gate runner kills
only the process it started, so a gate that ran out its 90s left uv and dk_jev.py orphaned
and reported a failure (exit -1) that blocked the task even in shadow. uv runs in its own
session here, and the deadline, a signal or any error takes the whole process group down.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "dk_jev.py"
SENTINEL = "jev: done"  # dk_jev.SENTINEL; kept literal so this file imports nothing local
MODES = ("off", "shadow", "enforce")
ON_ERROR = ("open", "block")
DEFAULT_DEADLINE_S = 80.0
KILL_GRACE_S = 2.0


# --- the `jev:` block parser: IDENTICAL in dk_jev.py and jev_gate.py (a test compares) ---

PARSE_NOTE = "jev: could not parse the `jev:` block in .dk/config.yaml; using the defaults"


def _strip_comment(text):
    """`text` without a trailing `# comment`. A `#` opens a comment at the start or after
    whitespace, and never inside quotes (`model: 'a#b'` keeps its `#`)."""
    quote = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
    return text.rstrip()


def _scalar(raw):
    """One YAML scalar as text: comment dropped, surrounding quotes removed."""
    raw = _strip_comment(raw).strip()
    if len(raw) >= 2 and raw[0] in ("'", '"') and raw[-1] == raw[0]:
        return raw[1:-1]
    return raw


def _flow_mapping(text):
    """`{mode: off, on_error: block}` as a dict of strings; None when it is not one flat,
    single-line flow mapping of scalars."""
    if not (text.startswith("{") and text.endswith("}")):
        return None
    inner = text[1:-1]
    pieces, current, quote = [], "", None
    for ch in inner:
        if quote:
            quote = None if ch == quote else quote
        elif ch in ("'", '"'):
            quote = ch
        elif ch in "{}[]":
            return None
        elif ch == ",":
            pieces.append(current)
            current = ""
            continue
        current += ch
    if quote:
        return None
    pieces.append(current)
    values = {}
    for piece in pieces:
        if not piece.strip():
            continue
        key, sep, value = piece.partition(":")
        if not sep or not key.strip():
            return None
        values[key.strip()] = _scalar(value)
    return values


def _parse_jev_block(lines):
    """(values, unparseable) for the top-level `jev:` key of config.yaml's lines.

    Handles what dkify writes and what a person plausibly types: a block of flat
    `key: value` lines, a comment after `jev:`, a one-line flow mapping, `null`/`{}`.
    Keys of a nested sub-mapping are skipped, never mistaken for the block's own.
    Anything else under `jev:` (a list, a bare scalar, a broken flow) is unparseable.
    """
    for index, line in enumerate(lines):
        if not line.strip() or line[:1] in (" ", "\t") or line.lstrip().startswith("#"):
            continue
        key, sep, rest = line.partition(":")
        if key.strip() != "jev" or not sep:
            continue
        rest = _strip_comment(rest).strip()
        if rest in ("null", "~", "{}"):
            return {}, False
        if rest:
            flow = _flow_mapping(rest)
            return ({}, True) if flow is None else (flow, False)
        values, child = {}, None
        for sub in lines[index + 1:]:
            if not sub.strip() or sub.lstrip().startswith("#"):
                continue
            indent = len(sub) - len(sub.lstrip(" \t"))
            if indent == 0:
                break
            if child is None:
                child = indent
            if indent > child:
                continue  # inside a nested sub-mapping
            if indent < child:
                return {}, True
            sub_key, sub_sep, value = sub.strip().partition(":")
            if not sub_sep or not sub_key.strip() or sub_key.startswith("-"):
                return {}, True
            value = _scalar(value)
            if value:  # an empty value opens a nested sub-mapping: not a key of ours
                values[sub_key.strip()] = value
        return values, False
    return {}, False


def _normalise(values):
    """Case-insensitive `mode`/`on_error`; YAML 1.1's false spellings of mode mean off."""
    out = dict(values)
    for key in ("mode", "on_error"):
        if out.get(key):
            out[key] = out[key].strip().lower()
    if out.get("mode") in ("false", "no"):
        out["mode"] = "off"
    return out


def read_config_block(root):
    """The `jev:` block of `root/.dk/config.yaml` as flat, normalised strings; {} when
    there is none. Prints PARSE_NOTE (and returns {}) when it is present but unreadable."""
    try:
        text = (root / ".dk" / "config.yaml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    values, unparseable = _parse_jev_block(text.splitlines())
    if unparseable:
        print(PARSE_NOTE)
        return {}
    return _normalise(values)

# --- end of the shared parser ---



def resolve(root, env=None):
    """(mode, on_error): DK_JEV_* env > `jev:` in .dk/config.yaml > shadow / open."""
    env = os.environ if env is None else env
    config = read_config_block(root)
    overrides = _normalise({"mode": env.get("DK_JEV_MODE") or "",
                            "on_error": env.get("DK_JEV_ON_ERROR") or ""})

    def pick(key, allowed, default):
        for candidate in (overrides.get(key), config.get(key)):
            if candidate and candidate in allowed:
                return candidate
        return default

    return pick("mode", MODES, "shadow"), pick("on_error", ON_ERROR, "open")


def deadline_s():
    """DK_JEV_TIMEOUT_S when it is a positive number, else 80 (below the gate's 90)."""
    try:
        value = float(os.environ.get("DK_JEV_TIMEOUT_S", ""))
    except ValueError:
        return DEFAULT_DEADLINE_S
    return value if 0 < value < float("inf") else DEFAULT_DEADLINE_S


def config_root():
    """The main checkout (where dk_jev.py reads settings too), else the cwd."""
    try:
        out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return Path.cwd()
    if out.returncode == 0 and out.stdout.strip():
        return Path(out.stdout.strip()).parent
    return Path.cwd()


def _on_error(on_error):
    return 1 if on_error == "block" else 0


def _arg(argv, flag):
    """The value of `--flag X` or `--flag=X` in the argv forwarded to dk_jev.py, else ''."""
    for i, arg in enumerate(argv):
        if arg == flag and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith(flag + "="):
            return arg[len(flag) + 1:]
    return ""


def record_error(state, reason, detail=""):
    """Append an `error` row to gate.jsonl for a run dk_jev.py could not log itself.

    Best effort: any failure here is swallowed, because the exit code is the contract."""
    try:
        argv = state.get("argv", [])
        row = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": os.environ.get("DK_RUN_ID", ""),
            "feature": _arg(argv, "--feature") or os.environ.get("DK_FEATURE", ""),
            "task_id": _arg(argv, "--task-id") or os.environ.get("DK_TASK_ID", ""),
            "mode": state.get("mode", ""), "decision": "error", "reason": reason,
            "on_error": state.get("on_error", ""),
        }
        if detail:
            row["error"] = detail
        path = state.get("root") or config_root()
        path = Path(path) / ".dk" / "telemetry" / "jev" / "gate.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as fh:
            fh.write(json.dumps(row) + "\n")
    except Exception:
        pass


def _kill_group(proc):
    """SIGTERM the child's whole process group, then SIGKILL after a grace period."""
    if proc is None or not getattr(proc, "pid", 0):
        return
    if not hasattr(os, "killpg"):
        try:
            proc.kill()
        except OSError:
            pass
        return
    for sig, grace in ((signal.SIGTERM, KILL_GRACE_S), (signal.SIGKILL, KILL_GRACE_S)):
        try:
            os.killpg(proc.pid, sig)
        except OSError:  # the group is already gone
            pass
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            pass


_SENTINEL_CODE = re.compile(r"\(exit (-?\d+)\)")


def _launch(argv, on_error, state):
    cmd = ["uv", "run", "--quiet", "--script", str(SCRIPT), "gate"] + list(argv)
    extra = {"start_new_session": True} if hasattr(os, "killpg") else {}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **extra)
    state["proc"] = proc
    # A signal that arrived while Popen was starting uv found no process to kill, so the
    # handler only recorded it. uv is recorded now: act on it before anything else runs.
    if state.get("pending_signal") is not None:
        _interrupt(state, state["pending_signal"], on_error)
    seen = {"ran": False, "reported": None, "first": ""}

    def pump():
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace")
            sys.stdout.write(line if line.endswith("\n") else line + "\n")
            sys.stdout.flush()
            text = line.strip()
            if text.startswith(SENTINEL):
                seen["ran"] = True
                match = _SENTINEL_CODE.search(text)
                seen["reported"] = int(match.group(1)) if match else None
            elif text and not seen["first"]:
                seen["first"] = text

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    limit = deadline_s()
    try:
        code = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        reader.join(timeout=1)
        print(f"jev: timed out after {limit:g}s (on_error={on_error})", flush=True)
        record_error(state, "timeout", f"timed out after {limit:g}s")
        return _on_error(on_error)
    reader.join(timeout=5)
    if reader.is_alive():  # something in the group still holds the pipe open
        _kill_group(proc)

    if seen["ran"]:
        # The sentinel reports the script's own exit code; trust it over uv's.
        reported = code if seen["reported"] is None else seen["reported"]
        if reported in (0, 1):
            return reported
        print(f"jev: dk_jev.py exited {reported}; treating it as an error (on_error={on_error})")
        record_error(state, "unexpected_exit", f"dk_jev.py exited {reported}")
        return _on_error(on_error)
    first = seen['first'] or f'exit {code}'
    print(f"jev: could not start (uv): {first}")
    record_error(state, "gate_failed_to_start", first)
    return _on_error(on_error)


def _interrupt(state, signum, on_error):
    """Take the child's group down and exit per on_error — never 130/143."""
    _kill_group(state.get("proc"))
    print(f"jev: interrupted (signal {signum}); on_error={on_error}", flush=True)
    record_error(state, "interrupted", f"signal {signum}")
    os._exit(_on_error(on_error))


def _install_handlers(state, on_error):
    """SIGTERM/SIGINT go to `_interrupt`, at once or as soon as uv is recorded.

    Popen starts uv (in its own session) before `_launch` can record it. A signal in that
    window used to find no process, exit "interrupted" and leave uv's whole group running
    (DKOSPLAT-99). Until a process is recorded the handler only records the signal, and
    `_launch` acts on it the moment it records uv. Python runs handlers in the main thread
    between bytecodes, so the signal is seen either before that record or by the check
    straight after it, never by neither.
    """

    def handler(signum, _frame):
        if state.get("proc") is None:
            state["pending_signal"] = signum
            return
        _interrupt(state, signum, on_error)

    previous = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            previous[sig] = signal.signal(sig, handler)
        except (ValueError, OSError):  # not the main thread: nothing to install
            pass
    return previous


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    on_error = "open"
    state = {"proc": None, "argv": argv, "on_error": on_error}
    previous = {}
    try:
        root = config_root()
        mode, on_error = resolve(root)
        state.update(root=root, mode=mode, on_error=on_error)
        if mode == "off":
            print("jev: off (set jev.mode to shadow or enforce to enable)")
            return 0
        if shutil.which("uv") is None:
            print(f"jev: uv not found; skipping (on_error={on_error})")
            record_error(state, "gate_failed_to_start", "uv not found")
            return _on_error(on_error)
        previous = _install_handlers(state, on_error)
        return _launch(argv, on_error, state)
    except Exception as exc:  # the launcher itself broke: an outage, decided by on_error
        _kill_group(state["proc"])
        print(f"jev: launcher error ({type(exc).__name__}: {exc}); on_error={on_error}")
        record_error(state, "launcher_error", f"{type(exc).__name__}: {exc}")
        return _on_error(on_error)
    finally:
        for sig, handler in previous.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    sys.exit(main())
