"""The two run-sync wire versions, and the schema that defines v2. [NOLOG]

`dk.run.v2` was referenced as a const by dk.run.sync.v2.json and
dk.execution.result.v2.json — here and in Carbon — while no file defined it. So the v2
payload execution/worker.py emitted was never validated against anything. See #181.
"""
from uuid import NAMESPACE_URL, uuid5

import pytest

from dkify.run_sync import content_hash, envelope, project_sync_run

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


# ---------- the recurrence key (#483, R8) ----------

def _section(tasks):
    body = {"slug": "030-dkv3-fortnight", "number": 30, "hashes": {"spec": None, "plan": None, "tasks": tasks},
            "graph": None, "stage_status": None}
    return {**body, "content_hash": content_hash(body)}


@pytest.mark.parametrize("feature", [None, _section("sha256:" + "0" * 64)])
def test_recurrence_zero_derives_the_key_exactly_as_before(feature):
    run = project_sync_run(_run(), version=2)
    keyed = content_hash(run) if feature is None else content_hash([run, feature])
    before = str(uuid5(NAMESPACE_URL, "b" + keyed))
    assert envelope(run, binding="b", version=2, feature=feature)["mutation_id"] == before
    assert envelope(run, binding="b", version=2, feature=feature, recurrence=0)["mutation_id"] == before


@pytest.mark.parametrize("feature", [None, _section("sha256:" + "0" * 64)])
def test_a_recurrence_gets_its_own_key_and_nothing_else_changes(feature):
    run = project_sync_run(_run(), version=2)
    first = envelope(run, binding="b", version=2, feature=feature)
    again = envelope(run, binding="b", version=2, feature=feature, recurrence=2)
    assert again["mutation_id"] == str(uuid5(NAMESPACE_URL, "b" + content_hash([run, feature, {"recurrence": 2}])))
    assert again["mutation_id"] != first["mutation_id"]
    assert envelope(run, binding="b", version=2, feature=feature, recurrence=3)["mutation_id"] != again["mutation_id"]
    # The count is in the key only: the bytes DK-OS stores are the first envelope's.
    assert {k: v for k, v in again.items() if k != "mutation_id"} == {
        k: v for k, v in first.items() if k != "mutation_id"}


@pytest.mark.parametrize("recurrence", [-1, 1.0, True, "1"])
def test_recurrence_must_be_a_non_negative_int(recurrence):
    with pytest.raises(ValueError, match="recurrence"):
        envelope(project_sync_run(_run(), version=2), binding="b", version=2, recurrence=recurrence)
