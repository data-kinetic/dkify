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
    mt.set_schema_cache({"states": {"todo": "s1", "doing": "s2", "done": "s3"}, "properties": {}})
    actions, conflicts, _ = planner.build_plan(feat, {}, mt)
    ops = sorted(a.op for a in actions)
    assert ops == ["create_epic", "create_work_item", "create_work_item", "create_work_item"]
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
    mt.set_schema_cache({"states": {"todo": "s1", "doing": "s2", "done": "s3"}, "properties": {}})
    c = _StubClient()
    res = reconcile.sync(c, feat, mt, dry_run=False, require_schema=True)
    assert len(res["created"]) == 4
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
