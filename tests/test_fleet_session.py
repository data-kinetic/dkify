"""Checkout identity, independent sessions and lifecycle heartbeat evidence. [TESTE] [NOLOG]"""
from uuid import uuid4
import threading

import pytest

from dkify import auth, fleet_session as fleet

ORG = "org_one"
REPO = str(uuid4())
WORKSPACE = str(uuid4())
SESSION = str(uuid4())
ARGS = dict(repository_id=REPO, agent="codex", org_id=ORG, api_base="https://carbon.test")


class Server:
    def __init__(self):
        self.calls = []
        self.workspace_keys = []
        self.session_keys = []
        self.last_session = None
        self.beat = threading.Event()
    def send(self, profile, org, base, method, path, **kwargs):
        body = kwargs.get("body") or {}
        self.calls.append((method, path, body))
        if path.endswith("workspaces/register"):
            self.workspace_keys.append(body["workspace_key"])
            return 201, {"schema": "dk.workspace.receipt.v1", "workspace": {"id": WORKSPACE, "orgId": org,
                         "workspaceKey": body["workspace_key"], "repositoryId": body["repository_id"]},
                         "heartbeat": {"intervalSeconds": 1, "staleAfterSeconds": 120}}
        if path.endswith("agent-sessions/register"):
            self.session_keys.append(body["session_key"])
            self.last_session = str(uuid4())
            return 201, {"schema": "dk.session.receipt.v1", "session": {"id": self.last_session, "orgId": org,
                         "workspaceId": body["workspace_id"], "sessionKey": body["session_key"], "agent": body["agent"],
                         "runId": body.get("run_id"), "state": "running"}, "heartbeat": {"intervalSeconds": 1, "staleAfterSeconds": 120}}
        if path.endswith("heartbeat"):
            self.beat.set()
            return 200, {"schema": "dk.heartbeat.receipt.v1", "session": {"id": path.split("/")[-2], "orgId": org,
                         "workspaceId": WORKSPACE, "state": body["state"]},
                         "liveness": "active" if body["state"] == "running" else "terminal"}
        return 0, None


@pytest.fixture
def server(monkeypatch):
    instance = Server()
    monkeypatch.setattr(fleet, "_request", instance.send)
    return instance


def test_checkout_identity_stable_sessions_distinct_and_other_checkouts_isolated(tmp_path, server):
    first = fleet.managed_session(tmp_path, **ARGS).register()
    second = fleet.managed_session(tmp_path, **ARGS).register()
    other = fleet.managed_session(tmp_path / "other-checkout", **ARGS).register()
    assert first.workspace_key == second.workspace_key != other.workspace_key
    assert len(set(server.session_keys)) == 3
    assert first.session_id != second.session_id
    posts = [body for _, path, body in server.calls if path.endswith("agent-sessions/register")]
    assert all(set(body["installed"]) == {"version", "sha", "dirty", "provenance"} for body in posts)


def test_managed_session_heartbeats_then_terminal_and_stops_thread(tmp_path, server):
    with fleet.managed_session(tmp_path, **ARGS) as session:
        assert session.session_id and session.workspace_id == WORKSPACE
        server.beat.clear()
        assert server.beat.wait(timeout=3), "background heartbeat did not execute"
    beats = [body["state"] for _, path, body in server.calls if path.endswith("heartbeat")]
    assert beats == ["running", "running", "completed"]
    assert not session._thread.is_alive()


def test_failed_or_cancelled_process_cannot_report_completed(tmp_path, server):
    with pytest.raises(ValueError):
        with fleet.managed_session(tmp_path, **ARGS):
            raise ValueError("worker failed")
    assert server.calls[-1][2] == {"state": "failed"}
    with pytest.raises(KeyboardInterrupt):
        with fleet.managed_session(tmp_path, **ARGS):
            raise KeyboardInterrupt()
    assert server.calls[-1][2] == {"state": "cancelled"}


def test_lost_heartbeat_warns_without_replacing_worker_result(tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(fleet, "_request", lambda *a, **kw: (503, None))
    with fleet.managed_session(tmp_path, **ARGS, workspace_id=WORKSPACE, session_id=SESSION, on_error=warnings.append) as session:
        session.finish("failed")
    assert len(warnings) == 2 and all("unconfirmed" not in message or "stale" in message for message in warnings)
    assert session._finished


def test_existing_dispatch_ids_do_not_register_again(tmp_path, server):
    with fleet.managed_session(tmp_path, **ARGS, workspace_id=WORKSPACE, session_id=SESSION):
        pass
    assert len(server.calls) == 2 and all(path.endswith("heartbeat") for _, path, _ in server.calls)


def test_changed_session_identity_refused_before_remote(tmp_path, server):
    key = str(uuid4())
    fleet.managed_session(tmp_path, **ARGS, session_key=key).register()
    count = len(server.calls)
    with pytest.raises(fleet.FleetSessionError, match="another local execution"):
        fleet.managed_session(tmp_path, **{**ARGS, "agent": "claude"}, session_key=key).register()
    assert len(server.calls) == count


def test_request_without_managed_ids_remains_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "active_credential", lambda *a: pytest.fail("offline execution read auth"))
    with fleet.session_for_request(tmp_path, {"orgId": ORG}) as session:
        assert session is None


def test_wrong_organization_receipt_is_not_accepted(tmp_path, monkeypatch, server):
    def wrong(*a, **kw):
        status, body = server.send(*a, **kw)
        body["workspace"]["orgId"] = "another"
        return status, body
    monkeypatch.setattr(fleet, "_request", wrong)
    with pytest.raises(fleet.FleetSessionError, match="does not match"):
        fleet.managed_session(tmp_path, **ARGS).register()


def test_fleet_cli_runs_exact_command_and_records_failure(tmp_path, monkeypatch, server):
    from typer.testing import CliRunner
    from dkify.cli import app
    from types import SimpleNamespace
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dkify.release_baseline.installed_identity", lambda: {"version": "2.0.1", "sha": "a" * 40, "dirty": False, "provenance": "test"})
    def child(argv, **kwargs):
        from dkify.runtime.local_context import ENV_KEY, read_context
        assert ENV_KEY in kwargs["env"]
        with monkeypatch.context() as child_env:
            child_env.setenv(ENV_KEY, kwargs["env"][ENV_KEY])
            child_env.setattr("dkify.pipeline.gitops.head_sha", lambda root: "a" * 40)
            context = read_context(tmp_path, "codex")
            assert context["repository_id"] == REPO
            assert context["workspace_id"] == WORKSPACE
            assert context["agent_session_id"] == server.last_session
        calls.append(argv)
        return SimpleNamespace(returncode=7)
    monkeypatch.setattr("dkify.fleet_cli.subprocess.run", child)
    result = CliRunner().invoke(app, ["fleet", "run", "--org", ORG, "--repository", REPO, "--agent", "codex", "--api-base", "https://carbon.test", "--", "worker", "--version"])
    assert result.exit_code == 7, result.output
    assert calls == [["worker", "--version"]]
    assert server.calls[-1][2] == {"state": "failed"}


def test_an_enrolled_dkos_checkout_uses_v1_fleet_paths_and_its_slug(tmp_path, monkeypatch):
    """#372: `/v1/fleet/workspaces`, `/v1/fleet/agent-sessions[/:id/heartbeat]` with
    `X-DKOS-Org`; DK-OS names the org in every receipt by that slug."""
    instance = Server()
    seen = []

    def send_v1(profile, org, base, slug, method, path, **kwargs):
        seen.append((slug, path))
        path = {"fleet/workspaces": "fleet/workspaces/register",
                "fleet/agent-sessions": "fleet/agent-sessions/register"}.get(path, path)
        return instance.send(profile, slug, base, method, path, **kwargs)

    monkeypatch.setattr(fleet, "_request", lambda *a, **kw: pytest.fail("Carbon org path used"))
    monkeypatch.setattr(fleet, "_request_v1", send_v1)
    session = fleet.managed_session(tmp_path, **ARGS, org_slug="acme").register()
    session.heartbeat("completed")
    assert [path for _, path in seen[:2]] == ["fleet/workspaces", "fleet/agent-sessions"]
    assert seen[2][1] == f"fleet/agent-sessions/{session.session_id}/heartbeat"
    assert {slug for slug, _ in seen} == {"acme"}
