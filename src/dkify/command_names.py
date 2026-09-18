"""Canonical dk command identifiers and explicit v1 wire translation."""
from __future__ import annotations

import re


def normalize_command(value: str) -> str:
    candidate = value.strip().lstrip("/")
    if candidate.startswith("dk."):
        candidate = "dk-" + candidate[3:].replace(".", "-")
    elif not candidate.startswith("dk-"):
        candidate = "dk-" + candidate
    if not re.fullmatch(r"dk-[a-z][a-z0-9-]*", candidate):
        raise ValueError(f"Invalid dk command: {value}")
    return candidate


def to_v1_command(value: str) -> str:
    return "dk." + normalize_command(value)[3:]


def from_v1_command(value: str) -> str:
    return normalize_command(value)
