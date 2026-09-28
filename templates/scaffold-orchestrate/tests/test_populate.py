"""populate.apply_populate — project/label/cycle/module/work-item upsert, attach,
idempotency, dry-run plan, allow-delete drift. No network."""

from plane.sync import populate


class FakeClient:
    def __init__(self, store, ws, pid):
        self.store, self.ws, self.pid = store, ws, pid

    # workspace + project
    def list_projects(self):
        return list(self.store["projects"].values())

    def list_members(self):
        return [{"member": {"id": "u_nick", "display_name": "Nick King",
                            "email": "nick@datakinetic.com"}}]

    def create_project(self, body):
        pid = "p_" + body["identifier"]
        p = {"id": pid, "name": body["name"], "identifier": body["identifier"]}
        self.store["projects"][pid] = p
        return p

    def enable_features(self, flags):
        self.store.setdefault("features", {}).setdefault(self.pid, {}).update(flags)

    def patch_project(self, body):
        self.store["projects"][self.pid].update(body)

    # labels
    def list_labels(self):
        return [dict(l) for l in self.store["labels"].get(self.pid, [])]

    def create_label(self, body):
        self.store["labels"].setdefault(self.pid, []).append({"id": "lb_" + body["name"], **body})

    # cycles / modules
    def list_cycles(self):
        return [dict(c) for c in self.store["cycles"].get(self.pid, {}).values()]

    def create_cycle(self, body):
        cid = "cy_" + body["external_id"]
        self.store["cycles"].setdefault(self.pid, {})[cid] = {"id": cid, **body}
        return {"id": cid}

    def patch_cycle(self, cid, body):
        self.store["cycles"][self.pid][cid].update(body)

    def attach_cycle_work_items(self, cid, ids):
        self.store["cycle_members"].setdefault(cid, []).extend(ids)

    def list_modules(self):
        return [dict(m) for m in self.store["modules"].get(self.pid, {}).values()]

    def create_module(self, body):
        mid = "mod_" + body["external_id"]
        self.store["modules"].setdefault(self.pid, {})[mid] = {"id": mid, **body}
        return {"id": mid}

    def patch_module(self, mid, body):
        self.store["modules"][self.pid][mid].update(body)

    def attach_module_work_items(self, mid, ids):
        self.store["module_members"].setdefault(mid, []).extend(ids)

    # states + work items
    def list_states(self):
        return [{"name": n, "id": "st_" + n} for n in
                ("Backlog", "Todo", "In Progress", "Done", "Cancelled")]

    def list_work_items(self, *, fields=None, expand=None):
        return [dict(w) for w in self.store["wis"].get(self.pid, {}).values()]

    def create_work_item(self, body):
        wid = "w_" + body["external_id"]
        self.store["wis"].setdefault(self.pid, {})[wid] = {"id": wid, **body}
        return {"id": wid}

    def patch_work_item(self, wid, body):
        self.store["wis"][self.pid][wid].update(body)

    def delete_work_item(self, wid):
        self.store["wis"][self.pid].pop(wid, None)


def _store(with_project=False):
    s = {"projects": {}, "labels": {}, "cycles": {}, "modules": {}, "wis": {},
         "cycle_members": {}, "module_members": {}}
    if with_project:
        s["projects"]["p_AGENT"] = {"id": "p_AGENT", "name": "Agentic Platform",
                                    "identifier": "AGENT"}
    return s


def _factory(store):
    return lambda ws, pid: FakeClient(store, ws, pid)


MANIFEST = {
    "workspace": "moon-knight",
    "projects": [{
        "key": "agentic-platform", "name": "Agentic Platform", "identifier": "AGENT",
        "labels": ["dk:agent", "dk:seed"],
        "cycles": [{"key": "mvp", "name": "MVP", "start": "2026-07-01", "end": "2026-07-31"}],
        "modules": [{"key": "plane-integration", "name": "Plane Integration"}],
        "work_items": [
            {"key": "api-wrapper", "name": "Build wrapper", "state": "In Progress",
             "priority": "high", "cycle": "mvp", "module": "plane-integration",
             "description_html": "<p>x</p>"},
            {"key": "populate-verb", "name": "Populate verb", "state": "Backlog"},
        ],
    }],
}


def test_creates_everything_and_attaches():
    store = _store()
    res = populate.apply_populate(_factory(store), MANIFEST, dry_run=False)
    row = res["projects"][0]
    assert row["created"] is True
    assert row["labels"]["create"] == 2
    assert row["cycles"]["create"] == 1 and row["modules"]["create"] == 1
    assert row["work_items"]["create"] == 2
    # work item attached to its cycle + module
    assert store["cycle_members"]["cy_cy:agentic-platform/mvp"] == ["w_wi:agentic-platform/api-wrapper"]
    assert store["module_members"]["mod_mod:agentic-platform/plane-integration"] == \
        ["w_wi:agentic-platform/api-wrapper"]
    # state name mapped to id
    wi = store["wis"]["p_AGENT"]["w_wi:agentic-platform/api-wrapper"]
    assert wi["state"] == "st_In Progress" and wi["priority"] == "high"


def test_idempotent_rerun():
    store = _store()
    populate.apply_populate(_factory(store), MANIFEST, dry_run=False)
    res2 = populate.apply_populate(_factory(store), MANIFEST, dry_run=False)
    row = res2["projects"][0]
    assert row["created"] is False
    assert row["labels"]["create"] == 0
    assert row["cycles"]["create"] == 0 and row["modules"]["create"] == 0
    assert row["work_items"]["create"] == 0 and row["work_items"]["update"] == 0


def test_dry_run_plans_without_writing():
    store = _store()
    res = populate.apply_populate(_factory(store), MANIFEST, dry_run=True)
    assert store["projects"] == {} and store["wis"] == {}
    row = res["projects"][0]
    assert row["created"] == "would-create"
    assert row["planned"] == {"labels": 2, "cycles": 1, "modules": 1, "work_items": 2}


def test_change_one_field_one_patch():
    store = _store()
    populate.apply_populate(_factory(store), MANIFEST, dry_run=False)
    # flip api-wrapper state Backlog
    m2 = {"workspace": "moon-knight", "projects": [dict(MANIFEST["projects"][0])]}
    m2["projects"][0]["work_items"] = [
        {**MANIFEST["projects"][0]["work_items"][0], "state": "Done"},
        MANIFEST["projects"][0]["work_items"][1],
    ]
    res = populate.apply_populate(_factory(store), m2, dry_run=False)
    row = res["projects"][0]
    assert row["work_items"]["update"] == 1 and row["work_items"]["create"] == 0
    assert store["wis"]["p_AGENT"]["w_wi:agentic-platform/api-wrapper"]["state"] == "st_Done"


def test_allow_delete_removes_drift_only_when_flagged():
    store = _store()
    populate.apply_populate(_factory(store), MANIFEST, dry_run=False)
    # inject a stray dkplane work item for this project key
    store["wis"]["p_AGENT"]["w_wi:agentic-platform/stale"] = {
        "id": "w_wi:agentic-platform/stale", "external_id": "wi:agentic-platform/stale",
        "name": "stale"}
    # without allow_delete: kept
    populate.apply_populate(_factory(store), MANIFEST, dry_run=False)
    assert "w_wi:agentic-platform/stale" in store["wis"]["p_AGENT"]
    # with allow_delete: removed
    res = populate.apply_populate(_factory(store), MANIFEST, dry_run=False, allow_delete=True)
    assert "w_wi:agentic-platform/stale" not in store["wis"]["p_AGENT"]
    assert res["projects"][0]["work_items"]["delete"] == 1


def test_missing_workspace_errors_gracefully():
    res = populate.apply_populate(_factory(_store()), {"projects": []}, dry_run=False)
    assert res["errors"] and "workspace" in res["errors"][0]


def test_work_item_dates_and_assignee():
    store = _store()
    m = {"workspace": "moon-knight", "assignee": "nick", "projects": [{
        "key": "p", "name": "P", "identifier": "P",
        "cycles": [{"key": "c", "name": "C"}], "modules": [{"key": "m", "name": "M"}],
        "work_items": [{"key": "w1", "name": "Dated item", "state": "In Progress",
                        "priority": "high", "start": "2026-06-26", "target": "2026-07-03",
                        "cycle": "c", "module": "m"}]}]}
    res = populate.apply_populate(_factory(store), m, dry_run=False)
    assert res["assignee_id"] == "u_nick"
    wi = store["wis"]["p_P"]["w_wi:p/w1"]
    assert wi["start_date"] == "2026-06-26" and wi["target_date"] == "2026-07-03"
    assert wi["assignees"] == ["u_nick"]
    # idempotent: dates + assignee don't churn on re-run
    res2 = populate.apply_populate(_factory(store), m, dry_run=False)
    assert res2["projects"][0]["work_items"] == {"create": 0, "update": 0, "delete": 0}


def test_dangling_cycle_module_refs_surface_in_dry_run():
    store = _store()
    m = {"workspace": "moon-knight", "projects": [{
        "key": "p", "name": "P", "identifier": "P",
        "cycles": [{"key": "mvp", "name": "MVP"}],
        "modules": [{"key": "m1", "name": "M1"}],
        "work_items": [
            {"key": "ok", "name": "ok", "cycle": "mvp", "module": "m1"},
            {"key": "bad", "name": "bad", "cycle": "nope", "module": "ghost"},
        ]}]}
    res = populate.apply_populate(_factory(store), m, dry_run=True)
    errs = res["projects"][0]["errors"]
    assert any("unknown cycle 'nope'" in e for e in errs)
    assert any("unknown module 'ghost'" in e for e in errs)
    assert store["projects"] == {}        # dry-run still wrote nothing


# -- Verifying and its label fallback (030 T005, FR-013) ------------------------------

def _verifying_manifest():
    return {"workspace": "moon-knight", "projects": [{
        "key": "p", "name": "P", "identifier": "P",
        "labels": ["dk:managed", "dk:verifying"],
        "work_items": [{"key": "w1", "name": "Shipped feature", "state": "Verifying"}]}]}


def test_verifying_without_the_state_falls_back_to_the_label():
    store = _store()      # FakeClient's states have no Verifying
    populate.apply_populate(_factory(store), _verifying_manifest(), dry_run=False)
    wi = store["wis"]["p_P"]["w_wi:p/w1"]
    assert "state" not in wi
    assert wi["labels"] == ["lb_dk:verifying"]
    # idempotent: the label is already there
    res = populate.apply_populate(_factory(store), _verifying_manifest(), dry_run=False)
    assert res["projects"][0]["work_items"]["update"] == 0


def test_verifying_label_patch_keeps_other_labels():
    store = _store()
    populate.apply_populate(_factory(store), _verifying_manifest(), dry_run=False)
    wi = store["wis"]["p_P"]["w_wi:p/w1"]
    wi["labels"] = ["lb_other"]                         # a human relabelled it
    populate.apply_populate(_factory(store), _verifying_manifest(), dry_run=False)
    assert wi["labels"] == ["lb_other", "lb_dk:verifying"]


def test_verifying_uses_the_projects_own_state_name():
    class WithVerifying(FakeClient):
        def list_states(self):
            return super().list_states() + [{"name": "In Verification", "id": "st_iv"}]
    store = _store()
    populate.apply_populate(lambda ws, pid: WithVerifying(store, ws, pid),
                            _verifying_manifest(), dry_run=False)
    wi = store["wis"]["p_P"]["w_wi:p/w1"]
    assert wi["state"] == "st_iv" and "labels" not in wi
