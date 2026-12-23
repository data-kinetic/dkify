"""A tenant's database, its roles and the extensions it may have — provided or refused by name.

`registry/extensions.yaml` records the extensions the Postgres image a tenant's database runs on
provides, beside that image's digest. The render reads the file, takes the image marked
`active`, and refuses any extension outside its list, naming the pointer that asked for it
(FR-009): an
extension is applied because an image was read, never because a declaration hoped for it.

The Database object is one document per tenant: its name is the row's, its owner the need's owner
identifier, and its extensions are present because the allowlist said the image provides them.

The role shape, the capability Secret names and the remote-key form are ported, not invented:
`data-kinetic/dk-alchemy-v3` `src/dkav3/registry/provisioning.py` at `b5ef8b9e` (read 2026-11-18) —
`secret_names` (`<row>-<capability>`), `remote_key` (`PG_<ROW>_<CAPABILITY>_PASSWORD`), `role_specs`
(the `login`/`superuser`/`bypassrls`/`createdb`/`createrole`/`replication` booleans with their
`passwordSecret`) and `credential_secrets` (one value-free basic-auth ExternalSecret per capability).
A tenant that already ran through alchemy keeps the same role names, Secret names and Doppler keys.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # the engine's types, never imported at run time (no import cycle)
    from dkify.tenants import Finding, Row


def allowlist(project: Path, cfg: dict) -> dict:
    """`{image, provides}` for the image the platform runs; no such image is exit 2."""
    import yaml

    from dkify import config, tenants

    path = project / config.get(cfg, "registry.extensions")
    if not path.is_file():
        raise tenants.Precondition(
            f"no {path.relative_to(project)}: the extension allowlist is required")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    images = {entry.get("image"): set(entry.get("provides") or ())
              for entry in doc.get("images") or ()}
    active = doc.get("active")
    if active not in images:
        raise tenants.Precondition(
            f"{path.name}: active {active!r} is not one of its images")
    return {"image": active, "provides": images[active]}


def placement(row: Row) -> tuple[str, str] | None:
    """`(namespace, cluster)` where every tenant database lives, or None when unconfigured."""
    if not row.cluster:
        return None
    namespace, name = row.cluster.split("/", 1)
    return namespace, name


def objects(row: Row, decl: dict) -> dict[str, dict]:
    """The tenant's one Database: row name, need owner, extensions present (FR-006, FR-008)."""
    needs = decl.get("database", {}).get("needs", [])
    where = placement(row)
    if not needs or where is None:
        return {}
    namespace, cluster = where
    need = needs[0]
    identifiers = need["role_identifiers"]
    secrets = [capability_secret(row, capability, identifiers[capability], namespace)
               for capability in ("owner", "runtime")]
    return {
        "database-secrets.yaml": secrets,
        "database.yaml": {
            "apiVersion": "postgresql.cnpg.io/v1",
            "kind": "Database",
            "metadata": {"name": f"{row.id}-{need['name']}", "namespace": namespace},
            "spec": {
                "cluster": {"name": cluster},
                "name": need["name"],
                "owner": need["role_identifiers"]["owner"],
                "ensure": "present",
                "databaseReclaimPolicy": "retain",
                "extensions": [{"name": name, "ensure": "present"}
                               for name in sorted(need.get("extensions", []))],
            },
        },
    }


# Every role the platform creates is a login that can do only what its capability needs; CNPG writes the password
# from the Secret the ExternalSecret below keeps current. `spec.managed.roles` spells privilege as CNPG's own
# booleans — `superuser: false`, never Postgres's `NOSUPERUSER` — and the CRD rejects a field it does not declare:
# the DDL names kept the roles off the Cluster, so the operator had no role to create.
ROLE_FIELDS = {
    "login": True,
    "superuser": False,
    "bypassrls": False,
    "createdb": False,
    "createrole": False,
    "replication": False,
}


def role(tenant: str, identifier: str, capability: str) -> dict:
    return {"name": identifier, "ensure": "present", **ROLE_FIELDS,
            "passwordSecret": {"name": f"{tenant}-{capability}"}}


# A CNPG managed role's passwordSecret is read from the Cluster's own namespace, so these capability
# ExternalSecrets stay in dk-platform on the platform store: the hub owns the database credentials it
# creates, and a tenant never needs write access to another tenant's Doppler project.
def capability_secret(row: Row, capability: str, identifier: str, namespace: str) -> dict:
    """One value-free credential: the Secret's name, the remote key's name, never a password."""
    name = f"{row.id}-{capability}"
    return {
        "apiVersion": "external-secrets.io/v1",
        "kind": "ExternalSecret",
        "metadata": {"name": name, "namespace": namespace},
        "spec": {
            "secretStoreRef": {"name": row.store, "kind": "ClusterSecretStore"},
            "target": {
                "name": name,
                "creationPolicy": "Owner",
                "template": {
                    "type": "kubernetes.io/basic-auth",
                    "metadata": {"labels": {"cnpg.io/reload": "true"}},
                    "data": {"username": identifier, "password": "{{ .password }}"},
                },
            },
            "data": [{"secretKey": "password",
                      "remoteRef": {"key": f"PG_{row.id.upper().replace('-', '_')}_"
                                           f"{capability.upper()}_PASSWORD"}}],
        },
    }


RESERVED_DATABASES = frozenset({"postgres", "template0", "template1", "app"})
RESERVED_ROLES = frozenset({"postgres", "streaming_replica", "app"})


def refusals(tenant_rows: list[Row], decls: dict[str, dict], provided: set[str]) -> list[Finding]:
    """Validate database extensions, role structure, reserved names, and cross-tenant uniqueness (dk#1334)."""
    from dkify.tenants import Finding

    out: list[Finding] = []
    seen_dbs: dict[tuple[tuple[str, str] | None, str], str] = {}
    seen_roles: dict[tuple[tuple[str, str] | None, str], str] = {}
    for row in tenant_rows:
        where = placement(row)
        needs = decls[row.id].get("database", {}).get("needs", [])
        if needs and where is None:
            out.append(Finding(
                row.id, "database.cluster", "/database",
                f"row {row.id!r} asks for a database and no cluster is configured: set "
                f"[registry] cluster, never the declaration",
            ))
        if len(needs) > 1:
            out.append(Finding(
                row.id, "database.needs", "/database/needs",
                f"{len(needs)} needs in one declaration: one database per tenant, named once",
            ))
        for need_index, need in enumerate(needs):
            db_name = need.get("name") or ""
            if db_name:
                if db_name in RESERVED_DATABASES:
                    out.append(Finding(
                        row.id, "database.name", f"/database/needs/{need_index}/name",
                        f"database {db_name!r} is reserved on the shared cluster",
                    ))
                elif (prev := seen_dbs.get((where, db_name))) is not None:
                    out.append(Finding(
                        row.id, "database.name", f"/database/needs/{need_index}/name",
                        f"database {db_name!r} is already declared by row {prev!r}: one tenant per database",
                    ))
                else:
                    seen_dbs[(where, db_name)] = row.id
            identifiers = need.get("role_identifiers") or {}
            for capability in ("owner", "runtime"):
                if capability not in identifiers:
                    out.append(Finding(
                        row.id, f"database.{capability}",
                        f"/database/needs/{need_index}/role_identifiers",
                        f"the need names no {capability} identifier",
                    ))
                    continue
                ident = identifiers[capability]
                if ident in RESERVED_ROLES:
                    out.append(Finding(
                        row.id, "database.role",
                        f"/database/needs/{need_index}/role_identifiers/{capability}",
                        f"role identifier {ident!r} is reserved on the shared cluster",
                    ))
                elif (prev := seen_roles.get((where, ident))) is not None and prev != row.id:
                    out.append(Finding(
                        row.id, "database.role",
                        f"/database/needs/{need_index}/role_identifiers/{capability}",
                        f"role identifier {ident!r} is already declared by row {prev!r}: one tenant per role",
                    ))
                elif ident:
                    seen_roles.setdefault((where, ident), row.id)
            if identifiers.get("owner") and identifiers.get("owner") == identifiers.get("runtime"):
                out.append(Finding(
                    row.id, "database.identifiers",
                    f"/database/needs/{need_index}/role_identifiers",
                    "owner and runtime are one identifier: the runtime must not own the database",
                ))
            for extension_index, name in enumerate(need.get("extensions", [])):
                if name not in provided:
                    out.append(Finding(
                        row.id, "database.extension",
                        f"/database/needs/{need_index}/extensions/{extension_index}",
                        f"the image this cluster runs does not provide {name!r}: add it to "
                        f"registry/extensions.yaml only from the image that ships it",
                    ))
    return out


def aggregate(tenant_rows: list[Row], decls: dict[str, dict], cfg: dict) -> dict[str, Any]:
    """One patch per cluster: every role in one sorted list, added to the Cluster its Application already owns.

    A JSON6902 patch and not a second `Cluster` document: two Applications owning one object is what left
    `spec.managed` empty, and a CRD has no strategic-merge keys for kustomize to merge a list by.
    """
    from dkify import config

    clusters: dict[tuple[str, str], list[dict]] = {}
    seen_cluster_roles: dict[tuple[str, str], set[str]] = {}
    for row in tenant_rows:
        where = placement(row)
        needs = decls[row.id].get("database", {}).get("needs", [])
        if where is None or not needs:
            continue
        taken = seen_cluster_roles.setdefault(where, set())
        for capability, identifier in sorted((needs[0].get("role_identifiers") or {}).items()):
            if identifier in taken:
                raise ValueError(f"duplicate role identifier {identifier!r} on cluster {where[0]}/{where[1]}")
            taken.add(identifier)
            clusters.setdefault(where, []).append(role(row.id, identifier, capability))
    root = config.get(cfg, "registry.clusters")
    out: dict[str, Any] = {}
    for (namespace, name), roles in sorted(clusters.items()):
        # One document that is a JSON6902 sequence; the outer list is `bytes_for`'s "documents to dump",
        # so a single inner list keeps the patch whole instead of splitting it per operation.
        out[f"{root}/{namespace}/{name}/managed-roles.yaml"] = [[{
            "op": "add",
            "path": "/spec/managed",
            "value": {"roles": sorted(roles, key=lambda entry: entry["name"])},
        }]]
    return out
