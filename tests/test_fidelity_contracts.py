"""Acceptance inventory never upgrades declarations into executed proof. [NOLOG]"""
from datetime import datetime, timezone
import hashlib
from pathlib import Path

import pytest

from dkify.fidelity import FACETS, inventory

TEMPLATES = Path(__file__).parents[1] / "templates"


def retained(tmp_path, *, outcome="passed", facets=None):
    path = tmp_path / "checks.txt"
    path.write_text("retained observed test output")
    return {"path": path.name, "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
            "observed_at": datetime.now(timezone.utc).isoformat(), "kind": "test", "outcome": outcome,
            "facets": sorted(FACETS) if facets is None else facets}


def test_contracts_cover_every_catalog_axis_and_default_to_unexercised():
    from dkify.commands import PROFILES, load_catalog
    from dkify.agents import INTEGRATIONS
    data = inventory(TEMPLATES)
    groups = {g["name"] for g in data["groups"]}
    assert all(set(g) == FACETS | {"name"} and all(g[f] for f in FACETS) for g in data["groups"])
    assert {c["name"] for c in data["commands"]} == {c.name for c in load_catalog(TEMPLATES)}
    assert {p["name"] for p in data["profiles"]} == set(PROFILES)
    assert {a["name"] for a in data["agents"]} == set(INTEGRATIONS)
    assert len(data["renderings"]) == len(data["commands"]) * len(INTEGRATIONS)
    for section in ("commands", "profiles", "agents", "packs", "runtime", "renderings"):
        assert all(row["group"] in groups and row["status"] == "not_exercised" for row in data[section])
    assert all(pack["commands"] for pack in data["packs"])
    assert data["counts"]["verified"] == data["counts"]["failed"] == 0


def test_verified_requires_retained_matching_bytes_and_all_contract_facets(tmp_path):
    ref = retained(tmp_path)
    evidence = {"dk.plan": {"status": "verified", "evidence": [ref]}}
    data = inventory(TEMPLATES, evidence, evidence_root=tmp_path)
    assert next(c for c in data["commands"] if c["name"] == "dk.plan")["status"] == "verified"
    assert data["counts"]["verified"] == 1
    (tmp_path / ref["path"]).write_text("changed after test")
    with pytest.raises(ValueError, match="hash differs"):
        inventory(TEMPLATES, evidence, evidence_root=tmp_path)


@pytest.mark.parametrize("change", [
    {"evidence": "test passed"}, {"status": ["verified"]},
    {"status": "verified", "evidence": []}, {"unknown": True},
])
def test_invalid_evidence_rows_are_rejected(change):
    with pytest.raises(ValueError): inventory(TEMPLATES, {"dk.plan": change})


@pytest.mark.parametrize("change", [
    {"facets": ["inputs"]}, {"outcome": "failed"}, {"kind": []}, {"outcome": []},
    {"facets": "inputs"}, {"facets": ["unknown"]}, {"sha256": "not-a-digest"},
    {"observed_at": "2026-01-01T00:00:00"}, {"observed_at": "2999-01-01T00:00:00Z"},
    {"path": "../escape.txt"},
])
def test_incomplete_or_malformed_verified_references_fail(tmp_path, change):
    ref = {**retained(tmp_path), **change}
    with pytest.raises(ValueError):
        inventory(TEMPLATES, {"dk.plan": {"status": "verified", "evidence": [ref]}}, evidence_root=tmp_path)


def test_failed_evidence_is_not_reported_as_verified(tmp_path):
    ref = retained(tmp_path, outcome="failed", facets=["recovery"])
    data = inventory(TEMPLATES, {"upgrade": {"status": "failed", "evidence": [ref]}}, evidence_root=tmp_path)
    assert data["counts"]["failed"] == 1 and data["counts"]["verified"] == 0
    ref["outcome"] = "passed"
    with pytest.raises(ValueError, match="failed observation"):
        inventory(TEMPLATES, {"upgrade": {"status": "failed", "evidence": [ref]}}, evidence_root=tmp_path)


def test_unknown_capability_keys_and_nonmapping_input_are_not_silently_ignored():
    with pytest.raises(ValueError, match="Unknown acceptance"):
        inventory(TEMPLATES, {"dk.typo": {}})
    for invalid in ([], "verified", {1: {}}):
        with pytest.raises(ValueError): inventory(TEMPLATES, invalid)


def test_evidence_symlink_cannot_escape_root(tmp_path):
    root = tmp_path / "evidence"
    root.mkdir()
    ref = retained(tmp_path)
    (root / "link.txt").symlink_to(tmp_path / ref["path"])
    ref["path"] = "link.txt"
    with pytest.raises(ValueError, match="within the evidence root"):
        inventory(TEMPLATES, {"dk.plan": {"status": "verified", "evidence": [ref]}}, evidence_root=root)
