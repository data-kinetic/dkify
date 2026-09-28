"""App harnesses: app-owned tooling declared at `harness/<name>/harness.yaml` (spec 015).

Read-only. This package parses, validates and plans; it imports no scaffold writer and
never writes under `harness/`. [NOHRN]
"""
from __future__ import annotations

from dkify.app_harness.discover import discover, register, vanished_owners
from dkify.app_harness.model import AppHarness, HarnessCli, HarnessError, Skill
from dkify.app_harness.plan import build_app_plan, collisions, override_warnings
from dkify.app_harness.validate import check_document, requires_error, validate_harness

__all__ = [
    "AppHarness",
    "HarnessCli",
    "HarnessError",
    "Skill",
    "build_app_plan",
    "check_document",
    "collisions",
    "discover",
    "override_warnings",
    "register",
    "requires_error",
    "validate_harness",
    "vanished_owners",
]
