"""The tenant renderer: rows and declarations in, YAML out, refusals before a byte is written."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
import yaml
from dkify import app, config, paths, tenants

FIX = Path(__file__).resolve().parent / "fixtures" / "registry"
REPO = Path(__file__).resolve().parents[5]
RELEASE = "platform-v1.0.0"
PLATFORM = b'{"channels": {}}\n'
SCHEMA_BYTES = (paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE).read_bytes()
SUMS = "".join([
    f"{hashlib.sha256(PLATFORM).hexdigest()}  platform.json\n",
    f"{hashlib.sha256(SCHEMA_BYTES).hexdigest()}  dkav3.app.v1.schema.json\n",
])
PLATFORM_SHA, SCHEMA_SHA = (line.split()[0] for line in SUMS.splitlines())
INDEX = {RELEASE: {"SHA256SUMS": SUMS, "mismatched": []}}


def project(tmp_path: Path, *, registry: str = "tenants.yaml",
            apps: tuple[str, ...] = ("ops", "bl")) -> Path:
    """A temp project holding the copied schema, one tenants file and the given declarations."""
    schema_src = REPO / "registry" / "tenants.schema.json"
    if not schema_src.is_file():
        pytest.skip("monorepo-only: requires registry/tenants.schema.json from the dk monorepo")
    root = tmp_path / "project"
    (root / "registry" / "apps").mkdir(parents=True)
    shutil.copy(schema_src,
                root / "registry" / "tenants.schema.json")
    shutil.copy(FIX / registry, root / "registry" / "tenants.yaml")
    for name in apps:
        place = (root / ".dk" / "cache" / "declarations"
                 / f"data-kinetic/{name}@main" / ".dk" / "app.toml")
        place.parent.mkdir(parents=True, exist_ok=True)
        text = (FIX / "apps" / name / "app.toml").read_text(encoding="utf-8")
        place.write_text(text.replace("a" * 64, PLATFORM_SHA).replace("b" * 64, SCHEMA_SHA),
                         encoding="utf-8")
    platform = root / ".dk" / "platform"
    platform.mkdir(parents=True)
    (platform / "RELEASE").write_text(RELEASE + "\n", encoding="utf-8")
    (platform / "platform.json").write_bytes(PLATFORM)
    (platform / app.SCHEMA_FILE).write_bytes(SCHEMA_BYTES)
    (platform / "SHA256SUMS").write_text(SUMS, encoding="utf-8")
    (root / "registry" / "extensions.yaml").write_text(
        "active: ghcr.io/data-kinetic/cnpg-postgres:18.6-pgcron@sha256:" + "c" * 64 + "\n"
        "images:\n"
        "  - image: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie@sha256:" + "d" * 64 + "\n"
        "    provides: [pg_stat_statements]\n"
        "  - image: ghcr.io/data-kinetic/cnpg-postgres:18.6-pgcron@sha256:" + "c" * 64 + "\n"
        "    base: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie@sha256:" + "d" * 64 + "\n"
        "    provides: [pg_stat_statements, pg_cron]\n",
        encoding="utf-8")
    return root


def settings(root: Path) -> dict:
    return config.load(root)[0]


def cached(root: Path, tenant: str = "ops") -> Path:
    """The row's declaration where the render reads it: `<cache>/<repo>@<ref>/<path>`."""
    return (root / ".dk" / "cache" / "declarations"
            / f"data-kinetic/{tenant}@main" / ".dk" / "app.toml")


def test_two_valid_rows_load_with_their_placement(tmp_path):
    root = project(tmp_path)
    loaded, findings = tenants.rows(root, settings(root))
    assert not findings
    assert [row.id for row in loaded] == ["ops", "bl"]
    assert loaded[0].namespace == "dk-ops"
    assert loaded[0].cluster == "dk-platform/shared"


def test_an_invalid_row_names_the_row_and_the_field(tmp_path):
    root = project(tmp_path, registry="bad/tenants.yaml")
    loaded, findings = tenants.rows(root, settings(root))
    assert not loaded
    assert {f.pointer for f in findings} == {"/tenants/0/namespace", "/tenants/1/zone"}
    assert {f.rule for f in findings} == {"registry.namespace", "registry.zone"}
    assert all(f.level == "error" for f in findings)


def test_two_rows_cannot_share_an_id_or_a_namespace(tmp_path):
    root = project(tmp_path)
    row = ("  - {{id: {0}, repo: data-kinetic/{1}, doppler_project: dk-{1}, namespace: {2}, "
           "target: hub, verdict_policy: production}}\n")
    (root / "registry" / "tenants.yaml").write_text(
        "tenants:\n" + row.format("ops", "ops", "dk-ops") + row.format("ops", "bl", "dk-ops"),
        encoding="utf-8",
    )
    _, findings = tenants.rows(root, settings(root))
    assert {f.rule for f in findings} == {"registry.id", "registry.namespace"}
    assert any("'ops'" in f.message for f in findings)
    assert any("'dk-ops'" in f.message for f in findings)


def loaded(root: Path) -> tuple[dict, dict]:
    cfg = settings(root)
    tenant_rows, findings = tenants.rows(root, cfg)
    assert not findings, findings
    return cfg, tenant_rows


def test_declarations_are_validated_by_the_app_contract(tmp_path):
    root = project(tmp_path)
    cfg, tenant_rows = loaded(root)
    decls, findings = tenants.declarations(root, cfg, tenant_rows, INDEX)
    assert not findings
    assert decls["ops"]["requests"][0] == {
        "kind": "host", "name": "board", "reason": "the operations board",
    }
    assert decls["ops"]["database"]["needs"][0]["role_identifiers"] == {
        "owner": "ops_migrator", "runtime": "ops_runtime",
    }


def test_a_declaration_that_names_a_cluster_is_refused(tmp_path):
    root = project(tmp_path)
    path = cached(root)
    path.write_text(path.read_text(encoding="utf-8").replace(
        'name = "ops"\n', 'name = "ops"\ncluster = "dk-platform/shared"\n', 1), encoding="utf-8")
    cfg, tenant_rows = loaded(root)
    _, findings = tenants.declarations(root, cfg, tenant_rows, INDEX)
    assert [(f.rule, f.pointer) for f in findings] == [("declaration.schema", "/cluster")]
    assert findings[0].tenant == "ops"


def test_a_declaration_named_after_another_tenant_is_refused(tmp_path):
    root = project(tmp_path)
    path = cached(root)
    path.write_text(path.read_text(encoding="utf-8").replace('name = "ops"', 'name = "bl"', 1),
                    encoding="utf-8")
    cfg, tenant_rows = loaded(root)
    _, findings = tenants.declarations(root, cfg, tenant_rows, INDEX)
    assert [f.rule for f in findings] == ["declaration.name"]
    assert "'bl'" in findings[0].message and "'ops'" in findings[0].message


def test_a_declaration_pinned_to_another_release_is_refused(tmp_path):
    root = project(tmp_path)
    path = cached(root)
    path.write_text(path.read_text(encoding="utf-8").replace(RELEASE, "platform-v9.9.9"),
                    encoding="utf-8")
    cfg, tenant_rows = loaded(root)
    _, findings = tenants.declarations(root, cfg, tenant_rows, INDEX)
    assert [(f.rule, f.pointer) for f in findings] == [
        ("declaration.pin-published", "/platform/tag"),
    ]


def test_a_row_without_a_declaration_stops_the_render(tmp_path):
    root = project(tmp_path, apps=("ops",))
    cfg, tenant_rows = loaded(root)
    with pytest.raises(tenants.Precondition, match=r"cache/declarations/data-kinetic/bl@main"):
        tenants.declarations(root, cfg, tenant_rows, INDEX)


def test_the_writer_is_byte_stable_and_leaves_no_drift(tmp_path):
    built = tenants.Plan(
        files={
            "infra/generated/tenants/ops/a.yaml": b"one\n",
            "infra/generated/tenants/ops/b.yaml": b"two\n",
        },
        dirs=["infra/generated/tenants/ops"],
    )
    written, removed = tenants.write(tmp_path, built.files, built.dirs)
    assert written == sorted(built.files) and removed == []
    assert tenants.compare(tmp_path, built) == []
    tenants.write(tmp_path, built.files, built.dirs)  # a second write changes nothing
    assert (tmp_path / "infra/generated/tenants/ops/a.yaml").read_bytes() == b"one\n"


def test_check_reports_drift_and_a_stray_file_and_writes_nothing(tmp_path):
    built = tenants.Plan(files={"infra/generated/tenants/ops/a.yaml": b"one\n"},
                         dirs=["infra/generated/tenants/ops"])
    tenants.write(tmp_path, built.files, built.dirs)
    edited = tmp_path / "infra/generated/tenants/ops/a.yaml"
    edited.write_bytes(b"hand edit\n")
    (tmp_path / "infra/generated/tenants/ops/stray.yaml").write_bytes(b"x\n")
    drift = tenants.compare(tmp_path, built)
    assert {f.pointer for f in drift} == {
        "infra/generated/tenants/ops/a.yaml",
        "infra/generated/tenants/ops/stray.yaml",
    }
    assert all(f.rule == "render.drift" for f in drift)
    assert edited.read_bytes() == b"hand edit\n"


def test_a_finding_stops_the_render_before_a_byte_is_written(tmp_path):
    root = project(tmp_path, registry="bad/tenants.yaml")
    assert tenants.render(root, settings(root), check=False, only=None) == 1
    assert not (root / "infra").exists()


def test_only_an_unknown_row_is_refused(tmp_path):
    root = project(tmp_path)
    with pytest.raises(tenants.Precondition, match="--only nope"):
        tenants.plan(root, settings(root), only="nope")


def test_a_row_renders_its_namespace_and_appproject(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings
    assert built.dirs == ["infra/generated/tenants/ops", "infra/generated/tenants/bl"]
    rendered = {name.rsplit("/", 1)[-1]: value
                for name, value in built.files.items() if "/ops/" in name}
    assert rendered["namespace.yaml"].startswith(
        b"# Generated by dkify registry render; do not edit.\n"
        b"# Rows: tenant ops (registry/tenants.yaml) + data-kinetic/ops@main\n")
    docs = {name: next(iter(yaml.safe_load_all(value))) for name, value in rendered.items()}
    assert docs["namespace.yaml"]["metadata"]["name"] == "dk-ops"
    assert docs["namespace.yaml"]["metadata"]["labels"]["dk/tenant"] == "ops"
    spec = docs["appproject.yaml"]["spec"]
    assert docs["appproject.yaml"]["metadata"]["name"] == "dk-ops"
    assert spec["sourceRepos"] == ["data-kinetic/ops"]
    destinations = {(d["server"], d["namespace"]) for d in spec["destinations"]}
    assert destinations == {("https://kubernetes.default.svc", "dk-ops")}
    assert ("https://kubernetes.default.svc", "dk-platform") not in destinations
    assert docs["kustomization.yaml"]["resources"] == [
        "secret-store.yaml", "namespace.yaml", "appproject.yaml", "certificate.yaml", "route.yaml",
        "object-store.yaml", "database.yaml", "database-secrets.yaml",
    ]


def test_each_host_request_renders_one_route_and_the_certificate_follows_the_set(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings
    routes = list(yaml.safe_load_all(built.files["infra/generated/tenants/ops/route.yaml"]))
    assert [route["metadata"]["name"] for route in routes] == ["board"]
    spec = routes[0]["spec"]
    assert spec["routes"][0]["match"] == "Host(`board.ops.datakinetic.com`)"
    assert spec["routes"][0]["services"] == [{"name": "board", "port": 80}]
    assert spec["tls"]["secretName"] == "ops-wildcard-tls"
    certificate = yaml.safe_load(built.files["infra/generated/tenants/ops/certificate.yaml"])
    assert certificate["metadata"]["name"] == "ops-wildcard"
    assert certificate["spec"]["dnsNames"] == ["*.ops.datakinetic.com", "ops.datakinetic.com"]
    assert certificate["spec"]["secretName"] == "ops-wildcard-tls"
    # FR-009: the issuer name is the one the hub's tree declares, never the edge's `letsencrypt-prod`; a render that
    # names an issuer no cluster has produces a Certificate that silently never issues.
    assert certificate["spec"]["issuerRef"] == {"name": "letsencrypt-dns01", "kind": "ClusterIssuer"}


def test_a_tenant_without_a_host_request_has_no_certificate(tmp_path):
    root = project(tmp_path)
    path = cached(root, "bl")
    path.write_text(path.read_text(encoding="utf-8").replace(
        '[[requests]]\nkind = "host"\nname = "app"\nreason = "the tenant\'s own app"\n\n', "", 1),
        encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert not built.findings
    bl = [name for name in built.files if "/bl/" in name]
    assert not [name for name in bl if name.endswith(("certificate.yaml", "route.yaml"))]
    assert "infra/generated/tenants/ops/certificate.yaml" in built.files


def test_a_repeated_host_name_is_refused_at_its_pointer(tmp_path):
    root = project(tmp_path)
    path = cached(root)
    path.write_text(path.read_text(encoding="utf-8") + (
        '\n[[requests]]\nkind = "host"\nname = "board"\n'
        'reason = "a second board"\n'), encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert [(f.rule, f.pointer) for f in built.findings] == [("request.name", "/requests/2/name")]
    assert not built.files


def test_a_bucket_renders_a_grant_and_secret_names_and_no_value(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings
    docs = list(yaml.safe_load_all(built.files["infra/generated/tenants/ops/object-store.yaml"]))
    assert [doc["metadata"]["name"] for doc in docs] == ["evidence-s3"]
    spec = docs[0]["spec"]
    assert spec["secretStoreRef"] == {"name": "doppler-ops", "kind": "SecretStore"}
    assert spec["target"]["template"]["type"] == "Opaque"
    assert {entry["secretKey"]: entry["remoteRef"]["key"] for entry in spec["data"]} == {
        "access_key_id": "S3_OPS_EVIDENCE_ACCESS_KEY_ID",
        "secret_access_key": "S3_OPS_EVIDENCE_SECRET_ACCESS_KEY",
    }
    grants = yaml.safe_load(built.files["infra/garage/grants.yaml"])
    assert grants["grants"] == [
        {"tenant": "bl", "bucket": "weights", "key_ref": "bl-weights"},
        {"tenant": "ops", "bucket": "evidence", "key_ref": "ops-evidence"},
    ]
    rendered = b"".join(built.files.values())
    assert b"SECRET_ACCESS_KEY" in rendered  # the name travels
    assert b"S3_OPS_EVIDENCE_SECRET_ACCESS_KEY=" not in rendered  # a value never does


def test_one_tenant_only_skips_the_aggregated_grants(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root), only="ops")
    assert "infra/garage/grants.yaml" not in built.files
    assert set(built.dirs) == {"infra/generated/tenants/ops"}


FORBIDDEN = {"subprocess", "socket", "http", "urllib", "ssl", "requests", "httpx", "telnetlib"}


def test_no_render_module_imports_a_process_or_network_library():
    """FR-020: the renderer writes and reads files — never a child process, never a socket."""
    import ast

    src = paths.PACKAGE_SHARE.parent
    for name in ("registry", "tenants", "tenant_net", "tenant_store", "tenant_db", "tenant_secrets"):
        tree = ast.parse((src / f"{name}.py").read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not imported & FORBIDDEN, (name, imported & FORBIDDEN)


def test_a_request_removed_from_the_declaration_takes_its_objects_with_it(tmp_path):
    root = project(tmp_path)
    declared = (cached(root)).read_text(encoding="utf-8")
    first, _ = tenants.plan_and_write(root, settings(root))
    assert "infra/generated/tenants/ops/certificate.yaml" in first

    (cached(root)).write_text(
        declared.replace('[[requests]]\nkind = "host"\nname = "board"\n'
                         'reason = "the operations board"\n\n', "", 1), encoding="utf-8")
    written, removed = tenants.plan_and_write(root, settings(root))
    assert "infra/generated/tenants/ops/certificate.yaml" in removed
    assert "infra/generated/tenants/ops/certificate.yaml" not in written
    assert not (root / "infra/generated/tenants/ops/certificate.yaml").exists()

    (cached(root)).write_text(declared, encoding="utf-8")
    again, _ = tenants.plan_and_write(root, settings(root))
    assert again.keys() == first.keys()


def test_an_extension_the_active_image_lacks_is_refused_by_name_and_pointer(tmp_path):
    root = project(tmp_path)
    allowlist = root / "registry" / "extensions.yaml"
    allowlist.write_text(allowlist.read_text(encoding="utf-8").replace(
        "active: ghcr.io/data-kinetic/cnpg-postgres:18.6-pgcron@sha256:" + "c" * 64,
        "active: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie@sha256:" + "d" * 64),
        encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert [(f.rule, f.pointer, f.tenant) for f in built.findings] == [
        ("database.extension", "/database/needs/0/extensions/0", "ops"),
    ]
    assert "pg_cron" in built.findings[0].message
    assert not built.files


def test_an_extension_the_active_image_provides_renders(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings, built.findings


def test_a_need_renders_the_database_its_owner_and_its_extensions(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings
    doc = yaml.safe_load(built.files["infra/generated/tenants/ops/database.yaml"])
    assert doc["metadata"]["name"] == "ops-ops"
    assert doc["metadata"]["namespace"] == "dk-platform"
    spec = doc["spec"]
    assert spec["cluster"] == {"name": "shared"}
    assert spec["name"] == "ops"
    assert spec["owner"] == "ops_migrator"
    assert spec["databaseReclaimPolicy"] == "retain"
    assert spec["extensions"] == [{"name": "pg_cron", "ensure": "present"}]
    other = yaml.safe_load(built.files["infra/generated/tenants/bl/database.yaml"])
    assert other["spec"]["owner"] == "bl_migrator" and other["metadata"]["name"] == "bl-bl"


def test_placement_is_the_platforms_config_not_the_row(tmp_path):
    root = project(tmp_path)
    (root / ".dk").mkdir(exist_ok=True)
    (root / ".dk" / "config.toml").write_text('[registry]\ncluster = "dk-platform/other"\n',
                                              encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert not built.findings, built.findings
    doc = yaml.safe_load(built.files["infra/generated/tenants/ops/database.yaml"])
    assert doc["metadata"]["namespace"] == "dk-platform"
    assert doc["spec"]["cluster"] == {"name": "other"}



def test_the_clusters_managed_roles_list_every_tenant_sorted(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings
    patch = yaml.safe_load(built.files["infra/platform/cnpg/roles/dk-platform/shared/managed-roles.yaml"])
    assert [(op["op"], op["path"]) for op in patch] == [("add", "/spec/managed")]
    roles = patch[0]["value"]["roles"]
    assert [entry["name"] for entry in roles] == [
        "bl_migrator", "bl_runtime", "ops_migrator", "ops_runtime",
    ]
    assert roles[3] == {
        "name": "ops_runtime", "ensure": "present", "login": True, "superuser": False,
        "bypassrls": False, "createdb": False, "createrole": False, "replication": False,
        "passwordSecret": {"name": "ops-runtime"},
    }


def test_each_capability_gets_a_value_free_secret(tmp_path):
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    secrets = built.files["infra/generated/tenants/ops/database-secrets.yaml"]
    docs = list(yaml.safe_load_all(secrets))
    assert [doc["metadata"]["name"] for doc in docs] == ["ops-owner", "ops-runtime"]
    runtime = docs[1]["spec"]
    assert runtime["secretStoreRef"] == {"name": "doppler-platform", "kind": "ClusterSecretStore"}
    assert runtime["target"]["template"]["type"] == "kubernetes.io/basic-auth"
    assert runtime["target"]["template"]["metadata"]["labels"] == {"cnpg.io/reload": "true"}
    assert runtime["target"]["template"]["data"]["username"] == "ops_runtime"
    assert runtime["data"] == [{"secretKey": "password",
                                "remoteRef": {"key": "PG_OPS_RUNTIME_PASSWORD"}}]


def test_a_second_need_and_one_identifier_for_two_roles_are_refused(tmp_path):
    root = project(tmp_path)
    text = (FIX / "bad" / "app.toml").read_text(encoding="utf-8")
    (cached(root)).write_text(
        text.replace("a" * 64, PLATFORM_SHA).replace("b" * 64, SCHEMA_SHA), encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert {(f.rule, f.pointer) for f in built.findings} == {
        ("database.needs", "/database/needs"),
        ("database.identifiers", "/database/needs/0/role_identifiers"),
    }
    assert not built.files


def test_a_reserved_identifier_is_refused_by_the_contract_at_its_pointer(tmp_path):
    root = project(tmp_path)
    path = cached(root)
    path.write_text(path.read_text(encoding="utf-8").replace(
        'owner = "ops_migrator"', 'owner = "pg_superuser"', 1), encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert [(f.rule, f.pointer) for f in built.findings] == [
        ("declaration.schema", "/database/needs/0/role_identifiers/owner"),
    ]
    assert not built.files


def test_a_missing_cached_declaration_names_the_fetch_command(tmp_path):
    root = project(tmp_path)
    for cached in (root / ".dk" / "cache").rglob("app.toml"):
        cached.unlink()
    with pytest.raises(tenants.Precondition, match=r"dkify registry fetch --only ops"):
        tenants.plan(root, settings(root))


def test_a_declaration_whose_repo_is_not_the_rows_is_refused(tmp_path):
    root = project(tmp_path)
    path = root / "registry" / "tenants.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "      repo: data-kinetic/ops\n", "      repo: data-kinetic/other\n", 1), encoding="utf-8")
    built = tenants.plan(root, settings(root))
    assert [(f.rule, f.pointer, f.tenant) for f in built.findings] == [
        ("declaration.source", "/declaration/repo", "ops"),
    ]
    assert "data-kinetic/other" in built.findings[0].message and not built.files


def test_fetch_clones_each_rows_ref_into_the_cache(tmp_path, monkeypatch):
    from dkify import registry_fetch

    root = project(tmp_path)
    shutil.rmtree(root / ".dk" / "cache")
    calls: list[list[str]] = []
    envs: list[dict] = []

    def fake_run(argv, *, cwd, env, timeout):
        calls.append(argv)
        envs.append(env)
        target = Path(argv[-1])
        (target / ".dk").mkdir(parents=True, exist_ok=True)
        (target / ".dk" / "app.toml").write_text(
            (FIX / "apps" / Path(argv[-1]).name.split("@")[0].split("/")[-1] / "app.toml")
            .read_text(encoding="utf-8")
            .replace("a" * 64, PLATFORM_SHA).replace("b" * 64, SCHEMA_SHA), encoding="utf-8")
        return 0, b"", b"", False

    monkeypatch.setattr(registry_fetch.proc, "run", fake_run)
    written = registry_fetch.sync(root, settings(root))
    assert len(written) == 2
    assert all("--branch" in call and "main" in call for call in calls)
    assert all(env["GIT_TERMINAL_PROMPT"] == "0" for env in envs)
    assert (cached(root)).is_file()
    built = tenants.plan(root, settings(root))
    assert not built.findings, built.findings


def test_the_clone_env_carries_the_gh_helper_where_there_is_one(monkeypatch):
    """The tenant repos are private: the clone authenticates through `gh`, never through a token in argv."""
    from dkify import gitsrc, registry_fetch

    monkeypatch.setenv("GIT_DIR", "/elsewhere/.git")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "credential.helper")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "!echo a-caller-helper")
    monkeypatch.delenv("GIT_ASKPASS", raising=False)

    monkeypatch.setattr(gitsrc.shutil, "which", lambda name: None)
    without = registry_fetch.environment()
    assert without["GIT_TERMINAL_PROMPT"] == "0" and "GIT_DIR" not in without
    assert "GIT_CONFIG_VALUE_0" not in without, "a caller's injection must not pass through as a helper"

    monkeypatch.setattr(gitsrc.shutil, "which", lambda name: f"/usr/bin/{name}")
    with_gh = registry_fetch.environment()
    assert with_gh["GIT_CONFIG_COUNT"] == "1"
    assert with_gh["GIT_CONFIG_KEY_0"] == "credential.https://github.com.helper"
    assert with_gh["GIT_CONFIG_VALUE_0"] == "!gh auth git-credential"


def test_a_failed_clone_is_classified_and_never_echoes_git_stderr(tmp_path, monkeypatch):
    """[NOLOG]: a credential helper can print a token into git's stderr, so the refusal never repeats it."""
    from dkify import registry_fetch

    root = project(tmp_path)
    secret = "gho_" + "a" * 36
    stderr = f"fatal: Authentication failed for 'https://x-access-token:{secret}@github.com/'".encode()

    monkeypatch.setattr(registry_fetch.proc, "run",
                        lambda argv, *, cwd, env, timeout: (128, b"", stderr, False))
    with pytest.raises(tenants.Precondition) as refused:
        registry_fetch.sync(root, settings(root))
    message = str(refused.value)
    assert "row ops" in message and "data-kinetic/ops@main" in message
    assert "read access refused" in message
    assert secret not in message and "Authentication failed" not in message

    monkeypatch.setattr(registry_fetch.proc, "run",
                        lambda argv, *, cwd, env, timeout: (137, b"", b"fatal: died", False))
    with pytest.raises(tenants.Precondition) as other:
        registry_fetch.sync(root, settings(root))
    assert "exit 137" in str(other.value) and "fatal: died" not in str(other.value)


def test_a_row_renders_its_own_namespaced_store(tmp_path):
    """FR-002: one namespaced SecretStore per row, provider and config from the row, auth by name."""
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings, built.findings
    ops = yaml.safe_load(built.files["infra/generated/tenants/ops/secret-store.yaml"])
    assert ops["apiVersion"] == "external-secrets.io/v1"
    assert ops["kind"] == "SecretStore"
    assert ops["metadata"] == {"name": "doppler-ops", "namespace": "dk-ops"}
    provider = ops["spec"]["provider"]["doppler"]
    assert provider["project"] == "dk-ops"
    assert provider["config"] == "prd"
    assert provider["auth"]["secretRef"]["dopplerToken"] == {
        "name": "ops-doppler-token", "namespace": "dk-ops", "key": "token",
    }
    bl = yaml.safe_load(built.files["infra/generated/tenants/bl/secret-store.yaml"])
    assert bl["metadata"] == {"name": "doppler-bl", "namespace": "dk-bl"}
    assert bl["spec"]["provider"]["doppler"]["config"] == "prd"  # the row's default
    assert "value" not in "".join(ops["spec"]["provider"]["doppler"]["auth"].keys())


def test_no_tenant_object_references_a_cluster_store(tmp_path):
    """FR-003: every ExternalSecret in a tenant namespace reads that tenant's own store."""
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings
    seen = 0
    for name, data in built.files.items():
        if "/tenants/" not in name:
            continue
        for doc in yaml.safe_load_all(data):
            if not doc or doc.get("kind") != "ExternalSecret":
                continue
            if doc["metadata"]["namespace"] == "dk-platform":
                continue  # the hub's capability secrets keep the platform store (FR-005)
            seen += 1
            tenant = doc["metadata"]["namespace"].removeprefix("dk-")
            assert doc["spec"]["secretStoreRef"] == {
                "name": f"doppler-{tenant}", "kind": "SecretStore",
            }, name
    assert seen == 2  # ops' bucket secret and bl's bucket secret


def test_two_rows_sharing_a_doppler_project_are_refused_and_nothing_is_written(tmp_path):
    """FR-001: a shared project is refused, naming both rows and the field, and no byte is written."""
    root = project(tmp_path, registry="dup/tenants.yaml")
    _, findings = tenants.rows(root, settings(root))
    assert [(f.rule, f.pointer, f.tenant) for f in findings] == [
        ("registry.doppler_project", "/tenants/1/doppler_project", "bl"),
    ]
    assert "'dk-ops'" in findings[0].message and "'ops'" in findings[0].message
    assert tenants.render(root, settings(root), check=False, only=None) == 1
    assert not (root / "infra").exists()


def test_two_rows_render_byte_stable(tmp_path):
    """SC-004: two rows render the same bytes on every run, and the tree never drifts."""
    root = project(tmp_path)
    first = tenants.plan(root, settings(root))
    second = tenants.plan(root, settings(root))
    assert not first.findings and not second.findings
    assert first.files == second.files
    assert {name for name in first.files if "/tenants/ops/" in name} == {
        "infra/generated/tenants/ops/secret-store.yaml",
        "infra/generated/tenants/ops/namespace.yaml",
        "infra/generated/tenants/ops/appproject.yaml",
        "infra/generated/tenants/ops/certificate.yaml",
        "infra/generated/tenants/ops/route.yaml",
        "infra/generated/tenants/ops/object-store.yaml",
        "infra/generated/tenants/ops/database.yaml",
        "infra/generated/tenants/ops/database-secrets.yaml",
        "infra/generated/tenants/ops/kustomization.yaml",
    }
    tenants.write(root, first.files, first.dirs)
    assert tenants.compare(root, tenants.plan(root, settings(root))) == []


def test_two_rows_render_two_homes_two_databases_and_their_own_routes(tmp_path):
    """SC-006 in one pass: two rows, two homes and two databases, each carrying its own names and no other's."""
    root = project(tmp_path)
    built = tenants.plan(root, settings(root))
    assert not built.findings and not built.warnings, built.findings + built.warnings
    homes = {
        tenant: sorted(name.rsplit("/", 1)[-1] for name in built.files
                       if f"/tenants/{tenant}/" in name)
        for tenant in ("ops", "bl")
    }
    assert set(homes["ops"]) == set(homes["bl"]) == {
        "appproject.yaml", "certificate.yaml", "database-secrets.yaml", "database.yaml",
        "kustomization.yaml", "namespace.yaml", "object-store.yaml", "route.yaml", "secret-store.yaml",
    }

    namespaces = {tenant: yaml.safe_load(built.files[f"infra/generated/tenants/{tenant}/namespace.yaml"])
                  for tenant in homes}
    assert {tenant: document["metadata"]["name"] for tenant, document in namespaces.items()} == {
        "ops": "dk-ops", "bl": "dk-bl"}
    assert {tenant: document["metadata"]["labels"]["dk/tenant"]
            for tenant, document in namespaces.items()} == {"ops": "ops", "bl": "bl"}

    databases = {tenant: yaml.safe_load(built.files[f"infra/generated/tenants/{tenant}/database.yaml"])
                 for tenant in homes}
    assert {tenant: document["metadata"]["name"] for tenant, document in databases.items()} == {
        "ops": "ops-ops", "bl": "bl-bl"}
    assert {tenant: document["spec"]["owner"] for tenant, document in databases.items()} == {
        "ops": "ops_migrator", "bl": "bl_migrator"}
    assert {document["metadata"]["namespace"] for document in databases.values()} == {"dk-platform"}
    assert {document["spec"]["cluster"]["name"] for document in databases.values()} == {"shared"}

    routes = {tenant: yaml.safe_load(built.files[f"infra/generated/tenants/{tenant}/route.yaml"])
              for tenant in homes}
    assert {tenant: [(route["match"], route["services"][0]["name"])
                     for route in document["spec"]["routes"]]
            for tenant, document in routes.items()} == {
        "ops": [("Host(`board.ops.datakinetic.com`)", "board")],
        "bl": [("Host(`app.bl.datakinetic.com`)", "app")],
    }
    assert {tenant: document["metadata"]["namespace"] for tenant, document in routes.items()} == {
        "ops": "dk-ops", "bl": "dk-bl"}
    assert {tenant: document["spec"]["tls"]["secretName"] for tenant, document in routes.items()} == {
        "ops": "ops-wildcard-tls", "bl": "bl-wildcard-tls"}

    patch = yaml.safe_load(
        built.files["infra/platform/cnpg/roles/dk-platform/shared/managed-roles.yaml"])
    assert [(role["name"], role["passwordSecret"]["name"]) for role in patch[0]["value"]["roles"]] == [
        ("bl_migrator", "bl-owner"), ("bl_runtime", "bl-runtime"),
        ("ops_migrator", "ops-owner"), ("ops_runtime", "ops-runtime"),
    ]

    for tenant, other in (("ops", "bl"), ("bl", "ops")):
        for name in homes[tenant]:
            text = built.files[f"infra/generated/tenants/{tenant}/{name}"].decode()
            for foreign in (f"dk-{other}", f"{other}_migrator", f"{other}_runtime", f"{other}-wildcard",
                            f"doppler-{other}", f'Host(`{other}'):
                assert foreign not in text, (tenant, name, foreign)





def sops_tenant(root: Path, decl_edit=lambda text: text) -> None:
    """Add a third row on a SOPS cluster, `af`, with a PQ SOPS folder and a declaration that asks for one host only."""
    with (root / "registry" / "tenants.yaml").open("a", encoding="utf-8") as handle:
        handle.write("  - id: af\n    repo: data-kinetic/af\n    namespace: dk-af\n    target: edge\n"
                     "    verdict_policy: stage\n    secrets:\n      sops: secrets/edge/dk-af\n"
                     "    declaration:\n      repo: data-kinetic/af\n      path: .dk/app.toml\n      ref: main\n")
    text = cached(root, "bl").read_text(encoding="utf-8").replace('name = "bl"', 'name = "af"', 1)
    text = text.split('[[requests]]\nkind = "bucket"')[0]
    place = cached(root, "af")
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_text(decl_edit(text), encoding="utf-8")


def test_a_sops_row_renders_no_store_and_no_external_secret(tmp_path):
    """Intent 928 W1: a SOPS row renders its home with no SecretStore and no ExternalSecret, and the hub rows
    render the same bytes they did without it."""
    root = project(tmp_path)
    before = tenants.plan(root, settings(root))
    sops_tenant(root)
    built = tenants.plan(root, settings(root))
    assert not built.findings, built.findings
    af = {name.rsplit("/", 1)[-1]: data for name, data in built.files.items() if "/tenants/af/" in name}
    assert set(af) == {"namespace.yaml", "appproject.yaml", "certificate.yaml", "route.yaml",
                       "kustomization.yaml"}
    for name, data in af.items():
        assert b"external-secrets.io" not in data and b"doppler" not in data.lower(), name
    whitelist = yaml.safe_load(af["appproject.yaml"])["spec"]["namespaceResourceWhitelist"]
    assert {"group": "external-secrets.io", "kind": "ExternalSecret"} not in whitelist
    hub = {name: data for name, data in built.files.items() if "/tenants/af/" not in name}
    assert hub == before.files


@pytest.mark.parametrize(("edit", "pointer"), [
    (lambda text: text + '\n[[requests]]\nkind = "bucket"\nname = "weights"\nreason = "weights"\n',
     "/requests/1/kind"),
    (lambda text: text + '\n[[database.needs]]\nname = "af"\n\n[database.needs.role_identifiers]\n'
                         'owner = "af_migrator"\nruntime = "af_runtime"\n', "/database/needs"),
])
def test_a_sops_row_asking_for_a_store_delivered_credential_is_refused(tmp_path, edit, pointer):
    root = project(tmp_path)
    sops_tenant(root, lambda text: edit(text.split("[[database.needs]]")[0]))
    built = tenants.plan(root, settings(root))
    assert [(f.tenant, f.rule, f.pointer) for f in built.findings] == [("af", "secrets.sops", pointer)]
    assert not built.files
