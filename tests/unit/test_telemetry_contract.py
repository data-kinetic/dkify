"""The hub's telemetry contracts and dkify's pinned copies are byte-for-byte identical."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from dkify import telemetry

HUB = Path(__file__).resolve().parents[5]
IDS = ("dk.telemetry.v1", "dk.log.v1", "dk.metrics.v1")


@pytest.mark.parametrize("contract_id", IDS)
def test_vendored_copy_is_canonical(contract_id: str) -> None:
    name, _ = telemetry.CONTRACTS[contract_id]
    canonical = HUB / "schemas" / name
    if not canonical.is_file() and not (HUB / "packages" / "py" / "dkify").is_dir():
        pytest.skip(f"{name} is absent in the standalone dkify split; the hub owns schemas/")
    assert canonical.is_file(), f"the hub's canonical contract {canonical} is missing"
    assert telemetry.vendored_path(contract_id).read_bytes() == canonical.read_bytes()


@pytest.mark.parametrize("contract_id", IDS)
def test_pin_names_vendored_copy(contract_id: str) -> None:
    name, pinned = telemetry.CONTRACTS[contract_id]
    path = telemetry.vendored_path(contract_id)
    assert path.name == name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == pinned, (
        f"re-vendoring {name} means re-pinning it"
    )


@pytest.mark.parametrize("contract_id", IDS)
def test_mutated_copy_is_refused(contract_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    name, pinned = telemetry.CONTRACTS[contract_id]
    mutated = tmp_path / name
    mutated.write_bytes(telemetry.copy_bytes(contract_id) + b"\nchanged")
    monkeypatch.setattr(telemetry, "vendored_path", lambda contract_id: mutated)
    with pytest.raises(telemetry.TelemetryError) as error:
        telemetry.copy_bytes(contract_id)
    assert pinned in str(error.value)
    assert hashlib.sha256(mutated.read_bytes()).hexdigest() in str(error.value)
    with pytest.raises(telemetry.TelemetryError):
        telemetry.contract(contract_id)


def test_unknown_contract_names_known_ids() -> None:
    for load in (telemetry.vendored_path, telemetry.copy_bytes, telemetry.contract):
        with pytest.raises(telemetry.TelemetryError) as error:
            load("dk.unknown.v1")
        assert "dk.unknown.v1" in str(error.value)
        for contract_id in IDS:
            assert contract_id in str(error.value)


def test_telemetry_contract_names_its_bindings() -> None:
    doc = telemetry.contract()
    assert isinstance(doc, dict)
    assert (doc.get("id") or doc.get("contract")) == "dk.telemetry.v1"
    assert set(doc["binds"]) == {"dk.log.v1", "dk.metrics.v1"}
    assert {telemetry.vendored_path(bound).name for bound in doc["binds"]} == {
        "dk.log.v1.json", "dk.metrics.v1.json"
    }


@pytest.mark.parametrize("contract_id", ("dk.log.v1", "dk.metrics.v1"))
def test_json_contracts_parse(contract_id: str) -> None:
    assert telemetry.contract(contract_id) == json.loads(telemetry.copy_bytes(contract_id))
    assert isinstance(telemetry.contract(contract_id), dict)


@pytest.mark.parametrize("contract_id, raw", [("dk.telemetry.v1", b"- item\n"), ("dk.log.v1", b"[]")])
def test_non_mapping_document_is_refused(
    contract_id: str, raw: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, _ = telemetry.CONTRACTS[contract_id]
    path = tmp_path / name
    path.write_bytes(raw)
    monkeypatch.setattr(telemetry, "vendored_path", lambda contract_id: path)
    monkeypatch.setitem(telemetry.CONTRACTS, contract_id, (name, hashlib.sha256(raw).hexdigest()))
    with pytest.raises(telemetry.TelemetryError, match="not a mapping"):
        telemetry.contract(contract_id)
