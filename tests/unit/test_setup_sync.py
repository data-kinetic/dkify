"""#920: a registered project that refuses to sync is the project's state, not a failed install."""

from __future__ import annotations

import contextlib
from pathlib import Path


def test_one_refusing_project_does_not_fail_a_good_setup(tmp_path: Path, monkeypatch) -> None:
    from dkify import scaffold

    good, bad = tmp_path / "good", tmp_path / "bad"
    for p in (good, bad):
        (p / ".dk").mkdir(parents=True)
        (p / ".dk" / "config.toml").write_text("")
    monkeypatch.setattr(scaffold, "registered_projects", lambda: [good, bad])
    monkeypatch.setattr(scaffold, "_scratch", lambda p: False)

    @contextlib.contextmanager
    def registry():
        yield tmp_path / "projects"

    monkeypatch.setattr(scaffold, "_registry", registry)
    monkeypatch.setattr(scaffold, "sync", lambda p: 1 if p == bad else 0)
    assert scaffold.sync_registered() == 0  # the install worked; the peer needs attention
    assert scaffold.sync_registered(strict=True) == 1  # --strict is how a caller asks for the failure
