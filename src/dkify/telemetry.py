"""The telemetry contract family as this build ships it: `dk.telemetry.v1` and the two contracts it binds.

The hub's `schemas/` is the one source; dkify carries a copy of each file under `share/data/` so a command can read
the contract with no hub checkout and no network. A copy is pinned by its sha256 in `CONTRACTS` and verified before it
is parsed: two copies of one contract that disagree are two contracts, and a drifted copy is refused, never read.
The copy is pinned, not resolved: `share/data/` is dkify's own, and nobody's override may rewrite the contract.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from dkify import paths

# contract id -> (file name under share/data/, sha256 of the hub's canonical file). Re-vendoring means re-pinning.
CONTRACTS: dict[str, tuple[str, str]] = {
    "dk.telemetry.v1": (
        "dk.telemetry.v1.yaml",
        "14f87767a9b7686bd096eaa0b7b563548ddceba44c5e8f87e8541fee438a0efc",
    ),
    "dk.log.v1": (
        "dk.log.v1.json",
        "8769941152a73da8484acef29a42707807a589afbb5313749e8e9d4f9a41a120",
    ),
    "dk.metrics.v1": (
        "dk.metrics.v1.json",
        "b439330065ff6316b5f6636c052a7019b6c0217c1fd1368facb85e19b78a3883",
    ),
}


class TelemetryError(Exception):
    """A copy that is not the pinned document, or a contract id this build does not ship."""


def _unknown(contract_id: str) -> str:
    """The message every unknown-id refusal carries: the id, and the ids this build does ship."""
    return f"unknown contract {contract_id!r}: this build ships {', '.join(sorted(CONTRACTS))}"


def vendored_path(contract_id: str = "dk.telemetry.v1") -> Path:
    """Where this build's copy of `contract_id` lives: `share/data/`, as shipped, never overridden."""
    try:
        name, _ = CONTRACTS[contract_id]
    except KeyError:
        raise TelemetryError(_unknown(contract_id)) from None
    return paths.PACKAGE_SHARE / "data" / name


def copy_bytes(contract_id: str = "dk.telemetry.v1") -> bytes:
    """The vendored file's bytes, verified against its pin. Fail closed: a drifted copy is never returned, so no
    caller ever parses a document the pin does not name."""
    raw = vendored_path(contract_id).read_bytes()
    name, pinned = CONTRACTS[contract_id]
    digest = hashlib.sha256(raw).hexdigest()
    if digest != pinned:
        raise TelemetryError(
            f"{name} is sha256 {digest}, not the pinned {pinned}: re-vendor and re-pin it, or refuse the copy"
        )
    return raw


def contract(contract_id: str = "dk.telemetry.v1") -> dict:
    """`contract_id` as the mapping a command reads, parsed from its verified copy: YAML for the telemetry family's
    own file, JSON for the log and metric contracts it binds."""
    raw = copy_bytes(contract_id)
    if CONTRACTS[contract_id][0].endswith(".yaml"):
        import yaml  # lazy: only this contract family's own file is YAML

        doc = yaml.safe_load(raw)
    else:
        doc = json.loads(raw)
    if not isinstance(doc, dict):
        raise TelemetryError(
            f"{CONTRACTS[contract_id][0]} parses as a {type(doc).__name__}, not a mapping: a contract is a document"
        )
    return doc