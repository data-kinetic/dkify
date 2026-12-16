"""Exercise registry fetch with a local file remote and disposable project caches."""

from dataclasses import replace

import pytest
from _entries import env, git  # noqa: F401
from dkify import config, gitsrc, registry_fetch, tenants

ORIGINAL = b'name = "first"\r\n'
LATEST = b'name = "second"\n'


@pytest.fixture
def remote(env, monkeypatch):  # noqa: F811
    root = env / "hub"
    root.mkdir()
    repo = env / "source"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    app = repo / ".dk/app.toml"
    app.parent.mkdir()
    app.write_bytes(ORIGINAL)
    (repo / "another.toml").write_bytes(LATEST)
    (repo / "link.toml").symlink_to(".dk/app.toml")
    git(repo, "-c", "core.autocrlf=false", "add", ".")
    git(repo, "commit", "-qm", "initial")
    sha = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "tag", "-a", "v1", "-m", "first")
    app.write_bytes(LATEST)
    git(repo, "commit", "-qam", "advance main")
    monkeypatch.setattr(registry_fetch, "source_url", lambda _: repo.as_uri())
    return root, config.load(root)[0], repo, sha


def row(ref, path=".dk/app.toml"):
    return tenants.Row(
        "one",
        "org/one",
        "one",
        "dk-one",
        "hub",
        "stage",
        "",
        "",
        "",
        declaration={"repo": "org/one", "ref": ref, "path": path},
    )


def select(monkeypatch, *rows):
    monkeypatch.setattr(tenants, "rows", lambda *_: (rows, []))


@pytest.mark.parametrize("ref", ["main", "v1", "pin", "uppercase"])
def test_historical_pin_and_named_refs(remote, monkeypatch, ref):
    root, cfg, _, sha = remote
    tenant = row({"pin": sha, "uppercase": sha.upper()}.get(ref, ref))
    select(monkeypatch, tenant)
    written = registry_fetch.sync(root, cfg, only="one")
    target = registry_fetch.checkout_root(root, cfg, tenant)
    assert written == [str(target.relative_to(root))]
    assert tenants.declaration_path(root, cfg, tenant).read_bytes() == (
        LATEST if ref == "main" else ORIGINAL
    )
    if ref in {"pin", "uppercase"}:
        assert not (target / ".git").exists()
        assert not (target / "another.toml").exists()


def test_shared_pin_keeps_both_paths_on_refresh(remote, monkeypatch):
    root, cfg, _, sha = remote
    first = row(sha)
    second = replace(row(sha, "./another.toml"), id="two")
    select(monkeypatch, first, second)
    registry_fetch.sync(root, cfg)
    registry_fetch.sync(root, cfg, only="one")
    assert tenants.declaration_path(root, cfg, first).read_bytes() == ORIGINAL
    assert tenants.declaration_path(root, cfg, second).read_bytes() == LATEST


@pytest.mark.parametrize("kind", ["missing", "tag", "blob", "absent", "link", "tree"])
def test_unusable_pin_never_substitutes_the_tip(remote, monkeypatch, kind):
    root, cfg, repo, sha = remote
    ref = {
        "missing": "f" * 40,
        "tag": git(repo, "rev-parse", "v1").strip(),
        "blob": git(repo, "rev-parse", "HEAD:.dk/app.toml").strip(),
    }.get(kind, sha)
    path = {"absent": "absent.toml", "link": "link.toml", "tree": ".dk"}.get(
        kind, ".dk/app.toml"
    )
    tenant = row(ref, path)
    select(monkeypatch, tenant)
    with pytest.raises(tenants.Precondition, match="row one"):
        registry_fetch.sync(root, cfg)
    assert not tenants.declaration_path(root, cfg, tenant).exists()


def test_failed_fetch_preserves_cache_and_drops_remote_detail(remote, monkeypatch):
    root, cfg, _, sha = remote
    tenant = row(sha)
    select(monkeypatch, tenant)
    cached = tenants.declaration_path(root, cfg, tenant)
    cached.parent.mkdir(parents=True)
    cached.write_bytes(ORIGINAL)

    def fail(*args, **kwargs):
        raise gitsrc.SourceError("private detail")

    monkeypatch.setattr(gitsrc, "fetch_commit", fail)
    with pytest.raises(tenants.Precondition, match="row one") as error:
        registry_fetch.sync(root, cfg)
    assert "private detail" not in str(error.value)
    assert cached.read_bytes() == ORIGINAL


def test_linked_cache_directory_is_refused(remote, monkeypatch):
    root, cfg, _, sha = remote
    tenant = row(sha)
    select(monkeypatch, tenant)
    target = registry_fetch.checkout_root(root, cfg, tenant)
    target.mkdir(parents=True)
    other = root / "other"
    other.mkdir()
    (target / ".dk").symlink_to(other, target_is_directory=True)
    with pytest.raises(tenants.Precondition, match="row one"):
        registry_fetch.sync(root, cfg)
    assert not (other / "app.toml").exists()
