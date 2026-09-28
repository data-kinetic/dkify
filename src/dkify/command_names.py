"""Canonical dk command identifiers and explicit v1 wire translation."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dkify.command_registry import Registry


def normalize_command(value: str) -> str:
    candidate = value.strip().lstrip("/")
    if candidate.startswith("dk."):
        candidate = "dk-" + candidate[3:].replace(".", "-")
    elif not candidate.startswith("dk-"):
        candidate = "dk-" + candidate
    if not re.fullmatch(r"dk-[a-z][a-z0-9-]*", candidate):
        raise ValueError(f"Invalid dk command: {value}")
    return candidate


def command_id(value: str, registry: "Registry", *, strict: bool = True) -> str:
    """Resolve any command ID through the command registry (spec 015 FR-031).

    Core spellings (`dk-plan`, `dk.plan`, `plan`) go through `normalize_command`; a
    registered app or pack ID comes back verbatim; a pack's legacy dotted ID becomes its
    dashed ID. Ownership comes from the registry, never from the string's shape, so a
    dashed app ID never reaches `normalize_command` and is never rewritten to `dk-<id>`.

    An unknown ID raises `ValueError` when `strict` (writers refuse it) and is returned
    verbatim otherwise (readers keep what was stored).
    """
    resolution = registry.resolve(value)
    if resolution.owner is None and strict:
        raise ValueError(f"Unknown command: {value}")
    return resolution.id


def to_v1_command(value: str) -> str:
    """`dk-plan` -> `dk.plan`. The v1 WIRE spelling, not a deprecated alias.

    The execution contract and the run-sync payload are versioned formats that say
    `dk.plan`, and they are not wrong to — a wire format does not get to change
    spelling because the CLI did. This is the boundary translation, and it exists in
    exactly one direction because the inbound direction is `normalize_command`.
    """
    return "dk." + normalize_command(value)[3:]


# THERE IS NO `from_v1_command`, and that is deliberate. It existed, it was a
# one-line alias for `normalize_command`, and nothing but its own test ever called
# it. Two public names for one function is how a codebase ends up with callers that
# disagree about which is canonical — and `dkify.commands` already re-exports this
# pair as `canonical_name` / `legacy_name` for the catalog's callers, which is four
# names for two operations. Reading a v1 command id is `normalize_command`, because
# reading ANY command id is `normalize_command`; that is the whole point of it.
