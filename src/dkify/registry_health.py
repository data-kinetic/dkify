"""Compare an offline Argo CD snapshot against the hub. Never print live objects or condition text."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from dkify import config, emit, paths, tenants


def inventory(project: Path) -> dict:
    """Use the render inputs to detect a missing generated file, including non-tenant apps."""
    import yaml

    cfg, _ = config.load(project)
    rows, errors = tenants.rows(project, cfg)
    if errors:
        raise ValueError
    owners = {f"tenant-{row.id}": row for row in rows}
    infra = project / "infra"
    values = yaml.safe_load(
        (infra / "platform/render/values.yaml").read_text(encoding="utf-8")
    )
    inputs = {(app["path"], app["namespace"], app["project"]) for app in values["apps"]}
    if not inputs or len(inputs) != len(values["apps"]):
        raise ValueError
    wanted = {}
    for path in sorted((infra / "generated/argocd").glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        name = doc["metadata"]["name"]
        spec = doc["spec"]
        source = spec["source"]
        namespace = spec["destination"]["namespace"]
        if (
            name != path.stem
            or doc["kind"] != "Application"
            or doc["metadata"]["namespace"] != "argocd"
            or not source["repoURL"]
            or not spec["destination"]["server"]
            or source["targetRevision"] != "main"
            or not spec["project"]
            or not spec["syncPolicy"]
        ):
            raise ValueError
        inputs.remove((source["path"], namespace, spec["project"]))
        row = owners.pop(name, None)
        if name.startswith("tenant-") and (
            not row
            or namespace != row.namespace
            or source["path"] != f"infra/generated/tenants/{row.id}"
        ):
            raise ValueError
        wanted[name] = (spec, row.repo if row else None)
    if owners or inputs:
        raise ValueError
    return wanted


def _comparison_drift(observed: dict, spec: dict) -> bool:
    """The hub renders one source without comparison exclusions."""
    return (
        observed.get("source") != spec["source"]
        or observed.get("destination") != spec["destination"]
        or observed.get("sources") not in (None, [])
        or observed.get("ignoreDifferences") not in (None, [])
    )


def reasons(
    app: dict, spec: dict, revision: str, now: datetime, max_age: int
) -> list[str]:
    problems = []
    if app["metadata"].get("deletionTimestamp") or app.get("operation"):
        problems.append("transition")
    live = app["spec"]
    if (
        live.get("project") != spec["project"]
        or live.get("syncPolicy") != spec["syncPolicy"]
        or _comparison_drift(live, spec)
    ):
        problems.append("spec_drift")
    status = app.get("status") or {}
    sync = status.get("sync") or {}
    compared = sync.get("comparedTo")
    if compared is not None and _comparison_drift(compared, spec):
        problems.append("comparison_drift")
    if sync.get("status") != "Synced":
        problems.append("not_synced")
    if sync.get("revision") != revision or sync.get("revisions") not in (
        None,
        [],
        [revision],
    ):
        problems.append("revision_mismatch")
    if (status.get("health") or {}).get("status") != "Healthy":
        problems.append("not_healthy")
    if status.get("conditions"):
        problems.append("conditions")
    if (
        status.get("operationState")
        and status["operationState"].get("phase") != "Succeeded"
    ):
        problems.append("operation_unsettled")
    try:
        when = datetime.fromisoformat(status["reconciledAt"])
        if not 0 <= (now - when).total_seconds() <= max_age:
            problems.append("stale_or_future")
    except (KeyError, TypeError, ValueError):
        problems.append("unknown_age")
    return problems


def _complete_page(metadata: object) -> bool:
    """A missing cursor alone cannot override evidence of unseen Applications."""
    if not isinstance(metadata, dict):
        return False
    remaining = metadata.get("remainingItemCount", 0)
    return (
        metadata.get("continue", "") == "" and type(remaining) is int and remaining == 0
    )


def report(
    wanted: dict, snapshot: dict, revision: str, now: datetime, max_age: int
) -> dict:
    if not re.fullmatch("[0-9a-f]{40}", revision) or max_age <= 0 or not wanted:
        raise ValueError
    if not isinstance(snapshot["items"], list) or not _complete_page(
        snapshot.get("metadata", {})
    ):
        raise ValueError
    observed = {}
    for app in snapshot["items"]:
        name = app["metadata"]["name"]
        if (
            app["kind"] != "Application"
            or app["apiVersion"] != "argoproj.io/v1alpha1"
            or app["metadata"]["namespace"] != "argocd"
            or name in observed
        ):
            raise ValueError
        observed[name] = app
    results = []
    for name, (spec, repo) in sorted(wanted.items()):
        problems = (
            reasons(observed.pop(name), spec, revision, now, max_age)
            if name in observed
            else ["missing"]
        )
        results.append(
            {
                "name": name,
                "tenant_repo": repo,
                "project": spec["project"],
                "problems": problems,
            }
        )
    return {
        "schema": "dk.registry-health.v1",
        "revision": revision,
        "max_age_s": max_age,
        "applications": results,
        "unexpected": len(observed),
        "ok": not observed and not any(item["problems"] for item in results),
    }


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def run(args: argparse.Namespace) -> int:
    import yaml

    project = paths.find_project()
    if project is None:
        emit.event("error", "registry health needs a dkify project", log=False)
        return 2
    try:
        wanted = inventory(project)
        raw = (
            sys.stdin.read()
            if args.applications == "-"
            else Path(args.applications).read_text(encoding="utf-8")
        )
        snapshot = json.loads(raw, object_pairs_hook=_unique)
        result = report(
            wanted, snapshot, args.revision, datetime.now(UTC), args.max_age
        )
    except (
        OSError,
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
        yaml.YAMLError,
        RecursionError,
    ):
        emit.event(
            "error",
            "registry health needs valid render inputs, revision, age and a complete ApplicationList",
            log=False,
        )
        return 2
    lines = [
        f"{r['name']}  {', '.join(r['problems']) or 'ok'}"
        for r in result["applications"]
    ]
    lines.append(f"Unexpected applications: {result['unexpected']}")
    emit.result(result, "\n".join(lines))
    return 0 if result["ok"] else 1
