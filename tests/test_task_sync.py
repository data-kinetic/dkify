"""Certified sources, immutable comparison bases and tenant-bound publication. [TESTE] [NOLOG]"""
import copy
import json
import subprocess
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from dkify import auth, task_sync
from dkify.cli import app
from dkify.pipeline.refinement import certify_refinement, RefinementRequired
from dkify.run_sync import content_hash
from dkify.store.db import open_store

REPOSITORY = str(uuid4())
PROJECT = str(uuid4())
BINDING = dict(profile="one", org_id="org_one", api_base="https://carbon.test")


def request(revision="a"):
    return {"schema": task_sync.SCHEMA, "repository_id": REPOSITORY, "project_id": PROJECT,
            "feature": "001-test", "source_revision": revision * 40,
            "artifacts": [{"kind": kind, "path": ".dk/specs/001-test/" + file,
                           "sha256": "sha256:" + "b" * 64}
                          for kind, file in [("specify", "spec.md"), ("clarify", "spec.md"), ("plan", "plan.md"), ("tasks", "tasks.md")]],
            "tasks": [{"id": "T001", "title": "Build API", "depends_on": []},
                      {"id": "T002", "title": "Use API", "depends_on": ["T001"]}]}


def receipt(payload, active=True):
    return {"schema": "dk.task-sequence.receipt.v1", "feature_id": str(uuid4()),
            "content_hash": content_hash(payload), "source_revision": payload["source_revision"],
            "tasks": [{"id": task["id"], "work_item_id": str(uuid4())} for task in payload["tasks"]],
            "stored": True, "replayed": False, "active": active,
            "current_content_hash": content_hash(payload) if active else "sha256:" + "9" * 64}


def caps():
    return {"schema": "dk.capabilities.v1", "orgId": "org_one", "schemas": [task_sync.SCHEMA],
            "capabilities": {"taskPublication": True}}


def state(root, identity):
    with open_store(root) as connection:
        return dict(connection.execute("SELECT * FROM feature_publications WHERE id=?", (identity,)).fetchone())


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_publication_requires_actual_refinement_and_committed_source(tmp_path, monkeypatch, newline):
    monkeypatch.setenv("DK_TELEMETRY", "0")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    directory = tmp_path / ".dk/specs/001-test"
    directory.mkdir(parents=True)
    (directory / "spec.md").write_text("# Test\n## Clarifications\nExplicitly approved requirements.\n")
    (directory / "plan.md").write_text("# Plan\nBuild API, then client.\n")
    (directory / "tasks.md").write_text("- [ ] T001 Build API\n- [ ] T002 Use API [needs:T001]\n")
    if newline != "\n":
        for path in directory.iterdir():
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    args = dict(feature="001-test", repository_id=REPOSITORY, project_id=PROJECT)
    with pytest.raises(RefinementRequired):
        task_sync.build_payload(tmp_path, **args)
    certify_refinement(tmp_path, "001-test", adopted=True)
    subprocess.run(["git", "add", ".dk/specs"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "-qm", "source"], cwd=tmp_path, check=True)
    payload = task_sync.build_payload(tmp_path, **args)
    assert payload["tasks"] == request()["tasks"]
    assert len(payload["artifacts"]) == 4 and len(payload["source_revision"]) == 40
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("dry-run contacted remote"))
    result = CliRunner().invoke(app, ["feature", "publish", "001-test", "--repository", REPOSITORY,
                                     "--project", PROJECT, "--org", "org_one", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == payload
    (directory / "plan.md").write_text("Updated plan not committed\n")
    certify_refinement(tmp_path, "001-test", adopted=True)
    with pytest.raises(ValueError, match="differ from HEAD"):
        task_sync.build_payload(tmp_path, **args)


def test_lost_reply_reuses_original_payload_identity_and_base(tmp_path, monkeypatch):
    previous = request("b")
    payload = request("c")
    calls = []
    replies = [0, 201]
    def send(profile, org, base, method, path, **kwargs):
        calls.append((method, path, kwargs))
        if path == "capabilities": return 200, caps()
        if method == "GET":
            return 200, {"schema": "dk.task-sequence.current.v1", "task_sequence": previous, "content_hash": content_hash(previous)}
        return replies.pop(0), receipt(payload)
    monkeypatch.setattr(task_sync, "_request", send)
    first = task_sync.prepare(tmp_path, payload, **BINDING)
    assert task_sync.sync(tmp_path, **BINDING)["pending"] == 1
    assert task_sync.prepare(tmp_path, payload, **BINDING)["id"] == first["id"]
    assert task_sync.sync(tmp_path, **BINDING)["delivered"] == 1
    posts = [item for item in calls if item[0] == "POST"]
    assert len(posts) == 2 and posts[0] == posts[1]
    assert posts[0][2]["base_hash"] == content_hash(previous)
    assert len([item for item in calls if item[0] == "GET" and item[1] != "capabilities"]) == 1
    assert state(tmp_path, first["id"])["state"] == "delivered"


def test_historic_retry_is_durable_superseded_and_stale_base_never_rebases(tmp_path, monkeypatch):
    payload = request()
    mode = ["historical"]
    posts = []
    def send(profile, org, base, method, path, **kwargs):
        if path == "capabilities": return 200, caps()
        if method == "GET": return 404, None
        posts.append(kwargs)
        return (200, receipt(payload, active=False)) if mode[0] == "historical" else (412, None)
    monkeypatch.setattr(task_sync, "_request", send)
    first = task_sync.prepare(tmp_path, payload, **BINDING)
    assert task_sync.sync(tmp_path, **BINDING)["superseded"] == 1
    assert state(tmp_path, first["id"])["state"] == "superseded"
    mode[0] = "stale"
    second = task_sync.prepare(tmp_path, request("c"), **BINDING)
    assert task_sync.sync(tmp_path, **BINDING)["conflicted"] == 1
    assert state(tmp_path, second["id"])["payload"] == second["payload"]
    assert task_sync.sync(tmp_path, **BINDING)["pending"] == 0
    assert len(posts) == 2


def test_malformed_ack_and_other_profile_never_clear_pending(tmp_path, monkeypatch):
    payload = request()
    def send(profile, org, base, method, path, **kwargs):
        if path == "capabilities": return 200, caps()
        if method == "GET": return 404, None
        return 201, {"stored": True}
    monkeypatch.setattr(task_sync, "_request", send)
    queued = task_sync.prepare(tmp_path, payload, **BINDING)
    assert task_sync.sync(tmp_path, **{**BINDING, "profile": "other"})["pending"] == 0
    assert task_sync.sync(tmp_path, **BINDING)["pending"] == 1
    assert state(tmp_path, queued["id"])["state"] == "pending"


def test_corrupt_queue_is_retained_without_post(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(task_sync, "_request", lambda *a, **kw: (200, caps()) if a[4] == "capabilities" else (404, None))
    queued = task_sync.prepare(tmp_path, request(), **BINDING)
    with open_store(tmp_path) as connection:
        changed = request("d")
        connection.execute("UPDATE feature_publications SET payload=? WHERE id=?", (json.dumps(changed), queued["id"]))
    monkeypatch.setattr(task_sync, "_request", lambda *a, **kw: calls.append(a) or (200, caps()))
    assert task_sync.sync(tmp_path, **BINDING)["conflicted"] == 1
    assert all(item[3] != "POST" for item in calls)
    assert state(tmp_path, queued["id"])["payload"] == json.dumps(changed)


def test_real_request_binds_auth_endpoint_user_agent_and_if_match(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "credentials"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    auth.save(auth.Credential(org_id="org_one", token="PRIVATE", api_base="https://carbon.test"), "one")
    captured = []
    class Response:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps(receipt(request())).encode()
    monkeypatch.setattr("urllib.request.urlopen", lambda req, **kw: captured.append(req) or Response())
    task_sync._request("one", "org_one", "https://carbon.test", "POST", "features/sync", body=request(), base_hash="sha256:" + "d" * 64)
    req = captured[0]
    assert req.full_url == "https://carbon.test/orgs/org_one/features/sync"
    assert req.unredirected_hdrs["Authorization"] == "Bearer PRIVATE"
    assert req.get_header("If-match") == "sha256:" + "d" * 64
    assert req.get_header("User-agent").startswith("dkify/")
    assert req.get_header("Idempotency-key") == content_hash(request())
    assert json.loads(req.data) == request()
    with pytest.raises(Exception, match="does not match"):
        task_sync._request("one", "org_other", "https://carbon.test", "GET", "capabilities")
    assert len(captured) == 1


@pytest.mark.parametrize("mutation", [lambda p: p.update(tasks=[]), lambda p: p["tasks"].append(copy.deepcopy(p["tasks"][0])),
    lambda p: p["tasks"][0].update(depends_on=["T002"]), lambda p: p["artifacts"][0].update(path="../escape")])
def test_invalid_sequences_rejected_before_remote(tmp_path, monkeypatch, mutation):
    payload = request()
    mutation(payload)
    monkeypatch.setattr(task_sync, "_request", lambda *a, **kw: pytest.fail("invalid input sent"))
    with pytest.raises(ValueError): task_sync.prepare(tmp_path, payload, **BINDING)


def test_missing_capability_leaves_prepared_work_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(task_sync, "_request", lambda *a, **kw: (404, None))
    queued = task_sync.prepare(tmp_path, request(), **BINDING)
    monkeypatch.setattr(task_sync, "_request", lambda *a, **kw: (200, {"schema": "dk.capabilities.v1", "orgId": "org_one", "schemas": [], "capabilities": {}}))
    assert task_sync.sync(tmp_path, **BINDING)["pending"] == 1
    assert state(tmp_path, queued["id"])["state"] == "pending"


def test_long_valid_dependency_chain_does_not_hit_python_recursion_limit():
    payload = request()
    payload["tasks"] = [{"id": f"T{i:04d}", "title": "Step", "depends_on": [f"T{i-1:04d}"] if i else []} for i in range(2000)]
    assert task_sync.validate_payload(payload) == []


def _certified_source(tmp_path, monkeypatch, tasks):
    monkeypatch.setenv("DK_TELEMETRY", "0")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    directory = tmp_path / ".dk/specs/001-test"
    directory.mkdir(parents=True)
    (directory / "spec.md").write_text("# Test\n## Clarifications\nExplicitly approved requirements.\n")
    (directory / "plan.md").write_text("# Plan\nBuild API, then client.\n")
    (directory / "tasks.md").write_text(tasks)
    certify_refinement(tmp_path, "001-test", adopted=True)
    _git_commit(tmp_path, "source")
    return directory, dict(feature="001-test", repository_id=REPOSITORY, project_id=PROJECT)


def _git_commit(root, message):
    subprocess.run(["git", "add", ".dk/specs"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                    "commit", "-qm", message], cwd=root, check=True)


def test_publication_survives_a_committed_marker_edit(tmp_path, monkeypatch):
    directory, args = _certified_source(
        tmp_path, monkeypatch, "- [ ] T001 Build API\n- [ ] T002 Use API [needs:T001]\n")
    tasks = directory / "tasks.md"
    tasks.write_text(tasks.read_text().replace("T001 Build API", "T001 [model:impl-premium] Build API"))
    _git_commit(tmp_path, "allocate")
    payload = task_sync.build_payload(tmp_path, **args)
    assert payload["tasks"] == request()["tasks"]


def test_a_deferred_leaf_is_not_published(tmp_path, monkeypatch):
    _, args = _certified_source(
        tmp_path, monkeypatch, "- [ ] T001 Build API\n- [ ] ⏸ T002 (deferred — hw) Later\n")
    assert [t["id"] for t in task_sync.build_payload(tmp_path, **args)["tasks"]] == ["T001"]


def test_a_deferred_prerequisite_blocks_publication_by_name(tmp_path, monkeypatch):
    _, args = _certified_source(
        tmp_path, monkeypatch, "- [ ] ⏸ T001 (deferred — hw) Build API\n- [ ] T002 Use API [needs:T001]\n")
    with pytest.raises(ValueError, match="deferred or blocked"):
        task_sync.build_payload(tmp_path, **args)


def test_a_legacy_certificate_publishes_after_a_committed_marker_edit(tmp_path, monkeypatch):
    from dkify.ledger import Ledger, Run, make_run_id, utc_now
    from dkify.pipeline.refinement import PHASES, artifact_evidence
    monkeypatch.setenv("DK_TELEMETRY", "0")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    directory = tmp_path / ".dk/specs/001-test"
    directory.mkdir(parents=True)
    (directory / "spec.md").write_text("# Test\n## Clarifications\nExplicitly approved requirements.\n")
    (directory / "plan.md").write_text("# Plan\nBuild API, then client.\n")
    (directory / "tasks.md").write_text("- [ ] T001 Build API\n- [ ] T002 Use API [needs:T001]\n")
    Ledger(tmp_path).save(Run(  # exactly as dkify <= 6d0953b recorded it
        run_id=make_run_id("dk-refinement-adopt", "dkify"), command="dk-refinement-adopt",
        kind="phase", feature="001-test", started_at=utc_now(), ended_at=utc_now(), outcome="done",
        result={"refinement": {"schema": "dk.refinement.v1", "mode": "adopt",
                               "artifacts": artifact_evidence(tmp_path, "001-test", scheme=None),
                               "clarify_evidence": None, "phases": list(PHASES)}}))
    _git_commit(tmp_path, "source")
    tasks = directory / "tasks.md"
    tasks.write_text(tasks.read_text().replace("T001 Build API", "T001 [model:impl-premium] Build API"))
    _git_commit(tmp_path, "allocate")
    payload = task_sync.build_payload(tmp_path, feature="001-test", repository_id=REPOSITORY, project_id=PROJECT)
    assert payload["tasks"] == request()["tasks"]


def test_a_project_below_the_repository_top_level_publishes(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_TELEMETRY", "0")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    root = tmp_path / "service"
    directory = root / ".dk/specs/001-test"
    directory.mkdir(parents=True)
    (directory / "spec.md").write_text("# Test\n## Clarifications\nExplicitly approved requirements.\n")
    (directory / "plan.md").write_text("# Plan\nBuild API, then client.\n")
    (directory / "tasks.md").write_text("- [ ] T001 Build API\n- [ ] T002 Use API [needs:T001]\n")
    certify_refinement(root, "001-test", adopted=True)
    subprocess.run(["git", "add", "service/.dk/specs"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                    "commit", "-qm", "source"], cwd=tmp_path, check=True)
    payload = task_sync.build_payload(root, feature="001-test", repository_id=REPOSITORY, project_id=PROJECT)
    assert payload["tasks"] == request()["tasks"]
