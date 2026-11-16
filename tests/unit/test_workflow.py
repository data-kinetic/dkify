"""`dkify workflow plan|run`: the ordered plan, the named errors, and the stub walk."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import cli

STEPS = (
    ("read", "fast", "Read the waiting rows"),
    ("rank", "mid", "Rank them"),
    ("brief", "mid", "Write the briefing"),
)


def text(gates: tuple[str, str, str] = ("true", "true", "test -d .dk")) -> str:
    body = "".join(
        f"  - id: {step_id}\n"
        f"    agent: {agent}\n"
        f"    task: {task}\n"
        "    inputs: []\n"
        f"    gate: {json.dumps(gate)}\n"
        "    on_failure: stop\n"
        "    budget:\n"
        "      minutes: 5\n"
        for (step_id, agent, task), gate in zip(STEPS, gates, strict=True))
    return f"name: attention\nversion: 0.1.0\nsteps:\n{body}"


def workflow(tmp_path: Path, body: str = text()) -> Path:
    root = tmp_path / "app"
    root.mkdir()
    (root / "workflow.yaml").write_text(body)
    return root


def test_plan_prints_three_steps_in_order(tmp_path, capsys):
    root = workflow(tmp_path)
    assert cli.main(["workflow", "plan", str(root)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "1. read — fast — task Read the waiting rows — gate true",
        "2. rank — mid — task Rank them — gate true",
        "3. brief — mid — task Write the briefing — gate test -d .dk",
    ]


def test_plan_json_is_the_same_data(tmp_path, capsys):
    root = workflow(tmp_path)
    assert cli.main(["workflow", "plan", str(root), "--json"]) == 0
    [record] = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert record["event"] == "result"
    assert [step["id"] for step in record["steps"]] == ["read", "rank", "brief"]


def test_duplicate_step_id_fails_naming_the_step(tmp_path, capsys):
    root = workflow(tmp_path, text().replace("  - id: rank", "  - id: read"))
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'duplicate step id "read"' in capsys.readouterr().out


def test_unknown_agent_fails_naming_the_step(tmp_path, capsys):
    root = workflow(tmp_path, text().replace("agent: mid", "agent: turbo", 1))
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'step "rank" has unknown agent "turbo"' in capsys.readouterr().out


def test_stub_run_records_ran_failed_skipped(tmp_path, capsys):
    root = workflow(tmp_path, text(("true", "exit 1", "test -d .dk")))
    assert cli.main(["workflow", "run", str(root), "--stub"]) == 1
    [record_file] = root.glob(".dk/runs/*/workflow.json")
    rows = json.loads(record_file.read_text())["steps"]
    assert [(row["step"], row["state"], row["exit"]) for row in rows] == [
        ("read", "ran", 0),
        ("rank", "failed", 1),
        ("brief", "skipped", None),
    ]
    assert all("seconds" in row for row in rows)
    assert "3. brief — skipped" in capsys.readouterr().out


def test_run_without_stub_refuses(tmp_path, capsys):
    root = workflow(tmp_path)
    assert cli.main(["workflow", "run", str(root)]) == 1
    assert "the real executor arrives with the factory" in capsys.readouterr().out


def test_kind_step_is_valid_and_plans_with_its_plugin(tmp_path, capsys):
    body = text().replace("    agent: mid\n    task: Rank them",
                          "    agent: mid\n    kind: qbo.reconcile\n    task: Rank them")
    root = workflow(tmp_path, body)
    assert cli.main(["workflow", "plan", str(root), "--json"]) == 0
    [record] = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [step["kind"] for step in record["steps"]] == [None, "qbo.reconcile", None]


def test_invalid_kind_fails_naming_the_step(tmp_path, capsys):
    body = text().replace("    agent: mid\n    task: Rank them",
                          "    agent: mid\n    kind: reconcile\n    task: Rank them")
    root = workflow(tmp_path, body)
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'step "rank" has an invalid kind "reconcile"' in capsys.readouterr().out
