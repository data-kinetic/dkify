"""dkify#552: dkify records its own incidents on this machine (crashes, hook errors, slow hooks,
friction), and they can be listed, marked fixed against the dkify checkout, and seen by doctor."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import cli, emit, feedback, hooks, tasks_cli


def boom(_args):
    raise RuntimeError("token=sk-live-abcdefghijklmnopqrstuvwx at " + str(Path.home() / "secret" / "x"))


def test_a_crash_exits_70_says_it_is_dkify_and_is_recorded(env, monkeypatch, capsys):
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    assert cli.main(["tasks"]) == 70
    err = capsys.readouterr().err
    assert "Traceback" in err and "bug in dkify" in err
    [rec] = feedback.incidents()
    assert rec["schema"] == "dk.dkify-incident.v1" and rec["kind"] == "exception" and rec["command"] == "tasks"
    assert rec["exc_type"] == "RuntimeError" and rec["frame"].startswith("dkify/")
    stored = json.dumps(rec) + (feedback.store() / "occurrences.jsonl").read_text()
    assert "sk-live-" not in stored and str(Path.home()) not in stored  # redacted, home made ~


def test_the_same_bug_is_one_incident_across_patch_versions(env, monkeypatch):
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    cli.main(["tasks"])
    later = ".".join(feedback.__version__.split(".")[:2]) + ".99"  # a later patch of this release, never hard-coded
    monkeypatch.setattr(feedback, "__version__", later)
    cli.main(["tasks"])
    [rec] = feedback.incidents()
    assert rec["count"] == 2 and rec["version"] == later
    assert len((feedback.store() / "occurrences.jsonl").read_text().splitlines()) == 2


def test_capture_off_records_nothing(env, monkeypatch):
    home = Path(__import__("os").environ["DKIFY_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text("[feedback]\ncapture = false\n")
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    assert cli.main(["tasks"]) == 70  # still a bug, still exits 70
    assert feedback.incidents() == []


def test_a_broken_hook_fails_open_and_is_recorded(project, monkeypatch, capsys):
    def broken(root, payload):
        raise KeyError("missing")

    monkeypatch.setitem(hooks.HANDLERS, "brief", broken)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"cwd": str(project)})))
    assert hooks.run("brief", "codex") == 1  # exit 1: the agent goes on, the hook says it failed
    [rec] = feedback.incidents()
    assert rec["kind"] == "hook_error" and rec["command"] == "hook brief" and rec["projects"] == [project.name]


def test_a_hook_over_budget_is_recorded(project, monkeypatch):
    monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", -1)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"cwd": str(project)})))
    hooks.run("brief")
    [rec] = feedback.incidents()
    assert rec["kind"] == "hook_slow" and rec["command"] == "hook brief"


def test_a_tags_own_command_is_not_dkifys_slow_hook(project, monkeypatch):
    """dk-web-v3 (3.7.2 adoption, defect 5): a scoped tag's `command` (typecheck and lint, seconds) runs inside
    tag-gate, and the hook counted all of it against its own 80 ms: one edit left an open hook_slow incident for
    `dkify doctor` to report, about time dkify never spent. What a project's own command takes is the project's."""
    config = project / ".dk" / "config.toml"
    config.write_text(config.read_text() + '\n[tags.TYPED]\ntitle = "Typecheck"\nscope = { include = ["**"] }\n'
                                           'enforce = [{ command = "sleep 1" }]\n')
    (project / "a.py").write_text("x = 1\n")
    edit = json.dumps({"cwd": str(project), "tool_name": "Edit", "tool_input": {"file_path": str(project / "a.py")}})
    monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", 600)  # room for a loaded machine; the command alone is 1000
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(edit))
    assert hooks.run("tag-gate") == 0
    assert feedback.incidents() == []
    monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", -1)  # dkify's own share over budget is still recorded, as dkify's
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(edit))
    assert hooks.run("tag-gate") == 0
    [rec] = feedback.incidents()
    assert rec["kind"] == "hook_slow" and rec["command"] == "hook tag-gate"
    detail = json.loads((feedback.store() / "occurrences.jsonl").read_text().splitlines()[-1])["detail"]
    own, theirs = (int(re.search(rf"'{key}': (\d+)", detail).group(1)) for key in ("ms", "tag_commands_ms"))
    assert own < 600 and theirs >= 1000  # its own time, and the project's beside it


def test_add_list_show_wontfix(env, capsys):
    assert cli.main(["feedback", "add", "plan-gate", "blocked", "a", "README", "edit"]) == 0
    fp = feedback.incidents()[0]["fp"]
    assert feedback.incidents()[0]["summary"] == "plan-gate blocked a README edit"  # every word kept
    capsys.readouterr()
    assert cli.main(["feedback", "list"]) == 0 and fp in capsys.readouterr().out
    assert cli.main(["feedback", "show", fp[:6]]) == 0 and '"friction"' in capsys.readouterr().out
    assert cli.main(["feedback", "wontfix", fp]) == 0
    capsys.readouterr()
    cli.main(["feedback", "list"])
    assert fp not in capsys.readouterr().out
    assert cli.main(["feedback", "show", "nope"]) == 2


def test_fix_checks_the_commit_in_the_source_checkout(env, tmp_path, monkeypatch):
    source = tmp_path / "dkify-src"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "commit", "-q", "--allow-empty", "-m", "the fix")
    sha = git(source, "rev-parse", "HEAD").strip()
    home = Path(__import__("os").environ["DKIFY_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(f'[feedback]\nsource = "{source}"\n')
    cli.main(["feedback", "add", "something", "broke"])
    fp = feedback.incidents()[0]["fp"]
    assert cli.main(["feedback", "fix", fp, "--sha", "0" * 40]) == 2  # not a commit there
    assert cli.main(["feedback", "fix", fp, "--sha", sha]) == 0
    assert feedback.incidents()[0]["status"] == "fixed" and feedback.incidents()[0]["fixed_in"] == sha
    monkeypatch.setattr(feedback, "build_sha", lambda: None)
    assert not any("open dkify incident" in f[1] for f in feedback.doctor_findings())


def test_fix_without_a_configured_source_refuses(env, capsys):
    """The source is the user's dkify checkout, not a guessed `~/Code/dkify`; without it, say how to set it."""
    assert cli.main(["feedback", "add", "something", "broke"]) == 0
    fp = feedback.incidents()[0]["fp"]
    assert cli.main(["feedback", "fix", fp, "--sha", "0" * 40]) == 2
    captured = capsys.readouterr()
    assert "[feedback] source" in captured.out + captured.err


def test_a_stale_fix_points_at_its_release_main_or_nothing(env, tmp_path, monkeypatch):
    """#762: every fixed incident said `DKIFY_SOURCE=<checkout> install.sh`, whatever branch (and dirt) that checkout
    had. Grouped now, and the fix line names the release tag, else main, else says to wait."""
    source = tmp_path / "dkify-src"
    source.mkdir()
    git(source, "init", "-q", "-b", "main")
    shas = []
    for msg in ("installed", "released fix", "main fix", "branch fix"):
        if msg == "branch fix":
            git(source, "update-ref", "refs/remotes/origin/main", "HEAD")
            git(source, "checkout", "-q", "-b", "feature")
        git(source, "commit", "-q", "--allow-empty", "-m", msg)
        shas.append(git(source, "rev-parse", "HEAD").strip())
        if msg == "released fix":
            git(source, "tag", "v9.9.9")
    home = Path(__import__("os").environ["DKIFY_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(f'[feedback]\nsource = "{source}"\n')
    for i, sha in enumerate(shas[1:]):
        fp = feedback.record("friction", "", message=f"bug {i}")
        assert cli.main(["feedback", "fix", fp, "--sha", sha]) == 0
    monkeypatch.setattr(feedback, "build_sha", lambda: shas[0])
    found = {what.split(" that ")[0]: fix for _, what, fix in feedback.doctor_findings()}
    assert found == {"1 incident(s) fixed in release v9.9.9": f"DKIFY_REF=v9.9.9 bash {source}/install.sh",
                     "1 incident(s) fixed in main, unreleased": f"bash {source}/install.sh (it installs main)",
                     "1 incident(s) fixed in an unmerged branch only":
                         "wait for it to reach main or a release: a feature branch is not an upgrade"}


def test_doctor_counts_open_incidents(env):
    assert feedback.doctor_findings() == []
    feedback.record("friction", "", message="something odd")
    [(level, what, fix)] = feedback.doctor_findings()
    assert "1 open dkify incident" in what and "feedback list" in fix


def test_recording_never_raises(env, monkeypatch):
    monkeypatch.setattr(feedback, "store", lambda: Path("/dev/null/cannot"))
    assert feedback.record("friction", "", message="x") is None


def test_concurrent_records_keep_every_occurrence(env):
    """Several agents' hooks record the same incident at once: every occurrence is counted once."""
    import os
    import subprocess
    import sys

    code = "from dkify import feedback; feedback.record('friction', '', message='same report')"
    child_env = {**os.environ, "DKIFY_HOME": str(feedback.store().parent)}
    procs = [subprocess.Popen([sys.executable, "-c", code], env=child_env) for _ in range(12)]
    assert [p.wait() for p in procs] == [0] * 12
    recs = feedback.incidents()
    assert len(recs) == 1
    assert recs[0]["count"] == 12


def test_concurrent_agents_keep_counts_and_occurrence_identity(env):
    import os
    import subprocess
    import sys
    from collections import Counter

    roles = list(feedback.AGENTS) * 3
    code = "from dkify import feedback; import sys; " \
           "assert all(feedback.record('friction', '', message='mixed agents', agent=sys.argv[1]) for _ in range(10))"
    child_env = {**os.environ, "DKIFY_HOME": str(feedback.store().parent)}
    children = [subprocess.Popen([sys.executable, "-c", code, role], env=child_env) for role in roles]
    assert [child.wait(timeout=30) for child in children] == [0] * len(roles)
    [rec] = feedback.incidents()
    expected = {role: 30 for role in feedback.AGENTS}
    assert rec["count"] == 120 and rec["agent_counts"] == expected
    occurrences = [json.loads(line) for line in (feedback.store() / "occurrences.jsonl").read_text().splitlines()]
    assert len(occurrences) == 120 and Counter(row["agent"] for row in occurrences) == expected
    assert feedback.incident_v2(rec)["agent_counts"] == expected
    assert "agent_counts" not in feedback.incident(rec)


def test_send_named_fp_files_only_that_incident(env, project, monkeypatch):
    """#981: `feedback send <fp> --yes` filed every pending incident, not the one named."""
    import subprocess

    calls = []

    def gh(argv, **kw):
        calls.append(argv)
        found = "https://github.com/x/y/issues/9\n" if argv[:3] == ["gh", "issue", "create"] else ""
        return subprocess.CompletedProcess(argv, 0, found, "")

    monkeypatch.setattr(subprocess, "run", gh)
    first = feedback.record("friction", "task verify", message="the first report", project=project)
    feedback.record("friction", "task verify", message="the second report", project=project)
    assert feedback.send(project, yes=True, fp=first) == 0
    assert [c[:3] for c in calls] == [["gh", "issue", "list"], ["gh", "issue", "create"]]
    body = calls[1][calls[1].index("--body") + 1]
    assert "the first report" in body and "the second report" not in body
    assert json.loads((feedback.store() / f"{first}.json").read_text())["filed_count"] == 1


def test_send_never_files_a_hook_slow_record(env, project, monkeypatch, capsys):
    """#983/#990/#1000: a hook over its 80 ms budget opened an upstream issue on every cold start."""
    import subprocess

    calls = []

    def gh(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "run", gh)
    slow = feedback.record("hook_slow", "hook stop", message="hook stop took over 80 ms", project=project)
    friction = feedback.record("friction", "", message="a real report", project=project)
    assert feedback.send(project, yes=True) == 0
    bodies = [c[c.index("--body") + 1] for c in calls if c[:3] == ["gh", "issue", "create"]]
    assert len(bodies) == 1 and "a real report" in bodies[0] and "hook stop took over" not in bodies[0]
    assert json.loads((feedback.store() / f"{friction}.json").read_text())["filed_count"] == 1

    calls.clear()
    assert feedback.send(project, yes=True, fp=slow) == 0
    assert calls == []  # a named hook_slow is still local-only
    assert "stays on this machine" in capsys.readouterr().out


def test_send_without_yes_only_drafts(env, project, monkeypatch, capsys):
    import subprocess

    feedback.record("friction", "task verify", message="verify missed a staged deletion", project=project)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("send without --yes touched the network"))
    assert feedback.send(project, yes=False) == 0
    draft = (feedback.store() / "outbox.md").read_text()
    assert "dkfp" in draft and "verify missed a staged deletion" in draft
    assert project.name not in draft and str(project) not in draft  # no project names or paths upstream
    assert "Nothing was sent" in capsys.readouterr().out


def test_send_yes_files_once_then_comments_on_a_repeat(env, project, monkeypatch):
    import subprocess

    calls = []

    def gh(argv, **kw):
        calls.append(argv)
        if argv[:3] == ["gh", "issue", "list"]:
            return subprocess.CompletedProcess(argv, 0, "https://github.com/x/y/issues/9\n" if len(calls) > 2 else "", "")
        return subprocess.CompletedProcess(argv, 0, "https://github.com/x/y/issues/9\n", "")

    monkeypatch.setattr(subprocess, "run", gh)
    fp = feedback.record("friction", "", message="odd output", project=project)
    assert feedback.send(project, yes=True) == 0
    assert calls[1][:3] == ["gh", "issue", "create"] and "--repo" in calls[1]
    assert feedback.send(project, yes=True) == 0 and len(calls) == 2  # nothing new: no second filing
    feedback.record("friction", "", message="odd output", project=project)  # it happened again
    assert feedback.send(project, yes=True) == 0
    assert calls[-1][:3] == ["gh", "issue", "comment"] and calls[-1][3].endswith("/issues/9")
    rec = json.loads((feedback.store() / f"{fp}.json").read_text())
    assert rec["filed_count"] == 2 and rec["issue"].endswith("/issues/9")


def test_share_never_turns_send_off(env, project, monkeypatch):
    import subprocess

    home = Path(__import__("os").environ["DKIFY_HOME"])
    home.mkdir(parents=True, exist_ok=True)  # a temp project is never registered, so nothing else made it
    (home / "config.toml").write_text('[feedback]\nshare = "never"\n')
    feedback.record("friction", "", message="x", project=project)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("share = never still sent"))
    assert feedback.send(project, yes=True) == 0 and not (feedback.store() / "outbox.md").exists()


@pytest.fixture
def plain_emit():
    """`--json` sets emit's mode for the process: put it back, or a later test on this worker sees NDJSON."""
    yield
    emit.configure(json_mode=False, project=None)


def test_incidents_prints_one_redacted_dk_incident_v1_line_each(env, project, monkeypatch, capsys, plain_emit):
    """FR-031: what dkify-ops pulls (`dkify --json feedback incidents`): records only, no result line, nothing
    of the summary, projects or paths, and the schema DK-OS vendors holds every line."""
    from dkify import usage, validate

    key = "sk-ant-FAKE-not-a-real-key-0000"  # the `sk-` shape of share/data/secret-patterns.json; not a key
    assert cli.main(["feedback", "add", "--command", f"deploy --token {key} {project}/run.sh",
                     "leaked", key, "from", str(project / ".env")]) == 0
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    assert cli.main(["tasks"]) == 70
    capsys.readouterr()
    assert cli.main(["--json", "feedback", "incidents"]) == 0
    out, err = capsys.readouterr()
    assert err == "" and out.endswith("\n")
    schema = json.loads((Path(__file__).resolve().parents[2] / "schemas" / "dk.incident.v1.json").read_text())
    rows = [json.loads(line) for line in out.splitlines()]
    assert {r["kind"] for r in rows} == {"friction", "exception"} and all("event" not in r for r in rows)
    assert {r["fingerprint"] for r in rows} == {f"dkfp{r['fp']}" for r in feedback.incidents()}
    for row in rows:
        assert usage.problems(row, schema) == [], row
        assert row["os"] == feedback.HOST[0] and row["python"] == feedback.HOST[1] and row["count"] == 1
    [friction] = [r for r in rows if r["kind"] == "friction"]
    assert friction["command"] == "deploy --token [REDACTED] <path>"
    assert not validate.is_secret(out) and str(project) not in out and project.name not in out
    assert "leaked" not in out and str(Path.home()) not in out
    assert cli.main(["feedback", "incidents"]) == 0 and capsys.readouterr().out == out  # the same without --json


def test_incidents_with_none_prints_nothing(env, capsys, plain_emit):
    assert cli.main(["--json", "feedback", "incidents"]) == 0
    assert capsys.readouterr() == ("", "")


def test_codex_manual_feedback_and_exception_have_durable_attribution(env, monkeypatch, capsys):
    monkeypatch.setenv("DKIFY_AGENT", "codex")
    assert cli.main(["feedback", "add", "Codex saw incorrect output"]) == 0
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    assert cli.main(["tasks"]) == 70
    for rec in feedback.incidents():
        assert rec["agent"] == "codex"
        assert rec["agent_counts"] == {"claude": 0, "codex": 1, "omp": 0, "unknown": 0}
    rows = [json.loads(line) for line in (feedback.store() / "occurrences.jsonl").read_text().splitlines()]
    assert [r["agent"] for r in rows] == ["codex", "codex"]


@pytest.mark.parametrize("kind", ["hook_error", "hook_slow"])
def test_explicit_hook_agent_overrides_environment(project, monkeypatch, kind):
    import io

    monkeypatch.setenv("DKIFY_AGENT", "claude")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(project)})))
    if kind == "hook_error":
        def broken(root, payload):
            raise RuntimeError("broken Codex hook")

        monkeypatch.setitem(hooks.HANDLERS, "brief", broken)
    else:
        monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", -1)
    hooks.run("brief", "codex")
    [rec] = feedback.incidents()
    assert rec["kind"] == kind and rec["agent"] == "codex" and rec["agent_counts"]["codex"] == 1
    assert json.loads((feedback.store() / "occurrences.jsonl").read_text())["agent"] == "codex"


def test_agents_aggregate_without_overwriting_previous_counts(env, monkeypatch):
    fingerprints = []
    for agent in ("codex", "claude", "codex", "omp", "unknown"):
        monkeypatch.setenv("DKIFY_AGENT", agent)
        fingerprints.append(feedback.record("friction", "tasks", message="incorrect output"))
    assert len(set(fingerprints)) == 1
    [rec] = feedback.incidents()
    assert rec["count"] == 5 and rec["agent"] == "unknown"
    assert rec["agent_counts"] == {"claude": 1, "codex": 2, "omp": 1, "unknown": 1}
    assert "codex: 2" in feedback.draft(rec)[1]


def test_legacy_record_history_is_unknown_on_upgrade(env, monkeypatch):
    fp = feedback.record("friction", "tasks", message="incorrect output", agent="codex")
    path = feedback.store() / f"{fp}.json"
    rec = json.loads(path.read_text())
    rec.pop("agent")
    rec.pop("agent_counts")
    rec["count"] = 4
    rec["detail"] = "{'agent': 'claude'}"
    path.write_text(json.dumps(rec))
    assert feedback.incident_v2(rec)["agent_counts"] == {"claude": 0, "codex": 0, "omp": 0, "unknown": 4}
    assert feedback.record("friction", "tasks", message="incorrect output", agent="codex") == fp
    [upgraded] = feedback.incidents()
    assert upgraded["count"] == 5 and upgraded["agent"] == "codex"
    assert upgraded["agent_counts"] == {"claude": 0, "codex": 1, "omp": 0, "unknown": 4}


@pytest.mark.parametrize("setting", ["DKIFY_AGENT", "CODEX_THREAD_ID", "CLAUDECODE", "OMP_SESSION_ID"])
def test_feedback_uses_existing_environment_detection(env, monkeypatch, setting):
    import os

    for key in list(os.environ):
        if key.startswith("CODEX_") or key in {"DKIFY_AGENT", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "OMP", "OMP_SESSION_ID"}:
            monkeypatch.delenv(key)
    expected = {"DKIFY_AGENT": "codex", "CODEX_THREAD_ID": "codex", "CLAUDECODE": "claude", "OMP_SESSION_ID": "omp"}[setting]
    monkeypatch.setenv(setting, "codex" if setting == "DKIFY_AGENT" else "present")
    feedback.record("friction", "tasks", message="incorrect output")
    assert feedback.incidents()[0]["agent"] == expected


def test_v2_export_is_safe_allowlisted_and_v1_stays_default(env, project, monkeypatch, capsys, plain_emit):
    from dkify import usage, validate

    key = "sk-ant-FAKE-not-a-real-key-0000"
    malicious = f"{project}/private-{key}"
    monkeypatch.setenv("DKIFY_AGENT", malicious)
    assert cli.main(["feedback", "add", "--command", f"tasks {project}/secret {key}", "private-summary"]) == 0
    [rec] = feedback.incidents()
    assert rec["agent"] == "unknown" and malicious not in json.dumps(rec)
    # A tampered or older store cannot introduce untrusted keys or inflate the total.
    rec["agent_counts"] = {malicious: 50, "codex": 1, "claude": True, "omp": -2}
    feedback._save(feedback.store() / f"{rec['fp']}.json", rec)
    capsys.readouterr()
    assert cli.main(["--json", "feedback", "incidents", "--schema", "dk.incident.v2"]) == 0
    out, err = capsys.readouterr()
    assert not err
    [row] = [json.loads(line) for line in out.splitlines()]
    schema = json.loads((Path(__file__).resolve().parents[2] / "schemas/dk.incident.v2.json").read_text())
    assert usage.problems(row, schema) == []
    assert usage.problems({**row, "agent_counts": {**row["agent_counts"], malicious: 1}}, schema)
    assert usage.problems({**row, "agent_counts": {**row["agent_counts"], "codex": -1}}, schema)
    assert usage.problems({**row, "agent_counts": {"codex": 1}}, schema)
    assert row["schema"] == "dk.incident.v2"
    assert row["agent_counts"] == {"claude": 0, "codex": 1, "omp": 0, "unknown": 0}
    assert sum(row["agent_counts"].values()) == row["count"]
    assert not validate.is_secret(out) and str(project) not in out and project.name not in out
    assert "private-summary" not in out and malicious not in out
    assert not {"summary", "traceback", "detail", "project", "projects", "agent"} & set(row)
    assert cli.main(["--json", "feedback", "incidents"]) == 0
    assert json.loads(capsys.readouterr().out) == feedback.incident(rec)
    assert "agent_counts" not in feedback.incident(rec)


def test_a_slow_hook_records_the_measured_time_the_budget_and_the_load(monkeypatch, tmp_path):
    """#836: the record said only 'over 80 ms'; the numbers are what make it diagnosable."""
    from dkify import feedback, hooks

    seen: dict = {}
    monkeypatch.setattr(feedback, "record", lambda kind, command, **kw: seen.update(kind=kind, command=command, **kw))
    hooks.slow_hook("tag-gate", 130.4, 5.0, 0.0, tmp_path, "omp")
    assert seen["kind"] == "hook_slow" and seen["command"] == "hook tag-gate"
    assert seen["ms"] == 130 and seen["budget_ms"] == hooks.HOOK_BUDGET_MS
    assert "took 130 ms" in seen["message"] and f"budget {hooks.HOOK_BUDGET_MS} ms" in seen["message"]
    assert seen["load1"] is None or isinstance(seen["load1"], float)
    assert seen["agent"] == "omp" and seen["tag_commands_ms"] == 5
