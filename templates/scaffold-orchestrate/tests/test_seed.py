"""seed.run_seed — idempotency, epic->parent fallback, dry-run plan (no network)."""

from plane.sync import seed
from plane.errors import NotFoundError


class FakeClient:
    def __init__(self, store, workspace, project_id, *, epics_enabled=True):
        self.store = store
        self.workspace = workspace
        self.project_id = project_id
        self.epics_enabled = epics_enabled

    def list_projects(self):
        return list(self.store["projects"].values())

    def create_project(self, body):
        pid = "proj_" + body["identifier"]
        p = {"id": pid, "name": body["name"], "identifier": body["identifier"]}
        self.store["projects"][pid] = p
        return p

    def list_work_items(self, *, fields=None, expand=None):
        return [w for w in self.store["wis"].values() if w["project"] == self.project_id]

    def create_epic(self, body):
        if not self.epics_enabled:
            raise NotFoundError("404")
        wid = "epic_" + body["external_id"]
        self.store["wis"][wid] = {"id": wid, "project": self.project_id,
                                  "external_id": body["external_id"], "kind": "epic"}
        return self.store["wis"][wid]

    def create_work_item(self, body):
        wid = "wi_" + body["external_id"]
        self.store["wis"][wid] = {"id": wid, "project": self.project_id,
                                  "external_id": body["external_id"],
                                  "parent": body.get("parent")}
        return self.store["wis"][wid]


MANIFEST = {
    "default_workspace": "dkc",
    "clients": [{
        "name": "Acme", "slug": "acme", "project": "Acme — Engagement",
        "epics": [{"name": "Discovery", "work_items": ["Kickoff", "Data access"]}],
    }],
}


def _factory(store, **kw):
    return lambda ws, pid: FakeClient(store, ws, pid, **kw)


def test_creates_project_tracking_and_work_items():
    store = {"projects": {}, "wis": {}}
    res = seed.run_seed(MANIFEST, _factory(store), dry_run=False)
    kinds = [c.get("type") for c in res["created"]]
    assert "project" in kinds
    assert any(k in ("epic", "tracking_work_item") for k in kinds)
    assert sum(1 for c in res["created"] if c["type"] == "work_item") == 2
    assert not res["errors"]


def test_idempotent_rerun_creates_nothing_new():
    store = {"projects": {}, "wis": {}}
    seed.run_seed(MANIFEST, _factory(store), dry_run=False)
    res2 = seed.run_seed(MANIFEST, _factory(store), dry_run=False)
    assert res2["created"] == []                       # everything already exists
    assert any(e["type"] == "project" for e in res2["existing"])


def test_epic_falls_back_to_parent_work_item():
    store = {"projects": {}, "wis": {}}
    res = seed.run_seed(MANIFEST, _factory(store, epics_enabled=False), dry_run=False)
    assert any(c["type"] == "tracking_work_item" for c in res["created"])


def test_dry_run_plans_full_tree_without_writing():
    store = {"projects": {}, "wis": {}}
    res = seed.run_seed(MANIFEST, _factory(store), dry_run=True)
    assert res["dry_run"] is True
    assert store["projects"] == {} and store["wis"] == {}   # nothing created
    # project + tracking + 2 work items = 4 planned
    assert len(res["created"]) == 4
