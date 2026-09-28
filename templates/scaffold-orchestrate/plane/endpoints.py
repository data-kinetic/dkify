"""Centralised Plane API path/templates.

All endpoint paths live here so they can be corrected in ONE place once the gating
API questions are resolved at `bind` time (see .dk/memory/plane-schema-mapping.md).
Paths are RELATIVE to the api base (https://api.plane.so/) and use {ws} / {proj}
placeholders filled from Config.

Read-only paths below match the documented shape (discovery doc 00/03). Write paths
marked GATED are best-effort and MUST be confirmed against per-endpoint Plane docs
before the create/patch path is trusted; the sync engine refuses to use a path whose
constant is set to None.
"""

from __future__ import annotations

# --- OAuth (open question #5) ------------------------------------------------
# Set once the Plane client-credentials token endpoint is confirmed. None => bot
# token auth is not wired (auth.py raises an actionable error).
OAUTH_TOKEN_URL = None


# --- workspace-scoped --------------------------------------------------------
WORKSPACE = "api/v1/workspaces/{ws}/"
WORKSPACE_MEMBERS = WORKSPACE + "members/"
PROJECTS = WORKSPACE + "projects/"
# Plane's "get work item by identifier": `{ref}` is `<PROJECT>-<sequence_id>`.
WORK_ITEM_BY_REF = WORKSPACE + "work-items/{ref}/"
CURRENT_USER = "api/v1/users/me/"            # confirm at bind; doctor tolerates 404


# --- project-scoped (read paths documented) ----------------------------------
PROJECT = WORKSPACE + "projects/{proj}/"
PROJECT_FEATURES = PROJECT + "features/"    # PATCH {epics: true, ...} to toggle features
WORK_ITEMS = PROJECT + "work-items/"
WORK_ITEM = WORK_ITEMS + "{id}/"
STATES = PROJECT + "states/"
LABELS = PROJECT + "labels/"
WORK_ITEM_TYPES = PROJECT + "work-item-types/"
WORK_ITEM_TYPE_SCHEMA = WORK_ITEM_TYPES + "{type_id}/"
CUSTOM_PROPERTIES = PROJECT + "custom-properties/"
CYCLES = PROJECT + "cycles/"
CYCLE = CYCLES + "{id}/"
MODULES = PROJECT + "modules/"
MODULE = MODULES + "{id}/"
LABEL = LABELS + "{id}/"
INTAKE_ISSUES = PROJECT + "intake-issues/"
WORK_ITEM_COMMENTS = WORK_ITEM + "comments/"
WORK_ITEM_LINKS = WORK_ITEM + "links/"
# Cycle/module work-item membership (POST {issues:[ids]} to add). Confirmed live on
# Community v1.3.1: the paths are `cycle-issues/` / `module-issues/`, NOT `work-items/`.
MODULE_WORK_ITEMS = MODULE + "module-issues/"

# Project Pages — the rich-brief home shown in the project's left nav. Create + read
# + delete are supported by the public API / official SDK (no update verb: edit by
# delete+recreate). POST body: {name, description_html, external_id, external_source}.
PROJECT_PAGES = PROJECT + "pages/"
PROJECT_PAGE = PROJECT_PAGES + "{id}/"

# Milestones — project-scoped gates that render in the Overview "Milestones" widget
# (a Business/Pro feature). POST body: {title, target_date, external_id, external_source}.
MILESTONES = PROJECT + "milestones/"
MILESTONE = MILESTONES + "{id}/"

# --- GATED write/relation paths (open questions #1-#4, #6) --------------------
# Epic API shape is load-bearing (feature->Epic is locked). Leave as a single
# constant the sync engine consults; flip ENABLED once confirmed.
EPICS = PROJECT + "epics/"                    # GATED — confirm: epics endpoint vs typed work-item
EPIC = EPICS + "{id}/"
EPIC_WORK_ITEMS = EPIC + "work-items/"        # GATED — confirm attach mechanism
CYCLE_WORK_ITEMS = CYCLES + "{id}/cycle-issues/"  # confirmed live (Community v1.3.1)

# Master gate: while False, the sync engine plans writes but refuses to execute
# create/patch against Plane, returning a "writes_gated" result. `bind` flips this
# (in the map, not here) once the endpoints above are confirmed against live Plane.
WRITES_CONFIRMED_DEFAULT = False


def fill(template, ws=None, proj=None, **kw):
    """Fill a path template; raise KeyError early if a needed field is missing."""
    return template.format(ws=ws, proj=proj, **kw)
