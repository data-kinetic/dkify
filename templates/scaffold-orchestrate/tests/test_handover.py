"""handover.apply_project — create with state/priority/assignee/dates + comment/link,
idempotent re-run, dry-run preview. No network."""

from plane.sync import handover


class FakeClient:
    def __init__(self, store, ws, pid):
        self.store, self.ws, self.pid = store, ws, pid

    def list_projects(self):
        return list(self.store["projects"].values())

    def create_project(self, body):
        pid = "p_" + body["identifier"]
        p = {"id": pid, "name": body["name"], "identifier": body["identifier"]}
        self.store["projects"][pid] = p
        return p

    def enable_epics(self):
        pass

    def list_states(self):
        return [{"name": n, "id": "st_" + n} for n in
                ("Backlog", "Todo", "In Progress", "Done", "Cancelled")]

    def list_epics(self):
        return [dict(e) for e in self.store["epics"].values() if e["project"] == self.pid]

    def create_epic(self, body):
        eid = "e_" + body["external_id"]
        e = {"id": eid, "project": self.pid, "name": body["name"],
             "external_id": body["external_id"]}
        self.store["epics"][eid] = e
        return e

    def list_work_items(self, *, fields=None, expand=None):
        return [dict(w) for w in self.store["wis"].values() if w["project"] == self.pid]

    def create_work_item(self, body):
        wid = "w_" + body["external_id"]
        w = {"id": wid, "project": self.pid, "parent": None, **body}
        self.store["wis"][wid] = w
        return w

    def patch_work_item(self, wid, body):
        self.store["wis"][wid].update(body)

    def add_comment(self, wid, body):
        self.store.setdefault("comments", []).append((wid, body))

    def add_link(self, wid, body):
        self.store.setdefault("links", []).append((wid, body))


SPEC = {
    "name": "Vertex", "slug": "vertex", "workspace": "blai",
    "project": "Vertex — Insight Repository",
    "epics": [{"name": "SOW & Contract", "work_items": [
        {"name": "Review SOW clauses", "state": "In Progress", "priority": "urgent",
         "start": "2026-06-21", "target": "2026-06-24", "responsible": "Nick",
         "comment": "DK fees $130k.",
         "links": [{"title": "SOW", "url": "https://x/doc"}]},
    ]}],
}


def _store(with_project=True):
    projects = {}
    if with_project:
        projects["p1"] = {"id": "p1", "name": "Vertex — Insight Repository", "identifier": "VRTX"}
    return {"projects": projects, "epics": {}, "wis": {}}


def _factory(store):
    return lambda ws, pid: FakeClient(store, ws, pid)


def test_creates_with_full_payload_comment_and_link():
    store = _store()
    res = handover.apply_project(_factory(store), SPEC, assignee="nick", dry_run=False)
    assert res["created"] == 1 and res["comments"] == 1 and res["links"] == 1
    w = next(iter(store["wis"].values()))
    assert w["state"] == "st_In Progress" and w["priority"] == "urgent"
    assert w["assignees"] == ["nick"] and w["target_date"] == "2026-06-24"
    assert w["parent"] and w["parent"].startswith("e_")          # nested under epic
    assert not res["errors"]


def test_creates_project_when_missing():
    store = _store(with_project=False)
    spec = {**SPEC, "identifier": "AZ", "project": "AstraZeneca — Synthetic AdBoard"}
    res = handover.apply_project(_factory(store), spec, assignee="nick", dry_run=False)
    assert res["project_created"] is True
    assert any(p["name"] == "AstraZeneca — Synthetic AdBoard" for p in store["projects"].values())


def test_idempotent_rerun_no_dupe_comments():
    store = _store()
    handover.apply_project(_factory(store), SPEC, assignee="nick", dry_run=False)
    res2 = handover.apply_project(_factory(store), SPEC, assignee="nick", dry_run=False)
    assert res2["created"] == 0                                  # already exists
    assert res2["comments"] == 0 and res2["links"] == 0          # not re-added
    assert len(store["wis"]) == 1


def test_explicit_external_id_pins_existing_item():
    # an item carrying an explicit external_id matches a pre-existing item created
    # under another namespace (e.g. seed `wi:`) -> update, never duplicate.
    store = _store()
    store["wis"]["pre"] = {"id": "pre", "project": "p1", "name": "Review SOW clauses",
                           "external_id": "wi:vertex/2.1", "parent": None, "assignees": []}
    spec = {"name": "Vertex", "slug": "vertex", "workspace": "blai",
            "project": "Vertex — Insight Repository",
            "epics": [{"name": "Contract", "work_items": [
                {"name": "Review SOW clauses", "external_id": "wi:vertex/2.1",
                 "state": "In Progress", "priority": "urgent"}]}]}
    res = handover.apply_project(_factory(store), spec, assignee="nick", dry_run=False)
    assert res["created"] == 0                       # pinned id matched -> no dupe
    assert store["wis"]["pre"]["state"] == "st_In Progress"
    assert "w_wi:vertex/2.1" not in store["wis"]


def test_dry_run_plans_without_writing():
    store = _store()
    res = handover.apply_project(_factory(store), SPEC, assignee="nick", dry_run=True)
    assert store["wis"] == {} and "comments" not in store
    assert len(res["planned"]) == 1
    assert res["planned"][0]["action"] == "create"
    assert res["planned"][0]["priority"] == "urgent"
