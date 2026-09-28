"""Offline tests for the dkplane sync engine — no network, no creds.

Run: source .dk/plane/.venv/bin/activate && pytest .dk/plane/tests -q
"""

import os
import tempfile

import pytest

from plane.local.artifacts import load_feature
from plane.local.maptable import MapTable
from plane.sync import plan as planner, reconcile
from plane.client import PlaneClient
from plane.config import Config
from plane.auth import Authenticator
from plane.http import HttpClient
from plane.ratelimit import RateLimiter
from plane.retry import RetryPolicy
from plane.errors import DryRunViolation


@pytest.fixture
def feature_dir(tmp_path):
    d = tmp_path / "specs" / "demo"
    d.mkdir(parents=True)
    (d / "spec.md").write_text("# Demo\n")
    (d / "tasks.md").write_text(
        "# Tasks\n"
        "- [ ] [model:opus] T001 — Build the thing [TYPED]\n"
        "- [x] T002 — Already done\n"
        "- [ ] [P] T003 — Parallel item\n"
    )
    (d / "stage-status.md").write_text("# Stage Status\n⏳ Stage 1: Foundation\n⏳ Stage 2: Stories\n")
    return str(tmp_path / "specs")


def test_artifacts_parse(feature_dir):
    feat = load_feature(feature_dir, "demo")
    assert [t.tid for t in feat.tasks] == ["T001", "T002", "T003"]
    assert feat.tasks[0].model_alias == "opus"
    assert "TYPED" in feat.tasks[0].tags
    assert feat.tasks[1].done is True
    assert len(feat.stages) == 2          # header line is not a stage
    assert feat.has_spec and not feat.has_plan


def test_planner_creates_epic_and_items(feature_dir, tmp_path):
    feat = load_feature(feature_dir, "demo")
    mt = MapTable(str(tmp_path / "map.yaml"))
    mt.set_schema_cache({"states": {"todo": "s1", "doing": "s2", "verifying": "s3"}, "properties": {}})
    actions, conflicts, _ = planner.build_plan(feat, {}, mt)
    # epic, then the two stages, then the three tasks
    assert [(a.op, a.local_ref) for a in actions] == [
        ("create_epic", "specs/demo/"),
        ("create_work_item", "stage:demo/1"), ("create_work_item", "stage:demo/2"),
        ("create_work_item", "specs/demo/tasks.md#T001"),
        ("create_work_item", "specs/demo/tasks.md#T002"),
        ("create_work_item", "specs/demo/tasks.md#T003"),
    ]
    assert not conflicts


class _StubHTTP:
    class _L:
        def snapshot(self):
            return {"remaining": 59, "reset": None}
    limiter = _L()


class _StubClient(PlaneClient):
    def __init__(self):
        self.http = _StubHTTP()
        self.writes_confirmed = True
        self._completed = {}            # no completed or cancelled states here
        self._cancelled = {}
        self._n = 0
        self.remote = {}

    def iter_work_items(self, **kw):
        return iter(self.remote.values())

    def create_epic(self, body):
        self._n += 1
        return {"id": "epic_1", "updated_at": "t0"}

    def create_work_item(self, body):
        self._n += 1
        return {"id": f"wi_{self._n}", "updated_at": "t0"}

    def patch_work_item(self, wid, body):
        return {"id": wid, "updated_at": "t1"}


def test_push_then_idempotent(feature_dir, tmp_path):
    feat = load_feature(feature_dir, "demo")
    mt = MapTable(str(tmp_path / "map.yaml"))
    mt.set_schema_cache({"states": {"todo": "s1", "doing": "s2", "verifying": "s3"}, "properties": {}})
    c = _StubClient()
    res = reconcile.sync(c, feat, mt, dry_run=False, require_schema=True)
    assert len(res["created"]) == 6       # epic, 2 stages, 3 tasks
    mt.save()

    # reflect creates as remote, re-run -> nothing created
    c.remote = {
        l["plane_id"]: {"id": l["plane_id"], "name": None,
                        "state": {"id": "s3" if "T002" in l["local_ref"] else "s1"},
                        "updated_at": l["etag"]}
        for l in mt.links() if l["plane_type"] == "work_item"
    }
    res2 = reconcile.sync(c, feat, mt, dry_run=False, require_schema=True)
    assert res2["created"] == []


def test_dry_run_blocks_writes(tmp_path):
    cfg = Config(base_url="https://api.plane.so/", workspace_slug="w",
                 project_id="p", dry_run=True)
    cfg._api_key = "x"
    cfg.auth_mode = "api_key"
    h = HttpClient(cfg, Authenticator(cfg), RateLimiter(), RetryPolicy())
    with pytest.raises(DryRunViolation):
        h.post("api/v1/x/", {"a": 1})


def test_maptable_roundtrip(tmp_path):
    path = str(tmp_path / "map.yaml")
    mt = MapTable(path)
    mt.set_binding(workspace_slug="w", project_id="p",
                   base_url="https://api.plane.so/", feature="demo")
    mt.upsert("specs/demo/", plane_type="epic", plane_id="e1", etag="t0")
    mt.save()
    assert os.path.isfile(path)
    again = MapTable.load(path)
    assert again.get("specs/demo/")["plane_id"] == "e1"
    assert again.data["binding"]["workspace_slug"] == "w"


# -- dry-run plan vs the Done guard (FR-014, 030 T004) ------------------------------
# A dry run issues no write, so the client's Done guard never fires. The plan itself is
# validated instead: a map asking for a completed-group state fails `push --dry-run`
# loudly, with the same typed error, in both state variants (A-001).

_DONE_VARIANTS = pytest.mark.parametrize("states,done_id,done_name", [
    ([{"id": "st-todo", "name": "Todo", "group": "unstarted"},
      {"id": "st-shipped", "name": "Shipped", "group": "completed"},
      {"id": "st-closed", "name": "Closed", "group": "cancelled"}],
     "st-shipped", "Shipped"),
    ([{"id": "st-todo", "name": "Todo"}, {"id": "st-done", "name": "Done"}],
     "st-done", "Done"),
], ids=["groups-present", "groups-absent"])


class _DryRunPlane:
    """Stands in for `HttpClient` under --dry-run: serves reads, refuses every write."""

    class _L:
        def snapshot(self):
            return {"remaining": 59, "reset": None}

    limiter = _L()

    def __init__(self, states):
        self.states = states
        self.calls = []

    def get(self, path, *, fields=None, expand=None):
        self.calls.append(("GET", path))
        return [dict(s) for s in self.states] if path.split("?")[0].endswith("/states/") else []

    def _write(self, method, path, *_):
        self.calls.append((method, path))
        raise DryRunViolation(f"refused {method} {path} under --dry-run")

    def post(self, path, body):
        return self._write("POST", path)

    def patch(self, path, body):
        return self._write("PATCH", path)

    def delete(self, path):
        return self._write("DELETE", path)


def _dry_run_push(monkeypatch, tmp_path, feature_dir, states, state_id):
    """`push --dry-run --json` of the demo feature (one ticked task) against a map
    whose cache resolves every status to `state_id`."""
    import yaml
    from plane import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLANE_API_KEY", "test-key")
    fake = _DryRunPlane(states)
    monkeypatch.setattr(cli, "HttpClient", lambda *a, **k: fake)
    map_path = tmp_path / "map.yaml"
    map_path.write_text(yaml.safe_dump({
        "version": 1, "writes_confirmed": True, "links": [],
        "schema_cache": {"states": {k: state_id for k in ("todo", "doing", "verifying")}},
    }))
    rc = cli.main(["push", "--dry-run", "--json", "--feature", "demo",
                   "--workspace", "dkc", "--project", "p1",
                   "--map", str(map_path), "--specs-root", feature_dir])
    return rc, fake


@_DONE_VARIANTS
def test_dry_run_push_asking_for_done_fails_loudly(
        monkeypatch, tmp_path, capsys, feature_dir, states, done_id, done_name):
    import json
    from plane.errors import EXIT_CONFIG

    rc, fake = _dry_run_push(monkeypatch, tmp_path, feature_dir, states, done_id)

    out = json.loads(capsys.readouterr().out)
    assert rc == EXIT_CONFIG
    assert out["ok"] is False
    assert out["error"]["kind"] == "done_state_refused"
    message = out["error"]["message"]
    assert "validator" in message.lower()
    assert f'"{done_name}"' in message
    # every offending item is named, not just the first
    for tid in ("T001", "T002", "T003"):
        assert f"tasks.md#{tid}" in message
    assert [c for c in fake.calls if c[0] != "GET"] == []


@_DONE_VARIANTS
def test_control_dry_run_push_with_a_live_state_plans_cleanly(
        monkeypatch, tmp_path, capsys, feature_dir, states, done_id, done_name):
    """Same fixture, a live state: the plan prints, so the failure above is the guard."""
    import json

    rc, fake = _dry_run_push(monkeypatch, tmp_path, feature_dir, states, "st-todo")

    out = json.loads(capsys.readouterr().out)
    assert rc == 0, out
    assert out["ok"] is True and out["dry_run"] is True
    assert len(out["result"]["planned"]) == 6      # epic, 2 stages, 3 tasks
    assert [c for c in fake.calls if c[0] != "GET"] == []


def test_control_cancelled_state_is_not_done_in_the_plan(
        monkeypatch, tmp_path, capsys, feature_dir):
    """With groups present the plan check reads the group: "Closed" (cancelled) passes."""
    import json

    states = [{"id": "st-closed", "name": "Closed", "group": "cancelled"},
              {"id": "st-shipped", "name": "Shipped", "group": "completed"}]
    rc, _ = _dry_run_push(monkeypatch, tmp_path, feature_dir, states, "st-closed")

    assert rc == 0, capsys.readouterr().out


def test_validate_plan_is_pure_and_names_every_offender():
    from plane.errors import DoneStateRefused
    from plane.sync.actions import Action

    actions = [
        Action(op="create_epic", local_ref="specs/demo/", plane_type="epic",
               payload={"name": "demo"}, reason="new"),
        Action(op="create_work_item", local_ref="specs/demo/tasks.md#T001",
               plane_type="work_item", payload={"name": "a", "state": "d1"}, reason="new"),
        Action(op="patch_work_item", local_ref="specs/demo/tasks.md#T002",
               plane_type="work_item", plane_id="w2", payload={"state": "d1"},
               reason="state"),
        Action(op="patch_work_item", local_ref="specs/demo/tasks.md#T003",
               plane_type="work_item", plane_id="w3", payload={"state": "live"},
               reason="state"),
    ]
    planner.validate_plan(actions, {})                    # nothing completed: passes
    planner.validate_plan(actions[3:], {"d1": "Done"})   # live state only: passes

    with pytest.raises(DoneStateRefused) as exc:
        planner.validate_plan(actions, {"d1": "Done"})
    msg = str(exc.value)
    assert "2 item(s)" in msg
    assert "tasks.md#T001" in msg and "tasks.md#T002" in msg
    assert "tasks.md#T003" not in msg


# -- Verifying, never Done (030 T005, R4, FR-013) -----------------------------------

from plane.local.artifacts import TaskRow
from plane.sync import diff

_WITH_STATE = {"states": {"todo": "s1", "doing": "s2", "verifying": "sv", "done": "sd"},
               "verifying_label_id": "lv"}
_LABEL_ONLY = {"states": {"todo": "s1", "doing": "s2", "done": "sd"},
               "verifying_label_id": "lv"}


def _task(done):
    return TaskRow(tid="T001", description="x", done=done)


def test_ticked_task_maps_to_verifying_not_done():
    assert diff._state_id_for(_task(True), _WITH_STATE) == "sv"
    assert diff._state_id_for(_task(False), _WITH_STATE) == "s1"
    payload = diff.work_item_create_payload(_task(True), _WITH_STATE)
    assert payload["state"] == "sv" and "labels" not in payload


def test_ticked_task_without_verifying_state_gets_the_label():
    payload = diff.work_item_create_payload(_task(True), _LABEL_ONLY)
    assert "state" not in payload                   # never Done, even though it exists
    assert payload["labels"] == ["lv"]
    assert "labels" not in diff.work_item_create_payload(_task(False), _LABEL_ONLY)


def test_label_patch_keeps_the_items_other_labels():
    remote = {"name": "T001: x", "state": {"id": "s1"}, "labels": [{"id": "l-managed"}]}
    patch, reason, skip = diff.work_item_diff(_task(True), remote, _LABEL_ONLY)
    assert patch == {"labels": ["l-managed", "lv"]} and reason == "labels" and skip is None
    remote["labels"] = ["l-managed", "lv"]          # already labelled: no drift
    assert diff.work_item_diff(_task(True), remote, _LABEL_ONLY) == ({}, "", None)


@pytest.mark.parametrize("closed,ticked,expected", [
    (True, True, "verifying"), (True, False, "verifying"),
    (False, True, "doing"), (False, False, "todo")])
def test_stage_status(closed, ticked, expected):
    assert diff.stage_status(closed, ticked) == expected


def test_closed_stage_resolves_to_verifying_or_the_label():
    assert diff.resolve_status(diff.stage_status(True, True), _WITH_STATE) == ("sv", None)
    assert diff.resolve_status(diff.stage_status(True, True), _LABEL_ONLY) == (None, "lv")
    assert diff.resolve_status("doing", _LABEL_ONLY) == ("s2", None)


def test_push_plan_never_asks_for_done(feature_dir, tmp_path):
    """The demo feature's ticked T002 lands in Verifying; no action names Done."""
    feat = load_feature(feature_dir, "demo")
    mt = MapTable(str(tmp_path / "map.yaml"))
    mt.set_schema_cache({**_WITH_STATE, "properties": {}})
    actions, _, _ = planner.build_plan(feat, {}, mt)
    states = {a.local_ref.rsplit("#", 1)[-1]: a.payload.get("state")
              for a in actions if a.op == "create_work_item"}
    assert states == {"T001": "s1", "T002": "sv", "T003": "s1",
                      "stage:demo/1": "s1", "stage:demo/2": "s1"}
    planner.validate_plan(actions, {"sd": "Done"})   # no raise
