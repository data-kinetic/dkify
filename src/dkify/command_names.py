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


def recorded_command_id(value: str, registry: "Registry") -> str:
    """How a reader spells a stored command ID (spec 015 FR-028). Never raises.

    A core spelling reads as its core ID (`dk.plan` -> `dk-plan`), and any other `dk-*` or
    `dk.*` value keeps `normalize_command`'s legacy rewrite, as the ledger always applied it
    (`dk.review` -> `dk-review`). Everything else is kept exactly as written: an app or pack
    ID, a pack's legacy dotted ID (`cap.setup` is never rewritten), the ID of a harness
    since deleted. None of those reaches `normalize_command`, so none becomes `dk-<id>`.
    """
    from dkify.command_registry import CORE

    resolution = registry.resolve(value)
    if resolution.owner == CORE:
        return resolution.id
    if resolution.owner is None and value.strip().lstrip("/").startswith(("dk-", "dk.")):
        try:
            return normalize_command(value)
        except ValueError:
            pass
    return value


def same_command(a: str, b: str, registry: "Registry") -> bool:
    """Whether two spellings name one command. Never raises.

    Each side is its resolved ID, so a legacy alias matches the ID the registry maps it to
    (`cap.setup` finds a `cap-setup` run and the reverse); a value the registry does not
    own matches only its own `recorded_command_id`.
    """
    return _match_key(a, registry) == _match_key(b, registry)


def _match_key(value: str, registry: "Registry") -> str:
    resolution = registry.resolve(value)
    return resolution.id if resolution.known else recorded_command_id(value, registry)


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
