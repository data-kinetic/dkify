"""`emit.reader_left()`: is stdout or stderr a pipe nobody reads any more? Only then does `cli.main` end a
command quietly (tests/acceptance/test_closed_stdout.py). Any other BrokenPipeError is still a dkify bug."""

from __future__ import annotations

import io
import os
import subprocess
import sys

from _entries import env  # noqa: F401
from dkify import emit, feedback


def test_the_descriptor_is_asked_and_only_a_reader_that_left_counts(monkeypatch, tmp_path):
    read, write = os.pipe()
    with os.fdopen(write, "w") as pipe, (tmp_path / "out").open("w") as file:
        monkeypatch.setattr(sys, "stderr", io.StringIO())  # no descriptor behind it: never "left"
        for stream, left in ((io.StringIO(), False), (file, False), (pipe, False)):
            monkeypatch.setattr(sys, "stdout", stream)
            assert emit.reader_left() is left, stream
        os.close(read)  # the reader goes: Linux reports POLLERR, macOS POLLHUP
        assert emit.reader_left() is True
        monkeypatch.setattr(sys, "stdout", io.StringIO())
        monkeypatch.setattr(sys, "stderr", pipe)  # stderr counts as well
        assert emit.reader_left() is True


def test_a_broken_pipe_that_is_not_the_readers_is_still_a_dkify_bug(env):
    """EPIPE from anything but stdout or stderr (a child's stdin, a socket) is dkify's to explain. Run in a child
    process: were it ever taken for a reader that left, that child would die of SIGPIPE, and not the test run."""
    child = ("import sys\nfrom dkify import cli, tasks_cli\n"
             "def child_left(_args):\n    raise BrokenPipeError(32, 'Broken pipe')\n"
             "tasks_cli.cmd_tasks = child_left\nsys.exit(cli.main(['tasks']))\n")
    done = subprocess.run([sys.executable, "-c", child], cwd=env, capture_output=True, text=True)
    assert done.returncode == 70 and "bug in dkify" in done.stderr, done.stderr
    assert [rec["exc_type"] for rec in feedback.incidents()] == ["BrokenPipeError"]
