"""Item 14 — the `.env.local` rules `dkify distributor status/check` now mirror."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dkd.dotenv import load_env_local


def test_export_prefix_is_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """dkify's reader strips `export `; dkd's must too, or the two disagree about a key."""
    # setenv-then-delenv makes monkeypatch remove whatever load_env_local writes at teardown.
    monkeypatch.setenv("DKD_TEST_EXPORTED", "placeholder")
    monkeypatch.delenv("DKD_TEST_EXPORTED")
    monkeypatch.setenv("export DKD_TEST_EXPORTED", "placeholder")
    monkeypatch.delenv("export DKD_TEST_EXPORTED")
    env = tmp_path / ".env.local"
    env.write_text('export DKD_TEST_EXPORTED="v1"\n', encoding="utf-8")
    assert load_env_local(env) == {"DKD_TEST_EXPORTED": "v1"}
    assert os.environ["DKD_TEST_EXPORTED"] == "v1"
    assert "export DKD_TEST_EXPORTED" not in os.environ


def test_a_key_present_in_the_process_wins_even_when_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DKD_TEST_EMPTY", "")
    env = tmp_path / ".env.local"
    env.write_text("DKD_TEST_EMPTY=from-file\n", encoding="utf-8")
    assert load_env_local(env) == {}
    assert os.environ["DKD_TEST_EMPTY"] == ""
