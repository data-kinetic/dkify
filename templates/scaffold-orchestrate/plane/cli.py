"""CLI — verb contract for the /dk-plane, /dk-business, /dk-bind skills.

Verbs: bind | pull | push | sync | status | reconcile | schema | doctor | hydrate |
       link | ref
Every verb supports --json and --dry-run; failures emit the JSON error envelope and
return a contract exit code (see errors.py).

The skill resolves config + secrets and passes them as flags/env; this CLI never
parses the binding YAML itself.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

from . import endpoints as ep
from . import schema as schema_mod
from .auth import Authenticator
from .client import PlaneClient, parse_ref
from .config import Config, DEFAULT_BASE_URL
from .errors import (PlaneError, BadArgsError, ConfigError, ConflictError, NotFoundError,
                     UnmappedRefused,
                     UnknownRefError, EXIT_OK, EXIT_CONFIG)
from .http import HttpClient
from .jsonout import emit_ok, emit_error
from .local.artifacts import load_feature, load_stage_view
from .local.maptable import MapTable
from .ratelimit import RateLimiter
from .retry import RetryPolicy
from .sync import diff, reconcile

STAGE_REF = re.compile(r"^stage:[^/\s]+/[^/\s]+$")
EPIC_REF = re.compile(r"^specs/[^/\s]+/$")       # `Feature.epic_ref()`: specs/<F>/


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not args.verb:
        parser.print_help()
        return EXIT_OK

    cfg = _config_from_args(args)
    try:
        return _dispatch(args, cfg)
    except PlaneError as exc:
        return emit_error(args.verb, exc, feature=cfg.feature)
    except BrokenPipeError:
        return EXIT_OK
    except Exception as exc:  # noqa: BLE001 — never crash without structured output
        return emit_error(args.verb, exc, feature=cfg.feature)


# --------------------------------------------------------------------------- #
def _dispatch(args, cfg):
    verb = args.verb
    if verb == "doctor":
        return _doctor(args, cfg)
    if verb == "seed":
        return _seed(args, cfg)
    if verb == "enrich":
        return _enrich(args, cfg)
    if verb == "move":
        return _move(args, cfg)
    if verb == "handover":
        return _handover(args, cfg)
    if verb == "overview":
        return _overview(args, cfg)
    if verb == "lifecycle":
        return _lifecycle(args, cfg)
    if verb == "hydrate":
        return _hydrate(args, cfg)
    if verb == "populate":
        return _populate(args, cfg)
    if verb == "scaffold":
        return _scaffold(args, cfg)
    if verb == "link":
        return _link(args, cfg)
    if verb == "ref":
        return _ref(args, cfg)

    # all other verbs need a feature + map
    if not cfg.feature:
        raise BadArgsError("--feature is required for this verb")
    maptable = MapTable.load(cfg.map_path)
    feature = load_feature(args.specs_root, cfg.feature)

    if verb == "status":
        return _status(cfg, feature, maptable)

    # verbs that talk to Plane
    cfg.resolve_secret()
    client = _build_client(cfg, writes_confirmed=maptable.writes_confirmed)

    if verb == "bind":
        return _bind(args, cfg, feature, maptable, client)
    if verb == "schema":
        cache = reconcile.refresh_schema(client, maptable)
        return emit_ok(verb, {"schema_cache": cache}, feature=cfg.feature)
    stages = _item_settings(args)
    if verb in ("pull", "push", "sync"):
        stages["stage_view"] = load_stage_view(os.path.join(args.specs_root, cfg.feature))
    if verb == "pull":
        _, drift = reconcile.pull(client, feature, maptable, **stages)
        return emit_ok(verb, drift, feature=cfg.feature,
                       rate=client.http.limiter.snapshot(), dry_run=True)
    if verb in ("push", "sync"):
        try:
            result = reconcile.sync(client, feature, maptable, dry_run=cfg.dry_run,
                                    **stages)
        except UnmappedRefused as exc:
            for line in exc.result["report"]["unmapped_remedy"]:
                print(f"plane-cli: {line}", file=sys.stderr)
            return emit_error(verb, exc, feature=cfg.feature, partial=exc.result)
        if not cfg.dry_run:
            maptable.save()
        return emit_ok(verb, result, feature=cfg.feature,
                       rate=client.http.limiter.snapshot(), dry_run=cfg.dry_run)
    if verb == "reconcile":
        return _reconcile_map(args, cfg, feature, maptable, client)

    raise BadArgsError(f"unknown verb: {verb}")


# --------------------------------------------------------------------------- #
def _doctor(args, cfg):
    """Report config, creds and reachability. An `error` finding makes the exit code
    EXIT_CONFIG while the envelope still carries everything else doctor learned."""
    result = {
        "base_url": cfg.base_url,
        "workspace_slug": cfg.workspace_slug,
        "project_id": cfg.project_id,
        "auth_mode": cfg.auth_mode,
        "map_path": cfg.map_path,
        "creds_present": False,
        "reachable": None,
        "findings": _config_findings(args),
    }
    try:
        cfg.resolve_secret()
        result["creds_present"] = True
        result["auth_mode"] = cfg.auth_mode
    except PlaneError as exc:
        result["creds_note"] = exc.message
        return _doctor_exit(result)

    if cfg.workspace_slug:
        client = _build_client(cfg, writes_confirmed=False)
        try:
            client.list_projects()
            result["reachable"] = True
            result["rate"] = client.http.limiter.snapshot()
        except PlaneError as exc:
            result["reachable"] = False
            result["reach_error"] = exc.to_dict()
    return _doctor_exit(result)


def _config_findings(args):
    """Findings about the `plane:` config values the skill passed in."""
    findings = []
    if args.stage_maps_to == "cycle":
        findings.append({
            "severity": "error",
            "code": "stage_maps_to_cycle",
            "message": "plane.stage_maps_to: cycle is unsupported — a stage is a work "
                       "item parented to the feature's epic, not a cycle",
            "remedy": "dkify upgrade (migrates the old `cycle` default to `work_item`)",
        })
    elif args.stage_maps_to not in (None, "work_item"):
        findings.append({
            "severity": "error",
            "code": "stage_maps_to_unknown",
            "message": f"plane.stage_maps_to: {args.stage_maps_to!r} is unsupported — "
                       "the only value is `work_item`",
            "remedy": "set plane.stage_maps_to: work_item in .dk/config.yaml",
        })
    return findings


def _doctor_exit(result):
    rc = emit_ok("doctor", result, dry_run=True)
    if any(f["severity"] == "error" for f in result["findings"]):
        return EXIT_CONFIG
    return rc


def _status(cfg, feature, maptable):
    links = maptable.links()
    by_type = {}
    for l in links:
        by_type[l.get("plane_type")] = by_type.get(l.get("plane_type"), 0) + 1
    mapped = {l["local_ref"] for l in links}
    task_refs = {feature.task_ref(t.tid) for t in feature.tasks}
    result = {
        "binding": maptable.data.get("binding"),
        "writes_confirmed": maptable.writes_confirmed,
        "link_count": len(links),
        "links_by_type": by_type,
        "feature": {
            "slug": feature.slug,
            "has_spec": feature.has_spec,
            "has_plan": feature.has_plan,
            "task_count": len(feature.tasks),
            "stage_count": len(feature.stages),
            "unmapped_tasks": sorted(task_refs - mapped),
        },
        "schema_cached": bool(maptable.schema_cache),
    }
    return emit_ok("status", result, feature=cfg.feature)


def _bind(args, cfg, feature, maptable, client):
    if not cfg.workspace_slug or not cfg.project_id:
        raise ConfigError("bind requires --workspace and --project")
    maptable.set_binding(workspace_slug=cfg.workspace_slug, project_id=cfg.project_id,
                         base_url=cfg.base_url, feature=cfg.feature)
    cache = reconcile.refresh_schema(client, maptable)

    # Probe the (gated) Epic endpoint read-only to see if writes can be confirmed.
    epic_reachable = None
    try:
        client.http.get(ep.fill(ep.EPICS, ws=cfg.workspace_slug, proj=cfg.project_id))
        epic_reachable = True
    except NotFoundError:
        epic_reachable = False
    except PlaneError:
        epic_reachable = None

    # Writes stay gated unless the operator explicitly confirms AND the epic
    # endpoint responded — human gate on the load-bearing open question.
    if args.confirm_writes and epic_reachable:
        maptable.set_writes_confirmed(True)
    maptable.save()
    return emit_ok("bind", {
        "binding": maptable.data["binding"],
        "schema_cache": cache,
        "epic_endpoint_reachable": epic_reachable,
        "writes_confirmed": maptable.writes_confirmed,
        "note": ("writes confirmed" if maptable.writes_confirmed else
                 "writes remain gated — pass --confirm-writes after verifying the "
                 "Epic/work-item endpoints, or use read-only verbs"),
    }, feature=cfg.feature)


def _reconcile_map(args, cfg, feature, maptable, client):
    delivered = _deliver_merged(args, cfg, maptable, client) if args.merged else []
    remote_index, drift = reconcile.pull(client, feature, maptable, **_item_settings(args))
    pruned = []
    if args.prune:
        for link in list(maptable.links()):
            pid = link.get("plane_id")
            if link.get("plane_type") == "work_item" and pid and pid not in remote_index:
                maptable.prune(link["local_ref"])
                pruned.append(link["local_ref"])
        maptable.save()
    wrote = bool(args.prune) or bool(args.merged and not cfg.dry_run)
    return emit_ok("reconcile", {"drift": drift, "pruned": pruned,
                                 "prune_applied": bool(args.prune),
                                 "delivered": delivered},
                   feature=cfg.feature, dry_run=not wrote)


def _deliver_merged(args, cfg, maptable, client):
    """Move each merged item to Verifying and drop the in-flight label (FR-015).

    `/dk-plane reconcile` decides which PRs merged and names their items with
    `--merged`. Never Done: the patch goes through the client's Done guard, and only
    the validator (DKOSPLAT-57) closes work. A project with no Verifying state gets the
    `dk:verifying` label instead, as a push would give it. An item the validator has
    already closed is left alone and reported `skipped` (`diff.status_patch`).
    """
    cache = maptable.schema_cache or reconcile.refresh_schema(client, maptable)
    schema_mod.require_writable(cache)
    completed = set(client.completed_states()) | set(cache.get("completed_ids") or ())
    cancelled = set(client.cancelled_states()) | set(cache.get("cancelled_ids") or ())
    wanted = args.in_flight_label.strip().lower()
    in_flight = {l.get("id") for l in client.list_labels()
                 if str(l.get("name", "")).strip().lower() == wanted}
    delivered = []
    for target in args.merged:
        wid = _work_item_id(client, maptable, target)
        item = client.get_work_item(wid, fields=["id", "state", "labels"])
        patch, _, skip = diff.status_patch("verifying", item, cache, completed=completed,
                                           cancelled=cancelled,
                                           drop_labels=in_flight)
        if patch and not cfg.dry_run:
            client.patch_work_item(wid, patch)
        entry = {"target": target, "plane_id": wid, "patch": patch,
                 "applied": bool(patch) and not cfg.dry_run}
        if skip:
            entry["skipped"] = skip
        delivered.append(entry)
    return delivered


# --------------------------------------------------------------------------- #
def _link(args, cfg):
    """Adopt a hand-seeded work item: `link <local-ref> <PROJECT>-<seq>`.

    The local ref is a stage (`stage:F/<n>`) or the feature's epic (`specs/F/`). The
    item is fetched by its reference, and the map gains `<local-ref> -> <id>`, so the
    next push updates it rather than creating a second one (FR-016).

    Several stages may share one item (S2, S3 and S7 tracked by DKOSPLAT-77); push then
    plans that item once. Any other sharing is refused: an item already linked to a
    task or to an epic, or an epic onto an item something else holds, is a conflict
    (exit 7). Exit 1: unknown reference. Exit 2: bad arguments or no binding.
    """
    if len(args.targets) != 2:
        raise BadArgsError("usage: link <stage:<feature>/<n> | specs/<feature>/> "
                           "<PROJECT>-<seq>")
    local_ref, ref = args.targets
    is_stage = bool(STAGE_REF.match(local_ref))
    if not is_stage and not EPIC_REF.match(local_ref):
        raise BadArgsError(f"link adopts a stage or a feature's epic: expected "
                           f"stage:<feature>/<n> or specs/<feature>/, got {local_ref!r}")
    if parse_ref(ref) is None:
        raise BadArgsError(f"expected a work-item reference like DKOSPLAT-61, got {ref!r}")
    maptable = MapTable.load(cfg.map_path)
    client = _bound_client(args, cfg, maptable)
    item = client.find_work_item_by_ref(ref)
    if item is None:
        raise UnknownRefError(f"{ref} is not a work item in the bound project "
                              f"{cfg.project_id}", local_ref=local_ref)
    holders = sorted(l["local_ref"] for l in maptable.links()
                     if l.get("plane_id") == item["id"] and l["local_ref"] != local_ref)
    if holders and not (is_stage and all(STAGE_REF.match(h) for h in holders)):
        raise ConflictError(
            f"{ref} is already linked to {', '.join(holders)}; only stages may share a "
            "work item", local_ref=local_ref, plane_id=item["id"])
    previous = (maptable.get(local_ref) or {}).get("plane_id")
    if not cfg.dry_run:
        maptable.upsert(local_ref, plane_type="work_item" if is_stage else "epic",
                        plane_id=item["id"])
        maptable.save()
    return emit_ok("link", {"local_ref": local_ref, "ref": ref.upper(),
                            "plane_id": item["id"], "previous_plane_id": previous,
                            "shared_with": holders},
                   feature=cfg.feature, dry_run=cfg.dry_run)


def _ref(args, cfg):
    """Print an item's `<PROJECT>-<sequence_id>` from the API (FR-015).

    The target is a work-item id or a mapped local ref. With `--subject`, the result
    also carries the title `/dk-plane run` gives the PR: `[<ref>] <subject>`.
    """
    if len(args.targets) != 1:
        raise BadArgsError("usage: ref <work-item-id | local-ref> [--subject <text>]")
    maptable = MapTable.load(cfg.map_path)
    client = _bound_client(args, cfg, maptable)
    target = args.targets[0]
    wid = _work_item_id(client, maptable, target)
    try:
        ref = client.work_item_ref(wid)
    except NotFoundError:
        raise UnknownRefError(f"{target} is not a work item in the bound project "
                              f"{cfg.project_id}", plane_id=wid) from None
    result = {"ref": ref, "plane_id": wid}
    if args.subject:
        result["pr_title"] = f"[{ref}] {args.subject.strip()}"
    return emit_ok("ref", result, feature=cfg.feature, dry_run=True)


def _bound_client(args, cfg, maptable):
    """A client for the bound project: flags win, the map's binding fills the gaps."""
    binding = maptable.data.get("binding") or {}
    cfg.workspace_slug = cfg.workspace_slug or binding.get("workspace_slug")
    cfg.project_id = cfg.project_id or binding.get("project_id")
    if not cfg.workspace_slug or not cfg.project_id:
        raise BadArgsError(f"{args.verb} needs a binding: pass --workspace and --project, "
                           "or run `plane-cli bind` first")
    cfg.resolve_secret()
    return _build_client(cfg, writes_confirmed=maptable.writes_confirmed)


def _work_item_id(client, maptable, target):
    """A work-item id from an id, a mapped local ref, or a `<PROJECT>-<seq>` reference."""
    link = maptable.get(target)
    if link and link.get("plane_id"):
        return link["plane_id"]
    if parse_ref(target):
        item = client.find_work_item_by_ref(target)
        if item is None:
            raise UnknownRefError(f"{target} is not a work item in the bound project")
        return item["id"]
    return target


# --------------------------------------------------------------------------- #
def _seed(args, cfg):
    """Seed Plane from a client manifest (idempotent, external_id-keyed)."""
    import yaml
    from .sync.seed import run_seed
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = yaml.safe_load(fh)
    ws_cfg = manifest.get("workspaces", {})
    make_client = _make_client_factory(args, cfg, ws_cfg)
    result = run_seed(manifest, make_client, dry_run=args.dry_run)
    return emit_ok("seed", result, dry_run=args.dry_run)


def _make_client_factory(args, cfg, ws_cfg):
    """Closure that builds a writes-enabled client per (workspace, project) with ONE
    shared rate limiter per workspace (the 60/min limit is per API key)."""
    limiters = {}

    def make_client(workspace, project_id):
        c = Config(base_url=cfg.base_url, workspace_slug=workspace,
                   project_id=project_id, dry_run=args.dry_run,
                   rate_limit_per_min=45,
                   api_key_env=ws_cfg.get(workspace, {}).get("api_key_env", "PLANE_API_KEY"))
        c.resolve_secret()
        if workspace not in limiters:
            limiters[workspace] = RateLimiter(per_min=c.rate_limit_per_min)
        http = HttpClient(c, Authenticator(c), limiters[workspace], RetryPolicy())
        return PlaneClient(http, c, writes_confirmed=True)

    return make_client


def _enrich(args, cfg):
    """Enable Epics + convert tracking items to Epics + fill assignees/dates."""
    import datetime
    import yaml
    from .sync.enrich import enrich
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = yaml.safe_load(fh)
    ws_cfg = manifest.get("workspaces", {})
    make_client = _make_client_factory(args, cfg, ws_cfg)

    # assignee = the token owner (Nick); resolved live unless overridden
    assignee = args.assignee
    if not assignee and not args.dry_run:
        assignee = (make_client(manifest.get("default_workspace", "dkc"), None)
                    .current_user() or {}).get("id")

    base = datetime.date(2026, 6, 21)
    stagger = [4, 6, 8, 10, 6, 8]   # weeks out, by work-item index

    def target_date_for(i):
        weeks = 14 if i == 0 else stagger[i % len(stagger)]  # epic (i=0) ~ end Q3
        return (base + datetime.timedelta(weeks=weeks)).isoformat()

    result = enrich(manifest, make_client, assignee=assignee,
                    start_date=base.isoformat(), target_date_for=target_date_for,
                    dry_run=args.dry_run)
    return emit_ok("enrich", result, dry_run=args.dry_run)


ITEM_SETTINGS = ("stage_items", "task_items")


def _item_settings(args):
    """`stage_items` and `task_items`: the flag, else `plane.*` in the project's
    `.dk/config.yaml` (`--config`), else `create`.

    The config is read here, not only by the skill, so a bare `plane-cli push` in a
    project that says `link-only` / `none` cannot create items. Like every other path
    this CLI takes, `--config` is relative to the project root it runs from.
    """
    block = _plane_config(args.config)
    return {key: getattr(args, key) or block.get(key) or "create" for key in ITEM_SETTINGS}


def _plane_config(path):
    """The `plane:` block of a dkify config; `{}` when the file does not exist."""
    import yaml
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from None
    block = data.get("plane") if isinstance(data, dict) else None
    return block if isinstance(block, dict) else {}


def _ws_key_env_map():
    """workspace_slug -> api_key_env, read from the bindings registry (best-effort)."""
    import yaml
    # Generic default; per-workspace env vars come from the bindings registry below.
    m = {}
    try:
        b = yaml.safe_load(open(".dk/plane-bindings.yaml", encoding="utf-8"))
        for e in b.get("entities", []):
            if e.get("workspace_slug") and e.get("api_key_env"):
                m[e["workspace_slug"]] = e["api_key_env"]
    except Exception:  # noqa: BLE001
        pass
    return m


def _move(args, cfg):
    """Move a project between workspaces (recreate in target, optional delete source)."""
    from .sync.move import move_project
    if not args.project_name or not args.from_ws or not args.to_ws:
        from .errors import BadArgsError
        raise BadArgsError("move requires --project-name, --from and --to")
    ws_keys = _ws_key_env_map()
    if args.from_key_env:
        ws_keys[args.from_ws] = args.from_key_env
    if args.to_key_env:
        ws_keys[args.to_ws] = args.to_key_env
    limiters = {}

    def make_client(workspace, project_id):
        c = Config(base_url=cfg.base_url, workspace_slug=workspace, project_id=project_id,
                   dry_run=args.dry_run, rate_limit_per_min=45,
                   api_key_env=ws_keys.get(workspace, "PLANE_API_KEY"))
        c.resolve_secret()
        if workspace not in limiters:
            limiters[workspace] = RateLimiter(per_min=c.rate_limit_per_min)
        http = HttpClient(c, Authenticator(c), limiters[workspace], RetryPolicy())
        return PlaneClient(http, c, writes_confirmed=True)

    result = move_project(make_client, name=args.project_name, from_ws=args.from_ws,
                          to_ws=args.to_ws, dry_run=args.dry_run,
                          delete_source=args.delete_source)
    return emit_ok("move", result, dry_run=args.dry_run)


def _handover(args, cfg):
    """Apply a handover manifest to Plane (one client at a time, idempotent)."""
    import yaml
    from .sync.handover import apply_project
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = yaml.safe_load(fh)
    ws_cfg = manifest.get("workspaces", {})
    make_client = _make_client_factory(args, cfg, ws_cfg)
    assignee = manifest.get("assignee")
    if not assignee and not args.dry_run:
        assignee = (make_client(manifest.get("default_workspace", "blai"), None)
                    .current_user() or {}).get("id")

    results = [apply_project(make_client, c, assignee=assignee, dry_run=args.dry_run)
               for c in _select_clients(manifest, args.client)]
    return emit_ok("handover", {"projects": results}, dry_run=args.dry_run)


def _overview(args, cfg):
    """Apply the API-writable Overview layer (meta + milestones + brief Page) for one
    or more clients from the handover manifest. The rich Overview body is filled
    separately via the dk-plane `overview` skill mode (browser); this never attempts it."""
    import yaml
    from .sync.overview import apply_overview
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = yaml.safe_load(fh)
    ws_cfg = manifest.get("workspaces", {})
    make_client = _make_client_factory(args, cfg, ws_cfg)
    assignee = manifest.get("assignee")
    if not assignee and not args.dry_run:
        assignee = (make_client(manifest.get("default_workspace", "blai"), None)
                    .current_user() or {}).get("id")
    results = [apply_overview(make_client, c, assignee=assignee, dry_run=args.dry_run)
               for c in _select_clients(manifest, args.client)]
    return emit_ok("overview", {"projects": results}, dry_run=args.dry_run)


def _lifecycle(args, cfg):
    """Scaffold the delivery lifecycle (initiation→validation→delivery→handoff) for one
    or more clients: per-stage Epic + checklist Work Items + gate Milestones."""
    import yaml
    from .sync.lifecycle import apply_lifecycle
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = yaml.safe_load(fh)
    with open(args.template, encoding="utf-8") as fh:
        template = yaml.safe_load(fh)
    ws_cfg = manifest.get("workspaces", {})
    make_client = _make_client_factory(args, cfg, ws_cfg)
    assignee = manifest.get("assignee")
    if not assignee and not args.dry_run:
        assignee = (make_client(manifest.get("default_workspace", "blai"), None)
                    .current_user() or {}).get("id")
    results = [apply_lifecycle(make_client, c, template, assignee=assignee,
                               dry_run=args.dry_run, stage=args.stage)
               for c in _select_clients(manifest, args.client)]
    return emit_ok("lifecycle", {"projects": results}, dry_run=args.dry_run)


def _hydrate(args, cfg):
    """Generate a repeatable repo-first Plane hydration bundle.

    This verb does not mutate Plane. `--dry-run` means "safe Plane posture" here:
    only GETs are attempted remotely, while local bundle files are refreshed.
    """
    from .sync.hydrate import hydrate_project, resolve_binding

    binding = resolve_binding(args.binding, args.entity, args.domain)
    repo_path = args.repo or binding.get("repo_path")
    output_dir = args.output_dir

    client = None
    if binding.get("workspace_slug") and binding.get("project_id"):
        c = Config(base_url=cfg.base_url, workspace_slug=binding["workspace_slug"],
                   project_id=binding["project_id"], dry_run=True,
                   rate_limit_per_min=cfg.rate_limit_per_min,
                   api_key_env=binding.get("api_key_env") or cfg.api_key_env)
        try:
            c.resolve_secret()
            client = _build_client(c, writes_confirmed=False)
        except PlaneError:
            client = None

    result = hydrate_project(binding, output_dir=output_dir, repo_path=repo_path,
                             plane_client=client, map_path=cfg.map_path)
    return emit_ok("hydrate", result, dry_run=True)


def _populate(args, cfg):
    """Generic, idempotent population of a Plane instance from a manifest:
    projects → labels / cycles / modules / work_items (keyed for idempotency)."""
    import yaml
    from .sync.populate import apply_populate
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = yaml.safe_load(fh)
    make_client = _profile_client_factory(args, cfg)
    result = apply_populate(make_client, manifest, dry_run=args.dry_run,
                            allow_delete=args.allow_delete)
    return emit_ok("populate", result, dry_run=args.dry_run)


def _scaffold(args, cfg):
    """Generate a populate manifest from a local repo (read-only; never touches Plane).
    Writes YAML to --out, else returns it inline. Review/edit before `populate`."""
    import yaml
    from .sync.generate import generate_manifest
    if not args.repo:
        raise BadArgsError("scaffold requires --repo <path>")
    res = generate_manifest(args.repo, profile=args.profile, workspace=args.workspace)
    text = yaml.safe_dump(res["manifest"], sort_keys=False, allow_unicode=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        res["written"] = args.out
    else:
        res["manifest_yaml"] = text
    res.pop("manifest", None)
    return emit_ok("scaffold", res, dry_run=True)


def _profile_client_factory(args, cfg):
    """Build writes-enabled clients for a single instance/profile — base_url + api_key_env
    come from the resolved Config (profile/flags), shared one RateLimiter per workspace."""
    limiters = {}

    def make_client(workspace, project_id):
        c = Config(base_url=cfg.base_url, workspace_slug=workspace, project_id=project_id,
                   dry_run=args.dry_run, rate_limit_per_min=45, api_key_env=cfg.api_key_env)
        c.resolve_secret()
        if workspace not in limiters:
            limiters[workspace] = RateLimiter(per_min=c.rate_limit_per_min)
        http = HttpClient(c, Authenticator(c), limiters[workspace], RetryPolicy())
        return PlaneClient(http, c, writes_confirmed=True)

    return make_client


def _select_clients(manifest, want):
    """Filter manifest clients by name/slug/project substring (shared by handover/
    overview/lifecycle)."""
    clients = manifest.get("clients", [])
    if not want:
        return clients
    w = want.lower()
    return [c for c in clients
            if w in c.get("name", "").lower()
            or w in c.get("project", "").lower()
            or w == c.get("slug", "").lower()]


def _build_client(cfg, *, writes_confirmed):
    auth = Authenticator(cfg)
    limiter = RateLimiter(per_min=cfg.rate_limit_per_min)
    retry = RetryPolicy()
    http = HttpClient(cfg, auth, limiter, retry)
    return PlaneClient(http, cfg, writes_confirmed=writes_confirmed)


def _resolve_profile(profile, binding_path):
    """Resolve a named profile from the bindings registry into config defaults.

    The profile name matches an entity `name` or `workspace_slug` (a leading `plane-`,
    `plane-cloud-`, or `cloud-` is tolerated, so `plane-moon-knight` → entity
    `moon-knight`). Returns base_url (per-entity override, else the global default),
    workspace_slug, api_key_env, and an optional scratch project_id from a
    sandbox/default/agentic domain. Returns {} on no match (caller falls back to flags).
    """
    import yaml
    cand = profile
    for pre in ("plane-cloud-", "plane-", "cloud-"):
        if cand.startswith(pre):
            cand = cand[len(pre):]
            break
    try:
        with open(binding_path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return {}
    default_base = (data.get("defaults") or {}).get("base_url")
    for ent in data.get("entities", []) or []:
        names = {ent.get("name"), ent.get("workspace_slug")}
        if not ({profile, cand} & names):
            continue
        prof = {"base_url": ent.get("base_url") or default_base,
                "workspace_slug": ent.get("workspace_slug"),
                "api_key_env": ent.get("api_key_env")}
        doms = ent.get("domains") or {}
        for dn in ("sandbox", "default", "agentic"):
            if (doms.get(dn) or {}).get("project_id"):
                prof["project_id"] = doms[dn]["project_id"]
                break
        return {k: v for k, v in prof.items() if v}
    return {}


def _config_from_args(args):
    prof = (_resolve_profile(args.profile, args.binding)
            if getattr(args, "profile", None) else {})
    # explicit flags win; the profile supplies defaults. api_key_env at its argparse
    # default ("PLANE_API_KEY") is treated as unset so a profile can override it.
    api_key_env = (args.api_key_env if args.api_key_env != "PLANE_API_KEY"
                   else prof.get("api_key_env") or "PLANE_API_KEY")
    return Config(
        base_url=args.base_url or prof.get("base_url") or DEFAULT_BASE_URL,
        workspace_slug=args.workspace or prof.get("workspace_slug"),
        project_id=args.project or prof.get("project_id"),
        feature=args.feature,
        map_path=args.map,
        auth_mode=args.auth,
        api_key_env=api_key_env,
        per_page=args.per_page,
        rate_limit_per_min=args.rate_limit,
        dry_run=args.dry_run,
    )


def _build_parser():
    p = argparse.ArgumentParser(prog="plane", description="Plane REST client + sync engine")
    p.add_argument("verb", nargs="?",
                   choices=["bind", "pull", "push", "sync", "status", "reconcile",
                            "schema", "doctor", "seed", "enrich", "move", "handover",
                            "overview", "lifecycle", "hydrate", "populate", "scaffold",
                            "link", "ref"])
    p.add_argument("targets", nargs="*",
                   help="(link) <stage:<feature>/<n> | specs/<feature>/> <PROJECT>-<seq>; "
                        "(ref) <work-item-id | local-ref>")
    p.add_argument("--subject", help="(ref) PR subject; the result adds `[<ref>] <subject>`")
    p.add_argument("--merged", action="append", default=[],
                   help="(reconcile) a merged item (id, local ref or <PROJECT>-<seq>) to "
                        "move to Verifying and drop the in-flight label; repeatable")
    p.add_argument("--in-flight-label", dest="in_flight_label", default="dk:in-flight",
                   help="(reconcile) the plane.labels.in_flight label name")
    p.add_argument("--profile", help="named profile from plane-bindings.yaml "
                   "(pre-fills base_url/workspace/api_key_env; flags still override)")
    p.add_argument("--allow-delete", dest="allow_delete", action="store_true",
                   help="(populate) delete dkplane-stamped objects absent from the manifest")
    p.add_argument("--manifest", help="(seed/enrich/handover/overview/lifecycle/populate) manifest YAML")
    p.add_argument("--client", help="(handover/overview/lifecycle) only this client (name/slug/project)")
    p.add_argument("--template", default=".dk/templates/plane-lifecycle-template.yaml",
                   help="(lifecycle) path to the lifecycle stage template YAML")
    p.add_argument("--stage", help="(lifecycle) only scaffold this stage (e.g. Initiation)")
    p.add_argument("--entity", help="(hydrate) binding entity, e.g. data-kinetic")
    p.add_argument("--domain", help="(hydrate) binding domain, e.g. product")
    p.add_argument("--binding", default=".dk/plane-bindings.yaml",
                   help="(hydrate) binding registry path")
    p.add_argument("--repo", help="(hydrate) override bound repo_path")
    p.add_argument("--output-dir", dest="output_dir",
                   help="(hydrate) output directory for generated bundle")
    p.add_argument("--out", help="(scaffold) write the generated manifest YAML to this path")
    p.add_argument("--assignee", help="(enrich) Plane member id; default = token owner")
    p.add_argument("--project-name", dest="project_name", help="(move) project name to move")
    p.add_argument("--from", dest="from_ws", help="(move) source workspace slug")
    p.add_argument("--to", dest="to_ws", help="(move) target workspace slug")
    p.add_argument("--from-key-env", dest="from_key_env", help="(move) source token env var")
    p.add_argument("--to-key-env", dest="to_key_env", help="(move) target token env var")
    p.add_argument("--delete-source", dest="delete_source", action="store_true",
                   help="(move) delete the source project after a verified recreate")
    p.add_argument("--feature")
    p.add_argument("--workspace", help="workspace_slug")
    p.add_argument("--project", help="project_id")
    p.add_argument("--base-url", dest="base_url")
    p.add_argument("--map", default=".dk/integrations/plane/map.yaml")
    p.add_argument("--specs-root", dest="specs_root", default=".dk/specs")
    p.add_argument("--auth", default="api_key", choices=["api_key", "bot_token", "auto"])
    p.add_argument("--api-key-env", dest="api_key_env", default="PLANE_API_KEY",
                   help="env var holding the API key for this workspace "
                        "(per-workspace; e.g. BLAI_PLANE_API_KEY for blai)")
    p.add_argument("--per-page", dest="per_page", type=int, default=100)
    p.add_argument("--rate-limit", dest="rate_limit", type=int, default=60)
    p.add_argument("--dry-run", dest="dry_run", action="store_true")
    p.add_argument("--confirm-writes", dest="confirm_writes", action="store_true",
                   help="(bind) confirm Epic/work-item endpoints and ungate writes")
    p.add_argument("--config", default=".dk/config.yaml",
                   help="(push/sync/pull/reconcile) the dkify config whose plane.stage_items "
                        "and plane.task_items apply when the flags below are not given")
    p.add_argument("--stage-items", dest="stage_items", default=None,
                   choices=["create", "link-only"],
                   help="(push/sync/pull/reconcile) overrides plane.stage_items: create a "
                        "work item per unlinked stage, or link-only: create none, and "
                        "refuse a push (exit 7) while a stage or the epic is unlinked")
    p.add_argument("--task-items", dest="task_items", default=None,
                   choices=["create", "none"],
                   help="(push/sync/pull/reconcile) overrides plane.task_items: give "
                        "every task its own work item "
                        "under its stage, or none: tasks stay in tasks.md and each stage "
                        "item carries their progress")
    p.add_argument("--stage-maps-to", dest="stage_maps_to",
                   help="(doctor) the plane.stage_maps_to config value to check")
    p.add_argument("--prune", action="store_true",
                   help="(reconcile) drop links whose remote is gone")
    p.add_argument("--json", action="store_true", help="JSON output (always on)")
    return p


if __name__ == "__main__":
    raise SystemExit(main())
