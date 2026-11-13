"""The tenant renderer: rows and declarations in, YAML out, refusals before a byte is written."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from dkify import config, tenants

FIX = Path(__file__).resolve().parent / "fixtures" / "registry"
REPO = Path(__file__).resolve().parents[5]
RELEASE = "platform-v1.0.0"
SUMS = f"{'a' * 64}  platform.json\n{'b' * 64}  dkav3.app.v1.schema.json\n"
INDEX = {RELEASE: {"SHA256SUMS": SUMS, "mismatched": []}}


def project(tmp_path: Path, *, registry: str = "tenants.yaml",
            apps: tuple[str, ...] = ("ops", "bl")) -> Path:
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
    path = root / "registry" / "apps" / "ops" / "app.toml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        'name = "ops"\n', 'name = "ops"\ncluster = "dk-platform/shared"\n', 1), encoding="utf-8")
    cfg, tenant_rows = loaded(root)
    _, findings = tenants.declarations(root, cfg, tenant_rows, INDEX)
    assert [(f.rule, f.pointer) for f in findings] == [("declaration.schema", "/cluster")]
    assert findings[0].tenant == "ops"


def test_a_declaration_named_after_another_tenant_is_refused(tmp_path):
    root = project(tmp_path)
    path = root / "registry" / "apps" / "ops" / "app.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('name = "ops"', 'name = "bl"', 1),
                    encoding="utf-8")
    cfg, tenant_rows = loaded(root)
    _, findings = tenants.declarations(root, cfg, tenant_rows, INDEX)
    assert [f.rule for f in findings] == ["declaration.name"]
    assert "'bl'" in findings[0].message and "'ops'" in findings[0].message


def test_a_declaration_pinned_to_another_release_is_refused(tmp_path):
    root = project(tmp_path)
    path = root / "registry" / "apps" / "ops" / "app.toml"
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
    with pytest.raises(tenants.Precondition, match=r"registry/apps/bl/app\.toml"):
        tenants.declarations(root, cfg, tenant_rows, INDEX)


def test_the_writer_is_byte_stable_and_leaves_no_drift(tmp_path):
    built = tenants.Plan(
        files={
            "infra/generated/tenants/ops/a.yaml": b"one\n",
            "infra/generated/tenants/ops/b.yaml": b"two\n",
        },
        dirs=["infra/generated/tenants/ops"],
    )
    assert tenants.write(tmp_path, built.files) == sorted(built.files)
    assert tenants.compare(tmp_path, built) == []
    tenants.write(tmp_path, built.files)  # a second write changes nothing
    assert (tmp_path / "infra/generated/tenants/ops/a.yaml").read_bytes() == b"one\n"


def test_check_reports_drift_and_a_stray_file_and_writes_nothing(tmp_path):
    built = tenants.Plan(files={"infra/generated/tenants/ops/a.yaml": b"one\n"},
                         dirs=["infra/generated/tenants/ops"])
    tenants.write(tmp_path, built.files)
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
