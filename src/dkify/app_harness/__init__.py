"""App harnesses: app-owned tooling declared at `harness/<name>/harness.yaml` (spec 015).

Read-only. This package parses, validates and plans; it imports no scaffold writer and
never writes under `harness/`. [NOHRN]
"""
from __future__ import annotations

from dkify.app_harness.model import AppHarness, HarnessCli, HarnessError, Skill
from dkify.app_harness.validate import check_document, requires_error, validate_harness

__all__ = [
    "AppHarness",
    "HarnessCli",
    "HarnessError",
    "Skill",
    "check_document",
    "requires_error",
    "validate_harness",
]
