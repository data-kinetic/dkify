"""`registry/tenants.yaml` is the authoritative tenant registry, and it replaced alchemy's (issue #196).

A row that does not match the schema is refused here rather than failing at render time; a duplicate id would render two
namespaces' worth of promises onto one.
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
