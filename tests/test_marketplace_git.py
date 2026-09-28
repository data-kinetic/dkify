"""Spec 016 Stage 2: sources, git, the per-user cache and resolve (T009, T011-T013).

Every git call here runs against a local fixture marketplace replayed from
`tests/fixtures/marketplaces/` (FR-034), or against a fake `git` on PATH for the failure
shapes a real remote would produce. No test contacts a network remote: `owner/repo` sources
are only mapped to a URL, never fetched. Every test that could touch the per-user cache runs
with `plugin_cache`, which points `DKIFY_CACHE_DIR` at a private directory. [NOLOG]
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import traceback
from pathlib import Path

import pytest

from dkify.marketplace import cache, git, hashing, resolve, sources
from tests.marketplace_fixtures import _env, commit, run_git

#: Credential-shaped (the ledger's redact() matches it); must never appear anywhere. [NOLOG]
SENTINEL = "ghp_" + "S3nt1nel" * 4 + "Zz99"
SRC_DIR = Path(sources.__file__).parent
RESET = "credential.https://github.com.helper="
APPEND = "credential.https://github.com.helper=!gh auth git-credential"


@pytest.fixture(autouse=True)
def _private_cache(plugin_cache):
    return plugin_cache


def _source(repo: Path) -> sources.Source:
    return sources.from_locations([str(repo)])[0]


def _tag_commit(repo: Path, tag: str) -> str:
    return run_git(repo, "rev-parse", f"{tag}^{{commit}}")


def _fake_git(tmp_path: Path, monkeypatch, stderr: str = "", code: int = 128, *,
              body: str | None = None) -> Path:
    """A `git` on PATH standing in for a remote. `init` and `version` go to the real git;
    anything else runs `body`, or fails with `stderr`. Also a `gh`, so the github.com
    credential-helper branch runs."""
    bindir = tmp_path / "fakebin"
    bindir.mkdir(exist_ok=True)
    real = shutil.which("git")
    body = body if body is not None else f"cat >&2 <<'EOF'\n{stderr}\nEOF\nexit {code}\n"
    script = bindir / "git"
    script.write_text("#!/bin/sh\n"
                      f"case \" $* \" in *\" init \"*|*\" version \"*) exec {real} \"$@\";; esac\n"
                      + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    gh = bindir / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    return bindir


def _record(monkeypatch) -> list[list[str]]:
    recorded: list[list[str]] = []
    real = git._spawn

    def record(argv, **kwargs):
        recorded.append(list(argv))
        return real(argv, **kwargs)

    monkeypatch.setattr(git, "_spawn", record)
    return recorded


def _assert_clean(exc: BaseException, secret: str = SENTINEL) -> None:
    """No secret in the message, repr or formatted traceback, and no chained error."""
    assert exc.__cause__ is None and exc.__context__ is None
    rendered = "".join(traceback.format_exception(exc))
    for text in (str(exc), repr(exc), rendered):
        assert secret not in text


def _mktree(repo: Path, entries: list[tuple[str, str, str]]) -> str:
    """A tree object from `(mode, oid, name)` entries, unchecked (hostile trees)."""
    kinds = {"040000": "tree", "160000": "commit"}
    text = "".join(f"{mode} {kinds.get(mode, 'blob')} {oid}\t{name}\n" for mode, oid, name in entries)
    proc = subprocess.run(["git", "-C", str(repo), "mktree"], input=text.encode(),
                          capture_output=True, env=_env(), check=True)
    return proc.stdout.decode().strip()


def _blob(repo: Path, data: bytes) -> str:
    return subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=data,
                          capture_output=True, env=_env(), check=True).stdout.decode().strip()


def _hostile_commit(repo: Path, entry_files: list[tuple[str, str, str]]) -> str:
    """A commit whose tree holds `entry/` with exactly `entry_files`."""
    inner = _mktree(repo, entry_files)
    return run_git(repo, "commit-tree", _mktree(repo, [("040000", inner, "entry")]), "-m", "hostile")


# ---------- T009 sources ----------

@pytest.mark.parametrize("body", [None, "name: demo\n", "marketplace: {}\n", "marketplace:\n  sources:\n"])
def test_absent_sources_mean_exactly_the_private_default(tmp_path, body):
    if body is not None:
        (tmp_path / ".dk").mkdir()
        (tmp_path / ".dk" / "config.yaml").write_text(body)
    got = sources.configured(tmp_path)
    assert [s.location for s in got] == [sources.DEFAULT_SOURCE]
    assert got[0].url == "https://github.com/data-kinetic/dkify-marketplace-private.git"


def test_an_explicit_empty_list_means_no_sources(tmp_path):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("marketplace: {sources: []}\n")
    assert sources.configured(tmp_path) == []


def test_locations_are_kept_verbatim_in_order_and_mapped_to_fetch_urls(tmp_path):
    locations = ["data-kinetic/dkify-plugins", "git@github.com:o/r.git", "https://git.example/x.git",
                 "ssh://git@host/x.git", "file:///srv/mkt", "/abs/mkt", "./local-mkt", "../up"]
    got = sources.from_locations(locations, tmp_path)
    assert [s.location for s in got] == locations
    assert [s.url for s in got] == [
        "https://github.com/data-kinetic/dkify-plugins.git", "git@github.com:o/r.git",
        "https://git.example/x.git", "ssh://git@host/x.git", "file:///srv/mkt", "/abs/mkt",
        str((tmp_path / "local-mkt").resolve()), str((tmp_path.parent / "up").resolve())]


MALFORMED = [
    "", "   ", " a/b", "a/b\n", "-uploadpack=touch x", "--upload-pack=x", "ext::sh -c id",
    "fd::17", "gopher://host/x", "bare-word", "https://", "o/r.git", "O/R.GIT",
    "http://host/x.git", "git://host/x.git", SENTINEL,
    f"https://x-access-token:{SENTINEL}@github.com/o/r.git", f"https://u:{SENTINEL}@host/r.git",
    f"https://{SENTINEL}@github.com/o/r.git", "https://user@github.com/o/r.git",
    f"https://github.com/o/r.git?access_token={SENTINEL}", "https://github.com/o/r#frag",
    f"ssh://git:{SENTINEL}@host/r.git", f"git@github.com:o/r.git?t={SENTINEL}",
]


@pytest.mark.parametrize("location", MALFORMED, ids=lambda value: f"len{len(value)}")
def test_a_malformed_location_is_named_by_position_and_never_quoted(location):
    """The sentinel never reaches a test id, a message or argv. [NOLOG]"""
    assert sources.location_problem(location) is not None
    found = sources.problems(["o/r", location])
    assert len(found) == 1 and found[0].startswith("marketplace.sources[1]: ")
    if location.strip():
        assert location.strip() not in found[0]
    with pytest.raises(sources.SourceConfigError) as info:
        sources.from_locations(["o/r", location])
    _assert_clean(info.value, location.strip() or "\x00")


def test_http_and_git_transports_are_refused_by_name():
    assert "unauthenticated" in sources.location_problem("http://host/x.git")
    assert "unauthenticated" in sources.location_problem("git://host/x.git")
    assert "without .git" in sources.location_problem("o/r.git")


def test_duplicates_are_found_by_repository_identity(tmp_path):
    found = sources.problems(["o/r", "x/y", "https://github.com/O/R.git", "git@github.com:o/r",
                              "ssh://git@GitHub.com/o/R.git/", "x/y", "https://github.com/o/r2"],
                             tmp_path)
    assert found == ["marketplace.sources[2]: duplicates marketplace.sources[0]",
                     "marketplace.sources[3]: duplicates marketplace.sources[0]",
                     "marketplace.sources[4]: duplicates marketplace.sources[0]",
                     "marketplace.sources[5]: duplicates marketplace.sources[1]"]
    # Other hosts fold .git and a trailing / but keep the path's case.
    assert sources.problems(["https://h/A/b.git", "https://H/A/b/", "https://h/a/b"]) == [
        "marketplace.sources[1]: duplicates marketplace.sources[0]"]


def test_every_problem_is_reported_at_once():
    with pytest.raises(sources.SourceConfigError) as info:
        sources.from_locations(["", "o/r", "o/r"])
    assert "marketplace.sources[0]" in str(info.value) and "marketplace.sources[2]" in str(info.value)


@pytest.mark.parametrize("config, needle", [
    ({"marketplace": 3}, "marketplace: must be a mapping"),
    ({"marketplace": {"sources": "o/r"}}, "must be a list"),
])
def test_a_misshapen_block_is_an_error_not_the_default(config, needle):
    with pytest.raises(sources.SourceConfigError, match=needle):
        sources.configured(Path("."), config)


def test_an_unparseable_config_is_an_error_not_the_default(tmp_path):
    from dkify.config.types import ConfigError

    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("marketplace: [unclosed\n")
    with pytest.raises(ConfigError):
        sources.configured(tmp_path)


def test_select_finds_a_configured_source_by_location_or_identity(tmp_path):
    configured = sources.from_locations(["o/r", "./mkt"], tmp_path)
    assert sources.select(configured, "o/r", tmp_path) is configured[0]
    assert sources.select(configured, "https://github.com/O/R.git", tmp_path) is configured[0]
    assert sources.select(configured, "./mkt", tmp_path) is configured[1]
    with pytest.raises(sources.SourceConfigError, match=r"^x/y is not a configured source \(configured: o/r, ./mkt\)"):
        sources.select(configured, "x/y", tmp_path)
    with pytest.raises(sources.SourceConfigError) as info:
        sources.select(configured, SENTINEL, tmp_path)
    _assert_clean(info.value)


def test_a_shorthand_that_names_a_local_directory_hints_at_dot_slash(tmp_path, monkeypatch):
    (tmp_path / "fixtures" / "public").mkdir(parents=True)
    source = sources.from_locations(["fixtures/public"], tmp_path)[0]
    assert source.maybe_local and source.url == "https://github.com/fixtures/public.git"
    assert not sources.from_locations(["o/r"], tmp_path)[0].maybe_local
    _fake_git(tmp_path, monkeypatch, "fatal: Authentication failed")
    with pytest.raises(git.SourceAccessError) as info:
        git.head(source)
    assert str(info.value) == ("needs read access to fixtures/public; run `gh auth login` "
                               "(local paths start with ./)")


# ---------- T011 git ----------

def test_only_git_py_spawns_processes_in_the_marketplace_package():
    """R8: `marketplace.git` is the one module that can reach a source."""
    banned_imports = ("subprocess", "pty", "multiprocessing", "asyncio", "concurrent")
    banned_calls = ("os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.popen",
                    "create_subprocess", "Popen", "multiprocessing")
    spawners = []
    for path in sorted(SRC_DIR.glob("*.py")):
        text = path.read_text()
        for node in ast.walk(ast.parse(text)):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] in banned_imports for n in names):
                spawners.append(path.name)
        if any(call in text for call in banned_calls):
            spawners.append(path.name)
    assert sorted(set(spawners)) == ["git.py"]


def test_the_environment_drops_redirects_and_config_and_never_prompts(monkeypatch):
    dropped = {**{v: "/x" for v in git.LOCAL_ENV}, "GIT_ASKPASS": "/bin/echo",
               "SSH_ASKPASS": "/bin/echo", "GIT_CONFIG_KEY_7": "core.sshCommand",
               "GIT_CONFIG_VALUE_7": "touch /tmp/x"}
    kept = {"GIT_SSH_COMMAND": "ssh -i k", "GIT_SSH": "/usr/bin/ssh", "GIT_CONFIG_GLOBAL": "/g",
            "https_proxy": "http://proxy:3128", "KEEP_ME": "yes"}
    for key, value in {**dropped, **kept, "GIT_TERMINAL_PROMPT": "1"}.items():
        monkeypatch.setenv(key, value)
    env = git.environment()
    assert not set(dropped) & set(env)
    assert all(env[k] == v for k, v in kept.items())
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert {"GIT_DIR", "GIT_OBJECT_DIRECTORY", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"} <= set(git.LOCAL_ENV)


def test_an_inherited_git_dir_is_never_written(marketplace_factory, tmp_path, monkeypatch):
    """A fetch with GIT_DIR/GIT_OBJECT_DIRECTORY set must not land in the caller's repo."""
    decoy = tmp_path / "decoy.git"
    subprocess.run(["git", "init", "-q", "--bare", str(decoy)], check=True, env=_env())
    before = sorted(str(p.relative_to(decoy)) for p in decoy.rglob("*"))
    monkeypatch.setenv("GIT_DIR", str(decoy))
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(decoy / "objects"))
    found = resolve.resolve("echo", [_source(marketplace_factory("public"))])
    cache.materialise(found.source, "echo", found.entry.path, found.sha, ref=found.ref)
    assert sorted(str(p.relative_to(decoy)) for p in decoy.rglob("*")) == before
    assert not (decoy / "FETCH_HEAD").exists()


def test_an_old_git_is_a_named_error(monkeypatch):
    monkeypatch.setattr(git, "_version", lambda exe: (2, 23))
    with pytest.raises(git.SourceError, match=r"^git 2\.24 or later is required"):
        git.head(sources.from_locations(["o/r"])[0])
    monkeypatch.setattr(git, "_version", lambda exe: None)
    with pytest.raises(git.SourceError, match=r"^git 2\.24 or later is required"):
        git.head(sources.from_locations(["o/r"])[0])


@pytest.mark.parametrize("bad", ["--upload-pack=touch pwned", "HEAD", "a" * 39, "A" * 40, "a" * 40 + "\n"],
                         ids=["option", "ref", "short", "upper", "newline"])
def test_an_unchecked_sha_never_reaches_argv(marketplace_factory, tmp_path, monkeypatch, bad):
    recorded = _record(monkeypatch)
    source = _source(marketplace_factory("public"))
    monkeypatch.chdir(tmp_path)
    for call in (lambda: git.fetch_commit(source, bad, tmp_path / "f"),
                 lambda: git.read_blob(tmp_path, bad, "x"),
                 lambda: git.read_tree(tmp_path, bad, "x"),
                 lambda: cache.entry_dir("echo", bad),
                 lambda: cache.materialise(source, "echo", "plugins/echo", bad)):
        with pytest.raises(ValueError, match="not a full lowercase commit ID") as info:
            call()
        assert "pwned" not in str(info.value)
    assert recorded == []
    assert not (tmp_path / "pwned").exists()


@pytest.mark.parametrize("bad", ["--x", "../up", "Echo", "dk-core", SENTINEL.lower()],
                         ids=["option", "climb", "case", "reserved", "token"])
def test_an_unchecked_name_or_ref_never_reaches_argv(marketplace_factory, monkeypatch, bad):
    recorded = _record(monkeypatch)
    source = _source(marketplace_factory("public"))
    sha = "a" * 40
    for call in (lambda: git.ls_remote_tags(source, bad),
                 lambda: cache.entry_dir(bad, sha),
                 lambda: cache.materialise(source, bad, "plugins/echo", sha)):
        with pytest.raises(ValueError, match="not a valid entry name"):
            call()
    for ref in (bad, f"{bad}--v1.0.0", "echo--vlatest", "echo"):
        with pytest.raises(ValueError, match="not a release tag"):
            git.fetch_commit(source, sha, Path("unused"), ref=ref)
    assert recorded == []


def test_end_of_options_precedes_every_url_and_ref(marketplace_factory, monkeypatch):
    recorded = _record(monkeypatch)
    found = resolve.resolve("echo", [_source(marketplace_factory("public"))])
    cache.materialise(found.source, "echo", found.entry.path, found.sha, ref=found.ref)
    remote = [a for a in recorded if "ls-remote" in a or "fetch" in a]
    assert remote
    for argv in remote:
        url_at = argv.index(found.source.url)
        assert argv[url_at - 1] == "--end-of-options"
        for flag in ("protocol.ext.allow=never", "core.hooksPath=/dev/null", "fetch.fsckObjects=true",
                     "http.lowSpeedLimit=1000", "http.lowSpeedTime=30"):
            assert flag in argv
    assert all("--no-recurse-submodules" in a for a in remote if "fetch" in a)


def test_a_malformed_ref_listing_is_refused(tmp_path, monkeypatch):
    _fake_git(tmp_path, monkeypatch, body="printf 'not-a-sha\\trefs/tags/echo--v1.0.0\\n'\nexit 0\n")
    with pytest.raises(git.IntegrityError, match="^o/r returned a malformed ref listing$"):
        git.ls_remote_tags(sources.from_locations(["o/r"])[0], "echo")


def test_the_gh_helper_is_appended_after_the_users_own(monkeypatch):
    monkeypatch.setattr(git.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert git.credential_args("https://github.com/o/r.git") == ["-c", APPEND]
    assert git.credential_args("https://github.com/o/r.git", reset=True) == ["-c", RESET, "-c", APPEND]
    assert git.credential_args("https://git.example/o/r.git") == []
    assert git.credential_args("/local/path") == []
    monkeypatch.setattr(git.shutil, "which", lambda name: None)
    assert git.credential_args("https://github.com/o/r.git") == []


_HEAD_LINE = "printf '%s\\tHEAD\\n' " + "b" * 40


def test_a_working_user_helper_needs_no_retry(tmp_path, monkeypatch):
    _fake_git(tmp_path, monkeypatch, body=f"{_HEAD_LINE}\nexit 0\n")
    recorded = _record(monkeypatch)
    assert git.head(sources.from_locations(["o/r"])[0]) == "b" * 40
    remote = [a for a in recorded if "ls-remote" in a]
    assert len(remote) == 1 and APPEND in remote[0] and RESET not in remote[0]


def test_a_refused_helper_is_retried_once_with_gh_alone(tmp_path, monkeypatch):
    """A stale keychain token answers first and is refused; `gh` alone then succeeds."""
    body = (f'for a in "$@"; do [ "$a" = "{RESET}" ] && {{ {_HEAD_LINE}; exit 0; }}; done\n'
            "echo 'fatal: Authentication failed' >&2\nexit 128\n")
    _fake_git(tmp_path, monkeypatch, body=body)
    recorded = _record(monkeypatch)
    assert git.head(sources.from_locations(["o/r"])[0]) == "b" * 40
    remote = [a for a in recorded if "ls-remote" in a]
    assert len(remote) == 2
    assert RESET not in remote[0] and remote[1].index(RESET) < remote[1].index(APPEND)


def test_without_gh_an_access_failure_is_not_retried(tmp_path, monkeypatch):
    # Only the fake bin dir on PATH (a CI runner has a real gh in /usr/bin); the script
    # uses shell builtins and the real git by absolute path.
    bindir = _fake_git(tmp_path, monkeypatch, body="echo 'fatal: Authentication failed' >&2\nexit 128\n")
    (bindir / "gh").unlink()
    monkeypatch.setenv("PATH", str(bindir))
    recorded = _record(monkeypatch)
    with pytest.raises(git.SourceAccessError):
        git.head(sources.from_locations(["o/r"])[0])
    assert len([a for a in recorded if "ls-remote" in a]) == 1


def test_ls_remote_lists_release_tags_as_commits(marketplace_factory):
    public, private = marketplace_factory("public"), marketplace_factory("private")
    tags = git.ls_remote_tags(_source(public), "echo")
    assert tags == {t: _tag_commit(public, t) for t in ("echo--v1.0.0", "echo--v1.1.0")}
    assert tags["echo--v1.0.0"] != tags["echo--v1.1.0"]
    # The private fixture's tag is annotated: the tag object is peeled to its commit.
    annotated = git.ls_remote_tags(_source(private))
    assert annotated == {"hubspot-fixture--v1.0.0": _tag_commit(private, "hubspot-fixture--v1.0.0")}
    assert annotated["hubspot-fixture--v1.0.0"] != run_git(private, "rev-parse", "hubspot-fixture--v1.0.0")
    assert git.ls_remote_tags(_source(public), "nope") == {}
    assert git.head(_source(public)) == run_git(public, "rev-parse", "HEAD")


def test_fetch_and_read_come_from_the_object_store(marketplace_factory, plugin_cache):
    public = marketplace_factory("public")
    sha = _tag_commit(public, "echo--v1.0.0")
    repo = git.fetch_commit(_source(public), sha, plugin_cache / "f")
    files = git.read_tree(repo, sha, "plugins/echo")
    assert sorted(f.relpath for f in files) == ["commands/ping.md", "commands/say.md", "plugin.yaml"]
    assert {f.relpath: f.data for f in files}["commands/ping.md"] == b"Reply with `pong`.\n"
    assert git.read_tree(repo, sha, "plugins/missing") == []
    assert git.read_blob(repo, sha, "marketplace.yaml").startswith(b"schema: dk.marketplace.v1")
    assert git.read_blob(repo, sha, "nope.yaml") is None


def test_a_commit_the_source_does_not_have_is_an_integrity_error(marketplace_factory, plugin_cache):
    missing = "0" * 40
    with pytest.raises(git.IntegrityError) as info:
        git.fetch_commit(_source(marketplace_factory("public")), missing, plugin_cache / "f",
                         ref="echo--v9.9.9")
    assert str(info.value).startswith("echo--v9.9.9 in ")
    assert "does not have the pinned commit 000000000000" in str(info.value)
    _assert_clean(info.value)


def test_a_missing_or_non_repo_local_path_names_the_remedy(tmp_path, plugin_cache):
    for location in (str(tmp_path / "nowhere"), str(tmp_path)):
        with pytest.raises(git.SourceAccessError) as info:
            git.ls_remote_tags(_source(Path(location)))
        assert str(info.value) == (f"cannot read {location}: not a git repository; "
                                   "check `marketplace.sources`")
        _assert_clean(info.value)


@pytest.mark.parametrize("stderr", [
    f"fatal: Authentication failed for 'https://x-access-token:{SENTINEL}@github.com/o/r.git/'",
    "remote: Repository not found.\nfatal: repository 'https://github.com/o/r.git/' not found",
    "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
    f"remote: Permission to o/r.git denied to {SENTINEL}.\nfatal: unable to access: The requested URL returned error: 403",
    "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.",
], ids=["auth-failed", "not-found", "no-prompt", "http-403", "publickey"])
def test_an_access_failure_is_the_fr012_message_and_nothing_of_stderr(tmp_path, monkeypatch, stderr):
    _fake_git(tmp_path, monkeypatch, stderr)
    source = sources.from_locations(["data-kinetic/dkify-marketplace-private"])[0]
    for call in (lambda: git.ls_remote_tags(source), lambda: git.head(source),
                 lambda: git.fetch_commit(source, "a" * 40, tmp_path / "f")):
        with pytest.raises(git.SourceAccessError) as info:
            call()
        assert str(info.value) == ("needs read access to data-kinetic/dkify-marketplace-private; "
                                   "run `gh auth login`")
        assert info.value.repo == "data-kinetic/dkify-marketplace-private"
        _assert_clean(info.value)


def test_an_unclassified_failure_is_named_without_stderr(tmp_path, monkeypatch):
    _fake_git(tmp_path, monkeypatch, f"fatal: unable to access 'https://{SENTINEL}@h/': Could not resolve host")
    source = sources.from_locations(["o/r"])[0]
    with pytest.raises(git.SourceError) as info:
        git.ls_remote_tags(source)
    assert type(info.value) is git.SourceError
    assert str(info.value) == ("could not read o/r: git ls-remote failed (exit 128); "
                               "check your network and `marketplace.sources`")
    _assert_clean(info.value)


def test_a_timeout_carries_no_argv_or_output(monkeypatch):
    def hang(argv, **_):
        raise subprocess.TimeoutExpired(argv + [SENTINEL], 1, output=SENTINEL.encode(), stderr=SENTINEL.encode())

    monkeypatch.setattr(git, "_version", lambda exe: (2, 52))
    monkeypatch.setattr(git, "_spawn", hang)
    with pytest.raises(git.SourceError) as info:
        git.head(sources.from_locations(["o/r"])[0])
    assert str(info.value) == f"o/r: git ls-remote timed out after {git.TIMEOUT}s"
    _assert_clean(info.value)


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")
def test_a_timeout_kills_gits_children_too(tmp_path, monkeypatch):
    pidfile = tmp_path / "grandchild.pid"
    _fake_git(tmp_path, monkeypatch, body=f"sleep 60 &\necho $! > {pidfile}\nwait\n")
    monkeypatch.setattr(git, "TIMEOUT", 1)
    with pytest.raises(git.SourceError, match="timed out after 1s"):
        git.head(sources.from_locations(["o/r"])[0])
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail("git's grandchild outlived the timeout")


def test_no_token_ever_reaches_argv(marketplace_factory, tmp_path, monkeypatch, plugin_cache):
    """[NOLOG] FR-011: with a token in every variable git or gh would read, a full resolve
    and materialise, plus a github.com source through the gh-helper branch, never put it
    in argv, a message or the cache."""
    for var in ("GH_TOKEN", "GITHUB_TOKEN", "GIT_ASKPASS", "SSH_ASKPASS"):
        monkeypatch.setenv(var, SENTINEL)
    recorded: list[list[str]] = []
    envs: list[dict] = []
    real = git._spawn

    def record(argv, **kwargs):
        recorded.append(list(argv))
        envs.append(git.environment())
        return real(argv, **kwargs)

    monkeypatch.setattr(git, "_spawn", record)
    locations = [str(marketplace_factory("public")), str(marketplace_factory("private"))]
    found = resolve.resolve("hubspot-fixture", sources.from_locations(locations))
    cache.materialise(found.source, found.entry.name, found.entry.path, found.sha, ref=found.ref)
    local_calls = len(recorded)
    _fake_git(tmp_path, monkeypatch, "fatal: Authentication failed")
    with pytest.raises(git.SourceAccessError) as info:
        resolve.resolve("hubspot", sources.from_locations(["data-kinetic/dkify-marketplace-private"]))
    _assert_clean(info.value)

    assert local_calls > 3 and len(recorded) > local_calls
    assert any(APPEND in a for a in recorded[-1])
    assert all(SENTINEL not in part for argv in recorded for part in argv)
    assert all("GIT_ASKPASS" not in env and "SSH_ASKPASS" not in env for env in envs)
    for path in plugin_cache.rglob("*"):
        if path.is_file():
            assert SENTINEL.encode() not in path.read_bytes()


# ---------- hostile tree content ----------

def test_a_symlink_inside_an_entry_is_refused(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    (repo / "plugins/echo/escape").symlink_to("/etc/passwd")
    sha = commit(repo, {}, "add a symlink")
    with pytest.raises(git.IntegrityError) as info:
        cache.materialise(_source(repo), "echo", "plugins/echo", sha)
    assert str(info.value) == "entry echo contains a symlink or submodule; refused"
    assert not cache.entry_dir("echo", sha).exists()


@pytest.mark.parametrize("names", [[".GIT"], [".git"], [".."], ["a", "a"]],
                         ids=["dotgit-upper", "dotgit", "dotdot", "duplicate"])
def test_fsck_rejects_hostile_trees_at_fetch(marketplace_factory, names):
    repo = marketplace_factory("public", fresh=True)
    blob = _blob(repo, b"x\n")
    sha = _hostile_commit(repo, [("100644", blob, n) for n in names])
    with pytest.raises(git.IntegrityError) as info:
        cache.materialise(_source(repo), "echo", "entry", sha)
    assert str(info.value) == f"{repo}: the fetched objects failed git's integrity checks; refused"
    assert not cache.entry_dir("echo", sha).exists()


def test_read_tree_refuses_a_dotgit_segment_in_any_case(marketplace_factory):
    """Behind fsck, `read_tree` refuses `.git` itself (a repo it reads directly)."""
    repo = marketplace_factory("public", fresh=True)
    blob = _blob(repo, b"x\n")
    inner = _mktree(repo, [("100644", blob, "config")])
    sha = _hostile_commit(repo, [("040000", inner, ".Git")])
    with pytest.raises(git.IntegrityError, match=r"^entry contains a \.git path; refused$"):
        git.read_tree(repo / ".git", sha, "entry")


def _case_insensitive(tmp_path: Path) -> bool:
    probe = tmp_path / "CaseProbe"
    probe.write_text("")
    return (tmp_path / "caseprobe").exists()


def test_a_case_folding_collision_is_caught_by_the_rehash(marketplace_factory, tmp_path):
    repo = marketplace_factory("public", fresh=True)
    sha = _hostile_commit(repo, [("100644", _blob(repo, b"upper\n"), "README.md"),
                                 ("100644", _blob(repo, b"lower\n"), "readme.md")])
    if _case_insensitive(tmp_path):
        with pytest.raises(git.IntegrityError, match="^entry echo has a path that cannot be stored$"):
            cache.materialise(_source(repo), "echo", "entry", sha)
        assert not cache.entry_dir("echo", sha).exists()
    else:
        got = cache.materialise(_source(repo), "echo", "entry", sha)
        assert sorted(p.name for p in got.src.iterdir()) == ["README.md", "readme.md"]


def test_a_path_the_filesystem_cannot_store_is_refused_without_quoting_it(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    long_name = "n" * 300 + ".md"
    sha = _hostile_commit(repo, [("100644", _blob(repo, b"x\n"), long_name)])
    with pytest.raises(git.IntegrityError) as info:
        cache.materialise(_source(repo), "echo", "entry", sha)
    assert str(info.value) == "entry echo has a path that cannot be stored"
    _assert_clean(info.value, long_name)


# ---------- T012 cache ----------

def test_the_cache_root_follows_research_r3(monkeypatch, tmp_path):
    monkeypatch.setenv("DKIFY_CACHE_DIR", str(tmp_path / "a"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "b"))
    assert cache.root() == tmp_path / "a"
    assert cache.entry_dir("echo", "f" * 40) == tmp_path / "a/dkify/plugins/echo" / ("f" * 40)
    monkeypatch.setenv("DKIFY_CACHE_DIR", "relative/cache")
    assert cache.root() == tmp_path / "b"
    monkeypatch.delenv("DKIFY_CACHE_DIR")
    assert cache.root() == tmp_path / "b"
    monkeypatch.setenv("XDG_CACHE_HOME", "rel")
    assert cache.root() == Path.home() / ".cache"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert cache.root() == Path.home() / ".cache"


def _echo(marketplace_factory, tag="echo--v1.0.0"):
    public = marketplace_factory("public")
    return _source(public), _tag_commit(public, tag)


def _entries(parent: Path) -> list[str]:
    """What sits beside `<sha>`: the lock file is expected; a temp or stale dir is not."""
    return sorted(p.name for p in parent.iterdir()) if parent.exists() else []


def test_a_cold_cache_fetches_and_moves_one_whole_directory_in(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    got = cache.materialise(source, "echo", "plugins/echo", sha, ref="echo--v1.0.0")
    target = plugin_cache / "dkify/plugins/echo" / sha
    assert got.src == target / "src"
    assert sorted(p.relative_to(got.src).as_posix() for p in got.src.rglob("*") if p.is_file()) == [
        "commands/ping.md", "commands/say.md", "plugin.yaml"]
    assert got.content_hash == cache.hash_tree(got.src)
    assert (target / "content_hash").read_text().strip() == got.content_hash
    assert _entries(target.parent) == [sha, f"{sha}.lock"]  # no temp or git dir left
    assert not (plugin_cache / "dkify/tmp").exists() or not any((plugin_cache / "dkify/tmp").iterdir())


def test_a_warm_cache_makes_no_git_call(marketplace_factory, monkeypatch):
    source, sha = _echo(marketplace_factory)
    first = cache.materialise(source, "echo", "plugins/echo", sha)

    def refuse(*_a, **_k):
        raise AssertionError("git was spawned for a warm cache")

    monkeypatch.setattr(git, "_spawn", refuse)
    assert cache.materialise(source, "echo", "plugins/echo", sha) == first
    assert cache.materialise(source, "echo", "plugins/echo", sha, expected=first.content_hash) == first
    # A whole copy whose content differs from the lock: the lock is wrong, no fetch needed.
    with pytest.raises(git.IntegrityError, match="does not match the content hash in .dk/dkify.lock"):
        cache.materialise(source, "echo", "plugins/echo", sha, expected="sha256:" + "0" * 64)
    assert cache.cached("echo", sha) == first


def test_every_use_rehashes_and_a_tampered_copy_is_fetched_again(marketplace_factory):
    source, sha = _echo(marketplace_factory)
    first = cache.materialise(source, "echo", "plugins/echo", sha)
    (first.src / "commands/say.md").write_text("tampered\n")
    assert cache.cached("echo", sha) is None
    again = cache.materialise(source, "echo", "plugins/echo", sha, expected=first.content_hash)
    assert again.content_hash == first.content_hash
    assert (again.src / "commands/say.md").read_text() == "Repeat the user's words back: $ARGUMENTS\n"


def test_a_half_written_directory_is_ignored(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    parent = plugin_cache / "dkify/plugins/echo"
    leftover = parent / f"{sha}.tmp-999-deadbeef" / "src"
    leftover.mkdir(parents=True)
    (leftover / "plugin.yaml").write_text("half\n")
    partial = parent / sha / "src"                      # no content_hash record: never trusted
    partial.mkdir(parents=True)
    (partial / "plugin.yaml").write_text("half\n")
    assert cache.cached("echo", sha) is None
    got = cache.materialise(source, "echo", "plugins/echo", sha)
    assert (got.src / "plugin.yaml").read_text().startswith("schema: dk.plugin.v1")
    assert cache.cached("echo", sha) == got


def test_a_hash_that_does_not_match_the_lock_is_refused_and_leaves_nothing(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    wrong = "sha256:" + "0" * 64
    with pytest.raises(git.IntegrityError) as info:
        cache.materialise(source, "echo", "plugins/echo", sha, expected=wrong, ref="echo--v1.0.0")
    assert str(info.value).startswith("echo--v1.0.0 in ")
    assert str(info.value).endswith("does not match the content hash in .dk/dkify.lock")
    _assert_clean(info.value)
    assert _entries(plugin_cache / "dkify/plugins/echo") == [f"{sha}.lock"]


def test_the_cache_hash_is_the_one_content_hash(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    repo = git.fetch_commit(source, sha, plugin_cache / "f")
    files = git.read_tree(repo, sha, "plugins/echo")
    got = cache.materialise(source, "echo", "plugins/echo", sha)
    assert got.content_hash == hashing.content_hash((f.relpath, f.data) for f in files)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="chmod does not deny writes here")
def test_an_unwritable_cache_is_a_named_error_without_paths(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    (plugin_cache / "dkify").mkdir()
    (plugin_cache / "dkify").chmod(0o500)
    try:
        with pytest.raises(git.SourceError) as info:
            cache.materialise(source, "echo", "plugins/echo", sha)
    finally:
        (plugin_cache / "dkify").chmod(0o700)
    assert str(info.value) == "marketplace cache: could not store entry echo"
    _assert_clean(info.value, str(plugin_cache))


_RACER = """
import json, pathlib, sys, time
from dkify.marketplace import cache, sources
go = pathlib.Path(sys.argv[1])
while not go.exists():
    time.sleep(0.002)
src = sources.from_locations([sys.argv[2]])[0]
try:
    got = cache.materialise(src, "echo", "plugins/echo", sys.argv[3], expected=sys.argv[4])
    files = sorted(p.relative_to(got.src).as_posix() for p in got.src.rglob("*") if p.is_file())
    print(json.dumps({"hash": got.content_hash, "files": files, "rehash": cache.hash_tree(got.src)}))
except BaseException as exc:
    print(json.dumps({"error": type(exc).__name__ + ": " + str(exc)}))
"""


def test_concurrent_builders_of_one_cold_sha_all_get_the_whole_tree(marketplace_factory, tmp_path):
    public = marketplace_factory("public")
    sha = _tag_commit(public, "echo--v1.0.0")
    repo = git.fetch_commit(_source(public), sha, tmp_path / "reference")
    expected = hashing.content_hash((f.relpath, f.data) for f in git.read_tree(repo, sha, "plugins/echo"))
    go = tmp_path / "go"
    racers = [subprocess.Popen([sys.executable, "-c", _RACER, str(go), str(public), sha, expected],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=os.environ.copy())
              for _ in range(12)]
    time.sleep(0.5)
    go.write_text("")
    results = [json.loads(p.communicate(timeout=120)[0].decode().strip().splitlines()[-1]) for p in racers]
    for result in results:
        assert result == {"hash": expected, "rehash": expected,
                          "files": ["commands/ping.md", "commands/say.md", "plugin.yaml"]}
    assert _entries(cache.plugins_dir() / "echo") == [sha, f"{sha}.lock"]


def test_nothing_is_written_outside_the_private_cache(marketplace_factory, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    before = sorted(project.rglob("*"))
    source, sha = _echo(marketplace_factory)
    resolve.resolve("echo", [source])
    cache.materialise(source, "echo", "plugins/echo", sha)
    assert sorted(project.rglob("*")) == before
    assert not (Path.home() / ".cache").exists()


# ---------- T013 resolve ----------

def test_resolve_pins_the_index_version_to_its_tag_commit(marketplace_factory):
    public, private = marketplace_factory("public"), marketplace_factory("private")
    both = sources.from_locations([str(public), str(private)])
    echo = resolve.resolve("echo", both)
    assert (echo.entry.name, echo.entry.version, echo.ref) == ("echo", "1.1.0", "echo--v1.1.0")
    assert echo.sha == _tag_commit(public, "echo--v1.1.0")
    assert (echo.source, echo.visibility, echo.scope) == (both[0], "public", None)
    hub = resolve.resolve("hubspot-fixture", both)
    assert (hub.source, hub.visibility, hub.entry.path) == (both[1], "private", "plugins/hubspot-fixture")
    assert hub.sha == _tag_commit(private, "hubspot-fixture--v1.0.0")


def test_an_explicit_version_resolves_its_own_tag(marketplace_factory):
    public = marketplace_factory("public")
    old = resolve.resolve("echo@1.0.0", [_source(public)])
    assert (old.entry.version, old.ref, old.sha) == ("1.0.0", "echo--v1.0.0", _tag_commit(public, "echo--v1.0.0"))


def _index(repo: Path, **entry) -> str:
    fields = {"name": "echo", "kind": "plugin", "path": "plugins/echo", "version": "1.1.0", **entry}
    return ("schema: dk.marketplace.v1\nname: fixture-public\nvisibility: public\n"
            + ("entries: []\n" if not fields["name"] else "entries:\n")
            + (f"  - name: {fields['name']}\n    kind: {fields['kind']}\n    path: {fields['path']}\n"
               f"    version: {fields['version']}\n    requires:\n      dkify: \">=3.0.0rc1,<4\"\n"
               "    description: Echo test plugin\n" if fields["name"] else ""))


def test_path_and_kind_come_from_the_index_at_the_tag(marketplace_factory):
    """HEAD moved the entry's directory after 1.1.0 was tagged; the tag's index wins."""
    repo = marketplace_factory("public", fresh=True)
    run_git(repo, "mv", "plugins/echo", "plugins/echo2")
    commit(repo, {"marketplace.yaml": _index(repo, path="plugins/echo2")}, "move echo")
    found = resolve.resolve("echo", [_source(repo)])
    assert (found.entry.path, found.ref) == ("plugins/echo", "echo--v1.1.0")


def test_an_entry_delisted_at_head_stays_installable_at_a_released_version(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    commit(repo, {"marketplace.yaml": _index(repo, name=None)}, "delist echo")
    with pytest.raises(resolve.ResolveError, match="^echo not found in any configured source"):
        resolve.resolve("echo", [_source(repo)])
    old = resolve.resolve("echo@1.0.0", [_source(repo)])
    assert (old.entry.version, old.entry.path, old.sha) == (
        "1.0.0", "plugins/echo", _tag_commit(repo, "echo--v1.0.0"))
    with pytest.raises(resolve.ResolveError, match="^echo not found"):
        resolve.resolve("echo@9.9.9", [_source(repo)])


def test_the_tag_index_must_list_the_requested_version(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    commit(repo, {}, "a release that forgot its index bump", tag="echo--v2.0.0")
    with pytest.raises(resolve.ResolveError) as info:
        resolve.resolve("echo@2.0.0", [_source(repo)])
    assert str(info.value) == f"echo--v2.0.0 in {repo} lists echo at version 1.1.0, not 2.0.0"


def test_a_harness_at_the_tag_is_refused_even_when_head_says_plugin(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    commit(repo, {"marketplace.yaml": _index(repo, kind="harness", version="1.2.0")}, "harness",
           tag="echo--v1.2.0")
    commit(repo, {"marketplace.yaml": _index(repo, version="1.2.0")}, "relabel at head")
    with pytest.raises(resolve.ResolveError, match="^echo is a harness; harness entries install"):
        resolve.resolve("echo", [_source(repo)])


def test_a_version_with_no_tag_is_named(marketplace_factory):
    public = marketplace_factory("public")
    with pytest.raises(resolve.ResolveError, match=rf"^no tag echo--v9\.9\.9 in {public}$"):
        resolve.resolve("echo@9.9.9", [_source(public)])


def test_not_found_lists_every_source_searched(marketplace_factory):
    locations = [str(marketplace_factory("public")), str(marketplace_factory("private"))]
    with pytest.raises(resolve.ResolveError) as info:
        resolve.resolve("absent", sources.from_locations(locations))
    assert str(info.value) == f"absent not found in any configured source (searched: {locations[0]}, {locations[1]})"


def test_a_name_in_two_sources_is_refused_until_source_picks_one(marketplace_factory):
    """D-016-04: no precedence order, ever."""
    first = marketplace_factory("public")
    second = marketplace_factory("public", fresh=True)
    both = sources.from_locations([str(first), str(second)])
    with pytest.raises(resolve.ResolveError) as info:
        resolve.resolve("echo", both)
    assert str(info.value) == (f"echo found in more than one source: {first}, {second}; "
                               "choose one with --source")
    picked = resolve.resolve("echo", both, source=str(second))
    assert picked.source == both[1]
    with pytest.raises(sources.SourceConfigError, match="is not a configured source"):
        resolve.resolve("echo", both, source="o/r")


def test_a_harness_entry_is_refused_with_the_34_message(marketplace_factory):
    repo = marketplace_factory("private", fresh=True)
    index = (repo / "marketplace.yaml").read_text() + (
        "  - name: catalog\n    kind: harness\n    path: harness/catalog\n    version: 0.1.0\n"
        "    requires:\n      dkify: \">=3.4\"\n    description: A harness entry\n")
    commit(repo, {"marketplace.yaml": index}, "list a harness", tag="catalog--v0.1.0")
    with pytest.raises(resolve.ResolveError) as info:
        resolve.resolve("catalog", [_source(repo)])
    assert str(info.value) == ("catalog is a harness; harness entries install with `dkify harness add`, "
                               "which arrives in dkify 3.4")


def test_an_unreadable_source_is_never_skipped(marketplace_factory, tmp_path):
    """FR-012: a later source holding the name does not excuse an earlier unreadable one."""
    both = sources.from_locations([str(tmp_path / "gone"), str(marketplace_factory("public"))])
    with pytest.raises(git.SourceAccessError, match="^cannot read "):
        resolve.resolve("echo", both)


def test_a_broken_index_is_named_by_source(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    commit(repo, {"marketplace.yaml": "schema: dk.marketplace.v1\nname: x\nvisibility: loud\nentries: []\n"},
           "break the index")
    with pytest.raises(resolve.ResolveError,
                       match=rf"^{repo}: marketplace.yaml at its default branch is invalid: .*visibility"):
        resolve.resolve("echo", [_source(repo)])
    commit(repo, {"marketplace.yaml": None}, "drop the index")
    with pytest.raises(resolve.ResolveError, match=rf"^{repo} has no marketplace.yaml at its default branch$"):
        resolve.resolve("echo", [_source(repo)])


@pytest.mark.parametrize("request_text, needle", [
    ("Echo!", "the requested name must be a lowercase slug"),
    ("dk-echo", "the requested name is reserved for core"),
    (SENTINEL.lower(), "the requested name must be a lowercase slug"),
    ("echo@latest", "the version for echo must be semver"),
    (f"echo@{SENTINEL}", "the version for echo must be semver"),
], ids=["not-slug", "reserved", "token-name", "not-semver", "token-version"])
def test_a_bad_request_is_refused_without_quoting_it(request_text, needle):
    with pytest.raises(resolve.ResolveError) as info:
        resolve.resolve(request_text, sources.from_locations(["o/r"]))
    assert str(info.value).startswith(needle)
    assert SENTINEL.lower() not in str(info.value).lower()
    _assert_clean(info.value)


def test_no_sources_is_its_own_message():
    with pytest.raises(resolve.ResolveError, match="^no marketplace sources configured$"):
        resolve.resolve("echo", [])
