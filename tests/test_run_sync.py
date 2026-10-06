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


# ---------- byte identity under the dk.run.v3 fields (017, FR-016) [FROZN] [PRIVY] ----------

def v3_record_pair() -> tuple[dict, dict]:
    """A ledger record carrying every field 017 adds, and the same record without them.

    Built as a mapping, not a `Run`, so it exists before `TokenUsage` and `Run` grow the
    fields (T006). The stripped record is today's shape; every v1/v2 surface must turn
    both into the same bytes.
    """
    from datetime import UTC, datetime

    from dkify.ledger.schema import GateResult, Run, TokenUsage

    stripped = Run(
        run_id="2026-10-05T12-00-00Z-dk-implement-c857d0000001", command="dk-implement",
        agent="claude", model_alias="sonnet", model_id="claude-sonnet-5-5",
        feature="017-run-v3-context-mode", task_id="T004",
        started_at=datetime(2026, 10, 5, 12, 0, tzinfo=UTC),
        ended_at=datetime(2026, 10, 5, 12, 5, tzinfo=UTC), outcome="done",
        tokens=TokenUsage(prompt=1200, completion=300, thinking=40), turns=7,
        cost_actual_usd=0.42, files_touched=["src/a.py"], commit_sha="abc123",
        gates=[GateResult(name="pytest", command="pytest -q", exit_code=0, elapsed_ms=900)],
        result_channel="file", result={"ok": True},
    ).to_dict()
    full = {
        **stripped,
        "tokens": {**stripped["tokens"], "cache_read": 90000, "cache_write": 4000},
        "compactions": [{"at": "2026-10-05T12:03:00+00:00", "trigger": "auto",
                         "tokens_before": 150000, "tokens_after": 20000, "rereads_after": 3}],
        "extensions": [{"name": "context-mode", "version": "1.0.169", "patch_sha": None}],
        "agent_profile": None,
        "result": {**stripped["result"], "usage_source": "modelUsage"},
    }
    return full, stripped


def _project_v1(record):
    from dkify.run_sync import project_sync_run
    return project_sync_run(record, version=1)


def _project_v2(record):
    from dkify.run_sync import project_sync_run
    return project_sync_run(record, version=2)


def _scrub(record):
    from dkify.telemetry.project import scrub_run
    return scrub_run(record)


@pytest.mark.parametrize("surface", [
    pytest.param(_project_v1, id="v1"),
    pytest.param(_project_v2, id="v2"),
    pytest.param(_scrub, id="scrub_run"),
])
def test_new_run_fields_leave_v1_v2_and_telemetry_bytes_unchanged(surface):
    """FR-016, written red first: the v1/v2 run projections and the telemetry v1 scrub
    are byte-identical (RFC 8785) for a record with or without the dk.run.v3 fields. The
    worker's hosted `run` is the fourth surface, in tests/test_execution_worker.py."""
    from dkify.run_sync import canonical_bytes

    full, stripped = v3_record_pair()
    assert canonical_bytes(surface(full)) == canonical_bytes(surface(stripped))


# ---------- the dk.run.v3 run projection (017, FR-015/017/019) [FROZN] [VERSN] [ZVAL] ----------

def test_v3_schema_is_v2_plus_exactly_the_contracted_fields():
    """contracts/dk.run.v3.md: every other property is v2's, unchanged; `tokens` gains
    the two cache buckets; three new top-level fields, all required."""
    from dkify.run_sync import run_projection_schema

    v2, v3 = run_projection_schema(2), run_projection_schema(3)
    added = {"compactions", "extensions", "agent_profile"}
    assert set(v3["properties"]) == set(v2["properties"]) | added
    for key in set(v2["properties"]) - {"schema", "tokens"}:
        assert v3["properties"][key] == v2["properties"][key], key
    assert v3["properties"]["schema"] == {"const": "dk.run.v3"}
    assert v3["required"] == v2["required"] + ["compactions", "extensions", "agent_profile"]
    assert list(v3["properties"]["tokens"]["properties"]) == [
        "prompt", "completion", "thinking", "cache_read", "cache_write"]
    entry = v3["properties"]["compactions"]["items"]
    assert entry["required"] == ["at", "trigger", "tokens_before", "tokens_after"]
    assert "rereads_after" in entry["properties"]


def test_a_pre_feature_record_projects_to_a_valid_v3_with_unknowns():
    """FR-017: no cache counts, no compactions, no extensions, no profile — and unknown
    compactions are null, never [] ("observed none")."""
    from dkify.run_sync import _validate, project_sync_run, run_projection_schema

    projected = project_sync_run(_run(tokens={"prompt": 10, "completion": 5}), version=3)
    assert projected["schema"] == "dk.run.v3"
    assert projected["command"] == "dk-plan"
    assert projected["tokens"] == {"prompt": 10, "completion": 5, "thinking": None,
                                   "cache_read": None, "cache_write": None}
    assert projected["compactions"] is None
    assert projected["extensions"] == []
    assert projected["agent_profile"] is None
    assert _validate(projected, run_projection_schema(3)) == []
    assert project_sync_run(_run(), version=3)["tokens"] == dict.fromkeys(
        ("prompt", "completion", "thinking", "cache_read", "cache_write"))


def test_a_v3_record_projects_its_fields():
    from dkify.run_sync import project_sync_run

    full, _ = v3_record_pair()
    projected = project_sync_run(full, version=3)
    assert projected["tokens"] == {"prompt": 1200, "completion": 300, "thinking": 40,
                                   "cache_read": 90000, "cache_write": 4000}
    assert projected["compactions"] == full["compactions"]
    assert projected["extensions"] == full["extensions"]
    assert projected["agent_profile"] is None
    assert "result" not in projected  # record-only, never on the wire [PRIVY]


def test_a_ledger_run_projects_to_v3():
    from dkify.ledger.schema import Run, TokenUsage
    from dkify.run_sync import project_sync_run

    run = Run(run_id="r1", command="dk-plan", tokens=TokenUsage(prompt=1, cache_read=2))
    projected = project_sync_run(run, version=3)
    assert projected["tokens"]["cache_read"] == 2 and projected["tokens"]["cache_write"] is None
    assert projected["compactions"] is None and projected["extensions"] == []


def test_compaction_entry_without_rereads_after_is_valid():
    from dkify.run_sync import project_sync_run

    entry = {"at": "2026-10-05T12:03:00+00:00", "trigger": "manual",
             "tokens_before": None, "tokens_after": None}
    assert project_sync_run(_run(compactions=[entry]), version=3)["compactions"] == [entry]


@pytest.mark.parametrize("over", [
    pytest.param({"compactions": [{"at": "2026-10-05T12:03:00", "trigger": "auto",
                                   "tokens_before": 1, "tokens_after": 1}]}, id="naive-at"),
    pytest.param({"compactions": [{"at": "2026-10-05T12:03:00+00:00", "trigger": "soon",
                                   "tokens_before": 1, "tokens_after": 1}]}, id="trigger"),
    pytest.param({"compactions": [{"at": "2026-10-05T12:03:00+00:00", "trigger": "auto",
                                   "tokens_before": 1}]}, id="missing-tokens_after"),
    pytest.param({"compactions": [{"at": "2026-10-05T12:03:00+00:00", "trigger": "auto",
                                   "tokens_before": 1, "tokens_after": 1,
                                   "path": "/etc/passwd"}]}, id="extra-key"),
    pytest.param({"compactions": [{"at": "2026-10-05T12:03:00+00:00", "trigger": "auto",
                                   "tokens_before": -1, "tokens_after": 1}]}, id="negative"),
    pytest.param({"compactions": [{"at": "2026-10-05T12:03:00+00:00", "trigger": "auto",
                                   "tokens_before": 1, "tokens_after": 1,
                                   "rereads_after": True}]}, id="bool-rereads"),
    pytest.param({"extensions": [{"name": "context-mode", "version": "1.0.169"}]},
                 id="extension-missing-patch_sha"),
    pytest.param({"extensions": [{"name": "", "version": "1", "patch_sha": None}]},
                 id="extension-empty-name"),
    pytest.param({"extensions": [{"name": "cm", "version": "1", "patch_sha": "XYZ"}]},
                 id="extension-bad-sha"),
    pytest.param({"extensions": None}, id="extensions-null"),
    pytest.param({"agent_profile": ""}, id="empty-profile"),
    pytest.param({"tokens": {"prompt": 1, "cache_read": -5}}, id="negative-cache"),
])
def test_an_invalid_v3_record_raises_before_it_can_be_queued(over):
    """FR-019 [ZVAL]: the projection validates before it returns; a bad record never
    becomes a queueable document."""
    from dkify.run_sync import project_sync_run

    with pytest.raises(ValueError):
        project_sync_run(_run(**over), version=3)


def test_v3_fields_never_reach_v1_or_v2():
    from dkify.run_sync import project_sync_run

    full, _ = v3_record_pair()
    for version in (1, 2):
        projected = project_sync_run(full, version=version)
        assert not {"compactions", "extensions", "agent_profile"} & set(projected)
        assert set(projected["tokens"]) == {"prompt", "completion", "thinking"}


def test_there_is_no_v3_sync_envelope():
    """FR-020: `dk.run.sync.v3` is spec 030 S7. Asking for it is a loud refusal, not a
    KeyError or an envelope nobody defined."""
    from dkify.run_sync import envelope, project_sync_run, sync_schema

    with pytest.raises(ValueError, match="dk.run.sync.v3"):
        sync_schema(3)
    with pytest.raises(ValueError, match="dk.run.sync.v3"):
        envelope(project_sync_run(_run(), version=3), binding="b", version=3)
