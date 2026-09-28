"""Spec 016 Stage 2: sources, git, the per-user cache and resolve (T009, T011-T013).

Every git call here runs against a local fixture marketplace replayed from
`tests/fixtures/marketplaces/` (FR-034), or against a fake `git` on PATH for the failure
shapes a real remote would produce. No test contacts a network remote: `owner/repo` sources
are only mapped to a URL, never fetched. Every test that could touch the per-user cache runs
with `plugin_cache`, which points `DKIFY_CACHE_DIR` at a private directory. [NOLOG]
"""
from __future__ import annotations

import ast
import os
import shutil
import stat
import subprocess
import traceback
from pathlib import Path

import pytest

from dkify.marketplace import cache, git, hashing, resolve, sources
from tests.marketplace_fixtures import commit, run_git

#: Credential-shaped (the ledger's redact() matches it); must never appear anywhere. [NOLOG]
SENTINEL = "ghp_" + "S3nt1nel" * 4 + "Zz99"
SRC_DIR = Path(sources.__file__).parent


@pytest.fixture(autouse=True)
def _private_cache(plugin_cache):
    return plugin_cache


def _source(repo: Path) -> sources.Source:
    return sources.from_locations([str(repo)])[0]


def _tag_commit(repo: Path, tag: str) -> str:
    return run_git(repo, "rev-parse", f"{tag}^{{commit}}")


def _fake_git(tmp_path: Path, monkeypatch, stderr: str, code: int = 128) -> Path:
    """A `git` on PATH that fails with `stderr`, as a real remote would. Also a `gh`, so
    the github.com credential-helper branch runs."""
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    script = bindir / "git"
    real = shutil.which("git")
    # Local set-up (the bare repo a fetch lands in) still works; every remote call fails.
    script.write_text(f"#!/bin/sh\ncase \" $* \" in *\" init \"*) exec {real} \"$@\";; esac\n"
                      f"cat >&2 <<'EOF'\n{stderr}\nEOF\nexit {code}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    gh = bindir / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    return bindir


def _assert_clean(exc: BaseException, secret: str = SENTINEL) -> None:
    """No secret in the message, repr or formatted traceback, and no chained error."""
    assert exc.__cause__ is None and exc.__context__ is None
    rendered = "".join(traceback.format_exception(exc))
    for text in (str(exc), repr(exc), rendered):
        assert secret not in text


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


@pytest.mark.parametrize("location", [
    "", "   ", " a/b", "a/b\n", "-uploadpack=touch x", "--upload-pack=x", "ext::sh -c id",
    "fd::17", "gopher://host/x", "bare-word", "https://", SENTINEL,
    f"https://x-access-token:{SENTINEL}@github.com/o/r.git", f"https://u:{SENTINEL}@host/r.git",
], ids=lambda value: f"len{len(value)}")  # the sentinel never reaches a test id
def test_a_malformed_location_is_named_by_position_and_never_quoted(location):
    assert sources.location_problem(location) is not None
    found = sources.problems(["o/r", location])
    assert len(found) == 1 and found[0].startswith("marketplace.sources[1]: ")
    if location.strip():
        assert location.strip() not in found[0]
    with pytest.raises(sources.SourceConfigError) as info:
        sources.from_locations(["o/r", location])
    _assert_clean(info.value, location.strip() or "\x00")


def test_duplicates_are_found_by_string_and_by_fetch_url(tmp_path):
    found = sources.problems(["o/r", "x/y", "https://github.com/o/r.git", "x/y"], tmp_path)
    assert found == ["marketplace.sources[2]: duplicates marketplace.sources[0]",
                     "marketplace.sources[3]: duplicates marketplace.sources[1]"]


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


def test_select_finds_a_configured_source_by_location_or_url(tmp_path):
    configured = sources.from_locations(["o/r", "./mkt"], tmp_path)
    assert sources.select(configured, "o/r", tmp_path) is configured[0]
    assert sources.select(configured, "https://github.com/o/r.git", tmp_path) is configured[0]
    assert sources.select(configured, "./mkt", tmp_path) is configured[1]
    with pytest.raises(sources.SourceConfigError, match=r"^x/y is not a configured source \(configured: o/r, ./mkt\)"):
        sources.select(configured, "x/y", tmp_path)
    with pytest.raises(sources.SourceConfigError) as info:
        sources.select(configured, SENTINEL, tmp_path)
    _assert_clean(info.value)


# ---------- T011 git ----------

def test_only_git_py_spawns_processes_in_the_marketplace_package():
    """R8: `marketplace.git` is the one module that can reach a source."""
    importers = []
    for path in sorted(SRC_DIR.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] in ("subprocess", "pty") for n in names):
                importers.append(path.name)
        if "os.system" in path.read_text() or "os.exec" in path.read_text() or "Popen" in path.read_text():
            importers.append(path.name)
    assert sorted(set(importers)) == ["git.py"]


def test_the_environment_drops_askpass_and_never_prompts(monkeypatch):
    monkeypatch.setenv("GIT_ASKPASS", "/bin/echo")
    monkeypatch.setenv("SSH_ASKPASS", "/bin/echo")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    monkeypatch.setenv("KEEP_ME", "yes")
    env = git.environment()
    assert "GIT_ASKPASS" not in env and "SSH_ASKPASS" not in env
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["KEEP_ME"] == "yes"


def test_the_gh_helper_is_lent_only_to_github_and_only_when_gh_exists(monkeypatch):
    monkeypatch.setattr(git.shutil, "which", lambda name: f"/usr/bin/{name}")
    args = git.credential_args("https://github.com/o/r.git")
    assert args == ["-c", "credential.https://github.com.helper=",
                    "-c", "credential.https://github.com.helper=!gh auth git-credential"]
    assert git.credential_args("https://git.example/o/r.git") == []
    assert git.credential_args("/local/path") == []
    monkeypatch.setattr(git.shutil, "which", lambda name: None)
    assert git.credential_args("https://github.com/o/r.git") == []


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

    monkeypatch.setattr(git, "_spawn", hang)
    with pytest.raises(git.SourceError) as info:
        git.head(sources.from_locations(["o/r"])[0])
    assert str(info.value) == f"o/r: git ls-remote timed out after {git.TIMEOUT}s"
    _assert_clean(info.value)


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
    assert any("credential.https://github.com.helper=!gh auth git-credential" in a for a in recorded[-1])
    assert all(SENTINEL not in part for argv in recorded for part in argv)
    assert all("GIT_ASKPASS" not in env and "SSH_ASKPASS" not in env for env in envs)
    for path in plugin_cache.rglob("*"):
        if path.is_file():
            assert SENTINEL.encode() not in path.read_bytes()


def test_a_symlink_inside_an_entry_is_refused(marketplace_factory):
    repo = marketplace_factory("public", fresh=True)
    (repo / "plugins/echo/escape").symlink_to("/etc/passwd")
    sha = commit(repo, {}, "add a symlink")
    with pytest.raises(git.IntegrityError) as info:
        cache.materialise(_source(repo), "echo", "plugins/echo", sha)
    assert str(info.value) == "entry echo contains a symlink or submodule; refused"
    assert not cache.entry_dir("echo", sha).exists()


# ---------- T012 cache ----------

def test_the_cache_root_follows_research_r3(monkeypatch, tmp_path):
    monkeypatch.setenv("DKIFY_CACHE_DIR", str(tmp_path / "a"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "b"))
    assert cache.root() == tmp_path / "a"
    assert cache.entry_dir("echo", "f" * 40) == tmp_path / "a/dkify/plugins/echo" / ("f" * 40)
    monkeypatch.delenv("DKIFY_CACHE_DIR")
    assert cache.root() == tmp_path / "b"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert cache.root() == Path.home() / ".cache"


def _echo(marketplace_factory, tag="echo--v1.0.0"):
    public = marketplace_factory("public")
    return _source(public), _tag_commit(public, tag)


def test_a_cold_cache_fetches_and_moves_one_whole_directory_in(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    got = cache.materialise(source, "echo", "plugins/echo", sha, ref="echo--v1.0.0")
    target = plugin_cache / "dkify/plugins/echo" / sha
    assert got.src == target / "src"
    assert sorted(p.relative_to(got.src).as_posix() for p in got.src.rglob("*") if p.is_file()) == [
        "commands/ping.md", "commands/say.md", "plugin.yaml"]
    assert got.content_hash == cache.hash_tree(got.src)
    assert (target / "content_hash").read_text().strip() == got.content_hash
    assert sorted(p.name for p in target.parent.iterdir()) == [sha]  # no temp or git dir left
    assert not (plugin_cache / "dkify/tmp").exists() or not any((plugin_cache / "dkify/tmp").iterdir())


def test_a_warm_cache_makes_no_git_call(marketplace_factory, monkeypatch):
    source, sha = _echo(marketplace_factory)
    first = cache.materialise(source, "echo", "plugins/echo", sha)

    def refuse(*_a, **_k):
        raise AssertionError("git was spawned for a warm cache")

    monkeypatch.setattr(git, "_spawn", refuse)
    assert cache.materialise(source, "echo", "plugins/echo", sha) == first
    assert cache.materialise(source, "echo", "plugins/echo", sha, expected=first.content_hash) == first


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
    parent = plugin_cache / "dkify/plugins/echo"
    assert not parent.exists() or list(parent.iterdir()) == []
    # A good copy already cached is not trusted against a different lock hash either.
    good = cache.materialise(source, "echo", "plugins/echo", sha)
    assert cache.cached("echo", sha, expected=wrong) is None
    with pytest.raises(git.IntegrityError):
        cache.materialise(source, "echo", "plugins/echo", sha, expected=wrong)
    assert good.content_hash != wrong


def test_the_cache_hash_is_the_one_content_hash(marketplace_factory, plugin_cache):
    source, sha = _echo(marketplace_factory)
    repo = git.fetch_commit(source, sha, plugin_cache / "f")
    files = git.read_tree(repo, sha, "plugins/echo")
    got = cache.materialise(source, "echo", "plugins/echo", sha)
    assert got.content_hash == hashing.content_hash((f.relpath, f.data) for f in files)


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
    with pytest.raises(resolve.ResolveError, match=rf"^{repo}: marketplace.yaml is invalid: .*visibility"):
        resolve.resolve("echo", [_source(repo)])
    commit(repo, {"marketplace.yaml": None}, "drop the index")
    with pytest.raises(resolve.ResolveError, match=rf"^{repo} has no marketplace.yaml on its default branch$"):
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
