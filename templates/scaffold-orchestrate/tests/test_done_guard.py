"""The Done guard: only the validator moves a Plane item to Done (FR-014, R3). No network.

Planted violation for DKOSPLAT-60. Every write verb (push, populate, handover, lifecycle,
move) hands its engine a `PlaneClient`, so the guard belongs in the one write gate,
`PlaneClient._guarded_write`. These tests drive each verb's own client and plant a
payload whose `state` is in the completed group. It must raise `DoneStateRefused` (a
`ConfigError` that names the validator) before any HTTP write is issued.

The project's states come in two variants (A-001):

  groups present   Plane reports `group`. The completed state is called "Shipped", which
                   no name candidate matches, so only group resolution finds it. "Closed"
                   sits in the *cancelled* group and stays writable.
  groups absent    An older Community build. The completed state is "Done", found by the
                   `done` name candidates.

No test hands the client a schema cache. A client must resolve the completed states
itself, and the only HTTP call a refused write may cost is that `GET states/`.

Red first: 030 T002 landed the refusal tests as `xfail(strict=True)`; T003 landed the
guard and removed the marker. The positive controls show that a write with a live state
reaches HTTP through the same fake, so a refusal is the guard and not a broken fixture.
"""

import json
from collections import namedtuple

import pytest
import yaml

from plane import cli
from plane.errors import EXIT_CONFIG, ConfigError
from plane.ratelimit import RateLimiter
from plane.sync import handover as handover_mod
from plane.sync import lifecycle as lifecycle_mod
from plane.sync import move as move_mod
from plane.sync import populate as populate_mod
from plane.sync import reconcile


Variant = namedtuple("Variant", "states done_id done_name cancelled_id")

GROUPS_PRESENT = Variant(
    states=[
        {"id": "st-backlog", "name": "Backlog", "group": "backlog"},
        {"id": "st-todo", "name": "Todo", "group": "unstarted"},
        {"id": "st-doing", "name": "In Progress", "group": "started"},
        {"id": "st-shipped", "name": "Shipped", "group": "completed"},
        {"id": "st-closed", "name": "Closed", "group": "cancelled"},
    ],
    done_id="st-shipped", done_name="Shipped", cancelled_id="st-closed")

GROUPS_ABSENT = Variant(
    states=[
        {"id": "st-backlog", "name": "Backlog"},
        {"id": "st-todo", "name": "Todo"},
        {"id": "st-doing", "name": "In Progress"},
        {"id": "st-done", "name": "Done"},
        {"id": "st-cancelled", "name": "Cancelled"},
    ],
    done_id="st-done", done_name="Done", cancelled_id="st-cancelled")

VARIANTS = pytest.mark.parametrize(
    "variant", [GROUPS_PRESENT, GROUPS_ABSENT], ids=["groups-present", "groups-absent"])

LIVE_STATE = "st-doing"


class FakePlane:
    """Stands in for `HttpClient`: serves reads from one small project, records every call."""

    def __init__(self, states, items=None):
        self.states = states
        self.items = items or [{"id": "w1", "name": "T001: Ship it",
                                "state": {"id": LIVE_STATE}, "updated_at": "u1"}]
        self.calls = []
        self.limiter = RateLimiter()

    def get(self, path, *, fields=None, expand=None):
        self.calls.append(("GET", path, None))
        route = path.split("?")[0]
        if route.endswith("/states/"):
            return [dict(s) for s in self.states]
        if route.endswith("/epics/"):
            return [{"id": "e1", "name": "Build"}]
        if route.endswith("/work-items/"):
            return [dict(i) for i in self.items]
        if "/work-items/" in route:
            wid = route.rstrip("/").rsplit("/", 1)[1]
            return next(dict(i) for i in self.items if i["id"] == wid)
        if route.endswith("/labels/"):
            return [{"id": "l-fly", "name": "dk:in-flight"}]
        if route.endswith("/projects/"):
            return [{"id": "p1", "name": "Alpha", "identifier": "ALPHA"}]
        return []

    def post(self, path, body):
        return self._write("POST", path, body)

    def patch(self, path, body):
        return self._write("PATCH", path, body)

    def delete(self, path):
        return self._write("DELETE", path, None)

    def _write(self, method, path, body):
        self.calls.append((method, path, body))
        return {"id": f"new-{len(self.calls)}", "updated_at": "u2"}

    @property
    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]

    def writes_with_state(self, state_id):
        return [c for c in self.writes if (c[2] or {}).get("state") == state_id]

    def non_state_reads(self):
        return [c for c in self.calls
                if c[0] == "GET" and not c[1].split("?")[0].endswith("/states/")]


@pytest.fixture
def plane(monkeypatch, tmp_path):
    """Route every client the CLI builds to one FakePlane, from an empty working dir."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLANE_API_KEY", "test-key")
    holder = {}

    def install(variant, items=None):
        fake = FakePlane(variant.states, items)
        monkeypatch.setattr(cli, "HttpClient", lambda *a, **k: fake)
        holder["fake"] = fake
        return fake

    return install


def _yaml(path, data):
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return str(path)


def _push_fixture(tmp_path, done_id):
    """A feature with one ticked task, already linked, and a map whose schema cache
    resolves every status to the completed state: a mis-mapped cache is exactly what the
    guard exists for, so the client must not take the cache's word for it."""
    feat = tmp_path / "specs" / "demo"
    feat.mkdir(parents=True)
    (feat / "tasks.md").write_text("# Tasks\n- [x] T001 Ship it\n")
    map_path = _yaml(tmp_path / "map.yaml", {
        "version": 1,
        "writes_confirmed": True,
        "links": [
            {"local_ref": "specs/demo/", "plane_type": "epic", "plane_id": "e1"},
            {"local_ref": "specs/demo/tasks.md#T001", "plane_type": "work_item",
             "plane_id": "w1", "etag": "u1"},
        ],
        "schema_cache": {
            "states": {k: done_id for k in ("todo", "doing", "done", "verifying")},
            "states_available": ["Todo", "In Progress", "Done"],
        },
    })
    return ["push", "--feature", "demo", "--workspace", "dkc", "--project", "p1",
            "--map", map_path, "--specs-root", str(tmp_path / "specs")]


def _handover_manifest(tmp_path, state_name):
    return _yaml(tmp_path / "handover.yaml", {
        "assignee": "u1",
        "clients": [{"name": "Alpha", "slug": "alpha", "workspace": "dkc",
                     "epics": [{"name": "Build",
                                "work_items": [{"name": "Ship it",
                                                "state": state_name}]}]}],
    })


def _populate_manifest(tmp_path, state_name):
    return _yaml(tmp_path / "populate.yaml", {
        "workspace": "dkc",
        "projects": [{"key": "alpha", "name": "Alpha", "identifier": "ALPHA",
                      "work_items": [{"key": "ship", "name": "Ship it",
                                      "state": state_name}]}],
    })


# -- each verb's own client -------------------------------------------------------
# Run the verb through `cli.main` with its engine swapped for a recorder, and return a
# client built exactly the way that verb builds one for its engine.

def _capture(monkeypatch, module, attr):
    """Swap `module.attr` for a recorder of its first argument (a factory or a client)."""
    seen = {}

    def recorder(*args, **kwargs):
        seen["value"] = args[0]
        return {}

    monkeypatch.setattr(module, attr, recorder)
    return seen


def _move_client(monkeypatch, tmp_path):
    seen = _capture(monkeypatch, move_mod, "move_project")
    cli.main(["move", "--project-name", "Alpha", "--from", "dkc", "--to", "blai"])
    return seen["value"]("blai", "p1")


def _handover_client(monkeypatch, tmp_path):
    seen = _capture(monkeypatch, handover_mod, "apply_project")
    cli.main(["handover", "--manifest", _handover_manifest(tmp_path, "Todo")])
    return seen["value"]("dkc", "p1")


def _lifecycle_client(monkeypatch, tmp_path):
    seen = _capture(monkeypatch, lifecycle_mod, "apply_lifecycle")
    cli.main(["lifecycle", "--manifest", _handover_manifest(tmp_path, "Todo"),
              "--template", _yaml(tmp_path / "lifecycle.yaml", {"stages": []})])
    return seen["value"]("dkc", "p1")


def _populate_client(monkeypatch, tmp_path):
    seen = _capture(monkeypatch, populate_mod, "apply_populate")
    cli.main(["populate", "--manifest", _populate_manifest(tmp_path, "Todo")])
    return seen["value"]("dkc", "p1")


def _push_client(monkeypatch, tmp_path):
    seen = _capture(monkeypatch, reconcile, "sync")
    cli.main(_push_fixture(tmp_path, LIVE_STATE))
    return seen["value"]


VERB_CLIENTS = pytest.mark.parametrize("verb_client", [
    _move_client, _handover_client, _lifecycle_client, _populate_client, _push_client,
], ids=["move", "handover", "lifecycle", "populate", "push"])

WRITES = pytest.mark.parametrize("write", [
    lambda c, s: c.create_work_item({"name": "Ship it", "state": s}),
    lambda c, s: c.patch_work_item("w1", {"state": s}),
    lambda c, s: c.create_epic({"name": "Build", "state": s}),
    lambda c, s: c.patch_epic("e1", {"state": s}),
], ids=["create_work_item", "patch_work_item", "create_epic", "patch_epic"])


def _assert_refusal(exc):
    assert type(exc).__name__ == "DoneStateRefused"
    assert isinstance(exc, ConfigError)
    assert "validator" in str(exc).lower()


@VARIANTS
@VERB_CLIENTS
@WRITES
def test_every_verb_client_refuses_a_completed_state(
        plane, monkeypatch, tmp_path, variant, verb_client, write):
    fake = plane(variant)
    client = verb_client(monkeypatch, tmp_path)
    fake.calls.clear()

    with pytest.raises(ConfigError) as exc:
        write(client, variant.done_id)

    _assert_refusal(exc.value)
    assert fake.writes == []
    assert fake.non_state_reads() == []


@VARIANTS
@VERB_CLIENTS
def test_control_every_verb_client_writes_a_live_state(
        plane, monkeypatch, tmp_path, variant, verb_client):
    fake = plane(variant)
    client = verb_client(monkeypatch, tmp_path)
    fake.calls.clear()

    client.patch_work_item("w1", {"state": LIVE_STATE})

    assert len(fake.writes_with_state(LIVE_STATE)) == 1


@VERB_CLIENTS
def test_control_a_cancelled_state_is_not_done(plane, monkeypatch, tmp_path, verb_client):
    """With groups present the guard reads the group, not the name: "Closed" is a
    `done` name candidate, but it is cancelled here, and cancelling is not Done."""
    fake = plane(GROUPS_PRESENT)
    client = verb_client(monkeypatch, tmp_path)
    fake.calls.clear()

    client.patch_work_item("w1", {"state": "st-closed"})

    assert len(fake.writes_with_state("st-closed")) == 1


# -- whole verbs, where the input itself asks for Done -----------------------------

@VARIANTS
def test_handover_asking_for_done_fails_and_writes_nothing_done(
        plane, tmp_path, capsys, variant):
    fake = plane(variant)

    rc = cli.main(["handover", "--manifest", _handover_manifest(tmp_path, variant.done_name)])

    out = json.loads(capsys.readouterr().out)
    assert rc == EXIT_CONFIG
    assert out["ok"] is False
    assert "validator" in out["error"]["message"].lower()
    assert fake.writes_with_state(variant.done_id) == []


@VARIANTS
def test_populate_asking_for_done_is_refused_and_writes_nothing_done(
        plane, tmp_path, capsys, variant):
    fake = plane(variant)

    cli.main(["populate", "--manifest", _populate_manifest(tmp_path, variant.done_name)])

    out = json.loads(capsys.readouterr().out)
    errors = [e["error"] for e in out["result"]["errors"]]
    assert any("validator" in e.lower() for e in errors), errors
    assert fake.writes_with_state(variant.done_id) == []


@VARIANTS
def test_push_of_a_ticked_task_never_writes_done(plane, tmp_path, capsys, variant):
    fake = plane(variant)

    cli.main(_push_fixture(tmp_path, variant.done_id))

    out = json.loads(capsys.readouterr().out)
    errors = [e["error"] for e in out["result"].get("errors", [])]
    assert any("validator" in e.lower() for e in errors), errors
    assert fake.writes_with_state(variant.done_id) == []


# -- an item the validator already closed is left alone (PR #501 review) --------------
# The guard refuses writes TO Done, but nothing stopped a push or a `reconcile --merged`
# from moving an item that is already Done back to Verifying. A Done item is the
# validator's: dkify plans no state (and no label) change for it and says so.

DONE_LEFT_ALONE = "already Done (validator-owned); state left alone"

# A correct cache: every status maps to a live state. No `completed_ids`, as in every
# test here -- the client has to find the completed states itself, as the guard does.
GOOD_CACHE = {"states": {"todo": "st-todo", "doing": "st-doing", "verifying": "st-ver"},
              "states_available": ["Todo", "In Progress", "Verifying"]}


def _done_fixture(tmp_path, *, tasks, stage_status=None, links):
    feat = tmp_path / "specs" / "demo"
    feat.mkdir(parents=True)
    (feat / "tasks.md").write_text("# Tasks\n" + tasks)
    if stage_status:
        (feat / "stage-status.md").write_text(stage_status)
    map_path = _yaml(tmp_path / "map.yaml", {
        "version": 1,
        "writes_confirmed": True,
        "binding": {"workspace_slug": "dkc", "project_id": "p1"},
        "links": [{"local_ref": "specs/demo/", "plane_type": "epic", "plane_id": "e1"},
                  *({"local_ref": ref, "plane_type": "work_item", "plane_id": pid,
                     "etag": "u1"} for ref, pid in links)],
        "schema_cache": GOOD_CACHE,
    })
    return ["--feature", "demo", "--workspace", "dkc", "--project", "p1",
            "--map", map_path, "--specs-root", str(tmp_path / "specs")]


def _done_item(pid, variant, name):
    return {"id": pid, "name": name, "state": {"id": variant.done_id},
            "labels": ["l-fly"], "updated_at": "u1"}


def _push_twice(capsys, args):
    """Dry run, then the real push; return both envelopes."""
    cli.main(["push", "--dry-run", *args])
    dry = json.loads(capsys.readouterr().out)
    cli.main(["push", *args])
    real = json.loads(capsys.readouterr().out)
    return dry, real


def _assert_left_alone(fake, dry, real, local_ref, pid):
    assert [c for c in fake.writes if c[2] and ("state" in c[2] or "labels" in c[2])] == []
    for out in (dry, real):
        assert out["ok"] is True, out
        planned = [a for a in out["result"]["planned"] if a["plane_id"] == pid]
        assert [a for a in planned if "state" in a["payload"] or "labels" in a["payload"]] == []
        assert out["result"]["report"]["done_left_alone"] == [
            {"local_ref": local_ref, "plane_id": pid, "reason": DONE_LEFT_ALONE}]


@VARIANTS
def test_push_leaves_a_done_ticked_task_alone(plane, tmp_path, capsys, monkeypatch, variant):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    fake = plane(variant, [_done_item("w1", variant, "T001: Ship it")])
    args = _done_fixture(tmp_path, tasks="- [x] T001 Ship it\n",
                         links=[("specs/demo/tasks.md#T001", "w1")])

    dry, real = _push_twice(capsys, args)

    _assert_left_alone(fake, dry, real, "specs/demo/tasks.md#T001", "w1")


@VARIANTS
def test_push_leaves_a_done_closed_stage_alone(plane, tmp_path, capsys, monkeypatch, variant):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))        # the headings: ✅ = closed
    fake = plane(variant, [_done_item("w2", variant, "Stage one")])
    args = _done_fixture(tmp_path, tasks="", links=[("stage:demo/1", "w2")],
                         stage_status="# Stage Status\n\n## Stage 1 — Foundation ✅\n")

    dry, real = _push_twice(capsys, args)

    _assert_left_alone(fake, dry, real, "stage:demo/1", "w2")


@VARIANTS
def test_reconcile_merged_leaves_a_done_item_alone(plane, tmp_path, capsys, variant):
    fake = plane(variant, [_done_item("w1", variant, "T001: Ship it")])
    args = _done_fixture(tmp_path, tasks="- [x] T001 Ship it\n",
                         links=[("specs/demo/tasks.md#T001", "w1")])

    rc = cli.main(["reconcile", "--merged", "w1", *args])

    out = json.loads(capsys.readouterr().out)
    assert rc == 0, out
    assert out["result"]["delivered"] == [{"target": "w1", "plane_id": "w1", "patch": {},
                                           "applied": False, "skipped": DONE_LEFT_ALONE}]
    assert fake.writes == []


# -- an item someone cancelled is left alone too (PR #501 review, round 2) ------------
# Cancelling is a human decision. A push or `reconcile --merged` must not move a
# Cancelled item back into the flow: no state and no label write, and the report says
# why. Found by group ("Closed" is in the cancelled group above), falling back to the
# name "Cancelled" where the project's states carry no group.

CANCELLED_LEFT_ALONE = "already Cancelled; state left alone"


def _cancelled_item(pid, variant, name):
    return {"id": pid, "name": name, "state": {"id": variant.cancelled_id},
            "labels": ["l-fly"], "updated_at": "u1"}


def _assert_cancelled_left_alone(fake, dry, real, local_ref, pid):
    assert [c for c in fake.writes if c[2] and ("state" in c[2] or "labels" in c[2])] == []
    for out in (dry, real):
        assert out["ok"] is True, out
        planned = [a for a in out["result"]["planned"] if a["plane_id"] == pid]
        assert [a for a in planned if "state" in a["payload"] or "labels" in a["payload"]] == []
        assert out["result"]["report"]["cancelled_left_alone"] == [
            {"local_ref": local_ref, "plane_id": pid, "reason": CANCELLED_LEFT_ALONE}]


@VARIANTS
def test_push_leaves_a_cancelled_task_alone(plane, tmp_path, capsys, monkeypatch, variant):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    fake = plane(variant, [_cancelled_item("w1", variant, "T001: Ship it")])
    args = _done_fixture(tmp_path, tasks="- [x] T001 Ship it\n",
                         links=[("specs/demo/tasks.md#T001", "w1")])

    dry, real = _push_twice(capsys, args)

    _assert_cancelled_left_alone(fake, dry, real, "specs/demo/tasks.md#T001", "w1")


@VARIANTS
def test_push_leaves_a_cancelled_stage_alone(plane, tmp_path, capsys, monkeypatch, variant):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))        # the headings: ✅ = closed
    fake = plane(variant, [_cancelled_item("w2", variant, "Stage one")])
    args = _done_fixture(tmp_path, tasks="", links=[("stage:demo/1", "w2")],
                         stage_status="# Stage Status\n\n## Stage 1 — Foundation ✅\n")

    dry, real = _push_twice(capsys, args)

    _assert_cancelled_left_alone(fake, dry, real, "stage:demo/1", "w2")


@VARIANTS
def test_reconcile_merged_leaves_a_cancelled_item_alone(plane, tmp_path, capsys, variant):
    fake = plane(variant, [_cancelled_item("w1", variant, "T001: Ship it")])
    args = _done_fixture(tmp_path, tasks="- [x] T001 Ship it\n",
                         links=[("specs/demo/tasks.md#T001", "w1")])

    rc = cli.main(["reconcile", "--merged", "w1", *args])

    out = json.loads(capsys.readouterr().out)
    assert rc == 0, out
    assert out["result"]["delivered"] == [{"target": "w1", "plane_id": "w1", "patch": {},
                                           "applied": False, "skipped": CANCELLED_LEFT_ALONE}]
    assert fake.writes == []
