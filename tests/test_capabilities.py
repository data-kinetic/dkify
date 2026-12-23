"""The capability ledger stays honest: every test it names exists, and nothing is green
without a test behind it."""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LEDGER = REPO / "capabilities.toml"
STATUSES = {"green", "red", "planned"}
STAGE = re.compile(r"^(L(?:[0-9]|1[0-3])|C[1-5]?|R[1-5]?)$")


def ledger() -> dict[str, dict]:
    return tomllib.loads(LEDGER.read_text())


def collect_ids(path: Path) -> set[str]:
    """`name` and `Class::name` for every test function in a file."""
    tree = ast.parse(path.read_text(), str(path))
    found = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            found.add(node.name)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test"):
                    found.add(f"{node.name}::{item.name}")
    return found


def test_every_row_is_well_formed():
    rows = ledger()
    assert rows
    for name, row in rows.items():
        assert row.get("status") in STATUSES, name
        assert STAGE.match(str(row.get("stage", ""))), f"{name}: bad stage {row.get('stage')!r}"
        assert isinstance(row.get("tests"), list), name
        assert set(row) <= {"status", "stage", "tests", "notes"}, f"{name}: unknown fields {set(row)}"
        if row["status"] == "red":
            assert row.get("notes"), f"{name} is red: say what is missing in notes"


def test_every_listed_test_exists():
    cache: dict[Path, set[str]] = {}
    missing = []
    for name, row in ledger().items():
        for node in row["tests"]:
            file, _, rest = node.partition("::")
            path = REPO / file
            if not path.is_file():
                missing.append(f"{name}: {node} (no file)")
                continue
            ids = cache.setdefault(path, collect_ids(path))
            if rest.split("[", 1)[0] not in ids:
                missing.append(f"{name}: {node}")
    assert not missing, "ledger names tests that do not exist:\n" + "\n".join(missing)


def test_green_rows_have_tests():
    bare = [name for name, row in ledger().items() if row["status"] == "green" and not row["tests"]]
    assert not bare, f"green without a proving test: {bare}"
