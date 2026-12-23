"""The hardened git boundary: source strings, environment scrub, argv grammar, bare reads,
the cache. Local file:// fixtures only; never the network."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import pytest

from _entries import Market, env, git, plugin_files  # noqa: F401
from dkify import gitsrc

TOKEN = "ghp_" + "Z" * 36


@pytest.mark.parametrize("location", [
    "http://github.com/o/r.git", "git://github.com/o/r.git", "ext::sh -c touch% /tmp/pwned",
    "fd::17", "-uhelp", "--upload-pack=touch /tmp/x", "https://user:pass@github.com/o/r.git",
    "https://github.com/o/r.git?access_token=abc", "https://github.com/o/r.git#frag",
    f"https://{TOKEN}@github.com/o/r.git", "o/r.git", "fixtures/public/extra", " o/r", "o/r\n", "",
])
def test_malicious_source_strings_are_refused(location):
    assert gitsrc.location_problem(location)


@pytest.mark.parametrize("location", [
    "data-kinetic/dkify-plugins", "https://github.com/o/r.git", "ssh://git@github.com/o/r.git",
    "git@github.com:o/r.git", "/abs/path", "./rel", "../rel", "file:///abs/path",
])
def test_good_source_strings(location):
    assert gitsrc.location_problem(location) is None


def test_refused_sources_are_named_by_position_only():
    with pytest.raises(gitsrc.SourceConfigError) as exc:
        gitsrc.sources(["o/r", f"https://x:{TOKEN}@h/r", "https://github.com/O/R.git"])
    message = str(exc.value)
    assert "marketplace.sources[1]" in message and TOKEN not in message
    assert "marketplace.sources[2]: duplicates marketplace.sources[0]" in message


def test_owner_repo_becomes_github_https():
    [src] = gitsrc.sources(["data-kinetic/dkify-plugins"])
    assert src.url == "https://github.com/data-kinetic/dkify-plugins.git"


def test_environment_drops_repo_local_git_and_askpass(monkeypatch):
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
                "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0", "GIT_ASKPASS", "SSH_ASKPASS"):
        monkeypatch.setenv(key, "x")
    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh -i key")
    env_ = gitsrc.environment()
    assert not any(k in env_ for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_PARAMETERS",
                                       "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_ASKPASS", "SSH_ASKPASS"))
    assert env_["GIT_TERMINAL_PROMPT"] == "0" and env_["GIT_SSH_COMMAND"] == "ssh -i key"


@pytest.mark.parametrize("bad", ["HEAD", "a" * 39, "A" * 40, "--upload-pack=x", "a" * 40 + "\n"])
def test_sha_grammar_before_argv(bad):
    with pytest.raises(ValueError) as exc:
        gitsrc.check_sha(bad)
    assert str(exc.value) == "not a full lowercase commit ID"  # never the value


@pytest.mark.parametrize("bad", ["demo", "demo--v1", "--v1.0.0", "-x--v1.0.0", "Demo--v1.0.0", "dk--v1.0.0"])
def test_ref_grammar_before_argv(bad):
    with pytest.raises(ValueError):
        gitsrc.check_ref(bad)


def _record_argv(monkeypatch):
    seen = []
    real = gitsrc._spawn

    def spy(argv, **kw):
        seen.append(argv)
        return real(argv, **kw)

    monkeypatch.setattr(gitsrc, "_spawn", spy)
    return seen


def test_fetch_is_hardened_and_ignores_an_inherited_git_dir(env, tmp_path, monkeypatch):
    market = Market(tmp_path / "mkt")
    sha = market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    victim = tmp_path / "victim"
    victim.mkdir()
    git(victim, "init", "-q")
    monkeypatch.setenv("GIT_DIR", str(victim / ".git"))  # would redirect the fetch without the scrub
    seen = _record_argv(monkeypatch)
    [src] = gitsrc.sources([str(market.root)])
    assert gitsrc.ls_remote_tags(src, "demo") == {"demo--v1.0.0": sha}
    with gitsrc.scratch("t") as tmp:
        repo = gitsrc.fetch_commit(src, sha, tmp / "git", ref="demo--v1.0.0")
        files = gitsrc.read_tree(repo, sha, "plugins/demo")
    assert {f.relpath for f in files} >= {"plugin.yaml", "skills/setup/SKILL.md"}
    monkeypatch.delenv("GIT_DIR")
    assert git(victim, "rev-parse", "--is-bare-repository").strip() == "false"
    assert git(victim, "count-objects").startswith("0 objects")  # nothing fetched into the caller's repo
    fetches = [a for a in seen if "fetch" in a]
    assert fetches
    for argv in fetches + [a for a in seen if "ls-remote" in a]:
        joined = " ".join(argv)
        assert "protocol.ext.allow=never" in joined and "core.hooksPath=/dev/null" in joined
        assert "fetch.fsckObjects=true" in joined and "http.lowSpeedLimit=1000" in joined
        assert argv.index("--end-of-options") < argv.index(src.url)


def test_symlink_inside_an_entry_is_refused(env, tmp_path):
    market = Market(tmp_path / "mkt")
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0", tag=False)
    (market.root / "plugins/demo/evil").symlink_to("/etc/passwd")
    git(market.root, "add", "-A")
    git(market.root, "commit", "-q", "-m", "evil")
    sha = git(market.root, "rev-parse", "HEAD").strip()
    [src] = gitsrc.sources([str(market.root)])
    with gitsrc.scratch("t") as tmp:
        repo = gitsrc.fetch_commit(src, sha, tmp / "git")
        with pytest.raises(gitsrc.IntegrityError, match="symlink or submodule") as exc:
            gitsrc.read_tree(repo, sha, "plugins/demo")
    assert "passwd" not in str(exc.value) and "evil" not in str(exc.value)


def test_missing_local_source_is_a_named_access_error(env, tmp_path):
    [src] = gitsrc.sources([str(tmp_path / "nope")])
    with pytest.raises(gitsrc.SourceAccessError, match="not a git repository"):
        gitsrc.head(src)


def test_stderr_is_classified_never_echoed(env, tmp_path, monkeypatch):
    def fake(argv, **kw):
        if argv[-1] == "version":
            return subprocess.CompletedProcess(argv, 0, b"git version 2.50.0", b"")
        return subprocess.CompletedProcess(argv, 128, b"", f"fatal: https://x:{TOKEN}@h: Authentication failed".encode())

    monkeypatch.setattr(gitsrc, "_spawn", fake)
    gitsrc._version.cache_clear()
    [src] = gitsrc.sources(["https://example.com/o/r.git"])
    with pytest.raises(gitsrc.SourceAccessError) as exc:
        gitsrc.head(src)
    assert TOKEN not in str(exc.value) and "gh auth login" in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__context__ is None
    gitsrc._version.cache_clear()


def test_old_git_is_refused(env, monkeypatch):
    monkeypatch.setattr(gitsrc, "_version", lambda exe: (2, 20))
    [src] = gitsrc.sources(["https://example.com/o/r.git"])
    with pytest.raises(gitsrc.SourceError, match="2.24"):
        gitsrc.head(src)


@pytest.mark.timing  # a busy worker can fire the timeout before the script writes its pid
def test_timeout_kills_the_process_group(env, tmp_path, monkeypatch):
    import os
    import time

    script = tmp_path / "slow.sh"
    pidfile = tmp_path / "child.pid"
    script.write_text(f"#!/bin/sh\nsleep 30 &\necho $! > {pidfile}\nwait\n")
    script.chmod(0o755)
    with pytest.raises(subprocess.TimeoutExpired):
        gitsrc._spawn([str(script)], cwd=None, input=None, timeout=3)
    child = int(pidfile.read_text())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(child, 0)


def test_cache_is_rehashed_on_use(env, tmp_path):
    files = [gitsrc.TreeFile("plugin.yaml", b"x"), gitsrc.TreeFile("skills/a/SKILL.md", b"y")]
    target, digest = gitsrc.store("demo", "c" * 40, files, {"visibility": "private"})
    assert target == gitsrc.cache_root() / "demo" / ("c" * 40)
    assert str(target).startswith(str(Path(__import__("os").environ["DKIFY_HOME"])))
    assert gitsrc.cached("demo", "c" * 40, digest) == target
    assert gitsrc.cache_meta("demo", "c" * 40)["visibility"] == "private"
    (target / "plugin.yaml").write_bytes(b"tampered")
    with pytest.raises(gitsrc.IntegrityError):
        gitsrc.cached("demo", "c" * 40, digest)
    (target / "plugin.yaml").unlink()
    (target / "plugin.yaml").symlink_to(target / "skills/a/SKILL.md")
    with pytest.raises(gitsrc.IntegrityError, match="symlink"):
        gitsrc.cached("demo", "c" * 40, digest)
    assert gitsrc.cached("demo", "d" * 40, digest) is None
    assert not list(target.parent.glob(".*tmp-*"))


def test_only_gitsrc_spawns_git():
    """Every git spawn for sources goes through gitsrc: no other entry module imports subprocess."""
    root = Path(__file__).resolve().parents[2] / "src" / "dkify"
    for name in ("install.py", "plugin.py", "marketplace.py", "lock.py", "validate.py", "leak.py"):
        path = root / name
        if not path.exists():
            continue
        tree = ast.parse(path.read_text())
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        if name == "install.py":  # plugin exec runs `uv`, never git
            assert "git" not in path.read_text().split("def plugin_exec")[1].replace("gitsrc", "")
            continue
        assert "subprocess" not in imported, name
