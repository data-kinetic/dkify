"""Context Mode per-session wiring (004-context-mode-36 T020; FR-019, FR-022; P-3 ... P-6, P-10, P-11)."""

import json
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from context_mode import runtime as rt  # noqa: E402
from context_mode import wiring  # noqa: E402

import dkify  # noqa: E402

LINE = ".".join(dkify.__version__.split(".")[:2])  # the running dkify's major.minor, as the launcher exports it

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "context-mode" / "hooks-structure.json"
NODE = "/opt/my node/bin/node"
HOOK_CMD = '"$HOME/.dk/bin/dkify"'


def build_hooks(rows=None) -> dict:
    rows = rows if rows is not None else json.loads(FIXTURE.read_text())["hooks"]
    hooks: dict[str, list] = {}
    for r in rows:
        group = {"hooks": [{"type": "command", "command": f'node "${{CLAUDE_PLUGIN_ROOT}}/hooks/{r["script"]}.mjs"'}]}
        if r["matcher"]:
            group["matcher"] = r["matcher"]
        hooks.setdefault(r["event"], []).append(group)
    return {"hooks": hooks}


@pytest.fixture
def env(tmp_path):
    project = tmp_path / "my project"
    runtime = tmp_path / "dk home" / "runtimes" / "context-mode-1.0.169-127"
    return project, runtime, wiring.state_dir(project, "abc-123")


def settings_on(env, **kw):
    project, runtime, state = env
    return wiring.settings("on", state=state, node=NODE, runtime=runtime, hooks_json=build_hooks(), hook_command=HOOK_CMD, **kw)


def test_fixture_has_14_over_six_events():
    hooks = build_hooks()["hooks"]
    assert wiring._commands(hooks) == rt.HOOK_EVENTS


def test_golden_mcp_json(env):
    project, runtime, state = env
    pkg = rt.package_dir(runtime)
    assert wiring.mcp_config("on", state, NODE, runtime) == {
        "mcpServers": {
            "plugin_context-mode_context-mode": {
                "type": "stdio",
                "command": "/bin/sh",
                "args": ["-c", wiring.WRAPPER, "cm-server", str(state / "sentinel"), NODE, str(pkg / "server.bundle.mjs")],
                "env": {
                    "CONTEXT_MODE_DIR": str(state / "cm"),
                    "CONTEXT_MODE_MCP_SENTINEL_DIR": str(state / "sentinel"),
                    "CTX_FETCH_STRICT": "1",
                    "NODE_USE_ENV_PROXY": "1",
                    "HTTPS_PROXY": "http://127.0.0.1:9",
                    "npm_config_cache": str(state / "npm-cache"),
                    "npm_config_offline": "true",
                    "npm_config_update_notifier": "false",
                },
            }
        }
    }
    assert wiring.mcp_config("off", state, NODE, runtime) == {"mcpServers": {}}
    assert "start.mjs" not in json.dumps(wiring.mcp_config("on", state, NODE, runtime))


def test_golden_settings_on(env):
    project, runtime, state = env
    s = settings_on(env)
    assert s["permissions"] == {"deny": ["mcp__plugin_context-mode_context-mode__ctx_upgrade"]}
    hooks = s["hooks"]
    assert set(hooks) == set(rt.HOOK_EVENTS)
    assert len(hooks["PreToolUse"]) == 10 and len(hooks["PostToolUse"]) == 2
    matcher = "mcp__plugin_context-mode_context-mode__(ctx_execute|ctx_execute_file|ctx_batch_execute)"
    assert hooks["PreToolUse"][-1] == {
        "matcher": matcher,
        "hooks": [{"type": "command", "command": f"{HOOK_CMD} hook plan-gate", "timeout": 30}],
    }
    assert hooks["PostToolUse"][-1] == {
        "matcher": matcher,
        "hooks": [{"type": "command", "command": f"{HOOK_CMD} hook tag-gate", "timeout": 30}],
    }
    ctx = [h["command"] for g in hooks["PreToolUse"][:-1] for h in g["hooks"]]
    assert len(ctx) == 9
    assert hooks["PreToolUse"][0]["matcher"] == "Bash"


def test_golden_settings_off(env):
    project, runtime, state = env
    assert wiring.settings("off", state=state, node=NODE, runtime=runtime, hooks_json=build_hooks()) == {}
    extra = {"Stop": [{"hooks": [{"type": "command", "command": "rec"}]}]}
    assert wiring.settings("off", state=state, node=NODE, runtime=runtime, hooks_json=build_hooks(), extra_hooks=extra) == {"hooks": extra}


def test_extra_hooks_append(env):
    extra = {"Stop": [{"hooks": [{"type": "command", "command": "rec"}]}]}
    s = settings_on(env, extra_hooks=extra)
    assert s["hooks"]["Stop"][-1] == extra["Stop"][0]
    assert len(s["hooks"]["Stop"]) == 2


def test_rewritten_commands(env):
    project, runtime, state = env
    hooks = settings_on(env)["hooks"]
    prefix = wiring._prefix(state)
    pkg = str(rt.package_dir(runtime))
    count = 0
    for event, groups in hooks.items():
        for g in groups:
            for h in g["hooks"]:
                if h["command"].startswith(HOOK_CMD):
                    continue
                count += 1
                c = h["command"]
                assert c.startswith(prefix)
                assert "${CLAUDE_PLUGIN_ROOT}" not in c and "/start.mjs" not in c
                argv = shlex.split(c)
                assert argv[:7] == [
                    f"CLAUDE_CONFIG_DIR={state / 'cfg'}",
                    f"CONTEXT_MODE_MCP_SENTINEL_DIR={state / 'sentinel'}",
                    "NODE_USE_ENV_PROXY=1",
                    "HTTPS_PROXY=http://127.0.0.1:9",
                    f"npm_config_cache={state / 'npm-cache'}",
                    "npm_config_offline=true",
                    "npm_config_update_notifier=false",
                ]
                assert argv[7] == NODE
                assert argv[8].startswith(pkg + "/hooks/")
    assert count == 14


def test_planted_unprefixed_command_refused(env, monkeypatch):
    project, runtime, state = env
    monkeypatch.setattr(wiring, "_prefix", lambda s: "")
    with pytest.raises(wiring.WiringError):
        wiring.rewrite_hooks(build_hooks(), state=state, node=NODE, runtime=runtime)


def test_hook_missing_npm_settings_refused(env, monkeypatch):
    project, runtime, state = env
    full = wiring._prefix(state)
    monkeypatch.setattr(wiring, "_prefix", lambda s: full.split(" npm_config_")[0] + " ")
    with pytest.raises(wiring.WiringError, match="isolation prefix"):
        wiring.rewrite_hooks(build_hooks(), state=state, node=NODE, runtime=runtime)


def test_npm_env_in_server_and_not_in_claude_env(env):
    project, runtime, state = env
    want = {
        "npm_config_cache": str(state / "npm-cache"),
        "npm_config_offline": "true",
        "npm_config_update_notifier": "false",
    }
    assert wiring.NPM_ENV(state) == want
    server = wiring.server_entry(state, NODE, runtime)
    assert all(server["env"][k] == v for k, v in want.items())
    assert not any(k in wiring.claude_env({}, state) for k in want)
    base = {"npm_config_cache": "/mine"}
    assert wiring.claude_env(base, state)["npm_config_cache"] == "/mine"


def test_non_node_command_refused(env):
    project, runtime, state = env
    h = build_hooks()
    h["hooks"]["Stop"][0]["hooks"][0]["command"] = "sh evil.sh"
    with pytest.raises(wiring.WiringError):
        wiring.rewrite_hooks(h, state=state, node=NODE, runtime=runtime)


def test_planted_15th_and_13_refused(env):
    project, runtime, state = env
    rows = json.loads(FIXTURE.read_text())["hooks"]
    with pytest.raises(wiring.WiringError):
        wiring.rewrite_hooks(build_hooks(rows + [{"event": "PreToolUse", "matcher": "X", "script": "x"}]), state=state, node=NODE, runtime=runtime)
    with pytest.raises(wiring.WiringError):
        wiring.rewrite_hooks(build_hooks(rows[:-1]), state=state, node=NODE, runtime=runtime)
    with pytest.raises(wiring.WiringError):
        wiring.rewrite_hooks(build_hooks(rows + [{"event": "SessionEnd", "matcher": "", "script": "x"}]), state=state, node=NODE, runtime=runtime)


def test_claude_env(env):
    project, runtime, state = env
    base = {
        "PATH": "/bin",
        "TMPDIR": "/t",
        "CLAUDE_CONFIG_DIR": "/x",
        "NODE_USE_ENV_PROXY": "1",
        "HTTPS_PROXY": "p",
        "CONTEXT_MODE_MCP_SENTINEL_DIR": "/s",
    }
    out = wiring.claude_env(base, state)
    assert out == {
        "PATH": "/bin",
        "TMPDIR": "/t",
        "CONTEXT_MODE_DIR": str(state / "cm"),
        "CTX_FETCH_STRICT": "1",
        "DKIFY_VERSION": LINE,  # the line of the dkify running the launcher
    }
    assert "CLAUDE_CONFIG_DIR" in base


def test_the_session_runs_the_launchers_dkify_line(env, monkeypatch):
    """The session's `dkify` is the launcher's own line, never a pin that outlives a port (3.6 -> 3.7.2)."""
    import dkify

    monkeypatch.setattr(dkify, "__version__", "3.9.4")
    assert wiring.claude_env({}, env[2])["DKIFY_VERSION"] == "3.9"


def test_bad_session_id_refused(tmp_path):
    for bad in ("", "../x", "a/b", "a b", "a.b"):
        with pytest.raises(wiring.WiringError):
            wiring.state_dir(tmp_path, bad)


def test_write_session_paths_and_files(env, tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dk home"))
    project, runtime, state = env
    now = datetime(2026, 10, 6, tzinfo=timezone.utc)
    got = wiring.write_session(project, "abc-123", "on", node=NODE, runtime=runtime, hooks_json=build_hooks(), now=now)
    assert got == state == project / ".dk" / "runs" / "context-mode" / "abc-123"
    for sub in ("cfg", "cm", "sentinel"):
        assert (state / sub).is_dir()
    req = json.loads((state / "request.json").read_text())
    assert req == {
        "schema": "dk.context-mode-request.v1",
        "session_id": "abc-123",
        "arm": "on",
        "version": rt.VERSION,
        "patch_sha": None,
        "runtime": str(runtime),
        "requested_at": now.isoformat(),
    }
    assert json.loads((state / "mcp.json").read_text())["mcpServers"]
    s = json.loads((state / "settings.json").read_text())
    assert len(s["hooks"]["PreToolUse"]) == 10
    assert not list(state.glob("*.tmp-*"))
    # P-10: every generated path is under the state dir or the runtime, none under home
    blob = (state / "mcp.json").read_text() + (state / "settings.json").read_text()
    home = str(Path.home())
    assert home not in blob.replace(str(tmp_path), "")
    off = wiring.write_session(project, "off-1", "off", node=NODE, runtime=runtime, hooks_json=build_hooks(), now=now)
    assert json.loads((off / "settings.json").read_text()) == {}
    assert json.loads((off / "mcp.json").read_text()) == {"mcpServers": {}}


def test_wrapper_writes_marker_with_exec_pid(tmp_path):
    sentinel = tmp_path / "sen tinel"
    sentinel.mkdir()
    script = tmp_path / "standin.sh"
    script.write_text('printf "%s" "$$" > "$(dirname "$0")/child-pid"\n')
    proc = subprocess.run(
        ["/bin/sh", "-c", wiring.WRAPPER, "cm-server", str(sentinel), "/bin/sh", str(script)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0
    markers = list(sentinel.glob(rt.SENTINEL_PREFIX + "*"))
    assert len(markers) == 1
    pid = markers[0].name[len(rt.SENTINEL_PREFIX) :]
    assert markers[0].read_text() == pid
    assert (tmp_path / "child-pid").read_text() == pid  # exec handed the same pid to the stand-in
