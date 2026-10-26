"""dkify nudge: rails, generator selection (fake claude/codex on PATH), on_stop exit codes."""

from __future__ import annotations

import io
import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from obs_fixtures import FEATURE, attempt, bindir, git, project, write_bin  # noqa: F401

from dkify import cli, hooks, nudge, report

FAKE_AGENT = """\
import json, os, sys
log = os.environ["FAKE_AGENT_LOG"]
if sys.argv[1:] == ["--version"]:  # the floor's probe: answered and counted, never logged as a model call
    with open(log + ".probes", "a") as fh:
        fh.write(os.path.basename(sys.argv[0]) + "\\n")
    sys.stdout.write(os.environ.get("FAKE_AGENT_VERSION", "2.1.101 (Claude Code)\\n"))
    sys.exit(int(os.environ.get("FAKE_AGENT_VERSION_EXIT", "0")))
with open(log, "a") as fh:
    fh.write(json.dumps({"bin": os.path.basename(sys.argv[0]), "argv": sys.argv[1:], "stdin": sys.stdin.read(),
                         "auto_memory_off": os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY")}) + "\\n")
if os.environ.get("FAKE_AGENT_EXIT"):
    sys.stderr.write("boom"); sys.exit(int(os.environ["FAKE_AGENT_EXIT"]))
sys.stdout.write(os.environ.get("FAKE_AGENT_OUT", ""))
"""


@pytest.fixture
def agents(bindir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Fake claude + codex; returns a reader for their call log."""
    log = tmp_path / "agent-calls.jsonl"
    monkeypatch.setenv("FAKE_AGENT_LOG", str(log))
    write_bin(bindir, "claude", FAKE_AGENT)
    write_bin(bindir, "codex", FAKE_AGENT)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin")  # no real agent CLI can leak in

    def calls() -> list[dict]:
        return [json.loads(l) for l in log.read_text().splitlines()] if log.is_file() else []

    return calls


def say(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setenv("FAKE_AGENT_OUT", text)


def ts(minutes_ago: float) -> str:
    return (report.now() - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


def history(root: Path, entries: list[dict]) -> None:
    path = root / ".dk" / "runs" / "nudges.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"feature": FEATURE, "text": "x", "delivered": "printed", **e}) + "\n"
                            for e in entries))


def fdir(root: Path) -> Path:
    return root / ".dk" / "specs" / FEATURE


def check(root: Path, cfg_extra: str = "") -> tuple[str, str] | None:
    from dkify import config

    if cfg_extra:
        (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n' + cfg_extra)
    cfg = config.load(root)[0]
    packet = nudge.build_packet(root, fdir(root))
    hist = [n for n in nudge.load_history(root, FEATURE) if n.get("text")]
    return nudge.rails(root, packet, cfg, hist, nudge.current_state(root, fdir(root)))


# ----------------------------------------------------------------------------- rails table


def _stop(root):
    (root / ".dk" / "runs").mkdir(exist_ok=True)
    (root / ".dk" / "runs" / "nudge.stop").write_text("")


def _human_blocker(root):
    (fdir(root) / "memory" / "blockers.md").write_text("## T002-B001 — Doppler token missing\n**Status**: Active\n")


def _agent_blocker(root):
    (fdir(root) / "memory" / "blockers.md").write_text(
        "## T002-B001 — lint debt\n**Status**: Active\n**Needs**: agent\n\n## T003-B001 — db\n**Status**: Resolved\n")


def _signoff(root, signed=False):
    status = fdir(root) / "stage-status.md"
    status.write_text(status.read_text().replace(
        "- ⏳ T003 — Add the refresh endpoint\n",
        "- ⏳ T003 — Add the refresh endpoint\n- ⏸ T005 — operator-sign-off: Doppler scope — natural reschedule: ops\n"))
    if signed:
        (fdir(root) / "verification").mkdir()
        (fdir(root) / "verification" / "T005.md").write_text("**Signed-off-by**: ops@example.com\n")


def _closing(root):
    status = fdir(root) / "stage-status.md"
    status.write_text(status.read_text().replace("**Pipeline state**: in-progress", "**Pipeline state**: closing"))


def _all_ticked(root):
    status = fdir(root) / "stage-status.md"
    status.write_text(status.read_text().replace("- ⏳", "- ✅"))


def _stalled(root, n=3):
    head = git(root, "rev-parse", "HEAD")
    history(root, [{"ts": ts(30 - i), "head": head, "done_rows": 1} for i in range(n)])


def _progress_between(root):
    head = git(root, "rev-parse", "HEAD")
    history(root, [{"ts": ts(30), "head": "older", "done_rows": 1},
                   {"ts": ts(20), "head": head, "done_rows": 1},
                   {"ts": ts(10), "head": head, "done_rows": 1}])  # 2 stalled after a commit: under the cap


def _per_hour(root):
    history(root, [{"ts": ts(50 - i), "head": f"h{i}", "done_rows": 1} for i in range(6)])  # progress every time
    history_path = root / ".dk" / "runs" / "nudges.jsonl"
    lines = history_path.read_text().splitlines()
    head = git(root, "rev-parse", "HEAD")
    last = json.loads(lines[-1]) | {"head": head}
    history_path.write_text("\n".join(lines[:-1] + [json.dumps(last)]) + "\n")


def _old_nudges(root):
    history(root, [{"ts": ts(120 + i), "head": f"h{i}", "done_rows": 1} for i in range(8)])


RAILS = [
    ("clean", lambda r: None, None),
    ("dk-stop", _stop, ("hold", "/dk-stop")),
    ("human blocker", _human_blocker, ("hold", "needs a human")),
    ("agent blocker", _agent_blocker, None),
    ("sign-off pending", _signoff, ("hold", "sign-off (T005)")),
    ("sign-off done", lambda r: _signoff(r, signed=True), None),
    ("stage closing", _closing, ("hold", "close is pending")),
    ("stage rows all ticked", _all_ticked, ("hold", "close is pending")),
    ("3 without progress", _stalled, ("handoff", "3 nudges or no-change holds in a row")),
    ("2 without progress", lambda r: _stalled(r, 2), None),
    ("progress resets the run", _progress_between, None),
    ("per hour", _per_hour, ("hold", "max_per_hour=6")),
    ("old nudges do not count", _old_nudges, None),
]


@pytest.mark.parametrize("name,setup,expected", RAILS, ids=[r[0] for r in RAILS])
def test_rails(project: Path, name, setup, expected) -> None:
    setup(project)
    got = check(project)
    if expected is None:
        assert got is None, got
    else:
        assert got is not None and got[0] == expected[0] and expected[1] in got[1], got


def test_passing_gate_counts_as_progress(project: Path) -> None:
    _stalled(project)
    attempt(project, task="T002", attempt=1, outcome="done", ts=ts(1),
            gates=[{"name": "pytest", "passed": True}])
    assert check(project) is None


# ----------------------------------------------------------------------------- generator


def test_choose_via(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = {"agents": ["omp", "codex", "claude"], "nudge": {"via": "auto"}}
    assert nudge.choose_via(cfg) == "codex"  # first configured agent CLI on PATH (omp cannot generate)
    assert nudge.choose_via({"agents": ["omp"], "nudge": {"via": "auto"}}) is None
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    assert nudge.choose_via({"agents": ["omp"], "nudge": {"via": "auto"}}) is None  # a key alone is no opt-in (#665)
    assert nudge.choose_via({"agents": ["omp"], "nudge": {"via": "auto", "allowed_via": ["openrouter"]}}) == "openrouter"
    assert nudge.choose_via({"agents": ["claude"], "nudge": {"via": "codex"}}) == "codex"


def test_nudge_with_fake_claude(project: Path, agents, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    say(monkeypatch, "Run `dkify task verify T002` and fix the failing pytest in src/app/tokens.py.\n")
    assert cli.main(["nudge"]) == 0
    call = agents()[0]
    assert call["bin"] == "claude"
    # not --bare: bare mode refuses subscription login (L0 spike 2)
    assert call["argv"][:5] == ["-p", "--model", "haiku", "--output-format", "text"]
    assert "--bare" not in call["argv"] and call["argv"][call["argv"].index("--tools") + 1] == ""
    assert "dk.nudge-prompt v1" in call["stdin"] and "NO_NUDGE" in call["stdin"]
    packet = json.loads(call["stdin"].split("```json\n", 1)[1].split("\n```", 1)[0])
    assert packet["next_action"] == "Run `/dk-swarm` for wave 2 (T002, T003)."
    assert [t["id"] for t in packet["runnable"]] == ["T002", "T003"]
    assert not any(k.startswith("_") for k in packet)
    log = [json.loads(l) for l in (project / ".dk" / "runs" / "nudges.jsonl").read_text().splitlines()]
    assert len(log) == 1
    assert set(log[0]) >= {"ts", "packet_hash", "text", "via", "delivered", "mode"}
    assert log[0]["via"] == "claude" and log[0]["mode"] == "suggest" and log[0]["delivered"] == "printed"
    assert "dkify task verify T002" in capsys.readouterr().out


@pytest.mark.parametrize("inherited", [None, "0"])
def test_the_claude_generator_never_reads_the_developers_auto_memory(project: Path, agents, monkeypatch: pytest.MonkeyPatch,
                                                                     inherited: str | None) -> None:
    """DKOSPLAT-83: auto-memory is not a setting source. With `--setting-sources ""` alone, Claude Code 2.1.293 still
    put ~/.claude/projects/<project>/memory in the generator's context (and, with egress, on its way to DK-OS)."""
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", raising=False)
    if inherited is not None:
        monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", inherited)  # an inherited opt-in must not win
    say(monkeypatch, "Run /dk-swarm for wave 2.")
    assert cli.main(["nudge"]) == 0
    call = agents()[0]
    assert call["bin"] == "claude" and call["auto_memory_off"] == "1"
    assert call["argv"][call["argv"].index("--setting-sources") + 1] == "" and "--strict-mcp-config" in call["argv"]


def test_the_claude_generator_is_isolated_under_egress_too(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", raising=False)
    _egress_shim(project, EGRESS_REPLY)
    say(monkeypatch, "Run /dk-swarm for wave 2.")
    assert nudge.generate("claude", "p", {"nudge": {"allowed_via": ["claude", "dkos"]}}, project) == "Run /dk-swarm for wave 2."
    assert agents()[0]["auto_memory_off"] == "1"


def probes(tmp_path: Path) -> list[str]:
    log = tmp_path / "agent-calls.jsonl.probes"
    return log.read_text().split() if log.is_file() else []


def nudge_error(project: Path) -> str:
    events = [json.loads(l) for l in (project / ".dk" / "runs" / "events.jsonl").read_text().splitlines()]
    return next(e["reason"] for e in events if e["event"] == "nudge.error")


@pytest.mark.parametrize("version", ["1.0.60 (Claude Code)", "2.0.76 (Claude Code)", "2.1.100 (Claude Code)"])
def test_a_claude_code_below_the_floor_is_refused_before_the_prompt(project: Path, agents, monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path, version: str) -> None:
    """DKOSPLAT-83: before 2.1.101, `--setting-sources` without `user` made Claude Code's cleanup ignore
    cleanupPeriodDays and delete conversation history older than 30 days. Refused, never run without the flags."""
    monkeypatch.setenv("FAKE_AGENT_VERSION", version)
    assert cli.main(["nudge"]) == 1
    assert agents() == [] and probes(tmp_path) == ["claude"]
    said = nudge_error(project)
    assert version.split()[0] in said and "2.1.101" in said and "history older than 30 days" in said and "`claude update`" in said
    assert not (project / ".dk" / "runs" / "nudges.jsonl").exists()


@pytest.mark.parametrize("version", ["2.1.101 (Claude Code)", " 2.1.293 (Claude Code)\n", "2.2.0-rc.1", "3.0.0"])
def test_the_floor_and_anything_newer_run(project: Path, agents, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                          version: str) -> None:
    monkeypatch.setenv("FAKE_AGENT_VERSION", version)
    say(monkeypatch, "Run /dk-swarm for wave 2.")
    assert cli.main(["nudge"]) == 0
    assert [c["argv"][0] for c in agents()] == ["-p"] and probes(tmp_path) == ["claude"]  # asked once


@pytest.mark.parametrize("version, code", [("", 0), ("Claude Code\n", 0), ("2.1 (Claude Code)", 0), ("v2.1.293", 0),
                                           ("2.1.293 (Claude Code)", 1), ("", 127)])
def test_a_version_that_cannot_be_told_is_refused(project: Path, agents, monkeypatch: pytest.MonkeyPatch, version: str,
                                                  code: int) -> None:
    monkeypatch.setenv("FAKE_AGENT_VERSION", version)
    monkeypatch.setenv("FAKE_AGENT_VERSION_EXIT", str(code))
    assert cli.main(["nudge"]) == 1
    assert agents() == [] and "2.1.101" in nudge_error(project) and "`claude update`" in nudge_error(project)


def test_only_the_claude_generator_asks_for_the_version(project: Path, agents, monkeypatch: pytest.MonkeyPatch,
                                                        tmp_path: Path) -> None:
    monkeypatch.setenv("FAKE_AGENT_VERSION", "2.1.100 (Claude Code)")
    assert cli.main(["nudge", "--dry-run"]) == 0  # a preview starts nothing
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[nudge]\nvia = "codex"\n')
    say(monkeypatch, json.dumps({"type": "agent_message", "message": "Pick up T003 next."}))
    (project / ".dk" / "runs").mkdir(exist_ok=True)
    (project / ".dk" / "runs" / "last-session.json").write_text(json.dumps({"session_id": "sess-123", "agent": "claude"}))
    assert cli.main(["nudge", "--send"]) == 0  # codex writes it; `claude -p --resume` keeps the user scope, so no hazard
    for _ in range(50):
        if len(agents()) >= 2:
            break
        time.sleep(0.05)
    assert [c["bin"] for c in agents()] == ["codex", "claude"] and probes(tmp_path) == []


def test_a_missing_claude_is_still_reported_as_missing(project: Path, bindir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin")
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[nudge]\nvia = "claude"\n')
    assert cli.main(["nudge"]) == 1
    assert nudge_error(project) == "`claude` is not on PATH"


def test_nudge_codex_final_message(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    (project / ".dk" / "config.toml").write_text('agents = ["codex"]\n')
    say(monkeypatch, "\n".join(json.dumps(e) for e in [
        {"type": "thread.started"},
        {"type": "item.completed", "item": {"type": "reasoning", "text": "thinking"}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "Pick up T003 next."}},
        {"type": "turn.completed"}]))
    assert cli.main(["nudge"]) == 0
    call = agents()[0]
    assert call["bin"] == "codex" and call["argv"][:2] == ["exec", "--json"] and call["argv"][-1] == "-"
    assert "--sandbox" in call["argv"] and "read-only" in call["argv"]
    assert json.loads((project / ".dk" / "runs" / "nudges.jsonl").read_text())["text"] == "Pick up T003 next."


def test_no_nudge_and_truncation(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    say(monkeypatch, "NO_NUDGE: the spec is ambiguous about token lifetime")
    assert cli.main(["nudge"]) == 3
    row = json.loads((project / ".dk" / "runs" / "nudges.jsonl").read_text())
    assert row["text"] is None and "ambiguous" in row["no_nudge"]
    text, reason = nudge.clean_answer(" ".join(["word"] * 200))
    assert reason is None and len(text.split()) == nudge.MAX_WORDS + 1  # 80 words + ellipsis


def test_dry_run_calls_no_model_and_override_prompt(project: Path, agents, capsys) -> None:
    override = project / ".dk" / "overrides" / "templates" / "nudge-prompt.md"
    override.parent.mkdir(parents=True)
    override.write_text("PROJECT PROMPT {{packet}}")
    assert cli.main(["nudge", "--dry-run"]) == 0
    assert agents() == []
    assert "PROJECT PROMPT" in capsys.readouterr().out


def test_generator_failure_and_no_generator(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_AGENT_EXIT", "1")
    assert cli.main(["nudge"]) == 1
    (project / ".dk" / "config.toml").write_text('agents = ["omp"]\n')
    assert cli.main(["nudge"]) == 2


def test_held_by_rail_exit_3(project: Path, agents) -> None:
    _human_blocker(project)
    assert cli.main(["nudge"]) == 3
    assert agents() == []


def test_handoff_exit_1_and_event(project: Path, agents) -> None:
    _stalled(project)
    assert cli.main(["nudge"]) == 1
    events = (project / ".dk" / "runs" / "events.jsonl").read_text()
    assert '"event": "nudge.handoff"' in events
    assert agents() == []


def test_send_resumes_last_session(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", raising=False)
    say(monkeypatch, "Run /dk-swarm for wave 2.")
    runs = project / ".dk" / "runs"
    runs.mkdir(exist_ok=True)
    (runs / "last-session.json").write_text(json.dumps({"session_id": "sess-123", "agent": "claude"}))
    assert cli.main(["nudge", "--send"]) == 0
    for _ in range(50):
        if len(agents()) >= 2:
            break
        time.sleep(0.05)
    resume = agents()[1]
    assert resume["argv"] == ["-p", "--resume", "sess-123"] and resume["stdin"] == "Run /dk-swarm for wave 2."
    assert resume["auto_memory_off"] is None  # the developer's own session, resumed on purpose: its memory stays theirs
    assert json.loads((runs / "nudges.jsonl").read_text())["delivered"] == "resume-unverified"


# ----------------------------------------------------------------------------- on_stop


PAYLOAD = {"session_id": "s-1", "transcript_path": "/tmp/t.jsonl", "hook_event_name": "Stop", "stop_hook_active": False}


def test_on_stop_off_unless_auto(project: Path, agents, capsys) -> None:
    assert nudge.on_stop(project, dict(PAYLOAD, cwd=str(project))) == 0
    assert agents() == []
    assert json.loads((project / ".dk" / "runs" / "last-session.json").read_text())["session_id"] == "s-1"


def test_on_stop_auto_marker_continues_agent(project: Path, agents, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    say(monkeypatch, "Fix the failing gate in T002, then run dkify task verify T002.")
    (project / ".dk" / "runs").mkdir(exist_ok=True)
    (project / ".dk" / "runs" / "nudge.auto").write_text("")
    assert nudge.on_stop(project, PAYLOAD) == 2
    assert "dkify task verify T002" in capsys.readouterr().err
    row = json.loads((project / ".dk" / "runs" / "nudges.jsonl").read_text())
    assert row["delivered"] == "stop-hook" and row["mode"] == "auto" and row["source"] == "stop-hook"


def test_on_stop_config_auto(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[nudge]\nmode = "auto"\n')
    say(monkeypatch, "Pick up T003.")
    assert nudge.on_stop(project, PAYLOAD) == 2


@pytest.mark.parametrize("case", ["stop-marker", "no-nudge", "human-blocker", "stalled", "generator-fails", "recursion",
                                  "stop-hook-active-at-cap"])
def test_on_stop_returns_0(project: Path, agents, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    (project / ".dk" / "runs").mkdir(exist_ok=True)
    (project / ".dk" / "runs" / "nudge.auto").write_text("")
    say(monkeypatch, "Pick up T003.")
    payload = dict(PAYLOAD)
    if case == "stop-marker":
        _stop(project)
    elif case == "no-nudge":
        say(monkeypatch, "NO_NUDGE: needs a product decision")
    elif case == "human-blocker":
        _human_blocker(project)
    elif case in ("stalled", "stop-hook-active-at-cap"):
        _stalled(project)
        payload["stop_hook_active"] = True
    elif case == "generator-fails":
        monkeypatch.setenv("FAKE_AGENT_EXIT", "3")
    elif case == "recursion":
        monkeypatch.setenv("DKIFY_NUDGE", "1")
    assert nudge.on_stop(project, payload) == 0


def test_stop_hook_entry_point(project: Path, agents, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    (project / ".dk" / "runs").mkdir(exist_ok=True)
    (project / ".dk" / "runs" / "nudge.auto").write_text("")
    say(monkeypatch, "Pick up T003.")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(dict(PAYLOAD, cwd=str(project)))))
    assert hooks.run("stop") == 2
    assert "Pick up T003." in capsys.readouterr().err


def test_an_omp_session_is_recorded_as_omp(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Live OMP 18.6 smoke test (#549): the extension's stop hook recorded "agent": "claude", so
    `nudge --send` would have run `claude --resume` on an OMP session id."""
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(project), "hook_event_name": "Stop",
                                                              "session_id": "omp-1"})))
    monkeypatch.setattr(hooks, "AGENT", None)  # run() sets it; monkeypatch puts it back
    hooks.run("stop", "omp")
    assert nudge.last_session(project)["agent"] == "omp" and nudge.resume_session(project, "x") is None


# --- S-B (#581): DK-OS's model egress. With .dk/runs/ops/egress.json, every model call nudge makes goes to its
# base URL with its key — never OpenRouter's, even with OPENROUTER_API_KEY set — and fails closed without a key.

def _egress_shim(project: Path, reply: str, code: int = 0) -> None:
    from dkify import paths

    shim = paths.dk_home() / "bin" / "dkify"
    shim.parent.mkdir(parents=True, exist_ok=True)
    shim.write_text(f"#!/bin/sh\n[ \"$1 $2\" = 'ops egress' ] || exit 9\necho '{reply}'\nexit {code}\n")
    shim.chmod(0o755)
    (project / nudge.EGRESS).parent.mkdir(parents=True, exist_ok=True)
    (project / nudge.EGRESS).write_text("{}")


EGRESS_REPLY = json.dumps({"ok": True, "base_url": "https://llm.dk-os.test/v1/", "api_key": "sk-egress-secret",
                           "headers": {"X-DK-Workspace": "w1"}})


def test_no_egress_file_changes_nothing(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    assert nudge.egress(project) is None
    assert nudge.child_env("claude", None)["OPENROUTER_API_KEY"] == "sk-or"


def test_egress_routes_direct_calls_and_never_reaches_openrouter(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    _egress_shim(project, EGRESS_REPLY)
    sent = []

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        sent.append((req.full_url, dict(req.header_items())))
        return Reply(json.dumps({"choices": [{"message": {"content": "next: run the tests"}}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert nudge.choose_via({"agents": ["omp"], "nudge": {"via": "auto"}}, project) is None  # a connection alone: no
    assert nudge.choose_via({"agents": ["omp"], "nudge": {"via": "auto", "allowed_via": ["dkos"]}}, project) == "openrouter"
    with pytest.raises(nudge.GeneratorError, match="does not list"):  # connected, dkos not allowed: no direct call
        nudge.generate("openrouter", "p", {"nudge": {"openrouter_model": "m", "allowed_via": ["openrouter"]}}, project)
    assert nudge.generate("openrouter", "p", {"nudge": {"openrouter_model": "m", "allowed_via": ["dkos", "openrouter"]}},
                          project) == "next: run the tests"
    [(url, headers)] = sent
    assert url == "https://llm.dk-os.test/v1/chat/completions" and "openrouter.ai" not in url
    assert headers["Authorization"] == "Bearer sk-egress-secret" and headers["X-dk-workspace"] == "w1"


def test_egress_reaches_the_agent_clis_through_their_env(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-real")
    _egress_shim(project, EGRESS_REPLY)
    eg = nudge.egress(project)
    claude, codex = nudge.child_env("claude", eg), nudge.child_env("codex", eg)
    assert "OPENROUTER_API_KEY" not in claude and "OPENROUTER_API_KEY" not in codex and "ANTHROPIC_API_KEY" not in claude
    assert claude["ANTHROPIC_BASE_URL"] == "https://llm.dk-os.test/v1" and claude["ANTHROPIC_AUTH_TOKEN"] == "sk-egress-secret"
    assert claude["ANTHROPIC_CUSTOM_HEADERS"] == "X-DK-Workspace: w1"
    assert codex["OPENAI_BASE_URL"] == "https://llm.dk-os.test/v1" and codex["OPENAI_API_KEY"] == "sk-egress-secret"


@pytest.mark.parametrize("reply, code", [('{"base_url": "https://x"}', 0), ("", 2), ("not json", 0)])
def test_egress_without_a_key_fails_closed_naming_model_key(project: Path, monkeypatch: pytest.MonkeyPatch,
                                                            reply: str, code: int) -> None:
    import urllib.request

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    _egress_shim(project, reply, code)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("fell back to a direct call"))
    with pytest.raises(nudge.GeneratorError, match="dkify ops model-key"):
        nudge.generate("openrouter", "p", {"nudge": {"allowed_via": ["dkos", "openrouter"]}}, project)


def test_a_stalled_handoff_notifies_once_until_progress(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    """#432: every stop tick at the same stall re-sent "dkify needs you". Once per stalled state now."""
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    _stalled(project)
    assert cli.main(["nudge"]) == 1 and cli.main(["nudge"]) == 1 and cli.main(["nudge"]) == 1
    assert len(told) == 1
    assert "already told; quiet until progress" in (project / ".dk" / "runs" / "events.jsonl").read_text()
    git(project, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "progress")
    _stalled(project)  # stalled again, at the new head
    assert cli.main(["nudge"]) == 1 and len(told) == 2


# ----------------------------------------------------------------------------- #665: packet, pacing, latency, egress


def _hook_event(root: Path, **fields) -> None:
    path = root / ".dk" / "runs" / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps({"ts": ts(5), **fields}) + "\n")


def test_the_packet_drops_failures_of_tasks_that_landed_since(project: Path) -> None:
    gates = [{"name": "pytest", "passed": False, "log": ".dk/runs/x/pytest.log"}]
    attempt(project, task="T002", attempt=1, outcome="gate_failed", gates=gates)
    attempt(project, task="T002", attempt=2, outcome="done", commit="abc")  # its latest attempt is done
    attempt(project, task="T003", attempt=1, outcome="gate_failed", gates=gates)
    attempt(project, task="T001", attempt=1, outcome="gate_failed", gates=gates)  # T001's row is ticked
    assert [f["task"] for f in nudge.build_packet(project, fdir(project))["failures"]] == ["T003"]


def test_the_packet_leaves_out_the_stop_hooks_own_blocks(project: Path) -> None:
    _hook_event(project, event="hook.block", hook="stop", code=2)
    _hook_event(project, event="hook.block", hook="plan-gate", code=2, message="no plan")
    _hook_event(project, event="nudge.sent", text="x")
    events = nudge.build_packet(project, fdir(project))["events"]
    assert [e["event"] for e in events] == ["hook.block"] and events[0]["message"] == "no plan"


def test_the_packet_leaves_out_hook_slow_telemetry(project: Path) -> None:
    _hook_event(project, event="incident", kind="hook_slow", fp="abc", command="hook stop")
    _hook_event(project, event="incident", kind="gate_crash", fp="def")
    events = nudge.build_packet(project, fdir(project))["events"]
    assert len(events) == 1 and events[0]["event"] == "incident"  # the other kind of incident stays


def _stash(project: Path) -> str:
    (project / "dirty.txt").write_text("work\n")
    git(project, "add", "dirty.txt")
    git(project, "stash", "push", "-m", "pre-flight")
    return git(project, "rev-parse", "stash@{0}")


def _stash_event(project: Path, sha: str) -> None:
    """A `swarm.stash` event an older dkify wrote, for a run whose swarm.json has not marked the stash restored."""
    rdir = project / ".dk" / "runs" / "R9"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "swarm.json").write_text(json.dumps({"run": "R9", "status": "merged", "stash_restored": False}))
    _hook_event(project, event="swarm.stash", message="stashed your uncommitted work", run="R9", stash=sha)


@pytest.mark.timing
def test_the_stop_hook_reads_only_the_tail_of_a_10_mb_events_log(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    slack = float(os.environ.get("DKIFY_BUDGET_SLACK") or 1.0)
    _auto(project)
    line = json.dumps({"ts": ts(400), "event": "task.verify", "task": "T002", "message": "x" * 120}) + "\n"
    (project / ".dk" / "runs" / "events.jsonl").write_text(line * (10 * 1024 * 1024 // len(line)))
    monkeypatch.setattr(nudge, "generate", lambda *a, **k: "Pick up T003.")
    times = []
    for _ in range(5):
        started, model = time.perf_counter(), nudge.generator_seconds
        nudge.on_stop(project, PAYLOAD)
        times.append((time.perf_counter() - started - (nudge.generator_seconds - model)) * 1000)
    assert min(times[1:]) < hooks.HOOK_BUDGET_MS * slack, f"stop hook {sorted(times)} ms"


def _swarm(root: Path, status: str = "prepared") -> Path:
    rdir = root / ".dk" / "runs" / "R1"
    lane = rdir / "worktrees" / "T002" / ".dk" / "runs"
    lane.mkdir(parents=True)
    (rdir / "swarm.json").write_text(json.dumps({"run": "R1", "feature": FEATURE, "tasks": ["T002"], "status": status}))
    (lane / "tasks.jsonl").write_text(json.dumps({"ts": ts(1), "feature": FEATURE, "task": "T002", "attempt": 1,
                                                  "outcome": "done", "gates": [{"name": "pytest", "passed": True}]}) + "\n")
    (lane / "events.jsonl").write_text(json.dumps({"ts": ts(1), "event": "task.done", "task": "T002"}) + "\n")
    return lane


@pytest.mark.parametrize("status, seen", [("prepared", True), ("merged", False)])
def test_an_active_swarms_worker_runs_count(project: Path, status: str, seen: bool) -> None:
    """The packet and progress read the worktrees of a swarm still in flight; a merged one was mirrored already."""
    attempt(project, task="T002", attempt=1, outcome="gate_failed", ts=ts(20), gates=[{"name": "pytest", "passed": False}])
    _stalled(project)
    _swarm(project, status)
    packet = nudge.build_packet(project, fdir(project))
    assert ("task.done" in [e["event"] for e in packet["events"]]) is seen
    assert (packet["failures"] == []) is seen
    assert (check(project) is None) is seen  # the lane's passing attempt is progress: no handoff


def test_docs_only_checkpoint_commits_are_not_progress(project: Path) -> None:
    head = git(project, "rev-parse", "HEAD")
    history(project, [{"ts": ts(30 - i), "head": head, "done_rows": 1} for i in range(2)])
    git(project, "commit", "-q", "--allow-empty", "-m", "docs(build): checkpoint")
    state = nudge.current_state(project, fdir(project))
    assert nudge.stalled_run(project, nudge.load_history(project, FEATURE), state) == 2
    git(project, "commit", "-q", "--allow-empty", "-m", "feat: the token table")
    assert nudge.stalled_run(project, nudge.load_history(project, FEATURE), nudge.current_state(project, fdir(project))) == 0


def test_an_unchanged_packet_makes_no_model_call(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    say(monkeypatch, "Pick up T003.")
    assert cli.main(["nudge"]) == 0 and len(agents()) == 1
    path = project / ".dk" / "runs" / "nudges.jsonl"
    row = json.loads(path.read_text())
    assert isinstance(row["generator_ms"], int)
    path.write_text(json.dumps(row | {"ts": ts(10)}) + "\n")  # past the interval, same packet, no progress
    assert cli.main(["nudge"]) == 3 and len(agents()) == 1
    events = [json.loads(l) for l in (project / ".dk" / "runs" / "events.jsonl").read_text().splitlines()]
    hold = [e for e in events if e["event"] == "nudge.hold"][-1]
    assert hold["rail"] == "no_change" and "no change" in hold["reason"]
    data = report.review(project, FEATURE)["nudges"]
    assert data["calls_avoided"] == 1 and data["held"] == {"no_change": 1} and data["median_generator_ms"] is not None
    assert "model calls avoided (no change) 1" in report.review_markdown(report.review(project, FEATURE))
    git(project, "commit", "-q", "--allow-empty", "-m", "feat: progress")  # progress clears it
    _age(path, 10)
    assert cli.main(["nudge"]) == 0 and len(agents()) == 2


def _age(path: Path, minutes: float) -> None:
    path.write_text("".join(json.dumps(json.loads(l) | {"ts": ts(minutes)}) + "\n" for l in path.read_text().splitlines()))


def test_no_change_holds_still_reach_the_handoff_once(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    """A stall held as `no change` counts toward max_consecutive, so a human is still told, once (#665)."""
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    say(monkeypatch, "Pick up T003.")
    path = project / ".dk" / "runs" / "nudges.jsonl"
    assert cli.main(["nudge"]) == 0
    codes = []
    for _ in range(4):
        _age(path, 30)  # every interval has passed
        codes.append(cli.main(["nudge"]))
    assert codes == [3, 3, 1, 1] and len(agents()) == 1 and sum("needs you" in t for t in told) == 1
    assert [json.loads(l).get("held") for l in path.read_text().splitlines()] == [None, "no_change", "no_change"]


@pytest.mark.parametrize("stalled, minutes_ago, held", [(1, 1, True), (1, 3, False), (2, 3, True), (2, 5, False),
                                                        (0, 1, False), (0, 3, False)])  # after progress: no wait
def test_the_interval_backs_off_without_progress(project: Path, stalled: int, minutes_ago: float, held: bool) -> None:
    head = git(project, "rev-parse", "HEAD")
    rows = [{"ts": ts(40), "head": "older", "done_rows": 1}] + [
        {"ts": ts(30 - i), "head": head, "done_rows": 1} for i in range(stalled - 1)]
    rows.append({"ts": ts(minutes_ago), "head": head if stalled else "older", "done_rows": 1})
    history(project, rows)
    got = check(project)
    assert (got is not None and got[2] == "interval") is held, got


def test_the_hook_timeout_caps_the_generator(project: Path) -> None:
    from dkify import context, doctor

    assert nudge.timeout_s({"nudge": {"timeout_s": 90}}, "stop-hook") == context.HOOK_TIMEOUT_S - nudge.HOOK_MARGIN_S
    assert nudge.timeout_s({"nudge": {"timeout_s": 90}}, "cli") == 90
    assert nudge.timeout_s({"nudge": {"timeout_s": 10}}, "stop-hook") == 10
    assert nudge.doctor_findings(project, {"nudge": {"timeout_s": 90}}) == []  # an info line, never a finding
    events = (project / ".dk" / "runs" / "events.jsonl")
    assert not events.exists() or "gives the generator" not in events.read_text()  # log=False
    assert '"timeout": 30' in json.dumps(context.hook_entries("claude"))


def test_the_model_call_is_not_charged_to_the_hook_budget(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    from dkify import feedback

    (project / ".dk" / "runs").mkdir(exist_ok=True)
    (project / ".dk" / "runs" / "nudge.auto").write_text("")
    real = nudge.generate

    def slow(*a, **k):
        time.sleep(0.3)
        return real(*a, **k)

    monkeypatch.setattr(nudge, "generate", slow)
    monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", 250)  # the rest of the hook, on a loaded test machine
    recorded = []
    monkeypatch.setattr(feedback, "record", lambda kind, *a, **k: recorded.append(kind))
    say(monkeypatch, "Pick up T003.")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(dict(PAYLOAD, cwd=str(project)))))
    assert hooks.run("stop") == 2
    assert "hook_slow" not in recorded


def test_an_openrouter_key_is_never_used_unless_allowed(project: Path, monkeypatch: pytest.MonkeyPatch, bindir: Path) -> None:
    from dkify import config

    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin")  # no claude on PATH
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    assert nudge.choose_via({"agents": ["claude"], "nudge": {"via": "auto"}}, project) is None
    assert nudge.choose_via({"agents": ["claude"], "nudge": {"via": "auto", "allowed_via": ["openrouter"]}}) == "openrouter"
    assert nudge.choose_via({"agents": ["claude"], "nudge": {"via": "openrouter"}}) == "openrouter"  # asked for by name
    with pytest.raises(config.ConfigError, match="not in nudge.allowed_via"):  # refused at load, never a quiet 0
        nudge.choose_via({"agents": ["claude"], "nudge": {"via": "codex", "allowed_via": ["claude"]}})
    assert config.wrong("nudge.allowed_via", ["claude", "openruter"]) and config.wrong("nudge.allowed_via", "claude")
    assert config.wrong("nudge.allowed_via", ["codex", "openrouter"]) is None
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[nudge]\nallowed_via = ["gpt"]\n')
    assert cli.main(["nudge"]) == 2


def _marker(root: Path, owner: str = "", hours_ago: float = 0) -> Path:
    path = root / ".dk" / "runs" / "nudge.auto"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(owner)
    os.utime(path, (time.time() - hours_ago * 3600,) * 2)
    return path


@pytest.mark.parametrize("owner, hours_ago, live", [("", 0, True), ("s-1", 1, True), ("", 13, False), ("s-1", 13, False),
                                                    ("s-dead", 0, False)])
def test_a_stale_or_foreign_nudge_auto_is_ignored(project: Path, agents, monkeypatch: pytest.MonkeyPatch,
                                                  owner: str, hours_ago: float, live: bool) -> None:
    path = _marker(project, owner, hours_ago)
    say(monkeypatch, "Pick up T003.")
    assert nudge.on_stop(project, PAYLOAD) == (2 if live else 0)
    assert path.read_text() == owner  # a stop never claims it
    if hours_ago:
        assert (time.time() - path.stat().st_mtime < 60) is live  # a live one's TTL restarts at each stop
    findings = nudge.doctor_findings(project, {"nudge": {"timeout_s": 90}})
    assert bool([f for f in findings if "nudge.auto" in f[1]]) is not live
    if owner == "s-dead":
        assert "claimed by Claude Code session s-dead" in findings[0][1] and "s-1 (claude)" in findings[0][1]


def test_dk_build_claims_nudge_auto_for_its_session(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = project / ".dk" / "runs" / "nudge.auto"
    assert nudge.on_prompt(project, {"session_id": "s-1", "prompt": "fix the tests"}) == 0 and not path.exists()
    assert nudge.on_prompt(project, {"session_id": "s-1", "prompt": "/dk-build 001-auth"}) == 0
    assert path.read_text() == "s-1"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(project), "session_id": "s-2",
                                                              "prompt": "/dk-build --resume"})))
    assert hooks.run("prompt") == 0 and path.read_text() == "s-2"  # a new session's /dk-build takes it over
    assert not list(path.parent.glob(".nudge.auto*"))
    from dkify import context

    assert "hook prompt" in json.dumps(context.hook_entries("claude")["UserPromptSubmit"])
    assert "hook prompt --agent codex" in json.dumps(context.hook_entries("codex")["UserPromptSubmit"])
    assert nudge.on_prompt(project, {"session_id": "s-3", "prompt": "$dk-build 001-auth"}) == 0  # Codex's spelling
    assert path.read_text() == "s-3"


def test_a_hook_slow_record_keeps_tag_time_and_generator_time_apart(project: Path, agents,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from dkify import feedback

    (project / ".dk" / "runs").mkdir(exist_ok=True)
    (project / ".dk" / "runs" / "nudge.auto").write_text("")
    real = nudge.generate
    monkeypatch.setattr(nudge, "generate", lambda *a, **k: time.sleep(0.2) or real(*a, **k))
    monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", -1)  # every run is over: the record is what is tested
    recorded = []
    monkeypatch.setattr(feedback, "record", lambda kind, *a, **k: recorded.append((kind, k)))
    say(monkeypatch, "Pick up T003.")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(dict(PAYLOAD, cwd=str(project)))))
    assert hooks.run("stop") == 2
    [(kind, data)] = [r for r in recorded if r[0] == "hook_slow"]
    assert data["tag_commands_ms"] == 0 and data["generator_ms"] >= 200 and data["ms"] < data["generator_ms"]


def _row_blocked(root):
    tasks = fdir(root) / "tasks.md"
    tasks.write_text(tasks.read_text().replace("- [ ] T003", "- [ ] ⛔ T003 (blocked — db)"))


def _blocker_opened(root):
    (fdir(root) / "memory" / "blockers.md").write_text("## T002-B001 — lint debt\n**Status**: Active\n**Needs**: agent\n")


def _stage_status(root):
    status = fdir(root) / "stage-status.md"
    status.write_text(status.read_text().replace("**Current stage pointer**: Stage 1", "**Current stage pointer**: Stage 2"))


def _build_json(root):
    (fdir(root) / "memory" / "build.json").write_text('{"phase": "stage-2"}')


def _verdict(root):
    attempt(root, task="T002", attempt=1, outcome="gate_failed", ts=ts(1), gates=[{"name": "pytest", "passed": False}],
            plugin_gates={"jev": {"verdict": "uncertain"}})  # changes T002's earlier "fail"


@pytest.mark.parametrize("change", [_row_blocked, _blocker_opened, _stage_status, _build_json, _verdict],
                         ids=["row blocked", "blocker opened", "stage-status", "build.json", "judge verdict"])
def test_more_than_commits_and_ticks_is_progress(project: Path, change) -> None:
    attempt(project, task="T002", attempt=0, outcome="gate_failed", ts=ts(60), plugin_gates={"jev": {"verdict": "fail"}})
    state = nudge.current_state(project, fdir(project))
    history(project, [dict(state, ts=ts(30 - i)) for i in range(3)])
    assert check(project)[0] == "handoff"
    change(project)
    assert check(project) is None


def test_whether_a_nudges_named_target_was_acted_on(project: Path) -> None:
    from dkify import emit

    history(project, [{"ts": ts(30), "text": "Run `dkify task verify T002` and fix pytest."},
                      {"ts": ts(20), "text": "Run /dk-swarm for wave 2."},
                      {"ts": ts(10), "text": "Look at T006."},
                      {"ts": ts(5), "text": "Think it over."}])
    attempt(project, task="T002", attempt=2, outcome="done", ts=ts(25))
    with (project / ".dk" / "runs" / "events.jsonl").open("a") as fh:
        fh.write(json.dumps({"ts": ts(15), "event": "swarm.prepare", "message": "wave 2"}) + "\n")
        fh.write(json.dumps({"ts": ts(8), "event": "task.begin", "task": "T003"}) + "\n")  # not T006
    emit.configure(json_mode=False, project=project)
    assert nudge.acted_flags(project, nudge.load_history(project, FEATURE)) == [True, True, False, None]
    data = report.review(project, FEATURE)["nudges"]
    assert (data["target_acted"], data["named_target"]) == (2, 3) and data["timeline"][0]["acted"] is True


def test_excerpts_and_blockers_are_redacted_before_they_leave(project: Path) -> None:
    from dkify import config

    log = project / ".dk" / "runs" / "x" / "pytest.log"
    log.parent.mkdir(parents=True)
    log.write_text("FAILED: api_key=sk-live-abcdef123456 and customer ACME-4242 in the fixture\n")
    attempt(project, task="T002", attempt=1, outcome="gate_failed", gates=[{"name": "pytest", "passed": False,
                                                                            "log": ".dk/runs/x/pytest.log"}])
    (fdir(project) / "memory" / "blockers.md").write_text("## T002-B001 — ACME-4242 data missing\n**Status**: Active\n"
                                                          "**Needs**: agent\n")
    (project / ".dk" / "config.toml").write_text(
        'agents = ["claude"]\n[tags.NOCUST]\ntitle = "No customer ids"\nenforce = [{ grep = \'ACME-\\d+\', must = "absent" }]\n'
        '[tags.SOFT]\ntitle = "soft"\nseverity = "warn"\nenforce = [{ grep = "fixture", must = "absent" }]\n')
    packet = nudge.build_packet(project, fdir(project))
    prompt = nudge.render_prompt(project, packet, config.load(project)[0])
    assert "sk-live-abcdef123456" not in prompt and "ACME-4242" not in prompt and "[redacted by a tag]" in prompt
    assert "fixture" in prompt  # a warn tag does not redact
    assert "ACME-4242" in packet["failures"][0]["excerpt"]  # the local packet (and its hash) is untouched


# ----------------------------------------------------------------------------- #665 review: no stranding, egress, digest, cost


def _auto(root: Path) -> None:
    _marker(root)


def test_a_stop_that_ends_the_agents_own_turn_is_never_paced(project: Path, agents, monkeypatch: pytest.MonkeyPatch,
                                                              capsys) -> None:
    """A hold returns 0, which ends the turn, and nothing re-runs the hook: pacing holds only continuations."""
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    _auto(project)
    head = git(project, "rev-parse", "HEAD")
    history(project, [{"ts": ts(0.5), "head": head, "done_rows": 1, "packet_hash": "other"}])  # 30 s ago, no progress
    say(monkeypatch, "Pick up T003.")
    assert nudge.on_stop(project, dict(PAYLOAD, stop_hook_active=False)) == 2  # its own stop: nudged
    assert nudge.on_stop(project, dict(PAYLOAD, stop_hook_active=True)) == 0  # a continuation within the interval
    assert nudge.on_stop(project, dict(PAYLOAD, stop_hook_active=True)) == 0
    assert len(told) == 1 and "min_interval_s" in told[0]  # held, so a human is told, once per stall


def test_no_change_on_the_agents_own_stop_hands_off(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    _auto(project)
    say(monkeypatch, "Pick up T003.")
    assert nudge.on_stop(project, PAYLOAD) == 2
    path = project / ".dk" / "runs" / "nudges.jsonl"
    _age(path, 30)
    assert nudge.on_stop(project, PAYLOAD) == 0 and nudge.on_stop(project, PAYLOAD) == 0
    assert len(agents()) == 1 and len(told) == 1 and "no change" in told[0]
    assert '"event": "nudge.handoff"' in (project / ".dk" / "runs" / "events.jsonl").read_text()


def test_a_via_outside_allowed_via_is_refused_at_load(project: Path, agents, capsys) -> None:
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[nudge]\nvia = "openrouter"\nallowed_via = ["claude"]\n')
    _auto(project)
    assert nudge.on_stop(project, PAYLOAD) == 0 and "not in nudge.allowed_via" in capsys.readouterr().err  # said once
    assert nudge.on_stop(project, PAYLOAD) == 0 and capsys.readouterr().err == ""
    assert cli.main(["nudge"]) == 2
    from dkify import config

    assert any(f[0] == "error" for f in nudge.doctor_findings(project, config.load(project)[0]))


def test_every_string_of_the_prompt_is_redacted(project: Path) -> None:
    from dkify import config

    tasks = fdir(project) / "tasks.md"
    tasks.write_text(tasks.read_text().replace("Add the token table", "Add the ACME-77 token table"))
    status = fdir(project) / "stage-status.md"
    status.write_text(status.read_text().replace("Run `/dk-swarm`", "ACME-77: run `/dk-swarm`"))
    _hook_event(project, event="task.verify", message="token=sk-abcdef1234567890 for ACME-77")
    history(project, [{"ts": ts(60), "head": "h", "done_rows": 1, "text": "look at ACME-77"}])
    (project / ".dk" / "config.toml").write_text(
        'agents = ["claude"]\n[tags.NOCUST]\ntitle = "No customer ids"\n'
        'enforce = [{ grep = \'ACME-\\d+\', must = "absent" }, { grep = \'^ACME-\\d+:\', must = "absent" }]\n')
    prompt = nudge.render_prompt(project, nudge.build_packet(project, fdir(project)), config.load(project)[0])
    assert "ACME-77" not in prompt and "sk-abcdef1234567890" not in prompt
    assert nudge.scrub({"tags": {"LINE": {"title": "l", "enforce": [{"grep": "^secret$", "must": "absent"}]}}})(
        {"a": ["ok\nsecret\nok"]}) == {"a": ["ok\n[redacted by a tag]\nok"]}  # re.M: line anchors work


def test_bytes_alone_are_not_progress(project: Path) -> None:
    (fdir(project) / "memory" / "build.json").write_text('{"phase": "stage-1", "updated_at": "1", "ts": "a"}')
    attempt(project, task="T002", attempt=1, outcome="gate_failed", ts=ts(60), plugin_gates={"jev": {"verdict": "fail"}})
    history(project, [dict(nudge.current_state(project, fdir(project)), ts=ts(30 - i)) for i in range(3)])
    status = fdir(project) / "stage-status.md"
    status.write_text(status.read_text().replace("2026-09-28", "2026-09-29") + "\n")  # a date, not the pointer
    (fdir(project) / "memory" / "build.json").write_text('{"ts": "b", "phase": "stage-1", "updated_at": "2"}')
    attempt(project, task="T002", attempt=2, outcome="gate_failed", ts=ts(1), plugin_gates={"jev": {"verdict": "fail"}})
    assert check(project)[0] == "handoff"  # the same verdict again, and timestamps only


def test_a_lanes_excerpt_is_read_in_its_worktree(project: Path) -> None:
    lane = _swarm(project)
    (lane / "tasks.jsonl").write_text(json.dumps({"ts": ts(1), "feature": FEATURE, "task": "T003", "attempt": 1,
        "outcome": "gate_failed", "gates": [{"name": "pytest", "passed": False, "log": ".dk/runs/w/pytest.log"}]}) + "\n")
    (lane / "w").mkdir()
    (lane / "w" / "pytest.log").write_text("E   assert lane-only failure\n")
    [failure] = nudge.build_packet(project, fdir(project))["failures"]
    assert failure["task"] == "T003" and "lane-only failure" in failure["excerpt"]


def test_an_older_dkify_never_blocks_a_prompt(project: Path, tmp_path: Path) -> None:
    """A downgrade, or a teammate on an older dkify with .claude/settings.json committed: `hook prompt` is unknown
    there. The rendered command ends `|| true`, and an unknown hook exits 1, never 2 (which would erase the prompt)."""
    import subprocess

    from dkify import context

    old = tmp_path / "old-dkify"
    old.write_text('#!/bin/sh\necho "unknown hook $2" >&2\nexit 2\n')  # 3.8.0's fast path
    old.chmod(0o755)
    [command] = [h["command"] for g in context.hook_entries("claude", str(old))["UserPromptSubmit"] for h in g["hooks"]]
    assert subprocess.run(["sh", "-c", command], input="{}", text=True, capture_output=True).returncode == 0
    assert cli.main(["hook", "some-future-hook"]) == 1


def test_a_gate_green_all_along_is_no_progress(project: Path) -> None:
    red = [{"name": "lint", "passed": True}, {"name": "pytest", "passed": False}]
    attempt(project, task="T002", attempt=1, outcome="gate_failed", ts=ts(40), gates=red)
    _stalled(project)
    for n in (2, 3):  # lint green, tests red, again and again
        attempt(project, task="T002", attempt=n, outcome="gate_failed", ts=ts(20 - n), gates=red)
    assert check(project)[0] == "handoff"
    attempt(project, task="T002", attempt=4, outcome="gate_failed", ts=ts(1),
            gates=[{"name": "pytest", "passed": True}, {"name": "mypy", "passed": False}])  # pytest failed before
    assert check(project) is None


def test_the_gateway_is_used_only_when_dkos_is_allowed(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    _egress_shim(project, EGRESS_REPLY)
    seen = []
    monkeypatch.setattr(nudge, "_run", lambda argv, stdin, timeout, cwd, env: seen.append(env) or "ok")
    nudge.generate("claude", "p", {"nudge": {"allowed_via": ["claude"]}}, project)
    nudge.generate("claude", "p", {"nudge": {"allowed_via": ["claude", "dkos"]}}, project)
    assert "ANTHROPIC_BASE_URL" not in seen[0] and seen[1]["ANTHROPIC_BASE_URL"] == "https://llm.dk-os.test/v1"
    (project / ".dk" / "runs" / "last-session.json").write_text(json.dumps({"session_id": "s", "agent": "claude"}))
    assert nudge.resume_session(project, "x", {"agents": ["codex"], "nudge": {"allowed_via": ["codex"]}}) is None


def test_a_stall_after_marks_only_progress_is_told_again(project: Path) -> None:
    state = nudge.current_state(project, fdir(project))
    assert nudge.escalate_once(project, FEATURE, state) and not nudge.escalate_once(project, FEATURE, state)
    _blocker_opened(project)  # same HEAD, same ticks
    assert nudge.escalate_once(project, FEATURE, nudge.current_state(project, fdir(project)))


def test_no_generator_in_the_stop_hook_is_said_once(project: Path, bindir: Path, monkeypatch: pytest.MonkeyPatch,
                                                    capsys) -> None:
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin")  # no claude
    _auto(project)
    assert nudge.on_stop(project, PAYLOAD) == 0 and "no nudge generator" in capsys.readouterr().err
    assert nudge.on_stop(project, PAYLOAD) == 0 and capsys.readouterr().err == ""
    assert len(told) == 1 and (project / ".dk" / "runs" / "events.jsonl").read_text().count('"nudge.error"') == 2


def test_max_per_hour_holds_every_stop(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    _per_hour(project)
    _auto(project)
    say(monkeypatch, "Pick up T003.")
    assert nudge.on_stop(project, dict(PAYLOAD, stop_hook_active=False)) == 0 and agents() == []
    assert told and told[0].startswith("dkify paused nudges: 6 nudges in the last hour") and "next allowed in" in told[0]


def test_scrub_redacts_keys_and_pacing_reads_plainly(project: Path) -> None:
    clean = nudge.scrub({"tags": {"NOCUST": {"title": "c", "enforce": [{"grep": "ACME-\\d+", "must": "absent"}]}}})
    assert clean({"ACME-1": "ACME-2"}) == {"[redacted by a tag]": "[redacted by a tag]"}
    head = git(project, "rev-parse", "HEAD")
    history(project, [{"ts": ts(0.5), "head": head, "done_rows": 1}])
    kind, reason, rail = check(project)
    import re

    assert rail == "interval" and re.match(r"last one (29|30|31) s ago; next allowed in (89|90|91) s \(", reason), reason


@pytest.mark.timing
def test_the_stop_hooks_own_work_fits_the_hook_budget(project: Path, agents, monkeypatch: pytest.MonkeyPatch) -> None:
    """The probe shape: 12 nudges without progress in the history and 20k events."""
    slack = float(os.environ.get("DKIFY_BUDGET_SLACK") or 1.0)
    _auto(project)
    head = git(project, "rev-parse", "HEAD")
    history(project, [{"ts": ts(300 - 20 * i), "head": head, "done_rows": i, "packet_hash": f"p{i}"} for i in range(12)])
    path = project / ".dk" / "runs" / "events.jsonl"
    path.write_text("".join(json.dumps({"ts": ts(400), "event": "task.verify", "task": "T002", "message": "x" * 120})
                            + "\n" for _ in range(20_000)))
    monkeypatch.setattr(nudge, "generate", lambda *a, **k: "Pick up T003.")
    times = []
    for _ in range(5):
        log = project / ".dk" / "runs" / "nudges.jsonl"
        lines = log.read_text().splitlines()[:12]
        log.write_text("\n".join(lines) + "\n")  # the same history each time
        started, model = time.perf_counter(), nudge.generator_seconds
        assert nudge.on_stop(project, PAYLOAD) == 2
        times.append((time.perf_counter() - started - (nudge.generator_seconds - model)) * 1000)
    assert min(times[1:]) < hooks.HOOK_BUDGET_MS * slack, f"stop hook {sorted(times)} ms"


def test_swarm_stash_events_never_reach_the_packet(project: Path) -> None:
    """825 FR-011: dkify no longer stashes, so no `swarm.stash` event is advice; one from an older run is dropped even
    while git still holds its stash and swarm.json has not marked it restored."""
    _stash_event(project, _stash(project))
    _hook_event(project, event="incident", kind="gate_crash", fp="def")
    assert [e["event"] for e in nudge.build_packet(project, fdir(project))["events"]] == ["incident"]


# ----------------------------------------------------------------------------- #783: the nudge sees the wave

RED_T012 = pytest.mark.xfail(strict=True, raises=AssertionError,
                             reason="red until T012: the nudge does not know a swarm wave is in flight")


def _wave(root: Path, *, created: float = 45, t2_done: float = 40, t3_seen: float = 20, finished: bool = False) -> None:
    """Run R1 (prepared) with T002 and T003. T002's lane verified `done` `t2_done` minutes ago; T003's lane is still at
    work, last seen `t3_seen` minutes ago (`finished`: its lane is done too). Three nudges have gone out without progress."""
    rdir = root / ".dk" / "runs" / "R1"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "swarm.json").write_text(json.dumps({
        "run": "R1", "feature": FEATURE, "wave": 2, "base": "x", "lead_branch": FEATURE, "tasks": ["T002", "T003"],
        "created": time.time() - created * 60, "status": "prepared"}))
    seen = {"T002": t2_done, "T003": t3_seen}
    lines = []
    for tid in ("T002", "T003"):
        wt = rdir / "worktrees" / tid
        (wt / ".dk" / "runs").mkdir(parents=True, exist_ok=True)
        lines.append({"ts": ts(seen[tid]), "task": tid, "lane": "mid", "worktree": str(wt), "status": "prepared"})
    (rdir / "board.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines))
    for tid, ago in (("T002", t2_done), *((("T003", t3_seen),) if finished else ())):
        row = {"ts": ts(ago), "feature": FEATURE, "task": tid, "attempt": 1, "outcome": "done",
               "gates": [{"name": "pytest", "passed": True}]}
        (rdir / "worktrees" / tid / ".dk" / "runs" / "tasks.jsonl").write_text(json.dumps(row) + "\n")
    _stalled(root)


@RED_T012
def test_a_live_wave_is_not_a_stall(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dkify import config

    _wave(project)
    told = []
    monkeypatch.setattr(nudge, "notify", lambda message, title="dkify": told.append(message) or True)
    got = check(project)
    assert got is not None and got[0] == "hold" and got[2] == "wave", got
    before = (project / ".dk" / "runs" / "nudges.jsonl").read_text()
    cfg = config.load(project)[0]
    result = nudge.decide(project, fdir(project), cfg, mode="auto", source="stop-hook")
    assert result["status"] == "hold", result
    assert (project / ".dk" / "runs" / "nudges.jsonl").read_text() == before  # no history line: a hold is not a stall
    assert told == []
    events = (project / ".dk" / "runs" / "events.jsonl")
    assert '"event": "nudge.handoff"' not in (events.read_text() if events.is_file() else "")


@RED_T012
def test_the_packet_leaves_wave_rows_out_of_runnable_and_shows_the_wave(project: Path) -> None:
    _wave(project)
    packet = nudge.build_packet(project, fdir(project))
    runnable = {r["id"] for r in packet["runnable"]}
    assert not runnable & {"T002", "T003"}, runnable
    assert packet["counts"].get("in_wave") == 2, packet["counts"]
    wave = packet.get("wave")
    assert isinstance(wave, dict), wave
    lanes = {l.get("task"): l for l in wave.get("lanes") or []}
    assert set(lanes) == {"T002", "T003"}, lanes
    assert lanes["T002"].get("state") == "done" and lanes["T002"].get("attempts") == 1, lanes
    assert lanes["T003"].get("state") != "done" and lanes["T003"].get("attempts") == 0, lanes


def test_a_finished_wave_does_not_hold(project: Path) -> None:
    """Control (passes on main): both lanes done, the run still `prepared` and waiting for the lead's merge."""
    _wave(project, finished=True, t3_seen=10)
    got = check(project)
    assert got is None or got[2] != "wave", got


def test_a_silent_lane_past_the_quiet_limit_does_not_hold(project: Path) -> None:
    """Control (passes on main, and must keep passing once T012 holds): a lane silent for over an hour is a stall."""
    _wave(project, created=90, t2_done=75, t3_seen=61)
    got = check(project)
    assert got is not None and got[0] == "handoff" and got[2] == "stalled", got


def test_no_swarm_run_keeps_the_rails(project: Path) -> None:
    """Control (passes on main): the stalled handoff with no swarm manifest at all."""
    _stalled(project)
    got = check(project)
    assert got is not None and got[0] == "handoff" and got[2] == "stalled", got
