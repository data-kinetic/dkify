"""lifecycle.apply_lifecycle — builds per-stage Epics + checklist Work Items (via the
handover engine) and gate Milestones; idempotent; dry-run plans without writing."""

from plane.sync import lifecycle


class FakeClient:
    def __init__(self, store, ws, pid):
        self.store, self.ws, self.pid = store, ws, pid

    def list_projects(self):
        return list(self.store["projects"].values())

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
        self.store["wis"][wid] = {"id": wid, "project": self.pid, "parent": None, **body}
        return self.store["wis"][wid]

    def patch_work_item(self, wid, body):
        self.store["wis"][wid].update(body)

    def add_comment(self, wid, body):
        self.store.setdefault("comments", []).append((wid, body))

    def add_link(self, wid, body):
        self.store.setdefault("links", []).append((wid, body))

    # milestones
    def list_milestones(self):
        return [dict(m) for m in self.store["milestones"].values()]

    def create_milestone(self, body):
        mid = "ms_" + body["external_id"]
        self.store["milestones"][mid] = {"id": mid, **body}
        return self.store["milestones"][mid]

    def patch_milestone(self, mid, body):
        self.store["milestones"][mid].update(body)


TEMPLATE = {"stages": [
    {"name": "Initiation", "gate": {"title": "Initiation complete"},
     "features": "Plane: lead/cover/icon; brief Page; enable Epics.",
     "checklist": ["Bind project", "Set lead/cover/icon", "Publish brief Page"]},
    {"name": "Delivery", "gate": {"title": "Delivery & sign-off"},
     "features": "Plane: Cycles; states; PRs via links.",
     "checklist": ["Break into Cycles", "Implement + track states"]},
]}


def _store():
    return {"projects": {"p1": {"id": "p1", "name": "Karo — Price Elasticity Study",
                                "identifier": "KARO"}},
            "epics": {}, "wis": {}, "milestones": {}}


def _factory(store):
    return lambda ws, pid: FakeClient(store, ws, pid)


SPEC = {"name": "Karo", "slug": "karo", "workspace": "blai",
        "project": "Karo — Price Elasticity Study"}


def test_creates_epics_checklist_items_and_gate_milestones():
    store = _store()
    res = lifecycle.apply_lifecycle(_factory(store), SPEC, TEMPLATE,
                                    assignee="nick", dry_run=False)
    # one epic per stage
    assert {e["name"] for e in store["epics"].values()} == {
        "Lifecycle — Initiation", "Lifecycle — Delivery"}
    # checklist items become work items, nested under their stage epic, with the
    # features note as a comment
    assert len(store["wis"]) == 5
    assert all(w["parent"] and w["parent"].startswith("e_") for w in store["wis"].values())
    assert store["comments"]                        # feature notes attached
    # gate milestones rendered on the overview namespace
    assert res["milestones"]["create"] == 2
    assert len(store["milestones"]) == 2
    assert res["lifecycle_stages"] == ["Initiation", "Delivery"]
    # epics pinned in the lifecycle `lc-ep:` namespace (NOT handover's `ho-ep:`),
    # so they never collide with a project's existing handover epics.
    assert {e["external_id"] for e in store["epics"].values()} == {
        "lc-ep:karo/1", "lc-ep:karo/2"}


def test_idempotent_rerun():
    store = _store()
    lifecycle.apply_lifecycle(_factory(store), SPEC, TEMPLATE, assignee="nick", dry_run=False)
    res2 = lifecycle.apply_lifecycle(_factory(store), SPEC, TEMPLATE,
                                     assignee="nick", dry_run=False)
    assert res2["created"] == 0                     # work items already exist
    assert res2["milestones"]["create"] == 0        # milestones already exist
    assert len(store["wis"]) == 5 and len(store["milestones"]) == 2


def test_single_stage_filter():
    store = _store()
    res = lifecycle.apply_lifecycle(_factory(store), SPEC, TEMPLATE, assignee="nick",
                                    dry_run=False, stage="Initiation")
    assert res["lifecycle_stages"] == ["Initiation"]
    assert {e["name"] for e in store["epics"].values()} == {"Lifecycle — Initiation"}
    assert len(store["wis"]) == 3
    assert len(store["milestones"]) == 1


def test_dry_run_plans_without_writing():
    store = _store()
    res = lifecycle.apply_lifecycle(_factory(store), SPEC, TEMPLATE,
                                    assignee="nick", dry_run=True)
    assert store["wis"] == {} and store["epics"] == {} and store["milestones"] == {}
    assert len(res["planned"]) == 5
    assert res["milestones"]["create"] == 2
