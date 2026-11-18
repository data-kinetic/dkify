"""`host` requests become one IngressRoute each, plus the tenant's one wildcard certificate.

A host request names only its own object; the zone is the row's `domain`, and the Service a route
reaches is the request's own name on port 80, so a tenant cannot name another tenant's Service. One
certificate per tenant — `*.<domain>` — keeps Let's Encrypt to one order per tenant, not one per
host (R4).

Nothing here reads a zone, an endpoint or an existing secret from a declaration: the app contract
has no such field, and `dkify app check` refuses one that appears.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the engine's types, never imported at run time (no import cycle)
    from dkify.tenants import Row

# The one request kind this family produces objects for. `tenants` collects these into the set a request of any
# other kind is warned about (FR-016), so the kind lives beside the code that reads it, not in a second list.
KIND = "host"


def tls_secret(tenant: str) -> str:
    return f"{tenant}-wildcard-tls"


def objects(row: Row, decl: dict) -> dict[str, dict]:
    """One document list per host request, and the certificate while at least one exists."""
    hosts = [request for request in decl.get("requests", []) if request.get("kind") == KIND]
    if not hosts:
        return {}
    routes = [
        {
            "apiVersion": "traefik.io/v1alpha1",
            "kind": "IngressRoute",
            "metadata": {"name": request["name"], "namespace": row.namespace},
            "spec": {
                "entryPoints": ["websecure"],
                "routes": [{
                    "kind": "Rule",
                    "match": f"Host(`{request['name']}.{row.domain}`)",
                    "services": [{"name": request["name"], "port": 80}],
                }],
                "tls": {"secretName": tls_secret(row.id)},
            },
        }
        for request in hosts
    ]
    certificate = {
        "apiVersion": "cert-manager.io/v1",
        "kind": "Certificate",
        "metadata": {"name": f"{row.id}-wildcard", "namespace": row.namespace},
        "spec": {
            "secretName": tls_secret(row.id),
            "dnsNames": [f"*.{row.domain}", row.domain],
            # The hub's one issuer (`infra/platform/cert-manager/issuer/clusterissuer-letsencrypt-dns01.yaml`). One
            # name in the estate: the edge's `letsencrypt-prod` was a second name for the same purpose.
            "issuerRef": {"name": "letsencrypt-dns01", "kind": "ClusterIssuer"},
        },
    }
    return {"certificate.yaml": certificate, "route.yaml": routes}
