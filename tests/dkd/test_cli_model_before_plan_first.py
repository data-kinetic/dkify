"""`dkd run --force-model` (formerly `--model`, #414) is validated BEFORE `--plan-first`
spends a planner call.

Final review M1: an unknown `--model` alias with `--plan-first` used to run the premium
planner first and only then exit 2 on the alias — money spent on a run that was never going
to start. Given both flags with a VALID alias, `--model` still wins; the operator is told
the planner's per-task recommendations are overridden, rather than finding out from the
ledger. No model is called here: the planner is replaced by a recorder.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import typer

import dkd.cli as cli
from dkd.config import DistributorConfig
from tests.dkd._config import CONFIG_PATH


class _Stop(Exception):
    pass


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


def _run(**overrides: object) -> None:
    kwargs: dict[str, object] = dict(
        task_id=None, feature="x", parallel=1, model_override=None, no_commit=False,
        allow_dirty=True, allow_self_review=False, dry_run=False, plan_first=True,
    )
    kwargs.update(overrides)
    cli.cmd_run(**kwargs)  # type: ignore[arg-type]


def _wire(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, config: DistributorConfig) -> list[object]:
    planned: list[object] = []
    monkeypatch.setattr(cli, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "_load_config_and_env", lambda root: config)
    monkeypatch.setattr("dkd.planner.plan_first", lambda *a, **k: planned.append(a) or ([], "x"))
    return planned


def test_an_unknown_model_alias_exits_before_the_planner_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    planned = _wire(monkeypatch, tmp_path, config)
    # Everything up to the planner succeeds, so the only thing that can stop it is --model.
    (tmp_path / "tasks.md").write_text("", encoding="utf-8")
    monkeypatch.setattr(cli, "_find_tasks_file", lambda root, feature: (tmp_path / "tasks.md", "x"))
    try:  # a generated project's distributor venv has no dkify — and needs none: see above
        import dkify.pipeline.refinement  # noqa: F401
    except ImportError:
        pass
    else:
        monkeypatch.setattr("dkify.pipeline.refinement.require_refinement", lambda *a, **k: {})

    with pytest.raises(typer.Exit) as exc_info:
        _run(force_model="no-such-alias")

    assert exc_info.value.exit_code == 2
    assert planned == [], "the planner ran before --force-model was validated"
    assert "--force-model" in capsys.readouterr().out


def test_plan_first_with_a_valid_model_warns_that_model_overrides_the_planner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    _wire(monkeypatch, tmp_path, config)
    alias = config.registry.aliases()[0]

    def stop(*a: object, **k: object) -> None:
        raise _Stop

    # Stop just past the flag handling: the warning must already have been printed.
    monkeypatch.setattr(cli, "_find_tasks_file", stop)
    with pytest.raises(_Stop):
        _run(force_model=alias)

    out = " ".join(capsys.readouterr().out.split())
    assert "--force-model" in out and "overrid" in out and "planner" in out


def test_the_deprecated_model_flag_still_forces_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: DistributorConfig,
    capsys: pytest.CaptureFixture,
) -> None:
    """#414: `--model` is kept as a deprecated alias of `--force-model`."""
    _wire(monkeypatch, tmp_path, config)
    alias = config.registry.aliases()[0]

    def stop(*a: object, **k: object) -> None:
        raise _Stop

    monkeypatch.setattr(cli, "_find_tasks_file", stop)
    with pytest.raises(_Stop):
        _run(model_override=alias)
    captured = capsys.readouterr()
    text = " ".join((captured.out + captured.err).split())
    assert "--model is deprecated" in text and "--force-model" in text
