"""`.dk/gates.yaml` is the one gate definition; distributor.yaml `gates:` is retired. [TESTE]

dkd used to parse its own `gates:` list out of distributor.yaml — bare repo-wide commands with
no policy keys — while `dkify implement` and swarm ran `.dk/gates.yaml`. A project that still
carries the old block is told, every time dkd loads it, that the block does nothing.

NOTE (DK-OS PR 4 task 3, adapted from the task brief): the brief specified a dedicated
`DistributorConfig.deprecations` attribute and a `warning:`-prefixed print in
`_load_config_and_env`. PR 3 already landed a `load_warnings` mechanism (config-load
warnings printed once, to stderr, escaped, by every `dkd` command) — this deprecation
reuses that single path instead of adding a second one. `DEPRECATED_KEYS` still exists as
specified, and the deprecation text is unchanged.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkd.cli import app
from dkd.config import DEPRECATED_KEYS, DistributorConfig
from tests.dkd._config import CONFIG_PATH

_LEGACY = [{"name": "ruff", "command": "ruff check .", "must_exit": 0, "timeout_s": 60}]


def _raw(**extra: object) -> dict:
    raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    raw.pop("gates", None)
    raw.update(extra)
    return raw


def test_a_config_without_gates_has_no_gates_deprecation_warning() -> None:
    assert DEPRECATED_KEYS["gates"] not in DistributorConfig.from_dict(_raw()).load_warnings


def test_a_legacy_gates_block_is_reported_and_not_parsed() -> None:
    config = DistributorConfig.from_dict(_raw(gates=_LEGACY))

    assert not hasattr(config, "gates"), "dkd must not keep a second gate list"
    message = DEPRECATED_KEYS["gates"]
    assert message in config.load_warnings
    assert "gates:" in message and "deprecated" in message and "ignored" in message
    assert ".dk/gates.yaml" in message


def test_dkd_prints_the_deprecation_when_it_loads_a_legacy_config(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "distributor.yaml").write_text(
        yaml.safe_dump(_raw(gates=_LEGACY)), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["route", "--list-models"])

    assert "deprecated" in result.output
    assert ".dk/gates.yaml" in result.output
