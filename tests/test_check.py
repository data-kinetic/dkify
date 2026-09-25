"""Tests for dkify check command."""

import os
import subprocess

from typer.testing import CliRunner

from dkify.cli import app
from tests.conftest import make_fake_venv

runner = CliRunner()


def _git_init(path):
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _fake_venv(project_root):
    """Stand in for a fully built `.dk/.venv` on a project `init` did not (offline in this
    suite) build.

    DK-OS-v3, fix round 1: `dkify check` FAILs a venv-bound gate (one that references
    `.dk/.venv`/`DK_VENV`, or runs through `gate-changed.sh`) whose tool is not an
    executable file at `$venv/bin/<tool>` — no PATH fallback. The default scaffold's
    ruff/mypy/pytest gates are exactly this shape, so every test here that checks an
    otherwise-clean scaffold stands up a venv WITH those three tools first — see
    `test_check_fails_when_a_gate_needs_the_missing_venv` and its neighbours below for the
    cases that exercise the FAIL path itself.
    """
    make_fake_venv(project_root)


def test_check_no_dk_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 1
    assert ".dk/" in result.output


def test_check_after_init(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    _fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0
    assert "checks passed" in result.output


def test_check_verbose(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    _fake_venv(tmp_path)
    result = runner.invoke(app, ["check", "--verbose"])
    assert result.exit_code == 0
    assert "OK" in result.output


def test_check_flags_stale_mesh_project(tmp_path, monkeypatch):
    """When mesh.mode is enabled, check reports stale peer statuses."""
    import re
    from datetime import timedelta

    from dkify.mesh.backends import LocalBackend
    from dkify.mesh.records import MeshProject, MeshStatus, utc_now

    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    runner.invoke(app, [
        "init", "test-project", "--ai", "claude", "--profile", "full", "--no-git",
        "--no-interactive", "--mesh-mode", "on-local",
    ])

    mesh_dir = tmp_path / "mesh"
    monkeypatch.setenv("DK_MESH_DIR", str(mesh_dir))

    # A stale peer — aged by BACKDATING THE RECORD, not by touching the file's mtime.
    # `check` used to read staleness off mtime, which is unrecoverable on a git-backed
    # mesh: the clone rewrites every timestamp, so the fixture and the field disagree.
    backend = LocalBackend(mesh_dir)
    backend.ensure()
    backend.enroll(MeshProject(name="peer"))
    backend.put_status(MeshStatus(project="peer", branch="main"))
    status_file = mesh_dir / "projects" / "default" / "peer.md"
    stamp = (utc_now() - timedelta(days=400)).isoformat()
    status_file.write_text(
        re.sub(r"^updated_at:.*$", f"updated_at: '{stamp}'", status_file.read_text(), flags=re.M)
    )

    r = runner.invoke(app, ["check"])
    assert "STALE" in r.output
    assert "peer" in r.output


def test_the_mesh_tag_is_not_eaten_by_rich(tmp_path, monkeypatch):
    """`mesh[default]` is a rich style tag as far as rich is concerned.

    The unescaped form renders as the word `mesh` with the tag silently gone, which is how
    the same line already shipped broken once in `mesh status --brief`. Twice is a pattern,
    so it gets a test.
    """
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    runner.invoke(app, [
        "init", "test-project", "--ai", "claude", "--profile", "full", "--no-git",
        "--no-interactive", "--mesh-mode", "on-local",
    ])
    monkeypatch.setenv("DK_MESH_DIR", str(tmp_path / "mesh"))
    runner.invoke(app, ["mesh", "enroll"])
    runner.invoke(app, ["mesh", "publish"])

    assert "mesh[default]" in runner.invoke(app, ["check"]).output


def test_check_ok_when_mesh_off(tmp_path, monkeypatch):
    """Default mesh.mode=off produces no mesh lines in check output."""
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    r = runner.invoke(app, ["check"])
    assert "STALE" not in r.output
    assert "mesh/" not in r.output.lower() or "mesh-" in r.output.lower()


def test_check_finds_a_nested_layout_pack(tmp_path, monkeypatch):
    """THE BUG: check resolved packs as `.dk-{slug}` only.

    Packs have resolved from `.dk/packs/<slug>/` since the layout moved, and `pack.pack_dir()`
    has supported both all along — but `check` spelled one layout inline. So every project on
    the current layout was told all of its packs were missing, and a check that reports a false
    failure on a correct project is a check people learn to scroll past.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "cf"])

    # `init` now creates `.dk/packs/`, so the pack is born nested and there is nothing to
    # migrate. This block used to rename `.dk-cf/` here, "exactly as the real consolidation
    # did" — necessary only because a fresh project always landed on the legacy layout.
    nested = tmp_path / ".dk" / "packs" / "cf"
    assert nested.is_dir()
    assert not (tmp_path / ".dk-cf").exists()

    result = runner.invoke(app, ["check"])
    # No "in config but ... missing" warning: the pack was resolved where it actually is.
    assert "missing" not in result.output.lower(), result.output
    # And it was resolved well enough to read its requirements — cf declares PLAID_*, which are
    # unset in a test environment, so those warnings are the positive evidence that the pack's
    # manifest was found. (The `OK ... installed` line is suppressed while env vars are unset.)
    assert "pack 'cf': env var unset: PLAID_CLIENT_ID" in result.output


def test_check_reports_a_pack_in_both_layouts_without_crashing(tmp_path, monkeypatch):
    """`pack_dir` refuses to guess between two copies; `check` must surface that, not raise."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "cf"])

    # `init` installs nested now, so the *second* copy is the legacy sibling. (This used to
    # plant the nested copy alongside an init that produced a sibling — same half-migrated
    # state, opposite direction.)
    assert (tmp_path / ".dk" / "packs" / "cf").is_dir()
    legacy = tmp_path / ".dk-cf"
    legacy.mkdir(parents=True, exist_ok=True)
    (legacy / "config.yaml").write_text("name: cf\n")
    _fake_venv(tmp_path)

    result = runner.invoke(app, ["check"])
    assert result.exception is None, f"check raised: {result.exception!r}"
    assert "both layouts" in result.output


def test_check_updates_reports_up_to_date_after_init(tmp_path, monkeypatch):
    """A fresh init has nothing behind: check --updates reports up to date."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    _fake_venv(tmp_path)
    result = runner.invoke(app, ["check", "--updates"])
    assert result.exit_code == 0
    assert "Updates available" in result.output
    assert ("Up to date" in result.output) or ("0 file(s) behind" in result.output)


def test_check_updates_detects_a_newer_template(tmp_path, monkeypatch):
    """A template change in a newer dkify makes the untouched install show as behind —
    the offline manifest-vs-template comparison, no network."""
    import shutil

    from dkify.scaffold.init import _find_templates_dir

    # A "templates tree" we control: the real one, copied so we can mutate it.
    real = _find_templates_dir()
    trees = tmp_path / "templates"
    shutil.copytree(real, trees)

    monkeypatch.setenv("DK_TEMPLATES_DIR", str(trees))
    proj = tmp_path / "proj"
    proj.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(proj)
    _git_init(proj)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    _fake_venv(proj)

    # ship a NEWER create-new-feature.sh in the (copied) templates tree
    script = trees / "scripts" / "create-new-feature.sh"
    script.write_text(script.read_text() + "\n# newer template marker\n")
    result = runner.invoke(app, ["check", "--updates"])
    assert result.exit_code == 0
    assert "create-new-feature.sh" in result.output


def test_upgrades_scan_scaffolded(tmp_path, monkeypatch):
    """`dkify upgrades scan` reports the per-repo drift count."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "repo-a", "--ai", "claude", "--profile", "dev", "--no-git"])
    result = runner.invoke(app, ["upgrades", "scan", "."])
    assert "fixes available across deployments" in result.output
    assert result.exit_code in (0, 1)  # 0 up-to-date, 1 when a fix is pending


def test_check_flags_a_stale_command_body_and_fails(tmp_path, monkeypatch):
    """#43 + D024. `check` used to be an existence check — a SKILL.md from three versions
    ago passed identically to a current one (the 91/91 mystery). Now the expected body is
    rendered and compared byte-for-byte: STALE appears in the output, names the remedy
    (`dkify upgrade`, NOT --adopt), and FAILS the exit code."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])

    skill = tmp_path / ".claude" / "skills" / "dk-specify" / "SKILL.md"
    assert skill.is_file()
    skill.write_text(skill.read_text() + "\n# an old hand-edit that is not the render\n")

    result = runner.invoke(app, ["check"])
    assert result.exit_code == 1, result.output
    assert "STALE" in result.output
    assert "dkify upgrade" in result.output
    assert "adopt" not in result.output, "the remedy must not bless stale bytes as canonical"


def test_check_does_not_flag_a_fresh_rendered_command(tmp_path, monkeypatch):
    """A freshly rendered command matches its expected body byte-for-byte."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git"])
    _fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    assert "STALE" not in result.output


# ---------- DK-OS-v3: check FAILs a gate that cannot resolve because .dk/.venv is missing ----------


def test_check_fails_when_a_gate_needs_the_missing_venv(tmp_path, monkeypatch):
    """The default scaffold's `pytest` gate resolves through `${DK_VENV:-.dk/.venv}`. A fresh
    project built with `--no-runtime` (or offline, as this whole suite is) has no venv, so
    every gate that resolves through it is unusable — `dkify implement`/`swarm`/dkd would
    report `gate_unavailable` on the first task. `check` must FAIL loudly rather than let
    that surprise happen later, and must name the fix (`setup-runtime.sh`)."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'p'\n")  # Python gates (#269)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--no-runtime"])
    assert not (tmp_path / ".dk" / ".venv").exists()

    result = runner.invoke(app, ["check"])

    assert result.exit_code != 0, result.output
    assert "FAIL" in result.output
    assert "setup-runtime.sh" in result.output


def test_check_is_quiet_when_no_gate_needs_the_venv(tmp_path, monkeypatch):
    """A project whose gates never mention `.dk/.venv` (e.g. every gate is a go/npm command)
    must not be told to build a Python venv it does not need."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--no-runtime"])
    assert not (tmp_path / ".dk" / ".venv").exists()

    (tmp_path / ".dk" / "gates.yaml").write_text(
        "gates:\n"
        "  - name: govet\n"
        '    command: "go vet ./..."\n'
        "    must_exit: 0\n"
        "    timeout_s: 60\n"
    )

    result = runner.invoke(app, ["check"])

    assert "FAIL" not in result.output
    assert "setup-runtime.sh" not in result.output
    assert result.exit_code == 0, result.output


def test_check_fails_on_an_empty_venv(tmp_path, monkeypatch):
    """Fix round 1's core bug: `.dk/.venv` existing as a bare, empty directory used to print
    "OK gates resolve" — the code fell through to a PATH-based `shutil.which` check instead
    of asking whether the gate's OWN tool was actually there. An empty venv is not a built
    one; `check` must FAIL and exit non-zero."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'p'\n")  # Python gates (#269)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--no-runtime"])
    (tmp_path / ".dk" / ".venv").mkdir(parents=True)
    assert not any((tmp_path / ".dk" / ".venv").iterdir()), "the fixture must be genuinely empty"

    result = runner.invoke(app, ["check"])

    assert result.exit_code != 0, result.output
    assert "FAIL" in result.output
    assert "OK" not in result.output or "gates resolve" not in result.output


def test_check_is_quiet_when_the_venv_has_the_gate_tools(tmp_path, monkeypatch):
    """The default gates, with `.dk/.venv` actually built (ruff, mypy and pytest present as
    executables) — no FAIL, exit 0."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--no-runtime"])
    _fake_venv(tmp_path)

    result = runner.invoke(app, ["check"])

    assert "FAIL" not in result.output
    assert "setup-runtime.sh" not in result.output
    assert result.exit_code == 0, result.output
    assert "gates resolve" in result.output


def test_check_fails_ruff_and_mypy_gates_even_when_the_tool_is_on_path(tmp_path, monkeypatch):
    """`gate-changed.sh` (the ruff/mypy shape) has NO fallback to PATH — it hard-codes
    `${DK_VENV:-.dk/.venv}/bin`. A `ruff` found elsewhere on the tester's own PATH must not
    rescue a gate whose venv is entirely missing; that was the second half of the bug round 1
    fixed (preflight's own venv-bound classification missed `gate-changed.sh` commands)."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--no-runtime"])
    assert not (tmp_path / ".dk" / ".venv").exists()

    (tmp_path / ".dk" / "gates.yaml").write_text(
        "gates:\n"
        "  - name: ruff\n"
        '    command: "bash .dk/scripts/bash/gate-changed.sh ruff check"\n'
        "    must_exit: 0\n"
        "    timeout_s: 60\n"
        "  - name: mypy\n"
        '    command: "bash .dk/scripts/bash/gate-changed.sh mypy --strict"\n'
        "    must_exit: 0\n"
        "    timeout_s: 60\n"
    )
    fake_path_dir = tmp_path / "fakebin"
    fake_path_dir.mkdir()
    ruff_on_path = fake_path_dir / "ruff"
    ruff_on_path.write_text("#!/bin/sh\nexit 0\n")
    ruff_on_path.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_path_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    result = runner.invoke(app, ["check"])

    assert result.exit_code != 0, result.output
    assert "FAIL" in result.output
    assert "ruff" in result.output and "mypy" in result.output


# ---------- final review D4 + M2: the gate-config branches ----------


def _clean_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "test-project", "--ai", "claude", "--profile", "full", "--no-git", "--no-runtime"])
    _fake_venv(tmp_path)


def _summary_counts(output: str) -> tuple[int, int]:
    line = next(l for l in output.splitlines() if "checks passed" in l)
    passed, total = line.split()[0].split("/")
    return int(passed), int(total)


def test_check_fails_an_invalid_gates_yaml(tmp_path, monkeypatch):
    """D4. Every dispatch refuses on an invalid `.dk/gates.yaml` (GateConfigError), so
    `check` must not WARN and then say "all good": it is a FAIL, an issue, counted in the
    total without a pass, and a non-zero exit."""
    _clean_project(tmp_path, monkeypatch)
    before = _summary_counts(runner.invoke(app, ["check"]).output)
    (tmp_path / ".dk" / "gates.yaml").write_text(
        "gates:\n  - {name: a, command: 'true'}\n  - {name: a, command: 'true'}\n"
    )

    result = runner.invoke(app, ["check"])

    assert result.exit_code != 0, result.output
    assert "FAIL" in result.output and "gates.yaml" in result.output
    assert "all good" not in result.output
    assert "Gate names must be unique" in result.output.split("Issues found:")[1]
    passed, total = _summary_counts(result.output)
    assert total == before[1]
    assert passed == before[0] - 1


def test_a_crashing_gate_preflight_fails_and_its_message_is_not_rich_markup(tmp_path, monkeypatch):
    """M2. The `except Exception` branch: a broken `venv_findings` FAILs `check` (never
    crashes it), and the exception text is printed literally, not parsed as Rich markup."""
    _clean_project(tmp_path, monkeypatch)
    import dkify.pipeline.gates as gates_mod

    def boom(*args, **kwargs):
        raise RuntimeError("[bold]x[/bold] went wrong")

    monkeypatch.setattr(gates_mod, "venv_findings", boom)

    result = runner.invoke(app, ["check"])

    assert result.exit_code != 0, result.output
    assert "FAIL" in result.output
    assert "gate preflight: [bold]x[/bold] went wrong" in result.output
    issues = result.output.split("Issues found:")[1]
    assert "[bold]x[/bold] went wrong" in issues
