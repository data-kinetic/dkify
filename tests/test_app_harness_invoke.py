"""How an app run enters the ledger: `runtime.invoke` (spec 015 FR-035, research R5).

`build()` resolves the command through the command registry. An `app:` owner's body is
the repository's SKILL.md, read through `command_bodies.app_body`, with no profile
admission, and the run is recorded as `<name>-<verb>`. An unknown ID is refused before
any agent starts. [NOLOG]
"""
from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.agents import INTEGRATIONS
from dkify.agents.runtime import UnsupportedInvocation
from dkify.cli import app
from dkify.command_names import normalize_command
from dkify.ledger import Ledger
from dkify.runtime.invoke import build, run_headless
from tests.app_harness_fixtures import make_harness

runner = CliRunner()

BODY = "Onboard the dataset named in $ARGUMENTS.\n"


@pytest.fixture
def project(scaffold_factory):
    root = scaffold_factory(profile="dev", agents=("claude",))
    make_harness(root, "dataset", skills={"onboard": {"body": BODY, "description": "Onboard."}})
    return root


@pytest.fixture
def guarded(monkeypatch):
    """`normalize_command`, raising on the app ID it must never see."""
    seen = []

    def guard(value):
        seen.append(value)
        if value.strip().lstrip("/").startswith("dataset"):
            raise AssertionError(f"normalize_command saw the app ID {value!r}")
        return normalize_command(value)

    monkeypatch.setattr("dkify.command_names.normalize_command", guard)
    monkeypatch.setattr("dkify.command_registry.normalize_command", guard)
    monkeypatch.setattr("dkify.commands.normalize_command", guard)
    return seen


def _stub_agent(root: Path) -> Path:
    """A fake claude: writes result.json with the command the harness told it to write."""
    path = root / "stub-agent"
    path.write_text('''#!/usr/bin/env python3
import json, re, sys
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
command = re.search(r'"command": "([^"]+)"', prompt).group(1)
json.dump({"ok": True, "outcome": "done", "command": command, "summary": "onboarded"}, open(path, "w"))
print(json.dumps({"session_id": "s", "num_turns": 1, "usage": {"input_tokens": 1, "output_tokens": 1}}))
''')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_an_app_run_writes_one_ledger_run_and_result_under_its_id(project, monkeypatch, guarded):
    stub = _stub_agent(project)
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))

    done = run_headless("claude", "dataset-onboard", project_root=project, finalize_export=False)

    assert done.run.command == "dataset-onboard"
    assert done.run.outcome == "done"
    ledger = Ledger(project)
    rows = ledger.index()
    assert [(r["run_id"], r["command"]) for r in rows] == [(done.run.run_id, "dataset-onboard")]
    result = json.loads(ledger.result_path(done.run.run_id).read_text())
    assert result["command"] == "dataset-onboard"
    assert ledger.load(done.run.run_id)["command"] == "dataset-onboard"


def test_the_body_is_the_skill_and_profile_admission_is_skipped(project, guarded):
    from dkify.command_registry import OWNER_STAMP

    spec, _argv, run = build("claude", "dataset-onboard", project_root=project, run_id="preview")
    assert spec.command == run.command == "dataset-onboard"
    # Stamped where the registry is authoritative; the wire honours it later (FR-029).
    assert run.result[OWNER_STAMP] == "app:dataset"
    assert build("claude", "dk-plan", project_root=project, run_id="p")[2].result[OWNER_STAMP] == "core"
    assert BODY.strip() in spec.body
    assert "description:" not in spec.body


def test_an_unregistered_id_is_refused_before_any_run_is_allocated(project, monkeypatch):
    def no_agent(*a, **k):
        raise AssertionError("an agent was started")

    from dkify.runtime import agent_process
    monkeypatch.setattr(agent_process, "run", no_agent)
    with pytest.raises(UnsupportedInvocation, match="nope-x"):
        run_headless("claude", "nope-x", project_root=project)
    assert not (project / ".dk/runs").exists() or Ledger(project).index() == []


def test_core_commands_still_pass_profile_admission(project):
    with pytest.raises(UnsupportedInvocation, match="not in the project's profile"):
        build("claude", "dk-mesh", project_root=project, run_id="preview")
    spec, _argv, run = build("claude", "dk.plan", project_root=project, run_id="preview")
    assert run.command == "dk-plan"


def test_agents_plan_previews_an_app_command(project):
    result = runner.invoke(app, ["agents", "plan", "claude", "dataset-onboard"])
    assert result.exit_code == 0, result.output
    assert "Preview only" in result.output
