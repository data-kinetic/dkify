"""`registry/tenants.yaml` is the authoritative tenant registry, and it replaced alchemy's (issue #196).

A row that does not match the schema is refused here rather than failing at render time; a duplicate id would render two
namespaces' worth of promises onto one. The second half reads the tree a row renders into: a row with no directory, or
one whose database belongs to another tenant, is a promise the platform keeps for nobody.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from dkify import config, tenants
from jsonschema import Draft202012Validator

HUB = Path(__file__).resolve().parents[5]
REGISTRY = HUB / "registry" / "tenants.yaml"
SCHEMA = HUB / "registry" / "tenants.schema.json"
TREE = HUB / "infra" / "generated" / "tenants"
MANAGED_ROLES = (HUB / "infra" / "platform" / "cnpg" / "roles" / "dk-platform" / "shared"
                 / "managed-roles.yaml")


def rows() -> list[dict]:
    doc = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    return doc["tenants"]


# Each row's own identifiers, as its declaration names them. A tenant that renames a role lands here with its
# declaration: the point is that no two rows share one, not that the names follow a pattern.
IDENTIFIERS = {
    "ops": {"ops-owner": "ops_migrator", "ops-runtime": "ops_runtime"},
    "mc": {"mc-owner": "mc_migrator", "mc-runtime": "mc_runtime"},
}


def test_every_row_has_a_rendered_home() -> None:
    for row in rows():
        assert (TREE / row["id"] / "kustomization.yaml").is_file(), (
            f"row {row['id']} renders no directory: run `dkify registry render`")


def test_the_second_row_renders_its_own_database_and_roles() -> None:
    """SC-006 on the real registry: the second tenant is not the first one — its own database and its own roles."""
    ids = [row["id"] for row in rows()]
    assert len(ids) > 1, f"a second tenant is what this proves, and the registry holds only {ids}"
    assert set(IDENTIFIERS) <= set(ids), (sorted(IDENTIFIERS), ids)

    documents = {tenant: yaml.safe_load((TREE / tenant / "database.yaml").read_text(encoding="utf-8"))
                 for tenant in IDENTIFIERS}
    assert documents["ops"]["spec"]["extensions"] == [{"name": "pg_cron", "ensure": "present"}], (
        "the operations database is what pg_cron is provisioned for (registry/extensions.yaml)")
    for tenant, document in documents.items():
        owner = IDENTIFIERS[tenant][f"{tenant}-owner"]
        assert document["spec"]["owner"] == owner, tenant
        assert document["metadata"]["name"] == f"{tenant}-{document['spec']['name']}", tenant
    assert len({document["metadata"]["name"] for document in documents.values()}) == len(documents)
    assert len({document["metadata"]["namespace"] for document in documents.values()}) == 1

    patch = yaml.safe_load(MANAGED_ROLES.read_text(encoding="utf-8"))
    roles = {entry["name"]: entry["passwordSecret"]["name"]
             for entry in patch[0]["value"]["roles"]}
    assert len(roles) == len(patch[0]["value"]["roles"]), "one role name per role"
    for tenant, identifiers in IDENTIFIERS.items():
        for capability, identifier in identifiers.items():
            assert roles.get(identifier) == capability, (identifier, capability)

    for tenant in IDENTIFIERS:
        rendered = list(yaml.safe_load_all((TREE / tenant / "database-secrets.yaml").read_text()))
        usernames = {document["metadata"]["name"]:
                     document["spec"]["target"]["template"]["data"]["username"]
                     for document in rendered}
        assert usernames == IDENTIFIERS[tenant], tenant


def test_every_row_matches_the_schema() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate({"tenants": rows()})


def test_ids_are_unique() -> None:
    ids = [row["id"] for row in rows()]
    assert len(ids) == len(set(ids)), ids


def test_the_ops_tenant_has_its_database_in_the_hub_cluster() -> None:
    ops = next((row for row in rows() if row["id"] == "ops"), None)
    assert ops is not None, "the operations tenant is what #196 exists to register"
    assert ops["repo"] == "data-kinetic/ops"
    assert ops["target"] == "hub"
    assert ops["namespace"] == "dk-ops", "the ops tenant renders into dk-ops"
    assert "database" not in ops, "the database is declared in the tenant's app.toml, never a second time here"


def test_the_ops_row_owns_its_domain() -> None:
    ops = next(row for row in rows() if row["id"] == "ops")
    assert ops["domain"] == "ops.datakinetic.com"


def test_a_row_without_a_domain_is_read_under_the_platform_zone(tmp_path: Path) -> None:
    (tmp_path / "registry").mkdir()
    (tmp_path / "registry" / "tenants.yaml").write_text(
        "tenants:\n"
        "  - id: acme\n"
        "    repo: data-kinetic/acme\n"
        "    doppler_project: dk-acme\n"
        "    namespace: dk-acme\n"
        "    target: hub\n"
        "    verdict_policy: stage\n",
        encoding="utf-8",
    )
    (tmp_path / "registry" / "tenants.schema.json").write_bytes(SCHEMA.read_bytes())
    loaded, findings = tenants.rows(tmp_path, config.load(tmp_path)[0])
    assert not findings
    assert loaded[0].domain == "acme.datakinetic.com"


def test_a_row_without_a_doppler_config_defaults_to_prd(tmp_path: Path) -> None:
    (tmp_path / "registry").mkdir()
    (tmp_path / "registry" / "tenants.yaml").write_text(
        "tenants:\n"
        "  - id: acme\n"
        "    repo: data-kinetic/acme\n"
        "    doppler_project: dk-acme\n"
        "    namespace: dk-acme\n"
        "    target: hub\n"
        "    verdict_policy: stage\n",
        encoding="utf-8",
    )
    (tmp_path / "registry" / "tenants.schema.json").write_bytes(SCHEMA.read_bytes())
    loaded, findings = tenants.rows(tmp_path, config.load(tmp_path)[0])
    assert not findings
    assert loaded[0].doppler_config == "prd"


def test_a_doppler_config_that_is_not_a_config_name_is_refused(tmp_path: Path) -> None:
    (tmp_path / "registry").mkdir()
    (tmp_path / "registry" / "tenants.yaml").write_text(
        "tenants:\n"
        "  - id: acme\n"
        "    repo: data-kinetic/acme\n"
        "    doppler_project: dk-acme\n"
        "    doppler_config: Prd!\n"
        "    namespace: dk-acme\n"
        "    target: hub\n"
        "    verdict_policy: stage\n",
        encoding="utf-8",
    )
    (tmp_path / "registry" / "tenants.schema.json").write_bytes(SCHEMA.read_bytes())
    loaded, findings = tenants.rows(tmp_path, config.load(tmp_path)[0])
    assert not loaded
    assert [(finding.rule, finding.pointer) for finding in findings] == [
        ("registry.doppler_config", "/tenants/0/doppler_config"),
    ]
