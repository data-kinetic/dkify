"""Tests for `dkify secrets` — the credential registry.

Three properties carry the feature, and each has a plausible wrong implementation:

1. **The manifest fails closed on a typo.** `packs/validate.py` exists because `require:`
   for `requires:` installed cleanly and dropped every declaration in it. A registry that
   silently ignores `secret:` misspelled would report a credential as safe to render.
2. **`sync` merges, it does not render.** A project's `.env.local` holds rows for packs the
   manifest may not cover; rebuilding the file from the store would delete them.
3. **Values are quoted.** A Coolify token is `id|token`, and an unquoted `|` makes
   `. ./.env.local` execute the second half of a live secret as a command. That happened.
"""

from __future__ import annotations

import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import secrets
from dkify.cli import app

runner = CliRunner()

MANIFEST = """\
schema: dk.secrets.v1
store:
  provider: doppler
  workspace: e1f9a4d5d5e4011fa6b3
  project: gladys
  config: prd
secrets:
  - name: PLANE_API_KEY
    secret: true
    consumers: [gladys]
    why: "workspace PAT"
  - name: CLERK_DOMAIN
    secret: false
    consumers: [gladys]
    why: "the tenant"
  - name: OPTIONAL_THING
    secret: true
    required: false
    consumers: []
    why: "not needed here"
"""


def _project(tmp_path: Path, manifest: str = MANIFEST, env_local: str = "") -> Path:
    (tmp_path / ".dk").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".dk" / "secrets.yaml").write_text(manifest)
    if env_local:
        (tmp_path / ".env.local").write_text(env_local)
    return tmp_path


# -- the manifest -------------------------------------------------------------------------


def test_a_valid_manifest_loads(tmp_path: Path) -> None:
    manifest = secrets.load(_project(tmp_path))
    assert [b.name for b in manifest.bindings] == [
        "PLANE_API_KEY", "CLERK_DOMAIN", "OPTIONAL_THING",
    ]
    assert manifest.by_name("CLERK_DOMAIN").secret is False
    assert manifest.by_name("OPTIONAL_THING").required is False
    assert manifest.store.project == "gladys"


def test_a_misspelled_key_is_refused_and_the_nearest_one_is_named(tmp_path: Path) -> None:
    """The whole value of validating a file this small is the message."""
    bad = MANIFEST.replace("    secret: false", "    secrets: false")
    with pytest.raises(secrets.SecretsError) as exc:
        secrets.load(_project(tmp_path, bad))
    assert "secrets" in str(exc.value)
    # The registry names the nearest key too (T026); only the quoting changed.
    assert "did you mean 'secret'" in str(exc.value)


def test_a_duplicate_name_is_refused(tmp_path: Path) -> None:
    """Two rows for one name is two answers to 'may this be rendered'."""
    dupe = MANIFEST + '  - name: PLANE_API_KEY\n    secret: false\n    why: ""\n'
    with pytest.raises(secrets.SecretsError, match="declared twice"):
        secrets.load(_project(tmp_path, dupe))


def test_a_lowercase_name_is_refused(tmp_path: Path) -> None:
    bad = MANIFEST.replace("- name: CLERK_DOMAIN", "- name: clerk_domain")
    with pytest.raises(secrets.SecretsError, match="UPPER_SNAKE"):
        secrets.load(_project(tmp_path, bad))


def test_a_wrong_schema_is_refused(tmp_path: Path) -> None:
    bad = MANIFEST.replace("dk.secrets.v1", "dk.secrets.v2")
    with pytest.raises(secrets.SecretsError, match="schema"):
        secrets.load(_project(tmp_path, bad))


def test_an_unknown_provider_is_refused(tmp_path: Path) -> None:
    bad = MANIFEST.replace("provider: doppler", "provider: vault")
    with pytest.raises(secrets.SecretsError, match="provider"):
        secrets.load(_project(tmp_path, bad))


def test_a_missing_manifest_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(secrets.SecretsError, match="secrets init"):
        secrets.load(tmp_path)


# -- provenance ---------------------------------------------------------------------------


def test_provenance_distinguishes_the_process_env_from_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The point of the whole module: `env_set`'s bool cannot tell these apart."""
    root = _project(tmp_path, env_local="PLANE_API_KEY=from-file\nCLERK_DOMAIN=x\n")
    monkeypatch.setenv("PLANE_API_KEY", "from-shell")
    monkeypatch.delenv("CLERK_DOMAIN", raising=False)
    monkeypatch.delenv("OPTIONAL_THING", raising=False)

    by_name = {r.name: r for r in secrets.resolve(secrets.load(root), root)}
    assert by_name["PLANE_API_KEY"].source == secrets.PROCESS_ENV
    assert by_name["CLERK_DOMAIN"].source == secrets.ENV_LOCAL
    assert by_name["OPTIONAL_THING"].source == secrets.MISSING


def test_in_the_store_but_not_bound_is_its_own_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`store` is not `missing`: one needs a sync, the other needs a credential."""
    root = _project(tmp_path)
    for name in ("PLANE_API_KEY", "CLERK_DOMAIN", "OPTIONAL_THING"):
        monkeypatch.delenv(name, raising=False)
    resolved = secrets.resolve(
        secrets.load(root), root, store_names=frozenset({"PLANE_API_KEY"})
    )
    by_name = {r.name: r for r in resolved}
    assert by_name["PLANE_API_KEY"].source == secrets.STORE
    assert by_name["PLANE_API_KEY"].bound is False
    assert by_name["CLERK_DOMAIN"].source == secrets.MISSING


def test_an_empty_value_counts_as_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`PLANE_API_KEY=` is somebody clearing a value, not setting one."""
    root = _project(tmp_path, env_local="PLANE_API_KEY=\n")
    monkeypatch.delenv("PLANE_API_KEY", raising=False)
    by_name = {r.name: r for r in secrets.resolve(secrets.load(root), root)}
    assert by_name["PLANE_API_KEY"].source == secrets.MISSING


def test_bound_but_undeclared_names_are_reported(tmp_path: Path) -> None:
    """The 21-row gap this feature was built for."""
    root = _project(tmp_path, env_local="PLANE_API_KEY=x\nSOMETHING_ELSE=y\n")
    assert secrets.load(root).undeclared == ("SOMETHING_ELSE",)


# -- writing ------------------------------------------------------------------------------


def test_sync_merges_and_never_drops_an_undeclared_row(tmp_path: Path) -> None:
    root = _project(tmp_path, env_local="KEEP_ME=untouched\nPLANE_API_KEY=old\n")
    added, updated = secrets.write_env_local(root, {"PLANE_API_KEY": "new", "CLERK_DOMAIN": "d"})

    text = (root / ".env.local").read_text()
    assert (added, updated) == (1, 1)
    assert "KEEP_ME=untouched" in text
    assert "PLANE_API_KEY='new'" in text
    assert "old" not in text


def test_a_value_containing_a_pipe_is_quoted(tmp_path: Path) -> None:
    """A Coolify token is `id|token`. Unquoted, sourcing the file runs half the secret."""
    root = _project(tmp_path)
    secrets.write_env_local(root, {"PLANE_API_KEY": "12|abc def"})
    assert "PLANE_API_KEY='12|abc def'" in (root / ".env.local").read_text()


@pytest.mark.parametrize("value", ['a"b', "a\\b", "a$b", "a`b", "a|b", "a b", "a#b", "a=b"])
def test_a_quoted_value_survives_a_round_trip(tmp_path: Path, value: str) -> None:
    """What is written must parse back to what went in, for every shell metacharacter."""
    from dkify.scaffold.env import read_env_local

    root = _project(tmp_path)
    secrets.write_env_local(root, {"PLANE_API_KEY": value})
    assert read_env_local(root)["PLANE_API_KEY"] == value


def test_the_written_file_is_not_group_or_world_readable(tmp_path: Path) -> None:
    root = _project(tmp_path)
    secrets.write_env_local(root, {"PLANE_API_KEY": "x"})
    mode = (root / ".env.local").stat().st_mode
    assert not mode & (stat.S_IRGRP | stat.S_IROTH)


def test_as_env_quotes_and_sorts(tmp_path: Path) -> None:
    out = secrets.as_env({"B": "two", "A": "one|two"})
    assert out == "A='one|two'\nB='two'\n"


def test_a_value_with_a_single_quote_is_refused_not_mangled(tmp_path: Path) -> None:
    """No encoding round-trips through a reader that strips one pair and unescapes nothing."""
    root = _project(tmp_path)
    with pytest.raises(secrets.SecretsError, match="single quote"):
        secrets.write_env_local(root, {"PLANE_API_KEY": "a'b"})


# -- the CLI ------------------------------------------------------------------------------


def test_status_names_every_declared_credential_and_no_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path, env_local="PLANE_API_KEY=supersecretvalue\n")
    monkeypatch.chdir(root)
    monkeypatch.setattr(secrets, "store_names", lambda store: frozenset())

    result = runner.invoke(app, ["secrets", "status"])
    assert result.exit_code == 0
    assert "PLANE_API_KEY" in result.output
    assert "CLERK_DOMAIN" in result.output
    assert "supersecretvalue" not in result.output


def test_check_fails_on_a_missing_required_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path)
    monkeypatch.chdir(root)
    for name in ("PLANE_API_KEY", "CLERK_DOMAIN", "OPTIONAL_THING"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(secrets, "store_names", lambda store: frozenset())

    result = runner.invoke(app, ["secrets", "check"])
    assert result.exit_code == 1
    assert "PLANE_API_KEY" in result.output
    # The optional row must not be what turned it red.
    assert "MISSING  OPTIONAL_THING" not in result.output


def test_check_passes_when_only_optional_rows_are_unbound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path, env_local="PLANE_API_KEY=x\nCLERK_DOMAIN=y\n")
    monkeypatch.chdir(root)
    monkeypatch.delenv("OPTIONAL_THING", raising=False)
    monkeypatch.setattr(secrets, "store_names", lambda store: frozenset())

    result = runner.invoke(app, ["secrets", "check"])
    assert result.exit_code == 0


def test_check_reports_the_legacy_workspace_without_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A debt to see, not a reason to stop a build."""
    root = _project(tmp_path, env_local="PLANE_API_KEY=x\nCLERK_DOMAIN=y\n")
    monkeypatch.chdir(root)
    monkeypatch.setattr(secrets, "store_names", lambda store: frozenset())

    result = runner.invoke(app, ["secrets", "check"])
    assert result.exit_code == 0
    assert "LEGACY STORE" in result.output


def test_check_flags_an_unqualified_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`dk-alchemy` exists in both Doppler workspaces — a bare project name is ambiguous."""
    manifest = MANIFEST.replace("  workspace: e1f9a4d5d5e4011fa6b3\n", "")
    root = _project(tmp_path, manifest, env_local="PLANE_API_KEY=x\nCLERK_DOMAIN=y\n")
    monkeypatch.chdir(root)
    monkeypatch.setattr(secrets, "store_names", lambda store: frozenset())

    result = runner.invoke(app, ["secrets", "check"])
    assert "UNQUALIFIED" in result.output


def test_a_store_outage_is_not_reported_as_a_missing_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sending somebody to rotate a key that was never gone is the failure to avoid."""
    root = _project(tmp_path, env_local="PLANE_API_KEY=x\nCLERK_DOMAIN=y\n")
    monkeypatch.chdir(root)

    def boom(store: secrets.Store) -> frozenset[str]:
        raise secrets.StoreUnavailable("the `doppler` CLI is not on PATH")

    monkeypatch.setattr(secrets, "store_names", boom)
    result = runner.invoke(app, ["secrets", "check"])
    assert result.exit_code == 0
    assert "MISSING" not in result.output


def test_init_seeds_from_what_is_already_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The undeclared rows are real credentials whatever the pack manifests say."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".env.local").write_text("UNDECLARED_TOKEN=x\nSOME_URL=y\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["secrets", "init", "--project", "p", "--config", "prd"])
    assert result.exit_code == 0

    manifest = secrets.load(tmp_path)
    names = {b.name for b in manifest.bindings}
    assert names == {"UNDECLARED_TOKEN", "SOME_URL"}
    # `_looks_secret` is wrong towards *more* secret: a `_URL` suffix is the recognised
    # non-secret shape, anything else defaults to sealed.
    assert manifest.by_name("UNDECLARED_TOKEN").secret is True
    assert manifest.by_name("SOME_URL").secret is False


def test_init_refuses_to_clobber_without_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path)
    monkeypatch.chdir(root)
    result = runner.invoke(app, ["secrets", "init"])
    assert result.exit_code == 1
    assert "--force" in result.output


# -- targets ------------------------------------------------------------------------------

DEPLOY_ONLY = MANIFEST + """\
  - name: DEPLOY_ONLY_DSN
    secret: true
    targets: [deploy]
    consumers: [gladys]
    why: "names a compose service that resolves nowhere else"
"""


def test_a_deploy_only_row_is_skipped_for_env_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The concrete hazard: the deployed DATABASE_URL is `postgresql://…@gladys-db:5432/…`.

    That host resolves on the compose network and nowhere else, so syncing it onto a
    laptop points the local surface at a database that is not there — and gladys prefers
    Postgres the moment DATABASE_URL is bound.
    """
    root = _project(tmp_path, DEPLOY_ONLY)
    monkeypatch.chdir(root)
    monkeypatch.setattr(
        secrets, "store_names", lambda store: frozenset({"PLANE_API_KEY", "DEPLOY_ONLY_DSN"})
    )
    captured: dict[str, dict[str, str]] = {}
    monkeypatch.setattr(
        secrets, "render", lambda store, names: captured.setdefault("n", {n: "v" for n in names})
    )

    result = runner.invoke(app, ["secrets", "sync"])
    assert result.exit_code == 0
    assert "DEPLOY_ONLY_DSN" not in captured["n"]
    assert "PLANE_API_KEY" in captured["n"]


def test_a_deploy_only_row_is_rendered_for_a_deploy_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path, DEPLOY_ONLY)
    monkeypatch.chdir(root)
    monkeypatch.setattr(
        secrets, "store_names", lambda store: frozenset({"PLANE_API_KEY", "DEPLOY_ONLY_DSN"})
    )
    monkeypatch.setattr(secrets, "render", lambda store, names: {n: "v" for n in names})

    result = runner.invoke(app, ["secrets", "sync", "--format", "env"])
    assert result.exit_code == 0
    assert "DEPLOY_ONLY_DSN='v'" in result.output


def test_a_row_targeting_nothing_is_refused(tmp_path: Path) -> None:
    """A credential bound nowhere is a row nothing can act on."""
    bad = MANIFEST + '  - name: NOWHERE\n    secret: true\n    targets: []\n    why: ""\n'
    with pytest.raises(secrets.SecretsError, match="targets is empty"):
        secrets.load(_project(tmp_path, bad))


def test_an_unknown_target_is_refused(tmp_path: Path) -> None:
    bad = MANIFEST + '  - name: ODD\n    secret: true\n    targets: [staging]\n    why: ""\n'
    # Stronger than the old "targets must be": the message now names the row,
    # the element and the valid set (T026).
    with pytest.raises(secrets.SecretsError, match=r"secrets\[3\]\.targets\[0\]"):
        secrets.load(_project(tmp_path, bad))


def test_targets_defaults_to_both(tmp_path: Path) -> None:
    """Most rows are both, so the common case needs no field."""
    binding = secrets.load(_project(tmp_path)).by_name("PLANE_API_KEY")
    assert binding.targets == (secrets.DEPLOY, secrets.LOCAL)
