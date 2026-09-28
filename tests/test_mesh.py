"""Tests for dkify mesh — cross-project coordination primitive."""

import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dataclasses import replace

from dkify import mesh
from dkify.mesh import DEFAULT_GH_REMOTE, DEFAULT_HANDOFF_EXPIRY_DAYS, mesh_app, mesh_config, set_mesh_config
from dkify.mesh.backends import GitBackend, LocalBackend
from dkify.mesh.backends.local import TRAILER
from dkify.mesh.records import (
    MeshDecision,
    MeshHandoff,
    MeshProject,
    MeshStatus,
    decision_slug,
    is_stale,
    utc_now,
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


# ---------- the storage layer ----------
#
# These were written against twelve module-level functions in `dkify/mesh/__init__.py`.
# Those are gone: they were a second implementation of reads the backends already did,
# they could only ever see a filesystem mesh, and one of them dated a status by the
# status file's MTIME. Each behaviour worth keeping is re-asserted here against
# `LocalBackend`, and the mtime one is now asserted the way it actually breaks — across
# a clone.


def _local(tmp_path, tag="default") -> LocalBackend:
    backend = LocalBackend(tmp_path / "mesh")
    backend.ensure(tag)
    return backend


def _publish(backend, name, *, days_ago=0, tag="default") -> MeshProject:
    """Enroll and publish, optionally as though it happened `days_ago`.

    The backdating is done to the FILE rather than passed to `put_status`, because
    `put_status` stamps `updated_at` itself — a project must not be able to backdate its
    own status. What is on disk here is exactly what a publish that long ago left behind.
    """
    project = MeshProject(name=name, tag=tag)
    backend.enroll(project)
    backend.put_status(MeshStatus(project=name, tag=tag, branch="main"))
    if days_ago:
        path = backend.root / "projects" / tag / f"{name}.md"
        stamp = (utc_now() - timedelta(days=days_ago)).isoformat()
        path.write_text(
            re.sub(r"^updated_at:.*$", f"updated_at: '{stamp}'", path.read_text(), flags=re.M)
        )
    return project


def test_mesh_root_respects_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_MESH_DIR", str(tmp_path / "custom"))
    assert mesh.mesh_root() == tmp_path / "custom"


def test_ensure_is_idempotent(tmp_path):
    backend = LocalBackend(tmp_path / "mesh")
    backend.ensure("t1")
    backend.ensure("t1")  # second call must not raise
    root = tmp_path / "mesh"
    assert (root / "projects" / "t1").is_dir()
    assert (root / "handoffs" / "t1" / "open").is_dir()
    assert (root / "handoffs" / "t1" / "closed").is_dir()
    assert (root / "decisions" / "t1").is_dir()
    assert (root / "mesh.yaml").is_file()


def test_attribution_trailer_on_every_write(tmp_path):
    backend = _local(tmp_path)
    _publish(backend, "p")
    handoff = backend.open_handoff(MeshHandoff(id="", frm="p", to="q", topic="topic", body="b"))
    decision = MeshDecision(
        slug=decision_slug(date.today(), "Title"), title="Title", decided_on=date.today()
    )
    backend.create_decision(decision)

    written = [
        tmp_path / "mesh" / "projects" / "default" / "p.md",
        tmp_path / "mesh" / "handoffs" / "default" / "open" / f"{handoff.id}.md",
        tmp_path / "mesh" / "decisions" / "default" / f"{decision.slug}.md",
    ]
    for path in written:
        assert TRAILER in path.read_text(), path
        assert path.read_text().count(TRAILER) == 1, path


def test_tag_isolation(tmp_path):
    backend = LocalBackend(tmp_path / "mesh")
    for tag in ("tumeke", "alchemy"):
        backend.ensure(tag)
    _publish(backend, "dkify", tag="tumeke")
    _publish(backend, "dk-core", tag="alchemy")

    assert [p.name for p in backend.list_projects("tumeke")] == ["dkify"]
    assert [p.name for p in backend.list_projects("alchemy")] == ["dk-core"]


def test_re_enrolling_replaces_the_record_but_keeps_enrolled_at(tmp_path):
    """Re-enrolment is how a stale remote gets corrected, so it replaces.

    `enrolled_at` is the exception: `records.is_stale` falls back to it when a project has
    never published, so a project that re-enrolled every morning would look permanently
    fresh without ever saying anything.
    """
    backend = _local(tmp_path)
    first = backend.enroll(
        MeshProject(name="proj", repo_remote="git@example.com:o/old.git", agents=("claude",))
    )
    second = backend.enroll(
        MeshProject(name="proj", repo_remote="git@example.com:o/new.git", agents=("goose",))
    )
    assert second.repo_remote == "git@example.com:o/new.git"
    assert second.agents == ("goose",)
    assert second.enrolled_at == first.enrolled_at


def test_a_handoff_moves_from_open_to_closed(tmp_path):
    backend = _local(tmp_path)
    opened = backend.open_handoff(
        MeshHandoff(id="", frm="dkify", to="dk-alchemy", topic="auth-contract", body="need X")
    )
    closed = backend.close_handoff(opened.id, "dk-alchemy", "auth shipped in #42")
    assert closed.state == "closed"
    assert closed.close_reason == "auth shipped in #42"
    root = tmp_path / "mesh" / "handoffs" / "default"
    assert not (root / "open" / f"{opened.id}.md").exists()
    assert (root / "closed" / f"{opened.id}.md").exists()


# ---------- the bug this file exists to pin ----------


def test_staleness_survives_a_clone(tmp_path):
    """A clone resets every mtime. Staleness must not notice.

    This is the whole reason the legacy readers were deleted. `list_projects` aged a
    status by its FILE mtime, and `on-git` means the mesh IS a clone — git writes every
    file at checkout time. So the first `doctor` run on a new machine looked at a mesh
    full of current work and reported every project in it as stale on the same morning,
    which is precisely when the diagnostic most needed to be believed.
    """
    origin = tmp_path / "origin"
    backend = LocalBackend(origin)
    backend.ensure()
    _publish(backend, "fresh", days_ago=0)
    _publish(backend, "ancient", days_ago=40)

    def _stale_names(b) -> set[str]:
        return {
            p.name
            for p in b.list_projects()
            if is_stale(p, b.get_status(p.name), stale_days=7)
        }

    before = _stale_names(backend)
    assert before == {"ancient"}

    subprocess.run(["git", "init", "-q", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "-C", str(origin), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(origin), "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "mesh"],
        check=True,
    )
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)

    # The premise: the clone's files are all brand new on disk.
    ages = {
        p.stat().st_mtime for p in (clone / "projects" / "default").glob("*.md")
    }
    assert len(ages) >= 1
    assert min(ages) > (datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()

    assert _stale_names(GitBackend(clone, project="fresh")) == before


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
    monkeypatch.setenv("DK_ORG_SLUG", "acme")
    monkeypatch.setattr("dkify.dkos.resolve_org_slug", lambda *a, **kw: ("acme", True))  # no network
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
