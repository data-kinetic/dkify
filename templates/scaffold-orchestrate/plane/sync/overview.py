"""Apply a project's `overview:` block to Plane — everything the public API CAN write
on the Overview, idempotently.

What the API allows (confirmed against the official plane-sdk + live):
  * project metadata — `project_lead`, `cover_image`, `emoji`/`logo_props`, plaintext
    `description` (a pointer to the brief Page).
  * Milestones — render in the Overview "Milestones" widget; upserted by external_id.
  * a brief Page — the rich home in the left nav; create + delete (no update verb, so
    "edit" = delete+recreate), pinned by external_id.

What the API CANNOT write: the Overview rich-text body (`description_html` is read-only
on projects — it is a collaborative editor doc). That is filled separately via browser
automation (see the dk.plane `overview` skill mode); this module never attempts it.

Idempotent: milestones/pages are stamped external_source="dkplane" + a stable
external_id, so re-running is a no-op. Pages with a matching external_id are replaced;
human-authored pages (no/!= external_id) are never touched, except ids explicitly
listed under `overview.cleanup_page_ids` (a deliberate, logged removal).
"""

from __future__ import annotations

from pathlib import Path

from ..errors import PlaneError

EXTERNAL_SOURCE = "dkplane"


def apply_overview(make_client, spec, *, assignee, dry_run):
    """Apply one client's `overview:` block. Returns a structured plan/result."""
    ws = spec.get("workspace", "blai")
    slug = spec["slug"]
    proj_name = spec.get("project", spec["name"])
    ov = spec.get("overview") or {}
    result = {"project": proj_name, "workspace": ws, "dry_run": dry_run,
              "skipped": False, "meta": {}, "milestones": {"create": 0, "update": 0,
              "skipped": 0}, "page": None, "errors": []}
    if not ov:
        result["skipped"] = "no overview block"
        return result

    wsc = make_client(ws, None)
    proj = next((p for p in wsc.list_projects() if p.get("name") == proj_name), None)
    if not proj:
        result["skipped"] = "project not found (create it first via seed/handover)"
        return result
    pc = make_client(ws, proj["id"])

    _apply_meta(wsc, pc, ov, assignee, dry_run, result)
    upsert_milestones(pc, ov.get("milestones", []), slug, dry_run, result["milestones"],
                      result["errors"])
    _apply_page(pc, ov, slug, dry_run, result)
    return result


# --- metadata ---------------------------------------------------------------
def _apply_meta(wsc, pc, ov, assignee, dry_run, result):
    body = {}
    if ov.get("lead"):
        body["project_lead"] = resolve_member_id(wsc, ov["lead"], fallback=assignee)
    if ov.get("cover_image"):
        body["cover_image"] = ov["cover_image"]
    if ov.get("icon", {}).get("emoji"):
        body["emoji"] = ov["icon"]["emoji"]
    if ov.get("logo_props"):
        body["logo_props"] = ov["logo_props"]
    if ov.get("summary"):
        body["description"] = ov["summary"]
    if not body:
        return
    # patch only fields that differ from current (idempotent, minimal)
    try:
        current = pc.get_project()
    except PlaneError as exc:
        result["errors"].append(f"get_project: {exc}")
        current = {}
    patch = {k: v for k, v in body.items() if current.get(k) != v}
    result["meta"] = {"planned": sorted(patch.keys())}
    if patch and not dry_run:
        if _try(pc.patch_project, patch, result=result):
            result["meta"]["applied"] = True


# --- milestones (reusable; also used by lifecycle) --------------------------
def upsert_milestones(pc, milestones, slug, dry_run, counts, errors):
    """Upsert project milestones keyed by external_id `ov-ms:<slug>/<n>`. Tolerant of
    a 403/404 when the Milestones (Business/Pro) feature is not enabled — records a
    skip rather than failing the whole run."""
    if not milestones:
        return
    try:
        existing = {m.get("external_id"): m for m in pc.list_milestones()
                    if m.get("external_id")}
    except PlaneError as exc:
        # feature absent / not reachable — skip milestones gracefully
        counts["skipped"] = len(milestones)
        errors.append(f"milestones unavailable (skipped): {exc}")
        return
    for n, m in enumerate(milestones, 1):
        eid = m.get("external_id") or f"ov-ms:{slug}/{n}"
        body = {"title": m["title"], "target_date": m.get("target"),
                "external_id": eid, "external_source": EXTERNAL_SOURCE}
        cur = existing.get(eid)
        if cur:
            diff = {k: v for k, v in (("title", body["title"]),
                                      ("target_date", body["target_date"]))
                    if cur.get(k) != v}
            if diff and not dry_run:
                _try(pc.patch_milestone, cur["id"], diff, result={"errors": errors})
            counts["update"] += 1 if diff else 0
        elif dry_run:
            counts["create"] += 1
        else:
            if _try(pc.create_milestone, body, result={"errors": errors}):
                counts["create"] += 1


# --- brief page -------------------------------------------------------------
def _apply_page(pc, ov, slug, dry_run, result):
    page = ov.get("brief_page")
    if not page:
        return
    eid = page.get("external_id") or f"ov-pg:{slug}"
    name = page.get("name", "Project Brief & Stakeholders")
    html = _read_html(page.get("html_file"))
    if html is None:
        result["errors"].append(f"brief_page html_file missing: {page.get('html_file')}")
        return

    try:
        pages = pc.list_pages()
    except PlaneError as exc:
        result["errors"].append(f"list_pages: {exc}")
        pages = []
    # Match the pinned page by external_id OR exact name. Plane Cloud neither persists
    # nor returns `external_id` on pages today, so the fixed `name` is the reliable
    # idempotency key — this is what stops a duplicate being created on every re-run.
    pinned = [p for p in pages if p.get("external_id") == eid or p.get("name") == name]
    cleanup = list(page.get("cleanup_page_ids", []))   # deliberate stray removals
    replace = bool(page.get("replace"))                # opt-in delete+recreate (refresh)

    plan = {"name": name, "external_id": eid, "cleanup_ids": cleanup,
            "matched_pinned": len(pinned), "manual_cleanup": [],
            "action": ("replace" if replace and pinned else
                       "exists" if pinned else "create")}
    result["page"] = plan
    if dry_run:
        return

    # Best-effort removal of explicit strays (Plane Cloud rejects page DELETE today; the
    # SDK ships it, so we still try for forward-compat). Failures → manual UI cleanup.
    for pid in cleanup:
        if not _try(pc.delete_page, pid, result=result):
            plan["manual_cleanup"].append(pid)

    if pinned and not replace:
        # Steady state: a brief Page already exists. Keep it (no page-update verb; a
        # content refresh goes via the UI / Playwright, not the API). No duplicate.
        plan["created"] = False
        return

    if pinned and replace:                # delete+recreate to refresh content
        if all(_try(pc.delete_page, p["id"], result=result) for p in pinned):
            plan["created"] = _create_page(pc, name, html, eid, result)
        else:
            plan["action"] = "replace-blocked (DELETE unsupported — edit via UI/Playwright)"
            plan["manual_cleanup"].extend(p["id"] for p in pinned)
            plan["created"] = False
        return

    plan["created"] = _create_page(pc, name, html, eid, result)


def _create_page(pc, name, html, eid, result):
    return _try(pc.create_page, {"name": name, "description_html": html,
                                 "external_id": eid, "external_source": EXTERNAL_SOURCE},
                result=result)


# --- helpers ----------------------------------------------------------------
def resolve_member_id(wsc, who, *, fallback=None):
    """Resolve a workspace member id by display name / email / first name (substring,
    case-insensitive). The alias `me` resolves to the token owner (current user) — NOT
    "the first member listed", which silently mis-assigns when a workspace carries an
    intake/bot member. Falls back to `fallback` (typically the token owner) on no match."""
    if not who:
        return fallback
    want = str(who).lower()
    if want == "me":                      # token owner — never the first member in the list
        try:
            uid = (wsc.current_user() or {}).get("id")
        except PlaneError:
            uid = None
        return uid or fallback
    try:
        members = wsc.list_members()
    except PlaneError:
        return fallback
    for m in members:
        inner = m.get("member") if isinstance(m.get("member"), dict) else m
        mid = (inner.get("id") if isinstance(inner, dict) else None) \
            or m.get("member") or m.get("id") or m.get("member_id")
        hay = " ".join(str(inner.get(k, "")) for k in
                       ("display_name", "email", "first_name", "last_name")).lower()
        if want in hay:
            return mid
    return fallback


def _read_html(html_file):
    if not html_file:
        return None
    p = Path(html_file)
    if not p.exists():
        return None
    return p.read_text(encoding="utf-8")


def _try(fn, *args, result):
    try:
        fn(*args)
        return True
    except PlaneError as exc:
        result.setdefault("errors", []).append(str(exc))
        return False
