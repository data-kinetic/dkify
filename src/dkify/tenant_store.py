"""`bucket` requests become a value-free grant: the workload reads names, the tenant's own store reads the grant.

One Garage bucket per request, one key per tenant bucket, and one ExternalSecret per request whose
two remote keys are names — `S3_<TENANT>_<BUCKET>_ACCESS_KEY_ID` and
`S3_<TENANT>_<BUCKET>_SECRET_ACCESS_KEY`. The rendered tree never carries a key's value, and
`infra/garage/grants.yaml` is the declaration the store will read rather than an instruction to a
running store.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from dkify import tenant_secrets

if TYPE_CHECKING:  # the engine's types, never imported at run time (no import cycle)
    from dkify.tenants import Row

# The one request kind this family produces objects for (see `tenant_net.KIND`).
KIND = "bucket"


def name_of(tenant: str, bucket: str) -> str:
    """The remote-key stem both names share: one tenant, one bucket, one key."""
    return f"S3_{tenant.upper().replace('-', '_')}_{bucket.upper().replace('-', '_')}"


def external_secret(row: Row, bucket: str) -> dict:
    stem = name_of(row.id, bucket)
    return {
        "apiVersion": "external-secrets.io/v1",
        "kind": "ExternalSecret",
        "metadata": {"name": f"{bucket}-s3", "namespace": row.namespace},
        "spec": {
            "secretStoreRef": tenant_secrets.store_ref(row),
            "target": {"name": f"{bucket}-s3", "creationPolicy": "Owner",
                       "template": {"type": "Opaque"}},
            "data": [
                {"secretKey": "access_key_id", "remoteRef": {"key": f"{stem}_ACCESS_KEY_ID"}},
                {"secretKey": "secret_access_key",
                 "remoteRef": {"key": f"{stem}_SECRET_ACCESS_KEY"}},
            ],
        },
    }


def objects(row: Row, decl: dict) -> dict[str, dict]:
    """One ExternalSecret per bucket request, in the declaration's own order."""
    buckets = [request for request in decl.get("requests", []) if request.get("kind") == KIND]
    if not buckets:
        return {}
    return {"object-store.yaml": [external_secret(row, request["name"]) for request in buckets]}


def aggregate(tenant_rows: list[Row], decls: dict[str, dict], cfg: dict) -> dict[str, dict]:
    """The store's one grants file: every bucket and its key reference, sorted for stable bytes."""
    from dkify import config

    grants = [
        {"tenant": row.id, "bucket": request["name"],
         "key_ref": f"{row.id}-{request['name']}"}
        for row in tenant_rows
        for request in decls[row.id].get("requests", [])
        if request.get("kind") == KIND
    ]
    if not grants:
        return {}
    grants.sort(key=lambda grant: (grant["tenant"], grant["bucket"]))
    return {config.get(cfg, "registry.grants"): {"grants": grants}}
