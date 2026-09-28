"""Scaffold a `populate` manifest from a local repo.

`scaffold` reads a repo's shape and emits a structurally-valid populate manifest the
operator REVIEWS and edits before applying (the manifest is the human-editable layer —
the generator just removes the boilerplate). It NEVER touches Plane and NEVER copies
file contents — only titles/structure — so it is safe to run on confidential repos.

Three auto-detected strategies:
  * `specs`           — `.dk/specs/<feature>/` present → one work item per feature
                        (title from spec.md, state from stage-status), plus one work
                        item per stage when the feature has a `stage-status.md`.
  * `harness+outputs` — `.dk-*` harness dirs and/or an `outputs/` tree → one module per
                        harness, one work item per `outputs/<track>/`.
  * `generic`         — fall back to `docs/*.md` / top-level `*.md` headings.

Cycles are time boxes a planner declares, never derived from a stage and never invented:
the manifest carries cycles only when `.dk/config.yaml` lists them under `plane.cycles`
(`{key, name, start?, end?}` each), and no work item is put in one (FR-017).

Output is a populate manifest dict; the CLER writes it to `--out` (or prints it). It
carries `review_notes` flagging what to curate (module assignment, states, names).
"""

from __future__ import annotations

import re
from pathlib import Path

from ..errors import ConfigError
from ..local.artifacts import load_feature
from ..schema import VERIFYING_LABEL
from . import hydrate
from .seed import slugify

# A finished feature is Verifying, never Done: only the validator (DKOSPLAT-57) moves work
# to Done, and the client's Done guard refuses the write (FR-013, FR-014).
_STATE = {"in-progress": "In Progress", "closing": "In Progress", "tasks-open": "Backlog",
          "done": "Verifying", "complete": "Verifying", "tasks-complete": "Verifying"}


def generate_manifest(repo_path, *, profile=None, workspace=None):
    repo = Path(repo_path).expanduser()
    if not repo.is_dir():
        raise ConfigError(f"repo not found: {repo}")
    name = _project_name(repo)
    strategy, modules, work_items, notes = _scan(repo)
    cycles, cycle_notes = _declared_cycles(repo)
    notes = notes + cycle_notes

    project = {"key": slugify(name) or "project", "name": name,
               "identifier": _identifier(name),
               "description": f"Scaffolded by dkplane from {repo.name} ({strategy}). "
                              "Review before apply.",
               "labels": ["dk:managed"]}
    if any(w.get("state") == "Verifying" for w in work_items):
        # Seeded so populate can fall back to it on a project with no Verifying state.
        project["labels"].append(VERIFYING_LABEL)
    if modules:
        project["modules"] = modules
    if cycles:
        project["cycles"] = cycles
    project["work_items"] = work_items

    manifest = {}
    if profile:
        manifest["profile"] = profile
    manifest["workspace"] = workspace or "REPLACE_ME"
    manifest["projects"] = [project]
    return {"manifest": manifest, "strategy": strategy, "review_notes": notes,
            "counts": {"modules": len(modules), "cycles": len(cycles),
                       "work_items": len(work_items)}}


# --- strategies -------------------------------------------------------------
def _scan(repo):
    feats = _safe_features(repo)
    if feats:
        wis, notes = [], ["Work items came from .dk/specs; set modules as needed."]
        staged = 0
        for f in feats:
            wis.append({"key": slugify(f["slug"]), "name": f.get("title") or f["slug"],
                        "state": _STATE.get(f.get("completion_state"), "Backlog"),
                        "module": "delivery"})
            stages = _feature_stages(repo, f["slug"])
            staged += bool(stages)
            wis.extend(_stage_item(f["slug"], s) for s in stages)
        if staged:
            notes.append(f"One work item per stage for {staged} feature(s) with a "
                         "stage-status.md; `plane-cli push` parents them to the feature "
                         "epic as stage:<feature>/<n>.")
        return "specs", [{"key": "delivery", "name": "Delivery"}], wis, notes

    harnesses = _harness_dirs(repo)
    out = repo / "outputs"
    if harnesses or out.is_dir():
        modules = ([{"key": _hkey(h), "name": _hname(repo, h)} for h in harnesses]
                   or [{"key": "delivery", "name": "Delivery"}])
        mkeys = [m["key"] for m in modules]
        notes, wis = [], []
        if out.is_dir():
            for d in sorted(p for p in out.iterdir() if p.is_dir()):
                wis.append({"key": slugify(d.name),
                            "name": (hydrate._first_heading(d / "README.md")
                                     or hydrate._first_heading(d / "latest.md")
                                     or _titlecase(d.name)),
                            "state": "In Progress" if (d / "latest.md").is_file() else "Backlog",
                            "module": _guess_mod(d.name, mkeys)})
            notes.append("Work items came from outputs/* — reassign modules + set states.")
        if not wis:
            for m in modules:
                wis.append({"key": f"{m['key']}-setup", "name": f"{m['name']} — setup",
                            "state": "Backlog", "module": m["key"]})
            notes.append("No outputs/ tracks; emitted one setup item per harness.")
        return "harness+outputs", modules, wis, notes

    # generic
    docs = repo / "docs"
    src = sorted(docs.glob("*.md")) if docs.is_dir() else sorted(repo.glob("*.md"))
    wis = [{"key": slugify(f.stem), "name": hydrate._first_heading(f) or _titlecase(f.stem),
            "state": "Backlog", "module": "delivery"}
           for f in src[:20]]
    if not wis:
        wis = [{"key": "setup", "name": f"Set up {repo.name}", "state": "Backlog",
                "module": "delivery"}]
    return ("generic", [{"key": "delivery", "name": "Delivery"}], wis,
            ["Generic scaffold from docs/*.md — curate heavily before apply."])


# --- stages and cycles ------------------------------------------------------
def _feature_stages(repo, slug):
    """A feature's stages from its stage-status.md headings; [] when it has none."""
    return load_feature(str(repo / ".dk" / "specs"), slug).stages


def _stage_item(slug, stage):
    """One work item for one stage, named as `plane-cli push` names it (US-1)."""
    return {"key": f"{slugify(slug)}-stage-{slugify(stage.sid)}",
            "name": f"{slug} · Stage {stage.sid} — {stage.title}",
            "state": "Verifying" if stage.closed else "Backlog",
            "module": "delivery"}


def _declared_cycles(repo):
    """The cycles `.dk/config.yaml` declares under `plane.cycles`; ([], notes) otherwise."""
    plane = hydrate._read_yaml_value(repo / ".dk" / "config.yaml", "plane")
    declared = plane.get("cycles") if isinstance(plane, dict) else None
    if not declared:
        return [], []
    if not isinstance(declared, list):
        return [], ["plane.cycles in .dk/config.yaml is not a list; no cycles emitted."]
    cycles, notes = [], []
    for c in declared:
        if not (isinstance(c, dict) and c.get("key") and c.get("name")):
            notes.append(f"Skipped a plane.cycles entry without key and name: {c!r}.")
            continue
        cycles.append({k: str(c[k]) for k in ("key", "name", "start", "end", "description")
                       if c.get(k)})
    if cycles:
        notes.append("Cycles came from plane.cycles in .dk/config.yaml; assign work items "
                     "to them by hand.")
    return cycles, notes


# --- helpers ----------------------------------------------------------------
def _safe_features(repo):
    """hydrate._inspect_features, guarded (returns [] if specs absent/unparseable)."""
    try:
        return hydrate._inspect_features(repo)
    except Exception:  # noqa: BLE001 — scaffolding must never hard-fail on a parse quirk
        return []


def _harness_dirs(repo):
    return sorted([p for p in repo.iterdir()
                   if p.is_dir() and (p.name == ".dk" or p.name.startswith(".dk-"))
                   and (p / "config.yaml").is_file()], key=lambda p: p.name)


def _hkey(h):
    if h.name == ".dk":
        return "base"
    return slugify(h.name[len(".dk-"):]) or "base"


def _hname(repo, h):
    cn = hydrate._read_yaml_value(h / "config.yaml", "name") or h.name
    rn = hydrate._read_yaml_value(repo / ".dk" / "config.yaml", "name") or repo.name
    short = cn[len(rn) + 1:] if cn.startswith(rn + "-") else cn
    return _titlecase(short or cn)


def _guess_mod(dirname, mkeys):
    d = dirname.lower()
    for k in mkeys:
        if k != "base" and k in d:
            return k
    return mkeys[0]


def _project_name(repo):
    cfg = hydrate._read_yaml_value(repo / ".dk" / "config.yaml", "name")
    return _titlecase(cfg or repo.name)


def _identifier(name):
    base = re.sub(r"[^A-Za-z0-9]", "", name).upper()
    return (base or "PROJ")[:10]


def _titlecase(s):
    return re.sub(r"[-_]+", " ", str(s)).strip().title()
