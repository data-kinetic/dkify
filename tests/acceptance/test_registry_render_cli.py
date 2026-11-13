"""`dkify registry render`'s command surface: its flags, and the preconditions it refuses on.

The planning engine (`dkify.tenants`) is built row by row; this file proves what the command itself
owes: the verb is registered with its flags, the six `[registry]` keys have defaults, and a missing
project, registry or verified `.dk/platform/` is exit 2 naming what is missing, writing nothing.
"""

from __future__ import annotations

DEFAULTS = {
    "tenants": "registry/tenants.yaml",
    "apps": "registry/apps",
    "extensions": "registry/extensions.yaml",
    "out": "infra/generated/tenants",
    "clusters": "infra/cnpg",
    "grants": "infra/garage/grants.yaml",
}


def test_the_verb_names_its_flags(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    out = dk.ok("registry", "render", "--help", cwd=repo).stdout
    assert "--check" in out and "--only" in out


def test_it_refuses_outside_a_project(dk, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    res = dk("registry", "render", cwd=outside)
    assert res.returncode == 2
    assert "no dkify project" in res.stdout


def test_it_refuses_without_a_registry(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    res = dk("registry", "render", cwd=repo)
    assert res.returncode == 2
    assert "registry/tenants.yaml" in res.stdout


def test_it_refuses_without_a_verified_platform(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    (repo / "registry").mkdir()
    (repo / "registry" / "tenants.yaml").write_text("tenants: []\n", encoding="utf-8")
    res = dk("registry", "render", cwd=repo)
    assert res.returncode == 2
    assert ".dk/platform/" in res.stdout
    assert not (repo / "infra").exists()  # a refused render writes nothing


def test_the_config_keys_have_defaults(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    for key, value in DEFAULTS.items():
        got = dk.ok("--json", "config", "get", f"registry.{key}", cwd=repo).result()
        assert (got["value"], got["layer"]) == (value, "packaged"), (key, got)
