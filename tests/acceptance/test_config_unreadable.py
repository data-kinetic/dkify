"""A config layer that cannot be read is the person's file, not a dkify incident, and no guard reads it as
"nothing is configured".

Seen while fixing #658: with one bad line in `.dk/config.toml`, `gates run`, `nudge` and `doctor` exited 70 ("this
is a bug in dkify": a traceback and a feedback record), and the plan-gate hook exited 1, which every agent host
reads as "allow". A bad line in the machine layer (`$DKIFY_HOME/config.toml`) did that to every project at once.
Each test breaks one layer by hand and asks for the same answer everywhere: the file, the line, the parse error.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import git, snapshot
from test_adopt import build_3x
from test_hooks import AGENTS, EDIT_FIXTURE, edit, payload
from test_task_loop import FEATURE, GEN_TASKS, TASKS_REL
from test_task_loop import make_repo as make_task_repo

BROKEN = '# written by hand\nstack = = "auto"\n'
WHERE = ":2:9: Invalid value"  # file:line:col
LAYERS = ("project", "local", "machine")
# Every one of these reads the config before it does anything.
COMMANDS = [("gates", "run"), ("gates", "list"), ("nudge",), ("config",), ("config", "get", "stack"),
            ("sync",), ("sync", "--check"), ("tag", "check"), ("tag", "list"), ("report", "prune", "--check"),
            ("feedback", "send"), ("harness", "list"), ("harness", "verify"), ("init", "--force")]


def layer_file(home: Path, repo: Path, layer: str) -> Path:
    return {"project": repo / ".dk" / "config.toml", "local": repo / ".dk" / "config.local.toml",
            "machine": home / "config.toml"}[layer]


def break_layer(home: Path, repo: Path, layer: str, text: str | bytes = BROKEN) -> str:
    """Make one layer unreadable by hand; return what every command and hook must then say."""
    path = layer_file(home, repo, layer)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode() if isinstance(text, str) else text)
    return f"{path}{WHERE}"


def incidents(home: Path) -> list[str]:
    """dkify's own incident records (`~/.dk/feedback`): a broken config file must never add one. A slow hook is
    a loaded test machine's (every hook records one past 80 ms), not the config's."""
    found = [json.loads(p.read_text()) for p in (home / "feedback").glob("*.json")]
    return sorted(f"{r['kind']} {r['command']}" for r in found if r["kind"] != "hook_slow")


def quiet(res, home: Path) -> None:
    assert "Traceback" not in res.stderr and "bug in dkify" not in res.stderr and "failed:" not in res.stderr, res.stderr
    assert incidents(home) == []


@pytest.fixture
def project(dk, make_repo) -> Path:
    """On `main` with a plan for this branch: the plan gate lets a code edit through until the config breaks."""
    repo = make_repo("python")
    dk.init(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "dkify init")
    (repo / ".dk" / "plans").mkdir(exist_ok=True)
    (repo / ".dk" / "plans" / "2026-10-09-work.md").write_text("# Plan\n")
    return repo


@pytest.mark.parametrize("layer", LAYERS)
@pytest.mark.parametrize("argv", COMMANDS, ids=" ".join)
def test_a_command_names_the_file_the_line_and_the_error_and_exits_2(dk, project, layer, argv) -> None:
    said = break_layer(dk.home, project, layer)
    before = snapshot(project)
    res = dk(*argv, cwd=project)
    assert res.returncode == 2 and said in res.stdout, f"exit {res.returncode}\n{res.stdout}\n{res.stderr}"
    quiet(res, dk.home)
    assert snapshot(project) == before


FLAG = {"project": (), "local": ("--local",), "machine": ("--machine",)}


@pytest.mark.parametrize("layer", LAYERS)
@pytest.mark.parametrize("action", [("set", "attribution", "none"), ("unset", "attribution")], ids=" ".join)
def test_config_set_and_unset_of_another_key_name_the_file_and_write_nothing(dk, project, layer, action) -> None:
    said = break_layer(dk.home, project, layer)
    res = dk("config", *FLAG[layer], *action, cwd=project)
    assert res.returncode == 2 and said in res.stdout, f"exit {res.returncode}\n{res.stdout}\n{res.stderr}"
    quiet(res, dk.home)
    assert layer_file(dk.home, project, layer).read_text() == BROKEN


@pytest.mark.parametrize("layer", LAYERS)
@pytest.mark.parametrize("action", [("set", "stack", "python"), ("unset", "stack")], ids=" ".join)
def test_config_set_and_unset_of_the_broken_line_s_key_repair_it(dk, project, layer, action) -> None:
    """Control, green before this change too: the edit rewrites or removes that one line, and the result parses.
    dkify's own way out, beside an editor."""
    break_layer(dk.home, project, layer)
    dk.ok("config", *FLAG[layer], *action, cwd=project)
    assert "stack = =" not in layer_file(dk.home, project, layer).read_text()
    dk.ok("config", "get", "stack", cwd=project)


def test_config_set_of_a_key_toml_cannot_hold_is_a_usage_error_too(dk, project) -> None:
    """`agents` is an array: `agents.claude` would leave a file nothing can read. Refused before, but as exit 70."""
    path = project / ".dk" / "config.toml"
    before = path.read_text()
    res = dk("config", "set", "agents.claude", "x", cwd=project)
    assert res.returncode == 2 and "nothing was written" in res.stdout, f"exit {res.returncode}\n{res.stdout}\n{res.stderr}"
    quiet(res, dk.home)
    assert path.read_text() == before


@pytest.mark.parametrize("argv", [("adopt",), ("adopt", "--dry-run")], ids=" ".join)
def test_adopt_names_the_file_and_leaves_the_3x_project_as_it_was(dk, tmp_path: Path, argv) -> None:
    """A 3.x project has no `.dk/config.toml` yet: the layer that can stop its adoption is the machine's."""
    legacy = build_3x(tmp_path / "legacy")
    dk.setup()
    said = break_layer(dk.home, legacy, "machine")
    before = snapshot(legacy)
    res = dk(*argv, cwd=legacy)
    assert res.returncode == 2 and f"adopt failed, tree restored: {said}" in res.stdout, f"exit {res.returncode}\n{res.stdout}\n{res.stderr}"
    quiet(res, dk.home)
    assert snapshot(legacy) == before


@pytest.mark.parametrize("layer", LAYERS)
def test_doctor_still_runs_and_reports_the_file_line_and_column_as_a_finding(dk, project, layer) -> None:
    """doctor is how the person diagnoses it: never exit 2 through main(), but a finding with a fix, among its others."""
    said = break_layer(dk.home, project, layer)
    res = dk("doctor", cwd=project)
    assert res.returncode == 1 and f"error  config cannot be read: {said}\n       fix: mend that line" in res.stdout, res.stdout + res.stderr
    assert "warn   no GitHub Actions workflow running `dkify check`" in res.stdout  # the checks that need no config still run
    quiet(res, dk.home)
    finding = next(e for e in dk("--json", "doctor", cwd=project).events()
                   if e.get("event") == "doctor.finding" and e.get("what", "").startswith("config cannot be read:"))
    assert finding["level"] == "error" and finding["what"].endswith(said) and "an edit to a config file" in finding["fix"]


@pytest.mark.parametrize("layer", LAYERS)
def test_check_fails_and_names_the_file_and_line(dk, project, layer) -> None:  # control: green before this change too
    said = break_layer(dk.home, project, layer)
    res = dk("check", cwd=project)
    assert res.returncode == 1 and f"FAIL  config   {said}" in res.stdout, res.stdout + res.stderr
    quiet(res, dk.home)


@pytest.mark.parametrize("text", [b"stack = \"\xff\xfe\"\n", None], ids=["not-utf-8", "unreadable"])
def test_a_file_that_cannot_be_read_at_all_is_named_the_same_way(dk, project, text) -> None:
    path = project / ".dk" / "config.local.toml"
    path.write_bytes(text or b'stack = "python"\n')
    if text is None:
        path.chmod(0)
        if os.access(path, os.R_OK):
            pytest.skip("this user reads any file (root)")
    try:
        for argv, code in ((("gates", "list"), 2), (("doctor",), 1)):  # doctor reports it as a finding
            res = dk(*argv, cwd=project)
            assert res.returncode == code and f"{path}: " in res.stdout, f"exit {res.returncode}\n{res.stdout}\n{res.stderr}"
            quiet(res, dk.home)
    finally:
        path.chmod(0o644)


# ----------------------------------------------------------------------------- the guards fail closed


@pytest.mark.parametrize("layer", LAYERS)
@pytest.mark.parametrize("agent", AGENTS)
def test_the_plan_gate_blocks_and_names_the_file(dk, project, layer, agent) -> None:
    code_edit = edit(agent, project, "src/x.py")
    assert dk("hook", "plan-gate", cwd=project, stdin=code_edit).returncode == 0  # this branch has a plan
    said = break_layer(dk.home, project, layer)
    res = dk("hook", "plan-gate", cwd=project, stdin=code_edit)
    assert res.returncode == 2, f"exit {res.returncode}\n{res.stdout}\n{res.stderr}"
    assert f"BLOCKED by dkify plan-gate: {said}" in res.stderr
    quiet(res, dk.home)
    events = [json.loads(l)["event"] for l in (project / ".dk" / "runs" / "events.jsonl").read_text().splitlines()]
    assert "hook.block" in events and "hook.error" not in events


@pytest.mark.parametrize("layer", LAYERS)
def test_the_tag_gate_stops_and_names_the_file(dk, project, layer) -> None:
    code_edit = edit("claude", project, "src/x.py")
    assert dk("hook", "tag-gate", cwd=project, stdin=code_edit).returncode == 0  # no tag is active
    said = break_layer(dk.home, project, layer)
    res = dk("hook", "tag-gate", cwd=project, stdin=code_edit)
    assert res.returncode == 2 and f"dkify tag-gate: {said}" in res.stderr, f"exit {res.returncode}\n{res.stderr}"
    quiet(res, dk.home)


@pytest.mark.parametrize("layer", LAYERS)
def test_the_stop_hook_skips_its_nudge_and_says_it_once(dk, project, layer) -> None:
    """Never an error on every stop: exit 0, the file and line once, and one `dkify feedback` friction record."""
    said = break_layer(dk.home, project, layer)
    stop = json.dumps({"cwd": str(project), "hook_event_name": "Stop", "session_id": "s1"})
    res = dk("hook", "stop", cwd=project, stdin=stop)
    assert res.returncode == 0 and f"dkify nudge is off until the config is mended (said once): {said}" in res.stderr, res.stderr
    assert "Traceback" not in res.stderr and incidents(dk.home) == ["friction hook stop (nudge)"]
    again = dk("hook", "stop", cwd=project, stdin=stop)
    assert again.returncode == 0 and again.stderr == ""


@pytest.mark.parametrize("layer", LAYERS)
@pytest.mark.parametrize("agent", AGENTS)
def test_the_way_out_is_an_edit_to_the_file_itself_which_the_gate_lets_through(dk, project, layer, agent) -> None:
    good = layer_file(dk.home, project, layer).read_text() if layer == "project" else ""
    break_layer(dk.home, project, layer)
    path = layer_file(dk.home, project, layer)
    repair = payload(agent, EDIT_FIXTURE[agent], cwd=project, file=str(path))  # absolute: the machine layer is outside
    assert dk("hook", "plan-gate", cwd=project, stdin=repair).returncode == 0
    path.write_text(good)
    assert dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, "src/x.py")).returncode == 0


@pytest.mark.parametrize("layer", LAYERS)
def test_a_shell_can_always_repair_the_file(dk, project, layer) -> None:
    """Three ways in a shell: rewrite the file, edit it in place, or restore it with git (which writes no path the
    gate sees). None is blocked; the edit to `src/x.py` in the same command still is."""
    break_layer(dk.home, project, layer)
    path = layer_file(dk.home, project, layer)

    def shell(command: str) -> int:
        call = {"cwd": str(project), "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
        return dk("hook", "plan-gate", cwd=project, stdin=json.dumps(call)).returncode

    assert shell(f"printf 'agents = [\"claude\"]\\n' > {path}") == 0
    assert shell(f"sed -i.bak '2d' {path}") == 0
    assert shell("git checkout -- .dk/config.toml") == 0
    assert shell(f"printf '' > {path} && echo x > src/x.py") == 2


def test_the_plan_gate_judges_a_path_as_it_always_did_not_by_its_spelling(dk, project) -> None:
    """On a file system that ignores case, the same file under another spelling is still this project's."""
    other = Path(str(project).upper())
    if not (other / ".dk" / "config.toml").is_file():
        pytest.skip("this file system tells upper case from lower")
    break_layer(dk.home, project, "local")
    res = dk("hook", "plan-gate", cwd=project, stdin=payload("claude", EDIT_FIXTURE["claude"], cwd=project, file=str(other / "src" / "x.py")))
    assert res.returncode == 2 and "BLOCKED by dkify plan-gate" in res.stderr, f"exit {res.returncode}\n{res.stderr}"


@pytest.mark.parametrize("rule", ['{ command = "true", timeout_s = "60" }', '{ grep = "(", must = "absent" }'],
                         ids=["a timeout that is no number", "a pattern that does not compile"])
def test_the_tag_gate_stops_on_a_tag_it_cannot_read_and_records_no_incident(dk, project, rule) -> None:
    """A tag the config defines wrongly is the person's, too: the hook exited 1 ("hook failed: TagError"), which
    every host reads as "allow", so no tag was enforced, and each edit recorded a dkify incident."""
    (project / ".dk" / "config.local.toml").write_text(
        f'[tags.NOSECRET]\ntitle = "t"\nseverity = "error"\nenforce = [{{ grep = "SECRET", must = "absent" }}]\n'
        f'[tags.ODD]\ntitle = "t"\nseverity = "error"\nenforce = [{rule}]\n')
    (project / "src" / "x.py").write_text("ok = 1\n")
    res = dk("hook", "tag-gate", cwd=project, stdin=edit("claude", project, "src/x.py"))
    assert res.returncode == 2 and "dkify tag-gate: [ODD]" in res.stderr, f"exit {res.returncode}\n{res.stderr}"
    quiet(res, dk.home)
    (project / ".dk" / "config.local.toml").write_text(
        '[tags.NOSECRET]\ntitle = "t"\nseverity = "error"\nenforce = [{ grep = "SECRET", must = "absent" }]\n'
        '[tags.SLOW]\ntitle = "t"\nseverity = "error"\nenforce = [{ command = "true", timeout_s = 2.5 }]\n')
    assert dk("hook", "tag-gate", cwd=project, stdin=edit("claude", project, "src/x.py")).returncode == 0


def test_task_verify_runs_no_gate_and_ticks_nothing(tmp_path: Path) -> None:  # control: green before this change too
    repo = make_task_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    said = break_layer(tmp_path / "home", repo.root, "local")
    out = repo.dk("task", "verify", "T001", expect=2)
    assert said in out.stdout and "Traceback" not in out.stderr, out.stdout + out.stderr
    assert (repo.root / "gen/a.txt").read_text() == "work\n" and "- [ ] T001" in (repo.root / TASKS_REL).read_text()
    assert repo.attempts() == [] and incidents(tmp_path / "home") == []
    (repo.root / ".dk" / "config.local.toml").unlink()
    assert "done: T001 committed" in repo.dk("task", "verify", "T001", expect=0).stdout


@pytest.mark.parametrize("argv", [("swarm", "prepare"), ("graph", "waves")], ids=" ".join)
def test_no_wave_is_planned_from_a_config_nobody_could_read(tmp_path: Path, argv) -> None:
    """`graph waves` used to swallow the error and plan waves of any width; `swarm prepare` exited 70."""
    repo = make_task_repo(tmp_path, GEN_TASKS)
    said = break_layer(tmp_path / "home", repo.root, "machine")
    out = repo.dk(*argv, "--feature", FEATURE, expect=2)
    assert said in out.stdout and "Traceback" not in out.stderr, out.stdout + out.stderr
    assert incidents(tmp_path / "home") == []
