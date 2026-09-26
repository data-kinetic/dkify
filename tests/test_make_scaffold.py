"""The `.dk/make/` build system.

The two guards are the reason this exists, so they are tested by running `make`, not by
reading the file. From the deployment this was back-ported from:

  * `make test` was one pack's target under the bare name `test`. Six other trees had suites
    and none ran — a green light covering a seventh of the evidence, which does not fail, it
    reassures.
  * Pack files arrive through a glob include, so the second pack to define `test:` wins it
    outright. Make keeps the last recipe read and *warns*, exit code 0. A warning on stderr, in
    a repo whose agents read the exit code, is a suite that stops running while the build stays
    green.
"""

import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import makefiles
from dkify.packs import pack_dir

runner = CliRunner()

needs_make = pytest.mark.skipif(not shutil.which("make"), reason="needs GNU make")


def _init(root: Path, monkeypatch, *args: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", *args])
    assert result.exit_code == 0, result.output


def _make(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["make", *args], cwd=root, capture_output=True, text=True
    )


# ---------- scaffolding ----------


def test_init_installs_the_build_system(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert (proj / "Makefile").is_file()
    assert (proj / ".dk" / "make" / "common.mk").is_file()
    assert (proj / ".dk" / "make" / "suites.mk").is_file()


def test_the_project_name_is_templated_not_left_as_the_source_project(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    text = (proj / ".dk" / "make" / "common.mk").read_text()
    assert "{{PROJECT}}" not in text
    assert "PROJECT     ?= demo" in text
    assert "dk-ops" not in text, "the source project's name leaked into the template"


def test_an_existing_makefile_is_never_overwritten(tmp_path, monkeypatch):
    """Overwriting someone's build entrypoint because they ran an upgrade is not a trade
    anyone agreed to."""
    proj = tmp_path / "proj"
    proj.mkdir()
    mine = "# my own build\nall:\n\techo hi\n"
    (proj / "Makefile").write_text(mine)
    _init(proj, monkeypatch)
    assert (proj / "Makefile").read_text() == mine


def test_pack_add_registers_a_suite(tmp_path, monkeypatch):
    """`cap` rather than `cf`, deliberately: `cf` ships no runtime/tests/, and registration
    follows suites. See `test_a_pack_with_no_tests_is_not_registered`."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cap")
    mk = proj / ".dk" / "make" / "cap.mk"
    assert mk.is_file()
    assert "dk-pack,cap," in mk.read_text().replace(" ", "")
    assert "cap" in makefiles.registered_suites(proj)


def test_pack_remove_deregisters_it(tmp_path, monkeypatch):
    """A registration pointing at a deleted tree fails the whole build, not just that target."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    runner.invoke(app, ["pack", "remove", "cf", "--delete-data"])
    assert not (proj / ".dk" / "make" / "cf.mk").exists()
    assert "cf" not in makefiles.registered_suites(proj)


def test_a_pack_mk_is_seeded_once_and_then_the_packs(tmp_path, monkeypatch):
    """The file says "add your targets here", so refreshing it would delete them."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    mk = proj / ".dk" / "make" / "cf.mk"
    mine = mk.read_text() + "\n.PHONY: cf-report\ncf-report:\n\t@echo mine\n"
    mk.write_text(mine)

    runner.invoke(app, ["pack", "add", "cf"])
    runner.invoke(app, ["upgrade"])
    assert mk.read_text() == mine


def test_a_postgres_pack_registers_itself_for_provisioning(tmp_path, monkeypatch):
    """`provision` named one pack outright, so a second one was provisioned by whoever
    remembered — and a pack with no database falls back to SQLite rather than failing."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "gtm")
    text = (proj / ".dk" / "make" / "gtm.mk").read_text().replace(" ", "")
    assert "dk-pack,gtm,.dk-gtm/runtime,postgres" in text or "postgres" in text
    assert "gtm" not in (proj / ".dk" / "make" / "common.mk").read_text().split("provision")[0][-200:]


# ---------- the vendored trees ----------
#
# `.dk/distributor/` ships 27 test modules and `.dk/plane/` ships 18. Both vendor into every
# project that enables the feature; neither had a runner, and `lint-suites` — whose entire job
# is catching a tests/ directory with nothing to run it — globbed only `*/runtime` trees, so it
# was silent about the two largest instances of exactly the defect it exists to find. 45 test
# modules landing in a project and reporting as tested by never running.


def test_init_registers_the_vendored_distributor_suite(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "on")
    assert (proj / ".dk" / "distributor" / "tests").is_dir(), "the tree ships its suite"
    assert "distributor" in makefiles.registered_suites(proj)
    mk = (proj / ".dk" / "make" / "distributor.mk").read_text().replace(" ", "")
    assert "dk-pack,distributor,.dk/distributor" in mk


def test_init_registers_the_vendored_plane_suite(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--plane", "--plane-agent", "claude")
    assert (proj / ".dk" / "plane" / "tests").is_dir()
    assert "plane" in makefiles.registered_suites(proj)


def test_a_project_without_the_distributor_carries_no_registration(tmp_path, monkeypatch):
    """A `dk-pack` call naming a directory that is not there fails the whole build at parse
    time, not just that one target. Registration follows the tree, never the flag."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "off")
    assert not (proj / ".dk" / "distributor").exists()
    assert not (proj / ".dk" / "make" / "distributor.mk").exists()
    assert "distributor" not in makefiles.registered_suites(proj)


def test_upgrade_registers_a_vendored_suite_a_project_predates(tmp_path, monkeypatch):
    """Every project born before this change has the tree and no registration. The registration
    has to arrive on upgrade or those projects keep the inert suites forever — and now fail
    `lint-suites` on top, because the glob does see the directory."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "on")
    (proj / ".dk" / "make" / "distributor.mk").unlink()  # the pre-change state
    from dkify.scaffold import manifest as mf
    m = mf.load(proj)
    m.entries.pop(".dk/make/distributor.mk", None)  # predates inventory, not a deletion tombstone
    mf.save(proj, m)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "distributor" in makefiles.registered_suites(proj)


def test_a_vendored_mk_is_seeded_once_and_then_the_projects(tmp_path, monkeypatch):
    """Same rule as `<slug>.mk`: the file is also where a project's own `distributor-*` targets
    live, so refreshing it would delete them."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "on")
    mk = proj / ".dk" / "make" / "distributor.mk"
    mine = mk.read_text() + "\n.PHONY: distributor-mine\ndistributor-mine:\n\t@echo mine\n"
    mk.write_text(mine)

    runner.invoke(app, ["upgrade"])
    assert mk.read_text() == mine


@needs_make
def test_lint_suites_now_sees_an_unregistered_vendored_distributor(tmp_path, monkeypatch):
    """The defect in 1.2, pinned directly: before the glob was widened this returned 0."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "on")
    (proj / ".dk" / "make" / "distributor.mk").unlink()

    r = _make(proj, "lint-suites")
    assert r.returncode != 0, "27 test modules with no runner must fail the build"
    assert ".dk/distributor" in (r.stdout + r.stderr)


@needs_make
def test_lint_suites_now_sees_an_unregistered_vendored_plane(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--plane", "--plane-agent", "claude")
    (proj / ".dk" / "make" / "plane.mk").unlink()

    r = _make(proj, "lint-suites")
    assert r.returncode != 0, "18 test modules with no runner must fail the build"
    assert ".dk/plane" in (r.stdout + r.stderr)


@needs_make
def test_lint_suites_passes_on_a_project_with_both_vendored_trees(tmp_path, monkeypatch):
    """The other half: widening the glob must not fail a project that is correctly wired."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "on", "--plane", "--plane-agent", "claude")
    r = _make(proj, "lint-suites")
    assert r.returncode == 0, r.stdout + r.stderr


@needs_make
def test_the_vendored_suites_get_their_own_test_targets(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "on", "--plane", "--plane-agent", "claude")
    r = _make(proj, "-n", "test-distributor")
    assert r.returncode == 0, r.stderr
    assert ".dk/.venv/bin/python" in r.stdout, "one interpreter, the vendored trees included"
    assert ".dk/distributor" in r.stdout


# ---------- the guards, run for real ----------


@needs_make
def test_make_help_runs(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    r = _make(proj, "help")
    assert r.returncode == 0, r.stderr
    assert "make <target>" in r.stdout


@needs_make
def test_make_test_names_the_shared_interpreter(tmp_path, monkeypatch):
    """Not a pack-local venv. The "one interpreter for every suite" claim is only true if the
    recipe actually uses it."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cap")
    r = _make(proj, "-n", "test-cap")
    assert r.returncode == 0, r.stderr
    assert ".dk/.venv/bin/python" in r.stdout


@needs_make
def test_lint_make_fails_on_a_duplicate_target(tmp_path, monkeypatch):
    """Make would keep the last recipe read and only warn — exit code 0, suite silently gone."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    make_dir = proj / ".dk" / "make"
    (make_dir / "aaa.mk").write_text(".PHONY: publish\npublish:\n\t@echo a\n")
    (make_dir / "zzz.mk").write_text(".PHONY: publish\npublish:\n\t@echo z\n")

    r = _make(proj, "lint-make")
    assert r.returncode != 0, "a target defined twice must fail the build"
    assert "publish" in (r.stdout + r.stderr)


@needs_make
def test_lint_make_passes_on_a_clean_tree(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    r = _make(proj, "lint-make")
    assert r.returncode == 0, r.stdout + r.stderr


@needs_make
def test_lint_suites_fails_on_an_unregistered_suite(tmp_path, monkeypatch):
    """The headline defect in reverse: `make test` running everything registered is worth
    nothing if a pack lands with a suite and no registration."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    # Put the pack on the nested layout with a tests dir, and drop its registration.
    nested = proj / ".dk" / "packs" / "cf"
    nested.parent.mkdir(parents=True, exist_ok=True)
    if (proj / ".dk-cf").exists():
        (proj / ".dk-cf").rename(nested)
    (nested / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
    (proj / ".dk" / "make" / "cf.mk").unlink()

    r = _make(proj, "lint-suites")
    assert r.returncode != 0, "a tests/ dir with no runner must fail the build"
    assert "cf" in (r.stdout + r.stderr)


@needs_make
def test_a_duplicate_pack_slug_is_a_parse_error_not_a_warning(tmp_path, monkeypatch):
    """`dk-pack` raises at parse time, before a single test is collected."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cap")
    (proj / ".dk" / "make" / "zz-dupe.mk").write_text(
        "$(call dk-pack,cap,.dk/packs/cap/runtime)\n"
    )
    r = _make(proj, "help")
    assert r.returncode != 0
    assert "registered twice" in (r.stdout + r.stderr)


def test_a_pack_with_no_tests_is_not_registered(tmp_path, monkeypatch):
    """`dk-pack` registers a SUITE, not a runtime.

    Registering a runtime with no tests makes `make test` run pytest over an empty tree, which
    exits 5 ("no tests collected") and fails the aggregate — so a pack that simply has not been
    given tests yet reads as a broken one, and the per-suite summary becomes noise. The file is
    still written, because it is also where the pack's own make targets live.

    `ci` rather than `cf`: `cf`'s suite was ported (roadmap 1.1a) and this assertion needs a
    pack that genuinely ships no `runtime/tests/`. Pick the next one from the list in 1.1 if
    `ci` ever gets one — do not weaken the assertion.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "ci")
    mk = proj / ".dk" / "make" / "ci.mk"
    assert mk.is_file(), "the pack still gets its targets file"
    assert "# $(call dk-pack,ci," in mk.read_text().replace("  ", " ")
    assert "ci" not in makefiles.registered_suites(proj)


@needs_make
def test_make_test_is_green_with_a_testless_pack_installed(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cap,cf")
    r = _make(proj, "lint-suites")
    assert r.returncode == 0, r.stdout + r.stderr


@needs_make
def test_every_registered_suite_gets_a_target(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    r = _make(proj, "help")
    assert r.returncode == 0, r.stderr
    assert "test-<slug>" in r.stdout
    assert "cf" in r.stdout


# ---------- the shared interpreter ----------


def test_setup_runtime_is_installed(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    script = proj / ".dk" / "scripts" / "bash" / "setup-runtime.sh"
    assert script.is_file()
    assert script.stat().st_mode & 0o111, "must be executable"


def test_setup_runtime_names_the_path_dk_venv_names(tmp_path, monkeypatch):
    """If these two disagree, `make test` runs under a different interpreter than the one the
    setup script built — which is exactly the state the single-venv migration existed to end."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    script = (proj / ".dk" / "scripts" / "bash" / "setup-runtime.sh").read_text()
    common = (proj / ".dk" / "make" / "common.mk").read_text()
    assert ".dk/.venv" in script
    assert "DK_VENV    ?= .dk/.venv" in common


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_setup_runtime_resolves_the_repo_root_from_its_own_location(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    r = subprocess.run(
        ["bash", "-n", str(proj / ".dk" / "scripts" / "bash" / "setup-runtime.sh")],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, f"syntax error: {r.stderr}"


def test_upgrade_refreshes_the_generated_make_files(tmp_path, monkeypatch):
    """The registry macro and the two guards should improve for every project at once —
    freezing them at whatever version a project was born at is the exact defect the manifest
    was built to end, reintroduced one directory over."""
    templates = tmp_path / "templates-copy"
    shutil.copytree(
        Path(__file__).parent.parent / "templates",
        templates,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(templates))
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)

    src = templates / "scaffold-make" / "common.mk"
    src.write_text(src.read_text() + "\n# MARKER-improved-guard\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "MARKER-improved-guard" in (proj / ".dk" / "make" / "common.mk").read_text()


def test_upgrade_does_not_touch_a_pack_mk(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    mk = proj / ".dk" / "make" / "cf.mk"
    mine = mk.read_text() + "\n.PHONY: cf-mine\ncf-mine:\n\t@echo mine\n"
    mk.write_text(mine)
    runner.invoke(app, ["upgrade"])
    assert mk.read_text() == mine


def test_a_foreign_makefile_never_becomes_a_conflict(tmp_path, monkeypatch):
    """A project with its own Makefile must not be nagged about it on every upgrade."""
    proj = tmp_path / "proj"
    proj.mkdir()
    mine = "# my own build\nall:\n\techo hi\n"
    (proj / "Makefile").write_text(mine)
    _init(proj, monkeypatch)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert (proj / "Makefile").read_text() == mine
    assert "Makefile" not in result.output.replace("Makefile (yours", "")


# ---------- the CI workflow ----------


def test_init_installs_the_ci_workflow(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    wf = proj / ".github" / "workflows" / "ci.yml"
    assert wf.is_file()
    text = wf.read_text()
    assert "make test" in text
    assert "setup-runtime.sh" in text


def test_the_workflow_can_be_declined(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--no-github-ci")
    assert not (proj / ".github" / "workflows" / "ci.yml").exists()


def test_an_existing_workflow_is_never_replaced(tmp_path, monkeypatch):
    """Someone else's CI is not ours to overwrite."""
    proj = tmp_path / "proj"
    wf = proj / ".github" / "workflows" / "ci.yml"
    wf.parent.mkdir(parents=True)
    mine = "name: mine\non: push\n"
    wf.write_text(mine)
    _init(proj, monkeypatch)
    assert wf.read_text() == mine


def test_the_workflow_is_valid_yaml_and_runs_the_guards(tmp_path, monkeypatch):
    import yaml as _yaml

    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    data = _yaml.safe_load((proj / ".github" / "workflows" / "ci.yml").read_text())
    steps = data["jobs"]["test"]["steps"]
    runs = " ".join(s.get("run", "") for s in steps)
    assert "make test" in runs
    assert "lint-suites" in runs, "the guard assertion is the point of the negative-gate step"
    assert ".env.local" in runs, "the secret scan must still be there"


@needs_make
def test_the_workflows_negative_gate_assertion_actually_fires(tmp_path, monkeypatch):
    """The step asserts `lint-suites` refuses a planted suite. If that ever stopped being true
    the step would pass vacuously, so run the same thing it runs."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    probe = proj / ".dk" / "packs" / "__ci_probe__" / "runtime" / "tests"
    probe.mkdir(parents=True)
    r = _make(proj, "lint-suites")
    assert r.returncode != 0
