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


def incidents(dk, repo) -> list[str]:
    """What dkify recorded about itself: the feedback store's files, and `incident` events in the project."""
    stored = sorted(path.name for path in (dk.home / "feedback").glob("*")) if (dk.home / "feedback").is_dir() else []
    events = repo / ".dk" / "runs" / "events.jsonl"
    logged = [line for line in events.read_text().splitlines() if json.loads(line)["event"] == "incident"] if events.is_file() else []
    return stored + logged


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
