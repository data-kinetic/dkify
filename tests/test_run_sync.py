"""The two run-sync wire versions, and the schema that defines v2. [NOLOG]

`dk.run.v2` was referenced as a const by dk.run.sync.v2.json and
dk.execution.result.v2.json — here and in Carbon — while no file defined it. So the v2
payload execution/worker.py emitted was never validated against anything. See #181.
"""
import pytest

# ---------- v2 wire (issue #181) ----------

def _run(**over):
    base = {"run_id": "r1", "command": "dk-plan", "kind": "command", "outcome": "done",
            "dry_run": False, "revision": 1, "attempt": 1, "gates": [], "files_touched": []}
    return {**base, **over}


@pytest.mark.parametrize("version,run_schema,sync,command", [
    (1, "dk.run.v1", "dk.run.sync.v1", "dk.plan"),
    (2, "dk.run.v2", "dk.run.sync.v2", "dk-plan"),
])
def test_each_wire_version_is_built_for_itself(version, run_schema, sync, command):
    """The projection is built FOR the version it will be validated against.

    It used to be built as v1 — dotting the command — validated against the v1 schema,
    and then patched: `schema` overwritten and `command` re-dashed. The command made a
    round trip and the object that left was validated against nothing. See #181.
    """
    from dkify.run_sync import envelope, project_sync_run

    projected = project_sync_run(_run(), version=version)
    assert projected["schema"] == run_schema
    assert projected["command"] == command
    assert envelope(projected, binding="b", version=version)["schema"] == sync


def test_the_v2_schema_on_disk_is_what_the_code_builds():
    """schemas/dk.run.v2.json was extracted from the four inline copies that already
    agreed — two here, two in Carbon. If the builder and the file drift, the const
    references in dk.run.sync.v2.json and dk.execution.result.v2.json point at a lie."""
    import json
    from pathlib import Path

    from dkify.run_sync import run_projection_schema

    built = run_projection_schema(2)
    on_disk = json.loads((Path(__file__).resolve().parents[1] / "schemas/dk.run.v2.json").read_text())
    keys = ("type", "required", "additionalProperties", "properties")
    assert {k: built.get(k) for k in keys} == {k: on_disk.get(k) for k in keys}


def test_either_spelling_normalises_to_the_version_it_is_built_for():
    """Input spelling is not the caller's problem; the wire version decides.

    A ledger command is dashed, but a v1 record read back is dotted, and both reach this
    projection. Normalising per version is what lets v1 stay producible while v2 is
    canonical — the alternative was the caller tracking which spelling it held.
    """
    from dkify.run_sync import project_sync_run

    for given in ("dk-plan", "dk.plan"):
        assert project_sync_run(_run(command=given), version=1)["command"] == "dk.plan"
        assert project_sync_run(_run(command=given), version=2)["command"] == "dk-plan"


@pytest.mark.parametrize("outcome", ["config_error", "auth_error"])
def test_config_and_auth_error_project_onto_failed_on_the_wire(outcome):
    """Minor 8 (DK-OS PR 3): `config_error`/`auth_error` are new LOCAL outcomes, not
    additions to the frozen wire enum (`WIRE_OUTCOMES`). They project onto "failed" the
    same way `done_with_findings` projects onto "done" — see the comment in
    `project_sync_run`."""
    from dkify.run_sync import WIRE_OUTCOMES, project_sync_run

    assert outcome not in WIRE_OUTCOMES
    projected = project_sync_run(_run(outcome=outcome))
    assert projected["outcome"] == "failed"


@pytest.mark.parametrize("version", [1, 2])
def test_discarded_projects_onto_cancelled_on_the_wire(version):
    """#256: `discarded` (`implement recover --discard`) is a local outcome newer than the
    frozen wire enum. It goes out as "cancelled", never as a validation error."""
    from dkify.run_sync import WIRE_OUTCOMES, project_sync_run

    assert "discarded" not in WIRE_OUTCOMES
    assert project_sync_run(_run(outcome="discarded"), version=version)["outcome"] == "cancelled"


@pytest.mark.parametrize("version", [1, 2])
def test_dependency_unmet_projects_onto_cancelled_on_the_wire(version):
    """#252: `dependency_unmet` (a `--keep-going` batch did not launch the task) is newer
    than the frozen wire enum. Nothing ran and nothing landed: it goes out as "cancelled"."""
    from dkify.run_sync import WIRE_OUTCOMES, project_sync_run

    assert "dependency_unmet" not in WIRE_OUTCOMES
    assert project_sync_run(_run(outcome="dependency_unmet"), version=version)["outcome"] == "cancelled"


def test_the_v2_schema_itself_refuses_a_dotted_command():
    """Normalisation is a convenience; the pattern is the guarantee. If anything ever
    hands the validator a dotted command under v2, it must not pass — that is what was
    missing when `dk.run.v2` had no schema at all."""
    from dkify.run_sync import _validate, run_projection_schema

    payload = _run(command="dk.plan", schema="dk.run.v2", files_touched_count=0)
    payload.pop("files_touched")
    errors = _validate(payload, run_projection_schema(2))
    assert any("command" in e for e in errors), errors
