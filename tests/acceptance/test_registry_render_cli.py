"""`dkify registry render`: its flags and refusals, and the tree it writes, in a real project.

The command is proven black-box: the verb and its flags, the six `[registry]` keys, the three
preconditions, then a full render of two tenants — written, checked, reversed when a request is
removed, and every document read back as YAML (SC-001, SC-002, FR-013, FR-019, FR-020). The
tenant's store is a reference and never a value, and a Doppler project two rows share is refused
before a byte is written (FR-001, FR-004).
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

DEFAULTS = {
    "tenants": "registry/tenants.yaml",
    "cache": ".dk/cache/declarations",
    "extensions": "registry/extensions.yaml",
    "out": "infra/generated/tenants",
    "clusters": "infra/platform/cnpg/roles",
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


HUB = Path(__file__).resolve().parents[5]
FIX = Path(__file__).resolve().parents[1] / "unit" / "fixtures" / "registry"
RELEASE = "platform-v1.0.0"
PLATFORM = b'{"channels": {}}\n'
ORDER = ("secret-store.yaml", "namespace.yaml", "appproject.yaml", "certificate.yaml",
         "route.yaml", "object-store.yaml", "database.yaml", "database-secrets.yaml")
HOST_REQUEST = '[[requests]]\nkind = "host"\nname = "board"\nreason = "the operations board"\n\n'


def renderable(dk, make_repo) -> Path:
    """A renderable project: the fixture rows and declarations, under a verified release."""
    platform_schema = HUB / ".dk" / "platform" / "dkav3.app.v1.schema.json"
    tenants_schema = HUB / "registry" / "tenants.schema.json"
    if not platform_schema.is_file() or not tenants_schema.is_file():
        pytest.skip("monorepo-only: requires .dk/platform and registry/tenants.schema.json from the dk monorepo")
    repo = make_repo("empty")
    dk.init(repo)
    schema_bytes = platform_schema.read_bytes()
    sums = "".join([
        f"{hashlib.sha256(PLATFORM).hexdigest()}  platform.json\n",
        f"{hashlib.sha256(schema_bytes).hexdigest()}  dkav3.app.v1.schema.json\n",
    ])
    platform_sha, schema_sha = (line.split()[0] for line in sums.splitlines())
    (repo / "registry").mkdir()
    shutil.copy(tenants_schema, repo / "registry" / "tenants.schema.json")
    shutil.copy(FIX / "tenants.yaml", repo / "registry" / "tenants.yaml")
    for tenant in ("ops", "bl"):
        cached = (repo / ".dk" / "cache" / "declarations"
                  / f"data-kinetic/{tenant}@main" / ".dk" / "app.toml")
        cached.parent.mkdir(parents=True, exist_ok=True)
        text = (FIX / "apps" / tenant / "app.toml").read_text(encoding="utf-8")
        cached.write_text(text.replace("a" * 64, platform_sha).replace("b" * 64, schema_sha),
                          encoding="utf-8")
    platform = repo / ".dk" / "platform"
    platform.mkdir(parents=True)
    (platform / "RELEASE").write_text(RELEASE + "\n", encoding="utf-8")
    (platform / "platform.json").write_bytes(PLATFORM)
    (platform / "dkav3.app.v1.schema.json").write_bytes(schema_bytes)
    (platform / "SHA256SUMS").write_text(sums, encoding="utf-8")
    (repo / "registry" / "extensions.yaml").write_text(
        "active: ghcr.io/data-kinetic/cnpg-postgres:18.6-pgcron@sha256:" + "c" * 64 + "\n"
        "images:\n"
        "  - image: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie@sha256:" + "d" * 64 + "\n"
        "    provides: [pg_stat_statements]\n"
        "  - image: ghcr.io/data-kinetic/cnpg-postgres:18.6-pgcron@sha256:" + "c" * 64 + "\n"
        "    base: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie@sha256:" + "d" * 64 + "\n"
        "    provides: [pg_stat_statements, pg_cron]\n",
        encoding="utf-8")
    return repo


def snapshot(repo: Path) -> dict[str, bytes]:
    return {str(path.relative_to(repo)): path.read_bytes()
            for path in (repo / "infra").rglob("*.yaml")}


def test_the_command_writes_a_tree_that_check_calls_current(dk, make_repo):
    repo = renderable(dk, make_repo)
    result = dk.ok("--json", "registry", "render", cwd=repo).result()
    assert result["render"]["files"] == 20, result  # nine per tenant, plus the two aggregates
    tree = snapshot(repo)
    assert len(tree) == 20
    assert dk.ok("registry", "render", "--check", cwd=repo).returncode == 0
    dk.ok("registry", "render", cwd=repo)
    assert snapshot(repo) == tree  # a second write changes no byte


NETWORK_REQUEST = ('[[requests]]\nkind = "network"\nname = "plane"\n'
                   'reason = "issue mirror sync"\n\n')


def test_an_unproduced_kind_warns_and_the_render_proceeds(dk, make_repo):
    """FR-016, FR-014: a valid kind this renderer builds nothing for is named, and the pass completes."""
    repo = renderable(dk, make_repo)
    declaration = (repo / ".dk" / "cache" / "declarations"
                   / "data-kinetic/bl@main" / ".dk" / "app.toml")
    declaration.write_text(declaration.read_text(encoding="utf-8") + NETWORK_REQUEST,
                           encoding="utf-8")
    written = dk.ok("--json", "registry", "render", cwd=repo)
    warnings = [event for event in written.events() if event.get("event") == "warning"]
    assert [(w["rule"], w["pointer"]) for w in warnings] == [("request.kind", "/requests/2/kind")]
    assert "'network'" in warnings[0]["message"] and "host and bucket" in warnings[0]["message"]
    assert warnings[0]["message"].startswith("bl ")
    assert [(w["tenant"], w["rule"], w["pointer"], w["level"])
            for w in written.result()["warnings"]] == [("bl", "request.kind", "/requests/2/kind", "warn")]
    assert written.result()["warnings"][0]["message"] == (
        "no object is rendered for a 'network' request: this renderer produces host and bucket "
        "requests, so this one is inert here")
    assert warnings[0]["message"].endswith(written.result()["warnings"][0]["message"])
    # one pass rendered every row, and the ignored kind is a warning, not drift
    assert sorted(path.name for path in (repo / "infra/generated/tenants").iterdir()) == ["bl", "ops"]
    assert dk.ok("registry", "render", "--check", cwd=repo).returncode == 0


def test_an_invalid_row_names_the_row_and_the_field_and_leaves_the_tree_alone(dk, make_repo):
    """FR-010, SC-005: the row is refused by name, and the tree a valid pass wrote is untouched."""
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)  # the control: the same project, with the rows valid
    before = snapshot(repo)
    shutil.copy(FIX / "bad" / "tenants.yaml", repo / "registry" / "tenants.yaml")
    refused = dk("--json", "registry", "render", cwd=repo)
    assert refused.returncode == 1
    findings = [event for event in refused.events() if event.get("event") == "registry.finding"]
    assert [(f["tenant"], f["rule"], f["pointer"]) for f in findings] == [
        ("bl", "registry.zone", "/tenants/1/zone"),
        ("ops", "registry.namespace", "/tenants/0/namespace"),
    ]
    assert findings[0]["message"].endswith("/tenants/1/zone: is not allowed here")
    assert findings[1]["message"].startswith("ops registry.namespace /tenants/0/namespace: ")
    assert "does not match the allowed form" in findings[1]["message"]
    assert snapshot(repo) == before  # nothing written, and nothing of the valid pass removed
    assert dk("registry", "render", "--check", cwd=repo).returncode == 1


def test_an_invalid_declaration_names_the_rule_and_leaves_the_tree_alone(dk, make_repo):
    """FR-011, SC-005: a declaration the render refuses names its rule and its pointer, and writes nothing."""
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)
    before = snapshot(repo)
    sums = (repo / ".dk" / "platform" / "SHA256SUMS").read_text(encoding="utf-8")
    platform_sha, schema_sha = (line.split()[0] for line in sums.splitlines())
    cached = (repo / ".dk" / "cache" / "declarations" / "data-kinetic/ops@main" / ".dk" / "app.toml")
    cached.write_text((FIX / "bad" / "app.toml").read_text(encoding="utf-8")
                      .replace("a" * 64, platform_sha).replace("b" * 64, schema_sha),
                      encoding="utf-8")
    refused = dk("--json", "registry", "render", cwd=repo)
    assert refused.returncode == 1
    findings = [event for event in refused.events() if event.get("event") == "registry.finding"]
    assert [(f["tenant"], f["rule"], f["pointer"]) for f in findings] == [
        ("ops", "database.identifiers", "/database/needs/0/role_identifiers"),
        ("ops", "database.needs", "/database/needs"),
    ]
    assert "one identifier" in findings[0]["message"] and "one database per tenant" in findings[1]["message"]
    assert snapshot(repo) == before


def test_removing_a_host_request_reverses_the_tree(dk, make_repo):
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)
    before = snapshot(repo)
    declaration = (repo / ".dk" / "cache" / "declarations"
                   / "data-kinetic/ops@main" / ".dk" / "app.toml")
    declared = declaration.read_text(encoding="utf-8")
    declaration.write_text(declared.replace(HOST_REQUEST, "", 1), encoding="utf-8")
    drift = dk("registry", "render", "--check", cwd=repo)
    assert drift.returncode == 1
    assert "certificate.yaml" in drift.stdout
    dk.ok("registry", "render", cwd=repo)
    assert not (repo / "infra/generated/tenants/ops/certificate.yaml").exists()
    assert not (repo / "infra/generated/tenants/ops/route.yaml").exists()
    declaration.write_text(declared, encoding="utf-8")
    dk.ok("registry", "render", cwd=repo)
    assert snapshot(repo) == before


def test_every_rendered_document_parses_and_the_kustomization_lists_it(dk, make_repo):
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)
    for tenant_dir in sorted((repo / "infra/generated/tenants").iterdir()):
        names = sorted(path.name for path in tenant_dir.glob("*.yaml"))
        documents = [doc
                     for path in tenant_dir.glob("*.yaml")
                     for doc in yaml.safe_load_all(path.read_text(encoding="utf-8"))]
        assert all(isinstance(doc, dict) and doc.get("apiVersion") for doc in documents), tenant_dir
        text = (tenant_dir / "kustomization.yaml").read_text(encoding="utf-8")
        kustomization = yaml.safe_load(text)
        assert kustomization["resources"] == [name for name in ORDER if name in names]
    grants = yaml.safe_load((repo / "infra/garage/grants.yaml").read_text(encoding="utf-8"))
    assert [grant["key_ref"] for grant in grants["grants"]] == ["bl-weights", "ops-evidence"]


def test_kustomize_build_accepts_each_tenant_tree(dk, make_repo):
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)
    kustomize = shutil.which("kustomize")
    for tenant_dir in sorted((repo / "infra/generated/tenants").iterdir()):
        if kustomize:
            built = subprocess.run([kustomize, "build", str(tenant_dir)],
                                   capture_output=True, text=True)
            assert built.returncode == 0, built.stderr
        else:  # no kustomize here: the resource list is the structural half of FR-019
            kustomization = yaml.safe_load(
                (tenant_dir / "kustomization.yaml").read_text(encoding="utf-8"))
            assert kustomization["resources"], tenant_dir


def test_without_the_cached_declaration_the_render_names_the_fetch_command(dk, make_repo):
    repo = renderable(dk, make_repo)
    shutil.rmtree(repo / ".dk" / "cache")
    res = dk("registry", "render", cwd=repo)
    assert res.returncode == 2
    assert "dkify registry fetch --only ops" in res.stdout
    assert not (repo / "infra").exists()


def test_an_extension_the_image_lacks_is_refused_and_nothing_is_written(dk, make_repo):
    repo = renderable(dk, make_repo)
    allowlist = repo / "registry" / "extensions.yaml"
    allowlist.write_text(allowlist.read_text(encoding="utf-8").replace(
        "active: ghcr.io/data-kinetic/cnpg-postgres:18.6-pgcron@sha256:" + "c" * 64,
        "active: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie@sha256:" + "d" * 64),
        encoding="utf-8")
    res = dk("registry", "render", cwd=repo)
    assert res.returncode == 1
    assert "pg_cron" in res.stdout and "/database/needs/0/extensions/0" in res.stdout
    assert not (repo / "infra").exists()


def test_a_shared_doppler_project_is_refused_and_nothing_is_written(dk, make_repo):
    """FR-001: one project-scoped token per tenant, so two rows naming one project stop the render."""
    repo = renderable(dk, make_repo)
    shutil.copy(FIX / "dup" / "tenants.yaml", repo / "registry" / "tenants.yaml")
    res = dk("registry", "render", cwd=repo)
    assert res.returncode == 1
    assert "'dk-ops'" in res.stdout and "'ops'" in res.stdout  # it names both rows
    assert not (repo / "infra").exists()  # and writes nothing


def test_the_store_is_a_reference_and_never_a_value(dk, make_repo):
    """FR-004: the tenant's own store is the row's project and config, auth by name and key."""
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)
    store = yaml.safe_load(
        (repo / "infra/generated/tenants/ops/secret-store.yaml").read_text(encoding="utf-8"))
    assert (store["kind"], store["metadata"]) == (
        "SecretStore", {"name": "doppler-ops", "namespace": "dk-ops"})
    provider = store["spec"]["provider"]["doppler"]
    assert (provider["project"], provider["config"]) == ("dk-ops", "prd")
    token = provider["auth"]["secretRef"]["dopplerToken"]
    assert token == {"name": "ops-doppler-token", "namespace": "dk-ops", "key": "token"}


LITERAL_CREDENTIALS = {"password", "passwd", "token", "api_key", "apikey", "private_key",
                       "access_key_id", "secret_access_key"}


def literal_credentials(node: object, at: str = "") -> list[str]:
    """Every path where a credential-named key holds a literal instead of a name or a template reference."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{at}/{key}"
            if isinstance(value, str) and key.lower() in LITERAL_CREDENTIALS and not value.startswith("{{"):
                found.append(path)
            found += literal_credentials(value, path)
    elif isinstance(node, list):
        for index, child in enumerate(node):
            found += literal_credentials(child, f"{at}/{index}")
    return found


def test_no_rendered_file_in_a_fresh_tree_holds_a_credential_value(dk, make_repo):
    """SC-007/FR-005: every credential a render writes is a name, a reference, or a Secret that holds one."""
    repo = renderable(dk, make_repo)
    dk.ok("registry", "render", cwd=repo)
    written = sorted((repo / "infra").rglob("*.yaml"))
    assert len(written) == 20, [str(path.relative_to(repo)) for path in written]
    for path in written:
        for document in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            found = literal_credentials(document)
            assert not found, f"{path.relative_to(repo)}: {found}"
    # the control, at the same version: the same walk finds a value where one is, and passes a reference
    assert literal_credentials({"spec": {"template": {"data": {"password": "hunter2"}}}}) == [
        "/spec/template/data/password"]
    assert literal_credentials({"password": "{{ .password }}", "secretKey": "password"}) == []
    # and the store's grant carries the bucket's key *name*, which holds no key material
    grants = yaml.safe_load((repo / "infra/garage/grants.yaml").read_text(encoding="utf-8"))
    assert grants == {"grants": [{"tenant": "bl", "bucket": "weights", "key_ref": "bl-weights"},
                                 {"tenant": "ops", "bucket": "evidence", "key_ref": "ops-evidence"}]}
