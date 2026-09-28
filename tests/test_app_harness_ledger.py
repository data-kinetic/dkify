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


# ---------- the contract invariant (contracts/ledger-app-command-ids.md, T022) ----------

def test_every_surface_honours_the_ledger_contract_for_an_app_id(scaffold_factory, monkeypatch, capsys):
    """Drive `dataset-onboard` through every surface the contract names, with a
    `normalize_command` that raises on any input the registry does not own as core.

    Each surface succeeds, or refuses as the contract says, and no ledger reader raises
    (FR-009, FR-028, FR-029, SC-009).
    """
    import stat

    from typer.testing import CliRunner

    from dkify import operational_sync, routing, runs_cli
    from dkify.agents import INTEGRATIONS
    from dkify.cli import app
    from dkify.command_registry import (APP_COMMAND_LOCAL_ONLY, CORE, Registry)
    from dkify.config import migrate
    from dkify.execution.contract import _admit
    from dkify.pipeline import auto
    from dkify.runtime.invoke import run_headless
    from dkify.tags.model import Budget, TagFile
    from dkify.tags.budgets import max_workers
    from dkify.telemetry.exporter import export_run

    root = scaffold_factory(profile="dev", agents=("claude",))
    make_harness(root, "dataset")
    runner = CliRunner()

    # The guard: normalize_command may only ever see what the registry owns as core.
    registry = Registry.build(root)
    core_ids = registry.ids(CORE)
    seen = []

    def guard(value):
        seen.append(value)
        candidate = value.strip().lstrip("/")
        result = normalize_command(value)
        if not (candidate.startswith(("dk-", "dk.")) or candidate in registry.core_verbs) \
                or result not in core_ids:
            raise AssertionError(f"normalize_command saw {value!r}, which core does not own")
        return result

    for module in ("dkify.command_names", "dkify.command_registry", "dkify.commands"):
        monkeypatch.setattr(f"{module}.normalize_command", guard)

    # 1. runtime.invoke with a fake agent: one run, recorded as dataset-onboard.
    stub = root / "stub-agent"
    stub.write_text('''#!/usr/bin/env python3
import json, re, sys
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
command = re.search(r'"command": "([^"]+)"', prompt).group(1)
json.dump({"ok": True, "outcome": "done", "command": command}, open(path, "w"))
print(json.dumps({"session_id": "s", "num_turns": 1}))
''')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))
    ledger = Ledger(root)
    parent = Run("parent", "dk-auto", outcome="done", ended_at=utc_now())
    ledger.save(parent, export=False)
    done = run_headless("claude", "dataset-onboard", project_root=root, parent_run_id="parent",
                        finalize_export=False)
    assert done.run.command == "dataset-onboard" and done.run.outcome == "done"

    # 2. Ledger save, index and latest: stored and found verbatim.
    assert _stored(root, done.run.run_id) == "dataset-onboard"
    assert [r["command"] for r in ledger.index() if r["run_id"] == done.run.run_id] == ["dataset-onboard"]
    assert ledger.latest(command="dataset-onboard")["run_id"] == done.run.run_id
    assert json.loads(ledger.result_path(done.run.run_id).read_text())["command"] == "dataset-onboard"

    # 3. `runs list --command`.
    listed = runner.invoke(runs_cli.runs_app, ["list", "--command", "dataset-onboard", "--json"])
    assert listed.exit_code == 0, listed.output
    assert [r["command"] for r in json.loads(listed.stdout)] == ["dataset-onboard"]

    # 4. The auto and conductor status reads.
    assert "dataset-onboard" in auto._completed(ledger, "parent")
    assert auto._latest_attempt(ledger, "parent", "dataset-onboard")["run_id"] == done.run.run_id
    for group in ("auto", "conductor"):
        shown = runner.invoke(app, [group, "status", "parent"])
        assert shown.exit_code == 0, (group, shown.output)

    # 5. operational_sync.enqueue withholds it; sync() counts it.
    binding = {"repository_id": "r", "workspace_id": "w", "org_id": "o", "api_base": "https://x",
               "profile": "p", "state": "registered"}
    monkeypatch.setattr(operational_sync, "load_binding", lambda *a, **k: binding)
    assert operational_sync.enqueue(root, done.run, detach=False) is False
    report = operational_sync.sync(root)
    assert report["withheld_by"] == {APP_COMMAND_LOCAL_ONLY: 1}

    # 6. Telemetry export withholds it by name.
    from dkify.config import write_config
    write_config(root, {"telemetry": {"enabled": True, "org_id": "acme", "events": {"enabled": True}}})
    capsys.readouterr()
    assert export_run(done.run, root, detach=False) == 0
    assert APP_COMMAND_LOCAL_ONLY in capsys.readouterr().err

    # 7. routing._canonical: kept as written, the default route.
    assert routing._canonical("dataset-onboard") == "dataset-onboard"

    # 8. tags/model._command_matches: matched as written.
    tags = TagFile(project_root=root, budgets=[Budget(id="PARLL", title="t", enforcement="hard",
                                                       limits={"max_workers": 2},
                                                       applies_to=("dataset-onboard",))])
    assert max_workers(tags, 8, command="dataset-onboard") == 2

    # 9. config/migrate.normalize_command_ids: not rewritten.
    pipeline = root / ".dk/pipelines/auto.yaml"
    pipeline.write_text("phases:\n  - command: dataset-onboard\n")
    assert migrate.normalize_command_ids(root) == []
    assert pipeline.read_text() == "phases:\n  - command: dataset-onboard\n"

    # 10. runs submit: refused locally, exit 2, no network.
    monkeypatch.setattr(runs_cli, "call", lambda *a, **k: pytest.fail("HTTP call made"))
    submitted = runner.invoke(runs_cli.runs_app, ["submit", "dataset-onboard", "--work-item", "x"])
    assert submitted.exit_code == 2 and APP_COMMAND_LOCAL_ONLY in submitted.output

    # 11. execution/contract._admit: the named refusal, not an enum miss.
    with pytest.raises(ValueError, match=APP_COMMAND_LOCAL_ONLY):
        _admit("dataset-onboard")

    # The invariant held throughout, and the ledger still reads after the harness is gone.
    assert not any(v.strip().lstrip("/").startswith("dataset") for v in seen)
    shutil.rmtree(root / "harness")
    assert [r["command"] for r in Ledger(root).index() if r["run_id"] == done.run.run_id] == ["dataset-onboard"]
    assert Ledger(root).load(done.run.run_id)["command"] == "dataset-onboard"
