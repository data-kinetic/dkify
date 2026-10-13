"""The seeded .github/workflows/dk.yml never passes without having checked (dk-os 011, probe B3 `tags-ci`).

dkify is installed from the data-kinetic/dkify commit `.github/dkify.pin` names, never from a branch, and the
"dkify check" step fails unless its tags leg is a PASS (or the project opted out with check.require_tags = false):
a pinned dkify older than this file reports zero active tags as SKIP and exits 0. Each step runs here under
GitHub's `bash -e`, with a PATH that holds no real dkify, as the probe runs it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from conftest import REPO, dkify_argv

TEMPLATE = REPO / "src" / "dkify" / "share" / "templates" / "github-ci.yml"
SHA = "0123456789abcdef0123456789abcdef01234567"
TABLE_372_SKIP = "PASS  config   \nSKIP  tags     no active error-severity tags\ndkify check: pass"


def steps() -> list[dict]:
    return yaml.safe_load(TEMPLATE.read_text())["jobs"]["check"]["steps"]


def step(name: str) -> dict:
    return next(s for s in steps() if s.get("name") == name)


def run(script: str, cwd: Path, tmp: Path, bin_dir: Path | None = None, **env: str) -> subprocess.CompletedProcess:
    tmp.mkdir(parents=True, exist_ok=True)
    path = f"{bin_dir}:/usr/bin:/bin" if bin_dir else "/usr/bin:/bin"
    full = {"PATH": path, "HOME": str(tmp), "RUNNER_TEMP": str(tmp), "GITHUB_OUTPUT": str(tmp / "output"), **env}
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=full, capture_output=True, text=True)


def stub(bin_dir: Path, body: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "dkify").write_text("#!/bin/sh\n" + body)
    (bin_dir / "dkify").chmod(0o755)
    return bin_dir


def test_dkify_comes_from_the_pinned_commit(tmp_path):
    pin, checkout = step("dkify pin"), step("Check out dkify at the pinned commit")
    assert pin["id"] == "pin" and checkout["with"]["repository"] == "data-kinetic/dkify"
    assert checkout["with"]["ref"] == "${{ steps.pin.outputs.sha }}"
    names = [s.get("name") for s in steps()]
    assert names.index("dkify pin") < names.index("Check out dkify at the pinned commit") \
        < names.index("Install dkify (pinned)") < names.index("dkify check")
    assert "install.sh" not in TEMPLATE.read_text()  # it installs main's tip, a moving ref
    (tmp_path / ".github").mkdir()
    for text, code in (("main\n", 1), ("v3.7.2\n", 1), (SHA[:12] + "\n", 1), (f"# a comment\n{SHA}\n", 0)):
        (tmp_path / ".github" / "dkify.pin").write_text(text)
        r = run(pin["run"], tmp_path, tmp_path / "runner")
        assert r.returncode == code, (text, r.stdout, r.stderr)
    assert (tmp_path / "runner" / "output").read_text() == f"sha={SHA}\n"
    (tmp_path / ".github" / "dkify.pin").unlink()
    r = run(pin["run"], tmp_path, tmp_path / "missing")
    assert r.returncode == 1 and "::error" in r.stdout and "dkify.pin" in r.stdout


CHECKERS = [
    ("passing", "printf 'PASS  config   \\nPASS  tags     1 pass, 0 fail, 0 skip\\ndkify check: pass\\n'\n", True),
    ("violation", "printf 'FAIL  tags     0 pass, 1 fail, 0 skip\\ndkify check: FAIL — tags\\n'\nexit 1\n", False),
    ("skipped by dkify 3.7.2", f"printf '{TABLE_372_SKIP}\\n'\n", False),
    ("absent", None, False),
]


@pytest.mark.parametrize("scenario, body, passes", CHECKERS, ids=[c[0] for c in CHECKERS])
def test_the_check_step_fails_closed(tmp_path, scenario, body, passes):
    bin_dir = stub(tmp_path / "bin", body) if body is not None else None
    r = run(step("dkify check")["run"], tmp_path, tmp_path / "runner", bin_dir)
    assert (r.returncode == 0) is passes, (scenario, r.returncode, r.stdout, r.stderr)
    if scenario.startswith("skipped"):
        assert "::error" in r.stdout


def test_the_check_step_runs_the_real_check(dk, make_repo, tmp_path):
    """The step's guard reads the table this dkify prints: no tag fails, an opt-out or a passing tag passes."""
    repo = make_repo("python")
    dk.init(repo, agents="claude")
    bin_dir = stub(tmp_path / "bin", f'exec {" ".join(dkify_argv())} "$@"\n')
    check = step("dkify check")["run"]
    env = {k: v for k, v in dk.env.items() if k != "PATH"}
    r = run(check, repo, tmp_path / "none", bin_dir, **env)
    assert r.returncode == 1 and "FAIL  tags" in r.stdout, r.stdout + r.stderr
    config = repo / ".dk" / "config.toml"
    config.write_text(config.read_text() + "\n[check]\nrequire_tags = false\n")
    r = run(check, repo, tmp_path / "optout", bin_dir, **env)
    assert r.returncode == 0 and "SKIP  tags" in r.stdout, r.stdout + r.stderr
    config.write_text(config.read_text().replace("require_tags = false", "require_tags = true")
                      + '\n[tags.NOTODO]\ntitle = "x"\nscope = { include = ["**/*.py"] }\nenforce = [{ grep = "TODO-NEVER", must = "absent" }]\n')
    r = run(check, repo, tmp_path / "tag", bin_dir, **env)
    assert r.returncode == 0 and "PASS  tags" in r.stdout, r.stdout + r.stderr


def test_init_writes_the_pin_or_says_why_not(dk, make_repo):
    repo = make_repo("empty")
    res = dk.ok("init", "--ci", "--agents", "claude", cwd=repo)
    assert not (repo / ".github" / "dkify.pin").exists()  # this dkify runs from a checkout: no build commit
    assert ".github/dkify.pin" in res.stderr and "fails" in res.stderr


def test_init_pins_ci_to_its_own_commit(tmp_path, monkeypatch):
    """An installed dkify (install.sh stamps its commit) writes that commit; the pin step reads it back."""
    from dkify import scaffold

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    monkeypatch.setattr(scaffold, "build_sha", lambda: SHA)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    assert scaffold.init(repo, ["claude"], ci=True) == 0
    assert (repo / ".github" / "dkify.pin").read_text().splitlines()[-1] == SHA
    assert subprocess.run(["git", "check-ignore", "-q", ".github/dkify.pin"], cwd=repo).returncode == 1
    r = run(step("dkify pin")["run"], repo, tmp_path / "runner")
    assert r.returncode == 0 and (tmp_path / "runner" / "output").read_text() == f"sha={SHA}\n"
