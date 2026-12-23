"""The marketplace command group left in 3.20; the format it described still validates.

A project can carry a `.dk/dkify.lock` and a marketplace index written by an earlier dkify, so the schema and the
validator stay while the verbs that produced them do not.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from dkify import validate


def cli(*argv: str, cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, "DKIFY_HOME": cwd}, timeout=120)


@pytest.mark.parametrize("action", [[], ["new"], ["validate"], ["build"], ["publish"]])
def test_the_group_is_unknown_not_deprecated(tmp_path, action):
    done = cli("marketplace", *action, cwd=str(tmp_path))
    assert done.returncode == 2, done.stdout + done.stderr
    assert "invalid choice" in done.stderr
    assert "Traceback" not in done.stderr


def test_a_marketplace_index_still_validates():
    document = {"schema": "dk.marketplace.v1", "name": "demo", "visibility": "private",
                "entries": [{"name": "demo-plugin", "kind": "plugin", "path": "plugins/demo", "version": "1.2.3",
                             "description": "a demo", "requires": {"dkify": ">=3.5,<4"}}]}
    assert validate.check_index(document) == []
    wrong = validate.check_index({**document, "schema": "dk.marketplace.v2"})
    assert [problem.where for problem in wrong] == ["schema"]
    assert "dk.marketplace.v1" in str(wrong[0])


def test_a_marketplace_project_lock_is_still_read(tmp_path):
    from dkify import lock

    path = tmp_path / ".dk/dkify.lock"
    path.parent.mkdir()
    path.write_text(json.dumps({"schema": "dk.lock.v1", "entries": {}}))
    assert lock.check({"schema": "dk.lock.v1", "entries": {}}) == []
    assert lock.load(tmp_path) == {}
    assert lock.check({"schema": "dk.lock.v2", "entries": {}}), "a newer lock is refused, never rewritten"
