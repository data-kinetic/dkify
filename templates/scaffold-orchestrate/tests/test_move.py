"""move_project — recreate a project's full structure in another workspace, then
optionally delete the source. No network."""

from plane.sync import move as move_mod


class FakeClient:
    def __init__(self, world, ws, pid):
        self.world, self.ws, self.pid = world, ws, pid

    def _store(self):
        return self.world[self.ws]

    def list_projects(self):
        return list(self._store()["projects"].values())

    def create_project(self, body):
        pid = f"{self.ws}_proj_{body['identifier']}"
        p = {"id": pid, "name": body["name"], "identifier": body["identifier"]}
        self._store()["projects"][pid] = p
        return p

    def delete_project(self, pid):
        self._store()["projects"].pop(pid, None)
        for k in [k for k, v in self._store()["wis"].items() if v["project"] == pid]:
            self._store()["wis"].pop(k)
        for k in [k for k, v in self._store()["epics"].items() if v["project"] == pid]:
            self._store()["epics"].pop(k)

    def enable_epics(self):
        pass

    def list_epics(self):
        return [dict(e) for e in self._store()["epics"].values() if e["project"] == self.pid]

    def list_work_items(self, *, fields=None, expand=None):
        return [dict(w) for w in self._store()["wis"].values() if w["project"] == self.pid]

    def create_epic(self, body):
        eid = f"{self.ws}_epic_{len(self._store()['epics'])}"
        e = {"id": eid, "project": self.pid, "name": body["name"], "parent": None,
             "external_id": body.get("external_id")}
        self._store()["epics"][eid] = e
        self._store()["wis"][eid] = {**e}
        return e

    def create_work_item(self, body):
        wid = f"{self.ws}_wi_{len(self._store()['wis'])}"
        w = {"id": wid, "project": self.pid, "name": body["name"], "parent": None,
             "external_id": body.get("external_id")}
        self._store()["wis"][wid] = w
        return w

    def patch_work_item(self, wid, body):
        self._store()["wis"][wid].update(body)


def _world():
    return {
        "dkc": {
            "projects": {"p1": {"id": "p1", "name": "BLAI Thing", "identifier": "BLAIT"}},
            "epics": {"e1": {"id": "e1", "project": "p1", "name": "Epic A",
                             "external_id": "ep:x/1", "assignees": []}},
            "wis": {
                "e1": {"id": "e1", "project": "p1", "name": "Epic A", "parent": None},
                "w1": {"id": "w1", "project": "p1", "name": "Task 1", "parent": "e1",
                       "assignees": [{"id": "nick"}], "start_date": "2026-06-21",
                       "target_date": "2026-08-29", "external_id": "wi:x/1.1"},
            },
        },
        "blai": {"projects": {}, "epics": {}, "wis": {}},
    }


def _factory(world):
    return lambda ws, pid: FakeClient(world, ws, pid)


def test_move_recreates_and_deletes_source():
    world = _world()
    res = move_mod.move_project(_factory(world), name="BLAI Thing", from_ws="dkc",
                                to_ws="blai", dry_run=False, delete_source=True)
    assert res["epics"] == 1 and res["work_items"] == 1 and res["wired"] == 1
    assert res["deleted_source"] is True and not res["errors"]
    # target has the project + epic + task wired
    blai = world["blai"]
    assert any(p["name"] == "BLAI Thing" for p in blai["projects"].values())
    tasks = [w for w in blai["wis"].values() if w["name"] == "Task 1"]
    assert tasks and tasks[0]["parent"] is not None
    # source gone
    assert world["dkc"]["projects"] == {}


def test_move_dry_run_no_writes():
    world = _world()
    res = move_mod.move_project(_factory(world), name="BLAI Thing", from_ws="dkc",
                                to_ws="blai", dry_run=True, delete_source=True)
    assert res["dry_run"] and "plan" in res
    assert world["blai"]["projects"] == {}        # nothing created
    assert world["dkc"]["projects"] != {}         # source untouched


def test_move_missing_source():
    world = _world()
    res = move_mod.move_project(_factory(world), name="Nope", from_ws="dkc",
                                to_ws="blai", dry_run=False, delete_source=True)
    assert res["errors"] and not res["deleted_source"]
