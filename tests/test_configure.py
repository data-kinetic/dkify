"""`dkify configure` (DK-OS-v3 brief, items 4 and 5) and upgrade's comment-safe backfill (#321).

--list        every row of the brief's inventory: value, file:line, allowed, the change command,
              resolved the way `config get` resolves it
walk          the same step functions `init --interactive` runs; accepting every default writes
              nothing; a destructive preset swap confirms first
--non-interactive
              several keys, validated like `config set`, all or nothing
init          writes `execution:` and `jev:` explicitly; `upgrade` backfills them, keeping
              the file's comments and key order
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from rich.console import Console
from typer.testing import CliRunner

from dkify import configure_steps as steps
from dkify.cli import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _dkd_modules() -> dict:
    return {n: m for n, m in sys.modules.items() if n == "dkd" or n.startswith("dkd.")}


@pytest.fixture(autouse=True)
def _restore_dkd_imports():
    """`--list` and the distributor keys load the project's vendored dkd in process.
    Whatever `dkd` and `sys.path` looked like before is what the next test sees."""
    modules, path = _dkd_modules(), list(sys.path)
    yield
    for name in _dkd_modules():
        del sys.modules[name]
    sys.modules.update(modules)
    sys.path[:] = path


@pytest.fixture(autouse=True)
def _wide_console(monkeypatch):
    """The console width is fixed at import (80 in CI); assert on content, not layout."""
    from dkify import configure_cli

    monkeypatch.setattr(configure_cli, "console", Console(width=400, force_terminal=False))
    monkeypatch.setattr(steps, "console", Console(width=400, force_terminal=False))


def _init(tmp_path: Path, monkeypatch, *extra: str, distributor: str = "on", input: str | None = None):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True, check=False)
    # A Python project: `init` writes the gates for the stack it detects (#269), and these
    # tests are about the Python preset the template ships.
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'demo'\nversion = '0'\n")
    monkeypatch.chdir(tmp_path)
    interactive = "--interactive" if input is not None else "--no-interactive"
    return runner.invoke(
        app,
        ["init", "demo", "--ai", "claude", "--no-git", interactive, "--no-runtime",
         "--profile", "full", "--distributor", distributor, *extra],
        input=input,
    )


@pytest.fixture
def project(tmp_path, scaffold_factory):
    scaffold_factory(profile="full", agents=("claude",), distributor="on",
                     pre_init={"pyproject.toml": "[project]\nname = 'demo'\nversion = '0'\n"},
                     destination=tmp_path)
    return tmp_path


@pytest.fixture
def project_off(tmp_path, scaffold_factory):
    scaffold_factory(profile="full", agents=("claude",), distributor="off",
                     pre_init={"pyproject.toml": "[project]\nname = 'demo'\nversion = '0'\n"},
                     destination=tmp_path)
    return tmp_path


def _snapshot(root: Path) -> dict[str, bytes]:
    out = {}
    for base in (root / ".dk", root / ".github"):
        if base.is_dir():
            for p in sorted(base.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    out[str(p.relative_to(root))] = p.read_bytes()
    return out


def _config(root: Path) -> dict:
    return yaml.safe_load((root / ".dk" / "config.yaml").read_text())


def _list_json() -> list[dict]:
    result = runner.invoke(app, ["configure", "--list", "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)["options"]


#: The brief's inventory, one key (or key family) per row.
INVENTORY = (
    "ai", "profile", "branch_numbering",
    "packs", "mesh.mode", "distributor.mode",
    "plane.enabled", "telemetry.enabled",
    "execution.mode",
    "github_ci",
    "gates.reviewer.enabled", "gates.reviewer.agent", "gates.preset",
    "distributor.routing.mode",
    "distributor.policy.budget_usd_per_run", "distributor.policy.max_parallel",
    "distributor.routes.by_task_kind.code", "distributor.escalation_chain.code",
    "jev.mode", "jev.model", "jev.fallback_model", "jev.on_error",
)


# ---------- --list ----------

def test_list_shows_every_inventory_row_with_value_source_allowed_and_change(project):
    options = {o["key"]: o for o in _list_json()}
    missing = [k for k in INVENTORY if k not in options]
    assert not missing, missing
    for key in INVENTORY:
        row = options[key]
        assert row["allowed"] and row["change"] and row["source"], row
    assert options["jev.mode"]["value"] == "shadow"
    assert options["jev.mode"]["file"] == ".dk/config.yaml"
    assert options["jev.mode"]["line"]
    assert options["execution.mode"]["value"] == "headless"
    assert options["gates.preset"]["value"] == "python"
    assert options["distributor.policy.max_parallel"]["file"] == ".dk/distributor.yaml"
    assert options["gates.reviewer.enabled"]["change"].startswith("dkify config set gates.reviewer.enabled")
    assert "headless, interactive" == options["execution.mode"]["allowed"]


def test_list_agrees_with_config_get_for_every_key(project):
    for row in _list_json():
        if row["key"] == "github_ci" or row["value"] is None:
            continue
        got = runner.invoke(app, ["config", "get", row["key"]])
        assert got.exit_code == 0, (row["key"], got.output)
        value = row["value"]
        expect = value if isinstance(value, str) else json.dumps(value)
        assert got.output.strip() == expect, row["key"]


def test_list_human_output_names_the_file_line_and_command(project):
    result = runner.invoke(app, ["configure", "--list"])
    assert result.exit_code == 0, result.output
    assert "jev.mode  shadow" in result.output
    assert "from     .dk/config.yaml:" in result.output
    assert "change   dkify config set jev.mode <off|shadow|enforce>" in result.output
    # A command is text, not Rich markup: the list survives.
    assert 'dkify config set ai "[claude, codex]"' in result.output
    assert "github_ci" in result.output


def test_list_github_ci_reflects_the_workflow_file(project):
    options = {o["key"]: o for o in _list_json()}
    assert options["github_ci"]["value"] is steps.github_ci_installed(project)
    assert "dkify init --github-ci" in options["github_ci"]["change"]


def test_list_without_a_distributor_says_how_to_get_one(project_off):
    options = {o["key"]: o for o in _list_json()}
    assert options["distributor.routing.mode"]["value"] is None
    assert options["distributor.routing.mode"]["change"] == "dkify upgrade --distributor on"
    assert "distributor.routes.by_task_kind.<kind>" in options


def test_configure_outside_a_project_refuses(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["configure", "--list"])
    assert result.exit_code == 1
    assert "dkify init" in result.output


# ---------- --non-interactive ----------

def test_non_interactive_sets_keys_in_three_files_keeping_comments(project):
    config = project / ".dk" / "config.yaml"
    config.write_text("# owned by the platform team\n" + config.read_text())
    result = runner.invoke(app, [
        "configure", "--non-interactive",
        "jev.mode=off", "execution.mode=interactive",
        "gates.reviewer.enabled=true", "distributor.policy.max_parallel=2",
    ])
    assert result.exit_code == 0, result.output
    data = _config(project)
    assert data["jev"]["mode"] == "off"
    assert data["execution"]["mode"] == "interactive"
    assert config.read_text().startswith("# owned by the platform team\n")
    assert yaml.safe_load((project / ".dk" / "gates.yaml").read_text())["reviewer"]["enabled"] is True
    assert yaml.safe_load((project / ".dk" / "distributor.yaml").read_text())["policy"]["max_parallel"] == 2
    assert "# " in (project / ".dk" / "gates.yaml").read_text()
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


@pytest.mark.parametrize("bad, needle", [
    ("distributor.policy.max_parallel=0", "at least 1"),
    ("jev.mode=loud", "shadow"),
    ("gates.nope=1", "config set supports"),
    ("nosuch.key=1", "declares no key"),
])
def test_non_interactive_is_all_or_nothing_and_names_the_bad_key(project, bad, needle):
    before = _snapshot(project)
    result = runner.invoke(app, [
        "configure", "--non-interactive", "jev.mode=enforce", "gates.reviewer.enabled=true", bad,
    ])
    assert result.exit_code == 1, result.output
    output = " ".join(result.output.split())
    assert bad.partition("=")[0] in output
    assert needle in output
    assert "Nothing was written" in output
    assert _snapshot(project) == before


def test_non_interactive_refuses_the_same_values_config_set_refuses(project):
    for key, value in (("branch_numbering", "weekly"), ("distributor.routing.mode", "fastest")):
        via_set = runner.invoke(app, ["config", "set", key, value])
        via_configure = runner.invoke(app, ["configure", "--non-interactive", f"{key}={value}"])
        assert via_set.exit_code == via_configure.exit_code == 1
        first_line = via_set.output.strip().splitlines()[0]
        assert first_line.split(": ", 1)[-1] in " ".join(via_configure.output.split())


def test_non_interactive_preset_swap_needs_force(project):
    gates = project / ".dk" / "gates.yaml"
    before = gates.read_bytes()
    result = runner.invoke(app, ["configure", "--non-interactive", "gates.preset=go"])
    assert result.exit_code == 1
    assert "--force" in result.output
    assert gates.read_bytes() == before
    result = runner.invoke(app, ["configure", "--non-interactive", "gates.preset=go", "--force"])
    assert result.exit_code == 0, result.output
    names = [g["name"] for g in yaml.safe_load(gates.read_text())["gates"]]
    assert names == ["vet", "gotest", "jev"]


def test_non_interactive_needs_key_value_pairs(project):
    assert runner.invoke(app, ["configure", "--non-interactive"]).exit_code == 2
    assert runner.invoke(app, ["configure", "--non-interactive", "jev.mode"]).exit_code == 2
    assert runner.invoke(app, ["configure", "jev.mode=off"]).exit_code == 2


def test_a_key_that_already_holds_the_value_writes_nothing(project):
    before = _snapshot(project)
    result = runner.invoke(app, ["configure", "--non-interactive", "jev.mode=shadow", "gates.preset=python"])
    assert result.exit_code == 0, result.output
    assert _snapshot(project) == before


# ---------- the interactive walk ----------

#: Prompt order on a default scaffold (distributor on, reviewer off, jev shadow, mesh off):
#: agents, profile, branch numbering, execution, reviewer?, preset, distributor mode,
#: routing, budget, parallel, jev mode, jev on_error, mesh mode, plane?, telemetry?, CI?
DEFAULTS_ONLY = "\n" * 16


def test_accepting_every_default_leaves_every_file_byte_identical(project):
    before = _snapshot(project)
    result = runner.invoke(app, ["configure"], input=DEFAULTS_ONLY)
    assert result.exit_code == 0, result.output
    assert "Nothing changed" in result.output
    assert _snapshot(project) == before


def test_accepting_defaults_on_an_older_config_changes_nothing_either(project):
    """No `profile`, `plane:` or `telemetry:` block: the prompts offer what the project runs
    with (profile full, Plane and telemetry off), and Enter must not turn that into a write
    or a "run dkify upgrade --plane off" hand-off."""
    config = project / ".dk" / "config.yaml"
    data = _config(project)
    for key in ("profile", "profile_overrides", "plane", "telemetry"):
        data.pop(key)
    config.write_text(yaml.safe_dump(data, sort_keys=False))
    before = _snapshot(project)
    result = runner.invoke(app, ["configure"], input=DEFAULTS_ONLY)
    assert result.exit_code == 0, result.output
    assert "profile (minimal | dev | full) [full]" in result.output
    assert "Nothing changed" in result.output
    assert _snapshot(project) == before


def test_the_walk_asks_every_group_in_order(project):
    result = runner.invoke(app, ["configure"], input=DEFAULTS_ONLY)
    order = ["agents (comma-separated)", "profile (minimal", "execution mode", "enable the reviewer", "gate preset",
             "distributor mode", "routing mode", "budget per run", "max parallel",
             "jev mode", "mesh mode", "enable Plane", "enable telemetry", "GitHub CI"]
    positions = [result.output.find(label) for label in order]
    assert all(p >= 0 for p in positions), list(zip(order, positions))
    assert positions == sorted(positions)


def test_the_walk_writes_changes_through_the_config_set_writers(project):
    config = project / ".dk" / "config.yaml"
    config.write_text("# keep me\n" + config.read_text())
    answers = [
        "", "", "",            # agents, profile, branch numbering
        "interactive",         # execution
        "y", "codex",          # reviewer on, agent
        "",                    # preset
        "", "hybrid", "20", "2",  # distributor mode, routing, budget, parallel
        "enforce", "block",    # jev
        "", "", "", "",        # mesh, plane, telemetry, CI
    ]
    result = runner.invoke(app, ["configure"], input="\n".join(answers) + "\n")
    assert result.exit_code == 0, result.output
    data = _config(project)
    assert data["execution"]["mode"] == "interactive"
    assert data["jev"]["mode"] == "enforce" and data["jev"]["on_error"] == "block"
    assert config.read_text().startswith("# keep me\n")
    gates = yaml.safe_load((project / ".dk" / "gates.yaml").read_text())
    assert gates["reviewer"]["enabled"] is True and gates["reviewer"]["agent"] == "codex"
    dist = yaml.safe_load((project / ".dk" / "distributor.yaml").read_text())
    assert dist["routing"]["mode"] == "hybrid"
    assert dist["policy"]["budget_usd_per_run"] == 20 and dist["policy"]["max_parallel"] == 2
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


@pytest.mark.parametrize("confirm, expect", [("n", ["ruff", "mypy", "pytest", "jev"]),
                                              ("y", ["vet", "gotest", "jev"])])
def test_a_destructive_preset_swap_confirms_first(project, confirm, expect):
    answers = ["", "", "", "", "", "go", confirm] + [""] * 10
    result = runner.invoke(app, ["configure"], input="\n".join(answers) + "\n")
    assert result.exit_code == 0, result.output
    assert "replaces ruff, mypy, pytest" in result.output
    from dkify.config.layered import effective
    names = [g["name"] for g in effective("gates", project)["gates"]]
    assert names == expect


def test_options_that_are_not_a_key_flip_name_the_command_instead(project):
    before = _snapshot(project)
    # distributor off, telemetry on: neither is written; both commands are named.
    answers = ["", "", "", "", "", "", "off", "", "", "", "", "y", ""]
    result = runner.invoke(app, ["configure"], input="\n".join(answers) + "\n")
    assert result.exit_code == 0, result.output
    assert "dkify upgrade --distributor off" in result.output
    assert "dkify telemetry enable" in result.output
    assert _snapshot(project) == before


def test_the_walk_installs_the_ci_workflow_the_way_init_does(project):
    ci = project / steps.CI_REL
    if ci.exists():
        ci.unlink()
    answers = [""] * 15 + ["y"]
    result = runner.invoke(app, ["configure"], input="\n".join(answers) + "\n")
    assert result.exit_code == 0, result.output
    assert ci.is_file(), result.output


def test_an_automatic_ci_install_respects_a_deleted_seed(project):
    from dkify.scaffold.init import _find_templates_dir

    ci = project / steps.CI_REL
    assert ci.is_file()
    ci.unlink()
    assert steps.install_github_ci(project, _find_templates_dir()) is None
    assert not ci.exists()


def test_a_blocked_explicit_ci_restore_keeps_the_manifest(project, tmp_path):
    from dkify.scaffold.init import _find_templates_dir
    from dkify.scaffold.refresh import IncompleteSetupError

    ci = project / steps.CI_REL
    ci.unlink()
    manifest = project / ".dk/manifest.json"
    before = manifest.read_bytes()
    workflows = ci.parent
    workflows.rmdir()
    outside = tmp_path / "outside-workflows"
    outside.mkdir()
    workflows.symlink_to(outside, target_is_directory=True)

    with pytest.raises(IncompleteSetupError) as caught:
        steps.install_github_ci(project, _find_templates_dir(), restore_missing=True)
    assert steps.CI_REL in str(caught.value)
    assert manifest.read_bytes() == before
    assert not ci.exists()


def test_the_walk_reports_a_blocked_ci_install_without_a_traceback(project, monkeypatch):
    from dkify.scaffold.refresh import IncompleteSetupError

    ci = project / steps.CI_REL
    ci.unlink()

    def blocked(*_args, **_kwargs):
        raise IncompleteSetupError([steps.CI_REL], retry="dkify configure")

    monkeypatch.setattr(steps, "install_github_ci", blocked)
    result = runner.invoke(app, ["configure"], input="\n".join([""] * 15 + ["y"]) + "\n")
    assert result.exit_code == 1
    assert "Setup incomplete" in result.output
    assert steps.CI_REL in result.output
    assert "Traceback" not in result.output


def test_a_custom_mesh_remote_is_required_and_the_walk_names_mesh_init(project):
    """A blank remote for on-gh-custom re-asks (as init always did) instead of writing a
    mesh with no remote; and since the key alone sets nothing up, the walk names the
    `dkify mesh init` that does."""
    remote = "git@example.com:org/mesh.git"
    # 12 answers before mesh (agents … jev on_error), then mode, tag, a blank remote, the
    # remote, and plane, telemetry, CI.
    answers = [""] * 12 + ["on-gh-custom", "", "", remote, "", "", ""]
    result = runner.invoke(app, ["configure"], input="\n".join(answers) + "\n")
    assert result.exit_code == 0, result.output
    assert "needs a git remote URL" in result.output
    mesh = _config(project)["mesh"]
    assert mesh["mode"] == "on-gh-custom" and mesh["remote"] == remote
    flat = " ".join(result.output.split())
    assert f"dkify mesh init --mode on-gh-custom --remote {remote}" in flat


# ---------- init runs the same steps ----------

def test_interactive_init_accepting_every_default_finishes_with_no_packs(tmp_path, monkeypatch):
    """Enter at every prompt, packs included: the packs prompt says "blank for none", so a
    blank must mean none — not an endless re-prompt that ends in "Aborted." at EOF."""
    result = _init(tmp_path, monkeypatch, input="\n" * 40)
    assert result.exit_code == 0, result.output
    assert result.output.count("packs:") == 1
    assert (tmp_path / ".dk" / "config.yaml").is_file()
    assert not _config(tmp_path).get("packs")

def test_init_runs_the_configure_steps_then_packs():
    assert steps.INIT_STEPS[: len(steps.CONFIGURE_STEPS)] == steps.CONFIGURE_STEPS
    assert steps.INIT_STEPS[-1] is steps.step_packs


def test_init_and_configure_call_the_same_step_function(tmp_path, monkeypatch):
    calls: list[str] = []
    original = steps.step_execution

    def spy(w):
        calls.append(w.mode)
        original(w)

    monkeypatch.setattr(steps, "step_execution", spy)
    monkeypatch.setattr(steps, "CONFIGURE_STEPS", tuple(
        spy if s is original else s for s in steps.CONFIGURE_STEPS))
    monkeypatch.setattr(steps, "INIT_STEPS", (*steps.CONFIGURE_STEPS, steps.step_packs))
    result = _init(tmp_path, monkeypatch, input="\n" * 16 + "none\n")
    assert result.exit_code == 0, result.output
    assert runner.invoke(app, ["configure"], input=DEFAULTS_ONLY).exit_code == 0
    assert calls == ["init", "configure"]


def test_init_interactive_offers_jev_execution_reviewer_and_preset(tmp_path, monkeypatch):
    """The brief's acceptance: `dkify init x --ai claude --interactive`."""
    answers = [
        "", "", "",            # agents, profile, branch numbering
        "interactive",         # execution
        "y", "codex",          # reviewer
        "go", "y",             # preset, confirm
        "", "", "", "3",       # distributor mode, routing, budget, parallel
        "enforce", "",         # jev mode, on_error
        "", "", "", "",        # mesh, plane, telemetry, CI
        "none",                # packs
    ]
    result = _init(tmp_path, monkeypatch, input="\n".join(answers) + "\n")
    assert result.exit_code == 0, result.output
    for prompt in ("jev mode", "execution mode", "enable the reviewer", "gate preset"):
        assert prompt in result.output
    data = _config(tmp_path)
    assert data["execution"]["mode"] == "interactive"
    assert data["jev"]["mode"] == "enforce"
    gates = yaml.safe_load((tmp_path / ".dk" / "gates.yaml").read_text())
    assert gates["reviewer"]["enabled"] is True and gates["reviewer"]["agent"] == "codex"
    assert [g["name"] for g in gates["gates"]] == ["vet", "gotest", "jev"]
    assert yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())["policy"]["max_parallel"] == 3
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


def test_init_interactive_with_every_default_matches_the_flag_scaffold(tmp_path, monkeypatch):
    flagged, walked = tmp_path / "flags", tmp_path / "walk"
    flagged.mkdir(), walked.mkdir()
    assert _init(flagged, monkeypatch).exit_code == 0
    assert _init(walked, monkeypatch, input="\n" * 16 + "none\n").exit_code == 0
    for rel in (".dk/gates.yaml", ".dk/distributor.yaml"):
        assert (flagged / rel).read_bytes() == (walked / rel).read_bytes(), rel
    assert _config(flagged) == _config(walked)


# ---------- item 5: explicit defaults, and upgrade backfills them ----------

def test_init_writes_the_execution_block_at_its_schema_default(project):
    from dkify.config import init_execution_block
    from dkify.config.registry import DEFAULT_EXECUTION_MODE

    # Every key at its default, except escalation: a NEW project gets it on.
    assert _config(project)["execution"] == init_execution_block(DEFAULT_EXECUTION_MODE)
    assert _config(project)["execution"]["escalate"] == "on"
    assert _config(project)["jev"]["mode"] == "shadow"
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


def test_upgrade_backfills_execution_and_jev_keeping_comments_and_key_order(project):
    """#321: upgrade's backfill rewrote config.yaml with `yaml.dump`, dropping comments."""
    config = project / ".dk" / "config.yaml"
    text = config.read_text()
    lines = text.splitlines(keepends=True)
    for block in ("execution:", "jev:"):
        start = next(i for i, l in enumerate(lines) if l.startswith(block))
        end = next(i for i in range(start + 1, len(lines)) if not lines[i].startswith(" "))
        del lines[start:end]
    text = "".join(lines)
    text = "# Platform team: do not edit the mesh block by hand.\n" + text.replace(
        "profile: full\n", "profile: full   # pinned: the full surface\n"
    )
    config.write_text(text)
    keys_before = list(yaml.safe_load(text))
    comments_before = [l for l in text.splitlines() if "#" in l]

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    after = config.read_text()
    assert [l for l in after.splitlines() if "#" in l] == comments_before
    data = yaml.safe_load(after)
    assert list(data)[: len(keys_before)] == keys_before
    from dkify.config import default_execution_block
    # Backfilled at the defaults — escalation OFF, so an upgrade never raises spend.
    assert data["execution"] == default_execution_block()
    assert data["execution"]["escalate"] == "off"
    assert data["jev"]["mode"] == "shadow"


def test_upgrade_keeps_a_chosen_execution_mode(project):
    assert runner.invoke(app, ["config", "set", "execution.mode", "interactive"]).exit_code == 0
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert _config(project)["execution"]["mode"] == "interactive"


# ---------- mesh.mode: the schema lists the modes dkify writes ----------

def test_the_mesh_schema_lists_every_mode_init_and_the_backends_accept():
    from dkify.config.registry import MESH_MODES
    from dkify.mesh.backends import MODE_ALIASES, VALID_MODES
    from dkify.scaffold.init import VALID_MESH_MODES

    assert set(MESH_MODES) == set(VALID_MESH_MODES) == set(VALID_MODES) | set(MODE_ALIASES)


def test_a_project_on_a_mesh_validates_and_takes_config_set(project):
    assert runner.invoke(app, ["config", "set", "mesh.mode", "on-local"]).exit_code == 0
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0
    assert runner.invoke(app, ["config", "get", "jev.mode"]).output.strip() == "shadow"


# ---------- #255: every config.yaml writer keeps the file's comments ----------

def _write_through(which: str, root: Path, cfg: dict) -> None:
    if which == "packs":
        from dkify.packs import _write_project_config

        _write_project_config(root, cfg)
    elif which == "mesh":
        from dkify.mesh import _write_project_config

        _write_project_config(root, cfg)
    elif which == "distributor":
        from dkify.distributor import _write_project_config

        _write_project_config(cfg, root)
    else:
        from dkify.config import write_config

        write_config(root, cfg)


@pytest.mark.parametrize("which", ["packs", "mesh", "distributor", "config"])
def test_every_config_yaml_writer_keeps_comments_and_key_order(project, which):
    config = project / ".dk" / "config.yaml"
    config.write_text("# owned by the platform team\n" + config.read_text().replace(
        "profile: full\n", "profile: full   # pinned\n"))
    cfg = _config(project)
    order = list(cfg)
    cfg["packs"] = ["gtm"]
    _write_through(which, project, cfg)
    after = config.read_text()
    assert after.startswith("# owned by the platform team\n")
    assert "profile: full   # pinned\n" in after
    assert list(yaml.safe_load(after)) == order
    assert yaml.safe_load(after)["packs"] == ["gtm"]
