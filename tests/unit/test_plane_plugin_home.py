"""The plane plugin lives in data-kinetic/dk-harnesses (`plugins/plane`, since 2026-10-07; D006).
dkify's living pointers to it must say so: the ledger's notes, the README beside the captured
stage-status documents, the stage contract test and feature 001's CLI contract. The planted
violation is a pointer that names dkify-marketplace-private, where the plugin was first written.

What may still name the old repository: the leak rule and its test data (it stays a private source),
and dated records (decisions, research, briefs)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HOME = "data-kinetic/dk-harnesses"
OLD = "dkify-marketplace-private"
README = "tests/fixtures/stage-status/plane-plugin/README.md"
CONTRACT_TEST = "tests/unit/test_stage_contract.py"
CLI_CONTRACT = ".dk/specs/001-dkv3-port/contracts/cli.md"
LEDGER_ROWS = ("stage-evidence", "plane-stage-view")


def _pointers() -> dict[str, str]:
    """Each living pointer's text by where it is. A feature's records may be archived one day, so a
    file under .dk/specs/ that is gone is left out; the others must exist."""
    notes = tomllib.loads((REPO / "capabilities.toml").read_text(encoding="utf-8"))
    found = {f"capabilities.toml [{row}] notes": notes[row]["notes"] for row in LEDGER_ROWS}
    for rel in (README, CONTRACT_TEST, CLI_CONTRACT):
        path = REPO / rel
        if path.is_file() or not rel.startswith(".dk/specs/"):
            found[rel] = path.read_text(encoding="utf-8")
    return found


@pytest.mark.parametrize("where", [*(f"capabilities.toml [{r}] notes" for r in LEDGER_ROWS), README, CONTRACT_TEST,
                                   CLI_CONTRACT])
def test_living_pointers_name_dk_harnesses(where):
    text = _pointers().get(where)
    if text is None:
        return  # an archived feature record
    assert HOME in text, f"{where} does not say where the plane plugin lives ({HOME})"
    # The README alone may say where the documents were first captured, beside where they live now.
    if where != README:
        assert OLD not in text, f"{where} still names {OLD} as the plane plugin's home"


def test_the_readme_gives_the_path_the_plugin_keeps_the_documents_at():
    text = (REPO / README).read_text(encoding="utf-8")
    assert "plugins/plane/runtime/tests/stage/fixtures/stage-status/verified/" in text
    assert "dk_plugin_plane/stage/view.py" in text and "local/stageview.py" not in text
    assert text.index(HOME) < text.index(OLD)  # the home first, the provenance after


def test_the_ledger_states_the_plugins_exit_code():
    """dkplane exited 7 for a link-only push with an unlinked stage; the plugin as released exits 3."""
    note = tomllib.loads((REPO / "capabilities.toml").read_text(encoding="utf-8"))["plane-stage-view"]["notes"]
    assert "link-only exit 3" in note and "exit 7" not in note
