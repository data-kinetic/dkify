#!/usr/bin/env python3
"""Read-only maintainer measurement; never installed or called by dkify upgrade.

Count exactly the budget gate's nonblank physical Python lines, including comments,
strings and packaged Python. Reclaim candidates are gross sizes, not approved or
achievable savings. No imports of measured code, subprocesses or network access.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path

BUDGET_PATH = "tests/acceptance/test_budgets.py"


def read_budget(source: str) -> int:
    """Read the gate's literal without importing pytest or executing repository code."""
    values = [node.value for node in ast.parse(source).body
              if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "CORE_LINES" for target in node.targets)]
    if len(values) != 1 or not isinstance(values[0], ast.Constant):
        raise ValueError("expected exactly one literal CORE_LINES assignment in budget gate")
    value = values[0].value
    if type(value) is not int or value < 0:
        raise ValueError("CORE_LINES must be a nonnegative integer")
    return value


def measure(root: Path, *, reclaim: tuple[str, ...] = (), planned_lines: int = 0) -> dict:
    """Return a deterministic snapshot and explicitly hypothetical allocation."""
    if type(planned_lines) is not int or planned_lines < 0:
        raise ValueError("planned lines must be a nonnegative integer")
    root = root.resolve()
    source = root / "src/dkify"
    if not source.is_dir():
        raise ValueError("repository has no src/dkify directory")
    budget_bytes = (root / BUDGET_PATH).read_bytes()
    budget = read_budget(budget_bytes.decode("utf-8"))
    modules = []
    for path in sorted(source.rglob("*.py")):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError(f"symlinked Python source is not measurable: {path.relative_to(root)}")
        content = path.read_bytes()
        lines = content.decode("utf-8").splitlines()
        modules.append({"path": path.relative_to(root).as_posix(),
                        "nonblank_lines": sum(bool(line.strip()) for line in lines),
                        "physical_lines": len(lines), "sha256": hashlib.sha256(content).hexdigest()})
    if not modules:
        raise ValueError("repository has no core Python files")
    by_path = {row["path"]: row for row in modules}
    candidates = sorted(set(reclaim))
    unknown = sorted(set(candidates) - by_path.keys())
    if unknown:
        raise ValueError("unmeasured reclaim paths: " + ", ".join(unknown))
    total = sum(row["nonblank_lines"] for row in modules)
    gross = sum(by_path[path]["nonblank_lines"] for path in candidates)
    snapshot = {"budget": budget, "budget_sha256": hashlib.sha256(budget_bytes).hexdigest(), "modules": modules}
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"schema": "dk.upgrade.footprint.v1", **snapshot, "snapshot_sha256": digest,
            "total_nonblank_lines": total, "headroom_lines": budget - total,
            "within_budget": total <= budget,
            "projection": {"status": "hypothetical-not-approved", "planned_lines": planned_lines,
                           "reclaim_paths": candidates, "gross_candidate_lines": gross,
                           "projected_lines_if_fully_removed": total - gross + planned_lines,
                           "headroom_if_fully_removed": budget - total + gross - planned_lines}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="dkify checkout to measure (defaults to this script's checkout)")
    parser.add_argument("--reclaim", action="append", default=[], metavar="PATH",
                        help="core file to measure as a hypothetical removal; repeatable, no files change")
    parser.add_argument("--planned-lines", type=int, default=0,
                        help="hypothetical new core lines; does not authorize an allocation")
    parser.add_argument("--json", action="store_true", help="print the complete deterministic measurement as JSON")
    args = parser.parse_args(argv)
    try:
        report = measure(args.root, reclaim=tuple(args.reclaim), planned_lines=args.planned_lines)
    except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"Core: {report['total_nonblank_lines']} / {report['budget']} nonblank Python lines; "
              f"headroom {report['headroom_lines']}")
        print(f"Snapshot SHA-256: {report['snapshot_sha256']}")
        for row in sorted(report["modules"], key=lambda row: (-row["nonblank_lines"], row["path"])):
            print(f"{row['nonblank_lines']:5}  {row['path']}")
        projection = report["projection"]
        if args.reclaim or args.planned_lines:
            print(f"Hypothetical only: {projection['projected_lines_if_fully_removed']} lines, "
                  f"{projection['headroom_if_fully_removed']} headroom if candidates fully removed; "
                  "integration replacements still count; owner approval required")
    return 0 if report["within_budget"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
