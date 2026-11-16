"""`dkify workflow plan|run`: the resolved plan, the named errors, and the stub walk."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import cli, gitsrc, lock

STEPS = (
    ("read", "fast", "Read the waiting rows"),
    ("rank", "mid", "Rank them"),
    ("brief", "mid", "Write the briefing"),
)
CONFIG = """agents = ["omp"]

[lanes.fast]
omp = "fast-model"

[lanes.mid]
omp = "mid-model"
"""
KINDS = Path(__file__).resolve().parents[1] / "fixtures" / "steps"
RANK = ("  - id: rank\n    agent: mid\n    task: Rank them\n    inputs: []\n"
        '    gate: "true"\n    on_failure: stop\n    budget:\n      minutes: 5\n')
HUB = Path(__file__).resolve().parents[5]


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


def workflow(tmp_path: Path, body: str = text(), config: str = CONFIG) -> Path:
    root = tmp_path / "app"
    (root / ".dk").mkdir(parents=True)
    (root / "workflow.yaml").write_text(body)
    (root / ".dk" / "config.toml").write_text(config)
    return root


def with_kind(inputs: str = '["text=hi"]') -> str:
    """The `rank` step rewritten as a `demo.echo` kind step declaring `inputs`."""
    kind = ("  - id: rank\n    agent: mid\n    kind: demo.echo\n    task: Rank them\n"
            f"    inputs: {inputs}\n"
            '    gate: "true"\n    on_failure: stop\n    budget:\n      minutes: 5\n')
    return text().replace(RANK, kind)


def install_kinds(root: Path) -> None:
    """`demo`'s kinds in this machine's cache and the project's lock: no network, no installer."""
    sha = "c" * 40
    files = [gitsrc.TreeFile(rel, data) for rel, data in gitsrc.dir_files(KINDS)]
    _cache, digest = gitsrc.store("demo", sha, files, {"kind": "plugin"})
    lock.write(root, {"demo": lock.row("plugin", "local", "demo", "0.1.0", sha, digest)})


def test_plan_prints_three_steps_in_order(tmp_path, capsys):
    root = workflow(tmp_path)
    assert cli.main(["workflow", "plan", str(root)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "1. read — fast/omp (fast-model) — task Read the waiting rows — gate true",
        "2. rank — mid/omp (mid-model) — task Rank them — gate true",
        "3. brief — mid/omp (mid-model) — task Write the briefing — gate test -d .dk",
    ]


def test_plan_json_is_the_same_data(tmp_path, capsys):
    root = workflow(tmp_path)
    assert cli.main(["workflow", "plan", str(root), "--json"]) == 0
    [record] = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert record["event"] == "result"
    assert [step["id"] for step in record["steps"]] == ["read", "rank", "brief"]
    assert [(step["agent"], step["provider"], step["model"]) for step in record["steps"]] == [
        ("fast", "omp", "fast-model"),
        ("mid", "omp", "mid-model"),
        ("mid", "omp", "mid-model"),
    ]
    assert [step["kind"] for step in record["steps"]] == [None, None, None]


def test_duplicate_step_id_fails_naming_the_step(tmp_path, capsys):
    root = workflow(tmp_path, text().replace("  - id: rank", "  - id: read"))
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'duplicate step id "read"' in capsys.readouterr().out


def test_unknown_agent_fails_naming_the_step(tmp_path, capsys):
    root = workflow(tmp_path, text().replace("agent: mid", "agent: turbo", 1))
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'step "rank" has unknown agent "turbo"' in capsys.readouterr().out


def test_an_unpinned_lane_fails_before_anything_runs(tmp_path, capsys):
    root = workflow(tmp_path, config='agents = ["omp"]\n\n[lanes.mid]\nomp = "mid-model"\n')
    assert cli.main(["workflow", "plan", str(root)]) == 1
    out = capsys.readouterr().out
    assert 'step "read": lane "fast" has no model pinned for any configured agent (omp)' in out
    assert not (root / ".dk" / "runs").exists()


def test_a_kind_step_names_its_plugin(tmp_path, capsys):
    root = workflow(tmp_path, with_kind())
    install_kinds(root)
    assert cli.main(["workflow", "plan", str(root), "--json"]) == 0
    [record] = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert (record["steps"][1]["kind"], record["steps"][1]["plugin"]) == ("demo.echo", "demo")


def test_an_uninstalled_kind_names_the_plugin(tmp_path, capsys):
    root = workflow(tmp_path, text().replace("    agent: mid\n    task: Rank them",
                                             "    agent: mid\n    kind: qbo.reconcile\n"
                                             "    task: Rank them"))
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert ('step "rank": no installed plugin declares kind "qbo.reconcile"; '
            "qbo is not installed") in capsys.readouterr().out


def test_an_installed_plugin_without_the_kind_is_named(tmp_path, capsys):
    root = workflow(tmp_path, text().replace("    agent: mid\n    task: Rank them",
                                             "    agent: mid\n    kind: demo.nope\n"
                                             "    task: Rank them"))
    install_kinds(root)
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'step "rank": plugin demo declares no step kind "nope"' in capsys.readouterr().out


def test_a_kind_input_must_match_its_schema(tmp_path, capsys):
    root = workflow(tmp_path, with_kind('["extra=1"]'))
    install_kinds(root)
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert 'step "rank": "extra" is not declared by demo.echo' in capsys.readouterr().out


def test_an_uncached_plugin_refuses_the_plan(tmp_path, capsys):
    root = workflow(tmp_path, with_kind())
    lock.write(root, {"demo": lock.row("plugin", "local", "demo", "0.1.0", "d" * 40,
                                       "sha256:" + "0" * 64)})
    assert cli.main(["workflow", "plan", str(root)]) == 1
    assert "plugin demo is not in this machine's cache" in capsys.readouterr().out


def test_the_hub_workflow_still_plans(capsys):
    directory = HUB / "workflows" / "attention"
    assert cli.main(["workflow", "plan", str(directory)]) == 0
    assert "1. read — fast/" in capsys.readouterr().out
    assert "openrouter/" not in (directory / "workflow.yaml").read_text()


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
