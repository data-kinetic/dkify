"""Black-box harness: throwaway git repos, the installed `dkify` binary, a temp DKIFY_HOME
and a socket guard. Nothing here imports dkify — the tests see only what a user sees.

Budgets scale with DKIFY_BUDGET_SLACK (default 1.0) so a slow CI runner can be given room
without editing a number in a test.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SLACK = float(os.environ.get("DKIFY_BUDGET_SLACK") or 1.0)
KINDS = ("empty", "node", "python", "uv-workspace", "go", "existing")
EXPECTED_STACK = {
    "empty": "none",
    "node": "node",
    "python": "python",
    "uv-workspace": "uv-workspace",
    "go": "go",
    "existing": "node",
}
ALL_AGENTS = "claude,codex,omp"

# Loaded by every Python the tests start (PYTHONPATH), before dkify imports anything.
SOCKET_GUARD = '''\
import os, socket

_LOG = os.environ.get("DKIFY_SOCKET_LOG")


def _deny(what):
    def refuse(*args, **kwargs):
        if _LOG:
            with open(_LOG, "a") as fh:
                fh.write(f"{os.getpid()} {what} {args[1:]!r}\\n")
        raise OSError(f"dkify acceptance: network is forbidden ({what})")
    return refuse


socket.socket.connect = _deny("connect")
socket.socket.connect_ex = _deny("connect_ex")
socket.socket.sendto = _deny("sendto")
socket.create_connection = _deny("create_connection")
socket.getaddrinfo = _deny("getaddrinfo")
'''


def dkify_argv() -> list[str]:
    """The console script of the environment running the tests, else `python -m dkify`."""
    script = Path(sys.executable).parent / "dkify"
    return [str(script)] if script.is_file() else [sys.executable, "-m", "dkify"]


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str
    elapsed: float

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.stdout.splitlines() if line.startswith("{")]

    def result(self) -> dict:
        found = [e for e in self.events() if e.get("event") == "result"]
        assert found, f"no result event in:\n{self.stdout}\n{self.stderr}"
        return found[-1]


class Dk:
    """Runs the real `dkify` binary with DKIFY_HOME in tmp and no network."""

    def __init__(self, tmp: Path):
        self.home = tmp / "dkhome"
        self.user_home = tmp / "userhome"
        self.user_home.mkdir()
        guard_dir = tmp / "guard"
        guard_dir.mkdir()
        (guard_dir / "sitecustomize.py").write_text(SOCKET_GUARD)
        self.socket_log = tmp / "sockets.log"
        self.env = git_env(self.user_home) | {
            "DKIFY_HOME": str(self.home),
            "DKIFY_NO_NETWORK": "1",
            "DKIFY_SOCKET_LOG": str(self.socket_log),
            "PYTHONPATH": str(guard_dir),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for leak in ("DKIFY_FAULT", "OPENROUTER_API_KEY", "DK_API_BASE", "DK_GATE_SLOT_PID"):  # a gate's, when this suite is one
            self.env.pop(leak, None)

    def __call__(self, *args: str, cwd: Path, stdin: str | None = None, env: dict | None = None,
                 timeout: float = 60) -> Result:
        started = time.perf_counter()
        proc = subprocess.run(
            [*dkify_argv(), *args], cwd=cwd, input=stdin, capture_output=True, text=True,
            env=self.env | (env or {}), timeout=timeout,
        )
        elapsed = time.perf_counter() - started
        assert not self.socket_log.exists(), f"dkify opened a socket:\n{self.socket_log.read_text()}"
        return Result(proc.returncode, proc.stdout, proc.stderr, elapsed)

    def ok(self, *args: str, cwd: Path, **kw) -> Result:
        res = self(*args, cwd=cwd, **kw)
        assert res.returncode == 0, f"dkify {' '.join(args)} exited {res.returncode}\n{res.stdout}\n{res.stderr}"
        return res

    def setup(self) -> None:
        self.ok("setup", cwd=self.user_home)

    def init(self, repo: Path, agents: str = ALL_AGENTS) -> Result:
        self.setup()
        return self.ok("init", "--agents", agents, cwd=repo)


def git_env(user_home: Path) -> dict:
    env = dict(os.environ)
    env.update(
        HOME=str(user_home),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME="Fixture",
        GIT_AUTHOR_EMAIL="fixture@example.com",
        GIT_COMMITTER_NAME="Fixture",
        GIT_COMMITTER_EMAIL="fixture@example.com",
    )
    return env


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args], cwd=repo, capture_output=True, text=True,
                         env=git_env(repo.parent), check=True)
    return out.stdout


# ----------------------------------------------------------------------------- fixture repos

EXISTING_AGENTS = "# Team rules\n\nAlways run `make lint` before pushing.\n"
EXISTING_CLAUDE = "# Claude notes\n\nPrefer small diffs.\n"
USER_HOOK = {"type": "command", "command": "./scripts/fmt.sh", "timeout": 5}


def _files(kind: str) -> dict[str, str]:
    if kind == "empty":
        return {"README.md": "# empty\n"}
    if kind == "node":
        return {
            "package.json": json.dumps({"name": "fx", "version": "1.0.0", "packageManager": "pnpm@9.0.0"}) + "\n",
            "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
            "src/index.js": "export const x = 1;\n",
        }
    if kind == "python":
        return {
            "pyproject.toml": '[project]\nname = "fx"\nversion = "0.1.0"\n',
            "src/fx/__init__.py": "",
        }
    if kind == "uv-workspace":
        member = '[project]\nname = "{0}"\nversion = "0.1.0"\n'
        return {
            "pyproject.toml": '[project]\nname = "root"\nversion = "0.1.0"\n\n'
                              '[tool.uv.workspace]\nmembers = ["packages/*"]\n',
            "packages/alpha/pyproject.toml": member.format("alpha"),
            "packages/alpha/src/alpha/__init__.py": "",
            "packages/beta/pyproject.toml": member.format("beta"),
            "packages/beta/src/beta/__init__.py": "",
        }
    if kind == "go":
        return {"go.mod": "module example.com/fx\n\ngo 1.22\n", "main.go": "package main\n\nfunc main() {}\n"}
    if kind == "existing":
        return {
            "AGENTS.md": EXISTING_AGENTS,
            "CLAUDE.md": EXISTING_CLAUDE,
            "package.json": json.dumps({"name": "existing", "version": "1.0.0"}) + "\n",
            ".github/workflows/ci.yml": "name: ci\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n"
                                       "    steps:\n      - run: echo ok\n",
            "commitlint.config.js": "module.exports = { extends: ['@commitlint/config-conventional'] };\n",
            ".gitignore": "node_modules/\n",
            ".claude/settings.json": json.dumps(
                {"permissions": {"allow": ["Bash(make:*)"]},
                 "hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [USER_HOOK]}]}},
                indent=2) + "\n",
        }
    raise ValueError(kind)


def build_repo(root: Path, kind: str) -> Path:
    root.mkdir(parents=True)
    for rel, text in _files(kind).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", f"fixture: {kind}")
    return root


@pytest.fixture
def dk(tmp_path: Path) -> Dk:
    return Dk(tmp_path)


@pytest.fixture
def make_repo(tmp_path: Path):
    def make(kind: str, name: str | None = None) -> Path:
        return build_repo(tmp_path / (name or f"repo-{kind}"), kind)

    return make


_CONFIG_SEED = pytest.StashKey[Path]()


@pytest.fixture
def config_seed(request, tmp_path_factory) -> Path:
    """Initialise once per worker, inside the function-scoped Git isolation guards."""
    stash = request.config.stash
    if _CONFIG_SEED not in stash:
        root = tmp_path_factory.mktemp("config-seed")
        cli = Dk(root)
        repo = build_repo(root / "repo-python", "python")
        cli.init(repo)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "dkify init")
        # A link or an embedded checkout path could redirect writes back into the seed.
        for tree in (repo, cli.home, cli.user_home):
            for path in (tree, *tree.rglob("*")):
                assert not path.is_symlink(), path
                if path.is_file():
                    assert os.fsencode(root) not in path.read_bytes(), path
        stash[_CONFIG_SEED] = root
    return stash[_CONFIG_SEED]


@pytest.fixture
def config_project(config_seed, dk, tmp_path) -> Path:
    """Each config case gets private files, including the Git index and both homes."""
    shutil.copytree(config_seed / "dkhome", dk.home)
    shutil.copytree(config_seed / "userhome", dk.user_home, dirs_exist_ok=True)
    return shutil.copytree(config_seed / "repo-python", tmp_path / "repo-python")


@pytest.fixture(params=KINDS)
def kind(request) -> str:
    return request.param


@pytest.fixture
def repo(make_repo, kind) -> Path:
    return make_repo(kind)


# ----------------------------------------------------------------------------- tree helpers


def snapshot(root: Path, *, skip: tuple[str, ...] = (".git/", ".dk/runs/")) -> dict[str, str]:
    """rel path -> "sha256 mode" for every file (and a `dir` entry per directory) under root. `.dk/runs/` is
    the append-only run log (gitignored): a failure is expected to be recorded there."""
    found: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if any(rel == s.rstrip("/") or rel.startswith(s) for s in skip):
            continue
        if path.is_dir():
            found[rel + "/"] = "dir"
        else:
            found[rel] = f"{hashlib.sha256(path.read_bytes()).hexdigest()} {path.stat().st_mode & 0o7777:o}"
    return found


def committable(repo: Path) -> list[str]:
    """Paths git would commit after init: new or modified, not ignored."""
    out = git(repo, "status", "--porcelain=v1", "--untracked-files=all")
    return [line[3:] for line in out.splitlines() if line.strip()]


def agents_block(repo: Path) -> str:
    text = (repo / "AGENTS.md").read_text()
    return text.split("<!-- dk:generated:start -->", 1)[1].split("<!-- dk:generated:end -->", 1)[0]
