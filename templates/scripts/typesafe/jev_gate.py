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
  * uv ran the script (it printed dk_jev.SENTINEL)              -> the script's code (0/1)
  * uv failed before the script ran (no sentinel)               -> on_error
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "dk_jev.py"
SENTINEL = "jev: done"  # dk_jev.SENTINEL; kept literal so this file imports nothing local
MODES = ("off", "shadow", "enforce")
ON_ERROR = ("open", "block")


def _scalar(raw: str) -> str:
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        quote = raw[0]
        closing = raw.find(quote, 1)
        return raw[1:closing] if closing > 0 else raw[1:]
    return raw.split(" #", 1)[0].strip()


def read_config_block(root: Path) -> dict:
    """The flat `jev:` block of `.dk/config.yaml` — the same reading as dk_jev.py's."""
    try:
        lines = (root / ".dk" / "config.yaml").read_text().splitlines()
    except OSError:
        return {}
    values: dict = {}
    in_block = False
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1] not in (" ", "\t"):
            key, sep, rest = line.partition(":")
            in_block = key.strip() == "jev" and sep == ":" and not _scalar(rest)
            continue
        if in_block:
            key, sep, rest = line.strip().partition(":")
            if sep and key:
                values[key.strip()] = _scalar(rest)
    if values.get("mode", "").lower() in ("false", "no"):
        values["mode"] = "off"
    return values


def resolve(root: Path, env=None) -> tuple:
    """(mode, on_error): DK_JEV_* env > `jev:` in .dk/config.yaml > shadow / open."""
    env = os.environ if env is None else env
    config = read_config_block(root)

    def pick(key: str, env_key: str, allowed: tuple, default: str) -> str:
        for candidate in (env.get(env_key), config.get(key)):
            if candidate and candidate in allowed:
                return candidate
        return default

    return (pick("mode", "DK_JEV_MODE", MODES, "shadow"),
            pick("on_error", "DK_JEV_ON_ERROR", ON_ERROR, "open"))


def config_root() -> Path:
    """The main checkout (where dk_jev.py reads settings too), else the cwd."""
    try:
        out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return Path.cwd()
    return Path(out.stdout.strip()).parent if out.returncode == 0 and out.stdout.strip() else Path.cwd()


def _on_error(on_error: str) -> int:
    return 1 if on_error == "block" else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    mode, on_error = resolve(config_root())
    if mode == "off":
        print("jev: off (set jev.mode to shadow or enforce to enable)")
        return 0
    if shutil.which("uv") is None:
        print(f"jev: uv not found; skipping (on_error={on_error})")
        return _on_error(on_error)

    cmd = ["uv", "run", "--quiet", "--script", str(SCRIPT), "gate", *argv]
    ran, first = False, ""
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1)
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            text = line.strip()
            if text.startswith(SENTINEL):
                ran = True
            elif text and not first:
                first = text
        code = proc.wait()
    except OSError as exc:
        ran, code, first = False, -1, f"{type(exc).__name__}: {exc}"

    if ran and code in (0, 1):
        return code
    if ran:  # the script ran and still returned something odd: not a verdict
        print(f"jev: dk_jev.py exited {code}; treating as an error (on_error={on_error})")
    else:
        print(f"jev: could not start (uv): {first or f'exit {code}'}")
    return _on_error(on_error)


if __name__ == "__main__":
    sys.exit(main())
