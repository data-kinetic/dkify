"""`registry/tenants.yaml` is the authoritative tenant registry, and it replaced alchemy's (issue #196).

A row that does not match the schema is refused here rather than failing at render time; a duplicate id would render two
namespaces' worth of promises onto one.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

HUB = Path(__file__).resolve().parents[5]
REGISTRY = HUB / "registry" / "tenants.yaml"
SCHEMA = HUB / "registry" / "tenants.schema.json"


def rows() -> list[dict]:
    doc = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    return doc["tenants"]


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
    database = ops["database"]
    assert database["cluster"].endswith("/postgres"), "the database belongs in the hub's CNPG cluster"
    assert database["name"] == "ops"
