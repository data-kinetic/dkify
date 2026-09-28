"""Tests for the distributor scaffold integration (init + upgrade + sub-app)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify import distributor as dist
from tests.conftest import make_fake_venv
from dkify.distributor import (
    DEFAULT_DISTRIBUTOR_BLOCK,
    PRICES_STALE_AFTER_DAYS,
    EstimateUnavailable,
    TokenAssumption,
    configured_aliases,
    configured_providers,
    distributor_config,
    ensure_distributor_block,
    estimate_run,
    missing_env_vars,
    prices_age_days,
    prices_path,
    prices_stamp,
    stamp_prices_synced,
)

runner = CliRunner()


@pytest.fixture(autouse=True)
def _cached_init(monkeypatch, scaffold_factory):
    monkeypatch.scaffold_factory = scaffold_factory


def _git_init(path):
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _init_with_distributor_on(tmp_path, monkeypatch, *extra):
    if not any(tmp_path.iterdir()):
        monkeypatch.scaffold_factory(profile="full", agents=("claude",),
                                     distributor="on", extra=extra, destination=tmp_path)
        return
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "test-proj",
            "--ai", "claude", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "on",
            *extra,
        ],
    )
    assert result.exit_code == 0, result.output
    return result


def _init_with_distributor_off(tmp_path, monkeypatch):
    if not any(tmp_path.iterdir()):
        monkeypatch.scaffold_factory(profile="full", agents=("claude",),
                                     distributor="off", destination=tmp_path)
        return
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "test-proj",
            "--ai", "claude", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert result.exit_code == 0, result.output
    return result


# ---------- init: distributor=on ----------


def test_init_with_distributor_on_writes_config_block(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "distributor" in config
    assert config["distributor"]["mode"] == "on"
    assert config["distributor"]["session_start_hook"] is True
    assert config["distributor"]["config_path"] == ".dk/distributor.yaml"


def test_init_with_distributor_on_installs_yaml_files(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    assert (tmp_path / ".dk" / "distributor.yaml").is_file()
    assert (tmp_path / ".dk" / "prices.yaml").is_file()
    assert (tmp_path / ".dk" / "gates.yaml").is_file()
    assert (tmp_path / ".dk" / "memory" / "distributor.md").is_file()


def test_init_with_distributor_on_uses_packaged_runtime(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    assert not (tmp_path / ".dk/distributor").exists()


def test_init_with_distributor_on_creates_telemetry_dir(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    assert (tmp_path / ".dk" / "telemetry" / "runs").is_dir()


def test_init_with_distributor_on_injects_session_start_hook(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    settings = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    commands = [
        h["command"]
        for entry in settings["hooks"].get("SessionStart", [])
        for h in entry["hooks"]
    ]
    assert any("distributor-status-brief.sh" in c for c in commands)


def test_init_with_distributor_on_installs_scripts(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    bash_dir = tmp_path / ".dk" / "scripts" / "bash"
    assert (bash_dir / "distributor-status-brief.sh").is_file()
    assert (bash_dir / "distributor-bootstrap.sh").is_file()


# ---------- upgrade: the vendored tree is not frozen ----------
#
# `.dk/distributor/` was `if src.is_dir() and not dst.exists()` — install-if-absent, never
# refreshed — while `.dk/plane/` was re-vendored every run and `.dk/runtime-base/` was
# re-vendored behind an orphan guard. The frozen one is the largest: a provider layer talking to
# three paid APIs, the router, the gates and the price table. Every project ran whatever version
# it was born at, and a provider fix or a pricing correction reached nobody at all.


def _templates_copy(tmp_path, monkeypatch):
    """A private copy of templates/ so a test can change the template and upgrade against it."""
    import shutil
    from pathlib import Path

    dest = tmp_path / "templates-copy"
    shutil.copytree(
        Path(__file__).parent.parent / "templates",
        dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(dest))
    return dest


def test_upgrade_retires_the_vendored_distributor_tree(rc1_project):
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert not (rc1_project / ".dk/distributor").exists()


def test_upgrade_never_reseeds_the_projects_own_distributor_config(tmp_path, monkeypatch):
    """`distributor.yaml`, `prices.yaml` and `gates.yaml` hold a project's own routes, budgets
    and gate policy. They live at `.dk/` root and are classified SEEDED. Only the code tree
    refreshes — a re-vendor that put the shipped routes back over somebody's tuned ones would
    be a data loss dressed as an upgrade."""
    _templates_copy(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    _init_with_distributor_on(proj, monkeypatch)
    mine = (proj / ".dk" / "distributor.yaml").read_text() + "\n# my routes\n"
    (proj / ".dk" / "distributor.yaml").write_text(mine)

    runner.invoke(app, ["upgrade"])
    assert (proj / ".dk" / "distributor.yaml").read_text() == mine


def test_upgrade_backs_up_a_diverged_distributor_file(rc1_project):
    orphan = rc1_project / ".dk/distributor/src/dkd/providers/local_patch.py"
    orphan.write_text("# never upstreamed\n")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "local_patch.py" in result.output
    assert not orphan.exists()
    saved = list((rc1_project / ".dk/.upgrade-backup").glob("*/.dk/distributor/src/dkd/providers/local_patch.py"))
    assert len(saved) == 1 and saved[0].read_text() == "# never upstreamed\n"


def test_upgrade_preserves_legacy_venv_in_backup(rc1_project):
    marker = rc1_project / ".dk/distributor/.venv/bin/dkd"
    marker.parent.mkdir(parents=True)
    marker.write_text("#!/bin/sh\n")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    saved = list((rc1_project / ".dk/.upgrade-backup").glob("*/.dk/distributor/.venv/bin/dkd"))
    assert len(saved) == 1 and saved[0].read_text() == "#!/bin/sh\n"


# ---------- init: distributor=off ----------


def test_init_with_distributor_off_skips_yaml_files(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    assert not (tmp_path / ".dk" / "distributor.yaml").exists()
    assert not (tmp_path / ".dk" / "prices.yaml").exists()
    assert not (tmp_path / ".dk" / "memory" / "distributor.md").exists()
    # gates.yaml is NOT one of them any more. It gates `dkify implement` on every
    # project, not only on one with a model dispatcher configured — and its own header
    # always claimed it was "consulted by `dkd run` … and by the /dk-implement skill",
    # which could not be true while it installed only with the distributor.
    assert (tmp_path / ".dk" / "gates.yaml").exists()


def test_init_with_distributor_off_skips_runtime_tree(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    assert not (tmp_path / ".dk" / "distributor").exists()


def test_init_with_distributor_off_no_session_start_hook(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    settings = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    commands = [
        h["command"]
        for entry in settings["hooks"].get("SessionStart", [])
        for h in entry["hooks"]
    ]
    assert not any("distributor-status-brief.sh" in c for c in commands)


def test_init_with_distributor_off_records_in_config(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["distributor"]["mode"] == "off"
    assert config["distributor"]["session_start_hook"] is False


# ---------- distributor.yaml schema ----------


def test_distributor_yaml_ships_openrouter_only(tmp_path, monkeypatch):
    """DK-OS decision 1: OpenRouter is the only provider a fresh project depends on."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    data = yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())
    providers = data["providers"]
    assert set(providers) == {"openrouter"}
    assert providers["openrouter"]["api_key_env"] == "OPENROUTER_API_KEY"
    assert providers["openrouter"]["base_url"] == "https://openrouter.ai/api/v1"
    assert "default_headers" in providers["openrouter"]


def _roster(root):
    """dkd's registry as it builds it (#414): each models.yaml lane's `dkd` column, plus
    distributor.yaml's own extras."""
    from dkify.agents.models import dkd_roster

    return dkd_roster(root)[0]


def test_distributor_yaml_models_resolve_to_known_providers(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    data = yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())
    providers = set(data["providers"].keys())
    assert "models" not in data  # #414: the lanes live in .dk/models.yaml
    for alias, body in _roster(tmp_path).items():
        assert body["provider"] in providers, f"{alias} references unknown provider {body['provider']!r}"


def test_distributor_yaml_every_alias_has_family_tag(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    for alias, body in _roster(tmp_path).items():
        family_tags = [t for t in body["tags"] if t.startswith("family:")]
        assert len(family_tags) == 1, f"{alias} must have exactly one family:* tag, got {family_tags!r}"


def test_distributor_yaml_bulk_kinds_route_to_a_cheap_alias(tmp_path, monkeypatch):
    """[CHEAP] — setup and test, the bulk kinds, start on a cheap-tagged alias."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    data = yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())
    for kind in ("setup", "test"):
        alias = data["routes"]["by_task_kind"][kind]
        assert "cheap" in _roster(tmp_path)[alias]["tags"], f"by_task_kind.{kind}={alias!r}"


def test_prices_yaml_covers_all_aliases(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    from dkify.config.layered import effective
    prices = effective("prices", tmp_path)
    missing = set(_roster(tmp_path)) - set(prices.keys())
    assert not missing, f"prices.yaml missing rows for: {missing}"


# ---------- helpers ----------


def test_distributor_config_returns_defaults_when_block_missing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text(yaml.dump({"name": "x"}))
    block = distributor_config(tmp_path)
    assert block["mode"] == "off"
    assert block == DEFAULT_DISTRIBUTOR_BLOCK


def test_ensure_distributor_block_idempotent():
    cfg = {"distributor": {"mode": "on"}}
    assert ensure_distributor_block(cfg) is False  # already present
    assert cfg["distributor"]["mode"] == "on"

    cfg2 = {}
    assert ensure_distributor_block(cfg2) is True
    assert cfg2["distributor"]["mode"] == "off"


def test_missing_env_vars_lists_unset(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    # Only the provider the roster uses is required; the opt-ins are not in this list.
    assert missing_env_vars(tmp_path) == ["OPENROUTER_API_KEY"]


def test_missing_env_vars_empty_when_all_set(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.chdir(tmp_path)
    assert missing_env_vars(tmp_path) == []


def test_configured_providers_and_aliases(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    providers = configured_providers(tmp_path)
    aliases = configured_aliases(tmp_path)
    assert providers == ["openrouter"]
    assert aliases == ["docs", "fast", "judge", "mid", "premium"]


# ---------- distributor sub-app ----------


def test_distributor_status_brief_off_silent(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["distributor", "status", "--brief"])
    assert result.exit_code == 0
    assert result.output.strip() == ""


def test_distributor_status_brief_on_summary(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["distributor", "status", "--brief"])
    assert result.exit_code == 0
    assert "distributor: on" in result.output
    assert "aliases" in result.output


def test_distributor_disable_flips_config(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["distributor", "disable"])
    assert result.exit_code == 0
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["distributor"]["mode"] == "off"
    assert config["distributor"]["session_start_hook"] is False


def test_distributor_enable_flips_config(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["distributor", "enable"])
    assert result.exit_code == 0
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["distributor"]["mode"] == "on"
    assert config["distributor"]["session_start_hook"] is True


def test_distributor_check_with_on_warns_when_no_envs(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    result = runner.invoke(app, ["distributor", "check"])
    assert result.exit_code == 0  # non-fatal warnings
    assert "env var unset" in result.output


# ---------- upgrade --distributor retrofit ----------


def test_upgrade_distributor_on_installs_files(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert not (tmp_path / ".dk" / "distributor.yaml").exists()

    from dkify.scaffold.manifest import tree_hash
    before = tree_hash(tmp_path)
    check = runner.invoke(app, ["upgrade", "--distributor", "on", "--check"])
    assert check.exit_code == 1 and ".dk/prices.yaml" in check.output
    assert tree_hash(tmp_path) == before
    result = runner.invoke(app, ["upgrade", "--distributor", "on"])
    assert result.exit_code == 0, result.output
    settled = runner.invoke(app, ["upgrade", "--check"])
    assert settled.exit_code == 0, settled.output

    assert (tmp_path / ".dk" / "distributor.yaml").is_file()
    assert (tmp_path / ".dk" / "prices.yaml").is_file()
    assert (tmp_path / ".dk" / "gates.yaml").is_file()
    assert not (tmp_path / ".dk" / "distributor").exists()

    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["distributor"]["mode"] == "on"


def test_upgrade_distributor_on_is_idempotent(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    runner.invoke(app, ["upgrade", "--distributor", "on"])
    result2 = runner.invoke(app, ["upgrade", "--distributor", "on"])
    assert result2.exit_code == 0


def test_upgrade_default_does_not_touch_distributor_state(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert not (tmp_path / ".dk" / "distributor.yaml").exists()
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    # Block was added with mode=off (since pre-existing config had off)
    assert config.get("distributor", {}).get("mode") == "off"


# ---------- check.py distributor section ----------


def test_check_warns_when_distributor_on_but_yaml_missing(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    # Delete distributor.yaml to simulate corruption
    (tmp_path / ".dk" / "distributor.yaml").unlink()
    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP);
    # stand one in so this stays a test of the distributor section, not of the unrelated
    # venv finding.
    make_fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0  # non-fatal
    assert "distributor.yaml missing" in result.output or "WARN" in result.output


def test_check_quiet_when_distributor_off(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    make_fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0
    # No distributor warnings should appear
    assert "distributor" not in result.output.lower() or "WARN" not in result.output


# ---------- COMMANDS registration ----------


def test_dk_distribute_and_dk_allocate_commands_registered(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    assert (skills / "dk-distribute" / "SKILL.md").is_file()
    assert (skills / "dk-allocate" / "SKILL.md").is_file()


# ---------- bootstrap on demand ----------
#
# The defect: every passthrough dead-ended at "run bash .dk/scripts/bash/distributor-
# bootstrap.sh" while knowing the exact command. These pin the new behaviour AND the
# non-interactive half of it, which must stay exactly as unhelpful as before — a CI job that
# silently spends two minutes building a venv is worse than an error.


class _FakeProc:
    """Stands in for the `Popen` object `_passthrough` now waits on (round 2 of dkify
    #312 switched it from `subprocess.run` to `Popen` so the SIGINT handling around the
    wait could change without touching how the child itself is spawned). `pid` is this
    test process's own, so `_passthrough`'s `os.getpgid(pid) == os.getpgrp()` check reads
    the ordinary same-group case, same as a real same-group child would."""

    def __init__(self, returncode: int):
        self.pid = os.getpid()
        self._returncode = returncode

    def wait(self) -> int:
        return self._returncode

    def send_signal(self, sig: int) -> None:  # pragma: no cover - not exercised here
        pass


class _FakeRun:
    """Records runtime builds and launches without installing or contacting providers."""

    def __init__(self, *, bootstrap_code: int = 0, dkd_code: int = 0):
        self.calls: list[list[str]] = []
        self.bootstrap_code = bootstrap_code
        self.dkd_code = dkd_code

    def __call__(self, cmd, **kwargs):
        cmd = [str(c) for c in cmd]
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, self.dkd_code, stdout="", stderr="")

    def popen(self, cmd, **kwargs) -> _FakeProc:
        self.calls.append([str(c) for c in cmd])
        return _FakeProc(self.dkd_code)

    @property
    def bootstraps(self) -> list[list[str]]:
        return [c for c in self.calls if c[0] == "build-central"]


def _fake_subprocess(monkeypatch, **kw) -> _FakeRun:
    from dkify import dkd_runtime, pin
    identity = pin.installed_identity()
    monkeypatch.setattr(pin, "installed_identity", lambda: identity)
    fake = _FakeRun(**kw)
    monkeypatch.setenv("HOME", str(Path.cwd() / "test-home"))
    def build(path, expected):
        fake.calls.append(["build-central", str(path)])
        if fake.bootstrap_code:
            raise subprocess.CalledProcessError(fake.bootstrap_code, ["build-central"])
        (path / "bin").mkdir()
        (path / "bin/python").symlink_to(sys.executable)
        script = path / "bin/dkd"
        script.write_text(f"#!{path}/bin/python\n")
        script.chmod(0o755)
        return {}
    monkeypatch.setattr(dkd_runtime, "_build", build)
    monkeypatch.setattr(dkd_runtime, "_probe", lambda path: {
        "python": dkd_runtime.python_abi(), "dkd": str(path / "dkd/__init__.py"),
        "interpreter": str(Path(sys._base_executable).resolve())})
    monkeypatch.setattr(dist.subprocess, "run", fake)
    monkeypatch.setattr(dist.subprocess, "Popen", fake.popen)
    return fake


def test_run_without_venv_in_non_tty_fails_with_the_command_rather_than_bootstrapping(
    tmp_path, monkeypatch
):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dist, "_is_interactive", lambda: False)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "run", "--task", "T001"])

    assert result.exit_code == 1
    assert "dkify distributor bootstrap" in result.output
    assert "--bootstrap" in result.output  # how to opt in without a prompt
    assert fake.calls == [], "no venv may be built in a non-TTY without an explicit flag"


def test_run_with_bootstrap_flag_builds_the_venv_then_runs_without_asking(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dist, "_is_interactive", lambda: False)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "run", "--task", "T001", "--bootstrap"])

    assert result.exit_code == 0, result.output
    assert len(fake.bootstraps) == 1
    assert ".dk/runtimes/.dkd-" in fake.bootstraps[0][1]
    # And it went on to run the thing that was asked for.
    assert fake.calls[-1][0].endswith("/bin/dkd")
    # dkd run takes a positional task id; do not forward the wrapper's --task flag.
    assert fake.calls[-1][1:] == ["run", "T001"]


def test_no_bootstrap_flag_refuses_to_build_even_with_a_tty(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dist, "_is_interactive", lambda: True)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "report", "--no-bootstrap"])

    assert result.exit_code == 1
    assert fake.calls == []
    assert "dkify distributor bootstrap" in result.output


def test_interactive_prompt_declined_builds_nothing_and_still_prints_the_command(
    tmp_path, monkeypatch
):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dist, "_is_interactive", lambda: True)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "report"], input="n\n")

    assert result.exit_code == 1
    assert fake.calls == []
    assert "dkify distributor bootstrap" in result.output


def test_interactive_prompt_accepted_bootstraps_once(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dist, "_is_interactive", lambda: True)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "report"], input="y\n")

    assert result.exit_code == 0, result.output
    assert len(fake.bootstraps) == 1


def test_failed_bootstrap_does_not_then_invoke_dkd(tmp_path, monkeypatch):
    """A venv build that failed leaves no binary; running anyway would produce a second,
    unrelated-looking error."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch, bootstrap_code=1)

    result = runner.invoke(app, ["distributor", "route", "--task", "T001", "--bootstrap"])

    assert result.exit_code == 1
    assert len(fake.calls) == 1  # the bash script, and nothing after it
    assert "CalledProcessError" in result.output


def test_bootstrap_script_delegates_arguments_from_subdirectory(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    script = tmp_path / ".dk/scripts/bash/distributor-bootstrap.sh"
    binary = tmp_path / "fake-bin/dkify"
    binary.parent.mkdir()
    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary.parent) + os.pathsep + os.environ["PATH"])
    subdir = tmp_path / "src/deep"
    subdir.mkdir(parents=True)
    proc = subprocess.run(["bash", str(script), "--force"], cwd=subdir, capture_output=True, text=True)
    assert proc.returncode == 0
    assert proc.stdout.splitlines() == ["distributor", "bootstrap", "--force"]


# ---------- prices.yaml freshness ----------


def test_prices_age_days_is_none_when_there_is_no_price_table(tmp_path, monkeypatch):
    _init_with_distributor_off(tmp_path, monkeypatch)
    assert prices_path(tmp_path) is None
    assert prices_age_days(tmp_path) is None


def test_prices_age_days_falls_back_to_last_verified_when_nobody_has_ever_synced(
    tmp_path, monkeypatch
):
    """A never-synced table is not an unknown-age table: the hand-typed row dates bound it."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    stamp = prices_stamp(tmp_path)
    assert stamp.source == "last_verified"
    assert stamp.age_days == (date.today() - stamp.when).days


def test_sync_models_stamps_last_synced_so_the_table_cannot_drift_unrecorded(
    tmp_path, monkeypatch
):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "sync-models", "--bootstrap"])

    assert result.exit_code == 0, result.output
    raw = yaml.safe_load((tmp_path / ".dk/prices.yaml").read_text())
    assert raw["_meta"]["last_synced"] == date.today()
    # Probe freshness does not certify rates inherited from another source.
    stamp = prices_stamp(tmp_path)
    assert stamp.source == "last_verified"
    assert stamp.when is not None


def test_sync_models_failure_does_not_stamp_a_sync_that_did_not_happen(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    _fake_subprocess(monkeypatch, dkd_code=2)

    result = runner.invoke(app, ["distributor", "sync-models", "--bootstrap"])

    assert result.exit_code == 2
    assert prices_stamp(tmp_path).source == "last_verified"


def test_stamping_preserves_the_header_that_says_where_to_refresh_prices(tmp_path, monkeypatch):
    """A yaml round-trip would drop the comment block naming the three pricing pages."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    path = tmp_path / ".dk/prices.yaml"
    path.write_text("# openrouter.ai/{slug} provider pages\n" + path.read_text())
    before = path.read_text()
    stamp_prices_synced(tmp_path)
    after = (tmp_path / ".dk" / "prices.yaml").read_text()

    assert "openrouter.ai/{slug} provider pages" in after
    assert after.count("last_synced:") == 1
    # Only the stamp line moved.
    changed = [
        (a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b
    ]
    assert not changed  # A fresh sparse document gets an appended metadata block.
    assert after.startswith(before)


def test_stamping_is_idempotent_and_never_appends_a_second_meta_block(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    stamp_prices_synced(tmp_path)
    stamp_prices_synced(tmp_path)
    text = (tmp_path / ".dk" / "prices.yaml").read_text()
    assert text.count("_meta:") == 1
    assert text.count("last_synced:") == 1


def test_stale_prices_surface_in_status_and_check(tmp_path, monkeypatch):
    """`sync-models` used to leave no trace, so nothing on any screen said the rates were old."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    old = date.today() - timedelta(days=PRICES_STALE_AFTER_DAYS + 5)
    _age_effective_prices(tmp_path, old)

    status = runner.invoke(app, ["distributor", "status"])
    assert "stale" in status.output

    brief = runner.invoke(app, ["distributor", "status", "--brief"])
    assert "prices" in brief.output

    check = runner.invoke(app, ["distributor", "check"])
    assert "sync-models" in check.output


def test_fresh_prices_stay_out_of_the_session_start_line(tmp_path, monkeypatch):
    """A freshness number that is fine is noise on a line people read every session."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    stamp_prices_synced(tmp_path)

    brief = runner.invoke(app, ["distributor", "status", "--brief"])

    assert "prices" not in brief.output


# ---------- dry-run cost estimate ----------

_TASKS_MD = """# Tasks — demo

## Phase 1 — Setup
- [x] T001 Create the package skeleton
- [ ] T002 Wire the CLI entry point

## Phase 2 — Core
- [ ] T003 Add the loader module
- [ ] T004 [model:opus] Add the parser module
"""


def _with_tasks(tmp_path, body: str = _TASKS_MD, feature: str = "001-demo") -> Path:
    path = tmp_path / ".dk" / "specs" / feature / "tasks.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return path


def test_estimate_prices_undone_rows_through_the_real_router_and_skips_done_ones(
    tmp_path, monkeypatch
):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    est = estimate_run(tmp_path, feature="001-demo")

    assert [r.task_id for r in est.rows] == ["T002", "T003", "T004"]
    assert est.skipped_done == 1
    # Route table: setup -> fast, code -> mid; T004 carries a pre-3.0 marker (opus), read
    # as its lane (#414).
    assert [r.impl_alias for r in est.rows] == ["fast", "mid", "premium"]
    assert est.total_usd > 0
    assert est.unpriced_aliases == (), "every routed alias must have a price row"


_TASKS_MD_HELD = """# Tasks — demo

## Phase 1 — Setup
- [x] T001 Create the package skeleton
- [ ] ⏸ T002 (deferred — operator-sign-off) Wire the CLI entry point

## Phase 2 — Core
- [ ] ⛔ T003 Rotate keys
- [ ] T004 Add the loader module
"""


def test_held_rows_are_counted_and_reported_separately_from_done_ones(tmp_path, monkeypatch):
    """A held row (⏸ deferred / ⛔ blocked) is unfinished work someone chose to skip, not
    work already behind you — folding it into "already done" hid the deferral."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path, _TASKS_MD_HELD)

    est = estimate_run(tmp_path, feature="001-demo")

    assert [r.task_id for r in est.rows] == ["T004"]
    assert est.skipped_done == 1
    assert est.skipped_held == 2


def test_the_estimate_summary_line_names_held_rows_separately(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path, _TASKS_MD_HELD)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo", "--estimate"])

    assert result.exit_code == 0, result.output
    out = " ".join(result.output.split())
    assert "1 already done, 2 held (deferred/blocked) and skipped" in out


def test_estimate_honours_an_explicit_model_marker_over_the_route_table(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    est = estimate_run(tmp_path, feature="001-demo")
    marked = [r for r in est.rows if r.task_id == "T004"][0]

    assert marked.impl_alias == "premium"
    assert marked.predicate == "marker"


def test_estimate_needs_no_venv_and_makes_no_subprocess_call(tmp_path, monkeypatch):
    """An estimate you can only get after a two-minute pip install is an estimate nobody runs."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo", "--estimate"])

    assert result.exit_code == 0, result.output
    assert fake.calls == []
    assert not (tmp_path / ".dk" / "distributor" / ".venv").exists()


def test_estimate_states_the_token_assumption_beside_the_number(tmp_path, monkeypatch):
    """The count is a stipulation, not a measurement; printing the total without it would make
    a guess look like an invoice."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app,
        ["distributor", "run", "--feature", "001-demo", "--estimate", "--prompt-tokens", "1234"],
    )

    assert result.exit_code == 0, result.output
    out = " ".join(result.output.split())
    assert "estimate, not a measurement" in out
    assert "1,234 prompt" in out
    assert "ASSUMED" in out
    assert "floor, not a ceiling" in out


def test_estimate_scales_linearly_with_assumed_attempts(tmp_path, monkeypatch):
    """Escalation retries are the difference between the quote and the invoice; they have to be
    expressible."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    once = estimate_run(tmp_path, feature="001-demo")
    thrice = estimate_run(tmp_path, feature="001-demo", assumption=TokenAssumption(attempts=3))

    assert thrice.total_usd == pytest.approx(once.total_usd * 3)


def test_estimate_without_a_reviewer_is_cheaper_than_with_one(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    with_rev = estimate_run(tmp_path, feature="001-demo")
    without = estimate_run(
        tmp_path, feature="001-demo", assumption=TokenAssumption(include_reviewer=False)
    )

    assert without.total_usd < with_rev.total_usd
    assert all(r.reviewer_alias is None for r in without.rows)


def test_estimate_charges_reasoning_tokens_on_thinking_capable_aliases(tmp_path, monkeypatch):
    """Assuming zero hidden reasoning tokens is the easiest way to under-quote a run by half."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    default = estimate_run(tmp_path, feature="001-demo")
    zeroed = estimate_run(tmp_path, feature="001-demo", assumption=TokenAssumption(thinking=0))

    assert default.total_usd > zeroed.total_usd


def test_estimate_flags_a_same_family_reviewer_instead_of_pricing_a_review_that_cannot_run(
    tmp_path, monkeypatch
):
    """[FAMLY] makes the real run refuse the task; charging for its review would invent spend."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(
        tmp_path,
        "## Phase 1 — Core\n"
        "- [ ] T010 [model:sonnet] [reviewer:opus] Add the loader\n",
    )

    est = estimate_run(tmp_path, feature="001-demo")
    row = est.rows[0]

    assert row.impl_alias == "mid"
    assert row.reviewer_alias is None
    assert row.reviewer_usd is None
    assert "FAMLY" in (row.error or "")


def test_estimate_records_an_unknown_marker_as_a_row_error_instead_of_dying(tmp_path, monkeypatch):
    """One typo'd alias on row 40 must not throw away the other 39 rows' answer."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(
        tmp_path,
        "## Phase 1 — Core\n"
        "- [ ] T010 Add the loader module\n"
        "- [ ] T011 [model:no-such-model] Add the parser module\n",
    )

    est = estimate_run(tmp_path, feature="001-demo")

    assert est.rows[0].impl_usd is not None
    assert est.rows[1].impl_alias is None
    assert "no-such-model" in (est.rows[1].error or "")


# ---------- M6: --estimate with --parallel / --model ----------


def test_estimate_with_parallel_notes_it_is_ignored_and_still_prices(tmp_path, monkeypatch):
    """`--parallel` cannot change what a run costs; it must not be silently dropped either —
    an operator who typed it should be told it did nothing, not left to wonder."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--estimate", "--parallel", "4"]
    )

    assert result.exit_code == 0, result.output
    assert "--parallel does not affect the estimate" in result.output
    assert "budget_usd_per_run" in result.output  # the estimate still ran


def test_estimate_with_model_forces_every_row_onto_that_alias(tmp_path, monkeypatch):
    """dkd's own `run --model` overrides every task's routed/marked alias by replacing its
    `model_marker` before resolution (`_replace_marker`). The estimate path can do exactly
    the same thing before calling the router, so `--model` prices the forced plan rather
    than being dropped."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    est = estimate_run(tmp_path, feature="001-demo", model="docs")

    assert [r.task_id for r in est.rows] == ["T002", "T003", "T004"]
    # T004 carried an explicit [model:opus] marker; --model overrides it too, same as `dkd run`.
    assert [r.impl_alias for r in est.rows] == ["docs", "docs", "docs"]
    assert est.unpriced_aliases == ()


def test_estimate_with_model_forwards_through_the_cli(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--estimate", "--model", "docs"]
    )

    assert result.exit_code == 0, result.output
    assert "docs" in result.output


def test_estimate_with_an_unknown_model_alias_fails_instead_of_pricing_the_wrong_plan(
    tmp_path, monkeypatch
):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app,
        ["distributor", "run", "--feature", "001-demo", "--estimate", "--model", "no-such-model"],
    )

    assert result.exit_code != 0
    assert "no-such-model" in result.output


def test_estimate_compares_the_total_against_the_configured_budget(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo", "--estimate"])

    assert "budget_usd_per_run" in result.output


def test_estimate_says_so_when_the_prices_it_used_are_stale(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)
    _age_effective_prices(tmp_path, date.today() - timedelta(days=400))

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo", "--estimate"])

    out = " ".join(result.output.split())
    assert "stale rates" in out
    assert "sync-models" in out


def test_estimate_refuses_to_guess_between_two_features(tmp_path, monkeypatch):
    """Pricing the wrong feature's run is worse than an error."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path, feature="001-demo")
    _with_tasks(tmp_path, feature="002-other")

    with pytest.raises(EstimateUnavailable) as e:
        estimate_run(tmp_path)
    assert "--feature" in str(e.value)


def test_estimate_without_a_vendored_runtime_uses_the_package(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert not (tmp_path / ".dk/distributor").exists()
    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo", "--estimate"])
    assert result.exit_code == 0, result.output


def test_shipped_escalation_chains_contain_no_reviewer_eligible_alias(tmp_path, monkeypatch):
    """D010: one reviewer alias in an implementer chain makes DistributorConfig.load() raise,
    which takes route/run/allocate down with it. `refactor` shipped with exactly that, so no
    generated project's distributor config had ever loaded."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    data = yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())

    for kind, chain in (data.get("escalation_chain") or {}).items():
        for alias in chain:
            tags = set(_roster(tmp_path)[alias]["tags"])
            assert not tags & {"review", "judge"}, (
                f"escalation_chain.{kind} names reviewer-eligible {alias!r}"
            )


def test_no_shipped_route_target_shares_a_family_with_the_shipped_reviewer(tmp_path, monkeypatch):
    """[FAMLY] is checked at dispatch, so a reviewer sharing a family with a routed implementer
    is not a warning — it refuses the task. `refactor` and the "User Story" phase both routed to
    claude-sonnet-impl while the default judge was claude-opus-reviewer: anthropic on both
    sides, every such task dead on arrival."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    data = yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())

    def family(alias):
        return next(t for t in _roster(tmp_path)[alias]["tags"] if t.startswith("family:"))

    routes = data["routes"]
    reviewer = routes["by_task_kind"]["review"]
    implementers = {
        *(v for k, v in routes["by_task_kind"].items() if k != "review"),
        *(routes.get("by_phase_label") or {}).values(),
        routes["default"],
    }
    for alias in implementers:
        assert family(alias) != family(reviewer), (
            f"route target {alias!r} shares {family(alias)} with reviewer {reviewer!r}"
        )


def test_shipped_distributor_yaml_loads_in_the_vendored_runtime(tmp_path, monkeypatch):
    """The end of that same defect: a config the vendored loader rejects is a dead scaffold."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    _with_tasks(tmp_path)

    # Raises EstimateUnavailable if the vendored loader rejects the shipped config.
    est = estimate_run(tmp_path, feature="001-demo")

    assert est.rows


def test_plan_first_is_forwarded_to_dkd(tmp_path, monkeypatch):
    """`--plan-first` is a dkd flag; the wrapper must pass it through, not swallow it."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(
        app, ["distributor", "run", "--task", "T001", "--plan-first", "--bootstrap"]
    )

    assert result.exit_code == 0, result.output
    assert fake.calls[-1][1:] == ["run", "T001", "--plan-first"]


def test_plan_first_without_key_writes_markers_and_does_not_call_workers(
    tmp_path, monkeypatch, request
):
    """Offline fallback: heuristic allocate writes [model:] and never hits the executor."""
    import sys

    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    tasks = _with_tasks(
        tmp_path,
        body="- [ ] T010 implement the loader module\n",
        feature="001-demo",
    )
    from dkify.dkd_runtime import source_dir
    src = source_dir() / "src"

    def _dkd_modules():
        return [n for n in list(sys.modules) if n == "dkd" or n.startswith("dkd.")]

    saved = {n: sys.modules[n] for n in _dkd_modules()}

    def _restore():
        # `syspath_prepend` is undone, but modules imported from THIS test's vendored copy
        # stayed in sys.modules: every later test ran dkd from this tmp dir (CI tracebacks
        # through `test_plan_first_without_key_wr0/.dk/distributor/src/dkd/…`), mixed with
        # classes imported at collection from the checkout. Put the checkout's back.
        for name in _dkd_modules():
            del sys.modules[name]
        sys.modules.update(saved)

    request.addfinalizer(_restore)
    for name in saved:
        del sys.modules[name]
    monkeypatch.syspath_prepend(str(src))
    from dkd.config import DistributorConfig
    from dkd.planner import plan_first

    config = DistributorConfig.load(tmp_path / ".dk" / "distributor.yaml")
    classifications, source = plan_first(
        tasks, config, feature="001-demo", repo_root=tmp_path
    )

    assert source == "allocate"
    assert classifications
    assert "[model" not in tasks.read_text()
    assert tasks.with_name("tasks.routing.json").is_file()
    plans = list((tmp_path / ".dk" / "telemetry" / "dispatch_plans").glob("*.json"))
    assert plans, "planner records a dispatch plan even on the allocate fallback"


def test_tasks_flag_is_rejected_outside_estimate_rather_than_forwarded(tmp_path, monkeypatch):
    """`dkd run` has no --tasks; forwarding it would surface as an opaque usage error."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "run", "--tasks", "x/tasks.md"])

    assert result.exit_code == 2
    assert fake.calls == []


# ---------- item 14: status/check resolve keys the way dkd does ----------

_SECRET = "sk-or-v1-0123456789abcdefSECRET"


def _add_nvidia_as_an_in_use_provider(tmp_path):
    """Route a model to `nvidia` so its key becomes required, not merely optional (PR 1's
    `_providers_in_use` filter). Mirrors
    `test_openrouter_roster.test_a_provider_the_project_opts_into_is_required_again`."""
    path = tmp_path / ".dk" / "distributor.yaml"
    data = yaml.safe_load(path.read_text())
    data["providers"]["nvidia"] = {
        "base_url": "https://integrate.api.nvidia.com/v1",
        "api_key_env": "NVIDIA_API_KEY",
    }
    # An alias no lane covers: distributor.yaml's own `models:` still holds it (#414).
    data.setdefault("models", {})["deepseek-pro"] = {
        "provider": "nvidia",
        "id": "deepseek-ai/deepseek-v4-pro",
        "ctx": 131072,
        "tags": ["code", "family:deepseek"],
    }
    path.write_text(yaml.dump(data, sort_keys=False))


def _only_openrouter_in_env_local(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    _add_nvidia_as_an_in_use_provider(tmp_path)
    for var in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / ".env.local").write_text(
        f"# provider keys\nexport OPENROUTER_API_KEY=\"{_SECRET}\"\nNVIDIA_API_KEY=\n"
    )


def test_missing_env_vars_reads_env_local_like_dkd(tmp_path, monkeypatch):
    _only_openrouter_in_env_local(tmp_path, monkeypatch)
    missing = missing_env_vars(tmp_path)
    assert "OPENROUTER_API_KEY" not in missing
    # An empty value in .env.local is not a key. NVIDIA is in use (see
    # _add_nvidia_as_an_in_use_provider), so its key must be reported missing.
    assert "NVIDIA_API_KEY" in missing
    # OPENAI is not used by any model — PR 1 makes it optional, never "missing".
    assert "OPENAI_API_KEY" not in missing


def test_a_key_the_process_holds_empty_is_missing_even_if_env_local_has_it(tmp_path, monkeypatch):
    """dkd's loader never overrides a key already in the process environment, even ''."""
    _only_openrouter_in_env_local(tmp_path, monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    assert "OPENROUTER_API_KEY" in missing_env_vars(tmp_path)


def test_status_and_check_count_env_local_and_never_print_the_value(tmp_path, monkeypatch):
    _only_openrouter_in_env_local(tmp_path, monkeypatch)
    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP);
    # stand one in so `project_check` below stays 0 and this test stays about env-var
    # handling.
    make_fake_venv(tmp_path)
    status = runner.invoke(app, ["distributor", "status"])
    brief = runner.invoke(app, ["distributor", "status", "--brief"])
    check = runner.invoke(app, ["distributor", "check"])
    project_check = runner.invoke(app, ["check"])
    for result in (status, brief, check, project_check):
        assert result.exit_code == 0, result.output
        assert _SECRET not in result.output
        assert "0123456789abcdef" not in result.output
    assert "env var unset: OPENROUTER_API_KEY" not in check.output
    assert "env var unset: OPENROUTER_API_KEY" not in project_check.output
    assert "OPENROUTER_API_KEY" not in brief.output


def test_no_env_local_falls_back_to_the_process_environment(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert not (tmp_path / ".env.local").exists()
    for var in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(var, "x")
    assert missing_env_vars(tmp_path) == []
    # OPENROUTER is the only in-use provider in the default scaffold, so it is the only key
    # `missing_env_vars` ever checks here.
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert missing_env_vars(tmp_path) == ["OPENROUTER_API_KEY"]


# ---------- run: every dkd flag reaches dkd ----------
#
# `dkify distributor run` is a wrapper, and until DK-OS PR 4 it forwarded four of dkd's nine
# run options. `--parallel` was one of the five it dropped, so every feature walk ran one task
# at a time however wide its waves were, and nothing said so.


@pytest.mark.parametrize(
    "flags",
    [
        ["--parallel", "2"],
        ["--model", "sonnet"],
        ["--no-commit"],
        ["--allow-dirty"],
        ["--allow-self-review"],
    ],
)
def test_run_forwards_each_dkd_run_flag(tmp_path, monkeypatch, flags):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", *flags, "--bootstrap"]
    )

    assert result.exit_code == 0, result.output
    assert fake.calls[-1][1:] == ["run", "--feature", "001-demo", *flags]


def test_run_forwards_every_flag_together_in_one_stable_order(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(
        app,
        [
            "distributor", "run", "--task", "T001", "--feature", "001-demo",
            "--allow-self-review", "--allow-dirty", "--no-commit", "--model", "sonnet",
            "--parallel", "3", "--plan-first", "--dry-run", "--bootstrap",
        ],
    )

    assert result.exit_code == 0, result.output
    assert fake.bootstraps == []
    assert fake.calls[-1][1:4] == ["-P", "-m", "dkd.cli"]
    assert fake.calls[-1][4:] == [
        "run", "T001", "--feature", "001-demo", "--dry-run", "--plan-first",
        "--parallel", "3", "--model", "sonnet", "--no-commit", "--allow-dirty",
        "--allow-self-review",
    ]


def test_run_without_parallel_leaves_dkd_on_its_own_default(tmp_path, monkeypatch):
    """No `--parallel` means dkd decides, not a wrapper-side `--parallel 1` pinned in."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-demo", "--bootstrap"])

    assert result.exit_code == 0, result.output
    assert fake.calls[-1][1:] == ["run", "--feature", "001-demo"]


def test_parallel_below_one_is_refused_before_dkd_is_called(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    fake = _fake_subprocess(monkeypatch)

    result = runner.invoke(
        app, ["distributor", "run", "--feature", "001-demo", "--parallel", "0", "--bootstrap"]
    )

    assert result.exit_code == 2
    assert fake.calls == []


def test_the_wrapper_declares_every_option_dkd_run_declares(monkeypatch):
    """The drift guard. A flag added to `dkd run` and not to the wrapper fails here, by name,
    instead of being dropped silently the way `--parallel` was."""
    import typer.main

    pytest.importorskip(
        "openai", reason='requires `pip install -e "templates/scaffold-distributor[dev]"`'
    )
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "templates" / "scaffold-distributor" / "src")
    )
    from dkd.cli import app as dkd_app

    def options(command) -> set[str]:
        return {o for p in command.params if p.param_type_name == "option" for o in p.opts}

    dkd_run = typer.main.get_command(dkd_app).commands["run"]
    wrapper_run = typer.main.get_command(dist.distributor_app).commands["run"]

    missing = options(dkd_run) - options(wrapper_run)
    assert not missing, f"`dkify distributor run` does not accept {sorted(missing)}"


# ---------- one gate definition: distributor.yaml `gates:` is retired ----------

#: The block every distributor.yaml scaffolded before DK-OS PR 4 carried, verbatim.
_LEGACY_GATES_BLOCK = """

gates:
  # Gates run from repo_root. Override per project as needed.
  - name: ruff
    command: "ruff check ."
    must_exit: 0
    timeout_s: 60
  - name: mypy
    command: "mypy --strict src/"
    must_exit: 0
    timeout_s: 120
  - name: pytest
    command: "pytest -x -q"
    must_exit: 0
    timeout_s: 180
"""


def test_the_scaffolded_distributor_yaml_carries_no_gates_block(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    data = yaml.safe_load((tmp_path / ".dk" / "distributor.yaml").read_text())
    assert "gates" not in data, "gates live in .dk/gates.yaml; distributor.yaml must not define a second list"
    assert (tmp_path / ".dk" / "gates.yaml").is_file()


def test_upgrading_a_pre_change_project_warns_its_distributor_gates_are_ignored(tmp_path, monkeypatch):
    """A project scaffolded before the change still has the old block. Upgrade says so, and
    leaves both files alone — distributor.yaml and gates.yaml are the project's own (SEEDED)."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    dist_yaml = tmp_path / ".dk" / "distributor.yaml"
    dist_yaml.write_text(dist_yaml.read_text() + _LEGACY_GATES_BLOCK)
    before_dist = dist_yaml.read_text()
    before_gates = (tmp_path / ".dk" / "gates.yaml").read_text()

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    for fragment in ("Deprecated", "distributor.yaml", "gates:", "ignored", ".dk/gates.yaml"):
        assert fragment in result.output, fragment
    assert dist_yaml.read_text() == before_dist
    assert (tmp_path / ".dk" / "gates.yaml").read_text() == before_gates


def test_upgrade_check_reports_legacy_distributor_gates_without_writing(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    dist_yaml = tmp_path / ".dk" / "distributor.yaml"
    dist_yaml.write_text(dist_yaml.read_text() + _LEGACY_GATES_BLOCK)
    before = dist_yaml.read_text()

    result = runner.invoke(app, ["upgrade", "--check"])

    assert "Deprecated" in result.output and "ignored" in result.output
    assert dist_yaml.read_text() == before


def test_upgrade_says_nothing_about_gates_on_a_current_project(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert "Deprecated" not in result.output


def test_legacy_gates_detection_tolerates_a_missing_or_unparseable_distributor_yaml(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    dist_yaml = tmp_path / ".dk" / "distributor.yaml"
    dist_yaml.write_text("gates: [unclosed\n")
    assert dist.has_legacy_gates(tmp_path) is False
    dist_yaml.unlink()
    assert dist.has_legacy_gates(tmp_path) is False


def test_legacy_gates_detection_is_silent_on_an_empty_gates_list(tmp_path, monkeypatch):
    """Controller ruling (Task 3 review, folded into Task 4): truthiness, not membership —
    `gates: []` must stay silent, matching dkd's own `DEPRECATED_KEYS["gates"]` check, which
    only fires on a *populated* block. `"gates" in data` would warn on an empty list too."""
    _init_with_distributor_on(tmp_path, monkeypatch)
    dist_yaml = tmp_path / ".dk" / "distributor.yaml"
    dist_yaml.write_text(dist_yaml.read_text() + "\ngates: []\n")
    assert dist.has_legacy_gates(tmp_path) is False


def test_legacy_gates_detection_fires_on_a_populated_gates_block(tmp_path, monkeypatch):
    _init_with_distributor_on(tmp_path, monkeypatch)
    dist_yaml = tmp_path / ".dk" / "distributor.yaml"
    dist_yaml.write_text(dist_yaml.read_text() + _LEGACY_GATES_BLOCK)
    assert dist.has_legacy_gates(tmp_path) is True


# --- `_passthrough` must not double-interrupt its `dkd` child (dkify #312) ------------------
#
# Fix round 1 used `subprocess.run` and set SIG_IGN in US before spawning — which a real
# child proved wrong: POSIX exec() is the one place that PRESERVES a SIG_IGN disposition
# rather than resetting it to SIG_DFL, so the child inherited "SIGINT ignored" and never
# installed Python's own KeyboardInterrupt handler at all. A real child, sent SIGINT while
# started that way, just kept sleeping. These tests use real subprocesses and real signal
# delivery — a mock of `subprocess.run` cannot see this class of bug.


def _stub_ensure_dkd(monkeypatch, binary: Path) -> None:
    """`_passthrough` calls `ensure_dkd` then `validate_runtime_abi` before ever touching
    `subprocess.Popen`; stub both so a test reaches the SIGINT handling without a real venv."""
    from dkify import pin
    identity = pin.installed_identity()
    monkeypatch.setattr(pin, "installed_identity", lambda: identity)
    monkeypatch.setattr(dist, "ensure_dkd", lambda *a, **k: binary)
    monkeypatch.setattr(dist, "validate_runtime_abi", lambda *a, **k: None)


def test_a_sig_ign_parent_before_spawning_mutes_sigint_in_its_child(tmp_path):
    """Fix-round-1 regression check, isolated from `_passthrough`: if the PARENT sets
    SIG_IGN before calling Popen, the child inherits it through exec (the one disposition
    exec() preserves) and never sees Ctrl-C — real process, real signal, real proof of the
    bug fix-round-1 shipped."""
    import signal

    prev = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(2); print('still alive')"],
            stdout=subprocess.PIPE, text=True,
        )
        time.sleep(0.3)
        os.kill(proc.pid, signal.SIGINT)
        out, _ = proc.communicate(timeout=5)
    finally:
        signal.signal(signal.SIGINT, prev)

    assert proc.returncode == 0
    assert "still alive" in out


def test_passthrough_lets_a_same_group_child_handle_its_own_sigint_and_reports_130(
    tmp_path, monkeypatch
):
    """The common INTERACTIVE case: `binary` shares our process group AND we are the
    terminal's foreground group, so a terminal Ctrl-C reaches it directly too.
    `_passthrough` must only avoid piling a second interrupt on top — not mute the
    child's own. A plain script left to Python's default SIGINT handling dies with an
    uncaught KeyboardInterrupt, which the OS reports as killed-by-signal (returncode
    -2); `_passthrough` maps that to the shell convention, 128+2 = 130.

    Forced foreground here (`_is_foreground_process_group` stubbed True) so the test is
    deterministic regardless of whether the runner itself has a controlling terminal —
    see the sibling test below for the non-foreground, same-group case (I1)."""
    import signal
    import threading

    _stub_ensure_dkd(monkeypatch, Path(sys.executable))
    monkeypatch.setattr(dist, "_is_foreground_process_group", lambda: True)
    spawned: dict[str, subprocess.Popen] = {}
    real_popen = subprocess.Popen

    def capturing_popen(*a, **k):
        proc = real_popen(*a, **k)
        spawned["proc"] = proc
        return proc

    monkeypatch.setattr(dist.subprocess, "Popen", capturing_popen)

    def fire_sigint() -> None:
        while "proc" not in spawned:
            time.sleep(0.01)
        time.sleep(0.3)  # let `_passthrough` install its own SIG_IGN before either fires
        os.kill(os.getpid(), signal.SIGINT)       # "the wrapper" — this process
        os.kill(spawned["proc"].pid, signal.SIGINT)  # "the child" — same group, own copy

    prev_handler = signal.getsignal(signal.SIGINT)
    t = threading.Thread(target=fire_sigint)
    t.start()
    try:
        code = dist._passthrough(["-c", "import time; time.sleep(10)"], project_root=tmp_path)
    finally:
        t.join(timeout=5)

    assert code == 130
    assert signal.getsignal(signal.SIGINT) is prev_handler  # restored, not left SIG_IGN


def test_passthrough_forwards_sigint_to_a_differently_grouped_child(tmp_path, monkeypatch):
    """A child that ends up in a different process group (spawned under setsid, or a
    `kill -INT` aimed only at the wrapper) never receives the terminal's delivery on its
    own — `_passthrough` must forward what it gets instead of just ignoring it."""
    import signal
    import threading

    _stub_ensure_dkd(monkeypatch, Path(sys.executable))
    real_popen = subprocess.Popen

    def new_session_popen(*a, **k):
        k["start_new_session"] = True  # forces a different pgid, standing in for #312's cases
        return real_popen(*a, **k)

    monkeypatch.setattr(dist.subprocess, "Popen", new_session_popen)

    marker = tmp_path / "child-got-sigint"
    child_script = (
        "import signal, sys\n"
        "def h(signum, frame):\n"
        f"    open({str(marker)!r}, 'w').close()\n"
        "    sys.exit(130)\n"
        "signal.signal(signal.SIGINT, h)\n"
        "import time; time.sleep(10)\n"
    )

    def fire_sigint() -> None:
        time.sleep(0.5)  # give the child time to install its handler and us to be waiting
        os.kill(os.getpid(), signal.SIGINT)  # only the wrapper — the child is a new group

    prev_handler = signal.getsignal(signal.SIGINT)
    t = threading.Thread(target=fire_sigint)
    t.start()
    try:
        code = dist._passthrough(["-c", child_script], project_root=tmp_path)
    finally:
        t.join(timeout=5)

    assert marker.exists()  # the forward reached the child
    assert code == 130
    assert signal.getsignal(signal.SIGINT) is prev_handler


def test_passthrough_forwards_sigint_in_the_same_group_when_not_the_foreground_group(
    tmp_path, monkeypatch
):
    """I1: `kill -INT <wrapper pid>` — the normal way a supervisor or CI job stops a
    background invocation — reaches ONLY the wrapper when it has no controlling terminal
    on stdin (piped, redirected, launched headless): the child shares its process group,
    but that only matters for a terminal's OWN delivery, which never happens here.
    Treating this like the ordinary interactive same-group case and just ignoring SIGINT
    would swallow it entirely; the wrapper must forward it, same as a different-group
    child. A real child process, real SIGINT delivery — only "not the foreground group"
    is stubbed here; `test_one_sigint_reaches_the_child_under_a_real_pty` covers the
    detection itself with a real controlling terminal."""
    import signal
    import threading

    _stub_ensure_dkd(monkeypatch, Path(sys.executable))
    # Not the terminal's foreground group (no controlling terminal at all, or a
    # background job). The detection itself is exercised with a REAL pty below.
    monkeypatch.setattr(dist, "_is_foreground_process_group", lambda: False)

    marker = tmp_path / "child-got-sigint"
    child_script = (
        "import signal, sys\n"
        "def h(signum, frame):\n"
        f"    open({str(marker)!r}, 'w').close()\n"
        "    sys.exit(130)\n"
        "signal.signal(signal.SIGINT, h)\n"
        "import time; time.sleep(10)\n"
    )

    def fire_sigint() -> None:
        time.sleep(0.5)
        os.kill(os.getpid(), signal.SIGINT)  # `kill -INT <wrapper pid>` — only us

    prev_handler = signal.getsignal(signal.SIGINT)
    t = threading.Thread(target=fire_sigint)
    t.start()
    try:
        code = dist._passthrough(["-c", child_script], project_root=tmp_path)
    finally:
        t.join(timeout=5)

    assert marker.exists()  # forwarded even though the child shares our process group
    assert code == 130
    assert signal.getsignal(signal.SIGINT) is prev_handler


def test_passthrough_restores_sigint_handler_even_if_the_child_wait_raises(tmp_path, monkeypatch):
    """The restore must happen no matter how the wait ends — a crash in `Popen.wait()`
    itself must not leave SIGINT permanently ignored (or forwarding) in the wrapper."""
    import signal

    _stub_ensure_dkd(monkeypatch, tmp_path / "dkd")

    class _FakeProc:
        pid = 999999  # unlikely to exist: os.getpgid raises, same_group defaults True

        def wait(self):
            raise RuntimeError("boom")

    monkeypatch.setattr(dist.subprocess, "Popen", lambda *a, **k: _FakeProc())

    prev_handler = signal.getsignal(signal.SIGINT)
    with pytest.raises(RuntimeError):
        dist._passthrough(["run"], project_root=tmp_path)

    assert signal.getsignal(signal.SIGINT) is prev_handler


# --- round 4: foreground is a property of the CONTROLLING TERMINAL, not of fd 0 -------------
#
# Round 3 asked `isatty(0)`. With stdin redirected (`</dev/null`, a pipe) but the wrapper
# still the terminal's foreground group, that said "no terminal" and the wrapper forwarded
# — while the terminal's own Ctrl-C reached the child too: two SIGINTs for one keypress,
# #312 all over again. Each case runs a real wrapper under a real pty (its controlling
# terminal, via setsid + TIOCSCTTY) with a real child that counts the SIGINTs it gets.

_PTY_WRAPPER = r"""
import os, signal, subprocess, sys, time
from pathlib import Path
from dkify import distributor as dist
dist.ensure_dkd = lambda *a, **k: Path(sys.executable)
dist.validate_runtime_abi = lambda *a, **k: None
mode, ready = sys.argv[1], sys.argv[2]
if mode == "background":  # hand the terminal's foreground to another group: we're a bg job
    other = subprocess.Popen(["sleep", "30"], process_group=0)
    time.sleep(0.1)
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    os.tcsetpgrp(os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY), other.pid)
child = ("import signal, sys, time\n"
         "n = [0]\n"
         "signal.signal(signal.SIGINT, lambda s, f: n.__setitem__(0, n[0] + 1))\n"
         "open(sys.argv[1], 'w').write('up')\n"
         "t = time.time()\n"
         "while time.time() - t < 5 and n[0] == 0: time.sleep(0.01)\n"
         "time.sleep(0.7)\n"
         "print('SIGINTS', n[0], flush=True)\n")
rc = dist._passthrough(["-c", child, ready], project_root=Path.cwd())
if mode == "background":
    other.kill()
"""


def _run_under_pty(tmp_path: Path, *, mode: str, stdin: str, how: str) -> int:
    import fcntl
    import pty
    import signal
    import termios
    import threading

    master, slave = pty.openpty()

    def drain() -> None:
        try:
            while os.read(master, 1024):
                pass
        except OSError:
            pass

    threading.Thread(target=drain, daemon=True).start()

    def become_session_leader_on_the_pty() -> None:
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

    ready = tmp_path / f"ready-{mode}-{stdin}-{how}"
    no_ctty = stdin == "none"
    proc = subprocess.Popen(
        [sys.executable, "-c", _PTY_WRAPPER, mode, str(ready)],
        stdin={"tty": slave, "devnull": subprocess.DEVNULL, "none": subprocess.DEVNULL}[stdin],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, pass_fds=(slave,),
        preexec_fn=None if no_ctty else become_session_leader_on_the_pty,
        start_new_session=no_ctty, cwd=tmp_path,
    )
    try:
        deadline = time.time() + 20
        while not ready.exists() and time.time() < deadline:
            time.sleep(0.02)
        assert ready.exists(), "the child never came up"
        time.sleep(0.3)
        if how == "ctrl-c":
            os.write(master, b"\x03")  # the terminal driver signals the foreground group
        else:
            os.kill(proc.pid, signal.SIGINT)  # `kill -INT <wrapper>`
        out, _ = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
        os.close(slave)
        os.close(master)
    counts = [int(line.split()[1]) for line in out.splitlines() if line.startswith("SIGINTS")]
    assert counts, out
    return counts[0]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals only")
@pytest.mark.parametrize("mode,stdin,how", [
    ("fg", "devnull", "ctrl-c"),    # the round-4 bug: stdin redirected, still foreground
    ("fg", "tty", "ctrl-c"),        # ordinary interactive use
    ("background", "tty", "pid"),   # a background job stopped with kill -INT
    ("fg", "none", "pid"),          # no controlling terminal at all (supervisor, CI)
])
def test_one_sigint_reaches_the_child_under_a_real_pty(tmp_path, mode, stdin, how):
    assert _run_under_pty(tmp_path, mode=mode, stdin=stdin, how=how) == 1


# --- #300: a vendored dkd older than the engine is named before the run ----------------------


def _vendor_current_dkd(root: Path) -> Path:
    import shutil

    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, _find_templates_dir

    src = _find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR / "src"
    dst = root / ".dk" / "distributor" / "src"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return dst


def test_even_current_vendored_dkd_is_legacy(tmp_path):
    _vendor_current_dkd(tmp_path)
    assert dist.legacy_vendored_tree(tmp_path) is True


def test_a_vendored_dkd_that_differs_from_the_engines_is_reported_stale(tmp_path):
    dst = _vendor_current_dkd(tmp_path)
    (dst / "dkd" / "tasks.py").write_text("# an older parser\n")
    assert dist.legacy_vendored_tree(tmp_path) is True


def test_no_vendored_dkd_is_not_reported_stale(tmp_path):
    assert dist.legacy_vendored_tree(tmp_path) is False


def test_distributor_run_names_a_stale_vendored_dkd_before_running(tmp_path, monkeypatch):
    """#300. A newer engine plans rows an older vendored dkd cannot read; the run now says
    so, and how to fix it, before handing off — it still runs (local edits are allowed)."""
    dst = _vendor_current_dkd(tmp_path)
    (dst / "dkd" / "tasks.py").write_text("# an older parser\n")
    monkeypatch.chdir(tmp_path)
    calls: list[list[str]] = []
    monkeypatch.setattr(dist, "_passthrough", lambda args, **kw: calls.append(args) or 0)
    monkeypatch.setattr(dist, "_project_root", lambda: tmp_path, raising=False)

    result = runner.invoke(app, ["distributor", "run", "--feature", "001-x", "--dry-run"])

    assert calls, result.output
    flat = " ".join(result.output.split())
    assert "dkify upgrade" in flat and "legacy" in flat


def _age_effective_prices(root, when):
    from dkify.config.layered import effective
    from dkify.config.yaml_write import write_yaml
    path = root / ".dk/prices.yaml"
    raw = effective("prices", root)
    for row in raw.values():
        if isinstance(row, dict) and "last_verified" in row:
            row["last_verified"] = when
    write_yaml(path, raw, original=path.read_text())


def test_sync_models_passes_dkd_a_command_dkd_actually_has(tmp_path, monkeypatch):
    """The passthrough was faked in every sync-models test, so `list-models`, which dkd
    never had, shipped for the life of the command. Resolve the real argv against dkd's
    own CLI instead of trusting a string."""
    from typer.testing import CliRunner as _Runner

    from dkd.cli import app as dkd_app
    import dkify.distributor as distributor

    _init_with_distributor_on(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    seen: list[list[str]] = []
    monkeypatch.setattr(distributor, "_passthrough", lambda args, **_: seen.append(list(args)) or 1)

    for extra in ([], ["--json"]):
        runner.invoke(app, ["distributor", "sync-models", *extra])
    assert seen, "sync-models never reached dkd"
    for args in seen:
        result = _Runner().invoke(dkd_app, [*args, "--help"])
        assert result.exit_code == 0, (args, result.output)
        assert "No such command" not in result.output

