"""The executor's canonical command form — 010 Phase 1 (A-INV / D204). [NOLOG]

The executor used to normalize BACKWARDS: it downgraded a correctly-dashed
`dk.execution.v2` request to dotted v1 purely so it could check a dotted allow-list,
while `commands.canonical_name()` says dashed is canonical everywhere else in the
package. These tests pin the inversion, and — more importantly — pin the two things
that make it safe to invert: the frozen v1 wire artifact, and the fact that admission
did not widen while the form changed.
"""
from __future__ import annotations

import copy
import json
import pathlib

import pytest

from dkify.command_names import normalize_command, to_v1_command
from dkify.commands import available
from dkify.execution.contract import V1_COMMANDS, commands, request_schema
from tests.test_execution_worker import execution_project  # noqa: F401  (fixture)

from dkify.execution.contract import validate

REPO = pathlib.Path(__file__).resolve().parents[1]


# ---------- T101/T110: the allow-list is generated, dashed, and did not widen ----------


def test_admission_is_generated_dashed_and_did_not_widen():
    admitted = commands()
    assert admitted, "an empty allow-list would make every test below vacuous"
    assert all(name.startswith("dk-") for name in admitted), admitted
    # The five the hand-maintained literal admitted before 010. Generating the set is
    # the change; ADMITTING MORE IS NOT, and must not ride along silently — a command
    # joins by declaring `headless: true` in its own template.
    assert admitted == {"dk-specify", "dk-clarify", "dk-plan", "dk-tasks", "dk-implement"}


def test_headless_is_opt_in_not_the_whole_catalog():
    """The catalog is 23 commands; most assume a human. Default false, enforced."""
    assert len(available()) > len(available(headless_only=True))
    for name in ("dk-debug", "dk-mesh", "dk-swarm"):
        assert name in available(), f"{name} left the catalog; pick another example"
        assert name not in commands(), f"{name} became headless-admissible by accident"


def test_a_non_boolean_headless_is_an_error_not_a_truthy_string(tmp_path):
    """`headless: "false"` must not read as True. [NOLOG]"""
    from dkify.commands import CatalogError, load_catalog

    d = tmp_path / "commands"
    d.mkdir()
    (d / "dk-thing.md").write_text(
        '---\nname: dk-thing\nsummary: "x"\nprofiles: [dev]\nheadless: "false"\n---\nbody\n'
    )
    with pytest.raises(CatalogError, match="headless must be true or false"):
        load_catalog(tmp_path)


# ---------- T107: the v1 wire artifact is frozen ----------


def test_exported_v1_schema_is_byte_identical():
    """`schemas/dk.execution.v1.json` is a published contract, not a projection of
    whatever the catalog happens to hold today."""
    on_disk = json.loads((REPO / "schemas" / "dk.execution.v1.json").read_text())
    assert request_schema() == on_disk


def test_the_v1_enum_stays_dotted_and_five():
    enum = request_schema()["properties"]["command"]["enum"]
    assert enum == sorted(V1_COMMANDS)
    assert all(name.startswith("dk.") for name in enum)
    # The two sets are the same commands in two spellings. If a headless command is
    # ever added, THIS is the assertion that should fail and make someone decide
    # whether v1 is widening (it must not) or only v2 is.
    assert {to_v1_command(n) for n in commands()} == set(V1_COMMANDS)


# ---------- T108/T109: upgrade, never downgrade ----------


def test_a_v2_request_is_not_rewritten(execution_project):  # noqa: F811
    _, request = execution_project
    request = copy.deepcopy(request)
    request.update(schema="dk.execution.v2", command="dk-implement")
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"
    assert validate(request) == request
    assert request["command"] == "dk-implement", "a v2 command was rewritten"


def test_validating_a_v2_request_never_calls_the_v1_translator(execution_project, monkeypatch):  # noqa: F811
    """The BEHAVIOURAL form of "no downgrade", and the only one that bites.

    Asserting on the returned request cannot catch this: `validate()` returns the
    caller's own dict, the downgrade only ever touched an internal copy, and the
    canonical upgrade that now runs last would undo it anyway. So a re-introduced
    `legacy_name()` call passes every assertion about the result. Count the calls
    instead — a v2 request is already canonical, so a correct validator has no reason
    to ask for its v1 spelling even once.
    """
    import dkify.command_names as command_names
    import dkify.commands as commands_mod

    calls = []
    real = command_names.to_v1_command
    spy = lambda v: (calls.append(v), real(v))[1]  # noqa: E731
    # BOTH BINDINGS. `commands.py` does `from dkify.command_names import to_v1_command`
    # at import time, so it holds its own reference; patching only the defining module
    # leaves that one live and the spy silently counts nothing. This test was written
    # with one setattr, watched a re-introduced downgrade sail straight past it, and is
    # the reason the sabotage run is not optional.
    monkeypatch.setattr(command_names, "to_v1_command", spy)
    monkeypatch.setattr(commands_mod, "to_v1_command", spy)

    _, request = execution_project
    request = copy.deepcopy(request)
    request.update(schema="dk.execution.v2", command="dk-implement")
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"
    validate(request)
    assert calls == [], f"the executor asked for a v1 spelling it does not need: {calls}"


def test_a_v1_request_is_upgraded_to_the_same_allow_list(execution_project):  # noqa: F811
    """The dotted request is accepted THOUGH the admission enum is dashed.

    That is the whole observation: `commands()` holds no dotted spelling, so a dotted
    request can only pass by having been upgraded on the way in. Before the inversion
    it passed by the allow-list being dotted instead.
    """
    _, request = execution_project
    assert request["schema"] == "dk.execution.v1"
    assert request["command"] == "dk.implement"
    assert request["command"] not in commands()
    assert validate(request) == request, "a v1 request must come back unchanged"


def test_both_schemas_reach_one_allow_list(execution_project):  # noqa: F811
    """A command absent from the allow-list is refused identically either way."""
    _, base = execution_project
    for schema, command in (("dk.execution.v1", "dk.debug"), ("dk.execution.v2", "dk-debug")):
        request = copy.deepcopy(base)
        request.update(schema=schema, command=command)
        if schema == "dk.execution.v2":
            request["taskSequence"]["schema"] = "dk.task-sequence.v2"
        with pytest.raises(ValueError):
            validate(request)


# ---------- T105: to_v1_command only where a v1 artefact is produced ----------


def test_v1_translation_has_no_caller_outside_v1_emission():
    """`to_v1_command` / `legacy_name` are a BOUNDARY, and a boundary with callers in
    the middle of the package is not one. Each entry below is a v1 artefact being
    produced, or the pair's own definition — nothing else may call it."""
    allowed = {
        # The definition and its re-export for catalog callers.
        "src/dkify/command_names.py",
        "src/dkify/commands.py",
        # The `dk.run.sync.v1` projection: a v1 record, emitted in v1 spelling.
        "src/dkify/run_sync.py",
        # Reading a 2.3 scaffold's `dk.plan.md` off disk during the upgrade window.
        # Not the wire, but genuinely a v1 artefact — a filename this project wrote
        # before the rename, which `dkify upgrade` has not yet migrated.
        "src/dkify/runtime/invoke.py",
        # Resolving a command during the pre-migration window reads the exact
        # dotted filename shipped by older scaffolds; no v1 command is emitted.
        "src/dkify/command_bodies.py",
    }
    offenders = {
        path.relative_to(REPO).as_posix()
        for path in (REPO / "src").rglob("*.py")
        if "to_v1_command" in path.read_text() or "legacy_name" in path.read_text()
    } - allowed
    assert not offenders, (
        f"{sorted(offenders)} translate to the v1 spelling outside v1 emission. "
        f"Internal comparisons use canonical_name() and dashed ids."
    )


def test_the_executor_no_longer_speaks_v1_internally():
    """The narrow version of the test above, aimed at the module 010 is about."""
    for module in ("contract.py", "worker.py", "server.py"):
        text = (REPO / "src" / "dkify" / "execution" / module).read_text()
        assert "legacy_name" not in text, module
        # `V1_COMMANDS` is the frozen wire enum and is allowed to be dotted; the
        # dispatch literals are not.
        for dotted in ('"dk.implement"', '"dk.specify"', '"dk.plan"', '"dk.tasks"', '"dk.clarify"'):
            if module == "contract.py" and dotted.strip('"') in V1_COMMANDS:
                continue
            assert dotted not in text, f"{module} still branches on {dotted}"


# ---------- T112/T113: a rejection says which kind of rejection it is ----------


def test_an_installed_but_non_headless_command_is_refused_with_its_reason(execution_project):  # noqa: F811
    _, request = execution_project
    request = copy.deepcopy(request)
    request.update(schema="dk.execution.v2", command="dk-debug")
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"
    with pytest.raises(ValueError, match="does not declare headless"):
        validate(request)


def test_an_unknown_command_is_refused_naming_the_admissible_set(execution_project):  # noqa: F811
    _, request = execution_project
    request = copy.deepcopy(request)
    request.update(schema="dk.execution.v2", command="dk-nonsense")
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"
    with pytest.raises(ValueError, match="is not a dkify command") as caught:
        validate(request)
    for name in commands():
        assert name in str(caught.value)


def test_a_missing_command_is_still_the_schemas_to_reject(execution_project):  # noqa: F811
    """The early admission check must not swallow the absent-field case."""
    _, request = execution_project
    request = copy.deepcopy(request)
    del request["command"]
    with pytest.raises(ValueError, match="Invalid execution request"):
        validate(request)


def test_every_admissible_command_actually_validates(execution_project):  # noqa: F811
    """T114. Admission and validation must agree.

    A command can be on the allow-list and still be rejected further down by a check
    that assumes a different command — which reads to the caller as "accepted, then
    mysteriously refused". Every name `commands()` admits is driven through the real
    validator here; a failure naming the command is the bug, a failure about some other
    field is this fixture's shape and is allowed.
    """
    _, base = execution_project
    for name in sorted(commands()):
        request = copy.deepcopy(base)
        request.update(schema="dk.execution.v2", command=name)
        request["taskSequence"]["schema"] = "dk.task-sequence.v2"
        try:
            validate(request)
        except ValueError as exc:
            assert "command" not in str(exc).lower(), f"{name}: {exc}"


# ---------- T115/T116: admission refuses before a job exists, and stays narrow ----------


def _store(tmp_path, monkeypatch):
    """An ExecutionStore that admits but never actually runs anything."""
    from dkify.execution import server

    monkeypatch.setattr(server.ExecutionStore, "run", lambda *a: None)
    return server.ExecutionStore(tmp_path / "store")


def _jobs(store) -> int:
    with store.connect() as conn:
        return conn.execute("SELECT count(*) FROM jobs").fetchone()[0]


@pytest.mark.parametrize(
    "command,why",
    [("dk-nonsense", "not a dkify command at all"),
     ("dk-debug", "installed, but does not declare headless: true")],
)
def test_an_inadmissible_command_creates_no_job(execution_project, tmp_path, monkeypatch, command, why):  # noqa: F811
    """T115. Rejected at validation means rejected BEFORE a row exists.

    `dispatch()` validates on its first line and inserts further down, so the order is
    already right — this pins it. The cost of getting it wrong is not a bad error
    message: it is a queued job for a command the runner will never accept, which then
    has to be reaped by something that knows it was never admissible.
    """
    _, base = execution_project
    store = _store(tmp_path, monkeypatch)
    request = copy.deepcopy(base)
    request.update(schema="dk.execution.v2", command=command)
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"

    with pytest.raises(ValueError):
        store.dispatch(request, {})
    assert _jobs(store) == 0, f"a job was created for a command that is {why}"


@pytest.mark.parametrize("field", ["mcp", "mcpServers", "env", "environment"])
def test_a_request_may_not_attach_mcp_or_env(execution_project, field):  # noqa: F811
    """T116 / FR-108. Widening `COMMANDS` must not widen what a request may CARRY.

    These are different axes and it would be easy to assume the first implies the second:
    the allow-list now comes from the catalog, but the request shape is still closed
    (`additionalProperties: false`, and the v2 path's explicit field allow-list). A
    request that could attach its own MCP servers or environment would be choosing what
    the sandbox can reach, which is the project's decision and the image's, never the
    caller's.
    """
    _, base = execution_project
    for schema, command in (("dk.execution.v1", "dk.implement"), ("dk.execution.v2", "dk-implement")):
        request = copy.deepcopy(base)
        request.update(schema=schema, command=command)
        if schema == "dk.execution.v2":
            request["taskSequence"]["schema"] = "dk.task-sequence.v2"
        request[field] = {"anything": "at all"}
        with pytest.raises(ValueError):
            validate(request)


def test_dispatch_refuses_credentials_outside_the_allow_list(execution_project, tmp_path, monkeypatch):  # noqa: F811
    """The env half of FR-108, at the dispatch boundary rather than the schema.

    `ALLOWED_CREDENTIALS` is a fixed set of NAMES; a caller cannot introduce a new one by
    naming it in a dispatch. [NOLOG] — the assertion is on the name, never a value.
    """
    _, base = execution_project
    store = _store(tmp_path, monkeypatch)
    request = copy.deepcopy(base)

    with pytest.raises(ValueError):
        store.dispatch(request, {"TOTALLY_NEW_CREDENTIAL": "x"})
    assert _jobs(store) == 0


def test_the_allow_list_being_generated_did_not_open_the_credential_set(execution_project, tmp_path, monkeypatch):  # noqa: F811
    """The two axes, asserted together, because that is the claim FR-108 makes.

    An admissible command with an inadmissible credential is still refused — so command
    admission and credential admission are independent, and generating the first from the
    catalog did nothing to the second.
    """
    from dkify.execution.server import ALLOWED_CREDENTIALS

    _, base = execution_project
    assert "dk-implement" in commands(), "fixture drifted"
    assert "TOTALLY_NEW_CREDENTIAL" not in ALLOWED_CREDENTIALS

    store = _store(tmp_path, monkeypatch)
    request = copy.deepcopy(base)
    request.update(schema="dk.execution.v2", command="dk-implement")
    request["taskSequence"]["schema"] = "dk.task-sequence.v2"

    with pytest.raises(ValueError):
        store.dispatch(request, {"TOTALLY_NEW_CREDENTIAL": "x"})
    assert _jobs(store) == 0


# ---------- spec 015: an app ID is refused by name, never as a generic enum miss ----------


def test_an_app_id_is_refused_with_the_named_refusal(execution_project, monkeypatch):  # noqa: F811
    from dkify.command_registry import APP_COMMAND_LOCAL_ONLY
    from dkify.execution.contract import _admit
    from tests.app_harness_fixtures import make_harness

    root, base = execution_project
    make_harness(root, "dataset")
    monkeypatch.chdir(root)

    def refuse(value):
        raise AssertionError(f"normalize_command saw {value!r}")

    monkeypatch.setattr("dkify.command_names.normalize_command", refuse)
    for schema in ("dk.execution.v1", "dk.execution.v2"):
        request = copy.deepcopy(base)
        request.update(schema=schema, command="dataset-onboard")
        if schema == "dk.execution.v2":
            request["taskSequence"]["schema"] = "dk.task-sequence.v2"
        with pytest.raises(ValueError, match=APP_COMMAND_LOCAL_ONLY):
            validate(request)
    with pytest.raises(ValueError, match=APP_COMMAND_LOCAL_ONLY):
        _admit("dataset-onboard")
