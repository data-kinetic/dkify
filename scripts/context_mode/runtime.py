"""Bootstrap and check the Context Mode runtime (feature 004-context-mode-36, FR-017, FR-018; P-2, P-3).

The runtime lives under `<dk_home()>/runtimes/context-mode-<VERSION>-<ABI>/`, built in a generation directory and
swapped in with `os.replace`. Exactly four commands run (P-2); the marker is written last. Nothing here installs
or runs anything outside the generation dir, and the npm cache is the generation's own (A-6).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from dkify import emit, proc
from dkify.paths import dk_home

VERSION = "1.0.169"  # spec FR-017 and package.json: the one pinned version
PACKAGE = "context-mode"  # package.json dependency name
PIN_DIR = (
    Path(__file__).resolve().parent
)  # holds package.json and package-lock.json (T017)
PROXY = "http://127.0.0.1:9"  # research R-09: a closed local port, the neutraliser (discard port)
MARKER = ".dkify-runtime.json"  # data-model section 4
MARKER_SCHEMA = "dk.context-mode-runtime.v1"  # data-model section 4
# research R-08: 14 hook commands over six events in hooks/hooks.json of 1.0.169
HOOK_EVENTS = {
    "PostToolUse": 1,
    "PreCompact": 1,
    "PreToolUse": 9,
    "UserPromptSubmit": 1,
    "SessionStart": 1,
    "Stop": 1,
}
SENTINEL_VAR = "CONTEXT_MODE_MCP_SENTINEL_DIR"  # read by hooks/core/mcp-ready.mjs, not by the server (R1 = A)
SENTINEL_PREFIX = "context-mode-mcp-ready-"  # the server's marker file prefix in /tmp

BOOTSTRAP_CMD = "uv run --project <dkify checkout> python <dkify checkout>/scripts/context_mode bootstrap"
SQLITE_SMOKE = "new (require('better-sqlite3'))(':memory:').close()"
# exits 0 if the fetch SUCCEEDED (the neutraliser failed), 3 if it failed (the neutraliser held)
PROBE = "fetch('https://registry.npmjs.org/').then(() => process.exit(0), () => process.exit(3))"
FACTS_JS = (
    "JSON.stringify({node_version: process.version, abi: process.versions.modules, "
    "platform: process.platform + '-' + process.arch})"
)
HOOK_COMMAND = re.compile(
    r'^node "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/[A-Za-z0-9_.-]+\.mjs"$'
)
NATIVE_DEP = "better-sqlite3"  # the dependency hooks/ensure-deps.mjs checks for under the package dir (research R-14)
ENSURE_DEPS_LOOKUP = 'resolve(root, "node_modules", pkg)'  # the exact call the link below satisfies
NPM_TIMEOUT = 900
NODE_TIMEOUT = 60

#: `dkify.proc.run`'s shape: (exit code, stdout, stderr, timed out). Each command leads its own session, and a
#: timeout (or a signal to this process) ends its whole group, so no install-script child outlives a step.
Run = Callable[..., tuple[int, bytes, bytes, bool]]


def runtimes_dir() -> Path:
    return dk_home() / "runtimes"


def runtime_dir(abi: str) -> Path:
    return runtimes_dir() / f"context-mode-{VERSION}-{abi}"


def package_dir(runtime: Path) -> Path:
    return runtime / "node_modules" / PACKAGE


def lock_sha256() -> str:
    return hashlib.sha256((PIN_DIR / "package-lock.json").read_bytes()).hexdigest()


def node_facts(node: str, run: Run = proc.run) -> dict:
    """The node path, version, ABI and platform, from one `node -p` call."""
    code, out, _, late = run([node, "-p", FACTS_JS], cwd=None, timeout=NODE_TIMEOUT)
    if late:
        raise RuntimeError(f"`{node} -p` timed out after {NODE_TIMEOUT}s")
    if code != 0:
        raise RuntimeError(f"`{node} -p` exited {code}")
    facts = json.loads(out)
    return {
        "node_path": node,
        "node_version": facts["node_version"],
        "abi": facts["abi"],
        "platform": facts["platform"],
    }


def npm_env(gen: Path, base: Mapping[str, str]) -> dict:
    """The base environment, with npm's cache inside the generation and its update check off. HOME is untouched."""
    env = dict(base)
    env["npm_config_cache"] = str(gen / ".npm-cache")
    env["npm_config_update_notifier"] = "false"
    env["npm_config_audit"] = "false"
    env["npm_config_fund"] = "false"
    return env


def bootstrap_commands(gen: Path, node: str, npm: str) -> list[list[str]]:
    """Exactly the four P-2 commands, in order."""
    cache = str(gen / ".npm-cache")
    return [
        [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--cache", cache],
        [npm, "rebuild", "better-sqlite3", "--ignore-scripts=false", "--cache", cache],
        [node, "-e", SQLITE_SMOKE],
        [node, "-e", PROBE],
    ]


class _Step(Exception):
    pass


def native_dep_link(pkg: Path) -> Path:
    """Where the hooks look for better-sqlite3: `<package dir>/node_modules/better-sqlite3`."""
    return pkg / "node_modules" / NATIVE_DEP


def link_native_dep(runtime: Path) -> None:
    """Link the hoisted better-sqlite3 where hooks/ensure-deps.mjs looks (R-14). Install layout, not a package change."""
    hoisted = runtime / "node_modules" / NATIVE_DEP
    if not hoisted.is_dir():
        raise _Step(f"npm ci did not install {NATIVE_DEP} at {hoisted}")
    link = native_dep_link(package_dir(runtime))
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        raise _Step(f"{link} exists and is not a link: refusing to replace it")
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(os.path.join("..", "..", NATIVE_DEP))


def pinned_internals(pkg: Path) -> list[str]:
    """Problems with the two unpublished internals R1 = A relies on (empty = ok)."""
    problems: list[str] = []
    try:
        version = json.loads((pkg / "package.json").read_text()).get("version")
        if version != VERSION:
            problems.append(f"package.json version is {version!r}, not {VERSION}")
    except (OSError, ValueError) as exc:
        problems.append(f"package.json unreadable: {exc}")

    try:
        hooks = json.loads((pkg / "hooks" / "hooks.json").read_text()).get("hooks", {})
        counts: dict[str, int] = {}
        for event_name, groups in hooks.items():
            commands = [
                h.get("command", "") for g in groups for h in g.get("hooks", [])
            ]
            counts[event_name] = len(commands)
            for command in commands:
                if not HOOK_COMMAND.match(command):
                    problems.append(
                        f"hook command does not match the pinned shape: {command!r}"
                    )
        if counts != HOOK_EVENTS:
            problems.append(f"hook events are {counts}, not {HOOK_EVENTS}")
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        problems.append(f"hooks/hooks.json unreadable or malformed: {exc}")

    try:
        text = (pkg / "hooks" / "core" / "mcp-ready.mjs").read_text()
        if f"process.env.{SENTINEL_VAR}" not in text:
            problems.append(
                f"hooks/core/mcp-ready.mjs does not read process.env.{SENTINEL_VAR}"
            )
    except OSError as exc:
        problems.append(f"hooks/core/mcp-ready.mjs unreadable: {exc}")

    try:
        text = (pkg / "hooks" / "ensure-deps.mjs").read_text()
        if ENSURE_DEPS_LOOKUP not in text:
            problems.append(
                f"hooks/ensure-deps.mjs no longer looks up {ENSURE_DEPS_LOOKUP}: the better-sqlite3 link may not satisfy it, re-check"
            )
    except OSError as exc:
        problems.append(f"hooks/ensure-deps.mjs unreadable: {exc}")

    binary = native_dep_link(pkg) / "build" / "Release" / "better_sqlite3.node"
    if not binary.is_file():
        problems.append(f"{binary} is missing: the hooks would run npm to heal it")

    try:
        server = (pkg / "server.bundle.mjs").read_text(errors="replace")
        if SENTINEL_PREFIX not in server:
            problems.append(f"server.bundle.mjs has no {SENTINEL_PREFIX} marker")
        if SENTINEL_VAR in server:
            problems.append(
                f"server.bundle.mjs now honours {SENTINEL_VAR}: R1 = A's wrapper is no longer needed, re-check"
            )
    except OSError:
        problems.append("server.bundle.mjs is missing (the server is never start.mjs)")
    return problems


def marker(abi: str) -> dict | None:
    try:
        data = json.loads((runtime_dir(abi) / MARKER).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def bootstrap(
    *,
    node: str | None = None,
    npm: str | None = None,
    run: Run = proc.run,
    env: Mapping[str, str] = os.environ,
) -> int:
    node = node or shutil.which("node")
    npm = npm or shutil.which("npm")
    for name, found in (("node", node), ("npm", npm)):
        if not found:
            emit.event(
                "error", f"bootstrap: {name} not found on PATH", step=f"find-{name}"
            )
            return 1
    try:
        facts = node_facts(node, run)
    except (
        RuntimeError,
        OSError,
        ValueError,
        KeyError,
    ) as exc:
        emit.event(
            "error", f"bootstrap: cannot read node facts: {exc}", step="node-facts"
        )
        return 1

    target = runtime_dir(facts["abi"])
    gen = runtimes_dir() / f".gen-{os.getpid()}-{secrets.token_hex(3)}"
    old: Path | None = None
    step = "prepare"
    try:
        gen.mkdir(parents=True)
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(PIN_DIR / name, gen / name)
        emit.event(
            "context_mode.bootstrap",
            "bootstrap: pin copied",
            step=step,
            generation=str(gen),
        )

        base_env = npm_env(gen, env)
        probe_env = {**base_env, "NODE_USE_ENV_PROXY": "1", "HTTPS_PROXY": PROXY}
        names = ["npm-ci", "npm-rebuild", "sqlite-smoke", "proxy-probe"]
        for step, argv in zip(names, bootstrap_commands(gen, node, npm), strict=True):
            emit.event(
                "context_mode.bootstrap", f"bootstrap: {step}", step=step, argv=argv
            )
            limit = NODE_TIMEOUT if step in ("sqlite-smoke", "proxy-probe") else NPM_TIMEOUT
            code, _, _, late = run(
                argv,
                cwd=gen,
                env=probe_env if step == "proxy-probe" else base_env,
                timeout=limit,
            )
            if late:
                raise _Step(f"timed out after {limit}s; its process group was ended")
            want = 3 if step == "proxy-probe" else 0
            if code != want:
                why = (
                    "the fetch reached the network: the proxy neutraliser did not hold"
                    if step == "proxy-probe" and code == 0
                    else f"exited {code}"
                )
                raise _Step(why)

        step = "link-native-dep"
        emit.event(
            "context_mode.bootstrap",
            f"bootstrap: {step}",
            step=step,
            link=str(native_dep_link(package_dir(gen))),
        )
        link_native_dep(gen)

        step = "pinned-internals"
        problems = pinned_internals(package_dir(gen))
        if problems:
            raise _Step("; ".join(problems))

        step = "marker"
        shutil.rmtree(gen / ".npm-cache", ignore_errors=True)
        (gen / MARKER).write_text(
            json.dumps(
                {
                    "schema": MARKER_SCHEMA,
                    "version": VERSION,
                    "lock_sha256": lock_sha256(),
                    **facts,
                    "proxy_probe": "ok",
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )

        step = "swap"
        if target.exists():
            old = runtimes_dir() / f".old-{os.getpid()}-{secrets.token_hex(3)}"
            os.replace(target, old)
        try:
            os.replace(gen, target)
        except OSError:
            if old is not None:
                os.replace(old, target)
                old = None
            raise
    except (_Step, OSError) as exc:
        shutil.rmtree(gen, ignore_errors=True)
        emit.event("error", f"bootstrap failed at {step}: {exc}", step=step)
        return 1
    except proc.Signalled as exc:  # the step's group is already ended; the generation goes with it
        shutil.rmtree(gen, ignore_errors=True)
        emit.event("error", f"bootstrap interrupted at {step} by {exc.name}", step=step)
        raise
    if old is not None:
        shutil.rmtree(old, ignore_errors=True)
    emit.event(
        "context_mode.bootstrap",
        f"bootstrap: ready at {target}",
        step="ready",
        runtime=str(target),
    )
    return 0


def check(*, node: str | None = None, run: Run = proc.run) -> list[str]:
    """Problems that stop a launch (empty = ready)."""
    node = node or shutil.which("node")
    if not node:
        return ["node is not on PATH"]
    try:
        facts = node_facts(node, run)
    except (
        RuntimeError,
        OSError,
        ValueError,
        KeyError,
    ) as exc:
        return [f"cannot read node facts: {exc}"]
    found = marker(facts["abi"])
    if found is None:
        return [f"no runtime for node ABI {facts['abi']}: run `{BOOTSTRAP_CMD}`"]
    problems: list[str] = []
    expected = {
        "schema": MARKER_SCHEMA,
        "version": VERSION,
        "lock_sha256": lock_sha256(),
        "node_path": facts["node_path"],
        "node_version": facts["node_version"],
        "abi": facts["abi"],
        "platform": facts["platform"],
    }
    for key, want in expected.items():
        if found.get(key) != want:
            problems.append(
                f"marker {key} is {found.get(key)!r}, expected {want!r}: run `{BOOTSTRAP_CMD}`"
            )
    if found.get("proxy_probe") != "ok":
        problems.append(
            f"marker proxy_probe is {found.get('proxy_probe')!r}, not 'ok': run `{BOOTSTRAP_CMD}`"
        )
    if not (package_dir(runtime_dir(facts["abi"])) / "server.bundle.mjs").is_file():
        problems.append(
            f"server.bundle.mjs is missing from the runtime: run `{BOOTSTRAP_CMD}`"
        )
    return problems


if __name__ == "__main__":  # the CLI is wired in T022
    sys.exit("use `python scripts/context_mode bootstrap|check`")
