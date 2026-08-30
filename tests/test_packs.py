"""Tests for the dkify pack system (registry, scaffold, init --packs, sub-app)."""

import shutil
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify import packs as pack_mod

runner = CliRunner()

REPO_TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def _make_templates_with_pack(tmp_path: Path) -> Path:
    """Build a minimal templates/ dir (real scaffold + one fake pack)."""
    templates = tmp_path / "templates"
    shutil.copytree(REPO_TEMPLATES, templates)
    pack_dir = templates / "packs" / "demo"
    (pack_dir / "memory").mkdir(parents=True)
    (pack_dir / "commands").mkdir(parents=True)
    (pack_dir / "runtime" / "demo").mkdir(parents=True)
    (pack_dir / "memory" / "principles.md").write_text("# demo principles\n")
    (pack_dir / "runtime" / "demo" / "__init__.py").write_text("")
    (pack_dir / "commands" / "demo.setup.md").write_text("## User Input\n$ARGUMENTS\nSet up demo.\n")
    (pack_dir / "config.example.yaml").write_text("name: demo\ndb:\n  engine: postgres\n")
    # A SECOND *.example.yaml — guards the scaffolder's generalization (copy EVERY
    # *.example.yaml -> .dk-<slug>/*.yaml, not just config.example.yaml).
    (pack_dir / "capabilities.example.yaml").write_text("services: []\n")
    (pack_dir / "bootstrap.md").write_text("# demo bootstrap\n")
    (pack_dir / "pack.yaml").write_text(
        yaml.dump(
            {
                "schema": "dk.pack.v1",
                "name": "demo",
                "version": "1.0.0",
                "dkify": ">=1.0",
                "slug": "demo",
                "summary": "A demo pack.",
                "description": "A demo pack.",
                "commands": [{"name": "demo.setup", "description": "Set up demo."}],
                "requires": {"services": ["postgres"], "env": ["DEMO_API_KEY"], "mcp": ["hubspot"]},
                "runtime": {"package": "demo"},
            }
        )
    )
    return templates


def _use_templates(monkeypatch, templates: Path):
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(templates))
    # _find_templates_dir prefers the dev path (repo root); force the env path.
    import dkify.scaffold.init as init_mod

    monkeypatch.setattr(init_mod, "_find_templates_dir", lambda: templates)


def test_available_packs_discovers_manifest(tmp_path):
    templates = _make_templates_with_pack(tmp_path)
    packs = pack_mod.available_packs(templates)
    assert "demo" in packs
    assert packs["demo"]["slug"] == "demo"
    assert packs["demo"]["requires"]["services"] == ["postgres"]


def test_available_packs_empty_when_no_dir(tmp_path):
    assert pack_mod.available_packs(tmp_path) == {}


def test_init_with_pack_scaffolds_harness(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["init", "myproj", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--packs", "demo"]
    )
    assert result.exit_code == 0, result.output

    # NESTED, not `.dk-demo/`. This assertion used to read `tmp_path / ".dk-demo"`, which
    # encoded the old default: `init` never created `.dk/packs/`, so `pack_dir()`'s fallback
    # fired on every fresh project and packs landed in the sibling layout. `init` creates the
    # directory now, so a new project's packs live where the rest of the toolchain expects.
    dk_demo = tmp_path / ".dk" / "packs" / "demo"
    assert dk_demo.is_dir()
    assert not (tmp_path / ".dk-demo").exists()
    assert (dk_demo / "config.yaml").is_file()
    # Every *.example.yaml landed (not only config.example.yaml).
    assert (dk_demo / "capabilities.yaml").is_file()
    assert (dk_demo / "memory" / "principles.md").is_file()
    assert (dk_demo / "runtime" / "demo" / "__init__.py").is_file()
    assert (dk_demo / "bootstrap.md").is_file()

    # Shared runtime base vendored.
    assert (tmp_path / ".dk" / "runtime-base" / "dk_runtime" / "db.py").is_file()

    # Command rendered for the agent.
    assert (tmp_path / ".claude" / "skills" / "demo.setup" / "SKILL.md").is_file()

    # Pack recorded in config.
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["packs"] == ["demo"]

    # Env aggregated.
    assert "DEMO_API_KEY=" in (tmp_path / ".env.example").read_text()


def test_init_unknown_pack_fails(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--packs", "nope"]
    )
    assert result.exit_code == 1
    # It must say the token is not a pack AND show what is, rather than the old bare
    # "Unknown pack: nope" — the moment someone mistypes a slug is the moment they need the
    # list, and it is the only moment we know we have their attention.
    assert "not a pack" in result.output
    assert "demo" in result.output  # the fixture pack, listed


def test_a_mistyped_pack_gets_a_suggestion(tmp_path, monkeypatch):
    """`dmeo` should point at `demo`. Cheap (difflib), and it turns a dead end into a fix."""
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--packs", "dmeo"]
    )
    assert result.exit_code == 1
    assert "Did you mean" in result.output


def test_init_without_packs_unchanged(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    assert result.exit_code == 0
    assert not list(tmp_path.glob(".dk-*"))
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["packs"] == []
    # init always seeds the committed .env.example template (header + cp instruction), even with no packs.
    env_example = tmp_path / ".env.example"
    assert env_example.is_file()
    assert "cp .env.example .env.local" in env_example.read_text()


def test_pack_add_and_remove(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    runner.invoke(app, ["init", "proj", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off"])
    add = runner.invoke(app, ["pack", "add", "demo"])
    assert add.exit_code == 0, add.output
    # Nested: `init` created `.dk/packs/`, so `pack_dir()` resolves nested for a pack added
    # afterwards too. Previously this read `.dk-demo` — the fallback the old default produced.
    assert (tmp_path / ".dk" / "packs" / "demo").is_dir()
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "demo" in config["packs"]

    rm = runner.invoke(app, ["pack", "remove", "demo", "--delete-data"])
    assert rm.exit_code == 0, rm.output
    assert not (tmp_path / ".dk" / "packs" / "demo").exists()
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "demo" not in config["packs"]


def test_check_reports_pack_env_and_services(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    monkeypatch.delenv("DEMO_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    runner.invoke(
        app, ["init", "myproj", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--packs", "demo"]
    )
    result = runner.invoke(app, ["check"])
    assert result.exit_code in (0, 1)
    # Required env unset -> warned; postgres service unprovisioned -> warned.
    assert "DEMO_API_KEY" in result.output
    assert "not provisioned" in result.output


def test_init_with_real_ci_pack(tmp_path, monkeypatch):
    """The real `ci` pack scaffolds end-to-end: both example yamls land, the runtime is
    vendored, the ci.setup command renders, and config/env are recorded.

    This is the multi-`*.example.yaml` generalization regression guard against a real pack:
    `ci` ships config.example.yaml AND capabilities.example.yaml and relies on both copying."""
    # Use the repo templates directly (real `ci` pack lives there).
    _use_templates(monkeypatch, REPO_TEMPLATES)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["init", "ciproj", "--ai", "claude", "--profile", "full", "--no-git", "--distributor", "off", "--packs", "ci"]
    )
    assert result.exit_code == 0, result.output

    # Nested, per the new default (this read `.dk-ci` while `init` left `.dk/packs/` uncreated).
    dk_ci = tmp_path / ".dk" / "packs" / "ci"
    assert dk_ci.is_dir()
    # Both top-level example yamls copied (config + capabilities) — the generalization.
    assert (dk_ci / "config.yaml").is_file()
    assert (dk_ci / "capabilities.yaml").is_file()
    # Runtime package vendored.
    assert (dk_ci / "runtime" / "ci" / "__main__.py").is_file()
    # Shared runtime base vendored.
    assert (tmp_path / ".dk" / "runtime-base" / "dk_runtime" / "db.py").is_file()
    # ci.setup command rendered for the claude agent.
    assert (tmp_path / ".claude" / "skills" / "ci.setup" / "SKILL.md").is_file()
    # The reconciled skills (agentic enrichment + add-target + CRM sync) also render.
    for skill in ("ci.enrich", "ci.target", "ci.discover", "ci.export", "ci.sync"):
        assert (tmp_path / ".claude" / "skills" / skill / "SKILL.md").is_file(), skill
    # Pack recorded in config.
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "ci" in config["packs"]
    # Pack env vars aggregated.
    assert "CI_DB_PASSWORD=" in (tmp_path / ".env.example").read_text()


def test_ci_orchestrators_use_module_form():
    """Regression guard: the ci enrichment + add-target orchestrators must invoke sibling modules in
    MODULE form (`python -m ci.<mod>`), never the source's stale `.ci/bin/<mod>.py` script paths — the
    latter don't exist in the packaged layout and break relative imports."""
    ci_rt = REPO_TEMPLATES / "packs" / "ci" / "runtime" / "ci"
    acquire_run = (ci_rt / "acquire_run.py").read_text()
    assert ".ci/bin" not in acquire_run, "acquire_run.py still references stale .ci/bin paths"
    assert "-m" in acquire_run and 'f"ci.{mod}"' in acquire_run, "acquire_run.py STEPS not in module form"
    target_add = (ci_rt / "target_add.py").read_text()
    assert 'f"ci.{mod}"' in target_add, "target_add._run_py not converted to module form"


def test_pack_new_creates_skeleton(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["pack", "new", "fresh"])
    assert result.exit_code == 0, result.output
    pack_dir = templates / "packs" / "fresh"
    assert (pack_dir / "pack.yaml").is_file()
    assert (pack_dir / "commands" / "fresh.setup.md").is_file()
    manifest = yaml.safe_load((pack_dir / "pack.yaml").read_text())
    assert manifest["slug"] == "fresh"


def test_init_does_not_advise_starting_services_a_pack_does_not_need(tmp_path, monkeypatch):
    """Advice that does not apply is how a "next steps" block stops being read.

    The message was unconditional, so installing cf and pitch — neither of which touches
    Postgres — told the operator to start Docker and provision databases nothing would connect
    to.
    """
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "cf,pitch"]
    )
    assert result.exit_code == 0, result.output
    assert "dkify services up" not in result.output


def test_init_does_advise_services_when_a_pack_needs_them(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "gtm"])
    assert result.exit_code == 0, result.output
    assert "dkify services up" in result.output
    assert "provision p gtm" in result.output


def test_packs_all_installs_every_pack(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "all"])
    assert result.exit_code == 0, result.output
    cfg = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert set(cfg["packs"]) == set(pack_mod.available_packs())


def test_packs_flag_rejects_an_index(tmp_path, monkeypatch):
    """The numbering only exists in the interactive table, so a number in the flag is
    meaningless — and silently installing the wrong pack is worse than refusing."""
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "1"])
    assert result.exit_code == 1
    assert "not numbers" in result.output


def test_pack_info_lists_every_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git"])
    result = runner.invoke(app, ["pack", "info", "cf"])
    assert result.exit_code == 0
    manifest = pack_mod.available_packs()["cf"]
    for entry in manifest["commands"]:
        assert entry["name"] in result.output


def test_pack_info_suggests_a_near_miss(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git"])
    result = runner.invoke(app, ["pack", "info", "gtn"])
    assert result.exit_code == 1
    assert "gtm" in result.output
