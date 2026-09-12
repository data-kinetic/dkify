"""Managed child context is checkout-bound and never changes delivery configuration. [NOLOG]"""
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml

from dkify.runtime.local_context import child_environment, read_context, ENV_KEY
from dkify.fleet_session import FleetSessionError


@pytest.fixture
def session(tmp_path):
    return SimpleNamespace(root=tmp_path, repository_id=str(uuid4()), workspace_id=str(uuid4()),
                           session_id=str(uuid4()), agent="codex", profile="dev", org_id="org_dev",
                           api_base="https://dev-api.example.test")


def test_standalone_has_no_context(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_KEY, raising=False)
    assert read_context(tmp_path, "codex") is None


def test_child_context_uses_registered_identity_and_expires(session, monkeypatch):
    with child_environment(session) as env:
        monkeypatch.setenv(ENV_KEY, env[ENV_KEY])
        context = read_context(session.root, "codex")
        assert context["repository_id"] == session.repository_id
        assert context["workspace_id"] == session.workspace_id
        assert context["agent_session_id"] == session.session_id
        assert "profile" not in context  # no implicit credential/config override
        with pytest.raises(FleetSessionError):
            read_context(session.root, "claude")
        other = session.root / "other"
        other.mkdir()
        with pytest.raises(FleetSessionError):
            read_context(other, "codex")
    with pytest.raises(FleetSessionError):
        read_context(session.root, "codex")


@pytest.mark.parametrize("field,value", [("org_id", "org_other"), ("profile", "prod"), ("endpoint", "https://other.test")])
def test_context_rejects_conflicting_telemetry_binding(session, monkeypatch, field, value):
    block = {"enabled": True, "org_id": session.org_id, "profile": session.profile,
             "events": {"enabled": True, "endpoint": session.api_base}}
    if field == "endpoint":
        block["events"][field] = value
    else:
        block[field] = value
    (session.root / ".dk").mkdir()
    (session.root / ".dk/config.yaml").write_text(yaml.safe_dump({"telemetry": block}))
    with child_environment(session) as env:
        monkeypatch.setenv(ENV_KEY, env[ENV_KEY])
        with pytest.raises(FleetSessionError, match="do not match"):
            read_context(session.root, "codex")


def test_unregistered_environment_cannot_supply_identity(session, monkeypatch):
    monkeypatch.setenv(ENV_KEY, "execution:" + str(uuid4()))
    with pytest.raises(FleetSessionError):
        read_context(session.root, "codex")


def test_attempt_reservations_are_atomic_and_scoped(session):
    from concurrent.futures import ThreadPoolExecutor
    from dkify.runtime.local_context import reserve_attempt
    from dkify.ledger import Ledger, Run
    # Imported historical evidence establishes the floor, without being rewritten.
    old = Run(run_id="historical", command="dk.implement", kind="task", feature="feature", task_id="T001",
              repository_id=session.repository_id, attempt=4)
    Ledger(session.root).save(old)
    before = Ledger(session.root).load("historical")
    with ThreadPoolExecutor(max_workers=2) as pool:
        numbers = list(pool.map(lambda _: reserve_attempt(session.root, session.repository_id, "feature", "T001"), range(2)))
    assert sorted(numbers) == [5, 6]
    assert reserve_attempt(session.root, session.repository_id, "other-feature", "T001") == 1
    assert reserve_attempt(session.root, str(uuid4()), "feature", "T001") == 1
    assert Ledger(session.root).load("historical") == before
