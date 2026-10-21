#!/usr/bin/env python3
"""Maintainer-only actual-uv experiment; never installs dkify or reads a real registry.

Run with ``uv run python scripts/upgrade_recovery_spike.py``. All installation,
configuration and recovery state lives in one newly-created private directory.
The synthetic wheels are local test artifacts, not release distributions.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import platform
import shutil
import signal
import sys
import tempfile
import zipfile
from pathlib import Path

from dkify import proc

TOOL = "dkify-upgrade-probe"
BOUNDARIES = ("before_install", "install_unrecorded", "after_install", "before_share",
              "share_unrecorded", "after_share", "shim_unrecorded", "after_shim",
              "before_commit", "after_commit")
IDENTITIES = {"old": {"version": "1.0.0", "sha": "a" * 40},
              "new": {"version": "2.0.0", "sha": "b" * 40}}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic(path: Path, data: bytes) -> None:
    """Private before-images and write-ahead state survive process termination."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(name).unlink(missing_ok=True)


def save(path: Path, value: dict) -> None:
    atomic(path, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


def wheel(root: Path, name: str, version: str, module: str, code: str, *, tool=False) -> Path:
    """Build a minimal valid wheel using stdlib, including an integrity RECORD."""
    dist = name.replace("-", "_")
    info = f"{dist}-{version}.dist-info"
    metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
    if tool:
        metadata += "Requires-Dist: dkify-probe-dependency==1.0.0\n"
    files = {f"{module}.py": code.encode(), f"{info}/METADATA": metadata.encode(),
             f"{info}/WHEEL": b"Wheel-Version: 1.0\nGenerator: dkify-spike\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    if tool:
        files[f"{info}/entry_points.txt"] = f"[console_scripts]\n{TOOL} = {module}:main\n".encode()
    records = []
    for rel, data in files.items():
        encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        records.append(f"{rel},sha256={encoded},{len(data)}")
    files[f"{info}/RECORD"] = ("\n".join(records + [f"{info}/RECORD,,"]) + "\n").encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for rel, data in files.items():
            archive.writestr(rel, data)
    path = root / f"{dist}-{version}-py3-none-any.whl"
    atomic(path, buffer.getvalue())
    return path


def environment(root: Path, slot: str, cache: str) -> dict:
    """Allowlist, not inherited UV/PIP/config/provider credentials."""
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
    for key, rel in {"HOME": "home", "DKIFY_HOME": "dk-home", "XDG_CONFIG_HOME": "config",
                     "XDG_DATA_HOME": "data", "XDG_CACHE_HOME": "xdg-cache", "TMPDIR": "tmp",
                     "CODEX_HOME": "codex", "CLAUDE_CONFIG_DIR": "claude", "OMP_CONFIG_DIR": "omp",
                     "UV_TOOL_DIR": f"{slot}/tools", "UV_TOOL_BIN_DIR": f"{slot}/bin",
                     "UV_CACHE_DIR": cache}.items():
        path = root / rel
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        env[key] = str(path)
    env.update(UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never", UV_NO_CONFIG="1",
               UV_NO_PROGRESS="1", PIP_CONFIG_FILE=os.devnull, PYTHONNOUSERSITE="1")
    return env


def call(argv: list[str], root: Path, env: dict, *, timeout_s=45) -> tuple[int, str, str]:
    code, out, err, timeout = proc.run(argv, cwd=root, env=env, timeout=timeout_s)
    if timeout:
        raise RuntimeError(f"timed out: {argv[0]}")
    return code, out.decode(), err.decode()


def install(root: Path, receipt: dict, label: str, *, slot="live", cache="install-cache") -> None:
    code, _, error = call([receipt["uv"], "--no-config", "--offline", "tool", "install", "--force",
                          "--python", receipt["python"], "--no-index", "--find-links", str(root / "artifacts"),
                          str(root / "artifacts" / receipt["wheels"][label])], root, environment(root, slot, cache))
    if code:
        raise RuntimeError(f"uv install failed ({code}): {error.strip()}")


def verify_runtime(root: Path, label: str, *, slot="live") -> dict:
    code, out, error = call([str(root / slot / "bin" / TOOL)], root, environment(root, slot, "verify-cache"))
    if code:
        raise RuntimeError(f"runtime verification failed ({code}): {error.strip()}")
    value = json.loads(out)
    expected = dict(IDENTITIES[label], dependency="retained-1")
    if value != expected:
        raise RuntimeError(f"runtime identity mismatch: {value}")
    return value


def prepare(root: Path, uv: str) -> dict:
    artifacts = root / "artifacts"
    artifacts.mkdir(mode=0o700)
    wheel(artifacts, "dkify-probe-dependency", "1.0.0", "probe_dependency", "VALUE = 'retained-1'\n")
    wheels = {}
    for label, identity in IDENTITIES.items():
        code = ("import json\nfrom probe_dependency import VALUE\n"
                f"def main():\n print(json.dumps(dict({identity!r}, dependency=VALUE)))\n")
        wheels[label] = wheel(artifacts, TOOL, identity["version"], "upgrade_probe", code, tool=True).name
    receipt = {"uv": uv, "python": str(Path(sys.executable).resolve()), "wheels": wheels,
               "artifacts": {p.name: digest(p.read_bytes()) for p in artifacts.iterdir()},
               "phase": "preparing", "surfaces": {"share": "old-share\n", "shim": "old-shim\n"}}
    install(root, receipt, "old")
    verify_runtime(root, "old")
    # Recovery inputs must actually reconstruct an executable, including its dependency,
    # with an empty private cache before any live replacement can begin.
    install(root, receipt, "old", slot="recovery-proof", cache="empty-proof-cache")
    verify_runtime(root, "old", slot="recovery-proof")
    install(root, receipt, "new", slot="candidate-proof", cache="empty-candidate-cache")
    verify_runtime(root, "new", slot="candidate-proof")
    for name, content in receipt["surfaces"].items():
        atomic(root / name, content.encode())
    receipt["phase"] = "prepared"
    save(root / "journal.json", receipt)
    return receipt


def boundary(root: Path, receipt: dict, phase: str, crash: str | None) -> None:
    receipt["phase"] = phase
    save(root / "journal.json", receipt)
    if phase == crash:
        os.kill(os.getpid(), signal.SIGKILL)


def apply(root: Path, crash: str | None) -> dict:
    receipt = json.loads((root / "journal.json").read_text())
    boundary(root, receipt, "before_install", crash)
    install(root, receipt, "new")
    if crash == "install_unrecorded":
        os.kill(os.getpid(), signal.SIGKILL)
    boundary(root, receipt, "after_install", crash)
    verify_runtime(root, "new")
    boundary(root, receipt, "before_share", crash)
    atomic(root / "share", b"new-share\n")
    if crash == "share_unrecorded":
        os.kill(os.getpid(), signal.SIGKILL)
    boundary(root, receipt, "after_share", crash)
    atomic(root / "shim", b"new-shim\n")
    if crash == "shim_unrecorded":
        os.kill(os.getpid(), signal.SIGKILL)
    boundary(root, receipt, "after_shim", crash)
    boundary(root, receipt, "before_commit", crash)
    boundary(root, receipt, "after_commit", crash)
    return {"status": "activated", "identity": verify_runtime(root, "new")}


def recover(root: Path) -> dict:
    receipt = json.loads((root / "journal.json").read_text())
    for name, expected in receipt["artifacts"].items():
        path = root / "artifacts" / name
        # Only old distribution + dependency are required to recover a damaged candidate.
        if name == receipt["wheels"]["new"]:
            continue
        if not path.is_file() or digest(path.read_bytes()) != expected:
            return {"status": "recovery-required", "reason": f"recovery artifact missing or changed: {name}"}
    for name, before in receipt["surfaces"].items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.read_text() not in (before, f"new-{name}\n"):
            return {"status": "conflict", "reason": f"subsequent edit: {name}"}
    boundary(root, receipt, "recovering", None)
    try:
        # Always use a fresh cache, including on a retry of recovery itself.
        with tempfile.TemporaryDirectory(prefix="empty-recovery-", dir=root) as cache:
            install(root, receipt, "old", cache=Path(cache).name)
        value = verify_runtime(root, "old")
    except (OSError, ValueError, RuntimeError) as error:
        return {"status": "recovery-required", "reason": str(error)}
    for name, before in receipt["surfaces"].items():
        atomic(root / name, before.encode())
    boundary(root, receipt, "recovered", None)
    return {"status": "recovered", "identity": value}


def child(root: Path, operation: str, crash=None) -> tuple[int, dict]:
    argv = [sys.executable, str(Path(__file__).resolve()), "--worker", operation, "--root", str(root)]
    if crash:
        argv += ["--crash", crash]
    code, out, err = call(argv, root, environment(root, "helper", "helper-cache"))
    if code == -signal.SIGKILL:
        return code, {"status": "killed"}
    if not out:
        raise RuntimeError(f"helper returned {code}: {err}")
    return code, json.loads(out)


def experiment(root: Path, uv: str) -> dict:
    results = []
    scenarios = (*BOUNDARIES, "install_failure", "artifact_missing", "artifact_corrupt", "subsequent_edit")
    for name in scenarios:
        case = root / name
        case.mkdir(mode=0o700)
        receipt = prepare(case, uv)
        if name == "install_failure":
            atomic(case / "artifacts" / receipt["wheels"]["new"], b"invalid wheel")
            code, outcome = child(case, "apply")
            if code != 1 or outcome["status"] != "recovery-required":
                raise RuntimeError(f"invalid candidate was not rejected: {outcome}")
            previous_survived = verify_runtime(case, "old") == dict(IDENTITIES["old"], dependency="retained-1")
        else:
            point = name if name in BOUNDARIES else "after_share"
            code, outcome = child(case, "apply", point)
            if code != -signal.SIGKILL:
                raise RuntimeError(f"helper was not killed at {point}: {outcome}")
            previous_survived = None
        if name == "artifact_missing":
            (case / "artifacts" / receipt["wheels"]["old"]).unlink()
        elif name == "artifact_corrupt":
            atomic(case / "artifacts" / receipt["wheels"]["old"], b"damaged recovery")
        elif name == "subsequent_edit":
            atomic(case / "share", b"user edit\n")
        _, recovery = child(case, "recover")
        expected = "conflict" if name == "subsequent_edit" else "recovery-required" if name.startswith("artifact_") else "recovered"
        if recovery["status"] != expected:
            raise RuntimeError(f"{name}: expected {expected}, got {recovery}")
        if expected == "recovered":
            verify_runtime(case, "old")
            if any((case / surface).read_text() != value for surface, value in receipt["surfaces"].items()):
                raise RuntimeError("restored surface differs from before-image")
        if name == "subsequent_edit" and (case / "share").read_bytes() != b"user edit\n":
            raise RuntimeError("recovery overwrote subsequent edits")
        results.append({"scenario": name, "helper_exit": code, "recovery": recovery,
                        "failed_install_preserved_prior": previous_survived})
    _, uv_version, _ = call([uv, "--version"], root, environment(root, "version", "version-cache"))
    return {"platform": platform.platform(), "python": platform.python_version(), "uv": uv_version.strip(),
            "offline": True, "scenarios": results,
            "limits": ["Synthetic dependency-bearing wheels, not a dkify installation",
                       "SIGKILL at helper boundaries, not during uv's internal mutation",
                       "Process interruption, not machine power-loss or filesystem durability proof",
                       "No real projects, hook trust, legacy migration or fleet rollback exercised"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("apply", "recover"), help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--crash", choices=BOUNDARIES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        # The worker can touch only a fresh experiment tree carrying our explicit marker.
        if not args.root or not (args.root.parent / ".recovery-spike").is_file():
            parser.error("worker root is not an isolated recovery experiment")
        try:
            result = apply(args.root, args.crash) if args.worker == "apply" else recover(args.root)
        except (OSError, ValueError, RuntimeError) as error:
            result = {"status": "recovery-required", "reason": str(error)}
        print(json.dumps(result))
        return 0 if result["status"] in ("activated", "recovered") else 1
    uv = shutil.which("uv")
    if not uv:
        parser.error("uv is required for the actual installation experiment")
    # Keep all experiment writes inside the invocation directory, never the real tool home.
    with tempfile.TemporaryDirectory(prefix=".upgrade-spike-", dir=Path.cwd()) as temporary:
        root = Path(temporary)
        atomic(root / ".recovery-spike", b"synthetic installation only\n")
        print(json.dumps(experiment(root, uv), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
