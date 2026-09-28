"""Black-box: the `dkify` binary in a temp repo with DKIFY_HOME in a temp dir, against a
local marketplace git repo. Harness new -> sync -> verify; plugin add/list/remove;
marketplace new/validate/build/publish; --json everywhere."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DKIFY = shutil.which("dkify", path=str(Path(sys.executable).parent)) or "dkify"


@pytest.fixture
def sandbox(tmp_path):
    gitcfg = tmp_path / "gitconfig"
    gitcfg.write_text("[user]\n\tname = T\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n")
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "GIT_CONFIG_GLOBAL": str(gitcfg),
           "GIT_CONFIG_NOSYSTEM": "1"}
    env.pop("VIRTUAL_ENV", None)

    def run(*args, cwd, code=0):
        proc = subprocess.run([DKIFY, *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
        assert proc.returncode == code, (args, proc.stdout, proc.stderr)
        return proc

    def git(*args, cwd):
        subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)

    return tmp_path, run, git


def _result(proc) -> dict:
    return [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")][-1]


def test_author_publish_install_verify(sandbox):
    tmp, run, git = sandbox
    # a marketplace, authored and published with dkify
    market = tmp / "market"
    run("marketplace", "new", str(market), "--name", "acme-tools", "--visibility", "private", cwd=tmp)
    git("init", "-q", cwd=market)
    entry = market / "plugins" / "echo"
    (entry / "skills" / "say").mkdir(parents=True)
    (entry / "plugin.yaml").write_text('schema: dk.plugin.v1\nname: echo\nversion: 0.1.0\ndescription: Echo\n'
                                       'requires:\n  dkify: ">=3.1.0rc1,<4"\n  env: [ECHO_TOKEN]\n')
    (entry / "skills" / "say" / "SKILL.md").write_text("---\ndescription: Say something back.\n---\n\nEcho it.\n")
    index = market / "marketplace.yaml"
    index.write_text(index.read_text().replace("entries: []", "entries:\n  - name: echo\n    kind: plugin\n"
                                               "    path: plugins/echo\n    version: 0.1.0\n"
                                               '    requires: {dkify: ">=3.1.0rc1,<4"}\n    description: Echo\n'))
    git("add", "-A", cwd=market)
    git("commit", "-qm", "echo", cwd=market)
    run("marketplace", "publish", "echo", "--version", "0.1.0", "--dir", str(market), "--offline",
        "--repo", "acme/tools", cwd=tmp)
    report = _result(run("--json", "marketplace", "validate", str(market), "--offline", "--repo", "acme/tools", cwd=tmp))
    assert report["findings"] == []

    # an app repo: a local harness plus the plugin
    app = tmp / "app"
    app.mkdir()
    git("init", "-q", cwd=app)
    run("init", "--agents", "claude,codex", cwd=app)
    run("harness", "new", "dataset", "--verb", "onboard", cwd=app)
    run("config", "set", "marketplace.sources", json.dumps([str(market)]), cwd=app)
    added = _result(run("--json", "plugin", "add", "echo", cwd=app))
    assert added["name"] == "echo" and added["ref"] == "echo--v0.1.0" and added["env_missing"] == ["ECHO_TOKEN"]
    for rel in (".claude/skills/echo-say/SKILL.md", ".agents/skills/echo-say/SKILL.md",
                ".claude/skills/dataset-onboard/SKILL.md", ".dk/dkify.lock"):
        assert (app / rel).is_file(), rel
    listed = _result(run("--json", "plugin", "list", cwd=app))
    assert [p["state"] for p in listed["plugins"]] == ["ok"]
    verified = _result(run("--json", "harness", "verify", cwd=app))
    assert verified["ok"] and verified["harnesses"][0]["harness"] == "dataset"
    run("harness", "verify", "nope", cwd=app, code=2)
    run("sync", "--check", cwd=app)

    (app / ".claude/skills/dataset-onboard/SKILL.md").write_text("hand edit\n")
    run("harness", "verify", "dataset", cwd=app, code=1)

    run("plugin", "remove", "echo", cwd=app)
    assert not (app / ".dk/dkify.lock").exists() and not (app / ".claude/skills/echo-say").exists()
