"""Per-session wiring for the Context Mode opt-in (feature 004-context-mode-36, FR-019-FR-023; P-3 ... P-6, P-10, P-11).

The only place Context Mode hook commands are rewritten: the launcher and the replay both call it.
Writes only under `<project>/.dk/runs/context-mode/<session>/`; never under the home directory.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import dkify
from dkify import context

from .runtime import HOOK_EVENTS, PROXY, SENTINEL_VAR, VERSION, package_dir

SERVER_NAME = "plugin_context-mode_context-mode"  # the hooks hard-code mcp__plugin_context-mode_context-mode__* (research R-08)
TOOL_PREFIX = "mcp__" + SERVER_NAME + "__"
UPGRADE_TOOL = TOOL_PREFIX + "ctx_upgrade"  # denied, P-6
SHELL_TOOLS = ("ctx_execute", "ctx_execute_file", "ctx_batch_execute")  # research R-08, FR-022
# R1 = A: `/bin/sh -c WRAPPER cm-server <sentinel> <node> <server>`; `exec` keeps the pid, so the marker holds node's pid
WRAPPER = 'printf \'%s\' "$$" > "$1/context-mode-mcp-ready-$$" && exec "$2" "$3"'
REQUEST_SCHEMA = "dk.context-mode-request.v1"  # data-model section 5
SESSION_ID = re.compile(r"[A-Za-z0-9_-]+")
CONFIG_VAR = "CLAUDE_CONFIG_DIR"
REQUIRED = (
    f"{CONFIG_VAR}=",
    f"{SENTINEL_VAR}=",
    "NODE_USE_ENV_PROXY=1",
    "HTTPS_PROXY=",
    "npm_config_cache=",
    "npm_config_offline=true",
    "npm_config_update_notifier=false",
)  # the isolation prefix, checked independently of how it was built
STRIPPED_ENV = (CONFIG_VAR, "NODE_USE_ENV_PROXY", "HTTPS_PROXY", SENTINEL_VAR)


class WiringError(Exception):
    """The hook set differs from the pinned one, or a command is not isolated: the build fails."""


def state_dir(project: Path, session_id: str) -> Path:
    if not SESSION_ID.fullmatch(session_id):
        raise WiringError(f"bad session id {session_id!r}")
    return Path(project) / ".dk" / "runs" / "context-mode" / session_id


def npm_env(state: Path) -> dict:
    """Defence in depth (R-14): a Context Mode process that spawns npm can neither reach the network nor write ~/.npm."""
    return {
        "npm_config_cache": str(state / "npm-cache"),
        "npm_config_offline": "true",
        "npm_config_update_notifier": "false",
    }


NPM_ENV = npm_env


def server_entry(state: Path, node: str, runtime: Path) -> dict:
    return {
        "type": "stdio",
        "command": "/bin/sh",
        "args": [
            "-c",
            WRAPPER,
            "cm-server",
            str(state / "sentinel"),
            node,
            str(package_dir(runtime) / "server.bundle.mjs"),
        ],
        "env": {
            "CONTEXT_MODE_DIR": str(state / "cm"),
            SENTINEL_VAR: str(state / "sentinel"),
            "CTX_FETCH_STRICT": "1",
            "NODE_USE_ENV_PROXY": "1",
            "HTTPS_PROXY": PROXY,
            **NPM_ENV(state),
        },
    }


def mcp_config(arm: str, state: Path, node: str, runtime: Path) -> dict:
    if arm == "on":
        return {"mcpServers": {SERVER_NAME: server_entry(state, node, runtime)}}
    return {"mcpServers": {}}


def _prefix(state: Path) -> str:
    return (
        f"{CONFIG_VAR}={shlex.quote(str(state / 'cfg'))} "
        f"{SENTINEL_VAR}={shlex.quote(str(state / 'sentinel'))} "
        f"NODE_USE_ENV_PROXY=1 HTTPS_PROXY={shlex.quote(PROXY)} "
        + "".join(f"{k}={shlex.quote(v)} " for k, v in NPM_ENV(state).items())
    )


def _commands(hooks: Mapping) -> dict[str, int]:
    return {
        event: sum(len(g.get("hooks", [])) for g in groups)
        for event, groups in hooks.items()
    }


def rewrite_hooks(hooks_json: dict, *, state: Path, node: str, runtime: Path) -> dict:
    hooks = hooks_json.get("hooks")
    if not isinstance(hooks, dict):
        raise WiringError("hooks.json has no `hooks` mapping")
    found = _commands(hooks)
    if found != HOOK_EVENTS:
        raise WiringError(f"hook set differs from the pinned one: {found} != {HOOK_EVENTS}")
    root = str(package_dir(runtime))
    prefix = _prefix(state)
    out: dict[str, list] = {}
    for event, groups in hooks.items():
        new_groups = []
        for group in groups:
            new_hooks = []
            for hook in group.get("hooks", []):
                command = hook.get("command", "")
                if not isinstance(command, str) or not command.startswith("node "):
                    raise WiringError(f"{event}: command does not start with `node `: {command!r}")
                rest = command[len("node ") :].replace("${CLAUDE_PLUGIN_ROOT}", root)
                new = prefix + shlex.quote(node) + " " + rest
                if not new.startswith(prefix) or "${CLAUDE_PLUGIN_ROOT}" in new:
                    raise WiringError(f"{event}: rewritten command is not isolated: {new!r}")
                new_hooks.append({**hook, "command": new})
            new_groups.append({**group, "hooks": new_hooks})
        out[event] = new_groups
    for event, groups in out.items():
        for group in groups:
            for hook in group["hooks"]:
                lead = shlex.split(hook["command"])[: len(REQUIRED)]
                if len(lead) < len(REQUIRED) or not all(w.startswith(t) for w, t in zip(lead, REQUIRED)):
                    raise WiringError(f"{event}: a command lacks the isolation prefix")
    return out


def guard_entries(hook_command: str | None = None) -> dict:
    cmd = hook_command or context.hook_bin()
    matcher = TOOL_PREFIX + "(" + "|".join(SHELL_TOOLS) + ")"

    def entry(name: str) -> list:
        return [
            {
                "matcher": matcher,
                "hooks": [{"type": "command", "command": f"{cmd} hook {name}", "timeout": 30}],
            }
        ]

    return {"PreToolUse": entry("plan-gate"), "PostToolUse": entry("tag-gate")}


def _merge(*maps: Mapping | None) -> dict:
    merged: dict[str, list] = {}
    for m in maps:
        for event, groups in (m or {}).items():
            merged.setdefault(event, []).extend(groups)
    return merged


def settings(
    arm: str,
    *,
    state: Path,
    node: str,
    runtime: Path,
    hooks_json: dict,
    hook_command: str | None = None,
    extra_hooks: Mapping | None = None,
) -> dict:
    if arm != "on":
        return {"hooks": _merge(extra_hooks)} if extra_hooks else {}
    rewritten = rewrite_hooks(hooks_json, state=state, node=node, runtime=runtime)
    return {
        "hooks": _merge(rewritten, guard_entries(hook_command), extra_hooks),
        "permissions": {"deny": [UPGRADE_TOOL]},
    }


def claude_env(base: Mapping, state: Path) -> dict:
    env = {k: v for k, v in base.items() if k not in STRIPPED_ENV}
    env.update(
        {
            "CONTEXT_MODE_DIR": str(state / "cm"),
            "CTX_FETCH_STRICT": "1",
            # X-G: the session's `dkify` is the launcher's own line (the router's override), whatever the project
            "DKIFY_VERSION": ".".join(dkify.__version__.split(".")[:2]),
        }
    )
    return env


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def write_session(
    project: Path,
    session_id: str,
    arm: str,
    *,
    node: str,
    runtime: Path,
    hooks_json: dict,
    now: datetime,
) -> Path:
    state = state_dir(project, session_id)
    for sub in ("cfg", "cm", "sentinel"):
        (state / sub).mkdir(parents=True, exist_ok=True)
    _write(
        state / "request.json",
        {
            "schema": REQUEST_SCHEMA,
            "session_id": session_id,
            "arm": arm,
            "version": VERSION,
            "patch_sha": None,
            "runtime": str(runtime),
            "requested_at": now.isoformat(),
        },
    )
    _write(state / "mcp.json", mcp_config(arm, state, node, runtime))
    _write(
        state / "settings.json",
        settings(arm, state=state, node=node, runtime=runtime, hooks_json=hooks_json),
    )
    return state
