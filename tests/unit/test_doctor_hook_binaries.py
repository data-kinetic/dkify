"""#921: a rendered hook whose program is gone fails every tool call it covers, and nothing said so; and a sync under a
temporary DKIFY_HOME must never write that home's path into a project's hook settings."""

from __future__ import annotations

import json
from pathlib import Path


def test_a_hook_whose_binary_is_gone_is_a_doctor_finding(tmp_path: Path) -> None:
    from dkify import doctor

    project = tmp_path / "p"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude" / "settings.local.json").write_text(json.dumps({"hooks": {"PreToolUse": [{"hooks": [
        {"type": "command", "command": "/no/such/dkify hook plan-gate"},
        {"type": "command", "command": "/bin/sh -c true"}]}]}}))
    found = doctor.hook_binary_findings(project)
    assert [f.code for f in found] == ["doctor.hook-binary"] and "/no/such/dkify" in found[0][1]


def test_a_hook_file_that_does_not_parse_is_reported(tmp_path: Path) -> None:
    from dkify import doctor

    project = tmp_path / "p"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude" / "settings.local.json").write_text("{not json")
    assert [f.code for f in doctor.hook_binary_findings(project)] == ["doctor.hook-file"]


def test_a_temp_home_is_never_rendered_into_a_projects_hooks(tmp_path: Path, monkeypatch) -> None:
    from dkify import context, paths

    monkeypatch.setattr(paths, "dk_home", lambda: tmp_path / "home")
    assert context.hook_bin().startswith('PATH="${DKIFY_HOME:-$HOME/.dk}/bin:$PATH"')


def test_a_stable_custom_home_keeps_its_plain_shim_path(tmp_path: Path, monkeypatch) -> None:
    """#921 narrows the portable spelling to temporary homes: a home outside the temp dir keeps its plain path."""
    import tempfile

    from dkify import context, paths

    monkeypatch.setattr(paths, "dk_home", lambda: tmp_path / "stable-home")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/elsewhere")
    assert context.hook_bin() == str(tmp_path / "stable-home" / "bin" / "dkify")
