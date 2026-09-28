"""App command IDs in the local ledger (spec 015 US-7, FR-009, FR-028, FR-034).

Ownership comes from the command registry. Readers keep an ID the registry does not own
exactly as it was stored and never raise; a dashed app ID never reaches
`normalize_command`, so it is never rewritten to `dk-<id>`. [NOLOG]
"""
from __future__ import annotations

import json
import shutil

import pytest
import yaml

from dkify.command_names import normalize_command
from dkify.ledger import Ledger, Run, utc_now
from dkify.store.db import open_store
from tests.app_harness_fixtures import make_harness


def _install_pack(root, slug, commands):
    """An installed pack the wheel does not ship: `.dk/packs/<slug>/pack.yaml`."""
    config = root / ".dk/config.yaml"
    cfg = yaml.safe_load(config.read_text()) if config.exists() else {"name": "demo"}
    cfg["packs"] = [*(cfg.get("packs") or []), slug]
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(yaml.safe_dump(cfg))
    pack = root / ".dk/packs" / slug / "pack.yaml"
    pack.parent.mkdir(parents=True)
    pack.write_text(yaml.safe_dump({"slug": slug, "commands": [{"name": c} for c in commands]}))


@pytest.fixture
def guarded(monkeypatch):
    """`normalize_command`, raising on the one value it must never see."""
    def guard(value):
        if value.strip().lstrip("/") in ("dataset-onboard", "dataset.onboard"):
            raise AssertionError(f"normalize_command saw the app ID {value!r}")
        return normalize_command(value)

    monkeypatch.setattr("dkify.command_names.normalize_command", guard)
    monkeypatch.setattr("dkify.command_registry.normalize_command", guard)
    return guard


def _stored(root, run_id):
    with open_store(root) as con:
        return con.execute("SELECT command FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]


def _save(root, run_id, command):
    Ledger(root).save(Run(run_id, command, outcome="done", ended_at=utc_now()), export=False)


def test_an_app_run_is_stored_indexed_and_found_verbatim(tmp_path, guarded):
    make_harness(tmp_path, "dataset")
    _save(tmp_path, "r1", "dataset-onboard")
    ledger = Ledger(tmp_path)
    assert _stored(tmp_path, "r1") == "dataset-onboard"
    assert [r["command"] for r in ledger.index()] == ["dataset-onboard"]
    assert ledger.load("r1")["command"] == "dataset-onboard"
    assert json.loads(ledger.run_path("r1").read_text())["command"] == "dataset-onboard"
    index_line = json.loads(ledger.index_path.read_text().splitlines()[0])
    assert index_line["command"] == "dataset-onboard"
    assert ledger.latest(command="dataset-onboard")["run_id"] == "r1"
    assert ledger.latest(command="dk-dataset-onboard") is None


def test_a_stored_legacy_pack_id_is_found_by_both_spellings_and_never_rewritten(tmp_path):
    _install_pack(tmp_path, "cap", ["cap.setup"])
    _save(tmp_path, "old", "cap.setup")
    ledger = Ledger(tmp_path)
    assert ledger.latest(command="cap.setup")["run_id"] == "old"
    assert ledger.latest(command="cap-setup")["run_id"] == "old"
    assert [r["command"] for r in ledger.index()] == ["cap.setup"]
    assert ledger.load("old")["command"] == "cap.setup"
    assert _stored(tmp_path, "old") == "cap.setup"


def test_a_run_of_a_deleted_harness_reads_back_verbatim(tmp_path, guarded):
    make_harness(tmp_path, "dataset")
    _save(tmp_path, "r1", "dataset-onboard")
    shutil.rmtree(tmp_path / "harness")
    ledger = Ledger(tmp_path)
    assert [r["command"] for r in ledger.index()] == ["dataset-onboard"]
    assert ledger.load("r1")["command"] == "dataset-onboard"
    assert ledger.latest(command="dataset-onboard")["run_id"] == "r1"
    assert ledger.children("nobody") == []


def test_an_imported_payload_keeps_an_unregistered_id(tmp_path, guarded):
    """A worktree receipt or archive recovery of an app run the registry does not know."""
    Ledger(tmp_path).import_payload(
        {"run_id": "w1", "command": "dataset-onboard", "outcome": "done"}, source="worktree")
    assert _stored(tmp_path, "w1") == "dataset-onboard"
    assert Ledger(tmp_path).index()[0]["command"] == "dataset-onboard"


@pytest.mark.parametrize(("written", "read"), [
    ("dk.plan", "dk-plan"),
    ("plan", "dk-plan"),
    ("dk-implement", "dk-implement"),
    # Not in the catalog, but in the dk namespace: the legacy rewrite still applies.
    ("dk.review", "dk-review"),
    ("dk-refinement-adopt", "dk-refinement-adopt"),
])
def test_core_and_dk_namespace_spellings_read_as_before(tmp_path, written, read):
    _save(tmp_path, "c1", written)
    ledger = Ledger(tmp_path)
    assert ledger.index()[0]["command"] == read
    assert ledger.load("c1")["command"] == read
    assert ledger.latest(command=read)["run_id"] == "c1"


def test_pipeline_reads_resolve_through_the_registry(tmp_path, guarded):
    """The auto and clarification reads compare stored IDs without rewriting an app ID."""
    from dkify.pipeline import auto, clarification

    make_harness(tmp_path, "dataset")
    ledger = Ledger(tmp_path)
    for rid, command in (("p", "dk-auto"), ("a", "dataset-onboard"), ("c", "dk.clarify")):
        ledger.save(Run(rid, command, parent_run_id=None if rid == "p" else "p",
                        outcome="done", ended_at=utc_now()), export=False)
    assert set(auto._completed(ledger, "p")) >= {"dataset-onboard", "dk-clarify"}
    assert auto._latest_attempt(ledger, "p", "dataset-onboard")["run_id"] == "a"
    assert clarification.unresolved(ledger, "p") is None
