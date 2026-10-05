"""Real process execution: pinned source, refinement, gates, ledger, artifacts. [NOLOG]"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.metadata
import math
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import fields
from datetime import datetime
from pathlib import Path

from dkify import attribution
from dkify.commands import canonical_name
from dkify.execution.contract import identity, validate
from dkify.ledger import Ledger, Run, utc_now
from dkify.ledger.schema import GateResult, TokenUsage, output_tokens
from dkify.pipeline import gates
from dkify.pipeline.refinement import artifact_evidence, certify_refinement, feature_dir


def git(root: Path, *arguments: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError("Git operation failed: " + arguments[0])
    return proc.stdout.strip()


def retained_run(record: dict) -> Run:
    """Rehydrate trusted SQLite evidence without losing usage or lineage on cancellation."""
    values = {
        field.name: record[field.name] for field in fields(Run) if field.name in record
    }
    for key in ("started_at", "ended_at"):
        if values.get(key):
            values[key] = datetime.fromisoformat(values[key])
    values["tokens"] = TokenUsage(**values.get("tokens", {}))
    values["gates"] = [GateResult(**gate) for gate in values.get("gates", [])]
    return Run(**values)


def prepare(request: dict, root: Path) -> None:
    """Clone a single pinned repository; credentials are environment-only, never argv."""
    validate(request)
    root = root.resolve()
    if root.exists():
        raise ValueError(
            "Checkout destination already exists; refusing to overwrite work"
        )
    root.parent.mkdir(parents=True, exist_ok=True)
    root.mkdir(mode=0o700)
    git(root, "init")
    git(root, "remote", "add", "origin", request["repositoryUrl"])
    helper = root.parent / (root.name + "-askpass")
    helper.write_text(
        '#!/bin/sh\ncase "$1" in *Username*) printf "%s" x-access-token;; *) printf "%s" "$DK_EXECUTION_GITHUB_TOKEN";; esac\n'
    )
    helper.chmod(0o700)
    env = {**os.environ, "GIT_ASKPASS": str(helper), "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "fetch",
                "--depth=1",
                "origin",
                request["sourceRevision"],
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode:
            raise RuntimeError(
                "Pinned repository fetch failed; check repository access and source revision"
            )
    finally:
        helper.unlink(missing_ok=True)
    git(root, "checkout", "--detach", request["sourceRevision"])
    # D302: a detached checkout needs its own committer identity, read from the source.
    _name, _email = attribution.name_email(root)
    git(root, "config", "user.name", _name)
    git(root, "config", "user.email", _email)


def publish_refinement(root: Path, request: dict, run: Run) -> None:
    """Publish only verified refinement artifacts to a create-only isolated branch."""
    if run.outcome != "done":
        return
    from dkify.pipeline import gitops

    changed = gitops.changed_files(root, request["sourceRevision"])
    candidates = {
        Path(path).parts[2]
        for path in changed
        if len(Path(path).parts) >= 4 and Path(path).parts[:2] == (".dk", "specs")
    }
    feature = request.get("feature")
    if feature is None and len(candidates) == 1:
        feature = next(iter(candidates))
    if not feature:
        raise ValueError("Refinement did not produce one identifiable feature")
    directory = feature_dir(root, feature)
    if not directory.is_relative_to(root):
        raise ValueError("Refinement feature is outside checkout")
    required = {
        "dk-specify": "spec.md",
        "dk-clarify": "spec.md",
        "dk-plan": "plan.md",
        "dk-tasks": "tasks.md",
    }[canonical_name(request["command"])]
    path = directory / required
    if (
        not path.resolve().is_relative_to(directory)
        or not path.is_file()
        or not path.read_text().strip()
    ):
        raise ValueError("Refinement did not produce its required artifact")
    if canonical_name(request["command"]) == "dk-clarify":
        has_section = re.search(
            r"^#{1,6}\s+Clarifications\b",
            (directory / "spec.md").read_text(),
            re.MULTILINE | re.IGNORECASE,
        )
        if not has_section and not (directory / "clarify.md").is_file():
            raise ValueError("Clarification phase did not record explicit decisions")
    if canonical_name(request["command"]) == "dk-tasks":
        clarify = (
            None
            if re.search(
                r"^#{1,6}\s+Clarifications\b",
                (directory / "spec.md").read_text(),
                re.MULTILINE | re.IGNORECASE,
            )
            else (directory / "clarify.md").relative_to(root).as_posix()
        )
        artifact_evidence(root, feature, clarify)
    allowed = [
        path for path in changed if (root / path).resolve().is_relative_to(directory)
    ]
    if not allowed or required not in {Path(path).name for path in allowed}:
        raise ValueError("Refinement produced no changed feature artifact")
    committed = git(
        root, "diff", "--name-only", request["sourceRevision"], "HEAD"
    ).splitlines()
    if any(not (root / path).resolve().is_relative_to(directory) for path in committed):
        raise ValueError(
            "Refinement committed changes outside its feature; refusing publication"
        )
    # --only excludes unrelated files the agent may have staged. Never sweep git add .
    git(root, "add", "--", *allowed)
    if git(root, "diff", "--cached", "--name-only", "--", *allowed):
        message = (
            f"{request['command']}: refine {feature}\n\n"
            f"Run-Id: {request['runId']}\n\n" + attribution.trailer(root)
        )
        git(
            root,
            "commit",
            "--only",
            f"--author={attribution.identity(root)}",
            "-m",
            message,
            "--",
            *allowed,
        )
    run.commit_sha = git(root, "rev-parse", "HEAD")
    run.feature = feature
    run.files_touched = allowed
    branch = f"codex/refinement/{re.sub(r'[^A-Za-z0-9_-]', '-', request['internalRunId'])}-a{request['attempt']}"
    with tempfile.TemporaryDirectory(prefix="dkify-git-") as temporary:
        helper = Path(temporary) / "askpass"
        helper.write_text(
            '#!/bin/sh\ncase "$1" in *Username*) printf "%s" x-access-token;; *) printf "%s" "$DK_EXECUTION_GITHUB_TOKEN";; esac\n'
        )
        helper.chmod(0o700)
        # Empty expected old SHA means create-only: an existing branch cannot be overwritten.
        try:
            proc = subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "push",
                    f"--force-with-lease=refs/heads/{branch}:",
                    "origin",
                    f"{run.commit_sha}:refs/heads/{branch}",
                ],
                env={
                    **os.environ,
                    "GIT_ASKPASS": str(helper),
                    "GIT_TERMINAL_PROMPT": "0",
                },
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            published = proc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            published = False
    run.result = {
        **run.result,
        "refinement_branch": branch,
        "publication": "published" if published else "unconfirmed",
    }
    if not published:
        run.outcome = "deferred"
        run.error = "Refinement commit retained; isolated branch publication was not acknowledged"
    Ledger(root).save(run, export=False)


def verify_checkout(request: dict, root: Path) -> list[gates.GateSpec]:
    from dkify.pin import require

    require(root)
    validate(request)
    if git(root, "rev-parse", "HEAD") != request["sourceRevision"]:
        raise ValueError("Checkout does not match sourceRevision")
    if git(root, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Pinned checkout has modified tracked files")
    if importlib.metadata.version("dkify") != request["runner"]["version"]:
        raise ValueError("Installed dkify version does not match pinned runner version")
    pin_file = Path("/opt/dkify/runner-pin")
    actual_pin = (
        pin_file.read_text().strip()
        if pin_file.is_file()
        else os.environ.get("DK_EXECUTION_RUNNER_PIN")
    )
    if actual_pin != request["runner"]["pin"]:
        raise ValueError(
            "Runner image/build pin does not match trusted worker configuration"
        )
    if git(root, "config", "--get", "remote.origin.url") != request["repositoryUrl"]:
        raise ValueError("Checkout repository does not match request")
    from dkify.command_bodies import select
    selected_body = select(root, request['command'])
    paths = [root / '.dk/gates.yaml']
    if selected_body.source == 'wheel':
        from dkify.command_bodies import digest
        from dkify.execution.resources import trusted_commands_digest
        trusted = trusted_commands_digest()
        if not trusted:
            raise ValueError('Missing DK_TRUSTED_COMMANDS_DIGEST in trusted worker configuration')
        if digest(selected_body.path.parent.parent) != trusted:
            raise ValueError('Installed commands digest mismatch')
    else:
        # Both explicit overrides and pre-migration legacy bodies are checkout bytes.
        paths.append(selected_body.path)
    for selected_path in paths:
        relative = str(selected_path.relative_to(root))
        path = (root / relative).resolve()
        if path.exists() and (
            any(parent.is_symlink() for parent in (selected_path, *selected_path.parents) if parent != root and parent.is_relative_to(root))
            or not path.is_relative_to(root)
            or git(root, "ls-files", "--", relative) != relative
        ):
            raise ValueError(
                "Execution command and gate definitions must be tracked inside the pinned checkout"
            )
    selected = gates.load_gates(root)
    if request["gateSelection"] != "all":
        names = set(request["gateSelection"])
        if names - {g.name for g in selected}:
            raise ValueError("Selected gate does not exist at the pinned revision")
        selected = [g for g in selected if g.name in names]
    if canonical_name(request["command"]) != "dk-implement":
        if canonical_name(request["command"]) != "dk-specify":
            if not request.get("feature"):
                raise ValueError(
                    "Refinement after specify requires an explicit feature"
                )
            directory = feature_dir(root, request["feature"])
            if (
                not directory.is_relative_to(root)
                or not (directory / "spec.md").is_file()
            ):
                raise ValueError("Refinement requires the prior specification")
            if canonical_name(request["command"]) in ("dk-plan", "dk-tasks"):
                if (
                    not re.search(
                        r"^#{1,6}\s+Clarifications\b",
                        (directory / "spec.md").read_text(),
                        re.MULTILINE | re.IGNORECASE,
                    )
                    and not (directory / "clarify.md").is_file()
                ):
                    raise ValueError(
                        "Refinement requires prior clarification decisions"
                    )
            if (
                canonical_name(request["command"]) == "dk-tasks"
                and not (directory / "plan.md").is_file()
            ):
                raise ValueError("Task generation requires a prior plan")
        return selected
    if not selected:
        raise ValueError(
            "Hosted task execution requires at least one verification gate"
        )
    feature = request["feature"]
    directory = feature_dir(root, feature)
    if not directory.is_relative_to(root):
        raise ValueError("Feature directory is outside the pinned checkout")
    artifacts = {a["kind"]: a for a in request["taskSequence"]["artifacts"]}
    expected = {"specify": "spec.md", "plan": "plan.md", "tasks": "tasks.md"}
    for kind, artifact in artifacts.items():
        path = (root / artifact["path"]).resolve()
        if not path.is_relative_to(directory) or not path.is_file():
            raise ValueError("Published artifact is outside this feature or absent")
        if kind in expected and path != directory / expected[kind]:
            raise ValueError(f"{kind} must bind its canonical feature artifact")
        if (
            git(root, "ls-files", "--", path.relative_to(root).as_posix())
            != path.relative_to(root).as_posix()
        ):
            raise ValueError("Published artifact is not tracked at the pinned revision")
        if (
            "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            != artifact["sha256"]
        ):
            raise ValueError(f"Published {kind} hash does not match source revision")
    clarify = artifacts["clarify"]["path"]
    # A same-file clarification must contain explicit accepted clarification evidence.
    evidence_path = (
        None if (root / clarify).resolve() == directory / "spec.md" else clarify
    )
    artifact_evidence(root, feature, evidence_path)
    text = (directory / "tasks.md").read_text()
    from dkify.graph.build import parse_tasks

    nodes, edges, diagnostics = parse_tasks(text, feature=feature)
    if any(d.level == "error" for d in diagnostics):
        raise ValueError("Canonical tasks contain invalid dependency declarations")
    declared = {n.attrs["task_id"]: set() for n in nodes if n.type == "task"}
    for edge in edges:
        if edge.type == "depends-on":
            declared[edge.frm.rsplit("/", 1)[-1]].add(edge.to.rsplit("/", 1)[-1])
    from dkify.graph.fingerprint import parse_rows
    # Held rows (⏸/⛔) are not published by task_sync; ⏳/✅ are decoration.
    states = {row.task_id: row.done for row in parse_rows(text) if not row.held}
    published = request["taskSequence"]["tasks"]
    if {task["id"] for task in published} != set(states):
        raise ValueError(
            "Published task identifiers do not match the canonical tasks artifact"
        )
    if any(set(task["depends_on"]) != declared[task["id"]] for task in published):
        raise ValueError(
            "Published task dependencies do not match the canonical tasks artifact"
        )
    target = next(task for task in published if task["id"] == request["taskId"])
    if any(not states[tid] for tid in target["depends_on"]):
        raise ValueError("Task dependencies are not completed at the pinned revision")
    # Publication is an explicit adoption of hash-verified source, never a tasks-only bypass.
    certify_refinement(root, feature, clarify_evidence=evidence_path, adopted=True)
    return selected


def artifacts(root: Path, request: dict, record: dict) -> list[dict]:
    """Keep committed and uncommitted work addressable; hosted providers persist the checkout."""
    destination = (
        root / ".dk" / "execution" / request["internalRunId"] / str(request["attempt"])
    )
    destination.mkdir(parents=True, exist_ok=True)
    # No raw transcripts, credential-bearing environment, or agent stdout cross the wire.
    paths = {
        "run.json": json.dumps(
            {
                "run_id": record.get("run_id"),
                "outcome": record.get("outcome"),
                "commit_sha": record.get("commit_sha"),
                "files_touched": record.get("files_touched", []),
            }
        ),
        "worktree.patch": git(root, "diff", "--binary", request["sourceRevision"]),
    }
    for name, content in paths.items():
        (destination / name).write_text(content)
    selected = list(destination / name for name in paths)
    for relative in record.get("files_touched") or []:
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Declared execution artifact is outside its checkout")
        if not path.is_file():
            if record.get("outcome") != "done":
                continue  # A rejected or failed gate may have rolled back this file.
            raise ValueError("Declared execution artifact is absent from its checkout")
        if path not in selected:
            selected.append(path)
    if len(selected) > 100:
        raise ValueError("Execution returns at most 100 artifacts; workspace retained")
    output = []
    total = 0
    for path in selected:
        # Results remain below the 1 MiB wire limit even after base64 encoding.
        if path.stat().st_size > 262_144:
            raise ValueError("Execution artifact exceeds 256 KiB; workspace retained")
        content = path.read_bytes()
        total += len(content)
        if total > 524_288:
            raise ValueError("Execution artifacts exceed 512 KiB; workspace retained")
        output.append(
            {
                "path": path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(content).hexdigest(),
                "encoding": "base64",
                "byteLength": len(content),
                "content": base64.b64encode(content).decode("ascii"),
            }
        )
    return output


def execute(request: dict, root: Path, emit=lambda *_: None) -> dict:
    root = root.resolve()
    validate(request)
    context = {
        "repository_id": request["repositoryId"],
        "source_revision": request["sourceRevision"],
        "workspace_id": request.get("workspaceId"),
        "agent_session_id": request.get("agentSessionId"),
        "attempt": request["attempt"],
        "parent_run_id": request.get("parentRunId"),
        "kind": request.get(
            "kind",
            "task" if canonical_name(request["command"]) == "dk-implement" else "command",
        ),
        "execution": identity(request),
    }
    result = {
        "schema": (
            "dk.execution.result.v2"
            if request["schema"] == "dk.execution.v2"
            else "dk.execution.result.v1"
        ),
        **identity(request),
        "status": "failed",
        "outcome": "failed",
        "tokensIn": None,
        "tokensOut": None,
        "costCents": None,
        "artifacts": [],
    }
    ledger = Ledger(root)
    existing = ledger.load(request["runId"])
    if existing:
        raise ValueError(
            "This runId already has execution evidence; create a new attempt/runId instead of replaying"
        )
    try:
        selected = verify_checkout(request, root)
        emit(
            "stage", {"stage": "verified", "sourceRevision": request["sourceRevision"]}
        )
        from dkify.runtime.invoke import run_headless

        # Only selected existing gate declarations reach the engine, never caller shell bodies.
        if canonical_name(request["command"]) == "dk-implement":
            from dkify.pipeline.implement import implement_task

            outcome = implement_task(
                root,
                agent=request["agent"],
                feature=request["feature"],
                task_id=request["taskId"],
                model=request.get("model"),
                budget_usd=(
                    request["budgetCents"] / 100
                    if request.get("budgetCents") is not None
                    else None
                ),
                run_id=request["runId"],
                gate_specs=selected,
                run_context=context,
                finalize_export=False,
            )
            record = ledger.load(outcome.run_id) or {}
        else:
            completed = run_headless(
                request["agent"],
                canonical_name(request["command"]),
                project_root=root,
                arguments=request.get("arguments") or request.get("feature") or "",
                model=request.get("model"),
                budget_usd=(
                    request["budgetCents"] / 100
                    if request.get("budgetCents") is not None
                    else None
                ),
                run_id=request["runId"],
                run_context=context,
                finalize_export=False,
            )
            try:
                publish_refinement(root, request, completed.run)
            except (ValueError, RuntimeError, OSError):
                completed.run.outcome = "rejected"
                completed.run.error = (
                    "Refinement output or publication failed validation; work retained"
                )
                ledger.save(completed.run, export=False)
            record = completed.run.to_dict()
        result["outcome"] = record.get("outcome", "no_result")
        result["status"] = "completed" if result["outcome"] == "done" else "failed"
        result["commitSha"] = record.get("commit_sha")
        if record.get("feature"):
            result["feature"] = record["feature"]
        if (record.get("result") or {}).get("refinement_branch"):
            result["refinementBranch"] = record["result"]["refinement_branch"]
        result["tokensIn"] = (record.get("tokens") or {}).get("prompt")
        result["tokensOut"] = output_tokens(record.get("tokens") or {})
        cost = record.get("cost_actual_usd")
        result["costCents"] = None if cost is None else math.floor(cost * 100 + 0.5)
        result["artifacts"] = artifacts(root, request, record)
        # Gate summaries do not include output, which can contain credentials.
        result["gates"] = [
            {"name": g["name"], "exitCode": g["exit_code"]}
            for g in record.get("gates", [])
        ]
    except KeyboardInterrupt:
        # SIGTERM and interactive cancellation close the authoritative record. The
        # surrounding provider terminates the whole process group, retaining disk.
        record = ledger.load(request["runId"])
        run = (
            retained_run(record)
            if record
            else Run(
                run_id=request["runId"],
                command=request["command"],
                agent=request["agent"],
                feature=request.get("feature"),
                task_id=request.get("taskId"),
                started_at=utc_now(),
            )
        )
        from dkify.runtime.invoke import apply_run_context

        apply_run_context(run, context)
        run.outcome = "cancelled"
        run.ended_at = utc_now()
        ledger.save(run, export=False)
        result.update(
            status="aborted",
            outcome="cancelled",
            artifacts=artifacts(root, request, run.to_dict()),
        )
    except (ValueError, LookupError, RuntimeError, OSError) as exc:
        # Exceptions from the trusted boundary are diagnostic; never forward agent stderr.
        result["errorMessage"] = (
            str(exc)
            if isinstance(exc, (ValueError, LookupError))
            else "Execution failed; inspect the retained workspace and local ledger"
        )
        existing = ledger.load(request["runId"])
        run = (
            retained_run(existing)
            if existing
            else Run(
                run_id=request["runId"],
                command=request["command"],
                agent=request["agent"],
                feature=request.get("feature"),
                task_id=request.get("taskId"),
                started_at=utc_now(),
            )
        )
        from dkify.runtime.invoke import apply_run_context

        apply_run_context(run, context)
        run.outcome = (
            "deferred"
            if run.outcome == "done"
            else (run.outcome if run.ended_at else "failed")
        )
        run.error = result["errorMessage"]
        run.ended_at = utc_now()
        ledger.save(run, export=False)
        result.update(status="failed", outcome=run.outcome, artifacts=[])
    from dkify.run_sync import project_sync_run

    final_record = ledger.load(request["runId"])
    if not final_record:
        raise RuntimeError("Execution has no authoritative terminal record")
    from dkify.telemetry.remote import repo_remote, remote_hash

    # Compose gates, review, publication and artifact delivery before any terminal
    # telemetry leaves this worker. Earlier local writes are durable but provisional.
    final_run = retained_run(final_record)
    final_run.ended_at = utc_now()
    ledger.save(final_run)
    # Build the projection FOR the wire version this request arrived on, so it is
    # validated against the schema it will actually be sent under. This used to build
    # v1, let project_sync_run validate it against the v1 schema, and then overwrite
    # `schema` and re-dash `command` — so the command round-tripped dashed -> dotted ->
    # dashed and the object that left was never validated at all, `dk.run.v2` having
    # been referenced by two schemas and defined by none. See issue #181.
    result["run"] = project_sync_run(
        ledger.load(request["runId"]),
        remote_hash=remote_hash(repo_remote(root) or ""),
        version=2 if request["schema"] == "dk.execution.v2" else 1,
    )
    emit("verdict", {"outcome": result["outcome"]})
    return result


def run_stdio(request: dict, root: Path) -> int:
    seq = 0
    output = sys.stdout
    lock = threading.Lock()
    # DK_EVENTS_URL / DK_RESULT_URL (#403): the same rows also go to DK-OS ingest. With
    # neither set this is None and nothing below changes.
    from dkify.execution.poster import IngestPoster

    poster = IngestPoster.from_env(os.environ)
    if poster:
        poster.start()

    def emit(kind, payload):
        nonlocal seq
        with lock:
            seq += 1
            row = {
                "schema": (
                    "dk.execution.event.v2"
                    if request["schema"] == "dk.execution.v2"
                    else "dk.execution.event.v1"
                ),
                **identity(request),
                "seq": seq,
                "eventId": f"{request['attempt']}:{seq}",
                "eventType": kind,
                "timestamp": utc_now().isoformat(),
                "payload": payload,
            }
            print(json.dumps(row), file=output, flush=True)
            if poster:
                poster.submit(row)

    stopped = threading.Event()

    def keep_alive():
        while not stopped.wait(5):
            emit("heartbeat", {"state": "running"})

    heartbeat = threading.Thread(target=keep_alive, daemon=True)

    def cancel(_signum, _frame):
        raise KeyboardInterrupt

    previous_signal = signal.signal(signal.SIGTERM, cancel)

    # Existing runtime diagnostics stay private; machine stdout is typed events only.
    from contextlib import nullcontext

    try:
        from dkify.fleet_session import session_for_request

        session = session_for_request(root, request)
    except ImportError:
        session = nullcontext(
            None
        )  # Compatible with offline source installations before fleet integration.
    # Delivery (#403) runs after execute() but must stay under the worker's signal
    # handling: a sandbox cancel during the drain stops further event batches, still
    # posts the result within a short bound, and then exits 128+N.
    received: list[int] = []

    def deliver_mode() -> None:
        def interrupted(signum, _frame):
            received.append(signum)
            poster.interrupt()

        previous.setdefault(signal.SIGHUP, signal.signal(signal.SIGHUP, interrupted))
        signal.signal(signal.SIGTERM, interrupted)

    previous = {signal.SIGTERM: previous_signal}
    try:
        try:
            with contextlib.redirect_stdout(sys.stderr), session as fleet_session:
                heartbeat.start()
                result = execute(request, root, emit)
                if fleet_session:
                    fleet_session.finish(
                        "completed"
                        if result["outcome"] == "done"
                        else "cancelled"
                        if result["outcome"] == "cancelled"
                        else "failed"
                    )
        finally:
            if poster:
                deliver_mode()
            else:
                signal.signal(signal.SIGTERM, previous_signal)
            stopped.set()
            if heartbeat.is_alive():
                heartbeat.join()
        if poster:
            # Events first: DK-OS takes no events once the result has made the run
            # final. A delivery failure is recorded, never turned into a different
            # outcome. Only v2 carries the field; v1 is frozen, so there it is reported
            # on stderr alone.
            #
            # `deliveryError` stays OUT of the posted body: DK-OS pins
            # dk.execution.result.v2 strictly (additionalProperties: false), so a result
            # carrying it would be refused exactly when delivery had already failed. It
            # is recorded on stdout's copy and on stderr only, until a receiver's
            # capabilities advertise support for the field.
            events_failure = poster.close()
            result_failure = poster.post_result(result)
            failure = "; ".join(f for f in (events_failure, result_failure) if f)
            if failure and result["schema"] == "dk.execution.result.v2":
                result["deliveryError"] = failure
    except BaseException as exc:
        # No result reached stdout, but DK-OS must still hear one rather than wait
        # out the attempt: a crash ends with a failed result, not silence.
        if poster and not poster.result_posted:
            poster.close()
            poster.post_result(_crash_result(request, exc))
        raise
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    if received:
        print(json.dumps(result), file=output, flush=True)
        return 128 + received[0]
    print(json.dumps(result), file=output, flush=True)
    return 0 if result["outcome"] == "done" else 1


def _crash_result(request: dict, exc: BaseException) -> dict:
    cancelled = isinstance(exc, KeyboardInterrupt)
    return {
        "schema": (
            "dk.execution.result.v2"
            if request["schema"] == "dk.execution.v2"
            else "dk.execution.result.v1"
        ),
        **identity(request),
        "status": "aborted" if cancelled else "failed",
        "outcome": "cancelled" if cancelled else "failed",
        "artifacts": [],
        "tokensIn": None,
        "tokensOut": None,
        "costCents": None,
        "errorMessage": (
            "Execution was interrupted before producing a result"
            if cancelled
            else "Execution failed before producing a result; inspect worker logs"
        ),
    }
