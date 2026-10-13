"""The Context Mode launcher (004-context-mode-36 T022; FR-018, FR-020, FR-023; P-5, P-7, P-8, P-10).

Never starts the real claude, node, npm or Context Mode: a fake `node` (which is also the fake MCP server) and a
fake `claude` are small Python scripts on PATH, with DKIFY_HOME and CLAUDE_CONFIG_DIR in tmp_path.
"""

import json
import os
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from context_mode import launch, runtime as rt, wiring  # noqa: E402

from dkify import emit  # noqa: E402

import dkify  # noqa: E402

LINE = ".".join(dkify.__version__.split(".")[:2])  # the running dkify's major.minor, as the launcher exports it


@pytest.fixture(autouse=True)
def _human_mode(monkeypatch):
    """The launcher's warnings are read from stderr: a `cli.main(["--json", ...])` earlier in the same worker
    leaves `emit.JSON` on for the rest of the process."""
    monkeypatch.setattr(emit, "JSON", False)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "context-mode" / "hooks-structure.json"
ABI = "999"
FACTS = {"node_version": "v99.0.0", "abi": ABI, "platform": "test-x"}

FAKE_NODE = f'''#!{sys.executable}
import json, os, signal, subprocess, sys, time
if "-p" in sys.argv[1:2]:
    print(json.dumps({FACTS!r}))
    sys.exit(0)
mode = os.environ.get("FAKE_MODE", "answer")
sentinel = os.environ.get("CONTEXT_MODE_MCP_SENTINEL_DIR", "")
child = subprocess.Popen(["sleep", "300"])
with open(os.environ["FAKE_PIDS"], "w") as f:
    json.dump({{"pid": os.getpid(), "child": child.pid}}, f)
with open(os.environ["FAKE_SEEN"], "w") as f:
    json.dump({{"sentinel": sorted(os.listdir(sentinel)) if sentinel else None, "pid": os.getpid()}}, f)
if mode == "exit":
    sys.exit(3)
if mode == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if mode in ("answer", "stubborn_answer"):
    req = json.loads(sys.stdin.readline())
    print(json.dumps({{"jsonrpc": "2.0", "id": req["id"], "result": {{"protocolVersion": "2025-06-18"}}}}), flush=True)
    for _ in sys.stdin:
        pass
else:
    time.sleep(300)
'''

FAKE_CLAUDE = f'''#!{sys.executable}
import json, os, sys
keys = ["CONTEXT_MODE_DIR", "CTX_FETCH_STRICT", "DKIFY_VERSION", "CLAUDE_CONFIG_DIR", "NODE_USE_ENV_PROXY",
        "HTTPS_PROXY", "CONTEXT_MODE_MCP_SENTINEL_DIR", "TMPDIR"]
with open(os.environ["FAKE_CLAUDE_OUT"], "w") as f:
    json.dump({{"argv": sys.argv[1:], "env": {{k: os.environ.get(k) for k in keys}}}}, f)
sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))
'''


def hooks_json() -> dict:
    hooks: dict[str, list] = {}
    for r in json.loads(FIXTURE.read_text())["hooks"]:
        group = {"hooks": [{"type": "command", "command": f'node "${{CLAUDE_PLUGIN_ROOT}}/hooks/{r["script"]}.mjs"'}]}
        if r["matcher"]:
            group["matcher"] = r["matcher"]
        hooks.setdefault(r["event"], []).append(group)
    return {"hooks": hooks}


def script(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.fixture
def world(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    node = script(bindir / "node", FAKE_NODE)
    script(bindir / "claude", FAKE_CLAUDE)
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin")
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claudecfg"))
    monkeypatch.setenv("FAKE_CLAUDE_OUT", str(out / "claude.json"))
    monkeypatch.setenv("FAKE_PIDS", str(out / "pids.json"))
    monkeypatch.setenv("FAKE_SEEN", str(out / "seen.json"))
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    project = tmp_path / "proj"
    (project / ".dk").mkdir(parents=True)
    return {"tmp": tmp_path, "project": project, "node": node, "out": out}


def install_runtime(world):
    runtime = rt.runtime_dir(ABI)
    pkg = rt.package_dir(runtime)
    (pkg / "hooks").mkdir(parents=True)
    (pkg / "hooks" / "hooks.json").write_text(json.dumps(hooks_json()))
    (pkg / "server.bundle.mjs").write_text("// fake\n")
    (runtime / rt.MARKER).write_text(
        json.dumps(
            {
                "schema": rt.MARKER_SCHEMA,
                "version": rt.VERSION,
                "lock_sha256": rt.lock_sha256(),
                "node_path": str(world["node"]),
                **FACTS,
                "proxy_probe": "ok",
            }
        )
    )
    return runtime


def run_launch(world, args=("--", "-p", "hi"), **kw):
    kw.setdefault("arm", "on")
    kw.setdefault("lanes", None)
    kw.setdefault("no_capture", True)
    kw.setdefault("env", dict(os.environ))
    kw.setdefault("probe", lambda e: launch.probe(e, timeout=5))
    return launch.launch(world["project"], [a for a in args if a != "--"], **kw)


def claude_ran(world) -> dict:
    return json.loads((world["out"] / "claude.json").read_text())


def gone(pid: int) -> bool:
    for _ in range(40):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def entry_for(world, sid="probe-1"):
    runtime = install_runtime(world)
    state = wiring.state_dir(world["project"], sid)
    (state / "sentinel").mkdir(parents=True)
    return wiring.server_entry(state, str(world["node"]), runtime), state


# ---- arm resolution -------------------------------------------------------------------------------------------


def lanes_file(tmp_path, on_from, shape="flip"):
    data = {"flip": {"on_from": on_from}} if shape == "flip" else {"lanes": {"any-name": {"flip": {"on_from": on_from}}}}
    p = tmp_path / "lanes.json"
    p.write_text(json.dumps(data))
    return p


def test_arm_flag_wins(tmp_path):
    lanes = lanes_file(tmp_path, "2026-01-01")
    assert launch.resolve_arm("off", lanes, date(2026, 6, 1)) == "off"
    assert launch.resolve_arm("on", None, date(2026, 6, 1)) == "on"


@pytest.mark.parametrize("shape", ["flip", "lane"])
@pytest.mark.parametrize("today,arm", [(date(2026, 10, 14), "off"), (date(2026, 10, 15), "on"), (date(2026, 11, 1), "on")])
def test_arm_from_flip_date(tmp_path, shape, today, arm):
    assert launch.resolve_arm(None, lanes_file(tmp_path, "2026-10-15", shape), today) == arm


def test_arm_refused_without_either_flag():
    with pytest.raises(launch.LaunchError) as exc:
        launch.resolve_arm(None, None, date(2026, 10, 6))
    assert "--arm" in str(exc.value) and "--lanes" in str(exc.value)


def test_arm_refused_on_bad_lanes(tmp_path):
    bad = tmp_path / "lanes.json"
    bad.write_text("{}")
    with pytest.raises(launch.LaunchError):
        launch.resolve_arm(None, bad, date(2026, 10, 6))
    bad.write_text(json.dumps({"flip": {"on_from": "tomorrow"}}))
    with pytest.raises(launch.LaunchError):
        launch.resolve_arm(None, bad, date(2026, 10, 6))


def test_launch_refuses_without_arm_and_never_starts_claude(world, capsys):
    assert run_launch(world, arm=None) == 2
    assert not (world["out"] / "claude.json").exists()
    assert "--arm" in capsys.readouterr().err


# ---- golden argv and environment ------------------------------------------------------------------------------


@pytest.fixture
def polluted(monkeypatch):
    for k, v in {
        "CLAUDE_CONFIG_DIR": "/should/go",
        "NODE_USE_ENV_PROXY": "1",
        "HTTPS_PROXY": "http://x:1",
        "CONTEXT_MODE_MCP_SENTINEL_DIR": "/should/go",
    }.items():
        monkeypatch.setenv(k, v)


@pytest.mark.parametrize("arm", ["on", "off"])
def test_golden_argv_and_env(world, polluted, arm):
    install_runtime(world)
    assert run_launch(world, args=("--", "-p", "hello world", "--model", "x"), arm=arm) == 0
    got = claude_ran(world)
    argv = got["argv"]
    sid = argv[1]
    state = wiring.state_dir(world["project"], sid)
    assert argv == [
        "--session-id", sid, "--mcp-config", str(state / "mcp.json"), "--settings", str(state / "settings.json"),
        "-p", "hello world", "--model", "x",
    ]  # fmt: skip
    env = got["env"]
    assert env["CONTEXT_MODE_DIR"] == str(state / "cm")
    assert env["CTX_FETCH_STRICT"] == "1" and env["DKIFY_VERSION"] == LINE
    for gone_key in ("CLAUDE_CONFIG_DIR", "NODE_USE_ENV_PROXY", "HTTPS_PROXY", "CONTEXT_MODE_MCP_SENTINEL_DIR"):
        assert env[gone_key] is None
    assert env["TMPDIR"] == os.environ.get("TMPDIR")
    mcp = json.loads((state / "mcp.json").read_text())
    settings = json.loads((state / "settings.json").read_text())
    if arm == "on":
        assert list(mcp["mcpServers"]) == [wiring.SERVER_NAME]
        assert settings["permissions"]["deny"] == [wiring.UPGRADE_TOOL]
    else:
        assert mcp == {"mcpServers": {}} and settings == {}  # both arms launch the same way


def test_exit_code_is_claudes(world, monkeypatch):
    install_runtime(world)
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "7")
    assert run_launch(world) == 7


def test_resume_reuses_state_and_adds_no_session_id(world):
    install_runtime(world)
    sid = "11111111-2222-3333-4444-555555555555"
    assert run_launch(world, args=("--", "--resume", sid, "-p", "x")) == 0
    argv = claude_ran(world)["argv"]
    state = wiring.state_dir(world["project"], sid)
    assert "--session-id" not in argv
    assert argv[:2] == ["--mcp-config", str(state / "mcp.json")]
    assert argv[-4:] == ["--resume", sid, "-p", "x"]
    assert (state / "request.json").is_file()
    dirs = [p.name for p in (world["project"] / ".dk" / "runs" / "context-mode").iterdir()]
    assert dirs == [sid]
    assert run_launch(world, args=("--", "-r", sid)) == 0
    assert "--session-id" not in claude_ran(world)["argv"]


def test_refused_without_runtime(world, capsys):
    assert run_launch(world) == 2
    assert not (world["out"] / "claude.json").exists()
    assert "bootstrap" in capsys.readouterr().err
    assert not (world["out"] / "pids.json").exists()  # the server was never started either


def test_off_arm_needs_no_runtime_and_no_probe(world):
    def boom(entry):
        raise AssertionError("probe must not run for off")

    assert run_launch(world, arm="off", probe=boom) == 0
    assert claude_ran(world)["argv"][0] == "--session-id"


def test_claude_missing_is_refused(world, monkeypatch):
    install_runtime(world)
    assert run_launch(world, which=lambda name: None) == 2


# ---- P-8: the health probe ------------------------------------------------------------------------------------


def test_probe_answering_server_launches(world, monkeypatch):
    install_runtime(world)
    monkeypatch.setenv("FAKE_MODE", "answer")
    assert run_launch(world) == 0
    pids = json.loads((world["out"] / "pids.json").read_text())
    assert gone(pids["pid"]) and gone(pids["child"])  # the probe stopped the server and its children
    sid = claude_ran(world)["argv"][1]
    assert list((wiring.state_dir(world["project"], sid) / "sentinel").iterdir()) == []


def test_probe_goes_through_the_wrapper(world, monkeypatch):
    entry, state = entry_for(world)
    monkeypatch.setenv("FAKE_MODE", "answer")
    assert entry["command"] == "/bin/sh" and entry["args"][:2] == ["-c", wiring.WRAPPER]
    assert launch.probe(entry, timeout=5) is True
    seen = json.loads((world["out"] / "seen.json").read_text())
    # the server (same pid as the wrapper's shell, via exec) saw its own marker while it ran
    assert f"{rt.SENTINEL_PREFIX}{seen['pid']}" in seen["sentinel"]
    assert list((state / "sentinel").iterdir()) == []  # and the probe removed it


def test_probe_silent_server_is_refused_and_killed(world, monkeypatch, capsys):
    install_runtime(world)
    monkeypatch.setenv("FAKE_MODE", "silent")
    started = time.monotonic()
    code = run_launch(world, probe=lambda e: launch.probe(e, timeout=1))
    assert time.monotonic() - started < 15
    assert code == 2
    assert not (world["out"] / "claude.json").exists()
    assert "did not answer initialize" in capsys.readouterr().err
    pids = json.loads((world["out"] / "pids.json").read_text())
    assert gone(pids["pid"]) and gone(pids["child"])
    with pytest.raises(ProcessLookupError):
        os.killpg(pids["pid"], 0)
    states = list((world["project"] / ".dk" / "runs" / "context-mode").iterdir())
    assert len(states) == 1 and list((states[0] / "sentinel").iterdir()) == []


def test_probe_server_that_exits_immediately_is_refused(world, monkeypatch):
    install_runtime(world)
    monkeypatch.setenv("FAKE_MODE", "exit")
    started = time.monotonic()
    assert run_launch(world) == 2
    assert time.monotonic() - started < 10
    assert not (world["out"] / "claude.json").exists()
    pids = json.loads((world["out"] / "pids.json").read_text())
    assert gone(pids["child"])


@pytest.mark.timing  # a busy worker can end the 0.5 s probe before the fake server writes its pids
def test_probe_escalates_to_sigkill(world, monkeypatch):
    entry, state = entry_for(world)
    monkeypatch.setenv("FAKE_MODE", "stubborn")  # ignores SIGTERM, never answers
    monkeypatch.setattr(launch, "KILL_GRACE", 0.3)
    assert launch.probe(entry, timeout=0.5) is False
    pids = json.loads((world["out"] / "pids.json").read_text())
    assert gone(pids["pid"]) and gone(pids["child"])
    with pytest.raises(ProcessLookupError):
        os.killpg(pids["pid"], 0)


def test_probe_ignores_noise_and_wrong_ids(world, monkeypatch):
    class Fake:
        pid = 0

    assert launch._answered(b'garbage\n{"id": 2, "result": {}}\n{"id": 1, "error": {}}\n') is False
    assert launch._answered(b'garbage\n{"jsonrpc": "2.0", "id": 1, "result": {}}\n') is True


# ---- P-7 and the shim -------------------------------------------------------------------------------------------


def test_ask_rules_warn_per_settings_file(world, capsys):
    install_runtime(world)
    claude_dir = world["project"] / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(json.dumps({"permissions": {"ask": ["Bash(rm:*)"]}}))
    (claude_dir / "settings.local.json").write_text(json.dumps({"permissions": {"ask": ["Edit"]}}))
    rules = launch.ask_rules(world["project"])
    assert [r.split(": ", 1)[1] for r in rules] == ["Bash(rm:*)", "Edit"]
    assert str(claude_dir / "settings.json") in rules[0] and str(claude_dir / "settings.local.json") in rules[1]
    assert run_launch(world) == 0  # a warning, not a refusal
    err = capsys.readouterr().err
    assert "Bash(rm:*)" in err and "settings.json" in err and "Edit" in err and "settings.local.json" in err
    assert (claude_dir / "settings.json").read_text() == json.dumps({"permissions": {"ask": ["Bash(rm:*)"]}})


def test_no_ask_rules_no_warning(world, capsys):
    assert launch.ask_rules(world["project"]) == []
    (world["project"] / ".claude").mkdir()
    (world["project"] / ".claude" / "settings.json").write_text("{not json")
    assert launch.ask_rules(world["project"]) == []


def test_missing_shim_warns_and_present_shim_does_not(world, capsys):
    install_runtime(world)
    assert run_launch(world) == 0
    err = capsys.readouterr().err
    assert "shim" in err and str(world["tmp"] / "dkhome" / "bin" / "dkify") in err
    shim = world["tmp"] / "dkhome" / "bin" / "dkify"
    script(shim, "#!/bin/sh\n")
    assert run_launch(world) == 0
    assert "shim" not in capsys.readouterr().err


def test_off_arm_does_not_warn_about_the_shim(world, capsys):
    assert run_launch(world, arm="off") == 0
    assert "shim" not in capsys.readouterr().err


# ---- capture ----------------------------------------------------------------------------------------------------


def test_capture_runs_after_claude_with_the_session_id(world):
    install_runtime(world)
    calls = []

    def fake_capture(project, **kw):
        calls.append((project, kw, (world["out"] / "claude.json").exists()))
        return 0

    assert run_launch(world, no_capture=False, capture=fake_capture) == 0
    sid = claude_ran(world)["argv"][1]
    assert calls == [(world["project"], {"session": sid}, True)]  # claude had already exited and written its file


def test_no_capture_skips_it(world):
    def boom(*a, **k):
        raise AssertionError("capture must not run")

    assert run_launch(world, arm="off", no_capture=True, capture=boom) == 0


def test_real_capture_prints_its_closing_line(world, capsys):
    assert run_launch(world, arm="off", no_capture=False) == 0
    out = capsys.readouterr()
    assert "measured 0" in out.out


def test_capture_failure_does_not_change_the_exit_code(world, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "4")
    assert run_launch(world, arm="off", no_capture=False, capture=lambda p, **k: 1) == 4


# ---- P-10 -------------------------------------------------------------------------------------------------------


def test_nothing_is_written_outside_the_session_dir_and_dk_home(world):
    install_runtime(world)
    before = {p for p in world["tmp"].rglob("*")}
    assert run_launch(world) == 0
    sid = claude_ran(world)["argv"][1]
    allowed = [
        wiring.state_dir(world["project"], sid),
        world["project"] / ".dk" / "runs" / "context-mode",
        world["tmp"] / "dkhome",
        world["out"],
    ]
    for p in world["tmp"].rglob("*"):
        if p in before:
            continue
        assert any(p == a or a in p.parents or (p.is_dir() and p in a.parents) for a in allowed), p  # or a bare ancestor dir


def test_cli_run_help_and_check(world, capsys):
    from context_mode import __main__ as cli  # noqa: PLC0415

    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for flag in ("--arm", "--lanes", "--no-capture"):
        assert flag in out
    assert cli.main(["check"]) == 1  # no runtime: names bootstrap
    assert "bootstrap" in capsys.readouterr().err
    install_runtime(world)
    assert cli.main(["check"]) == 0


def test_cli_passes_claude_args_after_double_dash(world, monkeypatch):
    from context_mode import __main__ as cli  # noqa: PLC0415

    monkeypatch.chdir(world["project"])
    (world["project"] / ".dk" / "config.toml").write_text("")
    seen = {}
    monkeypatch.setattr(cli.launch, "launch", lambda project, args, **kw: seen.update(project=project, args=args, **kw) or 0)
    assert cli.main(["run", "--arm", "off", "--no-capture", "--", "-p", "hi", "--resume", "abc"]) == 0
    assert seen["args"] == ["-p", "hi", "--resume", "abc"]
    assert seen["arm"] == "off" and seen["no_capture"] is True
