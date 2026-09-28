"""The four frozen wire contracts stay byte-identical to v3.0.0rc2. [FROZN]

`[FROZN]` is enforced by `git diff --quiet v3.0.0rc2 -- <4 files>`, which needs the tag.
A CI clone without tags loses that baseline, so this test pins the same bytes by sha256
(spec 015 SC-007, FR-029; decision D030). The digests were taken from the files at tag
`v3.0.0rc2`. A change to any of them is a new schema version, never an edit.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"

FROZEN = {
    "dk.execution.v2.json": "152c358de6215b679440c6c861629b8f98230353c5f2db32a4bf63b2ee2d9780",
    "dk.run.sync.v2.json": "22e717b7c93a5dde73fd169ee3956f4e15ef70acfef3755e48b4c3214fc789ae",
    "dk.run.v2.json": "5acb2d3e22c65906659172a764770485c9a46484b1d9ee8d557ca9ef38b5c7b7",
    "dk.routing.v1.json": "b937a5ec5f432a3b0d831a026463d8a80e57ca877dd5c963bce33bbe6766458c",
}


@pytest.mark.parametrize("name", sorted(FROZEN))
def test_frozen_contract_is_byte_identical_to_rc2(name):
    digest = hashlib.sha256((SCHEMAS / name).read_bytes()).hexdigest()
    assert digest == FROZEN[name], (
        f"schemas/{name} changed. It is a frozen wire contract [FROZN]: publish a new "
        f"version instead of editing it."
    )
