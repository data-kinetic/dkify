"""Where a tenant's secret values come from: a PQ SOPS folder, or (hub-k3s only, until it retires) Doppler.

A row with `secrets.sops` keeps its encrypted Secrets in data-kinetic/dk-infra-10g
`secrets/<target>/<namespace>/*.sops.yaml` (`age1pq1` recipients only), and Argo's `cmp-sops-pq` sidecar
decrypts them in-cluster. The render writes no store and no ExternalSecret for such a row: there is no
operator to read one on a SOPS cluster, and a value never passes through this tree.

A `hub` row still names a Doppler project, read through a SecretStore in the tenant's own namespace whose
auth Secret a person creates there, until intent 054 retires hub-k3s. That path takes no new tenant.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the engine's types, never imported at run time (no import cycle)
    from dkify.tenants import Row


def name_of(tenant: str) -> str:
    """The store's name: one grep for the tenant's stores."""
    return f"doppler-{tenant}"


def token_secret(tenant: str) -> str:
    """The Secret a person creates in the tenant's namespace; the tree carries its name only."""
    return f"{tenant}-doppler-token"


def store(row: Row) -> dict:
    """The tenant's namespaced SecretStore: project and config from the row, auth by name."""
    return {
        "apiVersion": "external-secrets.io/v1",
        "kind": "SecretStore",
        "metadata": {"name": name_of(row.id), "namespace": row.namespace},
        "spec": {
            "provider": {
                "doppler": {
                    "project": row.doppler_project,
                    "config": row.doppler_config,
                    "auth": {
                        "secretRef": {
                            "dopplerToken": {
                                "name": token_secret(row.id),
                                "namespace": row.namespace,
                                "key": "token",
                            }
                        }
                    },
                }
            }
        },
    }


def store_ref(row: Row) -> dict:
    """The reference every tenant-namespace object carries: namespaced, never a ClusterSecretStore."""
    return {"name": name_of(row.id), "kind": "SecretStore"}


def objects(row: Row, decl: dict) -> dict[str, dict]:
    """A Doppler row's one store, which leads the directory's ORDER; a SOPS row renders none."""
    if row.sops is not None:
        return {}
    return {"secret-store.yaml": store(row)}


def refusals(row: Row, decl: dict) -> list:
    """A SOPS row may not ask for a credential the render would deliver through External Secrets.

    The bucket grants and the shared CNPG cluster are hub-k3s placements: on a SOPS cluster a tenant keeps those
    Secrets in its own SOPS folder and runs what reads them, so the request is refused by pointer, never
    rendered half-way.
    """
    from dkify.tenants import Finding

    if row.sops is None:
        return []
    out = [Finding(row.id, "secrets.sops", f"/requests/{index}/kind",
                   f"a bucket request renders an ExternalSecret, and {row.target!r} runs none: keep the key "
                   f"pair in {row.sops}/ and drop the request")
           for index, request in enumerate(decl.get("requests", [])) if request.get("kind") == "bucket"]
    if decl.get("database", {}).get("needs"):
        out.append(Finding(row.id, "secrets.sops", "/database/needs",
                           f"the shared database cluster is on hub-k3s: a {row.target!r} tenant runs its own "
                           f"and keeps its credentials in {row.sops}/"))
    return out
