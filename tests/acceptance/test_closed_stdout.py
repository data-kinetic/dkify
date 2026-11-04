"""A reader that left is not a dkify bug.

`dkify plugin add … | head -1` printed a traceback, exited 120 and left a BrokenPipeError incident in
the feedback store, and so did every other command. A command whose stdout or stderr is a pipe nobody
reads any more now stops the way `cat` and `git` do: it says nothing further, records nothing, and
dies of SIGPIPE (status 141 in a shell).

In all but the last test the pipe's reader is gone before dkify starts, so the first flush meets
EPIPE every time. No test here depends on when `head` happens to exit.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys

import pytest

from conftest import dkify_argv

#: Each prints to stdout in a fresh project. The global --json is one of the two ways out of emit.
COMMANDS = [("--version",), ("--help",), ("tasks",), ("tasks", "--json"), ("config",), ("config", "--json"),
            ("config", "get", "agents"), ("report", "log"), ("report", "log", "--json"), ("plugin", "list"),
            ("plugin", "list", "--json"), ("plugin", "add", "nope"), ("doctor",), ("feature", "show"),
            ("sync", "--check"), ("tag", "list"), ("feedback", "list"), ("check",)]


@pytest.fixture
def project(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo, agents="claude")
    dk.ok("feature", "new", "demo", "--no-branch", cwd=repo)
    (repo / ".dk" / "specs" / "001-demo" / "tasks.md").write_text(
        "# Tasks\n\n" + "".join(f"- [ ] T{i:04d} row {i} of a long list `gen/{i}.txt`\n" for i in range(1, 3001)))
    return repo


def unread(dk, *argv: str, cwd, closed: str = "stdout", stdin: str | None = None) -> subprocess.CompletedProcess:
    """Run dkify with `closed` (stdout or stderr) a pipe whose reader has left; the other stream is captured."""
    read, write = os.pipe()
    os.close(read)
    other = "stderr" if closed == "stdout" else "stdout"
    try:
        return subprocess.run([*dkify_argv(), *argv], cwd=cwd, env=dk.env, input=stdin, text=True, timeout=60,
                              **{closed: write, other: subprocess.PIPE})
    finally:
        os.close(write)


#: dkify's own timing telemetry: `hooks.py` records it when a hook runs past HOOK_BUDGET_MS, and `nudge.py` leaves it out
#: of the incidents it reports for the same reason. A slow host is not a reader that left, so this suite ignores it too,
#: by kind and by nothing else: a hook that hit EPIPE records a different kind and still fails here.
TELEMETRY = {"hook_slow"}


def incidents(dk, repo) -> list[str]:
    """What dkify recorded about itself, minus its telemetry: the feedback store's records (`<fp>.json`),
    `occurrences.jsonl` when it holds an occurrence of another kind, and `incident` events in the project."""
    found: list[str] = []
    root = dk.home / "feedback"
    for path in sorted(root.glob("*")) if root.is_dir() else []:
        try:
            if path.name == "occurrences.jsonl":
                rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
                if all(row.get("kind") in TELEMETRY for row in rows):
                    continue
            elif path.suffix == ".json" and json.loads(path.read_text()).get("kind") in TELEMETRY:
                continue
        except ValueError:
            pass  # something unreadable in the store is on record, whatever it is
        found.append(path.name)
    events = repo / ".dk" / "runs" / "events.jsonl"
    if events.is_file():
        for line in events.read_text().splitlines():
            event = json.loads(line)
            if event.get("event") == "incident" and event.get("kind") not in TELEMETRY:
                found.append(line)
    return found


#: Records one incident the way dkify itself does — through `feedback.record()` with the project bound — in the
#: interpreter and DKIFY_HOME the suite runs dkify with, so the filter is proven against the store's real layout.
PLANT = """
import sys
from pathlib import Path
from dkify import emit, feedback
kind, command, project = sys.argv[1], sys.argv[2], Path(sys.argv[3])
emit.configure(json_mode=False, project=project)
exc = BrokenPipeError(32, "Broken pipe") if kind == "exception" else None
fp = feedback.record(kind, command, exc=exc, message="" if exc else f"{command} took over 80 ms", project=project)
assert fp, "record() returned None: capture is off or it failed"
"""


def plant(dk, repo, kind: str, command: str) -> None:
    done = subprocess.run([sys.executable, "-c", PLANT, kind, command, str(repo)], cwd=repo, env=dk.env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("argv", COMMANDS, ids=" ".join)
def test_a_command_nobody_reads_stops_quietly(dk, project, argv):
    done = unread(dk, *argv, cwd=project)
    assert done.returncode == -signal.SIGPIPE, done.stderr  # what a shell reports as 141; never 120 or 70
    assert done.stderr == ""                                # no traceback, no "bug in dkify", no "Exception ignored"
    assert incidents(dk, project) == []


def test_a_closed_stderr_ends_it_the_same_way(dk, project):
    with (project / ".dk" / "config.toml").open("a") as fh:
        fh.write("bogus = 1\n")  # `dkify config` warns about it, on stderr
    assert "unknown key bogus" in dk.ok("config", cwd=project).stderr
    done = unread(dk, "config", cwd=project, closed="stderr")
    assert done.returncode == -signal.SIGPIPE and "agents" in done.stdout
    assert incidents(dk, project) == []


@pytest.mark.parametrize("closed", ["stdout", "stderr"])
def test_a_hook_nobody_reads_is_not_a_hook_error(dk, project, closed):
    """`brief` answers on stdout; a blocked `plan-gate` says why on stderr."""
    (project / "src").mkdir(exist_ok=True)
    edit = {"cwd": str(project), "tool_name": "Write", "tool_input": {"file_path": str(project / "src" / "new.py")}}
    name, payload = ("brief", {"cwd": str(project)}) if closed == "stdout" else ("plan-gate", edit)
    spoken = dk("hook", name, cwd=project, stdin=json.dumps(payload))
    assert (spoken.stdout if closed == "stdout" else spoken.stderr).strip(), "the hook must have something to say"
    done = unread(dk, "hook", name, cwd=project, closed=closed, stdin=json.dumps(payload))
    assert done.returncode == -signal.SIGPIPE
    assert (done.stderr if closed == "stdout" else done.stdout) == ""
    assert incidents(dk, project) == []


def test_head_1_gets_its_line_and_dkify_stops(dk, project):
    """`dkify tasks | head -1` itself: the reader takes one line and leaves while dkify is still writing
    (3000 rows are more than a pipe holds, so dkify cannot have finished first)."""
    whole = dk.ok("tasks", cwd=project).stdout
    assert len(whole) > 100_000  # a pipe holds 64 KiB
    proc = subprocess.Popen([*dkify_argv(), "tasks"], cwd=project, env=dk.env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    first = proc.stdout.readline()
    proc.stdout.close()  # head exits
    stderr = proc.stderr.read()
    assert proc.wait(timeout=60) == -signal.SIGPIPE, stderr
    assert first == whole.splitlines(keepends=True)[0] and stderr == ""
    assert incidents(dk, project) == []


def test_no_stdout_at_all_is_not_a_reader_that_left(dk, project):
    """`dkify config >&-`: Python has no sys.stdout then, prints go nowhere, and the command ends as it would have."""
    done = subprocess.run(["sh", "-c", 'exec "$@" >&-', "sh", *dkify_argv(), "config"], cwd=project, env=dk.env,
                          text=True, stderr=subprocess.PIPE, timeout=60)
    assert (done.returncode, done.stderr) == (0, "")
    assert incidents(dk, project) == []


def test_what_was_done_before_the_reader_left_is_on_record(dk, project):
    """An event is logged before it is printed, so the change nobody waited to read is still in events.jsonl."""
    done = unread(dk, "config", "set", "commit_renders", "true", cwd=project)
    assert done.returncode == -signal.SIGPIPE and done.stderr == ""
    assert "commit_renders = true" in (project / ".dk" / "config.toml").read_text()
    events = [json.loads(line) for line in (project / ".dk" / "runs" / "events.jsonl").read_text().splitlines()]
    assert [e["key"] for e in events if e["event"] == "config.set"] == ["commit_renders"]


def test_dkifys_own_timing_telemetry_is_not_an_incident(dk, project):
    """A `hook_slow` record is dkify measuring the host, not a reader that left: with one in all three places the
    store writes (`<fp>.json`, `occurrences.jsonl`, the project's `incident` event), nothing is listed."""
    plant(dk, project, "hook_slow", "hook plan-gate")
    assert list((dk.home / "feedback").glob("*.json")), "the record was written"
    assert "hook_slow" in (project / ".dk" / "runs" / "events.jsonl").read_text()
    assert incidents(dk, project) == []


def test_a_real_incident_still_counts(dk, project):
    """The control at the same version: the kind `cli.py` records for an unhandled exception — here a BrokenPipeError,
    the very defect this suite exists for — is listed from the record, the occurrence log and the project event."""
    plant(dk, project, "exception", "plugin add")
    found = incidents(dk, project)
    assert [name for name in found if name.endswith(".json")], found
    assert "occurrences.jsonl" in found, found
    assert [line for line in found if '"event": "incident"' in line and '"kind": "exception"' in line], found
