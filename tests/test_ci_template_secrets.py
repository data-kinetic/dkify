"""The scaffolded ci.yml's "No secrets in the tree" step (#385)."""

import subprocess
from pathlib import Path

import yaml

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "scaffold" / "github-ci.yml"


def _step() -> str:
    jobs = yaml.safe_load(TEMPLATE.read_text())["jobs"]
    for job in jobs.values():
        for step in job.get("steps", []):
            if step.get("name") == "No secrets in the tree":
                return step["run"]
    raise AssertionError("the secrets step is missing")


def _run(repo: Path) -> subprocess.CompletedProcess:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    return subprocess.run(["bash", "-c", _step()], cwd=repo, capture_output=True, text=True)


def _repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("x\n")
    return tmp_path


FAKE = "sk-" + "abcdefghijklmnopqrstuvwxyz0123"


def test_dkify_vendored_test_fixtures_do_not_fail_the_secrets_check(tmp_path):
    repo = _repo(tmp_path)
    fixture = repo / ".dk/distributor/tests/test_safety.py"
    fixture.parent.mkdir(parents=True)
    fixture.write_text(f'TOKEN = "{FAKE}"\n')
    result = _run(repo)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_real_credential_anywhere_else_still_fails(tmp_path):
    repo = _repo(tmp_path)
    (repo / "src").mkdir()
    (repo / "src/settings.py").write_text(f'KEY = "{FAKE}"\n')
    result = _run(repo)
    assert result.returncode == 1
    assert "credential-shaped" in result.stdout
