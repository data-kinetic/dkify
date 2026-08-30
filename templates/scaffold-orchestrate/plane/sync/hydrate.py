"""Generate a repeatable Plane hydration bundle from a bound dk repo.

Hydration is repo-first and write-safe: it reads local dk artifacts plus optional
Plane state, writes local bundle files, and returns commands the operator can run
to apply API-writable Plane layers. It never mutates Plane itself.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ..errors import ConfigError, PlaneError
from ..local.artifacts import load_feature


def resolve_binding(binding_path, entity, domain):
    """Resolve entity/domain from .dk/plane-bindings.yaml into one flat dict."""
    if not entity or not domain:
        raise ConfigError("hydrate requires --entity and --domain")
    path = Path(binding_path)
    if not path.is_file():
        raise ConfigError(f"binding file not found: {binding_path}")
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    for ent in data.get("entities", []) or []:
        if ent.get("name") != entity:
            continue
        dom = (ent.get("domains") or {}).get(domain)
        if not dom:
            raise ConfigError(f"domain not found in binding: {entity}.{domain}")
        project_id = dom.get("project_id")
        workspace_slug = ent.get("workspace_slug")
        if not workspace_slug or not project_id:
            raise ConfigError(f"binding is unresolved: {entity}.{domain}")
        return {
            "entity": entity,
            "domain": domain,
            "workspace_slug": workspace_slug,
            "workspace_id": ent.get("workspace_id"),
            "api_key_env": ent.get("api_key_env"),
            "project": dom.get("project"),
            "project_id": project_id,
            "repo_path": dom.get("repo_path"),
            "subpath": dom.get("subpath", "."),
            "github": dom.get("github") or (dom.get("services") or {}).get("github"),
            "knowledge": dom.get("knowledge") or [],
            "services": dom.get("services") or {},
        }
    raise ConfigError(f"entity not found in binding: {entity}")


def hydrate_project(binding, *, output_dir=None, repo_path=None, plane_client=None,
                    map_path=".dk/integrations/plane/map.yaml"):
    """Write the local hydration bundle and return a structured report."""
    repo_value = repo_path or binding.get("repo_path")
    if not repo_value:
        raise ConfigError("hydrate binding has no repo_path; pass --repo or update binding")
    repo = Path(repo_value).expanduser()
    if not repo.is_dir():
        raise ConfigError(f"repo_path does not exist: {repo}")

    out = Path(output_dir or _default_output_dir(binding))
    out.mkdir(parents=True, exist_ok=True)

    generated_at = _now()
    repo_info = _inspect_repo(repo)
    features = _inspect_features(repo)
    plane = _inspect_plane(plane_client)
    project_name = _project_name(binding, plane)
    slug = _slug(binding)
    summary = _build_summary(repo, repo_info, features, plane)
    bundle = {
        "generated_at": generated_at,
        "binding": binding,
        "repo": repo_info,
        "features": features,
        "plane": plane,
        "summary": summary,
    }

    overview_md = _render_overview(project_name, bundle)
    brief_html = _render_brief_html(project_name, bundle)
    manifest = _render_manifest(binding, slug, project_name, summary, features, out)
    apply_report = _render_apply_report(binding, slug, features, out, map_path)

    paths = {
        "overview_md": out / "overview.md",
        "brief_page_html": out / "brief-page.html",
        "manifest_yaml": out / "manifest.yaml",
        "status_json": out / "status.json",
        "apply_report_json": out / "apply-report.json",
    }
    paths["overview_md"].write_text(overview_md, encoding="utf-8")
    paths["brief_page_html"].write_text(brief_html, encoding="utf-8")
    paths["manifest_yaml"].write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    paths["status_json"].write_text(
        json.dumps(bundle, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    paths["apply_report_json"].write_text(
        json.dumps(apply_report, indent=2) + "\n",
        encoding="utf-8",
    )

    return {
        "project": project_name,
        "workspace": binding["workspace_slug"],
        "project_id": binding["project_id"],
        "repo_path": str(repo),
        "output_dir": str(out),
        "files": {k: str(v) for k, v in paths.items()},
        "feature_count": len(features),
        "active_feature_count": len([f for f in features if f.get("is_active")]),
        "plane_reachable": bool(plane.get("reachable")),
        "apply": apply_report,
    }


def _default_output_dir(binding):
    return f"_discovery/hydration/{binding['entity']}/{binding['domain']}"


def _slug(binding):
    return f"{binding['entity']}-{binding['domain']}".replace("_", "-")


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _project_name(binding, plane):
    return ((plane.get("project") or {}).get("name")
            or binding.get("project")
            or f"{binding['entity']} {binding['domain']}")


def _inspect_repo(repo):
    return {
        "path": str(repo),
        "name": _read_yaml_value(repo / ".dk" / "config.yaml", "name") or repo.name,
        "remote": _git(repo, "remote", "get-url", "origin"),
        "branch": _git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": _git(repo, "rev-parse", "--short", "HEAD"),
        "dirty_files": _git_lines(repo, "status", "--short"),
        "recent_commits": _git_lines(repo, "log", "-5", "--pretty=format:%h %cs %s"),
        "readme_excerpt": _excerpt(repo / "README.md"),
        "has_agents": (repo / "AGENTS.md").is_file(),
        "has_dk": (repo / ".dk").is_dir(),
    }


def _inspect_features(repo):
    specs_root = repo / ".dk" / "specs"
    if not specs_root.is_dir():
        return []
    rows = []
    for fdir in sorted(p for p in specs_root.iterdir() if p.is_dir()):
        feat = load_feature(str(specs_root), fdir.name)
        stage = _stage_status(fdir / "stage-status.md")
        task_count = len(feat.tasks)
        done_task_count = len([t for t in feat.tasks if t.done])
        completion = _completion_state(stage.get("pipeline_state"), task_count,
                                       done_task_count)
        rows.append({
            "slug": fdir.name,
            "title": _first_heading(fdir / "spec.md") or fdir.name,
            "has_spec": feat.has_spec,
            "has_plan": feat.has_plan,
            "task_count": task_count,
            "done_task_count": done_task_count,
            "stage_count": len(feat.stages),
            "completion_state": completion,
            "is_active": completion in ("in-progress", "closing", "tasks-open"),
            **stage,
        })
    return rows


def _inspect_plane(client):
    if client is None:
        return {"reachable": False, "errors": ["Plane client unavailable"]}
    out = {"reachable": True, "errors": []}
    try:
        out["project"] = client.get_project()
    except PlaneError as exc:
        out["reachable"] = False
        out["errors"].append(f"project: {exc.message}")
        return out
    for key, fn in (
        ("pages", client.list_pages),
        ("milestones", client.list_milestones),
        ("epics", client.list_epics),
    ):
        try:
            out[key] = {"count": len(fn())}
        except PlaneError as exc:
            out[key] = {"count": None, "error": exc.message}
    try:
        out["work_items"] = {"count": len(client.list_work_items(fields=["id", "name"]))}
    except PlaneError as exc:
        out["work_items"] = {"count": None, "error": exc.message}
    return out


def _build_summary(repo, repo_info, features, plane):
    total_tasks = sum(f["task_count"] for f in features)
    done_tasks = sum(f["done_task_count"] for f in features)
    active = [f for f in features if f.get("is_active")]
    lead = _lead_feature(active)
    return {
        "repo_label": repo_info.get("name") or repo.name,
        "feature_count": len(features),
        "task_count": total_tasks,
        "done_task_count": done_tasks,
        "active_feature_count": len(active),
        "lead_feature": lead,
        "plane_counts": {k: (plane.get(k) or {}).get("count")
                         for k in ("pages", "milestones", "epics", "work_items")},
    }


def _completion_state(pipeline_state, task_count, done_task_count):
    if pipeline_state in ("done", "complete", "in-progress", "closing"):
        return pipeline_state
    if task_count > 0 and task_count == done_task_count:
        return "tasks-complete"
    if task_count > done_task_count:
        return "tasks-open"
    return pipeline_state or "unknown"


def _lead_feature(active):
    priority = {"in-progress": 0, "tasks-open": 1, "closing": 2}
    if not active:
        return None
    return sorted(active, key=lambda f: (priority.get(f.get("completion_state"), 9),
                                        f.get("slug", "")))[0]


def _render_overview(project_name, bundle):
    b = bundle
    s = b["summary"]
    repo = b["repo"]
    lead = s.get("lead_feature") or {}
    active = [f for f in b["features"] if f.get("is_active")]
    lines = [
        f"# {project_name}",
        "",
        f"Reviewed for Plane on {b['generated_at']}.",
        f"Source repo: `{repo['path']}`.",
        "",
        "## Current Status",
        "",
        f"- Repo: `{s['repo_label']}` on branch `{repo.get('branch') or 'unknown'}` at `{repo.get('head') or 'unknown'}`.",
        f"- DK specs: {s['feature_count']} features, {s['task_count']} tasks, {s['done_task_count']} completed task rows.",
        f"- Active specs: {s['active_feature_count']}.",
        f"- Plane readback: {_plane_counts_text(s['plane_counts'])}.",
    ]
    if repo.get("dirty_files"):
        lines.append(f"- Working tree: {len(repo['dirty_files'])} changed file(s).")
    else:
        lines.append("- Working tree: clean.")
    if lead:
        lines.extend([
            "",
            "## Active Focus",
            "",
            f"- Feature: `{lead['slug']}` - {lead.get('title') or lead['slug']}",
            f"- Pipeline state: {lead.get('pipeline_state') or 'unknown'}",
            f"- Current stage: {lead.get('current_stage') or 'not recorded'}",
            f"- Next action: {lead.get('next_action') or 'not recorded'}",
        ])
    lines.extend([
        "",
        "## Repo Overview",
        "",
        repo.get("readme_excerpt") or "_No README excerpt found._",
        "",
        "## Active and Open Specs",
        "",
    ])
    for f in active[:12]:
        lines.append(
            f"- `{f['slug']}` - {f.get('completion_state') or 'unknown'}; "
            f"{f['done_task_count']}/{f['task_count']} tasks done; "
            f"next: {f.get('next_action') or 'not recorded'}"
        )
    lines.extend([
        "",
        "## Recent Commits",
        "",
    ])
    if repo.get("recent_commits"):
        lines.extend(f"- `{c}`" for c in repo["recent_commits"])
    else:
        lines.append("- No recent git commits available.")
    lines.extend([
        "",
        "## Generated Artifacts",
        "",
        "- `overview.md`: paste-ready Plane overview body.",
        "- `brief-page.html`: rich Plane Page body.",
        "- `manifest.yaml`: API-writable overview/lifecycle inputs.",
        "- `status.json`: machine-readable repo and Plane snapshot.",
        "- `apply-report.json`: exact dry-run/apply commands.",
    ])
    return "\n".join(lines) + "\n"


def _render_brief_html(project_name, bundle):
    overview = _render_overview(project_name, bundle)
    body = []
    for line in overview.splitlines():
        if line.startswith("# "):
            body.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("- "):
            body.append(f"<p>&bull; {html.escape(line[2:])}</p>")
        elif line.strip():
            body.append(f"<p>{html.escape(line)}</p>")
    return "<!doctype html>\n<html><body>\n" + "\n".join(body) + "\n</body></html>\n"


def _render_manifest(binding, slug, project_name, summary, features, out):
    milestones = []
    lead = summary.get("lead_feature")
    if lead:
        milestones.append({"title": f"Active focus: {lead['slug']}"})
    for f in features:
        if f.get("pipeline_state") in ("in-progress", "closing") and len(milestones) < 4:
            milestones.append({"title": f"{f['slug']}: {f.get('current_stage') or f['pipeline_state']}"})
    return {
        "default_workspace": binding["workspace_slug"],
        "workspaces": {
            binding["workspace_slug"]: {
                "api_key_env": binding.get("api_key_env") or "PLANE_API_KEY",
            },
        },
        "clients": [{
            "name": project_name,
            "slug": slug,
            "workspace": binding["workspace_slug"],
            "project": project_name,
            "overview": {
                "summary": (
                    f"Hydrated from {binding.get('repo_path')}. "
                    f"{summary['feature_count']} DK specs, "
                    f"{summary['active_feature_count']} active."
                ),
                "brief_page": {
                    "name": "Project Hydration Brief",
                    "html_file": str(out / "brief-page.html"),
                },
                "milestones": milestones,
            },
            "hydrate": {
                "repo_path": binding.get("repo_path"),
                "github": binding.get("github"),
                "features": [f["slug"] for f in features],
            },
        }],
    }


def _render_apply_report(binding, slug, features, out, map_path):
    manifest = out / "manifest.yaml"
    specs_root = Path(binding.get("repo_path", "")) / ".dk" / "specs"
    common = [
        "--workspace", binding["workspace_slug"],
        "--project", binding["project_id"],
        "--api-key-env", binding.get("api_key_env") or "PLANE_API_KEY",
    ]
    sync_cmds = []
    for f in features:
        sync_cmds.append([".dk/plane/plane-cli", "sync"] + common + [
            "--feature", f["slug"],
            "--specs-root", str(specs_root),
            "--map", map_path,
            "--dry-run",
            "--json",
        ])
    return {
        "safe_default": "dry-run",
        "overview_dry_run": [".dk/plane/plane-cli", "overview", "--manifest",
                             str(manifest), "--client", slug, "--dry-run", "--json"],
        "overview_apply": [".dk/plane/plane-cli", "overview", "--manifest",
                           str(manifest), "--client", slug, "--json"],
        "lifecycle_dry_run": [".dk/plane/plane-cli", "lifecycle", "--manifest",
                              str(manifest), "--client", slug, "--dry-run", "--json"],
        "feature_sync_dry_runs": sync_cmds,
        "note": "Generated commands do not fill rich editor bodies; use overview.md via browser/Playwright.",
    }


def _stage_status(path):
    empty = {
        "pipeline_state": None,
        "current_stage": None,
        "dashboard": None,
        "next_action": None,
    }
    if not path.is_file():
        return empty
    text = path.read_text(encoding="utf-8", errors="replace")
    return {
        "pipeline_state": _field(text, "Pipeline state"),
        "current_stage": _field(text, "Current stage pointer"),
        "dashboard": _section_first_line(text, "Dashboard"),
        "next_action": _next_action(text),
    }


def _field(text, label):
    m = re.search(rf"^\*\*{re.escape(label)}\*\*:\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def _section_first_line(text, heading):
    m = re.search(rf"^##\s+{re.escape(heading)}\s*$", text, re.MULTILINE)
    if not m:
        return None
    after = text[m.end():].splitlines()
    for line in after:
        line = line.strip()
        if line and not line.startswith("Legend:"):
            return line
    return None


def _next_action(text):
    m = re.search(r"^##\s+Next action\s*$", text, re.MULTILINE | re.IGNORECASE)
    if not m:
        return None
    lines = []
    for line in text[m.end():].splitlines():
        if line.startswith("## "):
            break
        if line.strip():
            lines.append(line.strip())
        if len(" ".join(lines)) > 350:
            break
    return " ".join(lines)[:500] or None


def _first_heading(path):
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return None


def _excerpt(path, limit=900):
    if not path.is_file():
        return ""
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("# "):
            continue
        if line.strip().startswith("|"):
            continue
        if line.strip():
            lines.append(line.strip())
        if len(" ".join(lines)) >= limit:
            break
    return " ".join(lines)[:limit].strip()


def _read_yaml_value(path, key):
    if not path.is_file():
        return None
    try:
        with path.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        return data.get(key)
    except yaml.YAMLError:
        return None


def _git(repo, *args):
    lines = _git_lines(repo, *args)
    return lines[0] if lines else None


def _git_lines(repo, *args):
    if not (repo / ".git").exists():
        return []
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=False,
            text=True,
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    return [line for line in proc.stdout.splitlines() if line.strip()]


def _plane_counts_text(counts):
    parts = []
    for key in ("pages", "milestones", "epics", "work_items"):
        val = counts.get(key)
        parts.append(f"{key}={val if val is not None else 'unknown'}")
    return ", ".join(parts)
