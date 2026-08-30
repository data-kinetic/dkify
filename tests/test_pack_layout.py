"""Packs resolve from `.dk/packs/<slug>/` as well as the legacy `.dk-<slug>/`.

**Why this changes.** A pack has always been scaffolded as `.dk-<slug>/` beside `.dk/`, and
`find_pack_root` looks for exactly that name. It works, but it puts one dotdir at the repo root
per pack: a project with seven packs has eight top-level `.dk*` entries, and none of them is
obviously part of the same harness. Nesting them under `.dk/packs/` says what is true — they
are one harness — and leaves a single dotdir at the root.

**Why it has to happen here rather than in a project.** `find_pack_root` lives in
`templates/scaffold-runtime-base/`, which `vendor_runtime_base` copies into `.dk/runtime-base/`
with an `rmtree` first (`pack.py`). A project that patched its own copy would lose the patch on
the next `dkify pack add` or `dkify upgrade` — and lose it for every pack at once, since that is
the one function all of them resolve through.

**Both layouts, on purpose.** Four projects already have sibling packs. A flag day across them
is a flag day nobody asked for, so the resolver accepts either and a project migrates when it
chooses. What it will NOT do is pick one when both exist for the same slug: a half-migrated
repo silently reading the old copy is precisely the failure this is supposed to make impossible.
"""

from __future__ import annotations

import sys

import pytest

from tests.test_agent_harness import RUNTIME_BASE


@pytest.fixture
def cfgmod(monkeypatch):
    """Import the vendored `dk_runtime.config` fresh, so sys.path patching applies."""
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    for mod in list(sys.modules):
        if mod == "dk_runtime" or mod.startswith("dk_runtime."):
            del sys.modules[mod]
    import dk_runtime.config as config  # noqa

    return config


def _make_pack(root, slug, *, nested):
    d = (root / ".dk" / "packs" / slug) if nested else (root / f".dk-{slug}")
    d.mkdir(parents=True)
    (d / "config.yaml").write_text(f"name: {slug}\n")
    return d


# ─── the legacy layout keeps working ─────────────────────────────────────────

def test_a_sibling_pack_still_resolves(cfgmod, tmp_path, monkeypatch):
    """Four projects are on this layout today. It is not deprecated by this change."""
    expected = _make_pack(tmp_path, "cf", nested=False)
    monkeypatch.chdir(tmp_path)

    assert cfgmod.find_pack_root("cf") == expected


def test_a_sibling_pack_resolves_from_inside_itself(cfgmod, tmp_path, monkeypatch):
    """`start` is usually a module's `__file__`, so the walk begins inside the pack."""
    expected = _make_pack(tmp_path, "cf", nested=False)
    inner = expected / "runtime" / "cf"
    inner.mkdir(parents=True)

    assert cfgmod.find_pack_root("cf", inner / "store.py") == expected


# ─── the nested layout ───────────────────────────────────────────────────────

def test_a_nested_pack_resolves(cfgmod, tmp_path, monkeypatch):
    expected = _make_pack(tmp_path, "cf", nested=True)
    monkeypatch.chdir(tmp_path)

    assert cfgmod.find_pack_root("cf") == expected


def test_a_nested_pack_resolves_from_inside_itself(cfgmod, tmp_path, monkeypatch):
    expected = _make_pack(tmp_path, "cf", nested=True)
    inner = expected / "runtime" / "cf"
    inner.mkdir(parents=True)

    assert cfgmod.find_pack_root("cf", inner / "store.py") == expected


def test_a_nested_pack_resolves_from_a_subdirectory_of_the_project(cfgmod, tmp_path, monkeypatch):
    """The walk goes up from the CWD, and a runner is often several levels down."""
    expected = _make_pack(tmp_path, "gtm", nested=True)
    deep = tmp_path / "outputs" / "reports" / "2026-08"
    deep.mkdir(parents=True)
    monkeypatch.chdir(deep)

    assert cfgmod.find_pack_root("gtm") == expected


def test_a_directory_without_config_yaml_is_not_a_pack(cfgmod, tmp_path, monkeypatch):
    """`.dk/packs/cf/` with nothing in it is a leftover, not a pack. Returning it would hand
    the caller a root whose config load then fails somewhere less obvious."""
    (tmp_path / ".dk" / "packs" / "cf").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(RuntimeError):
        cfgmod.find_pack_root("cf")


# ─── both at once is ambiguous, not a preference ─────────────────────────────

def test_a_slug_present_in_both_layouts_raises(cfgmod, tmp_path, monkeypatch):
    """The state a migration passes through. Silently preferring one means a repo that has
    copied a pack but not deleted the original keeps reading whichever the resolver happens to
    favour — and the two diverge from that moment on, invisibly.

    Refusing costs one clear error during a migration. Choosing costs a wrong number later.
    """
    _make_pack(tmp_path, "cf", nested=False)
    _make_pack(tmp_path, "cf", nested=True)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(RuntimeError) as e:
        cfgmod.find_pack_root("cf")

    msg = str(e.value)
    assert ".dk/packs/cf" in msg and ".dk-cf" in msg, f"the error must name both: {msg}"


def test_the_ambiguity_is_per_slug_not_per_project(cfgmod, tmp_path, monkeypatch):
    """A project mid-migration has some packs moved and some not. That is the normal state and
    must keep working — only a slug present in BOTH places is ambiguous."""
    nested = _make_pack(tmp_path, "cap", nested=True)
    sibling = _make_pack(tmp_path, "cf", nested=False)
    monkeypatch.chdir(tmp_path)

    assert cfgmod.find_pack_root("cap") == nested
    assert cfgmod.find_pack_root("cf") == sibling


# ─── the error still tells the reader where it looked ────────────────────────

def test_an_absent_pack_names_both_candidate_paths(cfgmod, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(RuntimeError) as e:
        cfgmod.find_pack_root("nope")

    msg = str(e.value)
    assert ".dk/packs/nope" in msg and ".dk-nope" in msg, (
        f"an error naming only one layout sends the reader to the wrong place: {msg}")


# ─── the repo root is above the pack, however deep the pack sits ─────────────

def test_repo_root_is_the_project_not_the_packs_directory(cfgmod, tmp_path, monkeypatch):
    """`PackContext.repo_root` was `self.root.parent`. That is the project while a pack sits at
    `.dk-<slug>/`, and it is `.dk/packs/` once the pack moves — two levels short.

    Everything derived from it moves with it: `resolve()`, `outputs_dir()`, and the `.env.local`
    lookup. In dk-ops the symptom was 153 tests failing on paths like
    `.dk/packs/.dk/packs/cf/config.yaml` — a doubled prefix, because a relative path was joined
    onto a root that was already inside the tree it was meant to be above.
    """
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("name: proj\n")
    _make_pack(tmp_path, "cf", nested=True)
    monkeypatch.chdir(tmp_path)

    ctx = cfgmod.PackContext("cf")

    assert ctx.root == tmp_path / ".dk" / "packs" / "cf"
    assert ctx.repo_root == tmp_path
    assert ctx.resolve("outputs/books") == tmp_path / "outputs" / "books"


def test_repo_root_is_unchanged_for_a_sibling_pack(cfgmod, tmp_path, monkeypatch):
    """The legacy layout must keep answering exactly what it always did."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("name: proj\n")
    _make_pack(tmp_path, "cf", nested=False)
    monkeypatch.chdir(tmp_path)

    ctx = cfgmod.PackContext("cf")

    assert ctx.repo_root == tmp_path
    assert ctx.resolve("outputs/books") == tmp_path / "outputs" / "books"


def test_a_pack_with_no_project_above_it_still_answers(cfgmod, tmp_path, monkeypatch):
    """A pack scaffolded outside a project — a scratch checkout, a test fixture. The old
    `.parent` never raised, so neither does this; it falls back to the directory above the pack
    rather than failing a call that used to work."""
    pack = _make_pack(tmp_path, "cf", nested=False)
    monkeypatch.chdir(tmp_path)

    assert cfgmod.PackContext("cf").repo_root == pack.parent


# ─── the provisioned password reaches a pack that names its own database ─────

def test_a_pack_that_names_its_db_still_gets_the_provisioned_password(cfgmod, tmp_path, monkeypatch):
    """`db.py` looked up the provisioned entry only `if (not name or not user)`.

    A pack whose config names `name:` and `user:` — which is every pack that has been through
    `dkify services provision`, because provisioning is what tells you those names — skipped the
    branch entirely and got `password = None`. The URL then carried an empty password, Postgres
    refused it, and `Database.kind()` answered `sqlite`: the fallback, reported as if it were the
    configured engine.

    That is a per-machine failure by construction. Credentials are provisioned per machine, so
    the value in a project's `.env.local` is only ever right for the machine it was written on —
    and copying that file to a second box is the ordinary way to set one up.
    """
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    for mod in list(sys.modules):
        if mod.startswith("dk_runtime"):
            del sys.modules[mod]
    pytest.importorskip("sqlalchemy")
    import dk_runtime.db as dbmod

    services = tmp_path / "svc"
    services.mkdir()
    (services / "services.yaml").write_text(
        "host: 127.0.0.1\npg_port: 5544\n"
        "provisioned:\n  proj/gtm:\n    db: proj_gtm\n    role: proj_gtm\n"
        "    password: from-services-yaml\n")
    monkeypatch.setenv("DK_SERVICES_DIR", str(services))
    for var in ("GTM_DB_PASSWORD", "DK_PG_PASSWORD", "GTM_DB_HOST", "DK_PG_HOST"):
        monkeypatch.delenv(var, raising=False)

    pack = _make_pack(tmp_path, "gtm", nested=True)
    (tmp_path / ".dk").mkdir(exist_ok=True)
    (tmp_path / ".dk" / "config.yaml").write_text("name: proj\n")
    (pack / "config.yaml").write_text(
        "name: proj\ndb:\n  engine: postgres\n  name: proj_gtm\n  user: proj_gtm\n"
        "  password_env: DK_PG_PASSWORD\n")
    monkeypatch.chdir(tmp_path)

    params = dbmod.Database(cfgmod.PackContext("gtm")).__class__._pg_params(
        dbmod.Database(cfgmod.PackContext("gtm")))

    assert params is not None, "a fully-named postgres config produced no connection params"
    assert params["password"] == "from-services-yaml", (
        "the provisioned password did not reach a pack that names its own db/user — the "
        "connection would go out with an empty password and silently fall back to sqlite")


def test_the_provisioned_lookup_uses_the_project_name_not_the_pack_name(cfgmod, tmp_path, monkeypatch):
    """`dkify services provision <project> <pack>` writes the key `<project>/<pack>`. The reader
    built `<PACK CONFIG name>/<slug>`, which is the same string only when a pack happens to be
    named after its project.

    dk-ops names its packs `dk-ops-gtm`, `dk-ops-cf` and so on — precisely to avoid colliding
    with the repo name — so every lookup missed, and the password fell back to empty. The
    connection then dropped to sqlite and `kind()` reported that as the engine.

    The project name is in `.dk/config.yaml`. The pack's own `name:` is a display label and has
    never been what provisioning keyed on.
    """
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    for mod in list(sys.modules):
        if mod.startswith("dk_runtime"):
            del sys.modules[mod]
    pytest.importorskip("sqlalchemy")
    import dk_runtime.db as dbmod

    services = tmp_path / "svc"
    services.mkdir()
    (services / "services.yaml").write_text(
        "host: 127.0.0.1\npg_port: 5544\n"
        "provisioned:\n  myproj/gtm:\n    db: myproj_gtm\n    role: myproj_gtm\n"
        "    password: keyed-on-the-project\n")
    monkeypatch.setenv("DK_SERVICES_DIR", str(services))
    for var in ("GTM_DB_PASSWORD", "DK_PG_PASSWORD"):
        monkeypatch.delenv(var, raising=False)

    pack = _make_pack(tmp_path, "gtm", nested=True)
    (tmp_path / ".dk").mkdir(exist_ok=True)
    (tmp_path / ".dk" / "config.yaml").write_text("name: myproj\npacks: [gtm]\n")
    # The pack is deliberately NOT named after the project — the real case.
    (pack / "config.yaml").write_text(
        "name: myproj-gtm\ndb:\n  engine: postgres\n  name: myproj_gtm\n  user: myproj_gtm\n"
        "  password_env: DK_PG_PASSWORD\n")
    monkeypatch.chdir(tmp_path)

    params = dbmod.Database(cfgmod.PackContext("gtm"))._pg_params()

    assert params["password"] == "keyed-on-the-project", (
        "the provisioned entry was not found — the reader keyed on the pack's display name "
        "while `dkify services provision` keyed on the project's")
