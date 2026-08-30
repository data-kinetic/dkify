"""overview.apply_overview — meta PATCH, milestone upsert idempotency, brief-Page
replace, dry-run plans without writing. No network."""

import os
import tempfile

from plane.sync import overview


class FakeClient:
    def __init__(self, store, ws, pid):
        self.store, self.ws, self.pid = store, ws, pid

    # workspace reads
    def list_projects(self):
        return list(self.store["projects"].values())

    def list_members(self):
        return self.store.get("members", [])

    # project meta
    def get_project(self):
        return self.store["projects"][self.pid]

    def patch_project(self, body):
        self.store["projects"][self.pid].update(body)
        self.store.setdefault("project_patches", []).append(body)

    # pages
    def list_pages(self):
        return [dict(p) for p in self.store["pages"].values()]

    def create_page(self, body):
        pid = "pg_" + (body.get("external_id") or str(len(self.store["pages"])))
        self.store["pages"][pid] = {"id": pid, **body}
        return self.store["pages"][pid]

    def delete_page(self, page_id):
        self.store["pages"].pop(page_id, None)
        self.store.setdefault("page_deletes", []).append(page_id)

    # milestones
    def list_milestones(self):
        return [dict(m) for m in self.store["milestones"].values()]

    def create_milestone(self, body):
        mid = "ms_" + body["external_id"]
        self.store["milestones"][mid] = {"id": mid, **body}
        return self.store["milestones"][mid]

    def patch_milestone(self, mid, body):
        self.store["milestones"][mid].update(body)


def _factory(store):
    return lambda ws, pid: FakeClient(store, ws, pid)


def _store():
    return {
        "projects": {"p1": {"id": "p1", "name": "Karo — Price Elasticity Study",
                            "identifier": "KARO"}},
        "members": [{"member": {"id": "u_nick", "display_name": "Nick King",
                                "email": "nick@datakinetic.com"}}],
        "pages": {}, "milestones": {},
    }


def _spec(html_path, extra_overview=None):
    ov = {"lead": "nick", "icon": {"emoji": "📈"}, "summary": "A short pointer.",
          "brief_page": {"name": "Project Brief & Stakeholders", "html_file": html_path}}
    if extra_overview:
        ov.update(extra_overview)
    return {"name": "Karo", "slug": "karo", "workspace": "blai",
            "project": "Karo — Price Elasticity Study", "overview": ov}


def _html_file(body="<h1>Brief</h1>"):
    fd, path = tempfile.mkstemp(suffix=".html")
    with os.fdopen(fd, "w") as fh:
        fh.write(body)
    return path


def test_meta_patch_resolves_lead_and_sets_fields():
    store = _store()
    res = overview.apply_overview(_factory(store), _spec(_html_file()),
                                  assignee="fallback", dry_run=False)
    p = store["projects"]["p1"]
    assert p["project_lead"] == "u_nick"          # resolved from members
    assert p["emoji"] == "📈" and p["description"] == "A short pointer."
    assert res["meta"]["applied"] is True


def test_brief_page_created_once_idempotent():
    store = _store()
    spec = _spec(_html_file("<h1>v1</h1>"))
    r1 = overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    pages = list(store["pages"].values())
    assert len(pages) == 1 and pages[0]["external_id"] == "ov-pg:karo"
    assert r1["page"]["action"] == "create"
    # re-run: page exists -> kept (default), no delete, no duplicate
    r2 = overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    assert len(store["pages"]) == 1
    assert r2["page"]["action"] == "exists" and r2["page"]["created"] is False
    assert "page_deletes" not in store          # the keeper is never deleted


def test_brief_page_replace_flag_refreshes():
    store = _store()
    spec = _spec(_html_file("<h1>v1</h1>"))
    overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    spec2 = _spec(_html_file("<h1>v2</h1>"), {"brief_page": {
        "name": "Project Brief & Stakeholders", "html_file": _html_file("<h1>v2</h1>"),
        "replace": True}})
    r = overview.apply_overview(_factory(store), spec2, assignee="x", dry_run=False)
    assert r["page"]["action"] == "replace" and r["page"]["created"] is True
    assert store["page_deletes"]                 # old page deleted, new one created
    assert len(store["pages"]) == 1


def test_cleanup_page_ids_removes_strays():
    store = _store()
    store["pages"]["stray1"] = {"id": "stray1", "name": "Test brief"}
    spec = _spec(_html_file(), {"brief_page": {
        "name": "Project Brief & Stakeholders", "html_file": _html_file(),
        "cleanup_page_ids": ["stray1"]}})
    overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    assert "stray1" not in store["pages"]


def test_milestones_upsert_idempotent():
    store = _store()
    spec = _spec(_html_file(), {"milestones": [
        {"title": "Initiation complete", "target": "2026-07-04"},
        {"title": "Delivery & sign-off", "target": "2026-08-15"}]})
    r1 = overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    assert r1["milestones"]["create"] == 2
    assert len(store["milestones"]) == 2
    r2 = overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    assert r2["milestones"]["create"] == 0        # already present -> no dupes
    assert len(store["milestones"]) == 2


def test_page_idempotent_when_delete_unsupported_and_no_external_id():
    """Plane Cloud today: list_pages omits external_id AND DELETE 405s. Re-runs must
    match the pinned page by NAME and NOT create a duplicate (delete fails -> keep)."""
    from plane.errors import PlaneError
    store = _store()

    class LiveLike(FakeClient):
        def list_pages(self):                      # external_id not returned by Plane
            return [{"id": p["id"], "name": p["name"]} for p in self.store["pages"].values()]

        def delete_page(self, page_id):            # Plane Cloud rejects DELETE
            raise PlaneError("405 Method not allowed", http_status=405)

    factory = lambda ws, pid: LiveLike(store, ws, pid)
    spec = _spec(_html_file())
    overview.apply_overview(factory, spec, assignee="x", dry_run=False)
    assert len(store["pages"]) == 1
    res = overview.apply_overview(factory, spec, assignee="x", dry_run=False)
    assert len(store["pages"]) == 1               # no duplicate on re-run (matched by name)
    assert res["page"]["action"] == "exists" and res["page"]["created"] is False


def test_cleanup_strays_surface_for_manual_when_delete_unsupported():
    from plane.errors import PlaneError
    store = _store()
    store["pages"]["stray1"] = {"id": "stray1", "name": "Old — Brief"}

    class NoDelete(FakeClient):
        def delete_page(self, page_id):
            raise PlaneError("405", http_status=405)

    factory = lambda ws, pid: NoDelete(store, ws, pid)
    spec = _spec(_html_file(), {"brief_page": {
        "name": "Project Brief & Stakeholders", "html_file": _html_file(),
        "cleanup_page_ids": ["stray1"]}})
    res = overview.apply_overview(factory, spec, assignee="x", dry_run=False)
    assert res["page"]["manual_cleanup"] == ["stray1"]   # only the stray, not the keeper
    assert "stray1" in store["pages"]                    # couldn't delete -> still there


def test_dry_run_plans_without_writing():
    store = _store()
    spec = _spec(_html_file(), {"milestones": [{"title": "G1"}]})
    res = overview.apply_overview(_factory(store), spec, assignee="x", dry_run=True)
    assert store["pages"] == {} and store["milestones"] == {}
    assert "project_patches" not in store
    assert res["page"]["action"] == "create"
    assert res["milestones"]["create"] == 1


def test_missing_project_is_skipped():
    store = _store()
    spec = _spec(_html_file())
    spec["project"] = "Nonexistent Project"
    res = overview.apply_overview(_factory(store), spec, assignee="x", dry_run=False)
    assert res["skipped"]


def test_milestones_feature_absent_is_tolerated():
    from plane.errors import NotFoundError
    store = _store()

    class NoMilestones(FakeClient):
        def list_milestones(self):
            raise NotFoundError("milestones feature off", http_status=404)

    factory = lambda ws, pid: NoMilestones(store, ws, pid)
    spec = _spec(_html_file(), {"milestones": [{"title": "G1"}, {"title": "G2"}]})
    res = overview.apply_overview(factory, spec, assignee="x", dry_run=False)
    assert res["milestones"]["skipped"] == 2      # skipped, not fatal
    assert res["milestones"]["create"] == 0
