"""Doctor recognizes custom CI by executable run steps, not the scaffold's filename."""

from pathlib import Path

import pytest

from obs_fixtures import project  # noqa: F401
from dkify import cli


def _workflow(project: Path, text: str, name: str = "ci.yaml") -> None:
    target = project / ".github/workflows" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def _doctor(capsys) -> str:
    capsys.readouterr()
    cli.main(["doctor"])
    return capsys.readouterr().out


def test_custom_ci_running_pinned_check_is_recognized(project: Path, capsys) -> None:
    _workflow(project, """on: [pull_request, push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: |
          set -euo pipefail
          dkify check --format github | tee "$RUNNER_TEMP/check.txt"
""")
    assert "nothing checks work" not in _doctor(capsys)
    assert "no GitHub Actions workflow" not in _doctor(capsys)


@pytest.mark.parametrize("run", ["dkify check; echo done", "dkify check&&echo done", "dkify --json check"])
def test_direct_check_with_shell_terminators_is_recognized(project: Path, capsys, run: str) -> None:
    _workflow(project, "on: pull_request\njobs:\n  test:\n    steps:\n      - run: " + run + "\n")
    assert "no GitHub Actions workflow" not in _doctor(capsys)


@pytest.mark.parametrize("run", ["echo 'dkify check'", "# dkify check", "dkify tag list",
                                 "cat <<EOF\ndkify check\nEOF", "echo '\ndkify check\n'"])
def test_mentions_are_not_ci_coverage(project: Path, capsys, run: str) -> None:
    import json

    _workflow(project, "on: pull_request\njobs:\n  test:\n    steps:\n      - run: " + json.dumps(run) + "\n")
    assert "no GitHub Actions workflow" in _doctor(capsys)


@pytest.mark.parametrize("extra", ["    if: false\n", "    continue-on-error: true\n"])
def test_disabled_or_nonblocking_jobs_do_not_count(project: Path, capsys, extra: str) -> None:
    _workflow(project, "on: pull_request\njobs:\n  test:\n" + extra + "    steps:\n      - run: dkify check\n")
    assert "no GitHub Actions workflow" in _doctor(capsys)


@pytest.mark.parametrize("extra", ["        if: '${{ false }}'\n", "        continue-on-error: true\n"])
def test_disabled_or_nonblocking_steps_do_not_count(project: Path, capsys, extra: str) -> None:
    _workflow(project, "on: pull_request\njobs:\n  test:\n    steps:\n      - run: dkify check\n" + extra)
    assert "no GitHub Actions workflow" in _doctor(capsys)


def test_workflow_filename_alone_is_not_coverage(project: Path, capsys) -> None:
    _workflow(project, "on: pull_request\njobs:\n  test:\n    steps:\n      - run: echo hello\n", "dk.yml")
    assert "no GitHub Actions workflow" in _doctor(capsys)


def test_manual_workflow_and_invalid_yaml_do_not_count(project: Path, capsys) -> None:
    _workflow(project, "on: workflow_dispatch\njobs:\n  test:\n    steps:\n      - run: dkify check\n")
    _workflow(project, "jobs: [", "broken.yml")
    assert "no GitHub Actions workflow" in _doctor(capsys)
