"""`dkify mcp serve` — the stdio server, its tools, and how it gets registered.

The transport is hand-rolled JSON-RPC over newline-delimited stdio, so the two things
easiest to get wrong are pinned here: answering a notification (a protocol error, not a
courtesy), and letting anything reach stdout that is not a response.
"""

import io
import json
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.mcp import server, tools

runner = CliRunner()


def _project(tmp_path, monkeypatch, ai="claude", branch=None):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "t@t"], capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "t"], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", ai, "--no-git", "--profile", "dev"])
    assert result.exit_code == 0, result.output
    if branch:
        subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "-b", branch],
                       capture_output=True)
    return tmp_path


def _feature(root, name, tasks="- [ ] T001 [US1] Do a thing — `src/a.ts`\n"):
    d = root / ".dk" / "specs" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "tasks.md").write_text(f"# Tasks: {name}\n\n{tasks}")
    return d


def _rpc(method, request_id=1, **params):
    msg = {"jsonrpc": "2.0", "method": method}
    if request_id is not None:
        msg["id"] = request_id
    if params:
        msg["params"] = params
    return msg


# ---------- the protocol ----------


def test_initialize_echoes_a_version_it_supports(tmp_path):
    out = server.handle(
        _rpc("initialize", protocolVersion="2025-03-26"), project_root=tmp_path
    )
    assert out["result"]["protocolVersion"] == "2025-03-26"
    assert out["result"]["capabilities"]["tools"] == {"listChanged": False}


def test_initialize_answers_with_its_newest_for_a_version_it_does_not_know(tmp_path):
    """Echoing back an unknown version would claim to speak a protocol it has not seen."""
    out = server.handle(
        _rpc("initialize", protocolVersion="1999-01-01"), project_root=tmp_path
    )
    assert out["result"]["protocolVersion"] == server.SUPPORTED_PROTOCOLS[0]


def test_a_notification_gets_no_reply(tmp_path):
    """A message with no `id` is a notification, and replying to one is a protocol error.

    `notifications/initialized` is the one every client sends immediately after the
    handshake, so getting this wrong breaks the very first exchange.
    """
    assert server.handle(
        {"jsonrpc": "2.0", "method": "notifications/initialized"}, project_root=tmp_path
    ) is None


def test_a_message_that_is_not_jsonrpc_2_is_refused(tmp_path):
    out = server.handle({"jsonrpc": "1.0", "id": 1, "method": "ping"}, project_root=tmp_path)
    assert out["error"]["code"] == server.INVALID_REQUEST


def test_unknown_method_is_method_not_found(tmp_path):
    out = server.handle(_rpc("nosuch"), project_root=tmp_path)
    assert out["error"]["code"] == server.METHOD_NOT_FOUND


def test_the_advertised_tools_are_the_callable_ones(tmp_path):
    """A server whose schema and dispatch table can disagree advertises what it cannot run."""
    listed = {t["name"] for t in server.handle(_rpc("tools/list"), project_root=tmp_path)["result"]["tools"]}
    assert listed == set(tools.TOOLS)
    assert len(listed) == 6


def test_every_tool_advertises_an_object_schema(tmp_path):
    for tool in tools.list_tools():
        assert tool["inputSchema"]["type"] == "object", tool["name"]
        assert tool["description"], tool["name"]


def test_an_unknown_tool_is_method_not_found(tmp_path):
    out = server.handle(_rpc("tools/call", name="nope", arguments={}), project_root=tmp_path)
    assert out["error"]["code"] == server.METHOD_NOT_FOUND


def test_a_tool_that_raises_is_a_failed_RESULT_not_a_protocol_error(tmp_path, monkeypatch):
    """Clients treat the two very differently: a bad answer is something the model can
    read and react to, a broken server tends to end the session."""
    def boom(project_root):
        raise RuntimeError("the disk fell over")

    monkeypatch.setitem(tools.TOOLS, "dk_mesh_digest", (boom, "d", {"type": "object", "properties": {}}))
    out = server.handle(_rpc("tools/call", name="dk_mesh_digest", arguments={}),
                        project_root=tmp_path)
    assert "error" not in out
    assert out["result"]["isError"] is True
    assert "the disk fell over" in out["result"]["content"][0]["text"]


def test_an_unknown_argument_is_dropped_rather_than_exploding(tmp_path, monkeypatch):
    """A client passing a key the schema does not declare must not TypeError the server."""
    _project(tmp_path, monkeypatch)
    out = server.handle(
        _rpc("tools/call", name="dk_feature_context", arguments={"nonsense": 1}),
        project_root=tmp_path,
    )
    assert out["result"]["isError"] is False


# ---------- stdout is the wire ----------


def test_a_tool_printing_to_stdout_cannot_corrupt_the_stream(tmp_path, monkeypatch, capsys):
    """One stray `print` deep in dkify would interleave with the protocol and end the
    session with a parse error nobody could attribute to anything."""
    def chatty(project_root):
        print("hello from somewhere deep")
        return {"ok": True}

    monkeypatch.setitem(tools.TOOLS, "dk_mesh_digest", (chatty, "d", {"type": "object", "properties": {}}))
    sink = io.StringIO()
    source = io.StringIO(json.dumps(_rpc("tools/call", name="dk_mesh_digest", arguments={})) + "\n")
    server.serve(tmp_path, stdin=source, stdout=sink)

    lines = [line for line in sink.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    assert json.loads(lines[0])["result"]["structuredContent"] == {"ok": True}
    assert "hello from somewhere deep" in capsys.readouterr().err


def test_malformed_json_gets_a_parse_error_and_the_session_continues(tmp_path):
    sink = io.StringIO()
    source = io.StringIO("not json\n" + json.dumps(_rpc("ping", 7)) + "\n")
    server.serve(tmp_path, stdin=source, stdout=sink)

    responses = [json.loads(line) for line in sink.getvalue().splitlines() if line.strip()]
    assert responses[0]["error"]["code"] == server.PARSE_ERROR
    assert responses[1]["id"] == 7 and responses[1]["result"] == {}


def test_a_full_handshake_over_a_pipe(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-thing")

    script = [
        _rpc("initialize", 1, protocolVersion="2025-06-18", capabilities={}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        _rpc("tools/list", 2),
        _rpc("tools/call", 3, name="dk_feature_context", arguments={}),
    ]
    sink = io.StringIO()
    server.serve(tmp_path, stdin=io.StringIO("\n".join(json.dumps(m) for m in script) + "\n"),
                 stdout=sink)

    responses = [json.loads(line) for line in sink.getvalue().splitlines() if line.strip()]
    # Three, not four: the notification is not answered.
    assert [r["id"] for r in responses] == [1, 2, 3]
    assert responses[2]["result"]["structuredContent"]["feature"] == "001-thing"


# ---------- dk_feature_context, which exists because of one bad fallback ----------


def test_the_branch_names_the_feature(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-first")
    _feature(tmp_path, "002-second")
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "-b", "feature/001-first"],
                   capture_output=True)

    out = tools.feature_context(tmp_path)
    assert out["feature"] == "001-first"
    assert out["source"] == "branch"
    assert "warning" not in out


def test_one_spec_directory_is_not_a_guess(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-only")

    out = tools.feature_context(tmp_path)
    assert (out["feature"], out["source"]) == ("001-only", "only")
    assert "warning" not in out


def test_falling_back_to_the_newest_directory_says_that_it_guessed(tmp_path, monkeypatch):
    """THE DEFECT. `check-prerequisites.sh` ends in `ls -td .dk/specs/*/ | head -1`, which
    silently targets whichever directory was touched most recently — so off a feature
    branch the model plans against the wrong feature and nothing says so.
    """
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-first")
    _feature(tmp_path, "002-second")

    out = tools.feature_context(tmp_path)
    assert out["source"] == "latest"
    assert out["warning"], "a guess must be reported as a guess"
    assert out["available"] == ["001-first", "002-second"]


def test_an_explicit_feature_beats_everything(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-first")
    _feature(tmp_path, "002-second")
    assert tools.feature_context(tmp_path, "001-first")["source"] == "requested"


def test_a_feature_that_does_not_exist_is_named_rather_than_substituted(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-first")
    out = tools.feature_context(tmp_path, "003-imaginary")
    assert out["feature"] is None
    assert "003-imaginary" in out["warning"]


# ---------- the other tools ----------


def test_tasks_are_returned_as_data(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(
        tmp_path, "001-x",
        tasks=(
            "- [x] T001 [US1] Done thing — `src/a.ts`\n"
            "- [ ] T002 [US1] [needs:T001] Next thing — `src/b.ts`\n"
        ),
    )
    out = tools.tasks(tmp_path)
    assert [t["id"] for t in out["tasks"]] == ["T001", "T002"]
    assert out["tasks"][0]["done"] is True
    assert out["tasks"][1]["needs"] == ["T001"]
    assert out["tasks"][1]["writes"] == ["src/b.ts"]

    assert [t["id"] for t in tools.tasks(tmp_path, pending_only=True)["tasks"]] == ["T002"]


def test_a_held_row_is_visible_to_an_mcp_agent_as_deferred_not_open(tmp_path, monkeypatch):
    """An agent asking `tasks` must be able to tell a deferred/blocked row from open work
    without re-parsing the row itself (controller ruling A)."""
    _project(tmp_path, monkeypatch)
    _feature(
        tmp_path, "001-x",
        tasks=(
            "- [ ] ⏸ T001 (deferred — operator-sign-off) A — `src/a.ts`\n"
            "- [ ] T002 [needs:T001] B — `src/b.ts`\n"
        ),
    )
    out = tools.tasks(tmp_path)
    by_id = {t["id"]: t for t in out["tasks"]}
    assert by_id["T001"]["status"] == "deferred"
    assert by_id["T001"]["held"] is True
    assert by_id["T002"]["status"] is None
    assert by_id["T002"]["held"] is False


def test_the_graph_refuses_to_answer_from_a_stale_build(tmp_path, monkeypatch):
    """Every planner used to re-derive its own dependency model from prose, badly and
    differently. A graph that answered from inputs that have since changed would be the
    same failure with better formatting."""
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-x", tasks="- [ ] T001 Do a thing — `src/a.ts`\n")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    assert "waves" in tools.graph_query(tmp_path, "waves")

    (tmp_path / ".dk" / "specs" / "001-x" / "tasks.md").write_text(
        "# Tasks\n\n- [ ] T001 Do a different thing — `src/z.ts`\n"
    )
    out = tools.graph_query(tmp_path, "waves")
    assert out["error"] == "the graph is out of date"
    assert out["fix"] == "dkify graph build"


def test_the_graph_says_what_to_run_when_it_has_never_been_built(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    assert "dkify graph build" in tools.graph_query(tmp_path, "waves")["error"]


def test_an_unknown_graph_query_lists_the_known_ones(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-x")
    runner.invoke(app, ["graph", "build"])
    out = tools.graph_query(tmp_path, "nonsense")
    assert "waves" in out["known"]


def test_tag_check_reports_a_planted_violation(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    tags = tmp_path / ".dk" / "tags.yaml"
    data = yaml.safe_load(tags.read_text())
    for tag in data["tags"]:
        if tag["id"] == "NOLOG":
            tag["active"] = True
    tags.write_text(yaml.dump(data, sort_keys=False))

    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "src" / "leak.py").write_text(
        'def f(api_key):\n    logger.info("key=%s", api_key)\n'
    )
    out = tools.tag_check(tmp_path)
    assert out["ok"] is False
    assert "NOLOG" in out["failed"]


def test_mesh_digest_says_the_mesh_is_off_rather_than_failing(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    assert tools.mesh_digest(tmp_path)["mode"] == "off"


# ---------- registration ----------


@pytest.mark.parametrize(
    "agent,config",
    [
        ("claude", ".mcp.json"),
        ("codex", ".codex/config.toml"),
        ("cursor", ".cursor/mcp.json"),
        ("gemini", ".gemini/settings.json"),
        ("goose", ".goose/extensions.yaml"),
        ("opencode", "opencode.json"),
        ("qwen", ".qwen/settings.json"),
    ],
)
def test_init_registers_the_server_with_every_agent(tmp_path, monkeypatch, agent, config):
    """The server shipping and no agent knowing it exists is how `read-stage-status.sh`
    ended up with no callers."""
    _project(tmp_path, monkeypatch, ai=agent)
    text = (tmp_path / config).read_text()
    assert "dkify" in text and "mcp" in text, f"{agent} did not get the server"


def test_goose_gets_a_bare_command_not_a_path_inside_the_project(tmp_path, monkeypatch):
    """goose absolutises a stdio `cmd` because it resolves relative paths against its own
    working directory. A BARE BINARY NAME is not a path, and joining one to the project
    root produced `/…/project/dkify` — a file that does not exist, in a config that looks
    perfectly well-formed.
    """
    _project(tmp_path, monkeypatch, ai="goose")
    data = yaml.safe_load((tmp_path / ".goose" / "extensions.yaml").read_text())
    assert data["extensions"]["dkify"]["cmd"] == "dkify"


def test_registration_is_idempotent_and_keeps_other_servers(tmp_path, monkeypatch):
    from dkify.mcp import register

    _project(tmp_path, monkeypatch, ai="claude")
    path = tmp_path / ".mcp.json"
    data = json.loads(path.read_text())
    data["mcpServers"]["somebody-elses"] = {"type": "stdio", "command": "theirs"}
    path.write_text(json.dumps(data, indent=2))

    register(tmp_path, ["claude"])
    after = json.loads(path.read_text())["mcpServers"]
    assert "somebody-elses" in after
    assert after["dkify"]["command"] == "dkify"


def test_upgrade_registers_it_for_a_project_that_predates_it(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, ai="claude")
    (tmp_path / ".mcp.json").unlink()

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert "dkify" in (tmp_path / ".mcp.json").read_text()


def test_upgrade_check_writes_nothing(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, ai="claude")
    (tmp_path / ".mcp.json").unlink()

    runner.invoke(app, ["upgrade", "--check"])
    assert not (tmp_path / ".mcp.json").exists(), "--check promises to write nothing"


# ---------- the CLI ----------


def test_serve_refuses_a_directory_that_is_not_a_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["mcp", "serve"])
    assert result.exit_code == 1
    assert "dkify init" in result.output


def test_tools_lists_them(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["mcp", "tools"])
    assert result.exit_code == 0
    assert "dk_feature_context" in result.output


def test_tools_can_call_one(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _feature(tmp_path, "001-x")
    result = runner.invoke(app, ["mcp", "tools", "--call", "dk_feature_context"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["feature"] == "001-x"


def test_a_malformed_arg_is_refused(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["mcp", "tools", "--call", "dk_tasks", "-a", "nope"])
    assert result.exit_code == 1
    assert "key=value" in result.output


def test_doctor_reports_an_agent_that_cannot_reach_the_server(tmp_path, monkeypatch):
    from dkify.doctor import collect

    _project(tmp_path, monkeypatch, ai="claude,cursor")
    (tmp_path / ".cursor" / "mcp.json").unlink()

    finding = next(f for f in collect(tmp_path) if f.code == "DK027")
    assert finding.level == "info"          # the bash scripts still work; nothing is broken
    assert "cursor" in finding.detail
    assert "claude" not in finding.detail


def test_doctor_is_quiet_once_every_agent_has_it(tmp_path, monkeypatch):
    from dkify.doctor import collect

    _project(tmp_path, monkeypatch, ai="claude,cursor")
    assert not [f for f in collect(tmp_path) if f.code == "DK027"]


def test_pending_only_excludes_held_rows_and_rows_behind_them(tmp_path, monkeypatch):
    """M4. `pending_only` means dispatchable, the same answer `pending_tasks` gives."""
    _project(tmp_path, monkeypatch)
    _feature(
        tmp_path, "001-x",
        tasks=(
            "- [ ] ⏸ T001 (deferred — sign-off) A — `src/a.ts`\n"
            "- [ ] T002 [needs:T001] B — `src/b.ts`\n"
            "- [ ] T003 [needs:T002] C — `src/c.ts`\n"
            "- [ ] ⛔ T004 D — `src/d.ts`\n"
            "- [ ] T005 E — `src/e.ts`\n"
        ),
    )
    assert [t["id"] for t in tools.tasks(tmp_path, pending_only=True)["tasks"]] == ["T005"]
    assert len(tools.tasks(tmp_path)["tasks"]) == 5, "the full list still shows every row"
