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
