"""Bench-suite loader. Validates .dk/bench/cases/<id>/case.yaml against the contract."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class SuccessCheck:
    cmd: str
    must_exit: int
    timeout_s: int = 60


@dataclass(frozen=True)
class CaseBudget:
    max_turns: int
    max_seconds: int


@dataclass(frozen=True)
class BenchCase:
    id: str
    kind: str
    prompt: str
    allowed_paths: tuple[str, ...]
    success: tuple[SuccessCheck, ...]
    budget: CaseBudget
    initial_tree: Path
    solution_tree: Path | None = None


class BenchSuiteError(ValueError):
    pass


def load_case(case_dir: Path) -> BenchCase:
    case_yaml = case_dir / "case.yaml"
    if not case_yaml.is_file():
        raise BenchSuiteError(f"missing {case_yaml}")
    raw: dict[str, Any] = yaml.safe_load(case_yaml.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise BenchSuiteError(f"{case_yaml}: top level must be a mapping")
    for required in ("id", "kind", "prompt", "allowed_paths", "success", "budget"):
        if required not in raw:
            raise BenchSuiteError(f"{case_yaml}: missing {required}")

    success = tuple(
        SuccessCheck(
            cmd=str(s["cmd"]),
            must_exit=int(s.get("must_exit", 0)),
            timeout_s=int(s.get("timeout_s", 60)),
        )
        for s in raw["success"]
    )
    budget = CaseBudget(
        max_turns=int(raw["budget"]["max_turns"]),
        max_seconds=int(raw["budget"]["max_seconds"]),
    )
    initial = case_dir / "initial"
    if not initial.is_dir():
        raise BenchSuiteError(f"missing {initial}")
    solution = case_dir / "solution"
    return BenchCase(
        id=str(raw["id"]),
        kind=str(raw["kind"]),
        prompt=str(raw["prompt"]),
        allowed_paths=tuple(str(p) for p in raw["allowed_paths"]),
        success=success,
        budget=budget,
        initial_tree=initial,
        solution_tree=solution if solution.is_dir() else None,
    )


def load_suite(suite_dir: Path) -> list[BenchCase]:
    if not suite_dir.is_dir():
        return []
    return [
        load_case(case_dir)
        for case_dir in sorted(suite_dir.iterdir())
        if case_dir.is_dir() and (case_dir / "case.yaml").is_file()
    ]
