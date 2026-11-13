"""The tenant renderer: rows and declarations in, YAML out, refusals before a byte is written."""

from __future__ import annotations

import shutil
from pathlib import Path

from dkify import config, tenants

FIX = Path(__file__).resolve().parent / "fixtures" / "registry"
REPO = Path(__file__).resolve().parents[5]
RELEASE = "platform-v1.0.0"
SUMS = f"{'a' * 64}  platform.json\n{'b' * 64}  dkav3.app.v1.schema.json\n"


def project(tmp_path: Path, *, registry: str = "tenants.yaml", apps: tuple[str, ...] = ()) -> Path:
    """A temp project holding the copied schema, one tenants file and the given declarations."""
    root = tmp_path / "project"
    (root / "registry" / "apps").mkdir(parents=True)
    shutil.copy(REPO / "registry" / "tenants.schema.json",
                root / "registry" / "tenants.schema.json")
    shutil.copy(FIX / registry, root / "registry" / "tenants.yaml")
    for name in apps:
        (root / "registry" / "apps" / name).mkdir(parents=True)
        shutil.copy(FIX / "apps" / name / "app.toml",
                    root / "registry" / "apps" / name / "app.toml")
    return root


def settings(root: Path) -> dict:
    return config.load(root)[0]


def test_two_valid_rows_load_with_their_placement(tmp_path):
    root = project(tmp_path)
    loaded, findings = tenants.rows(root, settings(root))
    assert not findings
    assert [row.id for row in loaded] == ["ops", "bl"]
    assert loaded[0].namespace == "dk-ops"
    assert loaded[0].database == {
        "cluster": "dk-platform/shared", "name": "ops", "owner": "ops_migrator",
    }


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
