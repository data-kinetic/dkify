"""The leak rule and its network inventory.

Split out of `test_marketplace_leak.py` when the marketplace command group left: the rule and the inventory are about
content leaving dkify, not about authoring a marketplace, and they outlive the group.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from dkify import leak

PRIVATE = {"kind": "plugin", "visibility": "private", "scope": None, "source": "data-kinetic/dkify-marketplace-private"}


@pytest.mark.parametrize("record,destination,ok", [
    ("core", "data-kinetic/anything", True),
    ({"kind": "app"}, "data-kinetic/anything", True),
    ({**PRIVATE, "visibility": "public"}, "someone/else", True),
    (PRIVATE, "https://github.com/Data-Kinetic/dkify-marketplace-private.git", True),  # same source
    (PRIVATE, "data-kinetic/dkify-plugins", False),                                    # public destination
    ({**PRIVATE, "scope": "customer:acme", "source": "dkp/stryker-harnesses"}, "data-kinetic/dkify-marketplace-private", False),
    ({**PRIVATE, "visibility": "unknown"}, "data-kinetic/dkify-marketplace-private", False),
    (None, "data-kinetic/anything", False),                                             # fails closed
])
def test_leak_rule(record, destination, ok):
    assert leak.allowed(record, destination).allowed is ok


def test_leak_refusal_names_owner_and_kind_only():
    rec = {**PRIVATE, "scope": "customer:acme", "owner": "harness:gt"}
    verdict = leak.allowed(rec, "data-kinetic/dkify-plugins")
    assert leak.withheld("run-1", "dk-os", rec, verdict) == "withheld run-1 from dk-os: harness:gt (customer:acme scope)"
    assert leak.withheld("run-2", "dk-os", None, leak.allowed(None, "x")) == "withheld run-2 from dk-os: unowned (source unknown)"


def test_leak_classify_from_the_rendered_from_record(tmp_path):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk/.sync.json").write_text(json.dumps({
        "files": {".claude/skills/demo-setup/SKILL.md": {"sha256": "x", "source": "plugin:demo:skills/setup/SKILL.md"}},
        "owners": {"plugin:demo": {**PRIVATE, "commands": {"demo-setup": "d"}}}}))
    assert leak.classify(tmp_path, command_id="dk-specify") == "core"
    assert leak.classify(tmp_path, command_id="demo-setup")["owner"] == "plugin:demo"
    assert leak.classify(tmp_path, command_id="ghost-run") is None
    assert leak.classify(tmp_path, rel=".dk/plugins/demo/demo.yaml")["visibility"] == "private"
    assert leak.classify(tmp_path, rel=".claude/skills/demo-setup/SKILL.md")["owner"] == "plugin:demo"


def test_every_network_module_is_inventoried():
    """A module under src/dkify that imports a network library must be listed in
    leak.NETWORK_MODULES, so a new outbound path cannot appear unclassified."""
    root = Path(__file__).resolve().parents[2] / "src" / "dkify"
    offenders = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text())
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
        if any(name in leak.NETWORK_IMPORTS or name.split(".")[0] in {"socket", "ssl", "requests", "httpx", "aiohttp", "urllib3"}
               for name in names):
            module = ".".join(path.relative_to(root).with_suffix("").parts)
            if module not in leak.NETWORK_MODULES:
                offenders.append(module)
    assert offenders == [], f"add these to leak.NETWORK_MODULES with their leak-rule classification: {offenders}"
