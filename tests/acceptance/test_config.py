"""Config: packaged < machine < project < local, each value with its provenance; targeted
line edits that keep the user's comments; `explain` from the defaults' comments."""

from __future__ import annotations

import difflib
import tomllib

PROJECT_WITH_COMMENTS = """\
# our team's dkify config
agents = ["claude", "codex"]

[lanes.mid]
# we pay for sonnet here
claude = "sonnet"   # keep in sync with the budget doc
codex = "gpt-5.6-terra"

[swarm]
max_workers = 8
"""


def show(dk, repo):
    res = dk.ok("--json", "config", cwd=repo)
    payload = res.result()
    return payload["config"], payload["origin"]


def test_layers_and_provenance(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    (dk.home / "config.toml").write_text("[swarm]\nmax_workers = 6\n\n[nudge]\nmax_per_hour = 2\n")
    (repo / ".dk" / "config.toml").write_text('agents = ["claude", "codex", "omp"]\n\n[swarm]\nmax_workers = 8\n')
    (repo / ".dk" / "config.local.toml").write_text("[swarm]\nclaude_teams = true\n")
    cfg, origin = show(dk, repo)
    assert (cfg["swarm"]["max_workers"], origin["swarm.max_workers"]) == (8, "project")
    assert (cfg["nudge"]["max_per_hour"], origin["nudge.max_per_hour"]) == (2, "machine")
    assert (cfg["swarm"]["claude_teams"], origin["swarm.claude_teams"]) == (True, "local")
    assert (cfg["guards"]["plan_gate"], origin["guards.plan_gate"]) == ("branch", "packaged")
    assert origin["agents"] == "project"

    (repo / ".dk" / "config.local.toml").write_text("[swarm]\nmax_workers = 9\n")
    cfg, origin = show(dk, repo)
    assert (cfg["swarm"]["max_workers"], origin["swarm.max_workers"]) == (9, "local")
    # a sibling key in the same table still comes from its own layer
    assert origin["swarm.claude_teams"] == "packaged"

    human = dk.ok("config", cwd=repo).stdout
    assert any("swarm.max_workers" in l and "[local]" in l for l in human.splitlines())


def test_get_reports_value_and_layer(dk, make_repo):
    repo = make_repo("go")
    dk.init(repo)
    res = dk.ok("--json", "config", "get", "lanes.premium.claude", cwd=repo)
    result = res.result()
    # `ts` belongs to the dk.log.v1 contract (issue #197); the payload is what this command reports.
    assert result["event"] == "result" and result["ts"]
    assert {k: result[k] for k in ("key", "value", "layer")} == {
        "key": "lanes.premium.claude",
        "value": "opus",
        "layer": "packaged",
    }
    assert dk("config", "get", "no.such.key", cwd=repo).returncode == 1


def test_set_edits_one_line_and_keeps_comments(dk, make_repo):
    repo = make_repo("node")
    dk.init(repo)
    path = repo / ".dk" / "config.toml"
    path.write_text(PROJECT_WITH_COMMENTS)
    dk.ok("config", "set", "lanes.mid.claude", "opus", cwd=repo)
    after = path.read_text()
    diff = [l for l in difflib.ndiff(PROJECT_WITH_COMMENTS.splitlines(), after.splitlines()) if l[:1] in "+-"]
    assert len(diff) == 2, diff  # exactly one line replaced
    assert "# we pay for sonnet here" in after and "# our team's dkify config" in after
    assert tomllib.loads(after)["lanes"]["mid"] == {"claude": "opus", "codex": "gpt-5.6-terra"}
    res = dk.ok("--json", "config", "get", "lanes.mid.claude", cwd=repo)
    assert res.result()["value"] == "opus" and res.result()["layer"] == "project"


def test_set_into_a_new_table_and_unset(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    path = repo / ".dk" / "config.toml"
    before = path.read_text()
    dk.ok("config", "set", "swarm.max_workers", "2", cwd=repo)
    text = path.read_text()
    assert text.startswith(before) and tomllib.loads(text)["swarm"]["max_workers"] == 2
    dk.ok("config", "unset", "swarm.max_workers", cwd=repo)
    assert "max_workers" not in path.read_text()
    assert path.read_text().startswith(before)


def test_set_local_and_machine_layers(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    dk.ok("config", "set", "--local", "guards.plan_gate", "off", cwd=repo)
    assert tomllib.loads((repo / ".dk" / "config.local.toml").read_text()) == {"guards": {"plan_gate": "off"}}
    dk.ok("config", "set", "--machine", "nudge.mode", "off", cwd=repo)
    machine = tomllib.loads((dk.home / "config.toml").read_text())
    assert machine == {"nudge": {"mode": "off"}}
    _, origin = show(dk, repo)
    assert origin["guards.plan_gate"] == "local" and origin["nudge.mode"] == "machine"


def test_set_outside_a_project_needs_machine(dk, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    res = dk("config", "set", "swarm.max_workers", "3", cwd=elsewhere)
    assert res.returncode == 2
    assert "--machine" in res.stdout + res.stderr


def test_set_refuses_to_write_unreadable_toml(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    path = repo / ".dk" / "config.toml"
    before = path.read_text()
    res = dk("config", "set", "agents.claude", "x", cwd=repo)  # agents is an array, not a table
    assert res.returncode != 0
    assert path.read_text() == before


def test_explain_returns_the_defaults_comment(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    res = dk.ok("config", "explain", "swarm.max_workers", cwd=repo)
    assert "Parallel workers per wave" in res.stdout
    res = dk.ok("config", "explain", "lanes.mid", cwd=repo)
    assert "ordinary code" in res.stdout
    res = dk.ok("config", "explain", "lanes.mid.claude", cwd=repo)
    assert "ordinary code" in res.stdout  # a key with no comment of its own falls back to its table
    assert dk("config", "explain", "no.such.key", cwd=repo).returncode == 1


def test_unknown_key_warns(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    path = repo / ".dk" / "config.toml"
    path.write_text(path.read_text() + "bogus = 1\n\n[swarm]\nmaxworkers = 3\n\n[lanes.tiny]\nclaude = \"haiku\"\n")
    res = dk.ok("config", cwd=repo)
    assert "unknown key bogus" in res.stderr
    assert "unknown key swarm.maxworkers" in res.stderr
    assert "lanes.tiny" not in res.stderr  # lanes is a free table
    doctor = dk("doctor", cwd=repo)
    assert doctor.returncode == 1 and "swarm.maxworkers" in doctor.stdout


def test_broken_toml_is_a_usage_error(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    (repo / ".dk" / "config.local.toml").write_text("this is = = not toml\n")
    res = dk("config", cwd=repo)
    assert res.returncode == 2
    assert "config.local.toml" in res.stdout + res.stderr
