"""PlaneClient — typed resource methods built on the HTTP + pagination layers.

Read methods are trusted. Write methods (create_*/patch_*/attach_*) route through
_guarded_write(), which refuses to execute unless writes are confirmed for the binding
(endpoints confirmed at `bind`). This keeps the Epic/work-item write path gated until
the open API questions are resolved (see .dk/memory/plane-schema-mapping.md).

The same gate is the Done guard (FR-014): a payload whose `state` is in Plane's
completed group raises DoneStateRefused before any request. Only the validator
(DKOSPLAT-57) moves work to Done. The client resolves the completed states itself, with
one `GET states/` on the first write that names a state, rather than trusting a cached
map: a mis-mapped cache is exactly what the guard exists for.
"""

from __future__ import annotations

import re

from . import endpoints as ep
from .errors import ConfigError, DoneStateRefused, NotFoundError
from .pagination import collect, paginate
from .schema import cancelled_state_ids, completed_state_ids

REF_PATTERN = re.compile(r"^([A-Za-z][A-Za-z0-9]*)-(\d+)$")


def parse_ref(ref):
    """Split `DKOSPLAT-61` into `("DKOSPLAT", "61")`; None when it is not a reference."""
    m = REF_PATTERN.match(str(ref).strip())
    return (m.group(1).upper(), m.group(2)) if m else None


class PlaneClient:
    def __init__(self, http, config, *, writes_confirmed=False):
        self.http = http
        self.config = config
        self.writes_confirmed = writes_confirmed
        self._completed = None
        self._cancelled = None

    # -- workspace reads ------------------------------------------------------
    def current_user(self):
        return self.http.get(ep.CURRENT_USER)

    def list_projects(self):
        path = ep.fill(ep.PROJECTS, ws=self.config.workspace_slug)
        return collect(self.http, path, fields=["id", "name", "identifier"],
                       per_page=self.config.per_page)

    def list_members(self):
        path = ep.fill(ep.WORKSPACE_MEMBERS, ws=self.config.workspace_slug)
        return collect(self.http, path, per_page=self.config.per_page)

    # -- project reads --------------------------------------------------------
    def _proj(self, template, **kw):
        return ep.fill(template, ws=self.config.workspace_slug,
                       proj=self.config.project_id, **kw)

    # `sequence_id` is the number in an item's human reference, `<PROJECT>-<seq>`.
    WORK_ITEM_FIELDS = ["id", "name", "state", "labels", "sequence_id", "updated_at"]

    def list_work_items(self, *, fields=None, expand=None):
        fields = fields or self.WORK_ITEM_FIELDS
        return collect(self.http, self._proj(ep.WORK_ITEMS),
                       fields=fields, expand=expand, per_page=self.config.per_page)

    def iter_work_items(self, *, fields=None, expand=None):
        fields = fields or self.WORK_ITEM_FIELDS
        return paginate(self.http, self._proj(ep.WORK_ITEMS),
                        fields=fields, expand=expand, per_page=self.config.per_page)

    def get_work_item(self, work_item_id, *, fields=None):
        return self.http.get(self._proj(ep.WORK_ITEM, id=work_item_id),
                             fields=fields or self.WORK_ITEM_FIELDS)

    def find_work_item_by_ref(self, ref):
        """The work item `<PROJECT>-<seq>` names in the bound project, or None.

        One direct fetch, Plane's "get work item by identifier"
        (`GET workspaces/<slug>/work-items/<PROJECT>-<seq>/`); a 404 is None. That path
        is workspace-scoped, so the bound project's `identifier` is checked first: a
        reference into another project is None -- the binding is one project, and
        adopting a foreign item would link it silently.
        """
        parsed = parse_ref(ref)
        if parsed is None:
            return None
        identifier, seq = parsed
        if identifier != str(self.get_project().get("identifier", "")).upper():
            return None
        path = ep.fill(ep.WORK_ITEM_BY_REF, ws=self.config.workspace_slug,
                       ref=f"{identifier}-{seq}")
        try:
            return self.http.get(path, fields=["id", "name", "sequence_id"])
        except NotFoundError:
            return None

    def work_item_ref(self, work_item_id):
        """`<PROJECT>-<sequence_id>` for an item, e.g. `DKOSPLAT-61` (FR-015)."""
        item = self.get_work_item(work_item_id, fields=["id", "sequence_id"])
        identifier = self.get_project().get("identifier")
        if not identifier or item.get("sequence_id") is None:
            raise ConfigError(
                f"Plane returned no project identifier or sequence id for {work_item_id}; "
                "cannot form its reference")
        return f"{identifier}-{item['sequence_id']}"

    def list_states(self):
        return collect(self.http, self._proj(ep.STATES), per_page=self.config.per_page)

    def list_labels(self):
        return collect(self.http, self._proj(ep.LABELS), per_page=self.config.per_page)

    def list_work_item_types(self):
        return collect(self.http, self._proj(ep.WORK_ITEM_TYPES),
                       per_page=self.config.per_page)

    def get_work_item_type(self, type_id):
        return self.http.get(self._proj(ep.WORK_ITEM_TYPE_SCHEMA, type_id=type_id))

    def list_custom_properties(self):
        return collect(self.http, self._proj(ep.CUSTOM_PROPERTIES),
                       per_page=self.config.per_page)

    def list_cycles(self):
        return collect(self.http, self._proj(ep.CYCLES), per_page=self.config.per_page)

    def list_modules(self):
        return collect(self.http, self._proj(ep.MODULES), per_page=self.config.per_page)

    def list_intake_issues(self):
        return collect(self.http, self._proj(ep.INTAKE_ISSUES),
                       per_page=self.config.per_page)

    # -- guarded writes -------------------------------------------------------
    def _guarded_write(self, fn, body=None, *, plane_id=None):
        if not self.writes_confirmed:
            raise ConfigError(
                "Plane writes are gated for this binding: run `plane bind` to confirm "
                "the Epic/work-item endpoints against live Plane (open API questions). "
                "Until confirmed, only read-only verbs (pull/status/schema) are trusted."
            )
        self._refuse_done(body, plane_id)
        return fn()

    def completed_states(self):
        """{state id: name} for every state in the completed group, resolved live once
        per client (a read, so it is allowed under --dry-run)."""
        if self._completed is None:
            self._completed = completed_state_ids(self.list_states())
        return self._completed

    def cancelled_states(self):
        """{state id: name} for every state in the cancelled group, resolved live once
        per client. Not a write guard (see `sync.diff.status_patch`): push leaves an item
        in one of these alone, but a manifest may still cancel on purpose."""
        if self._cancelled is None:
            self._cancelled = cancelled_state_ids(self.list_states())
        return self._cancelled

    def _refuse_done(self, body, plane_id):
        state = body.get("state") if isinstance(body, dict) else None
        if not state:
            return
        completed = self.completed_states()
        if state not in completed:
            return
        ref = plane_id or body.get("name") or "a new item"
        raise DoneStateRefused(
            f'refusing to set {ref} to "{completed[state]}" (Plane group: '
            "completed): only the validator (DKOSPLAT-57) moves work to Done. "
            "dkify writes Verifying.",
            plane_id=plane_id)

    def create_work_item(self, body):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.WORK_ITEMS), body), body)

    def patch_work_item(self, work_item_id, body):
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.WORK_ITEM, id=work_item_id), body),
            body, plane_id=work_item_id)

    def create_epic(self, body):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.EPICS), body), body)

    def patch_epic(self, epic_id, body):
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.EPIC, id=epic_id), body),
            body, plane_id=epic_id)

    def add_comment(self, work_item_id, body):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.WORK_ITEM_COMMENTS, id=work_item_id), body))

    def add_link(self, work_item_id, body):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.WORK_ITEM_LINKS, id=work_item_id), body))

    def get_features(self):
        return self.http.get(self._proj(ep.PROJECT_FEATURES))

    def enable_epics(self):
        """Turn on the per-project Epics feature (PATCH features {epics: true})."""
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.PROJECT_FEATURES), {"epics": True}))

    def list_epics(self):
        return collect(self.http, self._proj(ep.EPICS), per_page=self.config.per_page)

    # -- project metadata (overview) ------------------------------------------
    def get_project(self):
        return self.http.get(self._proj(ep.PROJECT))

    def patch_project(self, body):
        """Update project metadata. NOTE: only plaintext `description` + metadata
        (project_lead, cover_image, emoji, logo_props, ...) are writable — there is
        NO writable `description_html`, so the Overview rich body cannot be set here
        (it is a collaborative editor doc; fill it via the browser instead)."""
        return self._guarded_write(lambda: self.http.patch(self._proj(ep.PROJECT), body))

    # -- project pages (rich brief) -------------------------------------------
    def list_pages(self):
        return collect(self.http, self._proj(ep.PROJECT_PAGES), per_page=self.config.per_page)

    def create_page(self, body):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.PROJECT_PAGES), body))

    def delete_page(self, page_id):
        return self._guarded_write(
            lambda: self.http.delete(self._proj(ep.PROJECT_PAGE, id=page_id)))

    # -- milestones (overview timeline / lifecycle gates) ---------------------
    def list_milestones(self):
        return collect(self.http, self._proj(ep.MILESTONES), per_page=self.config.per_page)

    def create_milestone(self, body):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.MILESTONES), body))

    def patch_milestone(self, milestone_id, body):
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.MILESTONE, id=milestone_id), body))

    def enable_features(self, flags):
        """Turn on per-project features (e.g. {'modules': True, 'cycles': True}).
        Self-hosted projects ship with some features off (modules in particular)."""
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.PROJECT_FEATURES), flags))

    # -- cycles / modules / labels (Community-safe population primitives) ------
    # Plane's cycle/module create serializer requires `project_id` IN THE BODY (the URL
    # path alone is not enough — confirmed live on Community v1.3.1). Inject it from the
    # bound config; an explicit body value still wins.
    def create_cycle(self, body):
        return self._guarded_write(lambda: self.http.post(
            self._proj(ep.CYCLES), {"project_id": self.config.project_id, **body}))

    def patch_cycle(self, cycle_id, body):
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.CYCLE, id=cycle_id), body))

    def delete_cycle(self, cycle_id):
        return self._guarded_write(
            lambda: self.http.delete(self._proj(ep.CYCLE, id=cycle_id)))

    def attach_cycle_work_items(self, cycle_id, work_item_ids):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.CYCLE_WORK_ITEMS, id=cycle_id),
                                   {"issues": list(work_item_ids)}))

    def create_module(self, body):
        return self._guarded_write(lambda: self.http.post(
            self._proj(ep.MODULES), {"project_id": self.config.project_id, **body}))

    def patch_module(self, module_id, body):
        return self._guarded_write(
            lambda: self.http.patch(self._proj(ep.MODULE, id=module_id), body))

    def delete_module(self, module_id):
        return self._guarded_write(
            lambda: self.http.delete(self._proj(ep.MODULE, id=module_id)))

    def attach_module_work_items(self, module_id, work_item_ids):
        return self._guarded_write(
            lambda: self.http.post(self._proj(ep.MODULE_WORK_ITEMS, id=module_id),
                                   {"issues": list(work_item_ids)}))

    def create_label(self, body):
        return self._guarded_write(lambda: self.http.post(self._proj(ep.LABELS), body))

    # -- workspace-scoped writes (project create) -----------------------------
    def create_project(self, body):
        path = ep.fill(ep.PROJECTS, ws=self.config.workspace_slug)
        return self._guarded_write(lambda: self.http.post(path, body))

    # -- deletes (cleanup / reversibility) ------------------------------------
    def delete_work_item(self, work_item_id):
        return self._guarded_write(
            lambda: self.http.delete(self._proj(ep.WORK_ITEM, id=work_item_id)))

    def delete_epic(self, epic_id):
        return self._guarded_write(
            lambda: self.http.delete(self._proj(ep.EPIC, id=epic_id)))

    def delete_project(self, project_id):
        path = ep.fill(ep.PROJECTS, ws=self.config.workspace_slug) + f"{project_id}/"
        return self._guarded_write(lambda: self.http.delete(path))
