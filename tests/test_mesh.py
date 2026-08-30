"""Tests for dkify mesh — cross-project coordination primitive."""

import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dataclasses import replace

from dkify import mesh
from dkify.mesh.backends import LocalBackend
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
#
# The commands moved to `dkify.mesh.cli` in v1.0 and route through a backend. What they
# do is unchanged; how they reach storage is not, and these tests are rewritten against
# the new surface. Every behaviour asserted below was asserted before — read-only as a
# way station, the coordinator remote being configuration rather than one org's URL, the
# expiry window being configurable — and each is kept because it was worth keeping.


def _cfg(project: Path) -> dict:
    return yaml.safe_load((project / ".dk" / "config.yaml").read_text())


def test_cli_init_local(mesh_env):
    result = runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    assert result.exit_code == 0, result.output
    assert mesh_env["mesh_dir"].is_dir()
    assert (mesh_env["mesh_dir"] / "mesh.yaml").is_file()


def test_cli_init_records_the_mode(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    assert _cfg(mesh_env["project"])["mesh"]["mode"] == "on-local"


def test_the_old_mode_names_are_still_accepted(mesh_env, monkeypatch):
    """`on-gh-default` and `on-gh-custom` only ever differed in where the remote came
    from, which is a config question rather than a mode. Kept as aliases so an existing
    project's config keeps working."""
    monkeypatch.setattr("dkify.mesh.backends.git.clone", lambda remote, dest: dest.mkdir(parents=True, exist_ok=True))
    result = runner.invoke(mesh_app, ["init", "--mode", "on-gh-default"])
    assert result.exit_code == 0, result.output
    assert _cfg(mesh_env["project"])["mesh"]["mode"] == "on-git"


def test_an_unknown_mode_is_refused(mesh_env):
    result = runner.invoke(mesh_app, ["init", "--mode", "sideways"])
    assert result.exit_code == 1
    assert "Unknown mode" in result.output


def test_cli_publish_then_read_back(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    result = runner.invoke(mesh_app, ["publish", "--notes", "working on auth"])
    assert result.exit_code == 0, result.output

    status = runner.invoke(mesh_app, ["status"])
    assert "my-project" in status.output


def test_publish_can_finally_say_what_it_is_blocked_on(mesh_env):
    """The renderer always had these two fields and no flag ever set them, so every
    status ever published rendered `_none_` for both."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    result = runner.invoke(
        mesh_app, ["publish", "--blocking-on", "dk-web", "--blocked-by-us", "dk-api"]
    )
    assert result.exit_code == 0, result.output

    backend = LocalBackend(mesh_env["mesh_dir"])
    status = backend.get_status("my-project")
    assert status.blocking_on == ("dk-web",)
    assert status.blocked_by_us == ("dk-api",)


def test_cli_handoff_and_close(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    opened = runner.invoke(mesh_app, ["handoff", "dk-web", "needs a schema", "--body", "details"])
    assert opened.exit_code == 0, opened.output

    backend = LocalBackend(mesh_env["mesh_dir"])
    handoff = backend.list_handoffs(state="open")[0]
    assert handoff.to == "dk-web"

    closed = runner.invoke(mesh_app, ["close", handoff.id, "--reason", "done"])
    assert closed.exit_code == 0, closed.output
    assert backend.get_handoff(handoff.id).state == "closed"


def test_cli_respond_appends(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    runner.invoke(mesh_app, ["handoff", "dk-web", "a question"])
    backend = LocalBackend(mesh_env["mesh_dir"])
    handoff = backend.list_handoffs(state="open")[0]

    assert runner.invoke(mesh_app, ["respond", handoff.id, "-m", "looking"]).exit_code == 0
    assert [r.message for r in backend.get_handoff(handoff.id).responses] == ["looking"]


def test_cli_decision_is_create_only_and_a_repeat_is_not_an_error(mesh_env):
    """The predecessor raised FileExistsError, which made a caller handle an exception
    for a retry that changed nothing."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    first = runner.invoke(mesh_app, ["decision", "Use Postgres", "--projects", "a,b"])
    assert first.exit_code == 0, first.output
    assert "recorded" in first.output

    again = runner.invoke(mesh_app, ["decision", "Use Postgres"])
    assert again.exit_code == 0, again.output
    assert "already recorded" in again.output


def test_cli_with_mode_off_refuses_rather_than_doing_nothing(mesh_env):
    """A command that runs against a disabled mesh and silently does nothing is worse
    than one that says it is disabled."""
    runner.invoke(mesh_app, ["init", "--mode", "off"])
    result = runner.invoke(mesh_app, ["check"])
    assert result.exit_code == 1
    assert "off" in result.output


def test_cli_status_brief_is_one_digest_line(mesh_env):
    """It runs in a SessionStart hook. The predecessor answered it by opening every
    handoff file and substring-scanning each one, every time."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    runner.invoke(mesh_app, ["publish", "--notes", "n"])
    result = runner.invoke(mesh_app, ["status", "--brief"])
    assert result.exit_code == 0, result.output
    assert "mesh[default]" in result.output
    assert "project(s)" in result.output
    assert "handoff(s)" in result.output


def test_cli_check_reports_the_backend_and_its_health(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    result = runner.invoke(mesh_app, ["check"])
    assert result.exit_code == 0, result.output
    assert "local" in result.output
    assert "ok" in result.output


def test_enroll_flips_session_start_hook(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    assert _cfg(mesh_env["project"])["mesh"]["session_start_hook"] is True


def test_enroll_records_the_portable_identity(mesh_env):
    """`repo_path` is different on every machine; the remote is not."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    project = LocalBackend(mesh_env["mesh_dir"]).list_projects()[0]
    assert project.name == "my-project"
    assert project.repo_path == str(mesh_env["project"])


# ---------- the coordinator remote is configuration, not one org's URL ----------


def test_default_remote_falls_back_to_the_shipped_value(mesh_env):
    assert mesh_config(mesh_env["project"])["default_remote"] == DEFAULT_GH_REMOTE


def test_config_default_remote_overrides_the_shipped_coordinator(mesh_env, monkeypatch):
    """`--mesh-mode on-git` used to send anyone else's project at a repository they
    cannot write to, and the failure surfaced as a raw git error during init."""
    seen = {}

    def fake_clone(remote, dest):
        seen["remote"] = remote
        dest.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr("dkify.mesh.backends.git.clone", fake_clone)
    config_path = mesh_env["project"] / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["mesh"]["default_remote"] = "https://example.com/our-mesh.git"
    config_path.write_text(yaml.dump(config))

    runner.invoke(mesh_app, ["init", "--mode", "on-git"])
    assert seen["remote"] == "https://example.com/our-mesh.git"


def test_explicit_remote_flag_beats_the_configured_default(mesh_env, monkeypatch):
    seen = {}

    def fake_clone(remote, dest):
        seen["remote"] = remote
        dest.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr("dkify.mesh.backends.git.clone", fake_clone)
    runner.invoke(mesh_app, ["init", "--mode", "on-git", "--remote", "https://example.com/mine.git"])
    assert seen["remote"] == "https://example.com/mine.git"


def test_a_clone_failure_names_the_remote_and_how_to_change_it(mesh_env, monkeypatch):
    from dkify.mesh.backends.git import GitError

    def fail(remote, dest):
        raise GitError(f"could not clone the mesh coordinator at {remote}\n  --remote <url>")

    monkeypatch.setattr("dkify.mesh.backends.git.clone", fail)
    result = runner.invoke(mesh_app, ["init", "--mode", "on-git",
                                      "--remote", "https://example.com/private.git"])
    assert result.exit_code == 1
    assert "example.com/private.git" in result.output
    assert "--remote" in result.output


# ---------- read-only participation ----------


def test_read_only_is_a_flag_not_a_fifth_mode(mesh_env):
    """Folding it into the mode enum would double it and break every
    `mode == "on-local"` comparison in the tree."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--read-only"])
    mesh_cfg = _cfg(mesh_env["project"])["mesh"]
    assert mesh_cfg["mode"] == "on-local"
    assert mesh_cfg["read_only"] is True


def test_a_read_only_project_can_read_but_not_publish(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--read-only"])
    assert runner.invoke(mesh_app, ["status"]).exit_code == 0

    refused = runner.invoke(mesh_app, ["publish", "--notes", "n"])
    assert refused.exit_code == 1
    # Read-only is a WAY STATION, so the refusal names the command that clears it.
    assert "enroll" in refused.output


@pytest.mark.parametrize(
    "argv",
    [
        ["publish", "--notes", "n"],
        ["handoff", "other", "topic"],
        ["decision", "A decision"],
    ],
)
def test_read_only_refuses_every_mutating_verb(mesh_env, argv):
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--read-only"])
    result = runner.invoke(mesh_app, argv)
    assert result.exit_code == 1
    assert "read-only" in result.output.lower()


def test_enroll_clears_read_only_so_the_advice_is_not_a_loop(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local", "--read-only"])
    assert runner.invoke(mesh_app, ["enroll"]).exit_code == 0
    assert _cfg(mesh_env["project"])["mesh"]["read_only"] is False
    assert runner.invoke(mesh_app, ["publish", "--notes", "n"]).exit_code == 0


# ---------- handoff expiry ----------


def test_the_expiry_window_is_configurable(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    runner.invoke(mesh_app, ["handoff", "dk-web", "old thing"])

    backend = LocalBackend(mesh_env["mesh_dir"])
    handoff = backend.list_handoffs(state="open")[0]
    aged = replace(handoff, opened_at=datetime.now(timezone.utc) - timedelta(days=10))
    backend._write_handoff(aged)

    config_path = mesh_env["project"] / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["mesh"]["handoff_expiry_days"] = 5
    config_path.write_text(yaml.dump(config))

    result = runner.invoke(mesh_app, ["check"])
    assert "expired" in result.output


def test_check_distinguishes_live_from_expired(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    runner.invoke(mesh_app, ["handoff", "dk-web", "fresh one"])

    result = runner.invoke(mesh_app, ["check"])
    assert "1 open" in result.output
    assert "gone quiet" not in result.output


def test_prune_is_a_dry_run_by_default(mesh_env):
    """A handoff belongs to whoever opened it. Closing one says it no longer matters —
    not a thing to do to somebody else's record without showing the list first."""
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    runner.invoke(mesh_app, ["handoff", "dk-web", "quiet one"])

    backend = LocalBackend(mesh_env["mesh_dir"])
    handoff = backend.list_handoffs(state="open")[0]
    backend._write_handoff(
        replace(handoff, opened_at=datetime.now(timezone.utc) - timedelta(days=60))
    )

    result = runner.invoke(mesh_app, ["prune", "--days", "30"])
    assert result.exit_code == 0, result.output
    assert "would be closed" in result.output
    assert backend.get_handoff(handoff.id).state == "open", "a dry run closed a handoff"

    applied = runner.invoke(mesh_app, ["prune", "--days", "30", "--apply"])
    assert applied.exit_code == 0, applied.output
    assert backend.get_handoff(handoff.id).state == "closed"


# ---------- migration ----------


def test_migrate_dry_run_lists_what_would_move_and_writes_nothing(mesh_env, monkeypatch):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    runner.invoke(mesh_app, ["enroll"])
    runner.invoke(mesh_app, ["publish", "--notes", "n"])
    runner.invoke(mesh_app, ["handoff", "dk-web", "a topic"])
    runner.invoke(mesh_app, ["decision", "A decision"])

    monkeypatch.setenv("DK_API_TOKEN", "tok")
    monkeypatch.setenv("DK_ORG_ID", "org_1")
    result = runner.invoke(mesh_app, ["migrate", "--to", "http", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "project" in result.output and "handoff" in result.output and "decision" in result.output
    assert "nothing was written" in result.output
    # And the source is untouched.
    assert _cfg(mesh_env["project"])["mesh"]["mode"] == "on-local"


def test_migrate_refuses_a_target_it_does_not_support(mesh_env):
    runner.invoke(mesh_app, ["init", "--mode", "on-local"])
    result = runner.invoke(mesh_app, ["migrate", "--to", "carrier-pigeon"])
    assert result.exit_code == 1
