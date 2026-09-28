"""The four frozen wire contracts stay byte-identical to v3.0.0rc2. [FROZN]

The pins live in one place, `.dk/scripts/check-frozen-schemas.py` (the `[FROZN]` tag
check). This test reads its `PINNED` dict rather than keeping a second list, so the suite
gates the same bytes (spec 015 SC-007, FR-029; decision D030). The script is parsed, not
imported: importing it would run its check and `sys.exit`.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".dk/scripts/check-frozen-schemas.py"
FROZEN = {"dk.execution.v2.json", "dk.run.sync.v2.json", "dk.run.v2.json", "dk.routing.v1.json"}


def pinned() -> dict[str, str]:
    for node in ast.parse(SCRIPT.read_text()).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "PINNED" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{SCRIPT} defines no PINNED dict")


def test_the_pins_cover_exactly_the_four_frozen_contracts():
    assert {Path(p).name for p in pinned()} == FROZEN


@pytest.mark.parametrize("rel", sorted(pinned()))
def test_frozen_contract_is_byte_identical_to_its_pin(rel):
    digest = hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
    assert digest == pinned()[rel], (
        f"{rel} changed. It is a frozen wire contract [FROZN]: publish a new version "
        f"instead of editing it."
    )
