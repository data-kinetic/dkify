"""Pinned cross-provider execution and real process/gate evidence. [TESTE] [NOLOG]"""

import copy
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from dkify.execution.contract import validate
from dkify.execution.server import ExecutionStore, make_server
from dkify.execution.worker import verify_checkout
from dkify.ledger import Ledger
from tests.conftest import requires_delegated_execution


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


@pytest.fixture
def execution_project(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    git(root, "init")
    git(root, "remote", "add", "origin", "https://github.com/example/repo.git")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    feature = root / ".dk/specs/001-controlled"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text(
        "# Spec\nBuild greeting.\n## Clarifications\nAccepted: plain text.\n"
    )
    (feature / "plan.md").write_text("# Plan\nWrite greeting.txt and check it.\n")
    (feature / "tasks.md").write_text("- [ ] T001 Create `greeting.txt`\n")
    (root / ".dk/gates.yaml").write_text(
        'gates:\n  - name: greeting\n    command: test "$(cat greeting.txt)" = hello\n'
    )
    (root / ".dk/config.yaml").write_text("project: controlled\nagents: [goose]\ngoose:\n  provider: openai\n  model: synthetic-controlled\n")
    (root / ".dk/commands").mkdir()
    (root / ".dk/commands/dk-implement.md").write_text(
        "Implement the requested task and report its outcome."
    )
    (root / ".gitignore").write_text(
        ".dk/runs/\n.dk/state/\n.dk/execution/\n.dk/store*\n.dk/sessions/\n"
    )
    git(root, "add", ".")
    git(root, "commit", "-m", "fixture")
    revision = git(root, "rev-parse", "HEAD")
    artifacts = []
    for kind, name in [
        ("specify", "spec.md"),
        ("clarify", "spec.md"),
        ("plan", "plan.md"),
        ("tasks", "tasks.md"),
    ]:
        path = feature / name
        artifacts.append(
            {
                "kind": kind,
                "path": path.relative_to(root).as_posix(),
                "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    request = {
        "schema": "dk.execution.v1",
        "internalRunId": "internal-1",
        "runId": "shared-1",
        "orgId": "org-1",
        "attempt": 1,
        "projectId": "22222222-2222-4222-8222-222222222222",
        "repositoryId": "11111111-1111-4111-8111-111111111111",
        "repositoryUrl": "https://github.com/example/repo.git",
        "sourceRevision": revision,
        "command": "dk.implement",
        "feature": "001-controlled",
        "taskId": "T001",
        "agent": "goose",
        "class": "internal",
        "gateSelection": "all",
        "runner": {
            "version": importlib.metadata.version("dkify"),
            "pin": "sha256:" + "a" * 64,
        },
        "taskSequence": {
            "schema": "dk.task-sequence.v1",
            "repository_id": "11111111-1111-4111-8111-111111111111",
            "project_id": "22222222-2222-4222-8222-222222222222",
            "feature": "001-controlled",
            "source_revision": revision,
            "artifacts": artifacts,
            "tasks": [{"id": "T001", "title": "Create greeting", "depends_on": []}],
        },
    }
    binary = tmp_path / "bin"
    binary.mkdir()
    goose = binary / "goose"
    goose.write_text(f"""#!{sys.executable}
import json,sys
from pathlib import Path
Path('greeting.txt').write_text('hello')
result_path=Path(sys.argv[sys.argv.index('--recipe') + 1]).parent / 'result.json'
Path(result_path).write_text(json.dumps({{"schema":"dk.result.v1","ok":True,"outcome":"done","artifacts":[{{"path":"greeting.txt"}}]}}))
""")
    goose.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("DK_EXECUTION_RUNNER_PIN", request["runner"]["pin"])
    return root, request


def test_real_local_process_runs_gate_commits_and_preserves_unknown_metrics(
    execution_project,
):
    root, request = execution_project
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dkify.execution",
            "run",
            "--request",
            "-",
            "--root",
            str(root),
        ],
        input=json.dumps(request),
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr + "\n" + proc.stdout
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    result = events[-1]
    import jsonschema
    from dkify.execution.contract import result_schema

    jsonschema.validate(result, result_schema())
    assert result["outcome"] == "done"
    assert result["runId"] == "shared-1"
    assert result["internalRunId"] == "internal-1"
    assert result["gates"] == [{"name": "greeting", "exitCode": 0}]
    assert (
        result["tokensIn"] is None
        and result["tokensOut"] is None
        and result["costCents"] is None
    )
    assert (
        git(root, "rev-parse", "HEAD")
        == result["commitSha"]
        != request["sourceRevision"]
    )
    assert "[x] T001" in (root / ".dk/specs/001-controlled/tasks.md").read_text()
    assert Ledger(root).load("shared-1")["outcome"] == "done"
    assert [event["seq"] for event in events[:-1]] == list(range(1, len(events)))
    assert events[-2]["eventType"] == "verdict"
    assert all((root / artifact["path"]).is_file() for artifact in result["artifacts"])
    import base64

    returned = {
        artifact["path"]: base64.b64decode(artifact["content"], validate=True)
        for artifact in result["artifacts"]
    }
    assert returned["greeting.txt"] == b"hello"
    for artifact in result["artifacts"]:
        content = returned[artifact["path"]]
        assert artifact["sha256"] == hashlib.sha256(content).hexdigest()
        assert artifact["byteLength"] == len(content)


def test_claude_run_reports_billed_output_tokens(execution_project, tmp_path):
    """`tokensOut` is every output token, thinking included: what Anthropic billed as
    `output_tokens`. The ledger splits thinking into its own bucket (DKOSPLAT-86); the
    result must not shrink to the visible remainder because of it."""
    root, request = execution_project
    envelope = Path(__file__).parent / "fixtures/claude-envelopes/haiku-thinking.json"
    (root / ".dk/config.yaml").write_text("project: controlled\nagents: [claude]\n")
    git(root, "commit", "-am", "claude")
    request = {**request, "agent": "claude", "sourceRevision": git(root, "rev-parse", "HEAD")}
    request["taskSequence"] = {**request["taskSequence"],
                               "source_revision": request["sourceRevision"]}
    claude = tmp_path / "bin" / "claude"
    claude.write_text(f"""#!{sys.executable}
import json, re, sys
from pathlib import Path
Path('greeting.txt').write_text('hello')
prompt = sys.argv[sys.argv.index('-p') + 1]
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
Path(path).write_text(json.dumps({{"schema": "dk.result.v1", "ok": True, "outcome": "done",
                                  "artifacts": [{{"path": "greeting.txt"}}]}}))
sys.stdout.write(open({str(envelope)!r}).read())
""")
    claude.chmod(0o755)

    proc = subprocess.run(
        [sys.executable, "-m", "dkify.execution", "run", "--request", "-", "--root", str(root)],
        input=json.dumps(request), text=True, capture_output=True, timeout=30,
    )

    assert proc.returncode == 0, proc.stderr + "\n" + proc.stdout
    result = json.loads(proc.stdout.splitlines()[-1])
    assert result["outcome"] == "done", result
    assert (result["tokensIn"], result["tokensOut"]) == (10, 125)
    assert Ledger(root).load("shared-1")["tokens"] == {
        "prompt": 10, "completion": 7, "thinking": 118,
        # 017 (T010): the record carries the cache counts; the hosted result's `tokensIn`
        # above stays the uncached input, unchanged (FR-016).
        "cache_read": 14160, "cache_write": 7168,
    }


@pytest.mark.parametrize(
    "mutation,match",
    [
        (lambda r: r.update(sourceRevision="f" * 40), "Checkout"),
        (lambda r: r["runner"].update(pin="wrong"), "pin"),
        (lambda r: r["runner"].update(version="0.0.0"), "version"),
        (
            lambda r: r["taskSequence"]["artifacts"][0].update(
                sha256="sha256:" + "b" * 64
            ),
            "hash",
        ),
        (
            lambda r: r["taskSequence"]["artifacts"][0].update(path="../escape"),
            "relative",
        ),
        (lambda r: r.update(gateSelection=["missing"]), "gate"),
        (
            lambda r: r["taskSequence"].update(
                tasks=[{"id": "T002", "title": "arbitrary", "depends_on": []}]
            ),
            "canonical",
        ),
    ],
)
def test_execution_rejects_unverified_inputs(execution_project, mutation, match):
    root, request = execution_project
    mutation(request)
    if match == "Checkout":
        request["taskSequence"]["source_revision"] = request["sourceRevision"]
    with pytest.raises(ValueError, match=match):
        verify_checkout(request, root)
    assert not (root / "greeting.txt").exists()


def test_tasks_only_and_empty_gate_selection_are_rejected(execution_project):
    _, request = execution_project
    request["taskSequence"]["artifacts"] = request["taskSequence"]["artifacts"][3:]
    with pytest.raises(ValueError, match="artifacts"):
        validate(request)
    request.pop("taskSequence")
    request["command"] = "dk.specify"
    request["gateSelection"] = []
    with pytest.raises(ValueError, match="gateSelection"):
        validate(request)


def test_worker_dispatch_is_durable_duplicate_safe_and_credentials_not_stored(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    calls = []
    monkeypatch.setattr(
        ExecutionStore, "run", lambda self, req, creds: calls.append(req)
    )
    store = ExecutionStore(tmp_path / "worker")
    assert store.dispatch(request, {"DK_EXECUTION_GITHUB_TOKEN": "never-store-me"})
    assert not store.dispatch(request, {"DK_EXECUTION_GITHUB_TOKEN": "rotated"})
    conflicting = copy.deepcopy(request)
    conflicting["orgId"] = "another-org"
    with pytest.raises(ValueError, match="another request"):
        store.dispatch(conflicting, {})
    with store.connect() as conn:
        assert "never-store-me" not in str(
            conn.execute("SELECT * FROM jobs").fetchall()
        )
    assert store.cancel(store.key(request))["result"]["outcome"] == "cancelled"
    assert store.status(store.key(request), 0)["result"]["runId"] == "shared-1"


def test_worker_recovery_does_not_rerun_paid_work(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    monkeypatch.setattr(ExecutionStore, "run", lambda *_: None)
    first = ExecutionStore(tmp_path / "worker")
    first.dispatch(request, {})
    recovered = ExecutionStore(tmp_path / "worker")
    assert recovered.status(first.key(request), 0)["result"]["outcome"] == "interrupted"
    assert not recovered.dispatch(request, {})


@requires_delegated_execution
def test_arc_http_requires_auth_and_exact_route_identity(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    monkeypatch.setattr(ExecutionStore, "run", lambda *_: None)
    token = "x" * 32
    server = make_server(tmp_path / "http", token, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}/executions/internal-1/1"
    try:
        with pytest.raises(HTTPError) as denied:
            urlopen(base)
        assert denied.value.code == 401
        headers = {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        }
        body = json.dumps({"request": request, "credentials": {}}).encode()
        response = urlopen(Request(base, data=body, headers=headers, method="POST"))
        assert response.status == 202
        assert json.load(response)["runId"] == "shared-1"
        request["internalRunId"] = "other"
        with pytest.raises(HTTPError) as wrong:
            urlopen(
                Request(
                    base,
                    data=json.dumps({"request": request}).encode(),
                    headers=headers,
                    method="POST",
                )
            )
        assert wrong.value.code == 409
        cancelled = json.load(urlopen(Request(base, headers=headers, method="DELETE")))
        assert cancelled["result"]["outcome"] == "cancelled"
    finally:
        server.shutdown()
        server.server_close()


def test_execution_contract_schemas_accept_real_request_and_reject_false_done(
    execution_project,
):
    import jsonschema

    from dkify.execution.contract import identity, request_schema, result_schema

    _, request = execution_project
    jsonschema.validate(request, request_schema())
    result = {
        "schema": "dk.execution.result.v1",
        **identity(request),
        "status": "completed",
        "outcome": "blocked",
        "artifacts": [],
        "tokensIn": None,
        "tokensOut": None,
        "costCents": None,
    }
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(result, result_schema())


def test_execution_v2_accepts_canonical_commands_and_profile_budget(execution_project):
    _, request = execution_project
    request = copy.deepcopy(request)
    request["schema"] = "dk.execution.v2"
    request["command"] = "dk-implement"
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"
    request["budgetCents"] = 250
    assert validate(request) == request
    request["budgetCents"] = 0
    with pytest.raises(ValueError, match="budgetCents"):
        validate(request)


def refinement_project(execution_project, tmp_path):
    """A real bare remote replaces GitHub transport, preserving normal Git semantics."""
    root, request = execution_project
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", str(remote)], check=True, capture_output=True
    )
    git(root, "config", f"url.{remote}.insteadOf", request["repositoryUrl"])
    command = root / ".dk/commands/dk-specify.md"
    command.write_text("Specify the requested feature and record the result.")
    git(root, "add", str(command))
    git(root, "commit", "-m", "enable specification")
    request.update(command="dk.specify", sourceRevision=git(root, "rev-parse", "HEAD"))
    request.pop("taskId")
    request.pop("taskSequence")
    git(root, "push", "origin", "HEAD:refs/heads/main")
    goose = tmp_path / "bin/goose"
    goose.write_text(f"""#!{sys.executable}
import json, sys
from pathlib import Path
path=Path('.dk/specs/001-controlled/spec.md')
path.write_text(path.read_text() + '\\nAcceptance: greeting is verified.\\n')
Path('unrelated.txt').write_text('retain but do not publish')
result=Path(sys.argv[sys.argv.index('--recipe') + 1]).parent / 'result.json'
Path(result).write_text(json.dumps({{"schema":"dk.result.v1","ok":True,"outcome":"done"}}))
""")
    return root, request, remote


def test_refinement_publishes_only_feature_to_create_only_branch(
    execution_project, tmp_path
):
    from dkify.execution.worker import execute

    root, request, remote = refinement_project(execution_project, tmp_path)
    result = execute(request, root)
    assert result["outcome"] == "done"
    branch = "codex/refinement/internal-1-a1"
    assert result["refinementBranch"] == branch
    assert git(remote, "rev-parse", branch) == result["commitSha"]
    assert git(remote, "rev-parse", "main") == request["sourceRevision"]
    assert (
        git(remote, "diff", "--name-only", "main", branch)
        == ".dk/specs/001-controlled/spec.md"
    )
    assert (root / "unrelated.txt").is_file()
    assert Ledger(root).load(request["runId"])["result"]["publication"] == "published"


def test_v2_profile_budget_reaches_agent_invocation(execution_project, tmp_path, monkeypatch):
    from dkify.execution.worker import execute
    from dkify.runtime import invoke

    root, request, _ = refinement_project(execution_project, tmp_path)
    request.update(
        schema="dk.execution.v2",
        command="dk-specify",
        budgetCents=321,
    )
    original = invoke.run_headless

    def capture(*args, **kwargs):
        assert kwargs["budget_usd"] == 3.21
        return original(*args, **kwargs)

    monkeypatch.setattr(invoke, "run_headless", capture)
    assert execute(request, root)["outcome"] == "done"


def test_unknown_profile_model_alias_returns_durable_failed_result(
    execution_project, tmp_path
):
    from dkify.execution.worker import execute

    root, request, _ = refinement_project(execution_project, tmp_path)
    request.update(schema="dk.execution.v2", command="dk-specify", model="not-defined")

    result = execute(request, root)

    assert result["status"] == "failed"
    assert result["outcome"] == "failed"
    assert "unknown model alias" in result["errorMessage"]
    record = Ledger(root).load(request["runId"])
    assert record["outcome"] == "failed"
    assert record["ended_at"]


def test_refinement_cannot_overwrite_existing_branch_and_retains_commit(
    execution_project, tmp_path
):
    from dkify.execution.worker import execute

    root, request, remote = refinement_project(execution_project, tmp_path)
    branch = "codex/refinement/internal-1-a1"
    git(root, "push", "origin", f"HEAD:refs/heads/{branch}")
    result = execute(request, root)
    assert result["outcome"] == "deferred"
    assert result["status"] == "failed"
    assert result["commitSha"] == git(root, "rev-parse", "HEAD")
    assert result["commitSha"] != request["sourceRevision"]
    assert git(remote, "rev-parse", branch) == request["sourceRevision"]
    assert Ledger(root).load(request["runId"])["outcome"] == "deferred"


def test_refinement_without_changed_phase_artifact_is_rejected(
    execution_project, tmp_path
):
    from dkify.execution.worker import execute

    root, request, remote = refinement_project(execution_project, tmp_path)
    goose = tmp_path / "bin/goose"
    goose.write_text(
        goose.read_text().replace(
            "path.write_text(path.read_text() + '\\nAcceptance: greeting is verified.\\n')",
            "pass",
        )
    )
    result = execute(request, root)
    assert result["outcome"] == "rejected"
    assert git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/main"


def test_sigterm_records_cancellation_and_preserves_work(execution_project, tmp_path):
    import signal
    import time

    root, request = execution_project
    goose = tmp_path / "bin/goose"
    goose.write_text(f"""#!{sys.executable}
import time
from pathlib import Path
Path('partial.txt').write_text('partial work retained')
time.sleep(60)
""")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "dkify.execution",
            "run",
            "--request",
            "-",
            "--root",
            str(root),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    process.stdin.write(json.dumps(request))
    process.stdin.close()
    deadline = time.monotonic() + 10
    try:
        while not (root / "partial.txt").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert (root / "partial.txt").exists()
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=10)
        rows = [json.loads(line) for line in process.stdout.read().splitlines()]
        assert rows[-1]["outcome"] == "cancelled", process.stderr.read()
        assert Ledger(root).load(request["runId"])["outcome"] == "cancelled"
        assert (root / "partial.txt").read_text() == "partial work retained"
        assert "[ ] T001" in (root / ".dk/specs/001-controlled/tasks.md").read_text()
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def test_same_run_cannot_execute_again(execution_project):
    from dkify.execution.worker import execute

    root, request = execution_project
    assert execute(request, root)["outcome"] == "done"
    with pytest.raises(ValueError, match="already has execution evidence"):
        execute(request, root)


def test_artifact_limit_cannot_leave_completed_result(execution_project, tmp_path):
    from dkify.execution.worker import execute

    root, request = execution_project
    goose = tmp_path / "bin/goose"
    goose.write_text(
        goose.read_text()
        .replace(
            "Path('greeting.txt').write_text('hello')",
            "Path('greeting.txt').write_text('hello')\nPath('large.txt').write_text('x' * 262145)",
        )
        .replace('"path": "greeting.txt"', '"path": "large.txt"')
    )
    # Keep the gate green; returning work must still fail for an oversized declared artifact.
    result = execute(request, root)
    assert result["outcome"] == "deferred"
    assert result["status"] == "failed"
    assert "artifact" in result["errorMessage"]
    assert Ledger(root).load(request["runId"])["outcome"] == "deferred"
    assert (root / "large.txt").is_file()


def test_request_rejects_unknown_transport_fields(execution_project):
    _, request = execution_project
    request["environment"] = {"TOKEN": "must-not-persist"}
    with pytest.raises(ValueError, match="not permitted"):
        validate(request)


def test_no_terminal_export_precedes_gates_and_final_artifacts(
    execution_project, monkeypatch
):
    from dkify.execution.worker import execute

    root, request = execution_project
    # A real gate failure must not deliver the child's provisional done record.
    path = root / ".dk/gates.yaml"
    path.write_text('gates:\n  - name: reject\n    command: "false"\n')
    git(root, "add", str(path))
    git(root, "commit", "-m", "reject task")
    request["sourceRevision"] = git(root, "rev-parse", "HEAD")
    request["taskSequence"]["source_revision"] = request["sourceRevision"]
    exported = []
    monkeypatch.setattr(
        Ledger, "_export_telemetry", lambda self, run: exported.append(run.to_dict())
    )
    result = execute(request, root)
    assert result["outcome"] == "gate_failed"
    assert result["run"]["outcome"] == "gate_failed"
    assert result["run"]["run_id"] == request["runId"]
    assert result["run"]["source_revision"] == request["sourceRevision"]
    assert [
        run["outcome"] for run in exported if run["run_id"] == request["runId"]
    ] == ["gate_failed"]


@requires_delegated_execution
@pytest.mark.parametrize('command_source', ['legacy', 'wheel'])
def test_arc_protocol_executes_real_pinned_checkout_and_replays_result(
    execution_project, tmp_path, monkeypatch, command_source
):
    import base64
    import time

    root, request = execution_project
    if command_source == 'wheel':
        from dkify.command_bodies import digest
        from dkify.scaffold.init import _find_templates_dir
        wheel_execution_project(root, request)
        monkeypatch.setenv('DK_TRUSTED_COMMANDS_DIGEST', digest(_find_templates_dir()))
    remote = tmp_path / "arc-source.git"
    subprocess.run(
        ["git", "init", "--bare", str(remote)], check=True, capture_output=True
    )
    git(root, "push", str(remote), "HEAD:refs/heads/main")
    # The service intentionally strips ambient Git/control configuration. This
    # fixture supplies only its local transport mapping at the child boundary.
    from dkify.execution import server as server_module

    original_environment = server_module.child_environment

    def fixture_environment(directory, credentials):
        return {
            **original_environment(directory, credentials),
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{remote}.insteadOf",
            "GIT_CONFIG_VALUE_0": request["repositoryUrl"],
        }

    monkeypatch.setattr(server_module, "child_environment", fixture_environment)
    token = "y" * 32
    server = make_server(tmp_path / "arc-worker", token, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/executions/internal-1/1"
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    body = json.dumps({"request": request, "credentials": {}}).encode()
    try:
        assert urlopen(Request(url, data=body, headers=headers)).status == 202
        deadline = time.monotonic() + 20
        events = []
        cursor = 0
        result = None
        while time.monotonic() < deadline:
            response = json.load(
                urlopen(Request(f"{url}?after={cursor}", headers=headers))
            )
            events.extend(response["events"])
            if response["events"]:
                cursor = response["events"][-1]["seq"]
            if response["result"]:
                result = response["result"]
                break
            time.sleep(0.05)
        assert result is not None
        assert result["outcome"] == "done", result
        assert result["run"]["source_revision"] == request["sourceRevision"]
        assert result["run"]["run_id"] == request["runId"]
        returned = {
            row["path"]: base64.b64decode(row["content"]) for row in result["artifacts"]
        }
        assert returned["greeting.txt"] == b"hello"
        assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
        assert urlopen(Request(url, data=body, headers=headers)).status == 200
        replay = json.load(urlopen(Request(f"{url}?after={cursor}", headers=headers)))
        assert replay["events"] == []
        assert replay["result"] == result
    finally:
        server.shutdown()
        server.server_close()


def test_gate_glyph_rows_are_read_by_the_same_parser_as_publication(execution_project):
    """task_sync publishes `⏳` rows (decoration) and omits `⏸` rows (held); the worker's
    identity check must read tasks.md the same way or it rejects a valid sequence."""
    root, request = execution_project
    tasks = root / ".dk/specs/001-controlled/tasks.md"
    tasks.write_text("- [ ] T001 Create `greeting.txt`\n- [ ] ⏳ T002 Polish greeting\n"
                     "- [ ] ⏸ T003 (deferred — hw) Later\n")
    git(root, "add", ".")
    git(root, "commit", "-m", "glyphs")
    revision = git(root, "rev-parse", "HEAD")
    request["sourceRevision"] = request["taskSequence"]["source_revision"] = revision
    for artifact in request["taskSequence"]["artifacts"]:
        artifact["sha256"] = "sha256:" + hashlib.sha256((root / artifact["path"]).read_bytes()).hexdigest()
    request["taskSequence"]["tasks"] = [
        {"id": "T001", "title": "Create greeting", "depends_on": []},
        {"id": "T002", "title": "Polish greeting", "depends_on": []},
    ]
    verify_checkout(request, root)


@pytest.mark.parametrize('tracked', [False, True])
@pytest.mark.parametrize('trusted_digest', [None, '0' * 64])
def test_selected_override_requires_tracking(execution_project, tracked, trusted_digest, monkeypatch):
    """Hosted provenance follows the selected override, not the legacy path. [NOLOG]"""
    monkeypatch.delenv('DK_TRUSTED_COMMANDS_DIGEST', raising=False)
    if trusted_digest is not None:
        monkeypatch.setenv('DK_TRUSTED_COMMANDS_DIGEST', trusted_digest)
    root, request = execution_project
    path = root / '.dk/overrides/commands/dk-implement.md'
    path.parent.mkdir(parents=True)
    path.write_text('selected override')
    if tracked:
        git(root, 'add', str(path))
        git(root, 'commit', '-m', 'override')
        request['sourceRevision'] = git(root, 'rev-parse', 'HEAD')
        request['taskSequence']['source_revision'] = request['sourceRevision']
        verify_checkout(request, root)
    else:
        with pytest.raises(ValueError, match='tracked'):
            verify_checkout(request, root)


@pytest.mark.parametrize('source', ['legacy', 'override'])
@pytest.mark.parametrize('linked_parent', [False, True])
def test_hosted_rejects_link_before_reading_body(execution_project, tmp_path, monkeypatch, source, linked_parent):
    from pathlib import Path
    root, request = execution_project
    relative = '.dk/overrides/commands/dk-implement.md' if source == 'override' else '.dk/commands/dk-implement.md'
    selected = root / relative
    selected.parent.mkdir(parents=True, exist_ok=True)
    if selected.exists():
        selected.unlink()
    target = tmp_path / 'outside-instructions.md'
    target.write_text('outside sentinel')
    if linked_parent:
        selected.parent.rmdir()
        target_dir = tmp_path / 'outside-commands'
        target_dir.mkdir()
        target = target_dir / selected.name
        target.write_text('outside sentinel')
        selected.parent.symlink_to(target_dir)
        git(root, 'add', '-A')
    else:
        selected.symlink_to(target)
        git(root, 'add', str(selected))
    git(root, 'commit', '-m', 'linked body')
    request['sourceRevision'] = git(root, 'rev-parse', 'HEAD')
    request['taskSequence']['source_revision'] = request['sourceRevision']
    original = Path.read_bytes
    reads = []
    def guarded_read(path):
        if path == selected or path == target:
            reads.append(path)
            raise AssertionError('unsafe body was read before validation')
        return original(path)
    monkeypatch.setattr(Path, 'read_bytes', guarded_read)
    with pytest.raises(ValueError, match='tracked'):
        verify_checkout(request, root)
    assert reads == []


def wheel_execution_project(root, request):
    """Switch the controlled fixture to the installed command source. [NOLOG]"""
    git(root, 'rm', '.dk/commands/dk-implement.md')
    git(root, 'commit', '-m', 'Use wheel commands')
    request['sourceRevision'] = git(root, 'rev-parse', 'HEAD')
    request['taskSequence']['source_revision'] = request['sourceRevision']


@pytest.mark.parametrize('trust', ['matching', 'mismatch', 'missing'])
def test_wheel_body_runs_only_with_matching_digest(execution_project, monkeypatch, trust):
    from dkify.command_bodies import digest
    from dkify.scaffold.init import _find_templates_dir
    root, request = execution_project
    wheel_execution_project(root, request)
    monkeypatch.delenv('DK_TRUSTED_COMMANDS_DIGEST', raising=False)
    if trust != 'missing':
        monkeypatch.setenv('DK_TRUSTED_COMMANDS_DIGEST', digest(_find_templates_dir()) if trust == 'matching' else '0' * 64)
    if trust == 'matching':
        verify_checkout(request, root)
    else:
        with pytest.raises(ValueError, match='commands digest mismatch' if trust == 'mismatch' else 'DK_TRUSTED_COMMANDS_DIGEST'):
            verify_checkout(request, root)


def test_credentials_cannot_override_image_trust(tmp_path, monkeypatch, execution_project):
    from dkify.execution.resources import child_environment
    monkeypatch.setenv('DK_TRUSTED_COMMANDS_DIGEST', 'a' * 64)
    monkeypatch.setenv('DK_EXECUTION_RUNNER_PIN', 'image-pin')
    for key in ['DK_TRUSTED_COMMANDS_DIGEST', 'DK_EXECUTION_RUNNER_PIN']:
        with pytest.raises(ValueError, match='trust'):
            child_environment(tmp_path, {key: 'request-controlled'})
        store = ExecutionStore(tmp_path / key)
        with pytest.raises(ValueError, match='credentials'):
            store.dispatch(execution_project[1], {key: 'request-controlled'})
    env = child_environment(tmp_path, {})
    assert env['DK_TRUSTED_COMMANDS_DIGEST'] == 'a' * 64


def test_image_digest_file_wins_and_is_projected(tmp_path, monkeypatch):
    from dkify.execution import resources
    image_digest = tmp_path / 'commands-digest.txt'
    image_digest.write_text('a' * 64 + '\n')
    monkeypatch.setattr(resources, 'COMMANDS_DIGEST_FILE', image_digest)
    monkeypatch.setenv('DK_TRUSTED_COMMANDS_DIGEST', 'b' * 64)
    assert resources.child_environment(tmp_path, {})['DK_TRUSTED_COMMANDS_DIGEST'] == 'a' * 64


@pytest.mark.parametrize('trust', ['matching', 'mismatch', 'missing'])
def test_server_projects_image_trust_to_real_worker(execution_project, tmp_path, monkeypatch, trust):
    """Run real worker/agent children through server env without a Linux guard. [NOLOG]"""
    from dkify.execution import server, resources
    from dkify.command_bodies import digest
    from dkify.scaffold.init import _find_templates_dir
    root, request = execution_project
    wheel_execution_project(root, request)
    image_file = tmp_path / 'image-digest.txt'
    monkeypatch.setattr(resources, 'COMMANDS_DIGEST_FILE', image_file)
    monkeypatch.delenv('DK_TRUSTED_COMMANDS_DIGEST', raising=False)
    if trust != 'missing':
        image_file.write_text(digest(_find_templates_dir()) if trust == 'matching' else '0' * 64)
    store = ExecutionStore(tmp_path / 'server')
    key = store.key(request)
    with store.connect() as conn:
        conn.execute('INSERT INTO jobs (key,digest,request,state) VALUES (?,?,?,?)',
                     (key, 'fixture', json.dumps(request), 'queued'))
    popen = subprocess.Popen
    environments = []

    def controlled_child(argv, **kwargs):
        # Placement/ownership is Linux-only. Replace only that boundary; keep
        # the server environment, real worker admission and fake Goose process.
        environments.append(kwargs['env'].copy())
        if 'prepare' in argv:
            command = [sys.executable, '-c', 'pass']
        else:
            command = [sys.executable, '-m', 'dkify.execution', 'run', '--request',
                       argv[argv.index('--request') + 1], '--root', str(root)]
        return popen(command, **kwargs)

    monkeypatch.setattr(server.subprocess, 'Popen', controlled_child)
    store.run(request, {})
    result = store.status(key, 0)['result']
    if trust == 'matching':
        assert result['outcome'] == 'done', result
        assert result['gates'] == [{'name': 'greeting', 'exitCode': 0}]
        assert all(env['DK_TRUSTED_COMMANDS_DIGEST'] == image_file.read_text() for env in environments)
    else:
        assert result['outcome'] == 'failed'
        assert ('DK_TRUSTED_COMMANDS_DIGEST' if trust == 'missing' else 'commands digest mismatch') in result['errorMessage']
        assert not (root / 'greeting.txt').exists()


def test_installed_acceptance_wheel_trust_extension(tmp_path, monkeypatch):
    """Exercise acceptance assertions locally; controller repeats on the exact wheel. [NOLOG]"""
    import runpy
    import socket
    from pathlib import Path
    from dkify.execution.worker import execute

    def denied(*args, **kwargs):
        pytest.fail('Wheel trust acceptance attempted network access')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket.socket, 'connect_ex', denied)
    monkeypatch.setattr(socket, 'create_connection', denied)
    script = Path(__file__).resolve().parents[1] / 'scripts/verify-installed-standalone.py'
    namespace = runpy.run_path(str(script))
    result = namespace['verify_wheel_commands'](tmp_path, monkeypatch, sys.modules[__name__], execute)
    assert set(result) == {'matching', 'mismatch', 'missing'}


@pytest.mark.parametrize("version", [1, 2])
def test_hosted_run_is_byte_identical_under_the_new_run_fields(tmp_path, version):
    """FR-016, the fourth surface of the byte-identity test in tests/test_run_sync.py: the
    worker's hosted `run`, built the way `execute` builds it — `retained_run` over the
    stored record, saved, reloaded, projected for the request's wire version."""
    from dkify.execution.worker import retained_run
    from dkify.run_sync import canonical_bytes, project_sync_run
    from tests.test_run_sync import v3_record_pair

    def hosted(record, root):
        ledger = Ledger(root)
        ledger.save(retained_run(record), export=False)
        return project_sync_run(ledger.load(record["run_id"]), remote_hash=None, version=version)

    full, stripped = v3_record_pair()
    assert canonical_bytes(hosted(full, tmp_path / "full")) == canonical_bytes(
        hosted(stripped, tmp_path / "stripped"))
