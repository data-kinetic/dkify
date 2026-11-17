"""The tenant's own Doppler project: one namespaced SecretStore and the reference its objects read.

A tenant's values come from the project its registry row names, through a store in the tenant's own
namespace whose auth Secret a person creates there. Every object the render writes into that
namespace reads this store and never a cluster-wide one.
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
    """One document per row: the store leads the directory's ORDER."""
    return {"secret-store.yaml": store(row)}
