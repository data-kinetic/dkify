"""enrich — manifest-driven: ensure Epics, wire work items under them by name,
fill assignees/dates, delete leftover [Tracking]. No network."""

from plane.sync import enrich as enrich_mod


class FakeClient:
    def __init__(self, store, ws, pid):
        self.store, self.workspace, self.project_id = store, ws, pid

    def list_projects(self):
        return list(self.store["projects"].values())

    def enable_epics(self):
        self.store.setdefault("epics_enabled", set()).add(self.project_id)

    def list_epics(self):
        return [dict(e) for e in self.store["epics"].values() if e["project"] == self.project_id]

    def list_work_items(self, *, fields=None, expand=None):
        return [dict(w) for w in self.store["wis"].values() if w["project"] == self.project_id]

    def create_epic(self, body):
        eid = "epic_" + body["external_id"]
        e = {"id": eid, "project": self.project_id, "name": body["name"],
             "external_id": body["external_id"], "assignees": body.get("assignees", [])}
        self.store["epics"][eid] = e
        # epics also appear in the work-items list (Epic-typed)
        self.store["wis"][eid] = {**e}
        return e

    def patch_epic(self, eid, body):
        self.store["epics"][eid].update(body)

    def patch_work_item(self, wid, body):
        self.store["wis"][wid].update(body)

    def delete_work_item(self, wid):
        self.store["wis"].pop(wid, None)


def _store(with_epics=True):
    wis = {
        "w1": {"id": "w1", "project": "p1", "name": "Kickoff", "parent": None, "assignees": []},
        "w2": {"id": "w2", "project": "p1", "name": "Build", "parent": None, "assignees": []},
        "t1": {"id": "t1", "project": "p1", "name": "[Tracking] Discovery",
               "parent": None, "assignees": []},
    }
    epics = {}
    if with_epics:
        epics["epic_ep:acme/1"] = {"id": "epic_ep:acme/1", "project": "p1",
                                   "name": "Discovery", "external_id": "ep:acme/1",
                                   "assignees": []}
        wis["epic_ep:acme/1"] = {**epics["epic_ep:acme/1"], "parent": None}
    return {"projects": {"p1": {"id": "p1", "identifier": "ACME",
                                "name": "Acme — Engagement"}},
            "epics": epics, "wis": wis}


MANIFEST = {"default_workspace": "dkc", "clients": [
    {"name": "Acme", "slug": "acme", "project": "Acme — Engagement",
     "epics": [{"name": "Discovery", "work_items": ["Kickoff", "Build"]}]}]}


def _run(store, dry_run=False):
    factory = lambda ws, pid: FakeClient(store, ws, pid)
    return enrich_mod.enrich(MANIFEST, factory, assignee="nick",
                             start_date="2026-06-21",
                             target_date_for=lambda i: "2026-08-29", dry_run=dry_run)


def test_wires_work_items_under_epic_by_name():
    store = _store()
    res = _run(store)
    assert store["wis"]["w1"]["parent"] == "epic_ep:acme/1"   # wired to the epic
    assert store["wis"]["w2"]["parent"] == "epic_ep:acme/1"
    assert store["wis"]["w1"]["assignees"] == ["nick"]
    assert store["wis"]["w1"]["start_date"] == "2026-06-21"
    assert "t1" not in store["wis"]                            # tracking removed
    assert res["wired"] == 2 and res["assigned"] == 2 and not res["errors"]


def test_creates_epic_if_missing():
    store = _store(with_epics=False)
    res = _run(store)
    assert any(e["name"] == "Discovery" for e in store["epics"].values())
    assert len(res["epics_created"]) == 1
    assert store["wis"]["w1"]["parent"].startswith("epic_")


def test_idempotent_second_run():
    store = _store()
    _run(store)
    res2 = _run(store)
    assert res2["wired"] == 0 and res2["assigned"] == 0       # already wired/assigned
    assert not res2["epics_created"]


def test_dry_run_no_writes():
    store = _store()
    res = _run(store, dry_run=True)
    assert store["wis"]["w1"]["parent"] is None               # nothing changed
    assert "t1" in store["wis"]
    assert len(res["epics_created"]) == 1                      # planned only
