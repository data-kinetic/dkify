"""The command catalog and the profile that filters it.

Until v1.0 the answer to "what commands exist?" was a hardcoded list of tuples in
`scaffold/init.py`, and a command's body existed only as whatever had already been
rendered into some agent's directory. These tests pin the three properties that made
moving the declaration into the template worth doing.
"""

import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.agents import INTEGRATIONS
from dkify.cli import app
from tests.conftest import make_fake_venv
from dkify.commands import (
    CatalogError,
    DEFAULT_PROFILE,
    PROFILES,
    load_catalog,
    resolve,
    strip_frontmatter,
)
from dkify.config import read_config, resolve_profile
from dkify.scaffold.init import _find_templates_dir

runner = CliRunner()


@pytest.fixture
def catalog():
    return load_catalog(_find_templates_dir())


def _project(tmp_path, monkeypatch, *args):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", *args])
    assert result.exit_code == 0, result.output
    return tmp_path


# ---------- the catalog ----------

def test_every_template_declares_itself(catalog):
    """No command may rely on a list somewhere else to say what it is called."""
    for spec in catalog:
        assert spec.name.startswith("dk-"), spec.name
        assert spec.summary, f"{spec.name} has no summary"
        assert spec.profiles, f"{spec.name} is in no profile, so it is never installed"
        assert set(spec.profiles) <= set(PROFILES), spec.profiles


def test_the_body_the_catalog_hands_over_has_no_frontmatter(catalog):
    """THE DEFECT. `dk-stage` and `dk-mesh` shipped their own frontmatter, and Claude's
    renderer prepends one — so their generated SKILL.md carried two consecutive blocks and
    the second rendered as literal body text. Now the frontmatter IS the declaration and the
    catalog splits it off, so no body can arrive at a renderer still wearing one.
    """
    for spec in catalog:
        assert not spec.body.lstrip().startswith("---\n"), spec.name


@pytest.mark.parametrize("agent", list(INTEGRATIONS))
def test_no_agent_double_wraps_a_body_that_declares_itself(agent):
    """The guard belongs in every renderer, not just the ones whose format has frontmatter:
    a pack command or a hand-written body can arrive raw, and `command_body` is what makes
    the invariant hold for all of them rather than most.
    """
    raw = '---\nname: dk-x\nsummary: "s"\nprofiles: [dev]\n---\n\n## Body\n\ntext\n'
    rendered = INTEGRATIONS[agent]().render_command("dk-x", "s", raw)
    if agent not in ("claude", "codex"):
        assert "name: dk-x" not in rendered, f"{agent} passed the declaration through into output"
    assert rendered.count("profiles: [dev]") == 0


def test_strip_frontmatter_is_safe_on_a_body_without_any():
    data, body = strip_frontmatter("## User Input\n\nhello\n")
    assert data == {}
    assert body.startswith("## User Input")


def test_a_template_naming_itself_something_else_is_refused(tmp_path):
    d = tmp_path / "commands"
    d.mkdir()
    (d / "dk-real.md").write_text('---\nname: dk-other\nsummary: "s"\nprofiles: [dev]\n---\n\nbody\n')
    with pytest.raises(CatalogError, match="does not match filename"):
        load_catalog(tmp_path)


def test_a_template_in_no_profile_is_refused(tmp_path):
    d = tmp_path / "commands"
    d.mkdir()
    (d / "dk-x.md").write_text('---\nname: dk-x\nsummary: "s"\nprofiles: []\n---\n\nbody\n')
    with pytest.raises(CatalogError, match="no profiles"):
        load_catalog(tmp_path)


# ---------- profiles ----------

def test_the_profiles_nest(catalog):
    minimal = {s.name for s in resolve(catalog, "minimal")}
    dev = {s.name for s in resolve(catalog, "dev")}
    full = {s.name for s in resolve(catalog, "full")}
    assert minimal < dev < full
    assert full == {s.name for s in catalog}


def test_dev_leaves_out_exactly_what_needs_an_external_system(catalog):
    """`dev` is not "fewer commands", it is "no command that cannot do anything here". Each
    of these needs a Plane workspace, a mesh coordinator, or a Grafana stack to run at all.
    """
    dev = {s.name for s in resolve(catalog, "dev")}
    for name in ("dk-plane", "dk-business", "dk-bind", "dk-mesh", "dk-sweep"):
        assert name not in dev, f"{name} is in dev but has nothing to talk to"


def test_conductor_is_registered_under_dev(catalog):
    """FR-012. The conductor was shipped as a template (PR #49) but never registered — the
    catalog is the declaration, so a fresh `dev` install must resolve it like any other
    command."""
    dev = {s.name for s in resolve(catalog, "dev")}
    assert "dk-conductor" in dev, "dk-conductor is missing from the dev profile"


def test_an_override_names_a_real_command(catalog):
    with pytest.raises(CatalogError, match="not a command"):
        resolve(catalog, "dev", {"add": ["dk-nonexistent"]})


def test_remove_wins_over_add(catalog):
    """A name on both sides is contradictory; a stated order beats an arbitrary one."""
    out = {s.name for s in resolve(catalog, "full", {"add": ["dk-mesh"], "remove": ["dk-mesh"]})}
    assert "dk-mesh" not in out


# ---------- what actually lands on disk ----------

def test_init_installs_the_profiles_set_and_nothing_else(tmp_path, monkeypatch, catalog):
    root = _project(tmp_path, monkeypatch, "--profile", "dev")
    integration = INTEGRATIONS["claude"]()
    dev = {s.name for s in resolve(catalog, "dev")}
    for spec in catalog:
        exists = integration.command_path(root, spec.name).is_file()
        assert exists == (spec.name in dev), f"{spec.name}: on disk={exists}, in dev={spec.name in dev}"


def test_init_records_the_profile(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "--profile", "minimal")
    cfg = read_config(root)
    assert cfg["profile"] == "minimal"
    assert cfg["profile_overrides"] == {"add": [], "remove": []}


def test_the_default_profile_is_dev(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch)
    assert read_config(root)["profile"] == DEFAULT_PROFILE == "dev"


def test_init_ships_the_canonical_bodies(tmp_path, monkeypatch, catalog):
    """Fresh projects resolve canonical instructions from the wheel."""
    from dkify.command_bodies import body as resolve_body
    root = _project(tmp_path, monkeypatch, "--profile", "dev")
    assert not list((root / ".dk/commands").glob("*.md"))
    body = resolve_body(root, "dk-plan").text
    data, _ = strip_frontmatter(body)
    assert data["name"] == "dk-plan"
    assert "plan.md" in data["writes"]


def test_an_unknown_profile_is_refused(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--profile", "enormous"])
    assert result.exit_code == 1
    assert "Unknown profile" in result.output


def test_a_pre_profiles_project_resolves_to_full_not_dev():
    """A project scaffolded before profiles existed was installed with every command. If it
    resolved to the `dev` DEFAULT, the next `upgrade` would delete five commands it has been
    using — which is exactly the destruction the manifest engine exists to prevent.
    """
    legacy = {"name": "old", "ai": ["claude"], "version": "0.6.0"}
    assert resolve_profile(legacy)[0] == "full"
    assert resolve_profile({})[0] == DEFAULT_PROFILE


def test_check_does_not_report_a_dev_install_as_missing_commands(tmp_path, monkeypatch):
    """`check` must compare against the profile's set. Against the whole catalog it would
    report five missing commands on every developer machine, and a check that cries wolf is
    one people learn to skip.
    """
    _project(tmp_path, monkeypatch, "--profile", "dev")
    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP);
    # stand one in so this stays a test of the profile/command comparison, not of the
    # unrelated venv finding.
    make_fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    assert "dk-plane" not in result.output


def test_profile_show_lists_the_whole_catalog(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, "--profile", "dev")
    result = runner.invoke(app, ["profile", "show"])
    assert result.exit_code == 0, result.output
    assert "dk-plane" in result.output      # named, as a command you do not have
    assert "dk-plan" in result.output


def test_profile_add_records_an_override(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "--profile", "dev")
    result = runner.invoke(app, ["profile", "add", "dk-mesh"])
    assert result.exit_code == 0, result.output
    assert read_config(root)["profile_overrides"]["add"] == ["dk-mesh"]

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert INTEGRATIONS["claude"]().command_path(root, "dk-mesh").is_file()


def test_profile_add_refuses_a_name_that_is_not_a_command(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, "--profile", "dev")
    result = runner.invoke(app, ["profile", "add", "dk-nope"])
    assert result.exit_code == 1
    assert "not a command" in result.output


# ---------- dropping out of a profile ----------

def test_switching_down_removes_the_commands_that_left(tmp_path, monkeypatch, catalog):
    """`dkify profile set minimal` has to actually take the eleven dev commands away.
    Leaving them behind means an agent keeps a `/dk-swarm` the project no longer claims.
    """
    root = _project(tmp_path, monkeypatch, "--profile", "dev")
    integration = INTEGRATIONS["claude"]()
    assert integration.command_path(root, "dk-swarm").is_file()

    assert runner.invoke(app, ["profile", "set", "minimal"]).exit_code == 0
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    minimal = {s.name for s in resolve(catalog, "minimal")}
    for spec in catalog:
        on_disk = integration.command_path(root, spec.name).is_file()
        assert on_disk == (spec.name in minimal), spec.name
    assert not list((root / ".dk/commands").glob("*.md"))


def test_a_command_you_edited_is_never_deleted_by_a_profile_change(tmp_path, monkeypatch):
    """THE RULE THIS MODULE EXISTS FOR, applied to removal. Deleting an edited file because
    a profile changed is the same destruction `refresh` refuses everywhere else.
    """
    root = _project(tmp_path, monkeypatch, "--profile", "dev")
    integration = INTEGRATIONS["claude"]()
    edited = integration.command_path(root, "dk-swarm")
    edited.write_text(edited.read_text() + "\n<!-- my own notes -->\n")

    runner.invoke(app, ["profile", "set", "minimal"])
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    assert edited.is_file(), "an edited command was deleted by a profile change"
    assert "my own notes" in edited.read_text()
    assert "orphans" in result.output
    assert "dk-swarm" in result.output
    # and the untouched ones still went
    assert not integration.command_path(root, "dk-auto").is_file()


def test_check_mode_removes_nothing(tmp_path, monkeypatch):
    """`upgrade --check` is the CI gate; it must not mutate a working tree to report on it."""
    root = _project(tmp_path, monkeypatch, "--profile", "dev")
    integration = INTEGRATIONS["claude"]()
    runner.invoke(app, ["profile", "set", "minimal"])

    result = runner.invoke(app, ["upgrade", "--check"])
    # A profile switch is pending work (the context files' command list changes and 39
    # commands leave), so --check reports drift. It used to exit 0 only because pending
    # additions never counted (#285). What it must never do is apply any of it.
    assert result.exit_code == 1, result.output
    assert integration.command_path(root, "dk-swarm").is_file()
    assert not (root / ".dk/commands/dk-swarm.md").exists()


def test_switching_up_restores_them(tmp_path, monkeypatch, catalog):
    root = _project(tmp_path, monkeypatch, "--profile", "minimal")
    integration = INTEGRATIONS["claude"]()
    assert not integration.command_path(root, "dk-mesh").is_file()

    runner.invoke(app, ["profile", "set", "full"])
    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    for spec in catalog:
        assert integration.command_path(root, spec.name).is_file(), spec.name


def test_a_profile_switch_converges(tmp_path, monkeypatch):
    """A second upgrade after a switch writes nothing — the removal is recorded, not repeated."""
    _project(tmp_path, monkeypatch, "--profile", "dev")
    runner.invoke(app, ["profile", "set", "minimal"])
    runner.invoke(app, ["upgrade"])
    result = runner.invoke(app, ["upgrade"])
    assert "Already up to date" in result.output, result.output


def test_the_projects_app_ids_in_profile_overrides_are_skipped_and_reported_once(
        catalog, tmp_path, monkeypatch, capsys):
    """Spec 015: app commands are rendered from harness.yaml, never profile-controlled.

    Only names the PROJECT's registry owns as `app:` are skipped, and each is reported
    once however many callers resolve the profile (upgrade resolves it twice)."""
    import warnings

    from dkify import commands as commands_mod
    from tests.app_harness_fixtures import make_harness

    monkeypatch.setattr(commands_mod, "_REPORTED_APP_OVERRIDES", set())
    make_harness(tmp_path, "dataset", skills={"onboard": "x", "catalog": "y"})
    overrides = {"add": ["dataset-onboard", "dk-mesh"], "remove": ["dataset-catalog"]}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for _ in range(2):
            out = {s.name for s in resolve(catalog, "dev", overrides, project_root=tmp_path)}
            assert "dk-mesh" in out
            assert not any("dataset" in name for name in out)
    err = capsys.readouterr().err
    assert err.count("'dataset-onboard' is an app command (app:dataset)") == 1
    assert err.count("'dataset-catalog' is an app command") == 1


@pytest.mark.parametrize("name", ["speciffy", "dataset-onboard", "dk-speciffy"])
def test_a_name_the_project_does_not_own_as_an_app_still_fails(catalog, tmp_path, name):
    """A typo is never silently dropped: without a registered harness `dataset-onboard`
    is not an app command of this project, so it fails like any other unknown name."""
    with pytest.raises(CatalogError, match="not a command"):
        resolve(catalog, "dev", {"add": [name]}, project_root=tmp_path)
    with pytest.raises(CatalogError, match="not a command"):
        resolve(catalog, "dev", {"add": [name]})
