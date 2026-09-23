"""The PR-1 roster as a test fixture, independent of the shipped scaffold. [TESTE]"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

from dkd.config import DistributorConfig

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ROSTER_PATH = FIXTURES / "roster.yaml"
SAMPLE_TASKS_PATH = FIXTURES / "sample-tasks.md"

#: by_task_kind in roster.yaml, restated so a test can say what it expects.
KIND_ROUTES = {
    "setup": "flash", "test": "flash", "code": "sonnet",
    "refactor": "opus", "docs": "docs", "review": "judge",
}

#: The kind every row of sample-tasks.md must get, and so the alias it must route to.
SAMPLE_KINDS = {
    "T001": "setup", "T002": "code", "T003": "code", "T004": "code",
    "T005": "code", "T006": "test", "T007": "refactor", "T008": "docs",
    "T009": "test", "T010": "docs", "T011": "code",
}

#: The allocator rules the PR-1 scaffold ships: mirror by_task_kind, plus opus on
#: high complexity or risk.
MIRROR_RULES = [
    {"alias": "opus", "when": {"complexity": "high"}},
    {"alias": "opus", "when": {"risk": "high"}},
    {"alias": "flash", "when": {"kind": "setup"}},
    {"alias": "flash", "when": {"kind": "test"}},
    {"alias": "docs", "when": {"kind": "docs"}},
    {"alias": "opus", "when": {"kind": "refactor"}},
    {"alias": "sonnet", "when": {"kind": "code"}},
]


def roster_raw() -> dict[str, Any]:
    return copy.deepcopy(yaml.safe_load(ROSTER_PATH.read_text(encoding="utf-8")))


def roster(raw: dict[str, Any] | None = None) -> DistributorConfig:
    return DistributorConfig.from_dict(raw if raw is not None else roster_raw())
