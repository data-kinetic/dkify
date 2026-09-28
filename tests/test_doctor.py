"""`dkify doctor` — the redeploy audit.

Everything that goes wrong when a project lands on a second machine goes wrong quietly: goose
says "recipe not found" rather than "wrong root"; an unprovisioned pack falls back to SQLite and
computes figures from an empty store; a `tests/` directory with no registered runner reports as
passing by never running. Each test here names the quiet failure it surfaces.
"""

import re
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.doctor import collect
from dkify.packs import pack_dir

runner = CliRunner()


@pytest.fixture(autouse=True)
def _cached_init(monkeypatch, scaffold_factory):
    monkeypatch.scaffold_factory = scaffold_factory


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _init(root: Path, monkeypatch, *args: str, ai: str = "claude") -> None:
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        # Some doctor cases deliberately supply project files before init.
        subprocess.run(["git", "init", str(root)], capture_output=True)
        monkeypatch.chdir(root)
        result = runner.invoke(app, ["init", "demo", "--ai", ai, "--profile", "full",
                                     "--no-git", *args])
        assert result.exit_code == 0, result.output
        return
    distributor = "off" if ("--distributor", "off") == args[:2] else "on"
    extra = args[2:] if args[:2] == ("--distributor", "off") else args
    monkeypatch.scaffold_factory(profile="full", agents=tuple(ai.split(",")),
                                 distributor=distributor, extra=extra, destination=root)


def _codes(root: Path) -> set[str]:
    return {f.code for f in collect(root)}


def _finding(root: Path, code: str):
    matches = [f for f in collect(root) if f.code == code]
    assert matches, f"{code} not raised; got {sorted(_codes(root))}"
    return matches[0]


def test_doctor_detects_dual_uv_receipt_ownership(tmp_path, monkeypatch):
    root = tmp_path / "project"
    _init(root, monkeypatch)
    launcher = tmp_path / "bin" / "dkify"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\n")
    launcher.chmod(0o755)
    tools = tmp_path / "tools"
    for name in ("dkify", "dk-cli"):
        receipt = tools / name / "uv-receipt.toml"
        receipt.parent.mkdir(parents=True)
        receipt.write_text(
            '[tool]\nrequirements = [{ name = "' + name + '" }]\n'
            'entrypoints = [{ name = "dkify", install-path = "' + str(launcher) + '", from = "' + name + '" }]\n'
        )
    monkeypatch.setenv("UV_TOOL_DIR", str(tools))
    monkeypatch.setenv("PATH", str(launcher.parent))

    finding = _finding(root, "DK047")
    assert "dk-cli, dkify" in finding.detail
    assert "uv tool uninstall dk-cli" in finding.remedy


def _edit_config(root: Path, **blocks) -> None:
    """Merge blocks into `.dk/config.yaml`, the way a second machine's clone arrives: the
    configuration is committed, everything it points at is not."""
    path = root / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    for key, value in blocks.items():
        existing = data.get(key) or {}
        existing.update(value)
        data[key] = existing
    path.write_text(yaml.dump(data))


# ---------- the baseline ----------


def test_doctor_needs_a_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert ".dk" in result.output


#: What a correctly scaffolded project is still allowed to be told about itself.
#
# `init` writes configuration; it does not provision. `--distributor on` is the default, so
# every new project carries a dispatcher whose venv has not been built and whose three provider
# keys nobody has filled in yet, and whose shipped price table is as old as the release. Those
# are the same class of finding as DK010/DK014/DK015 for packs, which `doctor` has always
# reported on a fresh project — none of them is an error and none of them means the scaffold is
# wrong. Anything OUTSIDE this set on a fresh project is a regression in the generator.
# DK024 joins them: "you configured this agent but its CLI is not installed here" is the
# same kind of statement as "the venv is not bootstrapped" — a machine that has not been
# set up yet, not a scaffold that is wrong.
# DK016 joins them too: a fresh project's gates resolve through .dk/.venv, which does not
# exist until setup-runtime.sh has run once (#63) — provisioning, not a defect.
_PROVISIONING_CODES = {"DK016", "DK024", "DK033", "DK034", "DK035", "DK037"}


def test_a_fresh_project_reports_only_what_has_not_been_provisioned_yet(tmp_path, monkeypatch):
    for var in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)

    findings = collect(proj)
    assert not [f for f in findings if f.level == "error"], [f.title for f in findings]
    assert {f.code for f in findings} <= _PROVISIONING_CODES, [
        (f.code, f.title) for f in findings
    ]
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output


def test_a_fresh_project_with_the_distributor_off_is_clean(tmp_path, monkeypatch):
    """With nothing left to provision there must be nothing at all to say.

    Scoped to the scaffold's own findings. DK024/DK025 depend on which agent CLIs happen
    to be installed on the machine running this, and CI installs none — so asserting a
    literally empty report here would be asserting a property of the runner rather than
    of the generator.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--distributor", "off")
    findings = [f for f in collect(proj) if f.code not in _PROVISIONING_CODES]
    assert findings == [], [(f.code, f.title) for f in findings]
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output


def test_every_finding_carries_a_runnable_remedy(tmp_path, monkeypatch):
    """A diagnostic that says something is wrong without saying what to run generates a
    support question instead of a fix."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "gtm")
    # Engineer several problems at once.
    shutil.move(str(proj), str(tmp_path / "moved"))
    proj = tmp_path / "moved"
    monkeypatch.chdir(proj)
    cfg = proj / ".dk" / "config.yaml"
    data = yaml.safe_load(cfg.read_text())
    data["packs"].append("ghost")
    cfg.write_text(yaml.dump(data))

    findings = collect(proj)
    assert findings
    for f in findings:
        assert f.remedy, f"{f.code} {f.title} has no remedy"
        assert f.title and f.detail


def test_a_remedy_never_names_a_script_that_does_not_exist(tmp_path, monkeypatch):
    """Pointing at a setup script this project does not carry is worse than saying nothing —
    the operator runs it, gets "no such file", and stops believing the next finding."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "gtm")
    for f in collect(proj):
        if f.remedy.startswith("bash "):
            script = f.remedy.split(None, 1)[1]
            assert (proj / script).exists(), f"{f.code} points at a missing script: {script}"


# ---------- individual checks ----------


def test_it_flags_a_moved_project(tmp_path, monkeypatch):
    src = tmp_path / "before"
    src.mkdir()
    subprocess.run(["git", "init", str(src)], capture_output=True)
    monkeypatch.chdir(src)
    runner.invoke(app, ["init", "demo", "--ai", "goose", "--profile", "full", "--no-git"])
    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))
    monkeypatch.chdir(dst)

    assert "DK001" in _codes(dst)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1  # stale paths are an error, not a warning


def test_fix_repairs_a_moved_project(tmp_path, monkeypatch):
    src = tmp_path / "before"
    src.mkdir()
    subprocess.run(["git", "init", str(src)], capture_output=True)
    monkeypatch.chdir(src)
    runner.invoke(app, ["init", "demo", "--ai", "goose", "--profile", "full", "--no-git"])
    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))
    monkeypatch.chdir(dst)

    result = runner.invoke(app, ["doctor", "--fix"])
    assert "rehomed" in result.output
    assert "DK001" not in _codes(dst)


def test_it_flags_a_pack_in_config_with_no_directory(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    shutil.rmtree(pack_dir(proj, "cf"))
    assert "DK011" in _codes(proj)


def test_a_nested_layout_pack_is_not_flagged(tmp_path, monkeypatch):
    """The `check.py` regression, in doctor's own terms: every project on the current layout
    used to be told all of its packs were missing."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    legacy = proj / ".dk-cf"
    nested = proj / ".dk" / "packs" / "cf"
    # Written to hold under either default, because which layout `init` picks is a decision that
    # has already moved once: a test that hardcodes the losing side stops testing the thing it
    # names and starts testing the default.
    if legacy.exists():
        nested.parent.mkdir(parents=True, exist_ok=True)
        legacy.rename(nested)
    assert nested.is_dir()
    assert "DK011" not in _codes(proj)


def test_it_flags_a_pack_on_disk_that_nothing_registered(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    cfg = proj / ".dk" / "config.yaml"
    data = yaml.safe_load(cfg.read_text())
    data["packs"] = []
    cfg.write_text(yaml.dump(data))
    assert "DK012" in _codes(proj)


def test_it_flags_a_pack_in_both_layouts(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    # Whichever layout `init` used, plant the OTHER one — `pack_dir` refuses to guess between
    # them and so must doctor.
    installed = pack_dir(proj, "cf")
    other = proj / ".dk-cf" if installed == proj / ".dk" / "packs" / "cf" else (
        proj / ".dk" / "packs" / "cf"
    )
    other.mkdir(parents=True, exist_ok=True)
    (other / "config.yaml").write_text("name: cf\n")
    assert "DK013" in _codes(proj)


def test_it_flags_unset_required_env(tmp_path, monkeypatch):
    for var in ("PLAID_CLIENT_ID", "PLAID_SECRET", "PLAID_ENV"):
        monkeypatch.delenv(var, raising=False)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    assert "DK014" in _codes(proj)


def test_it_flags_an_unprovisioned_postgres_pack(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "gtm")
    assert "DK015" in _codes(proj)


def test_it_flags_an_unmet_consumes(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "pitch")
    assert "DK012" in _codes(proj)  # pitch consumes gtm


def test_it_flags_a_missing_command_file(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".claude" / "skills" / "dk-plan" / "SKILL.md").unlink()
    assert "DK020" in _codes(proj)


def test_an_app_id_in_profile_overrides_does_not_blind_dk020(tmp_path, monkeypatch):
    """Spec 015: the project's app IDs are skipped, not fatal, so a missing core render is
    still reported (re-review of #493)."""
    from tests.app_harness_fixtures import make_harness

    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    make_harness(proj, "dataset")
    cfg = proj / ".dk" / "config.yaml"
    data = yaml.safe_load(cfg.read_text())
    data["profile_overrides"] = {"add": ["dataset-onboard"]}
    cfg.write_text(yaml.dump(data))
    (proj / ".claude" / "skills" / "dk-plan" / "SKILL.md").unlink()
    finding = next(f for f in collect(proj) if f.code == "DK020")
    assert "dk-plan" in str(finding)


def test_an_unresolvable_override_is_reported_not_silently_unchecked(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    cfg = proj / ".dk" / "config.yaml"
    data = yaml.safe_load(cfg.read_text())
    data["profile_overrides"] = {"add": ["speciffy"]}
    cfg.write_text(yaml.dump(data))
    assert any(f.code == "DK020" and "cannot be resolved" in str(f) for f in collect(proj))


def test_it_flags_an_unknown_agent(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    cfg = proj / ".dk" / "config.yaml"
    data = yaml.safe_load(cfg.read_text())
    data["ai"] = ["claude", "nonesuch"]
    cfg.write_text(yaml.dump(data))
    assert "DK020" in _codes(proj)


def test_it_flags_a_diverged_runtime_base(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    orphan = proj / ".dk" / "runtime-base" / "dk_runtime" / "connectors" / "acme.py"
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_text("# never upstreamed\n")
    assert "DK005" in _codes(proj)


def test_it_flags_a_missing_manifest(tmp_path, monkeypatch):
    from dkify.scaffold import manifest as mf

    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    mf.manifest_path(proj).unlink()
    finding = _finding(proj, "DK004")
    # config.yaml IS present, so this is a pre-manifest dkify project and adopt is the
    # right suggestion (SC-003).
    assert "pre-manifest" in finding.detail.lower()
    assert "adopt" in finding.remedy


def test_absent_manifest_without_config_yaml_is_not_a_dkify_project(tmp_path, monkeypatch):
    """SC-003: with no config.yaml AND no manifest, doctor never suggests `upgrade --adopt` —
    the `.dk/` is reported as not recognizably a dkify project, and the remedy points at a
    fresh scaffold (whose `--force` backs up foreign files first) instead of a dead end."""
    monkeypatch.chdir(tmp_path)
    dk = tmp_path / ".dk"
    (dk / "docs").mkdir(parents=True)
    (dk / "docs" / "notes.md").write_text("existing project docs\n")
    (tmp_path / "CLAUDE.md").write_text("# my project notes\n")

    finding = _finding(tmp_path, "DK004")
    assert "not a dkify project" in f"{finding.title} {finding.detail}"
    assert "adopt" not in finding.remedy
    assert "adopt" not in finding.title.lower()


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_it_flags_a_tracked_env_local(tmp_path, monkeypatch):
    """The one finding that is about a credential already being in history."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".env.local").write_text("PLAID_SECRET=real\n")
    subprocess.run(["git", "add", "-f", ".env.local"], cwd=proj, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "oops"],
        cwd=proj,
        capture_output=True,
    )
    codes = _codes(proj)
    assert "DK022" in codes
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1


# ---------- DK017 is gated ----------


def test_unregistered_suites_are_only_checked_when_the_make_system_exists(tmp_path, monkeypatch):
    """`.dk/make/` is not something every project has, and a finding nobody can act on is how
    a diagnostic gets switched off."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    nested = proj / ".dk" / "packs" / "cf"
    nested.parent.mkdir(parents=True, exist_ok=True)
    if (proj / ".dk-cf").exists():
        (proj / ".dk-cf").rename(nested)
    (nested / "runtime" / "tests").mkdir(parents=True, exist_ok=True)

    make_dir = proj / ".dk" / "make"
    # A project that predates the build system — `init` installs one now, so strip it to get
    # back to the state this gate exists for.
    shutil.rmtree(make_dir)
    assert "DK017" not in _codes(proj)  # no .dk/make/ → not checked

    make_dir.mkdir(parents=True)
    (make_dir / "common.mk").write_text("# the make system\n")
    assert "DK017" in _codes(proj)

    (make_dir / "cf.mk").write_text("$(call dk-pack,cf,.dk/packs/cf/runtime)\n")
    assert "DK017" not in _codes(proj)


# ---------- doctor does not write ----------


def _snapshot(root: Path) -> dict[str, float]:
    return {
        str(p.relative_to(root)): p.stat().st_mtime
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }


def test_doctor_writes_nothing_without_fix(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")
    before = _snapshot(proj)
    runner.invoke(app, ["doctor", "--verbose"])
    assert _snapshot(proj) == before


def test_core_and_pack_drift_are_reported_separately(tmp_path, monkeypatch):
    """They are fixed by different commands.

    A single "106 files are behind — run `dkify upgrade`" is worse than no finding at all:
    plain `upgrade` does not touch pack files, so the operator runs it, sees nothing change,
    and concludes the diagnostic is broken.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "--packs", "cf")

    # Delete one core file and one pack file, so both kinds of drift exist at once.
    (proj / ".claude" / "skills" / "dk-plan" / "SKILL.md").unlink()
    (pack_dir(proj, "cf") / "processes" / "close.md").unlink()

    findings = [f for f in collect(proj) if f.code == "DK003"]
    remedies = {f.remedy for f in findings}
    assert "dkify upgrade" in remedies, remedies
    assert "dkify pack refresh --all" in remedies, remedies
    # And each one names its own kind, so the counts cannot be read as one number.
    assert any("core file" in f.title for f in findings)
    assert any("pack file" in f.title for f in findings)


# ---------- DK021 / DK023: the context file and who is actually told anything ----------


def test_it_flags_an_orphan_context_marker(tmp_path, monkeypatch):
    """The quiet failure: half a marker pair means the file can never be regenerated again.

    `context.splice` refuses rather than truncating from the opening marker, and `upgrade`
    swallows that refusal and moves on — so this one agent's context file silently stops
    tracking the project. New commands never appear in it and nothing says why.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    ctx = proj / "AGENTS.md"
    ctx.write_text(ctx.read_text().replace("<!-- dk:generated:end -->", ""))

    assert "DK021" in _codes(proj)
    assert _finding(proj, "DK021").level == "error"
    assert runner.invoke(app, ["doctor"]).exit_code == 1


def test_a_healthy_context_file_is_not_flagged(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert "DK021" not in _codes(proj)


def test_it_names_the_agents_that_never_receive_the_session_brief(tmp_path, monkeypatch):
    """The quiet failure: `session_start_hook: true` is a flag, not a delivery.

    It injects a script into `.claude/settings.json` and nothing else. On a `--ai claude,codex`
    project the flag was true, the tooling reported the brief "configured", and codex never saw
    a line of it. Report the agents, never the flag.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, ai="claude,codex,goose")

    finding = _finding(proj, "DK023")
    assert finding.level == "info"
    assert "2 of 3" in finding.title, finding.title
    assert "codex" in finding.detail
    # claude has a surface and is not named as unreached.
    assert "claude" not in finding.detail.split(" have no session-hook")[0]


def test_it_flags_a_brief_that_is_enabled_with_nothing_to_deliver_it(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".claude" / "settings.json").unlink()

    warnings = [f for f in collect(proj) if f.code == "DK023" and f.level == "warn"]
    assert warnings and "claude" in warnings[0].title
    assert warnings[0].remedy == "dkify upgrade"


def test_no_brief_findings_when_no_hook_is_enabled(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, ai="claude,codex")
    _edit_config(proj, distributor={"session_start_hook": False}, mesh={"session_start_hook": False})
    assert "DK023" not in _codes(proj)


# ---------- DK030-035: the distributor ----------


def _no_provider_keys(monkeypatch) -> None:
    for var in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)


def test_it_flags_distributor_mode_on_with_no_config(tmp_path, monkeypatch):
    """Mode 'on' with no `distributor.yaml` is not 'disabled' — it is a dispatcher that fails
    at the first command, with the registry, the routes and the gates all missing."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".dk" / "distributor.yaml").unlink()

    finding = _finding(proj, "DK030")
    assert finding.level == "error"
    assert finding.remedy == "dkify upgrade --distributor on"


def test_it_flags_a_legacy_dkd_tree(tmp_path, monkeypatch):
    _no_provider_keys(monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".dk/distributor/src").mkdir(parents=True)
    finding = _finding(proj, "DK036")
    assert finding.level == "warn"
    assert finding.remedy == "dkify upgrade"
    assert "DK031" not in _codes(proj)
    assert "DK033" in _codes(proj)


def test_the_shipped_distributor_seed_is_accepted_by_its_own_runtime(tmp_path, monkeypatch):
    """The regression that made `route`/`run`/`allocate` dead on arrival.

    `templates/scaffold/distributor.yaml` once shipped in a state where
    `DistributorConfig.load()` raised on every fresh project. Nothing caught it: the file
    exists, it is valid YAML, and `check` cheerfully reported three providers and a full alias
    pool. This is the gate that keeps the seed loadable by the runtime that has to load it.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert "DK031" not in _codes(proj)


def test_it_flags_a_config_the_dkd_runtime_rejects(tmp_path, monkeypatch):
    """The quiet failure: a distributor.yaml that parses, lists models, and is refused by the
    loader every dispatch path calls first.

    `distributor.yaml` is SEEDED — written once, never refreshed — so a project scaffolded
    before the template was corrected still carries the broken copy and no upgrade replaces it.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".dk" / "distributor.yaml").write_text(
        yaml.dump(
            {
                # openrouter too: the models.yaml lanes' `dkd` column names it (#414).
                "providers": {"openai": {"base_url": "x", "api_key_env": "OPENAI_API_KEY"},
                              "openrouter": {"api_key_env": "OPENROUTER_API_KEY"}},
                # No `family:<name>` tag — the exact shape the registry refuses.
                "models": {"a": {"provider": "openai", "id": "gpt", "tags": ["code"]}},
                "routes": {"default": "a"},
            }
        )
    )

    finding = _finding(proj, "DK031")
    assert finding.level == "error"
    assert "family" in finding.detail
    assert finding.remedy.startswith("mv .dk/distributor.yaml")


def test_it_flags_an_emptied_distributor_registry(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".dk" / "distributor.yaml").write_text("providers: {}\nmodels: {}\n")

    finding = _finding(proj, "DK032")
    # #414: the models live in .dk/models.yaml's lanes, so emptying distributor.yaml's
    # `models:` no longer empties dkd's registry — but no provider still routes nothing.
    assert "no providers" in finding.title
    # And it does NOT also report DK031: an empty registry is refused by the loader too, and
    # two findings for one cause is how a diagnostic starts looking unreliable.
    assert "DK031" not in _codes(proj)


def test_it_flags_unset_provider_keys(tmp_path, monkeypatch):
    """The quiet failure: routing and estimates work without the keys. The first dispatched
    task is where it turns into an authentication error."""
    _no_provider_keys(monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)

    finding = _finding(proj, "DK033")
    assert finding.level == "warn"
    assert "OPENROUTER_API_KEY" in finding.detail
    # The opt-in providers are not dependencies of a fresh project.
    assert "NVIDIA_API_KEY" not in finding.detail
    assert "OPENAI_API_KEY" not in finding.detail


def test_a_provider_key_in_env_local_counts_as_set(tmp_path, monkeypatch):
    """`.env.local` is where the keys actually live. `check` and `doctor` disagreeing about
    whether a variable is set is a bug report about the tools, not about the project."""
    _no_provider_keys(monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".env.local").write_text(
        "NVIDIA_API_KEY=n\nOPENAI_API_KEY=o\nOPENROUTER_API_KEY=r\n"
    )
    assert "DK033" not in _codes(proj)


def test_it_flags_a_key_exported_empty_even_when_env_local_sets_it(tmp_path, monkeypatch):
    """A key EXPORTED EMPTY in the shell beats `.env.local`, exactly the way dkd's own
    `load_env_local` behaves: the process environment always wins, even when the value it
    holds is empty. `missing_env_vars` (via `_dkd_sees`) already gets this right — dkd cannot
    see this key — so `check` warns. `doctor` used to additionally filter with `env_set`,
    which is OR-semantics (process env OR .env.local) and so silently swallowed exactly this
    case: dkd can't see the key, but `env_set` called it set because `.env.local` has it.
    That made `doctor` claim health `check` denies."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".env.local").write_text("OPENROUTER_API_KEY=r\n")

    finding = _finding(proj, "DK033")
    assert finding.level == "warn"
    assert "OPENROUTER_API_KEY" in finding.detail
    assert "not visible to dkd" in finding.detail


def test_it_flags_an_unbootstrapped_dkd_venv(tmp_path, monkeypatch):
    """The single most common state of a fresh clone: the venv is machine-local and never
    travels with the repository, so every distributor command stops at 'dkd binary not found'."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)

    finding = _finding(proj, "DK034")
    assert finding.remedy == "dkify distributor bootstrap"
    monkeypatch.setattr("dkify.dkd_runtime.ready", lambda: proj / "central-runtime")
    assert "DK034" not in _codes(proj)


def test_it_flags_a_stale_price_table(tmp_path, monkeypatch):
    """The quiet failure: a cost quoted off year-old rates renders exactly as confidently as a
    correct one. Nothing breaks; the number is just wrong."""
    from datetime import date, timedelta

    from dkify.distributor import PRICES_STALE_AFTER_DAYS, stamp_prices_synced

    proj = tmp_path / "proj"
    _init(proj, monkeypatch)

    from tests.test_distributor import _age_effective_prices
    _age_effective_prices(proj, date.today() - timedelta(days=PRICES_STALE_AFTER_DAYS + 1))
    finding = _finding(proj, "DK035")
    assert finding.level == "info"  # wrong figures, not a stopped command
    assert finding.remedy == "dkify distributor sync-models"

    stamp_prices_synced(proj, when=date.today())
    assert "DK035" not in _codes(proj)


def test_nothing_distributor_shaped_is_reported_when_the_mode_is_off(tmp_path, monkeypatch):
    _no_provider_keys(monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, distributor={"mode": "off"})
    # The catalogue also serves native Goose lanes when the distributor is off.
    assert not {c for c in _codes(proj) if c.startswith("DK03") and c != "DK037"}


# ---------- DK040-044: the mesh ----------


def _mesh_at(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "mesh"
    monkeypatch.setenv("DK_MESH_DIR", str(root))
    return root


def _backend(root: Path, tag: str = "default"):
    from dkify.mesh.backends import LocalBackend

    backend = LocalBackend(root)
    backend.ensure(tag)
    return backend


def _publish(root: Path, name: str, *, days_ago: int = 0, tag: str = "default"):
    """Enroll `name` and publish a status, optionally as though it happened `days_ago`.

    NOT BY TOUCHING THE MTIME, which is how this helper used to age a status and is the
    bug these tests now pin. `on-git` means the mesh is a clone and git stamps every file
    at checkout, so an mtime-aged fixture passes here and reports the entire mesh as stale
    on a colleague's machine. Age the RECORD, which is what travels.
    """
    from dkify.mesh.records import MeshProject, MeshStatus, utc_now

    backend = _backend(root, tag)
    backend.enroll(MeshProject(name=name, tag=tag))
    backend.put_status(MeshStatus(project=name, tag=tag, branch="main"))
    if days_ago:
        path = root / "projects" / tag / f"{name}.md"
        stamp = (utc_now() - timedelta(days=days_ago)).isoformat()
        path.write_text(
            re.sub(r"^updated_at:.*$", f"updated_at: '{stamp}'", path.read_text(), flags=re.M)
        )
    return backend


def test_it_flags_a_mesh_enabled_project_whose_mesh_did_not_travel(tmp_path, monkeypatch):
    """THE redeploy failure. The mesh lives outside the repository, so `mesh.mode` is committed
    and the mesh is not. On the second machine `/dk-mesh` reads an empty tree and reports no
    peers, no handoffs and no decisions — which reads as 'a quiet week', not 'you are connected
    to nothing'."""
    root = _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-local"})
    assert not root.exists()

    finding = _finding(proj, "DK040")
    assert finding.level == "error"
    assert finding.remedy == "dkify mesh init --mode on-local && dkify mesh enroll"
    assert runner.invoke(app, ["doctor"]).exit_code == 1


def test_the_remedy_for_a_missing_mesh_names_the_configured_remote(tmp_path, monkeypatch):
    _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-gh-custom", "remote": "git@example.com:team/mesh.git"})

    assert (
        _finding(proj, "DK040").remedy
        == "dkify mesh init --mode on-gh-custom --remote git@example.com:team/mesh.git"
        " && dkify mesh enroll"
    )


def test_it_flags_a_project_that_is_in_the_mesh_but_not_visible_in_it(tmp_path, monkeypatch):
    """The mesh exists and reads fine, so nothing looks broken from here — but no peer can see
    this project, and a handoff addressed to it lands where nobody is listening."""
    root = _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-local"})
    _backend(root)

    finding = _finding(proj, "DK041")
    assert finding.remedy == "dkify mesh enroll && dkify mesh publish"
    assert "DK040" not in _codes(proj)


def test_it_flags_this_projects_own_stale_status(tmp_path, monkeypatch):
    """A stale status is worse than none: peers still believe it."""
    root = _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-local", "stale_days": 7})
    _publish(root, "demo", days_ago=30)

    findings = [f for f in collect(proj) if f.code == "DK042"]
    assert [f for f in findings if f.level == "warn" and f.remedy == "dkify mesh publish"]
    assert "DK041" not in _codes(proj)


def test_stale_peers_are_reported_as_information_not_as_our_fault(tmp_path, monkeypatch):
    root = _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-local", "stale_days": 7})
    _publish(root, "demo")
    _publish(root, "otherproj", days_ago=40)

    info = [f for f in collect(proj) if f.code == "DK042" and f.level == "info"]
    assert info and "otherproj" in info[0].detail
    assert info[0].remedy == "dkify mesh status --tag default"


def test_it_flags_an_expired_handoff_and_leaves_a_live_one_alone(tmp_path, monkeypatch):
    """The distinction is the whole point: an open handoff nobody answered six weeks ago still
    blocks whoever filed it, and in `open/` it is indistinguishable from this morning's."""
    from dkify.mesh.records import MeshHandoff

    root = _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-local", "handoff_expiry_days": 30})
    backend = _publish(root, "demo")

    live = backend.open_handoff(
        MeshHandoff(id="", frm="demo", to="peer", topic="live-ask", body="still warm")
    )
    assert not [f for f in collect(proj) if f.code == "DK043"]

    cold = backend.open_handoff(
        MeshHandoff(id="", frm="demo", to="peer", topic="cold-ask", body="nobody answered")
    )
    # Expiry is derived from the content stamp, never from mtime — git does not preserve mtimes
    # and a fresh clone of the coordinator would otherwise look brand new.
    open_dir = root / "handoffs" / "default" / "open"
    cold_path = open_dir / f"{cold.id}.md"
    cold_path.write_text(
        re.sub(r"^opened_at:.*$", "opened_at: '2020-01-01T00:00:00+00:00'",
               cold_path.read_text(), count=1, flags=re.M)
    )

    finding = _finding(proj, "DK043")
    assert finding.level == "warn"
    assert "cold-ask" in finding.detail and "live-ask" not in finding.detail
    assert cold.id in finding.remedy
    # Reported, never moved or stamped: both are still exactly where they were opened.
    assert (open_dir / f"{live.id}.md").exists() and cold_path.exists()


def test_read_only_participation_is_stated_not_scolded(tmp_path, monkeypatch):
    """Read-only is a deliberate way station — orient on a new machine, then enroll. Reporting a
    chosen state as a fault is how people learn to scroll past a diagnostic."""
    root = _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    _edit_config(proj, mesh={"mode": "on-local", "read_only": True})
    _backend(root)

    finding = _finding(proj, "DK044")
    assert finding.level == "info"
    assert finding.remedy == "dkify mesh enroll   # when you are ready to publish"
    # And the two findings that would otherwise scold a read-only project for not publishing
    # are suppressed: not publishing is the point.
    assert "DK041" not in _codes(proj)
    assert not [f for f in collect(proj) if f.code == "DK042" and f.level == "warn"]


def test_nothing_mesh_shaped_is_reported_when_the_mode_is_off(tmp_path, monkeypatch):
    _mesh_at(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert not {c for c in _codes(proj) if c.startswith("DK04")}


# ---------- DK045: telemetry state ----------


def _enable_telemetry(root: Path) -> None:
    """Turn telemetry on the way `dkify telemetry enable` would: three keys + a live sink.

    `events` is the sink that ships before #1597; `otlp` stays off (see FR-013).
    """
    _edit_config(
        root,
        telemetry={
            "enabled": True,
            "org_id": "acme-corp",
            "events": {"enabled": True, "endpoint": "https://api.datakinetic.com"},
        },
    )


def _set_remote(root: Path, url: str) -> None:
    subprocess.run(["git", "remote", "add", "origin", url], cwd=root, capture_output=True)


def test_telemetry_is_dormant_by_default(tmp_path, monkeypatch):
    """A project that never opted in gets NO telemetry finding — the dormant default IS the
    explanation. This is what keeps a fresh clone quiet."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    assert "DK045" not in _codes(proj)


def test_otlp_off_is_explained_when_telemetry_is_enabled(tmp_path, monkeypatch):
    """FR-013: once telemetry is on, why `otlp.enabled` is still false must be said plainly —
    no silent state. The tenancy partition (dk-alchemy#1597) is the reason, and it is a
    note, not a fault."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _enable_telemetry(proj)

    finding = _finding(proj, "DK045")
    assert finding.level == "info"
    assert "otlp" in finding.detail.lower()
    assert "dk-alchemy#1597" in finding.detail


def test_out_of_org_remote_warns_but_does_not_refuse(tmp_path, monkeypatch):
    """A repo outside the known orgs with telemetry on is WARNED, not refused (US-7 open
    question — resolved: warn, per plan Phase 0)."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _enable_telemetry(proj)
    _set_remote(proj, "https://github.com/acme-corp/ledger.git")

    findings = [f for f in collect(proj) if f.code == "DK045"]
    warns = [f for f in findings if f.level == "warn"]
    assert warns, [f.title for f in findings]
    assert "acme-corp" in warns[0].detail
    # warn, not refuse: no DK045 is an error, so `doctor` still exits 0 on telemetry alone.
    assert not [f for f in findings if f.level == "error"]


def test_known_org_remote_does_not_warn(tmp_path, monkeypatch):
    """A Data Kinetic org remote with telemetry on gets the OTLP note but NO out-of-org
    warning — both URL spellings read the same owner."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _enable_telemetry(proj)
    _set_remote(proj, "git@github.com:data-kinetic/dkify.git")

    findings = [f for f in collect(proj) if f.code == "DK045"]
    assert findings  # the OTLP note is still there
    assert not [f for f in findings if f.level == "warn"], [f.title for f in findings]


def test_telemetry_on_with_no_remote_is_not_warned(tmp_path, monkeypatch):
    """No remote is 'not provably outside' — doctor never warns on a remote it cannot
    read."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _enable_telemetry(proj)
    findings = [f for f in collect(proj) if f.code == "DK045"]
    assert not [f for f in findings if f.level == "warn"]


# ---------- DK046: local sqlite store ----------


def test_missing_store_is_dk046(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / ".dk" / "dkify.sqlite").unlink()
    finding = _finding(proj, "DK046")
    assert finding.level == "info"
    assert finding.remedy == "dkify store init"


def test_fresh_project_has_a_store_and_no_dk046(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert (proj / ".dk" / "dkify.sqlite").is_file()
    assert "DK046" not in _codes(proj)


def test_gates_referencing_a_missing_venv_are_flagged_even_without_packs(tmp_path, monkeypatch):
    """#63 (S4b). The shared venv used to be checked only inside the installed_packs
    loop, so a project with `packs: []` whose gates resolve through DK_VENV was checked
    by nothing — and every task exited 127 and rolled back. The check must key on the
    gates, not on the packs."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text("[project]\nname = 'p'\n")  # Python gates (#269)
    _init(proj, monkeypatch)
    # The scaffold ships with the gtm pack (the default) — strip it so this is a true
    # zero-pack project, the state that used to be invisible to doctor.
    cfg = proj / ".dk" / "config.yaml"
    data = yaml.safe_load(cfg.read_text())
    data["packs"] = []
    cfg.write_text(yaml.dump(data))

    findings = [f for f in collect(proj) if f.code == "DK016"]
    assert findings, [f.code for f in collect(proj)]
    assert "setup-runtime.sh" in findings[0].remedy
    assert ".dk/.venv" in findings[0].title

    # Provisioned — the same project with a venv present is clean.
    (proj / ".dk" / ".venv" / "bin").mkdir(parents=True)
    assert not [f for f in collect(proj) if f.code == "DK016"]


def test_untracked_agent_command_surface_is_warn_not_info(tmp_path, monkeypatch):
    """#43. An old project (predating the manifest) classifies its rendered command
    surfaces as UNTRACKED — and doctor used to call that *info*, the severity that does
    not read as a problem, on exactly the projects most likely to be stale. A command
    surface is load-bearing (an agent will execute it): warn, remedy `dkify upgrade`,
    never `--adopt` (which would bless the stale bytes as canonical)."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)

    # Simulate a pre-manifest project: the surface file exists but has NO manifest entry.
    from dkify.scaffold import manifest as mf

    m = mf.load(proj)
    rel = ".claude/skills/dk-specify/SKILL.md"
    assert rel in m.entries, "the scaffold records command surfaces in the manifest"
    del m.entries[rel]
    mf.save(proj, m)
    surface = proj / rel
    surface.write_text(surface.read_text() + "\n# stale pre-manifest bytes\n")

    findings = [f for f in collect(proj) if f.code == "DK002" and "no recorded history" in f.title]
    assert findings, [f.title for f in collect(proj)]
    untracked = findings[0]
    assert untracked.level == "warn", f"command surface must warn, not {untracked.level}"
    assert "agent command surfaces" in untracked.detail
    assert untracked.remedy == "dkify upgrade"
    assert "adopt" not in untracked.remedy


def test_a_venv_behind_the_declared_dependencies_is_reported(tmp_path, monkeypatch):
    """#172. A venv behind pyproject has every directory and binary in place, so DK016
    ("the venv does not exist") passes and nothing else looks. It fails at import time,
    which for a suite means COLLECTION errors — 62 modules on one missing package, while
    doctor said 0 to fix and check said 120/120.
    """
    import venv as venv_module

    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1.0"\n'
        'dependencies = ["rfc8785>=0.1.4,<0.2", "packaging>=24"]\n'
    )
    # symlinks=True: a COPIED uv-managed CPython launcher on macOS cannot find its
    # libpython and dies in dyld, which is the interpreter-does-not-run case below, not
    # the behind-the-declaration case this test is about.
    venv_module.EnvBuilder(with_pip=False, symlinks=True).create(proj / ".dk" / ".venv")

    dk048 = [f for f in collect(proj) if f.code == "DK048"]
    assert dk048, [(f.code, f.title) for f in collect(proj)]
    assert "rfc8785" in dk048[0].detail and "packaging" in dk048[0].detail
    assert dk048[0].level == "warn"           # one command fixes it; not a hard failure
    assert "uv pip install" in dk048[0].remedy


def test_a_venv_whose_interpreter_does_not_run_is_reported(tmp_path, monkeypatch):
    """A probe that never ran found nothing — and 'nothing missing' is the wrong reading.

    Every path resolves (DK016 passes), the interpreter starts and dies before printing a
    byte, and the stdout-only read called that a current venv. Seen on macOS with a copied
    uv-managed CPython launcher. The finding must name the failure, not go quiet.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1.0"\ndependencies = ["packaging>=24"]\n'
    )
    bin_dir = proj / ".dk" / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    probe = bin_dir / "python"
    probe.write_text("#!/bin/sh\necho 'dyld: Library not loaded: libpython' >&2\nexit 127\n")
    probe.chmod(0o755)

    dk048 = [f for f in collect(proj) if f.code == "DK048"]
    assert dk048, [(f.code, f.title) for f in collect(proj)]
    assert "does not run" in dk048[0].title
    assert "Library not loaded" in dk048[0].detail
    assert dk048[0].level == "warn"
    assert "uv venv" in dk048[0].remedy


def test_a_venv_interpreter_that_cannot_be_executed_is_reported(tmp_path, monkeypatch):
    """OSError from exec (a non-executable file) is the same class, not a doctor crash."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1.0"\ndependencies = ["packaging>=24"]\n'
    )
    bin_dir = proj / ".dk" / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "python").write_text("not a binary\n")   # mode 0644: exec fails with EACCES

    dk048 = [f for f in collect(proj) if f.code == "DK048"]
    assert dk048, [(f.code, f.title) for f in collect(proj)]
    assert "does not run" in dk048[0].title
    assert "PermissionError" in dk048[0].detail or "OSError" in dk048[0].detail


def test_a_current_venv_is_not_reported(tmp_path, monkeypatch):
    """The probe must stay silent on a working venv, or it becomes noise people filter."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1.0"\ndependencies = ["packaging>=24"]\n'
    )
    # Symlink the WHOLE venv, not just bin/python: Python derives sys.prefix from the
    # interpreter's own path, so a lone symlinked binary lands in a prefix with no
    # site-packages and would look broken for the wrong reason.
    real_venv = Path(sys.prefix)          # not sys.executable.resolve() — that follows
                                          # through to the base interpreter, which is
                                          # not a venv at all
    if not (real_venv / "pyvenv.cfg").is_file():
        pytest.skip("tests are not running inside a venv; nothing valid to point at")
    (proj / ".dk" / ".venv").symlink_to(real_venv, target_is_directory=True)

    assert not [f for f in collect(proj) if f.code == "DK048"]


def test_a_scaffolded_project_without_a_pyproject_is_never_reported(tmp_path, monkeypatch):
    """The check must not fire on an ordinary dkify project.

    A scaffolded project has no pyproject, and its `.dk/.venv` is a runtime for packs
    and gate tools — not somewhere dkify itself is installed. An earlier draft probed
    for `import dkify` and would have flagged nearly every real project, which is worse
    than the gap it closed.
    """
    import venv as venv_module

    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert not (proj / "pyproject.toml").exists()
    venv_module.EnvBuilder(with_pip=False).create(proj / ".dk" / ".venv")

    assert not [f for f in collect(proj) if f.code == "DK048"]


def test_optional_extras_are_not_treated_as_missing(tmp_path, monkeypatch):
    """An uninstalled extra is a choice, not a fault."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1.0"\ndependencies = []\n'
        '[project.optional-dependencies]\nruntime = ["pandas>=2.0"]\n'
    )
    real_venv = Path(sys.prefix)
    if not (real_venv / "pyvenv.cfg").is_file():
        pytest.skip("tests are not running inside a venv")
    (proj / ".dk" / ".venv").symlink_to(real_venv, target_is_directory=True)

    assert not [f for f in collect(proj) if f.code == "DK048"]


def test_no_venv_at_all_is_dk016_not_dk048(tmp_path, monkeypatch):
    """The two checks must not both fire: one says 'absent', the other says 'behind'."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    assert not (proj / ".dk" / ".venv").exists()
    assert not [f for f in collect(proj) if f.code == "DK048"]
