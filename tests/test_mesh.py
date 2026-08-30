"""Tests for dkify mesh — cross-project coordination primitive."""

import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify import mesh
from dkify.mesh import (
    ATTRIBUTION_TRAILER,
    DEFAULT_GH_REMOTE,
    DEFAULT_HANDOFF_EXPIRY_DAYS,
    MeshRemoteError,
    create_decision,
    close_handoff,
    describe_handoff,
    ensure_mesh,
    list_handoffs,
    list_open_handoffs,
    list_projects,
    mesh_app,
    mesh_config,
    open_handoff,
    read_registry,
    read_status,
    remote_failure_message,
    respond_handoff,
    set_mesh_config,
    status_path,
    upsert_project,
    write_registry,
    write_status,
)

runner = CliRunner()


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _make_project(path: Path, name: str = "my-project", *, mesh_mode: str = "on-local",
                  tag: str = "default") -> Path:
    """Create a minimal dkified project with a mesh config block."""
    dk = path / ".dk"
    dk.mkdir(parents=True, exist_ok=True)
    cfg = {
        "name": name,
        "ai": ["claude"],
        "version": "0.2.0",
        "mesh": {
            "mode": mesh_mode,
            "tag": tag,
            "remote": None,
            "stale_days": 7,
            "session_start_hook": False,
        },
    }
    (dk / "config.yaml").write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))
    return path


def _age_handoff(path: Path, days: float) -> Path:
    """Backdate a handoff's `**Opened**` stamp, leaving its mtime at NOW.

    That combination is not artificial: it is exactly what a freshly cloned coordinator repo
    looks like, since git rewrites every mtime at checkout. Any expiry rule that reads mtime
    passes a naive test and reports the whole backlog as brand new on a colleague's machine.
    """
    stamp = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.write_text(re.sub(r"\*\*Opened\*\*: \S+", f"**Opened**: {stamp}", path.read_text()))
    return path


@pytest.fixture
def mesh_env(tmp_path, monkeypatch):
    """Isolate mesh dir + cwd to tmp_path."""
    project = tmp_path / "project"
    project.mkdir()
    _git_init(project)
    _make_project(project)
    mesh_dir = tmp_path / "mesh"
    monkeypatch.setenv("DK_MESH_DIR", str(mesh_dir))
    monkeypatch.chdir(project)
    return {"project": project, "mesh_dir": mesh_dir}


# ---------- pure function tests ----------

def test_mesh_root_respects_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_MESH_DIR", str(tmp_path / "custom"))
    assert mesh.mesh_root() == tmp_path / "custom"


def test_ensure_mesh_is_idempotent(tmp_path):
    root = tmp_path / "mesh"
    ensure_mesh(root, "t1")
    ensure_mesh(root, "t1")  # second call must not raise
    assert (root / "projects" / "t1").is_dir()
    assert (root / "handoffs" / "t1" / "open").is_dir()
    assert (root / "handoffs" / "t1" / "closed").is_dir()
    assert (root / "decisions" / "t1").is_dir()
    assert (root / "mesh.yaml").is_file()
    assert (root / "README.md").is_file()


def test_write_and_read_status_round_trip(tmp_path):
    root = tmp_path / "mesh"
    data = {
        "updated": "2026-04-16T01:00:00Z",
        "repo": "/repo",
        "branch": "main",
        "active_spec": ".dk/specs/001-foo/",
        "stage": "Stage 2 of foo",
        "notes": "some notes",
    }
    path = write_status(root, "default", "proj", data)
    assert path.exists()
    status = read_status(root, "default", "proj")
    assert status is not None
    assert "Stage 2 of foo" in status["body"]
    assert ATTRIBUTION_TRAILER in status["body"]


def test_attribution_trailer_on_every_write(tmp_path):
    root = tmp_path / "mesh"
    # status
    s = write_status(root, "default", "p", {"updated": "2026-04-16T00:00:00Z"})
    assert ATTRIBUTION_TRAILER in s.read_text()
    # handoff
    h = open_handoff(root, "default", "p", "q", "topic", "body")
    assert ATTRIBUTION_TRAILER in h.read_text()
    # decision
    d = create_decision(root, "default", "Title", "body", ["p"])
    assert ATTRIBUTION_TRAILER in d.read_text()
    # trailer appears exactly once
    assert h.read_text().count(ATTRIBUTION_TRAILER) == 1


def test_tag_isolation(tmp_path):
    root = tmp_path / "mesh"
    write_status(root, "tumeke", "dkify", {"updated": "2026-04-16T00:00:00Z"})
    write_status(root, "alchemy", "dk-core", {"updated": "2026-04-16T00:00:00Z"})

    tumeke_projects = [p["name"] for p in list_projects(root, "tumeke")]
    alchemy_projects = [p["name"] for p in list_projects(root, "alchemy")]
    assert tumeke_projects == ["dkify"]
    assert alchemy_projects == ["dk-core"]


def test_stale_detection(tmp_path):
    root = tmp_path / "mesh"
    path = write_status(root, "default", "old", {"updated": "2000-01-01T00:00:00Z"})
    # force mtime way in the past
    old_epoch = 946684800  # 2000-01-01
    import os
    os.utime(path, (old_epoch, old_epoch))

    entries = list_projects(root, "default", stale_days=7)
    assert len(entries) == 1
    assert entries[0]["stale"] is True


def test_open_and_close_handoff(tmp_path):
    root = tmp_path / "mesh"
    opened = open_handoff(root, "default", "dkify", "dk-alchemy", "auth-contract", "need X")
    assert opened.exists()
    assert opened.parent.name == "open"
    assert "**Status**: open" in opened.read_text()

    closed = close_handoff(root, "default", opened, "auth shipped in #42")
    assert closed.exists()
    assert closed.parent.name == "closed"
    assert not opened.exists()
    body = closed.read_text()
    assert "**Status**: closed" in body
    assert "auth shipped in #42" in body


def test_respond_appends_before_trailer(tmp_path):
    root = tmp_path / "mesh"
    opened = open_handoff(root, "default", "a", "b", "topic", "need X")
    respond_handoff(opened, "b", "started looking into it")
    body = opened.read_text()
    assert "started looking into it" in body
    # Response must appear before the attribution trailer
    resp_idx = body.find("started looking into it")
    trailer_idx = body.find(ATTRIBUTION_TRAILER)
    assert 0 < resp_idx < trailer_idx


def test_list_handoffs_filter_by_project(tmp_path):
    root = tmp_path / "mesh"
    open_handoff(root, "default", "a", "b", "x", "")
    open_handoff(root, "default", "c", "d", "y", "")
    involving_b = list_handoffs(root, "default", project="b")
    assert len(involving_b) == 1
    assert "x" in involving_b[0].name


def test_decision_is_append_only(tmp_path):
    root = tmp_path / "mesh"
    create_decision(root, "default", "shared auth v2", "body", ["a", "b"])
    with pytest.raises(FileExistsError):
        create_decision(root, "default", "shared auth v2", "other body", ["a", "b"])


def test_upsert_project_merges(tmp_path):
    root = tmp_path / "mesh"
    ensure_mesh(root, "default")
    upsert_project(root, "default", "proj", {"path": "/a", "enrolled_at": "t1"})
    upsert_project(root, "default", "proj", {"last_published": "t2"})
    reg = read_registry(root)
    proj = reg["tags"]["default"]["projects"]["proj"]
    assert proj["path"] == "/a"
    assert proj["enrolled_at"] == "t1"
    assert proj["last_published"] == "t2"


# ---------- CLI tests ----------

def test_cli_init_local(mesh_env):
    result = runner.invoke(mesh_app, ["init", "--mode", "on-local",
                                      "--path", str(mesh_env["mesh_dir"])])
    assert result.exit_code == 0, result.output
    assert mesh_env["mesh_dir"].is_dir()
    assert (mesh_env["mesh_dir"] / "mesh.yaml").is_file()


def test_cli_init_off_is_noop(mesh_env):
    result = runner.invoke(mesh_app, ["init", "--mode", "off"])
    assert result.exit_code == 0
    assert not mesh_env["mesh_dir"].exists()


def test_cli_init_gh_default_uses_coordinator_url(mesh_env, monkeypatch):
    called = {}

    def fake_clone(remote, dest):
        called["remote"] = remote
        called["dest"] = dest
        Path(dest).mkdir(parents=True, exist_ok=True)
        (Path(dest) / ".git").mkdir()

    monkeypatch.setattr(mesh, "git_clone", fake_clone)
    result = runner.invoke(mesh_app, ["init", "--mode", "on-gh-default"])
    assert result.exit_code == 0, result.output
    assert called["remote"] == DEFAULT_GH_REMOTE


def test_cli_init_gh_custom_requires_remote(mesh_env):
    result = runner.invoke(mesh_app, ["init", "--mode", "on-gh-custom"])
    assert result.exit_code != 0


def test_cli_publish_writes_scoped_path(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local",
                             "--path", str(mesh_env["mesh_dir"])])
    result = runner.invoke(mesh_app, ["publish", "--notes", "hello"])
    assert result.exit_code == 0, result.output
    expected = mesh_env["mesh_dir"] / "projects" / "default" / "my-project.md"
    assert expected.is_file()
    assert "hello" in expected.read_text()


def test_cli_handoff_and_close(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local",
                             "--path", str(mesh_env["mesh_dir"])])
    r1 = runner.invoke(mesh_app, ["handoff", "dk-alchemy", "auth",
                                  "--body", "need X"])
    assert r1.exit_code == 0, r1.output
    open_files = list((mesh_env["mesh_dir"] / "handoffs" / "default" / "open").glob("*.md"))
    assert len(open_files) == 1

    r2 = runner.invoke(mesh_app, ["close", str(open_files[0]),
                                  "--reason", "done"])
    assert r2.exit_code == 0, r2.output
    assert not open_files[0].exists()
    closed_files = list((mesh_env["mesh_dir"] / "handoffs" / "default" / "closed").glob("*.md"))
    assert len(closed_files) == 1


def test_cli_decision_writes_and_refuses_duplicate(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local",
                             "--path", str(mesh_env["mesh_dir"])])
    r1 = runner.invoke(mesh_app, ["decision", "shared auth v2",
                                  "--projects", "dkify,dk-alchemy",
                                  "--body", "use JWT"])
    assert r1.exit_code == 0, r1.output
    r2 = runner.invoke(mesh_app, ["decision", "shared auth v2",
                                  "--body", "nope"])
    assert r2.exit_code != 0


def test_cli_check_off_mode_is_noop(mesh_env):
    # Flip mesh mode to off
    set_mesh_config(mesh_env["project"], mode="off")
    r = runner.invoke(mesh_app, ["check"])
    assert r.exit_code == 0
    assert "off" in r.output.lower()


def test_cli_check_flags_stale(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local",
                             "--path", str(mesh_env["mesh_dir"])])
    # Create a stale peer
    p = write_status(mesh_env["mesh_dir"], "default", "peer", {"updated": "2000-01-01T00:00:00Z"})
    import os
    old_epoch = 946684800
    os.utime(p, (old_epoch, old_epoch))

    r = runner.invoke(mesh_app, ["check"])
    assert r.exit_code == 0
    assert "STALE" in r.output
    assert "peer" in r.output


def test_cli_status_brief(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local",
                             "--path", str(mesh_env["mesh_dir"])])
    write_status(mesh_env["mesh_dir"], "default", "peer", {"updated": mesh._now_iso()})
    r = runner.invoke(mesh_app, ["status", "--brief"])
    assert r.exit_code == 0
    assert "peer" in r.output


def test_enroll_flips_session_start_hook(mesh_env, monkeypatch):
    runner.invoke(mesh_app, ["init", "--mode", "on-local",
                             "--path", str(mesh_env["mesh_dir"])])
    # Switch project to a non-off mode so enroll proceeds
    set_mesh_config(mesh_env["project"], mode="on-local")

    # Stub claude integration so enroll doesn't require full scaffold
    import dkify.agents.claude as claude_mod

    class _FakeIntegration:
        def scaffold_extras(self, project_root):
            pass

    monkeypatch.setattr(claude_mod, "ClaudeIntegration", _FakeIntegration)

    r = runner.invoke(mesh_app, ["enroll"])
    assert r.exit_code == 0, r.output
    cfg = mesh_config(mesh_env["project"])
    assert cfg["session_start_hook"] is True

    reg = read_registry(mesh_env["mesh_dir"])
    assert "my-project" in reg["tags"]["default"]["projects"]


# ---------- 4.3: the coordinator remote is configuration, not one org's URL ----------

def test_default_remote_falls_back_to_shipped_value_for_pre_existing_projects(mesh_env):
    """A project scaffolded before `mesh.default_remote` existed must behave exactly as before."""
    cfg = mesh_config(mesh_env["project"])
    assert cfg["default_remote"] == DEFAULT_GH_REMOTE


def test_null_remote_in_config_does_not_become_the_resolved_default_remote(mesh_env):
    """`init` writes `remote: None`; a null must never reach `git clone` as the remote."""
    set_mesh_config(mesh_env["project"], remote=None, default_remote=None)
    cfg = mesh_config(mesh_env["project"])
    assert cfg["default_remote"] == DEFAULT_GH_REMOTE


def test_config_default_remote_overrides_the_shipped_coordinator(mesh_env, monkeypatch):
    """on-gh-default sent every other organisation at a repo they cannot read."""
    set_mesh_config(mesh_env["project"], default_remote="https://example.com/our-mesh.git")
    called = {}

    def fake_clone(remote, dest):
        called["remote"] = remote
        Path(dest).mkdir(parents=True, exist_ok=True)
        (Path(dest) / ".git").mkdir()

    monkeypatch.setattr(mesh, "git_clone", fake_clone)
    result = runner.invoke(mesh_app, ["init", "--mode", "on-gh-default"])
    assert result.exit_code == 0, result.output
    assert called["remote"] == "https://example.com/our-mesh.git"


def test_explicit_remote_flag_beats_the_configured_default_remote(mesh_env, monkeypatch):
    set_mesh_config(mesh_env["project"], default_remote="https://example.com/our-mesh.git")
    called = {}
    monkeypatch.setattr(mesh, "git_clone",
                        lambda remote, dest: called.__setitem__("remote", remote))
    runner.invoke(mesh_app, ["init", "--mode", "on-gh-default",
                             "--remote", "https://example.com/typed.git"])
    assert called["remote"] == "https://example.com/typed.git"


def test_git_clone_failure_raises_mesh_remote_error_not_calledprocesserror(tmp_path):
    """A private-repo refusal is an expected outcome; it must not surface as a subprocess crash."""
    with pytest.raises(MeshRemoteError) as exc:
        mesh.git_clone(str(tmp_path / "definitely-not-a-repo"), tmp_path / "dest")
    assert "definitely-not-a-repo" in exc.value.remote


def test_clone_runs_non_interactively_so_init_cannot_hang_on_a_password_prompt(tmp_path, monkeypatch):
    """A credential prompt inside a scaffold run is invisible and reads as a hang."""
    seen = {}

    def fake_run(cmd, **kwargs):
        seen.update(kwargs.get("env") or {})
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(mesh.subprocess, "run", fake_run)
    mesh.git_clone("https://example.com/private.git", tmp_path / "dest")
    assert seen.get("GIT_TERMINAL_PROMPT") == "0"


def test_clone_failure_message_names_the_remote_and_how_to_change_it(mesh_env, monkeypatch):
    """The failure used to be a raw git error during init — the least diagnosable moment."""
    def boom(remote, dest):
        raise MeshRemoteError(remote, dest, "ERROR: Repository not found.\n")

    monkeypatch.setattr(mesh, "git_clone", boom)
    result = runner.invoke(mesh_app, ["init", "--mode", "on-gh-default"])
    assert result.exit_code == 1
    assert DEFAULT_GH_REMOTE in result.output
    assert "mesh.default_remote" in result.output
    assert "on-gh-custom" in result.output
    assert "Traceback" not in result.output


def test_custom_remote_failure_does_not_blame_the_shipped_default(tmp_path):
    """"You typed the wrong URL" and "a default sent you somewhere private" are different problems."""
    typed = remote_failure_message("https://example.com/mine.git", tmp_path, "denied",
                                   is_default=False)
    shipped = remote_failure_message(DEFAULT_GH_REMOTE, tmp_path, "denied", is_default=True)
    assert "mesh.default_remote" not in typed
    assert "mesh.default_remote" in shipped
    assert "https://example.com/mine.git" in typed


# ---------- 4.4: read-only participation ----------

def test_read_only_is_a_flag_not_a_fifth_mode(mesh_env):
    """Adding modes would break every `mode == ...` comparison in init/upgrade/doctor."""
    assert mesh.VALID_MODES == ("off", "on-local", "on-gh-default", "on-gh-custom")
    assert mesh_config(mesh_env["project"])["read_only"] is False


def test_read_only_project_refuses_to_publish_and_says_how_to_enroll(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--path", str(mesh_env["mesh_dir"])])
    set_mesh_config(mesh_env["project"], read_only=True)
    r = runner.invoke(mesh_app, ["publish", "--notes", "hi"])
    assert r.exit_code == 1
    assert "read-only" in r.output.lower()
    assert "mesh enroll" in r.output
    assert not (mesh_env["mesh_dir"] / "projects" / "default" / "my-project.md").exists()


def test_read_only_project_can_still_read_peer_status(mesh_env):
    """The whole point: orient on a new machine BEFORE enrolling and writing."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--path", str(mesh_env["mesh_dir"])])
    write_status(mesh_env["mesh_dir"], "default", "peer", {"updated": mesh._now_iso()})
    set_mesh_config(mesh_env["project"], read_only=True)
    r = runner.invoke(mesh_app, ["status"])
    assert r.exit_code == 0, r.output
    assert "peer" in r.output
    assert "read-only" in r.output


def test_read_only_refuses_every_mutating_verb(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--path", str(mesh_env["mesh_dir"])])
    opened = open_handoff(mesh_env["mesh_dir"], "default", "peer", "my-project", "x", "body")
    set_mesh_config(mesh_env["project"], read_only=True)

    for argv in (
        ["handoff", "peer", "topic", "--body", "b"],
        ["respond", str(opened), "-m", "on it"],
        ["close", str(opened), "-r", "done"],
        ["decision", "some title", "--body", "b"],
    ):
        r = runner.invoke(mesh_app, argv)
        assert r.exit_code == 1, f"{argv[0]} was allowed to write: {r.output}"
        assert "mesh enroll" in r.output
    assert opened.exists()  # nothing was moved or rewritten


def test_enroll_clears_read_only_so_the_refusal_advice_is_not_a_loop(mesh_env, monkeypatch):
    """Every refusal points at `mesh enroll`; if enroll left the flag set, that is a dead end."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--path", str(mesh_env["mesh_dir"])])
    set_mesh_config(mesh_env["project"], read_only=True)

    import dkify.agents.claude as claude_mod

    class _FakeIntegration:
        def scaffold_extras(self, project_root):
            pass

    monkeypatch.setattr(claude_mod, "ClaudeIntegration", _FakeIntegration)

    r = runner.invoke(mesh_app, ["enroll"])
    assert r.exit_code == 0, r.output
    assert mesh_config(mesh_env["project"])["read_only"] is False
    assert runner.invoke(mesh_app, ["publish", "--notes", "now writing"]).exit_code == 0


def test_init_read_only_flag_is_recorded_in_the_project_config(mesh_env):
    r = runner.invoke(mesh_app, ["init", "--mode", "on-local",
                                 "--path", str(mesh_env["mesh_dir"]), "--read-only"])
    assert r.exit_code == 0, r.output
    assert mesh_config(mesh_env["project"])["read_only"] is True


def test_read_only_sync_pulls_but_never_pushes(mesh_env, monkeypatch):
    """A read-only participant on on-gh-* still needs peer state, and still must not publish."""
    (mesh_env["mesh_dir"] / ".git").mkdir(parents=True)
    set_mesh_config(mesh_env["project"], mode="on-gh-default", read_only=True)
    calls = []
    monkeypatch.setattr(mesh, "git_pull", lambda dest: calls.append("pull"))
    monkeypatch.setattr(mesh, "git_commit_push", lambda dest, msg: calls.append("push"))

    r = runner.invoke(mesh_app, ["sync"])
    assert r.exit_code == 0, r.output
    assert calls == ["pull"]


# ---------- 4.4: handoff expiry ----------

def test_handoff_expiry_defaults_when_absent_from_config(mesh_env):
    assert mesh_config(mesh_env["project"])["handoff_expiry_days"] == DEFAULT_HANDOFF_EXPIRY_DAYS


def test_expired_handoff_is_reported_expired_and_left_in_open(tmp_path):
    """Deleting somebody's unanswered request is worse than showing it as stale."""
    root = tmp_path / "mesh"
    opened = _age_handoff(open_handoff(root, "default", "a", "b", "x", "need X"), days=45)
    entry = describe_handoff(opened, expiry_days=30)
    assert entry["expired"] is True
    assert opened.exists()
    assert opened.parent.name == "open"
    assert "**Status**: open" in opened.read_text()


def test_expiry_reads_body_timestamps_so_a_fresh_clone_does_not_reset_the_clock(tmp_path):
    """git rewrites mtimes at checkout; an mtime-based rule calls the whole backlog brand new."""
    root = tmp_path / "mesh"
    opened = _age_handoff(open_handoff(root, "default", "a", "b", "x", ""), days=60)
    mtime = datetime.fromtimestamp(opened.stat().st_mtime, tz=timezone.utc)
    assert (datetime.now(timezone.utc) - mtime).total_seconds() < 60  # mtime says "just now"
    assert describe_handoff(opened, expiry_days=30)["expired"] is True


def test_a_response_resets_the_expiry_clock(tmp_path):
    """The defect is "nobody answered", not "this has been around a while"."""
    root = tmp_path / "mesh"
    opened = _age_handoff(open_handoff(root, "default", "a", "b", "x", ""), days=60)
    respond_handoff(opened, "b", "picking this up")
    entry = describe_handoff(opened, expiry_days=30)
    assert entry["expired"] is False
    assert entry["responses"] == 1
    assert entry["from"] == "a" and entry["to"] == "b"


def test_expiry_window_is_configurable(mesh_env):
    root = mesh_env["mesh_dir"]
    opened = _age_handoff(open_handoff(root, "default", "a", "my-project", "x", ""), days=10)
    assert describe_handoff(opened, expiry_days=30)["expired"] is False

    set_mesh_config(mesh_env["project"], handoff_expiry_days=3)
    cfg = mesh_config(mesh_env["project"])
    assert cfg["handoff_expiry_days"] == 3
    r = runner.invoke(mesh_app, ["check"])
    assert "EXPIRED" in r.output


def test_check_distinguishes_live_from_expired_handoffs(mesh_env):
    """An unanswered six-week-old request read identically to this morning's."""
    root = mesh_env["mesh_dir"]
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--path", str(root)])
    _age_handoff(open_handoff(root, "default", "peer", "my-project", "old-ask", ""), days=45)
    open_handoff(root, "default", "peer", "my-project", "fresh-ask", "")

    r = runner.invoke(mesh_app, ["check"])
    assert r.exit_code == 0, r.output
    old_line = next(ln for ln in r.output.splitlines() if "old-ask" in ln)
    fresh_line = next(ln for ln in r.output.splitlines() if "fresh-ask" in ln)
    assert "EXPIRED" in old_line
    assert "OPEN" in fresh_line and "EXPIRED" not in fresh_line


def test_status_keeps_expired_handoffs_visible_under_their_own_heading(mesh_env):
    root = mesh_env["mesh_dir"]
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--path", str(root)])
    _age_handoff(open_handoff(root, "default", "peer", "my-project", "old-ask", ""), days=45)

    r = runner.invoke(mesh_app, ["status"])
    assert r.exit_code == 0, r.output
    assert "old-ask" in r.output
    assert "EXPIRED" in r.output


def test_list_open_handoffs_sorts_live_before_expired(tmp_path):
    root = tmp_path / "mesh"
    _age_handoff(open_handoff(root, "default", "a", "b", "old", ""), days=45)
    open_handoff(root, "default", "a", "b", "new", "")
    names = [e["name"] for e in list_open_handoffs(root, "default", expiry_days=30)]
    assert names[0].endswith("new")
    assert names[-1].endswith("old")


def test_prune_leaves_expired_open_handoffs_alone(mesh_env):
    """`prune` files away resolved traffic; it must never touch an unanswered request."""
    root = mesh_env["mesh_dir"]
    opened = _age_handoff(open_handoff(root, "default", "peer", "my-project", "old-ask", ""),
                          days=90)
    r = runner.invoke(mesh_app, ["prune", "--days", "1"])
    assert r.exit_code == 0, r.output
    assert opened.exists()
